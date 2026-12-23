"""Compile private printed-RMS evidence into standard INDIVIDUAL_SCENARIO decisions.

The agent selects the comparable operation, resource identity and applicable
effective norm. The existing apply-donors stage reopens the original ATH or
DBF, calculates the quantities and writes the genuine trial ATH. Never turn
a PDF into a native catalogue donor.
"""
import argparse
import json
import re
from collections import Counter
from decimal import Decimal, localcontext
from pathlib import Path

from estimate.agent_donor_v2 import digest, display_unit, norm, read_target, tokens
from estimate.agent_price_resources import UNITS

SCHEMA='operis.pdf-scenario-map.v1'
PERCENT='DISPLAYED_M_BASE_RECONCILED_TOPOLOGY_REVIEW'
SAFE_EXPRESSIONS={'NO_PRINTED_EXPRESSION','DISPLAY_ROUNDING_RECONCILED'}
SEVERE={'QUANTITY_MISMATCH','RMS_SIGNATURE_MISMATCH','UNCLASSIFIED_PRINT_LINES','NO_PRINTED_RMS'}
CODE=re.compile(r'[0-9A-Za-z_./-]{1,64}')
DECIMAL=re.compile(r'\d+(?:[.,]\d+)?')


def require(ok,message):
    if not ok:raise ValueError(message)


def clean(text):
    require(isinstance(text,str) and text.strip() and not any(ord(c)<32 for c in text),'Missing or unsafe review text')
    return text.strip()


def positive(text):
    require(isinstance(text,str) and DECIMAL.fullmatch(text),'Expected printed positive decimal')
    n=Decimal(text.replace(',','.'))
    require(n>0 and n.as_tuple().exponent>=-12,'Unsupported norm precision or quantity')
    return n


def read_json(raw):
    return json.loads(raw)


def reference_rows(raw):
    doc=read_json(raw)
    require(doc.get('schema')=='operis.pdf-rms-reference.v1','Unsupported reference schema')
    hashes=doc.get('source_sha256',{})
    require(set(hashes)=={'ath','boq','blind','priced'} and all(isinstance(h,str) and re.fullmatch(r'[0-9a-f]{64}',h) for h in hashes.values()),'Missing reference source binding')
    require(doc.get('summary',{}).get('normative_verified')==0 and doc['summary'].get('prices_imported')==0,'Unexpected reference classification')
    rows=doc['positions']
    result={str(r['position']):r for r in rows}
    require(len(result)==len(rows) and list(result)==[str(i) for i in range(1,len(rows)+1)],'Nonunique or nonsequential reference positions')
    return result,hashes


def name_text(row):
    # Display only; name equivalence is a separate engineering decision.
    return ' '.join(x for x in row['name_parts'] if x.strip() and not re.fullmatch(r'[\d.,+*=\s]+',x)).strip()


def row_type(row):
    return 'P' if row['type']=='M' and row['unit']=='%' else row['type']


def match(target_raw, reference_raw, limit=8):
    require(1<=limit<=30,'Limit must be 1..30')
    refs,_=reference_rows(reference_raw)
    out={}
    for t in read_target(target_raw):
        if t['existing_rms']:continue
        hits=[]
        target_basis=tuple(norm(t[k]) for k in ('catalog_type','catalog_no','position_no'))
        tt=tokens(t['description'])
        for n,r in refs.items():
            src=r['ath']; b=src['basis']
            if display_unit(t['unit_raw'])!=display_unit(src['unit']):continue
            exact=all(target_basis) and target_basis==tuple(norm(b[i]) for i in (1,3,4))
            same_edition=bool(norm(t['publisher'])) and norm(t['publisher'])==norm(b[0])
            words=tokens(src['description'])
            sim=len(tt&words)/max(1,len(tt|words))
            if not exact and sim<.35:continue
            hits.append((int(exact),int(same_edition),sim,int(n),dict(reference_position=n,
                description=src['description'],basis=b,quantity=src['quantity'],unit=src['unit'],
                exact_basis=exact,same_edition=same_edition,lexical_similarity=round(sim,6),
                issues=r['issues'],printed_rms=len(r['blind']['rows']))))
        hits.sort(key=lambda h:(-h[0],-h[1],-h[2],h[3]))
        out[t['position_id']]=dict(target=t,candidates=[h[4] for h in hits[:limit]])
    return dict(schema='operis.pdf-scenario-match.v1',target_sha256=digest(target_raw),reference_sha256=digest(reference_raw),
        rows=out,mapping_template=dict(schema=SCHEMA,target_sha256=digest(target_raw),
            reference_sha256=digest(reference_raw),positions={}))


