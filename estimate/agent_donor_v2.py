"""Read-only historical ATH donor retrieval. Candidates are not approved norms."""
import argparse
import hashlib
import json
import re
import sqlite3
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

ALLOWED = {'PAIRED_CANDIDATE', 'ATH_ONLY_CANDIDATE'}


def digest(data):
    return hashlib.sha256(data).hexdigest()


def norm(value):
    return ' '.join((value or '').casefold().split())


def tokens(value):
    return set(re.findall(r'[^\W_]+', (value or '').casefold()))


def read_target(data):
    sections = re.split(r'(?m)^(-?)\[([^\]\r\n]+)\][ \t]*\r?$', data.decode('cp1250'))
    rows = []
    active = None
    for disabled, name, body in zip(sections[1::3], sections[2::3], sections[3::3]):
        if name == 'POZYCJA' or name.startswith('ELEMENT '):
            active = None
        if disabled:
            continue
        if name == 'POZYCJA':
            fields = dict(line.split('=', 1) for line in body.splitlines() if '=' in line)
            pd = fields.get('pd', '').split('\t')
            if len(pd) != 7 or not fields.get('id') or not fields.get('jm'):
                raise ValueError('Unsupported target position')
            active = dict(position_id=fields['id'], description=fields.get('na', ''),
                          publisher=pd[0], catalog_type=pd[1], catalog_no=pd[3],
                          position_no=pd[4], unit_raw=fields['jm'], quantity_raw=fields.get('ob'),
                          existing_rms=0)
            rows.append(active)
        elif active is not None and re.fullmatch(r'RMS \d+', name):
            active['existing_rms'] += 1
    if not rows or len({r['position_id'] for r in rows}) != len(rows):
        raise ValueError('Empty or duplicate target positions')
    return rows


def key(row):
    return tuple(norm(row[k]) for k in ('catalog_type', 'catalog_no', 'position_no'))


def targeted_terms(query, donor):
    """Explicit agent search terms; prefix matching for inflected words, exact digits."""
    if query is None or 'terms' not in query:
        return False
    if query.get('source_pair_id') is not None and donor['pair_id'] != query['source_pair_id']:
        return False
    if query.get('unit_raw') is not None and donor['unit_raw'] != query['unit_raw']:
        return False
    words = tokens(donor['description']) | set().union(*(tokens(r['resource_name']) for r in donor['rms']))
    return all(any(w == term if term.isdecimal() else w.startswith(term) for w in words) for term in query['terms'])


def validate_terms(query, allowed, *, resource=False):
    if not isinstance(query, dict) or set(query)-allowed:
        raise ValueError('Invalid targeted query')
    terms=query.get('terms')
    if not isinstance(terms,list) or not 1<=len(terms)<=8 or any(not isinstance(t,str) or not re.fullmatch(r'[^\W_]+',t) or t!=t.casefold() or (not t.isdecimal() and len(t)<(2 if resource else 3)) for t in terms):
        raise ValueError('Invalid targeted terms')
    if not isinstance(query.get('reason'),str) or not query['reason'].strip() or ('unit_raw' in query and not isinstance(query['unit_raw'],str)):
        raise ValueError('Query needs reason and valid optional unit')


def validate_resource_query(request):
    if not isinstance(request,dict):
        raise ValueError('Invalid resource query')
    if 'code' not in request:
        validate_terms(request,{'terms','reason','unit_raw','type'},resource=True)
        if 'type' in request and request['type'] not in ('R','M','S'):
            raise ValueError('Invalid resource type')
        return
    if (set(request)-{'code','unit_display','reason','type'} or
            not isinstance(request['code'],str) or not re.fullmatch(r'[0-9A-Za-z_.\/-]{1,64}',request['code']) or
            request.get('type') not in ('R','M','S','P') or
            not isinstance(request.get('unit_display'),str) or not request['unit_display'].strip() or
            not isinstance(request.get('reason'),str) or not request['reason'].strip()):
        raise ValueError('Invalid exact resource code query')
    if (request['type']=='P')!=(request['unit_display']=='%'):
        raise ValueError('Inconsistent percentage query')


def display_unit(value):
    # Only spelling punctuation/case, never scale or diameter conversions.
    return norm(value.split('\t')[0]).rstrip('.')


