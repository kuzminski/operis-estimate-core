"""Apply reviewed historical RMS to a flat, unpriced wf=5 draft, not a native save."""
import argparse
import json
import re
from collections import Counter, defaultdict
from decimal import Decimal, localcontext
from pathlib import Path

from estimate.agent_donor_legacy import normalize, number, fields, material_identity, absolute_identity
from estimate.agent_donor_v2 import digest, packet

HEADER = re.compile(r'(?m)^\[([^\]\r\n]+)\][ \t]*\r?$')
ZERO = Decimal(0)


def require(condition, message):
    if not condition:
        raise ValueError(message)


def clean(value):
    require(isinstance(value, str) and value.strip() and not any(ord(c) < 32 for c in value), 'Missing or unsafe decision text')
    return value.strip()


def fmt(value):
    return format(value, 'f').replace('.', ',')


def parts(data):
    text = data.decode('cp1250')
    require(text.startswith('[KOSZTORYS ATHENASOFT]') and not re.search(r'(?m)^\s*-\[', text), 'Only flat active wf=5 drafts supported')
    seq = HEADER.split(text)
    require(not seq[0], 'Unexpected ATH prefix')
    return [(name, fields(body), body) for name, body in zip(seq[1::2], seq[2::2])]


def inspect(data):
    header = None
    masters, positions, seen_ids = {}, {}, set()
    current = None
    for name, d, body in parts(data):
        if name == 'KOSZTORYS ATHENASOFT':
            require(header is None and d.get('wf') == '5', 'Expected single wf=5 header')
            header = d
            require(not any(k in d for k in ('wk','wn','na')), 'Priced or markup-bearing header unsupported')
        elif re.fullmatch(r'RMS ZEST \d+', name):
            require(current is None, 'Master after positions')
            ref = name.split()[-1]
            require(ref not in masters, 'Duplicate master')
            require(number(d.get('ce','').split('\t')[0]) == ZERO and number(d.get('cw','').split('\t')[0]) == ZERO and number(d.get('wa','0')) == ZERO, 'Priced master unsupported')
            masters[ref] = d
        elif name == 'POZYCJA':
            ident = d.get('id')
            require(ident and ident not in positions, 'Duplicate/missing position ID')
            require(not any(k in d for k in ('cj','kj','wc','kb')), 'Priced position unsupported')
            current = {'fields':d, 'links':[], 'measurement':[]}
            positions[ident] = current
        elif name == 'PRZEDMIAR':
            require(current is not None, 'Orphan measurement')
            current['measurement'].append(d)
        elif re.fullmatch(r'RMS \d+', name):
            require(current is not None, 'Orphan link')
            ident = d.get('id')
            require(ident and ident not in seen_ids, 'Duplicate/missing link ID')
            seen_ids.add(ident)
            require(number(d.get('wa','0')) == ZERO and number(d.get('wb','0')) == ZERO and number(d.get('kj','0')) == ZERO, 'Priced link unsupported')
            current['links'].append((name.split()[-1],d))
        else:
            raise ValueError('Unsupported ATH section: '+name)
    require(header and header.get('nan') and positions, 'Empty ATH or missing trial title')
    totals=defaultdict(Decimal)
    for pos in positions.values():
        q=number(pos['fields']['ob'].split('\t')[0]); require(q>0,'Nonpositive quantity')
        percent_ids=set()
        for ref,d in pos['links']:
            require(ref in masters,'Dangling master')
            m=masters[ref]; nz=d['nz'].split('\t'); require(len(nz) in (3,4) and number(nz[0])==number(nz[2]) and number(nz[1])==ZERO and (len(nz)==3 or not nz[3]),'Unsupported norm'); n=number(nz[2]); amount=number(d['il'])
            pct=m['ty']=='M\t1' and m['jm'].startswith('%\t')
            if pct:
                require(amount==ZERO and d['np']=='0\t0\t0' and d.get('op')=='M\t0','Bad percent link')
                percent_ids.add(d['id'])
            else:
                require(m['ty'] in ('R\t0','M\t0','S\t0') and amount==q*n and not d.get('op') and len(d['ij'].split('\t'))==2 and all(number(x)==n for x in d['ij'].split('\t')),'Bad absolute link')
            totals[ref]+=amount
        bases=set()
        for ref,d in pos['links']:
            if d['np']!='0\t0\t0':
                match=re.fullmatch(r'1\t0\t(\d+)',d['np'])
                require(match and match[1] in percent_ids and masters[ref]['ty']=='M\t0','Bad percent base')
                bases.add(match[1])
        require(bases==percent_ids,'Empty percent base')
    for ref,m in masters.items():
        require(number(m['il'])==totals[ref],'Master total mismatch')
    return masters, positions, seen_ids


