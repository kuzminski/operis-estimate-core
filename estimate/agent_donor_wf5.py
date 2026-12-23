"""Verify native wf=5 historical RMS and normalize to the existing price-free model.

Native link IDs, not master IDs or names, define percentage topology.
Historic effective norms are explicit scenarios, not catalogue restoration.
"""
from decimal import Decimal, localcontext
import re

ABSOLUTE={'R\t0':'R','M\t0':'M','S\t0':'S'}
NEUTRAL_OP='0\t1\t0\t0\t0\t0\t0\t0\t0'


def require(ok,msg):
    if not ok: raise ValueError(msg)


def canonical_master(m):
    """Strip only the documented empty trailing fields, never resource content."""
    typ=m.get('ty')
    require(typ in (*ABSOLUTE,'M\t1'),'Unsupported wf=5 master type')
    name=m.get('na','').split('\t'); rid=m.get('id','').split('\t'); unit=m.get('jm','').split('\t')
    require(len(name)==len(rid)==3 and name[-1]==rid[-1]=='' and len(unit)==2
            and re.fullmatch(r'\d{3}',unit[1]),'Unsupported wf=5 master identity')
    require(bool(name[0].strip()) and bool(rid[0].strip()),'Empty wf=5 resource identity')
    require((typ=='M\t1')==(unit[0]=='%'),'Inconsistent wf=5 percentage type')
    return dict(type=ABSOLUTE.get(typ,typ),name='\t'.join(name[:2]),resource_id='\t'.join(rid[:2]),unit_raw=m['jm'])


def verify_link(ref, raw, m, observed, observation):
    require((ref,raw.get('nz'),raw.get('np'),raw.get('il'))==
            (observed['rms_ref'],observed['norm_nz'],observed['np'],observed['amount_il']),
            'Database/source link mismatch')
    require((m.get('ty'),m.get('na'),m.get('id'),m.get('jm'))==
            (observed['type'],observed['resource_name'],observed['resource_id'],observed['resource_unit']),
            'Database/source master mismatch')
    witnesses=[x for x in observation.get('link_evidence',[]) if str(x['rms_ref'])==ref]
    require(len(witnesses)==1,'Unique wf=5 link evidence required')
    fields=witnesses[0]['fields']
    require(len(dict(fields))==len(fields),'Duplicate wf=5 evidence field')
    expected={k:v for k,v in raw.items() if k in ('id','nz','np','op','ij','il')}
    require(dict(fields)==expected,'Database/source wf=5 topology mismatch')


