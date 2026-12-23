"""Evidence-based, project-balanced defaults for recurring water/sewer works.

Historical dimensions are proposals, not project facts. Soil category is
source-only. No dimensions are inferred from old total quantities.
"""
import argparse
import json
import re
import sqlite3
import unicodedata
from collections import Counter, defaultdict
from contextlib import closing
from decimal import Decimal
from pathlib import Path

from estimate.agent_donor_v2 import ALLOWED, digest

POLICY = 'operis.technology-defaults.v1'
PARAMETERS = ('bedding_thickness_m', 'surround_thickness_m', 'cover_above_crown_m', 'trench_width_m', 'bedding_plan_width_m')
MIN_DOCUMENTS = 2


def folded(text):
    text = text.casefold().replace('ł', 'l')
    return ''.join(c for c in unicodedata.normalize('NFKD', text) if not unicodedata.combining(c))


def length_m(value, unit):
    n = Decimal(value.replace(',', '.'))
    n *= {'mm': Decimal('.001'), 'cm': Decimal('.01'), 'm': Decimal(1)}[unit]
    return format(n.normalize(), 'f')


# Pipe layers are distinct from paving, full surround and cover above crown.
LENGTH = r'(\d+(?:[.,]\d+)?)\s*(mm|cm|m)\b'
THICK = r'(?:grubosc\w*|gr\.?)\s*[:=]?\s*'
WIDTH = r'(?:szerokosc\w*|szer\.?)\s*[:=]?\s*'
RANGE_TAIL = r'\s*(?:-|–|—|do\b|÷|/)\s*\d'
SOIL_TOKEN = r'(VIII|VII|III|VI|IV|II|V|I|[1-8])'
SOIL = (r'(?:\bgrunt\w*(?:\s+(?:such\w*|nawodn\w*|spois\w*|sypk\w*)){0,2}\s*\.?\s*(?:kat\.?|kategor\w*)|'
        r'\b(?:kat\.?|kategor\w*)\s+gr(?:unt\w*|\.)|'
        r'\bkat\.\s*(?=[IViv\d]))\s*[:=]?\s*' + SOIL_TOKEN +
        r'(?:\s*(?:-|–|—|do)\s*' + SOIL_TOKEN + r')?(?![\w])')
ROMAN = {s: str(i) for i,s in enumerate(('I','II','III','IV','V','VI','VII','VIII'),1)}


def role(text):
    s = folded(text)
    if re.search(r'\bnawierzch\w*|\bkostk\w*|\bchodnik\w*|\bpodbudow\w*|\bfiltracyjn\w*|\bzag[eę]szcz\w*',s):
        return None
    if re.search(r'\bobsyp\w*',s) and not re.search(r'\bpodsyp\w*',s):
        return 'surround'
    if re.search(r'\bobsyp\w*',s) and re.search(r'\bpodsyp\w*',s):
        return None
    if re.search(r'\bpodsyp\w*',s) or (
        re.search(r'\bpodloz\w*',s) and re.search(r'\bkanal\w*|\brur\w*',s)):
        return 'bedding'
    if re.search(r'\bwykop\w*|\bkopani\w*',s) and not re.search(
            r'\bzasyp\w*|\bumocn\w*|\bmontazow\w*|\bjamist\w*|\bfundament\w*\s+budyn\w*',s):
        return 'excavate'
    return None


def extract(text):
    s = folded(text)
    result = {}
    kind = role(s)
    if kind in ('bedding','surround'):
        matches = list(re.finditer(THICK + LENGTH,s))
        if not matches:
            matches = list(re.finditer(r'\b(?:podsyp|obsyp)\w*\s*[:=]?\s*' + LENGTH,s))
        if not matches and kind=='surround' and re.search(r'\b(?:ponad|ponda|nad)\s+(?:wierzch\w*|koron\w*|rur\w*)',s):
            matches = list(re.finditer(LENGTH + r'\s+(?:ponad|ponda|nad)\s+(?:wierzch\w*|koron\w*|rur\w*)',s))
        parameter = 'bedding_thickness_m' if kind=='bedding' else (
            'cover_above_crown_m' if re.search(r'\b(?:ponad|ponda|nad)\s+(?:wierzch\w*|koron\w*|rur\w*)',s) else 'surround_thickness_m')
    elif kind=='excavate':
        matches = list(re.finditer(WIDTH + LENGTH,s))
        parameter = 'trench_width_m'
    else:
        matches = []
        parameter = None
    values=set()
    for match in matches:
        if re.match(RANGE_TAIL,s[match.end():]):
            continue
        v=length_m(*match.groups())
        if Decimal(v)>0:
            values.add(v)
    if values:
        result[parameter]=sorted(values,key=Decimal)
    if kind=='bedding':
        widths={length_m(*m.groups()) for m in re.finditer(WIDTH+LENGTH,s)
                if not re.match(RANGE_TAIL,s[m.end():])}
        if widths:
            result['bedding_plan_width_m']=sorted(widths,key=Decimal)
    soil=set()
    # Do not interpret e.g. pavement traffic category as soil category.
    if re.search(r'\bgrunt\w*|\bziemi\w*|\bwykop\w*|\bzasyp\w*|\bprzewiert\w*',s):
        for match in re.finditer(SOIL,s,re.I):
            parts=[ROMAN.get(x.upper(),x) for x in match.groups() if x]
            soil.add('-'.join(parts))
    if soil:
        result['soil_category']=sorted(soil)
    return result


