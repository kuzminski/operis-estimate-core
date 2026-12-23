"""Normalize verified wf=4/wf=5 RMS observations into a price-free model.

This is not a native catalogue restore, a general wf=4 converter or approval.
"""
import argparse
import json
import re
from decimal import Decimal, localcontext
from pathlib import Path

from estimate.agent_donor_v2 import digest, key


def number(value):
    if not isinstance(value, str) or not re.fullmatch(r'\d+(?:[.,]\d+)?', value) or len(value) > 40:
        raise ValueError('Unsupported numeric field')
    return Decimal(value.replace(',', '.'))


def fields(body):
    pairs = [line.split('=', 1) for line in body.splitlines() if '=' in line]
    return dict(pairs)


def source_position(data, position_id, *, with_version=False):
    text = data.decode('cp1250')
    parts = re.split(r'(?m)^(-?)\[([^\]\r\n]+)\][ \t]*\r?$', text)
    masters, matches = {}, []
    active = None
    version = None
    for disabled, name, body in zip(parts[1::3], parts[2::3], parts[3::3]):
        if name == 'POZYCJA' or name.startswith('ELEMENT '):
            active = None
        if disabled:
            continue
        d = fields(body)
        if name == 'KOSZTORYS ATHENASOFT':
            if version is not None:raise ValueError('Repeated source header')
            version = d.get('wf')
        elif re.fullmatch(r'RMS ZEST \d+', name):
            ref = name.split()[-1]
            if ref in masters:
                raise ValueError('Duplicate RMS master')
            masters[ref] = d
        elif name == 'POZYCJA' and d.get('id') == position_id:
            active = (d, [])
            matches.append(active)
        elif active is not None and re.fullmatch(r'RMS \d+', name):
            active[1].append((name.split()[-1], d))
    if version not in ('4','5') or len(matches) != 1:
        raise ValueError('Only unique wf=4/wf=5 positions supported')
    result=(*matches[0], masters)
    return (*result,version) if with_version else result


def legacy_identity(m):
    """Preserve both classic and later wf=4 typed master identities."""
    typ={'R\t0':'R','M\t0':'M','S\t0':'S'}.get(m.get('ty'),m.get('ty'))
    item=dict(type=typ,name=m['na'],resource_id=m['id'],unit_raw=m['jm'])
    if typ=='M' and m['id'] in ('\t0','\t3'):
        item['resource_id_status']='NATIVE_CUSTOM_NO_CATALOG_CODE'
    return item


def verify_legacy_position(pos, observation):
    from estimate.agent_donor_wf5 import verify_position
    return verify_position(pos,observation)


def verify_legacy_link(ref, raw, m, observed, observation, *, require_witness=False):
    same=(ref,raw.get('nz'),raw.get('np'),raw.get('il'))==(observed['rms_ref'],observed['norm_nz'],observed['np'],observed['amount_il'])
    master_same=(m.get('ty'),m.get('na'),m.get('id'),m.get('jm'))==(observed['type'],observed['resource_name'],observed['resource_id'],observed['resource_unit'])
    if require_witness or not same or not master_same:
        from estimate.agent_donor_wf5 import verify_link
        verify_link(ref,raw,m,observed,observation)


