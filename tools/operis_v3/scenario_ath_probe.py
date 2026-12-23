"""Opt-in full-scope mixed-price ATH format probe; never a project total."""
import argparse
import hashlib
import json
import re
import sys
import tempfile
from collections import defaultdict
from decimal import Decimal as D, localcontext
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from estimate.agent_donor_apply import inspect, parts
from native_full_pricing import (calculate, a, total, unit_money, summary,
                                 markup_defs, kz_group_record, is_percent)
from operis_pricing import dec, sha, native_observations
from audit_percent_links import read_links, audit

PREFIX = 'BRAK WYCENY - '


def require(ok, message):
    if not ok:
        raise ValueError(message)


def section(name, fields):
    return '\r\n'.join(['[' + name + ']', *(k+'='+v for k,v in fields.items()), '', ''])


def measurement_payload(body):
    """Preserve the measurement records, not framing line endings."""
    return body.replace('\r\n','\n').replace('\r','\n').strip('\n')


def measurement_section(body):
    # Norma STANDARD 5.17.400.5 consumes the first following RMS when
    # PRZEDMIAR lacks a blank terminating line. Preserve formulas verbatim.
    return '[PRZEDMIAR]\r\n'+measurement_payload(body).replace('\n','\r\n')+'\r\n\r\n'