def mapped(target_raw, reference_raw, mapping_raw):
    refs,hashes=reference_rows(reference_raw)
    m=read_json(mapping_raw)
    require(m.get('schema')==SCHEMA and m.get('target_sha256')==digest(target_raw) and
        m.get('reference_sha256')==digest(reference_raw),'Stale reference mapping')
    targets={r['position_id']:r for r in read_target(target_raw)}
    require(isinstance(m['positions'],dict) and set(m['positions'])<=set(targets),'Unknown target mapping')
    selected={}
    for ident,choice in m['positions'].items():
        require(isinstance(choice,dict) and set(choice)=={'reference_position','reason'},'Invalid mapping fields')
        r=refs.get(str(choice['reference_position'])); t=targets[ident]
        require(r is not None and not t['existing_rms'],'Unknown reference or existing target RMS')
        require(display_unit(r['ath']['unit'])==display_unit(t['unit_raw']),'Reference/target unit mismatch; use separate engineering conversion')
        selected[ident]=(t,r,clean(choice['reason']))
    return selected,hashes


def signature(row):
    return row['type'],row['code'],row['unit'],positive(row['displayed_norm'])


def position_blockers(ref):
    a=ref['blind']; b=ref['priced_reference']; issues=set(ref['issues'])&SEVERE
    if a['notes'] or b['notes']:issues.add('UNCLASSIFIED_PRINT_LINES')
    if not a['rows']:issues.add('NO_PRINTED_RMS')
    try:
        if [signature(r) for r in a['rows']]!=[signature(r) for r in b['rows']]:
            issues.add('RMS_SIGNATURE_MISMATCH')
        if Decimal(ref['ath']['quantity'])!=Decimal(ref['boq']['quantity']) or Decimal(ref['ath']['quantity'])!=Decimal(a['quantity']):
            issues.add('QUANTITY_MISMATCH')
    except (ValueError,ArithmeticError,KeyError,TypeError):
        issues.add('INVALID_PRINTED_NUMERIC_EVIDENCE')
    return sorted(issues)


def row_blockers(ref,row):
    issues=position_blockers(ref)
    if not CODE.fullmatch(row['code'] or ''):issues.append('NO_EXACT_PRINTED_CODE')
    typ=row_type(row)
    if typ not in ('R','M','S','P') or (typ=='P')!=(row['unit']=='%'):
        issues.append('UNSUPPORTED_RESOURCE_KIND')
    if not row.get('name_print_agreement'):issues.append('PRINTED_NAME_CONFLICT')
    if typ=='P':
        if row.get('percentage_arithmetic')!=PERCENT or sum(row_type(x)=='P' for x in ref['blind']['rows'])!=1:
            issues.append('PERCENTAGE_TOPOLOGY_REVIEW')
    elif row.get('expression_status') not in SAFE_EXPRESSIONS|{'FIXED_TOTAL_CANDIDATE_REVIEW'}:
        issues.append('EXPRESSION_REVIEW')
    elif row.get('expression_status')=='FIXED_TOTAL_CANDIDATE_REVIEW' and typ!='M':
        issues.append('UNSUPPORTED_FIXED_TOTAL')
    if row.get('identity_review') and typ!='P':issues.append('PRINTED_IDENTITY_REVIEW')
    return sorted(set(issues))


