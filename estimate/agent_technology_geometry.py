"""Read simple historical bedding formulas as width proxies, not trench widths."""
import re
from collections import defaultdict
from decimal import Decimal, localcontext
from pathlib import Path
from math import prod

from estimate.agent_donor_v2 import digest
from estimate.agent_donor_legacy import number
from estimate.agent_technology_defaults import role, extract, diameter, folded


def original_rows(data):
    sections=re.split(r'(?m)^(-?)\[([^\]\r\n]+)\][ \t]*\r?$',data.decode('cp1250'))
    rows={}; active=None
    for disabled,name,body in zip(sections[1::3],sections[2::3],sections[3::3]):
        if name=='POZYCJA' or name.startswith('ELEMENT '):
            active=None
        if disabled:
            continue
        if name=='POZYCJA':
            d=dict(line.split('=',1) for line in body.splitlines() if '=' in line)
            if not d.get('id') or d['id'] in rows:
                raise ValueError('Missing or duplicate historical position ID')
            active=dict(fields=d,measurements=[])
            rows[d['id']]=active
        elif name=='PRZEDMIAR' and active is not None:
            active['measurements'].extend(line[3:].split('\t') for line in body.splitlines() if line.startswith('wo='))
    return rows


def pipe_install(row):
    s=folded(row['description'])
    return (row.get('unit_raw','').split('\t')[0]=='m' and bool(re.search(
        r'\bmontaz\w*\s+rurociag\w*|\bkanal\w*\s+z\s+rur\b|\b(?:ukladan|ulozen)\w*\s+rur\w*|\bprzylacz\w*(?:\s+wodociag\w*)?\s+z\s+rur\b',s))
        and not re.search(r'\bdemontaz\w*|\bprzewiert\w*|\bprzecisk\w*',s))


def width_proxies(rows, source_dir):
    sources=defaultdict(list)
    for row in rows:
        sources[row['source_sha256']].append(row)
    found=[]; available=set()
    for path in sorted(Path(source_dir).iterdir()):
        if not path.is_file() or not (path.suffix.lower()=='.ath' or path.name.lower().endswith('.ath.bin')):
            continue
        raw=path.read_bytes(); sha=digest(raw)
        if sha not in sources or sha in available:
            continue
        available.add(sha)
        orig=original_rows(raw)
        for r in sources[sha]:
            if role(r['description'])!='bedding' or not r.get('element_no') or not r.get('ordinal','').isdigit():
                continue
            unit=r['unit_raw'].split('\t')[0]
            if unit not in ('m2','m3'):
                continue
            source=orig.get(r['position_id'])
            if not source or source['fields'].get('na')!=r['description'] or source['fields'].get('ob')!=r['quantity']:
                continue
            ms=source['measurements']
            if len(ms)!=1 or len(ms[0])<3 or ms[0][1]!='1':
                continue
            measured,_,formula,*_=ms[0]
            if not re.fullmatch(r'\s*\d+(?:[.,]\d+)?(?:\s*\*\s*\d+(?:[.,]\d+)?){1,2}\s*',formula):
                continue
            factors=[number(x.strip()) for x in formula.split('*')]
            if len(factors)!=(2 if unit=='m2' else 3):
                continue
            try:
                q=number(r['quantity']); observed=number(measured)
                with localcontext() as ctx:
                    ctx.prec=80
                    if prod(factors)!=q or observed!=q:
                        continue
            except ValueError:
                continue
            if unit=='m3':
                t=extract(r['description']).get('bedding_thickness_m',[])
                if len(t)!=1 or factors.count(Decimal(t[0]))!=1:
                    continue
                factors.remove(Decimal(t[0]))
            candidates=[]
            for p in sources[sha]:
                if p.get('element_no')!=r['element_no'] or not p.get('ordinal','').isdigit() or not pipe_install(p):
                    continue
                distance=int(p['ordinal'])-int(r['ordinal'])
                if not 1<=distance<=8 or not diameter(p['description']):
                    continue
                pr=orig.get(p['position_id'])
                if not pr or pr['fields'].get('na')!=p['description'] or pr['fields'].get('ob')!=p['quantity']:
                    continue
                try:
                    length=number(p['quantity'].split('\t')[0])
                except ValueError:
                    continue
                if length>0 and factors.count(length)==1:
                    width=next(x for x in factors if x!=length)
                    if width>0:
                        candidates.append((p,length,width))
            if len(candidates)!=1:
                continue
            p,length,width=candidates[0]
            found.append(dict(r,description=r['description']+'; '+p['description'],
                value=format(width.normalize(),'f'),geometry_evidence=dict(
                    formula=formula,source_unit=unit,pipe_position=p['position_id'],
                    pipe_length_m=str(length),meaning='BEDDING_PLAN_WIDTH_PROXY_NOT_EXCAVATION_WIDTH')))
    return found