def normalize(source, observation, *, fixed_materials=False, allow_effective_norms=False):
    data = Path(source).read_bytes()
    if digest(data) != observation['source_sha256']:
        raise ValueError('Original ATH SHA mismatch')
    pos, links, masters, version = source_position(data, observation['position_id'],with_version=True)
    if version=='5':
        from estimate.agent_donor_wf5 import normalize_wf5
        return normalize_wf5(pos,links,masters,observation,fixed_materials=fixed_materials,allow_effective_norms=allow_effective_norms)
    pd = pos.get('pd', '').split('\t')
    if len(pd)!=7 or pd[6] not in ('0','1'):
        raise ValueError('Modified basis or position')
    compound=bool(pd[5] or pd[6]!='1' or observation['modifiers'])
    if compound and not allow_effective_norms:
        raise ValueError('Modified basis or position')
    op=pos.get('op','')
    flagged=bool(op and any(v!='0' for v in op.split('\t')))
    if flagged and (not allow_effective_norms or op not in
                    ('0\t0\t0\t0\t1\t0\t0\t0','0\t1\t0\t0\t1\t0\t0\t0')):
        raise ValueError('Unsupported position flags')
    verify_legacy_position(pos,observation)
    structured='\t' in pos['ob']
    if structured:
        ob=pos['ob'].split('\t')
        if not allow_effective_norms or len(ob)!=4 or ob[2:]!=['','1'] or number(ob[0])!=number(ob[1]):
            raise ValueError('Unsupported legacy structured quantity')
    modified=compound or flagged or structured
    if not links or len({ref for ref, _ in links}) != len(links):
        raise ValueError('Empty or repeated source RMS')
    if len(links) != len(observation['rms']):
        raise ValueError('Database/source RMS count mismatch')
    q = number(pos['ob'].split('\t')[0])
    if q <= 0:
        raise ValueError('Nonpositive source quantity')
    result, monetary, percent = [], {}, []
    with localcontext() as ctx:
        ctx.prec = 100
        for (ref, raw), observed in zip(links, observation['rms']):
            m = masters.get(ref)
            if not m:raise ValueError('Database/source link mismatch')
            typed=m.get('ty') in ('R\t0','M\t0','S\t0')
            verify_legacy_link(ref,raw,m,observed,observation,require_witness=modified or typed)
            nz = raw['nz'].split('\t')
            if len(nz)!=3:raise ValueError('Nonneutral or formula norm')
            first=number(nz[0]); flag=number(nz[1]); amount=number(raw['il'])
            formula=bool(re.search(r'[+*]',nz[2]))
            if formula:
                if not allow_effective_norms or flag!=0 or m['ty']=='M\t1':
                    raise ValueError('Nonneutral or formula norm')
                from estimate.agent_donor_wf5 import expression_value
                n=expression_value(nz[2])
            else:n=number(nz[2])
            changed=formula or first!=n
            if changed:
                tolerance=min(Decimal('.005'),Decimal('.5')*Decimal(10)**first.as_tuple().exponent)
                if not allow_effective_norms or flag!=0 or m['ty']=='M\t1' or abs(first-n)>tolerance:
                    raise ValueError('Nonneutral or formula norm')
                verify_legacy_link(ref,raw,m,observed,observation,require_witness=True)
            if typed and not allow_effective_norms:
                raise ValueError('Typed legacy layout requires explicit scenario')
            modified=modified or changed or typed
            identity=legacy_identity(m); typ=identity['type']; unit=identity['unit_raw']
            fixed = flag == 1 and fixed_materials and typ == 'M' and not unit.startswith('%\t')
            if flag != 0 and not fixed:
                raise ValueError('Nonneutral or formula norm')
            item = dict(identity,ref=ref,unit_norm=str(n))
            if changed:
                item.update(source_nz=raw['nz'],norm_origin='HISTORICAL_EFFECTIVE_SCENARIO',original_unit_norm=str(first))
                if formula:item['source_norm_expression']=nz[2]
            if typ in ('R','M','S') and not unit.startswith('%\t') and raw.get('np') in ('0','1') and not raw.get('op'):
                # Legacy exports may round displayed absolute amounts. Never copy them.
                tolerance = min(Decimal('.005'), Decimal('.5') * Decimal(10) ** amount.as_tuple().exponent)
                if abs((n if fixed else q*n) - amount) > tolerance:
                    raise ValueError('Source quantity times norm does not reconcile')
                item['kind'] = 'absolute'
                if fixed:
                    # An absolute material count in a compound historic operation
                    # is not a transferable unit norm. Require new BOQ totals.
                    item.pop('unit_norm')
                    item['historical_fixed_total'] = str(n)
                if typ == 'M' and raw.get('np')=='1':
                    monetary[ref] = number(raw['wa'])
            elif typ == 'M\t1' and unit.startswith('%\t') and raw.get('np') == '0' and raw.get('op') == 'M':
                item['kind'] = 'percent'
                percent.append((item, amount, number(raw['wa']), n))
            else:
                raise ValueError('Unsupported legacy link pattern')
            result.append(item)
        if len(percent) > 1:
            raise ValueError('Multiple percentage bases require separate analysis')
        for item, amount, value, n in percent:
            expected = sum(monetary.values(), Decimal(0))*n/100
            if expected <= 0 or abs(expected-amount) > Decimal('.01') or abs(expected-value) > Decimal('.01'):
                raise ValueError('Historical percentage base does not reconcile')
            item['base_refs'] = list(monetary)
    status = ('OBSERVED_FIXED_MATERIAL_SCENARIO_NOT_APPROVED'
              if any('historical_fixed_total' in r for r in result)
              else 'OBSERVED_LEGACY_EFFECTIVE_SCENARIO_NOT_APPROVED' if modified
              else 'OBSERVED_NEUTRAL_LEGACY_PATTERN_NOT_APPROVED')
    return dict(status=status, source_format='4', source_sha256=observation['source_sha256'],
                source_position=observation['position_id'], source_basis=pd, source_unit=pos['jm'],
                source_description=pos['na'], resources=result, prices_included=False)