def service(text):
    s = folded(text)
    values = set()
    if re.search(r'\bwodociag\w*|\bwodn\w*',s):
        values.add('water')
    if re.search(r'\bkanaliz\w*|\bsciek\w*',s):
        values.add('sewer')
    return values


def diameter(text):
    s=folded(text)
    result=set(('OD' if kind.startswith(('sr','srednic')) else kind.upper(),value)
               for kind,value in re.findall(r'\b(dn|fi|sr\.\s*zewn\w*\.?|srednic\w*\s+zewn\w*)\s*[:=]?\s*(\d+)\b',s))
    result.update(('OD',value) for value in re.findall(r'\bOD\s*[:=]?\s*(\d+)\b',text))
    return result


def cohort(parameter, target, donor):
    expected = {'bedding_thickness_m':'bedding','surround_thickness_m':'surround','cover_above_crown_m':'surround','trench_width_m':'excavate','bedding_plan_width_m':'bedding'}[parameter]
    if role(target)!=expected or role(donor)!=expected:
        return False
    if service(target) and service(donor) and service(target).isdisjoint(service(donor)):
        return False
    if parameter in ('trench_width_m','bedding_plan_width_m'):
        # Width is more sensitive to pipe geometry. Do not mix explicit sizes.
        td, dd = diameter(target), diameter(donor)
        if not td or td != dd:
            return False
    return True


def evidence_group(row):
    # A declared family of complementary disciplines is one independent
    # project, not multiple votes. Undeclared sources keep SHA-based voting.
    return ('family',row['source_family']) if row.get('source_family') else ('sha',row['source_sha256'])


def resolve_one(text, parameter, observations, proxies=(), context_text=''):
    explicit = extract(text).get(parameter, [])
    if explicit:
        return dict(status='BOQ_EXPLICIT' if len(explicit)==1 else 'BOQ_CONFLICT',
                    value=explicit[0] if len(explicit)==1 else None, source_values=explicit,
                    votes={}, evidence=[], assumption=False)
    if parameter == 'soil_category':
        return dict(status='BOQ_REQUIRED', value=None, votes={}, evidence=[], assumption=False)
    # A range, limit or ambiguous labelled dimension in the source is not an
    # absent parameter. Never overwrite it with a historical default.
    s=folded(text)
    label=WIDTH if parameter in ('trench_width_m','bedding_plan_width_m') else THICK
    if re.search(label + r'(?:do\s+|od\s+|min\.?\s+|max\.?\s+|co\s+najmniej\s+)?\d',s):
        return dict(status='BOQ_DIMENSION_REVIEW', value=None, votes={}, evidence=[], assumption=False)
    comparison_text=text+'; '+context_text if context_text else text
    by_document = defaultdict(list)
    if parameter=='bedding_plan_width_m':
        for row in proxies:
            if cohort(parameter,comparison_text,row['description']):
                by_document[evidence_group(row)].append(([row['value']],row))
    else:
        for row in observations:
            if row.get('unit_raw','').split('\t')[0] not in ('m2','m3'):
                continue
            if cohort(parameter,comparison_text,row['description']):
                values = extract(row['description']).get(parameter,[])
                if values:
                    by_document[evidence_group(row)].append((values,row))
    votes = Counter()
    evidence = []
    for (group_type, group_id), rows in sorted(by_document.items()):
        provenance=(dict(source_family=group_id,source_sha256s=sorted({r['source_sha256'] for _,r in rows}))
                    if group_type=='family' else dict(source_sha256=group_id))
        values = {v for vs,_ in rows for v in vs}
        # One independent document hash = one vote. Mixed documents abstain.
        if len(values) != 1:
            evidence.append(dict(**provenance,values=sorted(values,key=Decimal),mixed=True,
                positions=[dict(pair_id=r['pair_id'],position_id=r['position_id'],description=r['description'],geometry_evidence=r.get('geometry_evidence')) for _,r in rows]))
            continue
        value = next(iter(values))
        votes[value] += 1
        evidence.append(dict(**provenance, value=value,
            positions=[dict(pair_id=r['pair_id'],position_id=r['position_id'],
                            description=r['description'],geometry_evidence=r.get('geometry_evidence')) for _,r in rows]))
    n = sum(votes.values())
    top = votes.most_common(1)
    # Mixed-document votes are abstentions, but still count against declaring
    # a majority of all eligible documents with relevant observations.
    use = n>=MIN_DOCUMENTS and bool(top) and top[0][1]*2>len(by_document)
    unique_mode=bool(top) and list(votes.values()).count(top[0][1])==1
    return dict(status='HISTORICAL_MAJORITY_SCENARIO' if use else 'HISTORICAL_PLURALITY_REVIEW' if unique_mode and n>=MIN_DOCUMENTS else 'NO_MAJORITY',
                value=top[0][0] if use else None, suggested_value=top[0][0] if unique_mode and n>=MIN_DOCUMENTS else None, assumption=bool(use),
                votes=dict(votes), documents_with_evidence=len(by_document),
                voting_documents=n, mixed_documents=len(by_document)-n,
                evidence=evidence)