def queries(target_raw, reference_raw, mapping_raw):
    selected,_=mapped(target_raw,reference_raw,mapping_raw)
    donor={}; prices={}
    for ident,(_,ref,_) in selected.items():
        dq=[]; pq=[]
        for row in ref['blind']['rows']:
            if row_blockers(ref,row):continue
            typ=row_type(row)
            q=dict(code=row['code'],type=typ,unit_display=row['unit'],reason='Exact printed RMS code; verify full identity and technology')
            if q not in dq:dq.append(q)
            unit_codes=[k for k,v in UNITS.items() if display_unit(v)==display_unit(row['unit'])]
            if typ in ('M','S') and row['code'].isdecimal() and len(row['code'])<=32 and len(unit_codes)==1 and name_text(row):
                q=dict(code=row['code'],type=typ,unit_code=unit_codes[0],description=name_text(row),terms=[],
                    reason='Exact printed RMS code; verify specification, identity and historical period')
                if q not in pq:pq.append(q)
        require(len(dq)<=100 and len(pq)<=100,'Split operation or review more than 100 resource queries')
        if dq:donor[ident]=dict(resources=dq)
        if pq:prices[ident]=pq
    return donor,prices


def candidates(packet,t,printed):
    typ=row_type(printed)
    code=printed['code']; unit=display_unit(printed['unit'])
    hits={}
    def add(identity,locator,source):
        if identity['type']!=typ or identity['code']!=code or display_unit(identity['unit_raw'])!=unit:return
        key=digest(json.dumps(locator,sort_keys=True).encode())
        hits[key]=dict(candidate_id=key,identity=identity,locator=locator,source=source,
            exact_display_name=bool(name_text(printed)) and norm(identity['name'])==norm(name_text(printed)))
    def historic(o,ref):
        rms=[r for r in o['rms'] if r['rms_ref']==ref]
        if len(rms)!=1:return
        r=rms[0]
        if not r['resource_id'] or not r['resource_name'] or not r['resource_unit']:return
        kind={'R\t0':'R','M\t0':'M','S\t0':'S','M\t1':'P'}.get(r['type'],r['type'])
        ident=dict(type=kind,code=r['resource_id'].split('\t')[0],name=r['resource_name'].split('\t')[0],unit_raw=r['resource_unit'])
        add(ident,dict(pair_id=o['pair_id'],donor_position=o['position_id'],rms_ref=ref),
            dict(kind='ORIGINAL_ATH',source_sha256=o['source_sha256']))
    for c in t['candidates']:
        o=c['observation']
        for r in o['rms']:historic(o,r['rms_ref'])
    for group in t.get('resource_candidates',[]):
        for c in group['matches']:historic(c['observation'],c['rms_ref'])
    price=packet.get('price_resources',{})
    for group in price.get('positions',{}).get(t['position_id'],[]):
        for c in group['matches']:
            i=c['identity']
            add(dict(type=i['type'],code=i['resource_id'].split('\t')[0],name=i['name'].split('\t')[0],unit_raw=i['unit_raw']),
                dict(price_locator=c['row']['locator']),dict(kind='SEKOCENBUD_DBF',archive_sha256=price['config']['archive_sha256']))
    return sorted(hits.values(),key=lambda x:(not x['exact_display_name'],x['source']['kind'],x['candidate_id']))