def absolute_identity(source, observation, ref, *, material_only=False, percentage_only=False):
    """Verify an observed absolute RMS identity only, not its norm.
    
    Historical modifiers and fixed amounts are deliberately irrelevant to
    this identity-only lookup. The original source, position and exact
    linked master must still agree with the database observation.
    """
    data = Path(source).read_bytes()
    if digest(data) != observation['source_sha256']:
        raise ValueError('Original ATH SHA mismatch')
    pos, links, masters, version = source_position(data, observation['position_id'],with_version=True)
    pd = pos.get('pd', '').split('\t')
    if version=='5':
        from estimate.agent_donor_wf5 import verify_position
        verify_position(pos,observation)
    else:
        verify_legacy_position(pos,observation)
    linked=[raw for k,raw in links if k==ref]
    observed=[r for r in observation['rms'] if r['rms_ref']==ref]
    if len(linked)!=1 or len(observed)!=1 or ref not in masters:
        raise ValueError('Unique linked material identity required')
    m=masters[ref]; o=observed[0]
    if version=='5':
        from estimate.agent_donor_wf5 import canonical_master, verify_link
        verify_link(ref,linked[0],m,o,observation)
        ident=canonical_master(m)
        if percentage_only:
            if ident['type']!='M\t1' or not ident['unit_raw'].startswith('%\t'):
                raise ValueError('Expected percentage material identity')
        elif ident['type'] not in ('R','M','S'):raise ValueError('Expected absolute RMS, not a percentage resource')
        if material_only and ident['type']!='M':raise ValueError('Replacement must be a physical material')
        return dict(ident,source_sha256=observation['source_sha256'],pair_id=observation['pair_id'],
                    source_position=observation['position_id'],rms_ref=ref,source_format='5')
    ident=legacy_identity(m)
    if percentage_only:
        if ident['type']!='M\t1' or not ident['unit_raw'].startswith('%\t'):
            raise ValueError('Expected percentage material identity')
    elif ident['type'] not in ('R','M','S') or ident['unit_raw'].startswith('%\t'):
        raise ValueError('Expected absolute RMS, not a percentage resource')
    if material_only and ident['type']!='M':
        raise ValueError('Replacement must be a physical material')
    verify_legacy_link(ref,linked[0],m,o,observation,require_witness=m.get('ty')!=ident['type'])
    return dict(ident,source_sha256=observation['source_sha256'],pair_id=observation['pair_id'],
                source_position=observation['position_id'],rms_ref=ref,source_format='4')


def material_identity(source, observation, ref):
    try:
        return absolute_identity(source, observation, ref, material_only=True)
    except ValueError as exc:
        if str(exc)=='Expected absolute RMS, not a percentage resource':
            raise ValueError('Replacement must be a physical material') from exc
        raise


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--packet', type=Path, required=True)
    p.add_argument('--source', type=Path, required=True)
    p.add_argument('--target-position', required=True)
    p.add_argument('--donor-position', required=True)
    p.add_argument('--pair-id', required=True)
    p.add_argument('--output', type=Path, required=True)
    a = p.parse_args()
    packet = json.loads(a.packet.read_text(encoding='utf-8'))
    choices = [c['observation'] for row in packet['rows'] if row['position_id'] == a.target_position
               for c in row['candidates'] if c['tier'] == 'EXACT_ID_EDITION_UNIT'
               and c['observation']['pair_id'] == a.pair_id and c['observation']['position_id'] == a.donor_position]
    if len(choices) != 1:
        raise ValueError('Unique exact-identity candidate required')
    report = normalize(a.source, choices[0])
    report.update(target_sha256=packet['target_sha256'], target_position=a.target_position,
                  packet_sha256=digest(a.packet.read_bytes()), pair_id=a.pair_id)
    with a.output.open('x', encoding='utf-8') as f:
        json.dump(report, f, ensure_ascii=False, indent=2)


if __name__ == '__main__':
    main()