def resource_observation(t,pair_id,position,ref):
    """Resolve only a resource explicitly present in the bound packet."""
    hits={}
    for c in t['candidates']:
        o=c['observation']
        if o['pair_id']==pair_id and o['position_id']==position and any(r['rms_ref']==ref for r in o['rms']):
            hits[(pair_id,position)]=o
    for group in t.get('resource_candidates',[]):
        for c in group['matches']:
            o=c['observation']
            if o['pair_id']==pair_id and o['position_id']==position and c['rms_ref']==ref:
                hits[(pair_id,position)]=o
    require(len(hits)==1,'Unknown resource candidate')
    return next(iter(hits.values()))


def individual_resources(choice,t,paths,price_packet=None):
    """Agent-authored norms, independently verified physical identities.

    Deliberately do not infer productivity or invent catalogue identifiers.
    Each explicit norm is a scenario assumption with its own calculation.
    """
    specs=choice.get('individual_resources')
    require(isinstance(specs,list) and 1<=len(specs)<=100,'Individual calculation needs explicit resource rows')
    resources=[]; identities=set()
    for i,spec in enumerate(specs,1):
        require(isinstance(spec,dict),'Invalid individual resource fields')
        percentage='base_refs' in spec
        if 'price_locator' in spec:
            require(not percentage and set(spec)=={'price_locator','unit_norm','calculation','evidence'} and price_packet is not None,'Invalid price resource decision')
            from estimate.agent_price_resources import resolve
            identity,provenance=resolve(price_packet,t['position_id'],spec['price_locator'])
        else:
            expected={'pair_id','donor_position','rms_ref','unit_norm','calculation','evidence'}
            if percentage:expected.add('base_refs')
            require(set(spec)==expected,'Invalid individual resource fields')
            o=resource_observation(t,spec['pair_id'],spec['donor_position'],spec['rms_ref'])
            require(paths[o['source_sha256']],'Original resource donor not available')
            identity=absolute_identity(paths[o['source_sha256']][0],o,spec['rms_ref'],percentage_only=percentage)
            provenance=dict(identity)
        norm=number(spec['unit_norm'])
        require(norm>0 and norm.as_tuple().exponent>=-12,'Invalid individual unit norm')
        key=(identity['type'],identity['name'],identity['resource_id'],identity['unit_raw'])
        require(key not in identities,'Duplicate individual resource identity')
        identities.add(key)
        resource=dict(identity,ref=str(i),kind='percent' if percentage else 'absolute',unit_norm=str(norm),
                      calculation=clean(spec['calculation']),norm_evidence=clean(spec['evidence']),
                      identity_provenance=provenance,norm_origin='AGENT_INDIVIDUAL_SCENARIO')
        if percentage:
            bases=spec['base_refs']
            require(isinstance(bases,list) and bool(bases) and all(isinstance(b,str) and b.isdecimal() for b in bases)
                    and len(bases)==len(set(bases)),'Invalid explicit percentage base')
            resource['base_refs']=bases
        resources.append(resource)
    percentages=[r for r in resources if r['kind']=='percent']
    require(len(percentages)<=1,'Individual scenario supports one material percentage only')
    if percentages:
        materials={r['ref'] for r in resources if r['kind']=='absolute' and r['type']=='M'}
        require(set(percentages[0]['base_refs'])<=materials,'Percentage base must contain physical materials only')
    return resources


