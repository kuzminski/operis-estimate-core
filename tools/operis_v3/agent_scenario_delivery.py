"""Value a donor ATH without claiming native catalogue restoration.

The full ATH stays unpriced until mixed-price native behavior is qualified.
Amounts are scenario results only, in JSON/CSV; missing prices never become zero.
"""
import argparse
import csv
import json
from collections import Counter
from decimal import Decimal, localcontext
from pathlib import Path

from agent_price_workflow import validate_profile
from native_full_pricing import calculate, inventory
from native_price_match import match
from native_job_resume import material_check
from operis_pricing import sha, dec


def read(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def write(path, obj):
    with path.open('x', encoding='utf-8') as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, default=str)


def deliver(source, donor_report, selection, library, scope, profile, out):
    source=Path(source); out=Path(out)
    data=source.read_bytes(); source_sha=sha(source)
    donor_hash=sha(donor_report); selection_hash=sha(selection)
    donor=read(donor_report); selected=read(selection)
    if donor.get('output_sha256')!=source_sha or scope.get('restored_sha256')!=source_sha:
        raise ValueError('Scenario scope/report must bind donor ATH')
    if scope.get('donor_report_sha256')!=donor_hash or scope.get('draft_sha256')!=selected.get('ath_sha256'):
        raise ValueError('Scenario scope must bind donor report and handoff')
    if donor.get('schema')!='operis.donor-apply.v1' or donor.get('prices_included') is not False:
        raise ValueError('Expected unpriced donor report')
    p=validate_profile(profile)
    book, prices=match(source,library,p['region'],p['valuation_date'])
    book['policy']=p['policy']
    doc, _, _=inventory(source)
    actual={r['id']:r for r in doc['positions']}
    expected={str(r['ath_position']):r for r in selected['rows']}
    if len(expected)!=len(selected['rows']) or set(actual)!=set(expected) or donor.get('positions')!=len(actual):
        raise ValueError('Scenario source scope IDs do not reconcile')
    for ident,row in actual.items():
        ref=expected[ident]; unit=ref['native_unit']
        if row['description']!=ref['description'] or dec(row['quantity'])!=dec(ref['quantity']) or row['unit']!=[unit['raw_unit'],unit['unit_code']]:
            raise ValueError('Scenario position identity changed: '+ident)
    specs=scope.get('positions',{})
    if not isinstance(specs,dict) or set(specs)-set(actual):
        raise ValueError('Unknown scenario scope position')
    trace={str(r['position_id']):r for r in donor['trace']}
    if len(trace)!=len(donor['trace']) or set(trace)-set(actual):
        raise ValueError('Invalid donor trace')
    if donor.get('rms_positions')!=sum(bool(r['links']) for r in actual.values()) or set(donor.get('unseeded_positions',[]))!={i for i,r in actual.items() if not r['links']}:
        raise ValueError('Donor RMS coverage mismatch')
    tasks=[]; source_gaps=set(); graph=selected.get('agent_scope_graph')
    locators={i:str(r['page'])+':'+r.get('measurement',{}).get('source_locator',r['locator']) for i,r in expected.items()}
    if graph is not None:
        if set(graph)!=set(locators.values()):raise ValueError('Invalid source scope graph')
        for loc,g in graph.items():
            if g.get('complete') is not True or g.get('gaps') or g.get('unresolved') or set(g.get('required',[]))!=set(g.get('covered',[])) or not g.get('required'):
                source_gaps.add(loc)
    else:
        # Legacy selections lack the source graph; do not claim a whole-job total.
        source_gaps.update(locators.values())
    for loc in sorted(source_gaps):tasks.append(dict(task='REVIEW_SOURCE_SCOPE',source_key=loc))
    for ident,row in actual.items():
        spec=specs.get(ident,{})
        if not isinstance(spec,dict):raise ValueError('Invalid scenario scope review')
        issues=material_check({'observed_rms':row['links']},spec.get('required_materials',[]))
        reason=spec.get('reason')
        complete=spec.get('scope_complete') is True and isinstance(reason,str) and bool(reason.strip()) and not issues
        if ident in trace and trace[ident].get('scope_complete') is not True:
            closure=spec.get('scope_completion_reason')
            complete=complete and isinstance(closure,str) and bool(closure.strip())
        book['engineering_review'][ident]=dict(scope_complete=complete,reason=reason)
        for issue in issues:tasks.append(dict(position_id=ident,task='RESELECT_MATERIAL',**issue))
    with localcontext() as ctx:
        ctx.prec=80
        _,_,_,calc=calculate(source,book,scenario=True)
        rows=[]; partial=Decimal(0)
        for row in calc['rows']:
            ident=row['id']; priced=row['status']=='PRICED_TRIAL'
            value=sum(row['net'],Decimal(0)) if priced else None
            if priced:partial+=value
            else:
                for issue in row['issues']:tasks.append(dict(position_id=ident,task='RESOLVE_SCENARIO',reason=issue))
            rows.append(dict(position_id=ident,source_locator=locators[ident],description=row['description'],quantity=row['quantity'],unit=row['unit'],
                status='PRICED_SCENARIO' if priced else 'REVIEW',net=value,
                origin=trace.get(ident,{}).get('mode','PREEXISTING_RMS_NOT_REQUALIFIED'),issues=row['issues']))
        priced=sum(r['net'] is not None for r in rows)
        if partial!=calc['partial_net']:raise ValueError('Scenario subtotal reconciliation failure')
        if sha(source)!=source_sha:raise ValueError('Source changed')
        result=dict(state='SCENARIO_VALUATION_REPORT_ONLY',priced_positions=priced,total_positions=len(rows),net=None,
            partial_net=partial if priced else None,scenario_net=partial if priced==len(rows) and not source_gaps else None,
            tasks=tasks,task_counts=dict(Counter(t['task'] for t in tasks)),rows=rows,source_sha256=source_sha,
            donor_report_sha256=donor_hash,selection_sha256=selection_hash,profile=p,native_ui_acceptance='REQUIRED_FOR_PRICED_ATH',
            production_approved=False,full_handoff='PROBA_DONOR_UNPRICED_FULL.ath',priced_ath=None,
            note='Scenario amounts only. The ATH contains all positions without prices. No native catalogue restoration or full project total is claimed.')
    if sha(source)!=source_sha or sha(donor_report)!=donor_hash or sha(selection)!=selection_hash:
        raise ValueError('Source changed')
    calc['scenario_net']=result['scenario_net']; calc['net']=None
    with (out/result['full_handoff']).open('xb') as f:f.write(data)
    if sha(out/result['full_handoff'])!=source_sha:raise ValueError('ATH copy changed')
    write(out/'scenario-pricing.json',calc)
    write(out/'scenario-book.json',book)
    result['scenario_book_sha256']=sha(out/'scenario-book.json')
    write(out/'scenario-price-matches.json',prices)
    with (out/'scenario-valuation.csv').open('x',encoding='utf-8-sig',newline='') as f:
        w=csv.writer(f,delimiter=';'); w.writerow(['position_id','source_locator','description','quantity','unit','status','scenario_net','origin','issues'])
        for r in rows:w.writerow([r['position_id'],r['source_locator'],r['description'],r['quantity'],r['unit'][0],r['status'],r['net'],r['origin'],' | '.join(r['issues'])])
    write(out/'delivery.json',result)
    return result


def main():
    a=argparse.ArgumentParser(description=__doc__)
    for key in ('source','donor-report','selection','library','scope','profile','output-dir'):
        a.add_argument('--'+key,type=Path,required=True)
    p=a.parse_args()
    r=deliver(p.source,p.donor_report,p.selection,read(p.library),read(p.scope),read(p.profile),p.output_dir)
    print(json.dumps({k:r[k] for k in ('state','priced_positions','total_positions','partial_net','scenario_net')},default=str))

if __name__=='__main__':main()