def review(target_raw,reference_raw,mapping_raw,packet_raw):
    selected,hashes=mapped(target_raw,reference_raw,mapping_raw)
    packet=read_json(packet_raw)
    require(packet.get('schema')=='operis.donor-candidates.v1' and packet.get('target_sha256')==digest(target_raw),'Stale donor packet')
    p_rows={r['position_id']:r for r in packet['rows']}
    require(len(p_rows)==len(packet['rows']) and set(selected)<=set(p_rows),'Donor packet coverage mismatch')
    out={}
    for ident,(target,ref,reason) in selected.items():
        t=p_rows[ident]
        require(all(t[k]==target[k] for k in ('position_id','description','unit_raw','quantity_raw','existing_rms')),'Donor target mismatch')
        rows=[]
        for i,row in enumerate(ref['blind']['rows'],1):
            blockers=row_blockers(ref,row)
            hits=[] if blockers else candidates(packet,t,row)
            rows.append(dict(reference_row=str(i),printed_type=row_type(row),printed_code=row['code'],
                printed_name=name_text(row),printed_unit=row['unit'],displayed_norm=row['displayed_norm'],
                expression_status=row.get('expression_status'),percentage_arithmetic=row.get('percentage_arithmetic'),
                blockers=blockers,candidates=hits,
                state='BLOCKED_PRINT_EVIDENCE' if blockers else 'REVIEW_IDENTITIES' if hits else 'MISSING_IDENTITY'))
        out[ident]=dict(reference_position=str(ref['position']),reference_basis=ref['ath']['basis'],
            reference_description=ref['ath']['description'],reference_quantity=ref['ath']['quantity'],
            target_description=target['description'],target_quantity=target['quantity_raw'],target_unit=target['unit_raw'],
            reference_page=ref['blind']['page'],position_issues=ref['issues'],mapping_reason=reason,rows=rows)
    return dict(schema='operis.pdf-scenario-review.v1',target_sha256=digest(target_raw),
        reference_sha256=digest(reference_raw),mapping_sha256=digest(mapping_raw),packet_sha256=digest(packet_raw),
        source_sha256=hashes,positions=out,summary=dict(mapped_positions=len(out),
            printed_rows=sum(len(r['rows']) for r in out.values()),
            rows_with_identity=sum(bool(x['candidates']) for r in out.values() for x in r['rows'])),
        normative_verified=0,prices_approved=0)


def compile_choices(target_raw,reference_raw,mapping_raw,packet_raw,review_raw,decisions_raw):
    # Rebuild the review from the bound sources; do not trust edited candidate IDs.
    fresh=review(target_raw,reference_raw,mapping_raw,packet_raw)
    require(read_json(review_raw)==fresh,'PDF scenario review differs from bound inputs')
    decision=read_json(decisions_raw)
    require(decision.get('review_sha256')==digest(review_raw),'Stale PDF scenario decisions')
    selections=decision['positions']
    require(isinstance(selections,dict) and set(selections)<=set(fresh['positions']),'Unknown PDF scenario target')
    choices={}; audit={}
    for ident,r in fresh['positions'].items():
        d=selections.get(ident)
        if not d:
            audit[ident]=dict(state='DEFERRED',unrepresented_rows=[x['reference_row'] for x in r['rows']])
            continue
        require(set(d)=={'variant_reviewed','scope_complete','reason','scope_evidence','review_note','resources'} and
            d['variant_reviewed'] is True and isinstance(d['scope_complete'],bool),'Explicit engineering review required')
        reason=clean(d['reason']); scope=clean(d['scope_evidence']); caveat=clean(d['review_note'])
        specs=d['resources']
        rows={x['reference_row']:x for x in r['rows']}
        require(isinstance(specs,dict) and set(specs)<=set(rows),'Unknown printed resource row')
        missing=sorted(set(rows)-set(specs),key=int)
        require(not d['scope_complete'] or (not missing and not r['position_issues'] and bool(rows)),
            'Cannot close scope with omitted or conflicting print rows')
        compiled=[]; material_refs={}; pct=None
        for key in sorted(specs,key=int):
            x=rows[key]; pick=specs[key]
            require(not x['blockers'],'Blocked print observation cannot be used')
            require(isinstance(pick,dict) and {'candidate_id','evidence'}<=set(pick)<=
                {'candidate_id','evidence','target_total','percentage_base_review'},'Invalid PDF resource decision')
            hit=[c for c in x['candidates'] if c['candidate_id']==pick['candidate_id']]
            require(len(hit)==1,'Unknown verified identity candidate')
            evidence=clean(pick['evidence']); n=positive(x['displayed_norm'])
            calc='Reuse printed effective scenario norm '+format(n,'f')+' per same displayed operation unit'
            if x['expression_status']=='FIXED_TOTAL_CANDIDATE_REVIEW':
                require(x['printed_type']=='M' and 'target_total' in pick,'Fixed historical total requires current BOQ total')
                total=positive(pick['target_total']); q=positive(r['target_quantity'].split('\t')[0])
                with localcontext() as ctx:
                    ctx.prec=100; n=total/q
                    require(n*q==total and n.as_tuple().exponent>=-12,'Target total not exactly representable')
                calc='Current target total '+format(total,'f')+' / target quantity '+format(q,'f')
            else:
                require('target_total' not in pick,'Unexpected fixed-total override')
            ev=('PDF reference SHA256 '+fresh['reference_sha256']+'; blind PDF SHA256 '+fresh['source_sha256']['blind']+
                '; position '+r['reference_position']+' page '+str(r['reference_page'])+' RMS row '+key+
                '; printed '+x['printed_type']+' '+x['printed_code']+' '+x['printed_unit']+
                ' norm '+x['displayed_norm']+'; mapping: '+r['mapping_reason']+'; engineering: '+evidence)
            spec=dict(hit[0]['locator'],unit_norm=format(n,'f'),calculation=calc,evidence=ev)
            if x['printed_type']=='P':
                require(pct is None and x['percentage_arithmetic']==PERCENT and 'percentage_base_review' in pick,
                    'Explicit single material percentage review required')
                spec['evidence']+='; current material base: '+clean(pick['percentage_base_review'])
                pct=spec
            else:
                require('percentage_base_review' not in pick,'Unexpected percentage review')
                compiled.append(spec)
                if x['printed_type']=='M':material_refs[key]=str(len(compiled))
        if pct is not None:
            all_materials={k for k,x in rows.items() if x['printed_type']=='M'}
            require(bool(material_refs) and set(material_refs)==all_materials,'Percentage requires every printed physical material in current base')
            pct['base_refs']=list(material_refs.values())
            compiled.append(pct)
        if compiled:
            choices[ident]=dict(mode='INDIVIDUAL_SCENARIO',variant_reviewed=True,scope_complete=d['scope_complete'],
                reason=reason,scope_evidence=scope,review_note=caveat,individual_resources=compiled)
        audit[ident]=dict(state='SCENARIO_CHOICES' if compiled else 'DEFERRED',unrepresented_rows=missing,
            scope_complete=d['scope_complete'],selected_resources=len(compiled))
    require(bool(choices),'No actionable PDF scenario decisions')
    return dict(packet_sha256=digest(packet_raw),target_sha256=digest(target_raw),choices=choices,
        pdf_scenario=dict(reference_sha256=digest(reference_raw),mapping_sha256=digest(mapping_raw),
            review_sha256=digest(review_raw),decisions_sha256=digest(decisions_raw),
            source_sha256=fresh['source_sha256'],positions=audit,state='AGENT_SCENARIOS_NOT_NATIVE_NORMS'))