def validate_queries(queries, rows):
    if not isinstance(queries, dict) or set(queries) - {r['position_id'] for r in rows}:
        raise ValueError('Unknown targeted query position')
    for query in queries.values():
        if not isinstance(query,dict) or set(query)-{'terms','reason','unit_raw','source_pair_id','resources'}:
            raise ValueError('Invalid targeted query')
        position_query={k:v for k,v in query.items() if k!='resources'}
        if position_query:
            validate_terms(position_query,{'terms','reason','unit_raw','source_pair_id'})
            if 'source_pair_id' in position_query and (not isinstance(position_query['source_pair_id'],str) or not position_query['source_pair_id'].strip()):
                raise ValueError('Invalid historical source selector')
        elif 'resources' not in query:
            raise ValueError('Empty targeted query')
        if 'resources' in query:
            requests=query['resources']
            if not isinstance(requests,list) or not 1<=len(requests)<=100:
                raise ValueError('Expected 1..100 resource queries')
            if len(requests)>8 and not all(isinstance(r,dict) and 'code' in r for r in requests):
                raise ValueError('More than eight searches requires exact resource codes')
            for request in requests:
                validate_resource_query(request)


def resource_tokens(name):
    words=tokens(name)
    # Retain original tokens and split letter/digit boundaries for compact
    # historical spellings (DN50, 5x10mm2). This is retrieval, not validation.
    return words | {part for w in words for part in re.findall(r'\d+|[^\W\d_]+',w)}


def resource_candidates(request, usable, limit):
    """Match all terms on a single absolute resource, not a whole operation.

    Deduplicate identities within each independent bounded query. Keep
    source observations so application can reopen and verify the actual ATH.
    """
    matches={}
    for d in sorted(usable,key=lambda x:(x['pair_id'],x['position_id'])):
        counts=Counter(r['rms_ref'] for r in d['rms'])
        for r in d['rms']:
            raw_type=r['type']; typ={'R\t0':'R','M\t0':'M','S\t0':'S','M\t1':'P'}.get(raw_type,raw_type); unit=r['resource_unit']
            if typ not in ('R','M','S','P') or not unit or counts[r['rms_ref']]!=1:
                continue
            if (typ=='P')!=(display_unit(unit)=='%'):
                continue
            if 'type' in request and request['type']!=typ:
                continue
            if 'unit_raw' in request and request['unit_raw']!=unit:
                continue
            name=r['resource_name']; rid=r['resource_id']
            if 'code' in request:
                if not rid or rid.split('\t')[0]!=request['code'] or display_unit(unit)!=display_unit(request['unit_display']):
                    continue
            else:
                if typ=='P':
                    continue
                words=resource_tokens(name)
                if not all(any(w==term if term.isdecimal() or len(term)==2 else w.startswith(term) for w in words) for term in request['terms']):
                    continue
            if raw_type!=typ and name and rid and name.endswith('\t') and rid.endswith('\t'):
                name=name[:-1];rid=rid[:-1]
            identity=(typ,name,rid,unit)
            if identity not in matches:
                matches[identity]=dict(observation=d,rms_ref=r['rms_ref'])
    ordered=sorted(matches.items(),key=lambda x:tuple(v or '' for v in x[0]))
    return dict(query=request,unique_identity_count=len(ordered),
                matches=[v for _,v in ordered[:limit]])

def recipe_summary(matches, donors, target_count, limit=5):
    """Document-level retrieval aid, never approval or inferred additional scope.

    Each document contributes at most one observation per target position.
    Report distinct donor positions because correspondences are not one-to-one.
    """
    by_source = defaultdict(list)
    for d in donors:
        by_source[d['pair_id']].append(d)
    output = []
    for pair_id, hits in matches.items():
        distinct = {h['donor_position'] for h in hits}
        if len(hits) < 2 or len(distinct) < 2:
            continue
        exact = sum(h['evidence'] == 'EXACT_ID_EDITION_UNIT' for h in hits)
        basis = sum(h['evidence'] == 'EXACT_BASIS_UNIT_REVIEW' for h in hits)
        unmatched = sorted((d for d in by_source[pair_id] if d['position_id'] not in distinct),
                           key=lambda d: (d['source_line'], d['position_id']))
        output.append(dict(source_pair_id=pair_id, source_sha256=by_source[pair_id][0]['source_sha256'],
            potential_target_matches=len(hits), distinct_donor_positions=len(distinct),
            exact_identity_matches=exact, exact_basis_unit_matches=basis,
            matches=hits, unmatched_historical_position_count=len(unmatched),
            unmatched_historical_positions=[dict(position_id=d['position_id'],
                description=d['description'],unit_raw=d['unit_raw']) for d in unmatched[:12]]))
    output.sort(key=lambda d: (-d['potential_target_matches'], -d['exact_identity_matches'],
        -d['exact_basis_unit_matches'], -d['distinct_donor_positions'], d['source_pair_id']))
    return dict(schema='operis.donor-recipe-context.v1', state='RETRIEVAL_ONLY_NOT_SCOPE_OR_NORM_APPROVAL',
        target_positions=target_count, comparable_documents=len(output), documents=output[:limit])


