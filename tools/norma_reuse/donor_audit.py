"""Read-only qualification of Stage 2 ATH donors; no normative or price claims."""
import argparse
import csv
import hashlib
import json
import re
import sqlite3
from collections import Counter, defaultdict
from pathlib import Path


def clean(value):
    return ' '.join(str(value or '').split())


def audit(path, review_path=None, *, include_candidates=False):
    path = Path(path).resolve(strict=True)
    if review_path is not None and Path(review_path).resolve() == path:
        raise ValueError('Output cannot overwrite source')
    db = sqlite3.connect(path.as_uri() + '?mode=ro', uri=True)
    db.row_factory = sqlite3.Row
    try:
        db.execute('PRAGMA query_only=ON')
        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise ValueError('SQLite integrity check failed')
        estimates = list(db.execute('SELECT pair_id, ath_sha256 FROM estimates'))
        positions = list(db.execute('SELECT pair_id, position_id, catalog_type, catalog_no, position_no, publisher, unit_raw, description, basis_extra, basis_flag FROM positions'))
        links = list(db.execute('SELECT pair_id, position_id, rms_ref, type, resource_id, resource_unit, norm_nz FROM position_rms'))
        masters = list(db.execute('SELECT pair_id, rms_ref FROM rms_master'))
    finally:
        db.close()
    hashes = Counter(clean(e['ath_sha256']).lower() for e in estimates)
    excluded = {e['pair_id'] for e in estimates if not re.fullmatch(r'[0-9a-f]{64}', clean(e['ath_sha256']).lower()) or hashes[clean(e['ath_sha256']).lower()] != 1}
    pairs = {e['pair_id'] for e in estimates}
    pk = Counter((p['pair_id'], p['position_id']) for p in positions)
    mk = Counter((m['pair_id'], m['rms_ref']) for m in masters)
    by_position = defaultdict(list)
    broken = set()
    dangling = 0
    for link in links:
        key = (link['pair_id'], link['position_id'])
        if pk[key] != 1 or mk[(link['pair_id'], link['rms_ref'])] != 1:
            broken.add(key)
            dangling += 1
        by_position[key].append(tuple(clean(link[k]) for k in ('type', 'resource_id', 'resource_unit', 'norm_nz')))
    reasons = Counter()
    groups = defaultdict(list)
    for p in positions:
        key = (p['pair_id'], p['position_id'])
        fields = tuple(clean(p[k]) for k in ('catalog_type', 'catalog_no', 'position_no', 'publisher'))
        unit = clean(str(p['unit_raw'] or '').split('\t')[0])
        reason = None
        if p['pair_id'] not in pairs or p['pair_id'] in excluded:
            reason = 'SOURCE_COLLISION_OR_MISSING'
        elif pk[key] != 1 or key in broken or not by_position[key]:
            reason = 'RMS_LINK_MISSING_OR_AMBIGUOUS'
        elif not all(fields) or not unit or not clean(p['description']) or fields[3] in ('0', '1'):
            reason = 'BASIS_INCOMPLETE'
        elif clean(p['basis_extra']) or clean(p['basis_flag']) != '1':
            reason = 'BASIS_EXTRA_OR_FLAG_REVIEW'
        if reason:
            reasons[reason] += 1
            continue
        # No guessing of edition, unit conversions or normalization of catalog identifiers.
        group = (*fields, unit)
        signature = tuple(sorted(by_position[key]))
        groups[group].append((p, signature))
    rows = []
    for group, members in sorted(groups.items()):
        signatures = {sig for _, sig in members}
        descriptions = {clean(p['description']) for p, _ in members}
        status = 'HISTORICAL_CONFLICT' if len(signatures) != 1 or len(descriptions) != 1 else 'HISTORICAL_REVIEW'
        rows.append((group, members, status))
    if review_path is not None:
        # Exclusive create, deliberately incompatible with load_source_csv.
        with Path(review_path).open('x', encoding='utf-8-sig', newline='') as out:
            writer = csv.writer(out)
            writer.writerow(('candidate_basis', 'observed_publisher', 'observed_unit', 'observations', 'distinct_rms_signatures', 'status', 'source_locator'))
            for (kind, catalog, position, edition, unit), members, status in rows:
                # Guard text fields from spreadsheet formula execution.
                safe = lambda s: "'" + s if s.startswith(('=', '+', '-', '@', '\t', '\r')) else s
                locator = ';'.join(f"{p['pair_id']}:{p['position_id']}" for p, _ in members)
                writer.writerow((safe(f'{kind} {catalog} {position}'), safe(edition), safe(unit), len(members), len({sig for _, sig in members}), status, safe(locator)))
    with path.open('rb') as source:
        digest = hashlib.file_digest(source, 'sha256').hexdigest()
    result = {'source_sha256': digest,
            'estimates': len(estimates), 'positions': len(positions), 'rms_links': len(links),
            'excluded_source_pairs': len(excluded), 'dangling_or_ambiguous_links': dangling,
            'excluded_positions': dict(sorted(reasons.items())),
            'candidate_groups': len(rows), 'candidate_observations': sum(len(m) for _, m, _ in rows),
            'candidate_status': dict(Counter(status for _, _, status in rows)),
            'normative_verified': 0, 'prices_imported': 0}
    if include_candidates:
        result['candidates'] = [dict(kind=g[0], catalog=g[1], position=g[2], edition=g[3], unit=g[4],
            unit_raw=members[0][0]['unit_raw'], description=clean(members[0][0]['description']),
            status=status, locator=';'.join(f"{p['pair_id']}:{p['position_id']}" for p, _ in members))
            for g, members, status in rows]
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('database', type=Path)
    parser.add_argument('--review-csv', type=Path, help='Private review file; never an import-ready catalog')
    args = parser.parse_args()
    print(json.dumps(audit(args.database, args.review_csv), indent=2, ensure_ascii=False))


if __name__ == '__main__':
    main()