def observations(db, expected_sha):
    raw=Path(db).read_bytes()
    if digest(raw)!=expected_sha.lower():
        raise ValueError('Donor database SHA mismatch')
    with closing(sqlite3.connect(':memory:')) as con:
        con.deserialize(raw)
        con.execute('PRAGMA trusted_schema=OFF')
        con.execute('PRAGMA query_only=ON')
        con.row_factory=sqlite3.Row
        if con.execute('PRAGMA quick_check').fetchall()[0][0]!='ok':
            raise ValueError('Donor database integrity failure')
        src=[dict(r) for r in con.execute('SELECT pair_id,sha256,status FROM donor_source')]
        counts=Counter(r['sha256'] for r in src)
        eligible={r['pair_id']:r['sha256'] for r in src if r['status'] in ALLOWED and counts[r['sha256']]==1}
        families={}
        if con.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='reference_source_family'").fetchone():
            families={r['pair_id']:r['family_id'] for r in con.execute('SELECT pair_id,family_id FROM reference_source_family')}
        return [dict(r,source_sha256=eligible[r['pair_id']],**({'source_family':families[r['pair_id']]} if families.get(r['pair_id']) else {})) for r in con.execute(
            'SELECT pair_id,position_id,description,unit_raw,quantity,element_no,ordinal FROM positions ORDER BY pair_id,position_id')
            if r['pair_id'] in eligible and r['description']]


def run(db, expected_sha, requests, source_dir=None):
    if not isinstance(requests,list) or not requests:
        raise ValueError('Nonempty technology request list required')
    source=observations(db,expected_sha)
    proxies=[]
    if source_dir is not None:
        from estimate.agent_technology_geometry import width_proxies
        proxies=width_proxies(source,source_dir)
        families={r['pair_id']:r['source_family'] for r in source if r.get('source_family')}
        for row in proxies:
            if row['pair_id'] in families:row['source_family']=families[row['pair_id']]
    results=[]; seen=set()
    for req in requests:
        ident=req['source_locator']; text=req['source_text']; parameter=req['parameter']
        if not isinstance(ident,str) or not ident.strip() or not isinstance(text,str) or not text.strip():
            raise ValueError('Source locator and source text required')
        if parameter not in (*PARAMETERS,'soil_category') or (ident,parameter) in seen:
            raise ValueError('Unknown or duplicate technology request')
        context=req.get('context_text','')
        if not isinstance(context,str):
            raise ValueError('Invalid context text')
        seen.add((ident,parameter))
        results.append(dict(source_locator=ident,source_text=text,parameter=parameter,
                            context_locator=req.get('context_locator'),context_text=context,
                            **resolve_one(text,parameter,source,proxies,context)))
    return dict(schema=POLICY,database_sha256=expected_sha.lower(),
                policy=dict(minimum_documents=MIN_DOCUMENTS,strict_majority=True,
                            soil_source_only=True,automatic_geometry_change=False),
                width_proxy_observations=len(proxies),rows=results,production_approved=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('db','requests','output'):
        p.add_argument('--'+name,type=Path,required=True)
    p.add_argument('--sha256',required=True)
    p.add_argument('--source-dir',type=Path)
    a=p.parse_args()
    raw=a.requests.read_bytes()
    report=run(a.db,a.sha256,json.loads(raw.decode('utf-8-sig')),a.source_dir)
    report['requests_sha256']=digest(raw)
    with a.output.open('x',encoding='utf-8') as f:
        json.dump(report,f,ensure_ascii=False,indent=2)

if __name__=='__main__':
    main()