def normalize_wf5(pos,links,masters,observation,*,fixed_materials=False,allow_effective_norms=False):
    from estimate.agent_donor_legacy import number
    from estimate.agent_donor_v2 import key
    pd=pos.get('pd','').split('\t')
    require(len(pd)==7 and pd[6] in ('0','1'),'Unsupported wf=5 basis')
    require(key(dict(catalog_type=pd[1],catalog_no=pd[3],position_no=pd[4]))==key(observation)
            and pd[0]==observation['publisher'] and pos.get('jm')==observation['unit_raw']
            and pos.get('na')==observation['description'] and pos.get('ob')==observation['quantity'],
            'Database/source position mismatch')
    require(pos.get('op','') in ('',NEUTRAL_OP),'Unsupported wf=5 position flags')
    compound=bool(pd[5] or pd[6]!='1' or observation['modifiers'])
    require(not compound or allow_effective_norms,'Modified basis or position requires explicit effective-norm scenario')
    ob=pos['ob'].split('\t')
    require(len(ob)==4 and ob[2:]==['','1'] and number(ob[0])==number(ob[1]) and number(ob[0])>0,
            'Unsupported wf=5 source quantity')
    q=number(ob[0])
    require(links and len(links)==len(observation['rms']) and len({r for r,_ in links})==len(links),
            'Empty, repeated or mismatched source RMS')
    ids={raw.get('id'):ref for ref,raw in links}
    require(len(ids)==len(links) and all(isinstance(k,str) and re.fullmatch(r'\d+',k) for k in ids),
            'Invalid wf=5 local link IDs')
    result=[]; bases={}; percent={}; modified=compound
    with localcontext() as ctx:
        ctx.prec=100
        for (ref,raw),observed in zip(links,observation['rms']):
            m=masters.get(ref)
            require(m is not None,'Dangling wf=5 master')
            verify_link(ref,raw,m,observed,observation)
            ident=canonical_master(m)
            nz=raw['nz'].split('\t'); ij=raw.get('ij','').split('\t')
            require(len(nz)==4 and nz[3]=='' and len(ij)==2,'Unsupported wf=5 norm layout')
            first=number(nz[0]); n=number(nz[2]); flag=number(nz[1]); amount=number(raw['il'])
            item=dict(ident,ref=ref,unit_norm=str(n),source_link_id=raw['id'],
                      source_nz=raw['nz'],source_ij=raw['ij'],source_np=raw['np'])
            if ident['type']=='M\t1':
                require(flag==0 and first==n and raw.get('op')=='M\t0' and raw.get('np')=='0\t0\t0',
                        'Unsupported wf=5 percentage link')
                require(number(ij[1])==amount,'Percentage amount/ij mismatch')
                require(abs(number(ij[0])*q-amount)<=Decimal('.01'),'Percentage unit amount mismatch')
                item['kind']='percent'
                percent[raw['id']]=(item,amount,number(raw['wa']),n)
            else:
                require(not raw.get('op'),'Unsupported wf=5 absolute link flags')
                effective=number(ij[0]); fixed=flag==1 and ident['type']=='M' and fixed_materials
                require(flag==0 or fixed,'Nonneutral or fixed wf=5 norm requires explicit material override')
                if fixed:
                    require(first==n and number(ij[1])==amount and n==amount and abs(effective*q-amount)<=Decimal('.005'),
                            'Fixed wf=5 material amount mismatch')
                    item.pop('unit_norm');item['historical_fixed_total']=str(amount)
                else:
                    require(effective==number(ij[1]),'Ambiguous wf=5 effective unit norm')
                    tolerance=min(Decimal('.005'),Decimal('.5')*Decimal(10)**amount.as_tuple().exponent)
                    require(abs(effective*q-amount)<=tolerance,'Effective wf=5 quantity does not reconcile')
                    changed=(first!=n or effective!=n)
                    require(not changed or allow_effective_norms,'Effective norm differs; explicit scenario required')
                    modified=modified or changed
                    item['unit_norm']=str(effective)
                    if changed:
                        item.update(original_unit_norm=str(n),norm_origin='HISTORICAL_EFFECTIVE_SCENARIO')
                item['kind']='absolute'
                np=raw.get('np')
                if np!='0\t0\t0':
                    match=re.fullmatch(r'1\t0\t(\d+)',np or '')
                    require(match and ident['type']=='M' and match[1] in ids,'Invalid wf=5 percentage base link')
                    bases.setdefault(match[1],[]).append((ref,number(raw['wa'])))
            result.append(item)
        require(len(percent)<=1 and set(bases)==set(percent),'Unsupported or empty wf=5 percentage topology')
        for lid,(item,amount,value,n) in percent.items():
            members=bases[lid]
            expected=sum((v for _,v in members),Decimal(0))*n/100
            # Historical displayed base values are rounded per line. Bound
            # their accumulated error plus the rounding of the percent value.
            tolerance=Decimal('.01')+Decimal('.005')*len(members)*n/100
            require(abs(expected-amount)<=tolerance and abs(expected-value)<=tolerance,
                    'Historical wf=5 percentage base does not reconcile')
            item['base_refs']=[r for r,_ in members]
    return dict(status=('OBSERVED_WF5_EFFECTIVE_SCENARIO_NOT_APPROVED' if modified else
                        'OBSERVED_WF5_FIXED_SCENARIO_NOT_APPROVED' if any('historical_fixed_total' in r for r in result) else
                        'OBSERVED_WF5_NEUTRAL_NOT_APPROVED'),
                source_format='5',source_sha256=observation['source_sha256'],
                source_position=observation['position_id'],source_basis=pd,source_unit=pos['jm'],
                source_description=pos['na'],resources=result,prices_included=False)