def packet(db, target, expected_sha, limit=8, queries=None, *, price_archive=None, price_config=None,
           recipe_context=False):
    if not 1 <= limit <= 50:
        raise ValueError('limit must be 1..50')
    raw = Path(db).read_bytes()
    if digest(raw) != expected_sha.lower():
        raise ValueError('Donor database SHA mismatch')
    # A private in-memory snapshot avoids changing the source and TOCTOU reads.
    with closing(sqlite3.connect(':memory:')) as con:
        con.deserialize(raw)
        con.execute('PRAGMA trusted_schema=OFF')
        con.execute('PRAGMA query_only=ON')
        con.row_factory = sqlite3.Row
        if con.execute('PRAGMA quick_check').fetchall()[0][0] != 'ok':
            raise ValueError('Invalid donor database')
        sources = [dict(r) for r in con.execute('SELECT pair_id,sha256,status FROM donor_source')]
        counts = Counter(s['sha256'] for s in sources)
        eligible = {s['pair_id']: s['sha256'] for s in sources if s['status'] in ALLOWED and counts[s['sha256']] == 1}
        cols = 'pair_id,position_id,publisher,catalog_type,catalog_no,position_no,description,unit_raw,basis_extra,basis_flag,quantity'
        donors = [dict(r) for r in con.execute('SELECT '+cols+' FROM positions') if r['pair_id'] in eligible]
        if len({(r['pair_id'],r['position_id']) for r in donors}) != len(donors):
            raise ValueError('Duplicate donor position identity')
        rms = defaultdict(list)
        for r in con.execute('SELECT pair_id,position_id,rms_ref,type,resource_name,resource_id,resource_unit,norm_nz,np,amount_il FROM position_rms ORDER BY rowid'):
            rms[r['pair_id'], r['position_id']].append(dict(r))
        contexts = {(r['pair_id'],r['position_id']):r for r in con.execute('SELECT * FROM ath_position_context')}
        usable = []
        resource_only = []
        for d in donors:
            ident = (d['pair_id'],d['position_id'])
            if not rms[ident] or ident not in contexts:
                continue
            ctx = contexts[ident]
            # Keep topology and modifiers as evidence, not converted wf=5 fields.
            links = json.loads(ctx['rms_fields_json'])
            if Counter(str(x['rms_ref']) for x in links) != Counter(x['rms_ref'] for x in rms[ident]):
                continue
            d['source_sha256'] = eligible[d['pair_id']]
            d['source_line'] = ctx['source_line']
            d['rms'] = rms[ident]
            d['modifiers'] = json.loads(ctx['position_modifiers_json'])
            d['link_evidence'] = [dict(rms_ref=x['rms_ref'], line=x['line'],
                fields=[f for f in x['fields'] if f[0] in ('id','nz','np','op','ij','il')]) for x in links]
            d['review_flags'] = ['HISTORICAL_OBSERVATION_NOT_QUALIFIED', 'VERIFY_VARIANT_AND_MODIFIERS']
            if d['modifiers'] or d['basis_extra']:
                d['review_flags'].append('POSITION_MODIFIER_OR_EXTRA_BASIS')
            if len({x['rms_ref'] for x in links}) != len(links):
                d['review_flags'].append('REPEATED_RMS_REFERENCE')
            if all(key(d)):
                usable.append(d)
            else:
                # Individual historical estimates can witness resource identity,
                # never a catalogue norm or whole-position analogy.
                d['review_flags'].append('RESOURCE_IDENTITY_ONLY_NO_CATALOG_BASIS')
                resource_only.append(d)
    data = Path(target).read_bytes()
    rows = read_target(data)
    if queries is not None:
        validate_queries(queries,rows)
    if queries and any(q.get('source_pair_id') is not None and q['source_pair_id'] not in eligible for q in queries.values()):
        raise ValueError('Historical source selector is not an eligible document')
    recipe_matches = defaultdict(list)
    for t in rows:
        ranked = []
        best_by_document = {}
        query=(queries or {}).get(t['position_id'])
        tt = tokens(t['description'])
        for d in usable:
            exact = all(key(t)) and key(t) == key(d)
            edition = bool(norm(t['publisher'])) and norm(t['publisher']) == norm(d['publisher'])
            unit = t['unit_raw'] == d['unit_raw']
            dt = tokens(d['description'])
            similarity = len(tt & dt) / max(1, len(tt | dt))
            targeted=targeted_terms(query,d)
            if not exact and not targeted and similarity < .12:
                continue
            tier = 'EXACT_ID_EDITION_UNIT' if exact and edition and unit else 'EXACT_ID_REVIEW' if exact else 'TARGETED_REVIEW' if targeted else 'DESCRIPTION_REVIEW'
            score = (int(exact), int(targeted), int(edition and unit), int(unit), similarity)
            # Keep document evidence independently of the bounded row shortlist.
            # Ignore targeted-query rank for the recipe: it is not evidence itself.
            if recipe_context and unit and (exact or (similarity >= .35 and len(tt & dt) >= 2)):
                quality = (int(exact and edition), int(exact), similarity)
                prev = best_by_document.get(d['pair_id'])
                if prev is None or quality > prev[0] or (quality == prev[0] and d['position_id'] < prev[1]['position_id']):
                    best_by_document[d['pair_id']] = (quality, d)
            # Explicitly requested documents can expose review candidates
            # otherwise lost behind many exact-basis alternatives.
            if query and query.get('source_pair_id') is not None:
                score = (int(targeted), *score)
            ranked.append((score, d['pair_id'], d['position_id'], tier, d))
        for pair_id, (quality, d) in best_by_document.items():
            evidence = ('EXACT_ID_EDITION_UNIT' if quality[0] else
                        'EXACT_BASIS_UNIT_REVIEW' if quality[1] else 'SAME_UNIT_LEXICAL_REVIEW')
            recipe_matches[pair_id].append(dict(target_position=t['position_id'],
                donor_position=d['position_id'], description=d['description'],
                unit_raw=d['unit_raw'], evidence=evidence, lexical_similarity=round(quality[2],6)))
        ranked.sort(key=lambda x: (tuple(-v for v in x[0]), x[1], x[2]))
        t['exact_identity_count'] = sum(x[3] == 'EXACT_ID_EDITION_UNIT' for x in ranked)
        t['exact_basis_count'] = sum(x[3] in ('EXACT_ID_EDITION_UNIT','EXACT_ID_REVIEW') for x in ranked)
        t['candidates'] = [dict(tier=x[3], observation=x[4]) for x in ranked[:limit]]
        if query and 'resources' in query:
            t['resource_candidates']=[resource_candidates(r,usable+resource_only,limit) for r in query['resources']]
    missing = [t for t in rows if not t['existing_rms']]
    result=dict(schema='operis.donor-candidates.v1', database_sha256=expected_sha.lower(),
                target_sha256=digest(data), historical_sources=len(eligible), candidate_positions=len(usable),
                summary=dict(positions=len(rows), missing_rms=len(missing),
                    missing_with_exact_basis=sum(bool(t['exact_basis_count']) for t in missing),
                    missing_with_exact_identity=sum(bool(t['exact_identity_count']) for t in missing),
                    missing_with_any_candidate=sum(bool(t['candidates']) for t in missing)),
                qualified_norms=0, rows=rows, candidate_limit=limit)
    if recipe_context:
        result['recipe_context'] = recipe_summary(recipe_matches, usable, len(rows))
    if queries is not None:
        result['queries'] = queries
    if price_config is not None:
        if price_archive is None:raise ValueError('Price resource archive required')
        from estimate.agent_price_resources import packet as price_packet
        result['price_resources']=price_packet(target,price_archive,price_config,min(limit,30))
        if result['price_resources']['target_sha256']!=result['target_sha256']:
            raise ValueError('Target changed during packet preparation')
    return result


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--db', type=Path, required=True)
    p.add_argument('--target', type=Path, required=True)
    p.add_argument('--sha256', required=True)
    p.add_argument('--output', type=Path, required=True)
    p.add_argument('--limit', type=int, default=8)
    p.add_argument('--recipe-context', action='store_true', help='Include document-level historical retrieval hints')
    p.add_argument('--queries', type=Path)
    p.add_argument('--price-archive',type=Path)
    p.add_argument('--price-config',type=Path)
    a = p.parse_args()
    result = packet(a.db, a.target, a.sha256, a.limit, json.loads(a.queries.read_text(encoding='utf-8-sig')) if a.queries else None,price_archive=a.price_archive,price_config=json.loads(a.price_config.read_text(encoding='utf-8-sig')) if a.price_config else None,recipe_context=a.recipe_context)
    with a.output.open('x', encoding='utf-8') as f:
        json.dump(result, f, ensure_ascii=False, indent=2)
    print(json.dumps(result['summary']))


if __name__ == '__main__':
    main()
