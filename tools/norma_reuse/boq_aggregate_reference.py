"""Independent printed aggregate R/M/S reference for a BOQ; no per-position allocation."""
import argparse
import hashlib
import json
import re
from collections import Counter, defaultdict
from decimal import Decimal
from pathlib import Path
from pdf_rms_reference import extract, dec, NUM

SECTIONS={'ROBOCIZNY':'R','MATERIAŁÓW':'M','SPRZĘTU':'S'}
ROW=re.compile(r'^\s*(\d+)\.\s+(.+)$')
VALUE=re.compile(r'^(.*?)[ \t]{2,}(\S+)[ \t]{2,}('+NUM+r')[ \t]*$')
MONEY=re.compile(r'^(.*?)[ \t]{2,}(zł)[ \t]*$')


def name_key(name):
    return ' '.join(name.casefold().split())


def read_summary(text):
    rows=[]; active=None; count=0; last=None; pages=text.split('\f')
    for p,page in enumerate(pages,1):
        section=re.search(r'ZESTAWIENIE (ROBOCIZNY|MATERIAŁÓW|SPRZĘTU)',page)
        if section:
            kind=SECTIONS[section[1]]
            if active!=kind:
                if active is not None:raise ValueError('Previous aggregate section not closed')
                active=kind; count=0; last=None
        if active is None:continue
        for line in page.splitlines():
            if re.search(r'\bRAZEM\s*$',line):
                active=None;last=None;break
            m=ROW.match(line)
            if m:
                n=int(m[1]); payload=m[2]
                if n!=count+1:raise ValueError('Nonsequential aggregate row')
                count=n
                v=VALUE.match(payload); money=MONEY.match(payload)
                if v:
                    last=dict(type=active,ordinal=n,name=v[1].strip(),unit=v[2],quantity=str(dec(v[3])),page=p,raw_lines=[line.strip()])
                elif money:
                    last=dict(type=active,ordinal=n,name=money[1].strip(),unit=money[2],quantity=None,page=p,raw_lines=[line.strip()])
                else:
                    raise ValueError('Unsupported aggregate row layout: '+str(n))
                rows.append(last)
            elif last is not None and line.strip() and not line.startswith('Norma ') and not re.fullmatch(r'\s*-\s*\d+\s*-\s*',line) and not re.search(r'ZESTAWIENIE|\bLp\.\s+Nazwa',line):
                last['name']+=' '+line.strip();last['raw_lines'].append(line.strip())
    if active is not None or not rows or set(r['type'] for r in rows)!=set(SECTIONS.values()):
        raise ValueError('Incomplete aggregate RMS sections')
    return rows


def compare(reference, proposed):
    """Strict aggregate identity comparison; differing variants stay in review."""
    def key(r):return r['type'],name_key(r['name']),r['unit']
    expected=defaultdict(list); observed=defaultdict(list)
    for r in reference:expected[key(r)].append(r)
    for r in proposed:observed[key(r)].append(r)
    result=[]
    for ident in sorted(set(expected)|set(observed)):
        a,b=expected[ident],observed[ident]
        if not a:status='ADDED_RESOURCE_REVIEW'
        elif not b:status='MISSING_RESOURCE_REVIEW'
        elif len(a)!=1:status='AMBIGUOUS_REFERENCE_IDENTITY'
        elif a[0]['quantity'] is None:status='MONETARY_PLACEHOLDER_REVIEW'
        else:
            q=Decimal(a[0]['quantity']); v=sum((dec(str(r['quantity'])) for r in b),Decimal(0))
            tol=Decimal('.5')*Decimal(10)**q.as_tuple().exponent
            status='DISPLAYED_QUANTITY_MATCH' if abs(q-v)<=tol else 'AGGREGATE_QUANTITY_REVIEW'
        result.append(dict(identity=list(ident),reference=a,proposed=b,status=status))
    return dict(rows=result,counts=dict(Counter(r['status'] for r in result)),scope_approved=False,prices_approved=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--pdf',type=Path,required=True);p.add_argument('--output',type=Path,required=True)
    p.add_argument('--proposed',type=Path)
    a=p.parse_args();raw=a.pdf.read_bytes();rows=read_summary(extract(a.pdf))
    if a.pdf.read_bytes()!=raw:raise ValueError('Source changed')
    result=dict(schema='operis.boq-aggregate-reference.v1',pdf_sha256=hashlib.sha256(raw).hexdigest(),rows=rows,counts=dict(Counter(r['type'] for r in rows)),per_position_allocation=False,prices_imported=0)
    if a.proposed:result['comparison']=compare(rows,json.loads(a.proposed.read_text(encoding='utf-8')))
    with a.output.open('x',encoding='utf-8') as f:json.dump(result,f,ensure_ascii=False,indent=2)
    print(json.dumps(result['counts']))


if __name__=='__main__':main()