def apply(db, target, expected_sha, packet_path, decisions_path, source_dir, *, price_archive=None):
    data=Path(target).read_bytes()
    with localcontext() as ctx:
        ctx.prec=100
        masters, positions, ids=inspect(data)
        raw_packet=Path(packet_path).read_bytes(); saved=json.loads(raw_packet)
        require(saved['target_sha256']==digest(data),'Target digest mismatch')
        # Recompute the candidate packet rather than trusting edited candidate metadata.
        legacy_limit = 'candidate_limit' not in saved
        if legacy_limit:
            # Preserve the historical fallback for packets generated before limit tracking.
            limit = max(8, max(len(row['candidates']) for row in saved['rows']))
        else:
            limit = saved['candidate_limit']
        fresh = packet(db,target,expected_sha,limit,saved.get('queries'),price_archive=price_archive,price_config=saved.get('price_resources',{}).get('config'),recipe_context='recipe_context' in saved)
        if legacy_limit:
            del fresh['candidate_limit']
        require(fresh==saved,'Candidate packet does not match fresh database/target')
        choices=json.loads(Path(decisions_path).read_bytes())
        require(choices['packet_sha256']==digest(raw_packet),'Decision packet digest mismatch')
        require(choices['target_sha256']==digest(data),'Decision target digest mismatch')
        selected=choices['choices']; require(isinstance(selected,dict) and selected and set(selected)<=set(positions),'Invalid selection IDs')
        rows={r['position_id']:r for r in saved['rows']}
        paths=defaultdict(list)
        for path in sorted(Path(source_dir).iterdir()):
            if path.is_file() and (path.suffix.lower()=='.ath' or path.name.lower().endswith('.ath.bin')):
                paths[digest(path.read_bytes())].append(path)
        master_id=max([int(k) for k in masters] or [0]); link_id=max([int(k) for k in ids] or [0])
        additions={}; new_masters={}; identity_to_ref={}; totals=defaultdict(Decimal); trace=[]
        for ident, choice in selected.items():
            pos=positions[ident]; t=rows[ident]
            require(not pos['links'],'Existing RMS cannot be replaced')
            mode=choice['mode']; require(mode in ('EXACT_OBSERVATION','SCENARIO_ANALOGY','INDIVIDUAL_SCENARIO'),'Unknown decision mode')
            reason=clean(choice['reason']); evidence=clean(choice['scope_evidence']); caveat=clean(choice['review_note'])
            require(choice.get('variant_reviewed') is True,'Explicit variant review required')
            if mode=='INDIVIDUAL_SCENARIO':
                require(isinstance(choice.get('scope_complete'),bool),'Explicit scenario scope required')
                require(not any(k in choice for k in ('unit_conversion','material_total_overrides','material_exclusions','material_replacements','pair_id','donor_position','effective_norms_reason')),'Individual calculation uses resource-level decisions only')
                resources=individual_resources(choice,t,paths,fresh.get('price_resources'))
                q=number(pos['fields']['ob'].split('\t')[0])
                removed=[];conversion=None;origin={}
            else:
                candidates=[c for c in t['candidates'] if c['observation']['pair_id']==choice['pair_id'] and c['observation']['position_id']==choice['donor_position']]
                require(len(candidates)==1,'Unknown candidate')
                c=candidates[0]; o=c['observation']; require(paths[o['source_sha256']],'Original donor not available')
                conversion=choice.get('unit_conversion')
                overrides=choice.get('material_total_overrides',{})
                exclusions=choice.get('material_exclusions',{})
                replacements=choice.get('material_replacements',{})
                require(isinstance(replacements,dict) and isinstance(overrides,dict) and isinstance(exclusions,dict),'Invalid material decisions')
                require(not replacements or mode=='SCENARIO_ANALOGY','Material replacement requires scenario mode')
                require(not set(replacements)&set(exclusions),'Cannot replace an excluded material')
                require(not (set(overrides)&set(exclusions)),'Material cannot be excluded and overridden')
                require(not exclusions or mode=='SCENARIO_ANALOGY','Material exclusion requires scenario mode')
                for why in exclusions.values():clean(why)
                factor=Decimal(1); joint_alias=False; geometry=False
                if t['unit_raw']!=o['unit_raw']:
                    require(mode=='SCENARIO_ANALOGY' and isinstance(conversion,dict),'Unit mismatch requires explicit scenario conversion')
                    require(conversion.get('from')==o['unit_raw'] and conversion.get('to')==t['unit_raw'],'Unit conversion identity mismatch')
                    clean(conversion['evidence'])
                    pair=(o['unit_raw'],t['unit_raw'])
                    factor=number(conversion['factor'])
                    joint_alias=pair==('złącz.\t000','zlacze\t171') and factor==1
                    geometry=pair==('m3\t060','m\t040') and 0<factor<=1 and conversion.get('kind')=='BEDDING_VOLUME_PER_LENGTH'
                    require(joint_alias or geometry,'Unsupported unit conversion')
                    if geometry:
                        source=o['description'].casefold(); target_description=t['description'].casefold()
                        require(('podsyp' in source or 'podłoż' in source) and ('piask' in target_description or 'piasek' in target_description or 'podsyp' in target_description),'Geometry conversion is restricted to bedding')
                        volume=number(conversion['target_volume_m3']); length=number(pos['fields']['ob'].split('\t')[0])
                        require(volume==length*factor,'Geometry conversion does not reconcile to target quantity')
                        clean(conversion['geometry_evidence'])
                else:
                    require(conversion is None,'Unnecessary unit conversion')
                require(not overrides or mode=='SCENARIO_ANALOGY','Material override requires scenario mode')
                if mode=='EXACT_OBSERVATION':
                    require(c['tier']=='EXACT_ID_EDITION_UNIT' and choice.get('scope_complete') is True,'Exact observation requires identity and complete declared scope')
                else:
                    require(isinstance(choice.get('scope_complete'), bool),'Explicit scenario scope required')
                effective_reason=choice.get('effective_norms_reason')
                if effective_reason is not None:
                    require(mode=='SCENARIO_ANALOGY','Effective norms require scenario mode')
                    clean(effective_reason)
                n=normalize(paths[o['source_sha256']][0],o,fixed_materials=mode=='SCENARIO_ANALOGY',allow_effective_norms=effective_reason is not None); q=number(pos['fields']['ob'].split('\t')[0])
                resources=n['resources']
                physical={r['ref'] for r in resources if r['type']=='M' and r['kind']=='absolute'}
                require(set(exclusions)<=physical,'Exclusion is not an absolute material')
                fixed={r['ref'] for r in resources if 'historical_fixed_total' in r}
                require(fixed<=set(overrides)|set(exclusions),'Fixed historical materials require explicit new totals or exclusion')
                removed=[dict(resource=r,reason=exclusions[r['ref']]) for r in resources if r['ref'] in exclusions]
                resources=[r for r in resources if r['ref'] not in exclusions]
                for res in resources:
                    if res['kind']=='percent':
                        res['original_base_refs']=list(res['base_refs'])
                        res['base_refs']=[ref for ref in res['base_refs'] if ref not in exclusions]
                        require(bool(res['base_refs']),'Cannot leave an empty percentage base')
                require(bool(resources),'Cannot remove all resources')
                require(set(overrides)<={r['ref'] for r in resources if r['type']=='M' and r['kind']=='absolute'},'Override is not an absolute material')
                if joint_alias:
                    require(set(overrides)=={r['ref'] for r in resources if r['type']=='M' and r['kind']=='absolute'} and bool(overrides), 'Joint alias requires explicit totals for all physical materials')
                require(set(replacements)<={r['ref'] for r in resources if r['type']=='M' and r['kind']=='absolute'},'Replacement is not an absolute material')
                # Require an explicit target quantity for every replaced material;
                # a different fitting/diameter may have a different requirement.
                require(set(replacements)<=set(overrides),'Replacement requires explicit new material total')
                for res in resources:
                    if res['ref'] in replacements:
                        replacement=replacements[res['ref']]
                        clean(replacement['evidence'])
                        other=resource_observation(t,replacement['pair_id'],replacement['donor_position'],replacement['rms_ref'])
                        require(paths[other['source_sha256']],'Original replacement donor not available')
                        identity=material_identity(paths[other['source_sha256']][0],other,replacement['rms_ref'])
                        require(identity['unit_raw']==res['unit_raw'],'Replacement unit mismatch')
                        require((identity['name'],identity['resource_id'])!=(res['name'],res['resource_id']),'Unchanged replacement identity')
                        res['original_material_identity']={k:res[k] for k in ('name','resource_id','unit_raw')}
                        res.update(name=identity['name'],resource_id=identity['resource_id'],material_replacement=dict(identity,evidence=replacement['evidence']))
                    if geometry and res['kind']=='absolute' and res['ref'] not in overrides:
                        require('unit_norm' in res,'Fixed material requires explicit quantity')
                        res['original_unit_norm']=res['unit_norm']
                        res['unit_norm']=format(number(res['unit_norm'])*factor,'f')
                    if res['ref'] in overrides:
                        override=overrides[res['ref']]; total=number(override['total'])
                        clean(override['evidence']); require(total>0,'Nonpositive material override')
                        new_norm=total/q
                        require(new_norm*q==total and new_norm.as_tuple().exponent>=-12,'Material total is not representable at supported precision')
                        res.update(original_unit_norm=res.get('unit_norm'),unit_norm=str(new_norm),material_override=override)
                origin=dict(source_sha256=o['source_sha256'],pair_id=o['pair_id'],donor_position=o['position_id'],source_basis=n['source_basis'],source_format=n.get('source_format','4'),source_normalization=n['status'],effective_norms_reason=effective_reason)
            local={}
            for res in resources:
                link_id+=1; local[res['ref']]=str(link_id)
            percent_by_member={member:local[res['ref']] for res in resources if res['kind']=='percent' for member in res['base_refs']}
            lines=[]
            for res in resources:
                pct=res['kind']=='percent'; typ='M\t1' if pct else res['type']+'\t0'
                # wf=4 names and codes lack the final empty field seen in wf=5.
                name=res['name']; rid=res['resource_id']; unit=res['unit_raw']
                require(len(name.split('\t'))==2 and len(rid.split('\t'))==2 and len(unit.split('\t'))==2 and re.fullmatch(r'\d{3}',unit.split('\t')[1]),'Unsupported master identity')
                identity=(typ,name+'\t',rid+'\t',unit)
                if identity not in identity_to_ref:
                    master_id+=1; ref=str(master_id); identity_to_ref[identity]=ref;new_masters[ref]=identity
                ref=identity_to_ref[identity]; norm=number(res['unit_norm']); amount=ZERO if pct else q*norm; totals[ref]+=amount
                value=fmt(norm); np='1\t0\t'+percent_by_member[res['ref']] if res['ref'] in percent_by_member else '0\t0\t0'
                lines += ['[RMS '+ref+']','id='+local[res['ref']],'nz='+value+'\t0\t'+value+'\t','np='+np]
                if pct: lines+=['op=M\t0']
                lines+=['wa=0','wb=0','il='+fmt(amount),'uw=','kj=0','ij='+('0\t0' if pct else value+'\t'+value),'']
            additions[ident]='\r\n'.join(lines)+'\r\n'
            trace.append(dict(position_id=ident,mode=mode,scope_complete=choice['scope_complete'],reason=reason,scope_evidence=evidence,review_note=caveat,resource_count=len(resources),excluded_materials=removed,target_basis=pos['fields']['pd'],resources=resources,unit_conversion=conversion,**origin))
        master_lines=[]
        for ref,(typ,name,rid,unit) in new_masters.items():
            master_lines+=['[RMS ZEST '+ref+']','ty='+typ,'na='+name,'id='+rid,'jm='+unit,'ce=0\t\t\t\t\t0\t\t','cw=0\tPLN\t0','wa=0','il='+fmt(totals[ref]),'']
        out=[]; current=None; inserted=False
        for name,d,body in parts(data):
            if name=='KOSZTORYS ATHENASOFT':
                body=re.sub(r'(?m)^nan=[^\r\n]*','nan=OPERIS - NIEPELNE RMS HISTORYCZNE I SCENARIUSZOWE, BEZ CEN',body)
            if name=='POZYCJA':
                if current in additions: out.append(additions[current])
                if not inserted:
                    out.append('\r\n'.join(master_lines)+'\r\n');inserted=True
                current=d['id']
            if name=='PRZEDMIAR':
                body=body.replace('\r\n','\n').replace('\r','\n').strip('\n').replace('\n','\r\n')
                body='\r\n'+body+'\r\n\r\n'
            out.append('['+name+']'+body)
        if current in additions: out.append(additions[current])
        result=''.join(out).encode('cp1250'); nm,npos,nids=inspect(result)
        require(list(positions)==list(npos),'Position identity changed')
        for ident,pos in positions.items():
            require(npos[ident]['fields']==pos['fields'] and npos[ident]['measurement']==pos['measurement'],'Position or measurement changed')
            if ident not in selected: require(npos[ident]['links']==pos['links'],'Unselected links changed')
            else: require(len(npos[ident]['links'])==next(r['resource_count'] for r in trace if r['position_id']==ident),'Seeded link count mismatch')
        require(all(nm[k]==v for k,v in masters.items()),'Old master changed')
        report=dict(schema='operis.donor-apply.v1',target_sha256=digest(data),output_sha256=digest(result),packet_sha256=digest(raw_packet),positions=len(positions),existing_rms_positions=sum(bool(p['links']) for p in positions.values()),new_rms_positions=len(selected),rms_positions=sum(bool(p['links']) for p in npos.values()),unseeded_positions=[i for i,p in npos.items() if not p['links']],new_scope_complete_declared=sum(r['scope_complete'] for r in trace),modes=dict(Counter(r['mode'] for r in trace)),trace=trace,prices_included=False,project_total=None,native_ui_acceptance='REQUIRED',production_approved=False)
        return result,report


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ('db','target','packet','decisions','source-dir','output','report'):p.add_argument('--'+k,type=Path,required=True)
    p.add_argument('--sha256',required=True); p.add_argument('--price-archive',type=Path); a=p.parse_args()
    require(a.output.name.startswith('PROBA_DONOR_') and a.output.suffix.lower()=='.ath','Explicit trial filename required')
    require(not a.output.exists() and not a.report.exists() and a.output.resolve()!=a.report.resolve(),'New output paths required')
    result,report=apply(a.db,a.target,a.sha256,a.packet,a.decisions,a.source_dir,price_archive=a.price_archive)
    with a.output.open('xb') as f:f.write(result)
    try:
        with a.report.open('x',encoding='utf-8') as f:json.dump(report,f,ensure_ascii=False,indent=2)
    except BaseException:
        a.output.unlink(missing_ok=True);raise
    print(json.dumps({k:v for k,v in report.items() if k not in ('trace','unseeded_positions')}))

if __name__=='__main__':main()
