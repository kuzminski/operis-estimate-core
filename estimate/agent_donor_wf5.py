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
    # Norma custom material flag 3 legitimately has no catalogue code.
    # Preserve the actual blank code, not an invented identifier.
    custom=typ=='M\t0' and rid[:2]==['','3']
    require(bool(name[0].strip()) and (bool(rid[0].strip()) or custom),'Empty wf=5 resource identity')
    require((typ=='M\t1')==(unit[0]=='%'),'Inconsistent wf=5 percentage type')
    out=dict(type=ABSOLUTE.get(typ,typ),name='\t'.join(name[:2]),resource_id='\t'.join(rid[:2]),unit_raw=m['jm'])
    if custom:out['resource_id_status']='NATIVE_CUSTOM_NO_CATALOG_CODE'
    return out


def indexed_value(raw,indexed):
    # The V3/V4 importer stored stripped display columns, while the
    # context ledger retains exact original bytes. Only these two known
    # representations are allowed; never normalize internal separators.
    return isinstance(raw,str) and indexed in (raw,raw.strip())


def verify_position(pos, observation):
    pd=pos.get('pd','').split('\t')
    require(len(pd)==7 and pos.get('id')==observation['position_id'],'Invalid wf=5 position identity')
    projected=[v.strip() for v in (pos['pd'].strip().split('\t')+['']*7)[:7]]
    columns=('publisher','catalog_type','catalog_no','position_no')
    expected=tuple(observation[k] for k in columns)
    require(expected in (tuple(pd[i] for i in (0,1,3,4)),tuple(projected[i] for i in (0,1,3,4)))
            and all(indexed_value(pos.get(k),observation[v]) for k,v in
                    (('jm','unit_raw'),('na','description'),('ob','quantity'))),
            'Database/source position mismatch')
    return pd


def verify_link(ref, raw, m, observed, observation):
    require(ref==observed['rms_ref'] and all(indexed_value(raw.get(k),observed[v]) for k,v in
            (('nz','norm_nz'),('np','np'),('il','amount_il'))),'Database/source link mismatch')
    require(all(indexed_value(m.get(k),observed[v]) for k,v in
            (('ty','type'),('na','resource_name'),('id','resource_id'),('jm','resource_unit'))),
            'Database/source master mismatch')
    witnesses=[x for x in observation.get('link_evidence',[]) if str(x['rms_ref'])==ref]
    require(len(witnesses)==1,'Unique wf=5 link evidence required')
    fields=witnesses[0]['fields']
    require(len(dict(fields))==len(fields),'Duplicate wf=5 evidence field')
    expected={k:v for k,v in raw.items() if k in ('id','nz','np','op','ij','il')}
    require(dict(fields)==expected,'Database/source wf=5 topology mismatch')


def expression_value(raw):
    """Bounded Decimal arithmetic for the observed addition/product syntax."""
    from estimate.agent_donor_legacy import number
    require(isinstance(raw,str) and len(raw)<=128 and
            re.fullmatch(r'\d+(?:[.,]\d+)?(?:[+*]\d+(?:[.,]\d+)?){1,15}',raw),
            'Unsupported wf=5 norm expression')
    with localcontext() as ctx:
        ctx.prec=100
        total=Decimal(0)
        for term in raw.split('+'):
            product=Decimal(1)
            for factor in term.split('*'):product*=number(factor)
            total+=product
    return total


def normalize_wf5(pos,links,masters,observation,*,fixed_materials=False,allow_effective_norms=False):
    from estimate.agent_donor_legacy import number
    pd=verify_position(pos,observation)
    require(pd[6] in ('0','1'),'Unsupported wf=5 basis')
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
            first=number(nz[0]); flag=number(nz[1]); amount=number(raw['il'])
            formula=bool(re.search(r'[+*]',nz[2]))
            if formula:
                require(allow_effective_norms and flag==0 and ident['type']!='M\t1',
                        'Norm expression requires explicit scenario')
                n=expression_value(nz[2])
                tolerance=min(Decimal('.005'),Decimal('.5')*Decimal(10)**first.as_tuple().exponent)
                require(abs(first-n)<=tolerance,'Norm expression does not reconcile to stored value')
            else:n=number(nz[2])
            item=dict(ident,ref=ref,unit_norm=str(n),source_link_id=raw['id'],
                      source_nz=raw['nz'],source_ij=raw['ij'],source_np=raw['np'])
            if ident['type']=='M\t1':
                require(flag==0 and first==n and raw.get('op')=='M\t0' and raw.get('np')=='0\t0\t0',
                        'Unsupported wf=5 percentage link')
                require(abs(number(ij[1])-amount)<=Decimal('.005'),'Percentage amount/ij mismatch')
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
                    changed=(formula or first!=n or effective!=n)
                    require(not changed or allow_effective_norms,'Effective norm differs; explicit scenario required')
                    modified=modified or changed
                    item['unit_norm']=str(effective)
                    if changed:
                        item.update(original_unit_norm=str(n),norm_origin='HISTORICAL_EFFECTIVE_SCENARIO')
                        if formula:item['source_norm_expression']=nz[2]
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