def render(source, book):
    """Use the shared calculator. Preserve all BOQ fields except review label.

    Shared priced/blocked masters are split in this experimental file only.
    Norma may merge them on import or recalculate zero placeholders; the
    native acceptance gate is therefore mandatory, even if readback passes.
    """
    source=Path(source)
    raw=source.read_bytes()
    source_sha=hashlib.sha256(raw).hexdigest()
    with localcontext() as ctx:
        ctx.prec=80
        old_m, old_p, _=inspect(raw)
        doc, identities, prices, calc=calculate(source,book,scenario=True)
        require(calc['source_sha256']==source_sha,'Source changed')
        byid={r['id']:r for r in calc['rows']}
        require(list(byid)==list(old_p),'Position order mismatch')
        priced={i for i,r in byid.items() if r['status']=='PRICED_TRIAL'}
        require(bool(priced),'No fully priced scenario positions')
        blocked=set(old_p)-priced
        require(not any(PREFIX in p['fields']['na'] for p in old_p.values()),'Already annotated position')
        policy=calc['policy']; grouped=dec(policy['kz'])>0
        usage=defaultdict(set)
        for ident,pos in old_p.items():
            for ref,_ in pos['links']:
                usage[ref].add(ident in priced)
        next_ref=max(map(int,old_m),default=0)
        mapping={}; split={}
        for ref in old_m:
            if usage[ref]=={True,False}:
                next_ref+=1; split[ref]=str(next_ref)
            for state in usage[ref]:
                mapping[ref,state]=split.get(ref,ref) if state else ref
        amounts=defaultdict(D); values=defaultdict(D); masters={}; link_fields={}
        for ident,pos in old_p.items():
            active=ident in priced; row=byid[ident]; q=dec(row['quantity'])
            calc_links={l['id']:l for l in row['links']}
            for ref,original in pos['links']:
                new_ref=mapping[ref,active]; fields=dict(original)
                masters[new_ref]=(ref,active)
                l=calc_links[fields['id']]; qty=dec(fields['il'])
                if active:
                    if grouped and l['kind']=='percent':
                        qty=total(dec(calc_links[x]['il'])*calc_links[x]['rate'] for x in l['base_members'])*l['norm']/100
                        fields.update(il=a(qty),ij=a(qty/q)+'\t'+a(qty))
                    fields.update(wa=a(l['value']),wb=a(l['value']+l['kz']+l['kp']+l['z']),
                                  kj=a(unit_money(l['value']/q)))
                    values[new_ref]+=l['value']
                amounts[new_ref]+=qty
                link_fields[ident,fields['id']]=(new_ref,fields)
        # Preserve unused masters as unpriced observations.
        for ref in old_m:
            if not usage[ref]:masters[ref]=(ref,False)
        title=f'PROBA - WYCENA SCENARIUSZOWA {len(priced)}/{len(old_p)} - NIE WARTOSC INWESTYCJI'
        d,kz,kp,z=(calc[k] for k in ('direct','kz','kp','z'))
        output=[]; current=None
        for name,fields,body in parts(raw):
            if name=='KOSZTORYS ATHENASOFT':
                fields=dict(fields,nan=title,wan='PLN',wbn='PLN\tzł',wk=a(calc['partial_net']),
                    na='Koszty zakupu\tKoszty pośrednie\tZysk',wn='\t'.join(a(total(x)) for x in (kz,kp,z)))
                output += [section(name,fields), '\r\n'.join(['[PODSUMOWANIE]','wa=',*summary(d,kz,kp,z,policy,True),'','']),
                           '\r\n'.join(markup_defs(policy))+'\r\n']
                for new_ref,(ref,active) in sorted(masters.items(),key=lambda x:int(x[0])):
                    m=dict(old_m[ref]); pct=is_percent(m)
                    rate=prices.get(ref,D(0)) if active and not pct else D(0)
                    ce=D(1) if active and grouped and pct else rate
                    m.update(ce=a(ce)+'\t\t\t\t\t0\t\t',cw=a(rate)+('\t\t' if pct else '\tPLN\t')+a(rate),
                             wa=a(values[new_ref]),il=a(amounts[new_ref]))
                    m.pop('kz5',None)
                    if active and grouped and m['ty'] in ('M\t0','M\t1'):
                        m['kz5']=kz_group_record(policy['kz'],amounts[new_ref],pct)
                    output.append(section('RMS ZEST '+new_ref,m))
            elif name.startswith('RMS ZEST '):
                continue
            elif name=='POZYCJA':
                current=fields['id']; row=byid[current]; q=dec(row['quantity']); fields=dict(fields)
                if current in priced:
                    vectors=[row[k] for k in ('direct','kz','kp','z')]
                    un=[[unit_money(x/q) for x in v] for v in vectors]
                    nets=[total(x) for x in zip(*un)]
                    fields.update(kj='\t'.join(a(x) for x in un[0]),cj=a(total(nets))+'\t\t'+'\t'.join(a(x) for x in nets),
                                  wn='\t'.join(a(total(v)) for v in vectors[1:]),wcn='1\t1\t1\t1\t1\t1\t1\t1')
                    output += [section(name,fields),'\r\n'.join(['[PODSUMOWANIE]','wa=',*summary(*vectors,policy,True),'pr=2',*summary(*un,policy,True,unit=True),'',''])]
                else:
                    fields['na']=PREFIX+fields['na'];output.append(section(name,fields))
            elif name=='PRZEDMIAR':
                output.append(measurement_section(body))
            elif re.fullmatch(r'RMS \d+',name):
                ref,fields=link_fields[current,fields['id']]
                output.append(section('RMS '+ref,fields))
            else:
                raise ValueError('Unsupported section: '+name)
        data=''.join(output).encode('cp1250')
        # Independent reader + percent topology + amount check. The native UI
        # must independently confirm the same behavior and preserve split refs.
        with tempfile.TemporaryDirectory() as tmp:
            dest=Path(tmp)/'probe.ath';dest.write_bytes(data)
            got=native_observations(dest)['positions']; links=read_links(dest)
            require(len(got)==len(doc['positions']),'Readback position count changed')
            for before,after in zip(doc['positions'],got):
                ident=before['id']; active=ident in priced
                require(all(before[k]==after[k] for k in ('id','pd','pd5','quantity','unit')),'Readback position identity changed')
                require(after['description']==('' if active else PREFIX)+before['description'],'Readback description changed')
                require(len(before['links'])==len(after['links']),'Readback link count changed')
                for b,c,l,(_,orig) in zip(before['links'],after['links'],links[ident],old_p[ident]['links']):
                    require(l['id']==orig['id'],'Readback local identity changed')
                    ref,expected=link_fields[ident,l['id']]
                    require(c['ref']==ref and c['resource']==b['resource'],'Readback resource identity changed')
                    require(all(c[k]==expected.get(k,'') for k in ('nz','np','op','il','ij')),'Readback norm/topology changed')
                    require(dec(l['value'])==dec(expected.get('wa','0')),'Readback value changed')
            topology=audit(dest)
            require(not topology['issues'] and all(D(r.get('difference','0'))==0 for r in topology['rows']),'Readback percent calculation failed')
            actual_parts=parts(data)
            require([measurement_payload(body) for n,_,body in actual_parts if n=='PRZEDMIAR']==[measurement_payload(body) for n,_,body in parts(raw) if n=='PRZEDMIAR'],'Measurement changed')
            require(all(body.endswith('\r\n\r\n') for n,_,body in actual_parts if n=='PRZEDMIAR'),'Missing native measurement separator')
            actual_m={n.split()[-1]:f for n,f,_ in actual_parts if n.startswith('RMS ZEST ')}
            require(set(actual_m)==set(masters),'Master set changed')
            for ref,m in actual_m.items():
                require(D(m['il'].replace(',','.'))==amounts[ref] and D(m['wa'].replace(',','.'))==values[ref],'Master amounts changed')
        require(sha(source)==source_sha,'Source changed')
        report=dict(schema='operis.scenario-ath-probe.v1',source_sha256=source_sha,
                    output_sha256=hashlib.sha256(data).hexdigest(),priced_positions=len(priced),total_positions=len(old_p),
                    blocked_position_ids=[i for i in old_p if i in blocked],partial_net=str(calc['partial_net']),
                    project_total=None,shared_master_splits=split,native_acceptance='REQUIRED',production_approved=False,
                    warning='Native Norma may merge duplicate resource identities or recalculate. Zero is an unresolved placeholder, not a quoted price. The displayed sum is partial/scenario only.')
        return data,report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for key in ('source','book','delivery','output','report'):
        p.add_argument('--'+key,type=Path,required=True)
    a0=p.parse_args()
    delivery=json.loads(a0.delivery.read_text(encoding='utf-8-sig'))
    require(delivery.get('state')=='SCENARIO_VALUATION_REPORT_ONLY' and delivery.get('scenario_book_sha256')==sha(a0.book)
        and delivery.get('source_sha256')==sha(a0.source),'Probe must bind completed scenario delivery')
    data,report=render(a0.source,json.loads(a0.book.read_text(encoding='utf-8-sig')))
    require(report['priced_positions']==delivery['priced_positions'] and report['total_positions']==delivery['total_positions']
            and D(report['partial_net'])==D(delivery['partial_net']),'Delivery/probe calculation mismatch')
    require(a0.output.name.startswith('PROBA_MIXED_') and a0.output.suffix.lower()=='.ath','Use explicit probe filename')
    require(a0.output.resolve()!=a0.report.resolve() and not a0.output.exists() and not a0.report.exists(),'New distinct outputs required')
    with a0.output.open('xb') as f:f.write(data)
    try:
        with a0.report.open('x',encoding='utf-8') as f:json.dump(report,f,ensure_ascii=False,indent=2)
    except BaseException:
        a0.output.unlink(missing_ok=True);raise
    print(json.dumps(report,ensure_ascii=False))

if __name__=='__main__':main()
