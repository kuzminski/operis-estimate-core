"""Compact completion artifacts derived from recorded agent decisions and calculation.

This module never selects technology, approves a price, or calculates money.
"""
from collections import defaultdict
from copy import deepcopy


def scope_from_trace(template, donor):
    if (template['restored_sha256'] != donor['output_sha256']
            or donor.get('schema') != 'operis.donor-apply.v1'
            or donor.get('prices_included') is not False):
        raise ValueError('Scope template/donor mismatch')
    result=deepcopy(template)
    positions=result['positions']
    trace={str(t['position_id']):t for t in donor['trace']}
    unseeded=set(donor['unseeded_positions'])
    if (len(trace)!=len(donor['trace']) or set(trace)-set(positions)
            or set(trace)&unseeded or unseeded-set(positions)
            or len(positions)!=donor['positions']):
        raise ValueError('Invalid donor scope coverage')
    for ident,t in trace.items():
        if t.get('scope_complete') is not True:
            continue
        fields=[t.get(k) for k in ('reason','scope_evidence','review_note')]
        if not all(isinstance(v,str) and v.strip() for v in fields) or not t.get('resources'):
            raise ValueError('Complete donor declaration lacks evidence')
        positions[ident].update(scope_complete=True,
            reason='Agent donor declaration: '+fields[0]+' | Scope evidence: '+fields[1]+' | Review note: '+fields[2])
    return result


def completion_queue(delivery, calculation, price_packet):
    """Prioritize unresolved shared resource rates by blocked operation impact.

    A row with exactly one missing rate and no other issue is a potential
    one-decision unlock, not a promise of qualification after repricing.
    """
    if not (delivery['source_sha256']==calculation['source_sha256']==price_packet['source']['ath_sha256']):
        raise ValueError('Completion inputs refer to different ATHs')
    rows={str(r['id']):r for r in calculation['rows']}
    delivered={str(r['position_id']):r for r in delivery['rows']}
    if (len(rows)!=len(calculation['rows']) or len(delivered)!=len(delivery['rows'])
            or set(rows)!=set(delivered) or len(rows)!=delivery['total_positions']):
        raise ValueError('Completion position coverage mismatch')
    rate_rows={str(r['ref']):r for r in price_packet['queue']}
    if len(rate_rows)!=len(price_packet['queue']):
        raise ValueError('Duplicate price queue reference')
    affected=defaultdict(set); unlocks=defaultdict(set)
    position_tasks=[]; priced=0; rms=0; price_only=0
    for ident,r in rows.items():
        d=delivered[ident]
        if bool(r['links']):rms+=1
        issues=list(dict.fromkeys(r['issues']))
        good=r['status']=='PRICED_TRIAL'
        if good!=(d['status']=='PRICED_SCENARIO') or good==bool(issues):
            raise ValueError('Completion calculation/delivery status mismatch')
        if good:
            priced+=1
            continue
        missing=sorted({i.split(':',1)[1] for i in issues if i.startswith('MISSING_PRICE:')})
        other=[i for i in issues if not i.startswith('MISSING_PRICE:')]
        if set(missing)-set(rate_rows):
            raise ValueError('Missing rate absent from bound price packet')
        if not other and missing:price_only+=1
        for ref in missing:
            affected[ref].add(ident)
            if not other and len(missing)==1:unlocks[ref].add(ident)
        position_tasks.append(dict(position_id=ident,source_locator=d['source_locator'],
            description=d['description'],quantity=d['quantity'],unit=d['unit'],origin=d['origin'],
            missing_price_refs=missing,engineering_or_format_issues=other,
            action=('RECONSTRUCT_RMS' if 'SCENARIO_RMS_MISSING' in other else
                    'REVIEW_SCOPE_OR_RMS' if other else 'RESOLVE_RESOURCE_PRICES')))
    if priced!=delivery['priced_positions']:
        raise ValueError('Completion priced count mismatch')
    prices=[]
    for ref,ids in affected.items():
        row=rate_rows[ref]
        prices.append(dict(ref=ref,identity=row['identity'],candidate_status=row['status'],
            candidate_count=len(row['candidates']),affected_positions=sorted(ids),
            single_rate_unlock_positions=sorted(unlocks[ref]),
            action='REVIEW_BOUND_PRICE_PACKET_OR_OBTAIN_EVIDENCED_QUOTE'))
    prices.sort(key=lambda r:(-len(r['single_rate_unlock_positions']),-len(r['affected_positions']),r['ref']))
    return dict(schema='operis.completion-queue.v1',source_sha256=delivery['source_sha256'],
        counts=dict(total_positions=len(rows),rms_positions=rms,priced_positions=priced,
            blocked_positions=len(rows)-priced,price_only_blocked_positions=price_only,
            missing_shared_rates=len(prices),source_scope_tasks=sum(t['task']=='REVIEW_SOURCE_SCOPE' for t in delivery['tasks'])),
        shared_rate_tasks=prices,position_tasks=position_tasks,
        source_scope_tasks=[t for t in delivery['tasks'] if t['task']=='REVIEW_SOURCE_SCOPE'],
        additional_tasks=[t for t in delivery['tasks'] if t['task'] not in ('REVIEW_SOURCE_SCOPE','RESOLVE_SCENARIO')],
        project_total=None,production_approved=False)