def write(path,obj):
    with path.open('x',encoding='utf-8') as f:json.dump(obj,f,ensure_ascii=False,indent=2)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest='command',required=True)
    for name in ('match','queries','review','compile'):
        s=sub.add_parser(name)
        s.add_argument('--target',type=Path,required=True)
        s.add_argument('--reference',type=Path,required=True)
        if name!='match':s.add_argument('--mapping',type=Path,required=True)
        if name in ('review','compile'):s.add_argument('--packet',type=Path,required=True)
        if name=='compile':
            s.add_argument('--review',type=Path,required=True);s.add_argument('--decisions',type=Path,required=True)
        if name=='queries':
            s.add_argument('--donor-queries',type=Path,required=True);s.add_argument('--price-queries',type=Path,required=True)
        else:s.add_argument('--output',type=Path,required=True)
    a=p.parse_args()
    target=a.target.read_bytes(); ref=a.reference.read_bytes()
    if a.command=='match':write(a.output,match(target,ref));return
    mapping=a.mapping.read_bytes()
    if a.command=='queries':
        d,prices=queries(target,ref,mapping);write(a.donor_queries,d);write(a.price_queries,prices);return
    packet=a.packet.read_bytes()
    if a.command=='review':write(a.output,review(target,ref,mapping,packet));return
    write(a.output,compile_choices(target,ref,mapping,packet,a.review.read_bytes(),a.decisions.read_bytes()))


if __name__=='__main__':main()
