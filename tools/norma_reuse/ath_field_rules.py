"""Conservative ATH field interpretation, calibrated on a native STANDARD export.

Recognized serialization patterns are not proof of unmodified catalog norms.
"""
import argparse
import hashlib
import json
import re
import sqlite3
from collections import Counter
from pathlib import Path


def native_basis(fields, basis):
    p = fields.get('pd5', '').split('\t')
    return len(p) >= 3 and p[1] == 'KATSRC_KATAL' and p[2].strip() == f'{basis[1]} {basis[2]}'.strip() and basis[2] == f'{basis[3]} {basis[4]}'


def position_markers(fields, basis):
    modern = native_basis(fields, basis)
    markers = [k for k in ('uw', 'krn', 'nsn', 'prn') if fields.get(k, '').strip()]
    wcn = fields.get('wcn', '')
    if wcn.strip() and not (modern and wcn == '\t'.join(['1'] * 8)):
        markers.append('wcn')
    if fields.get('pd5', '').strip() and not modern:
        markers.append('pd5')
    return markers, modern


def rms_requires_review(fields, master, modern):
    np = fields.get('np', '')
    op = fields.get('op', '')
    if fields.get('uw', '').strip():
        return True
    if not modern:
        return bool(op.strip()) or np not in ('', '1')
    # Observed in the three-position owner reference export. Third field is
    # an opaque numeric reference, not interpreted as a modifier or quantity.
    if not (np in ('', '1', '0\t0\t0') or re.fullmatch(r'1\t0\t[1-9][0-9]*', np)):
        return True
    if not op.strip():
        return False
    return not (op == 'M\t0' and np == '0\t0\t0' and master and
                master[0].split('\t')[0] == 'M' and master[3].split('\t')[0] == '%')


def requalify(base, paths, output):
    # Use the same parser as future ingestion. Never infer discarded fields
    # from the summarized SQLite markers.
    from ingest_ath import parse
    base, output = Path(base).resolve(strict=True), Path(output).resolve()
    output.touch(exist_ok=False)
    source = sqlite3.connect(base.as_uri() + '?mode=ro', uri=True)
    db = sqlite3.connect(output)
    stats = Counter()
    try:
        source.backup(db)
        db.execute("CREATE TABLE IF NOT EXISTS ath_basis_evidence (pair_id TEXT, position_id TEXT, source_sha256 TEXT, rule_version TEXT, PRIMARY KEY(pair_id,position_id))")
        wanted = dict(db.execute("SELECT ath_sha256,pair_id FROM estimates WHERE substr(pair_id,1,4)='ATH_' AND pair_id='ATH_'||ath_sha256"))
        seen = set()
        for path in sorted(map(Path, paths)):
            raw = path.read_bytes(); digest = hashlib.sha256(raw).hexdigest()
            if digest not in wanted or digest in seen:
                continue
            seen.add(digest); pair = wanted[digest]
            evidence = {}
            positions, masters, links, inactive = parse(raw, evidence=evidence)
            # Exact equality of all retained position fields other than the
            # regenerated review markers. Validate RMS membership and raw norm.
            old = list(db.execute('SELECT position_id,element_no,publisher,catalog_type,catalog_pos_full,catalog_no,position_no,basis_extra,basis_flag,description,ordinal,unit_raw FROM positions WHERE pair_id=?', (pair,)))
            if sorted(tuple(p[:7]+p[8:]) for p in positions) != sorted(r[:7]+r[8:] for r in old):
                raise ValueError('Position identity mismatch for ' + digest)
            old_links = Counter(db.execute('SELECT position_id,rms_ref,norm_nz,np FROM position_rms WHERE pair_id=?', (pair,)))
            if old_links != Counter(tuple(l[:4]) for l in links):
                raise ValueError('RMS identity mismatch for ' + digest)
            if Counter(db.execute('SELECT rms_ref,type,resource_name,resource_id,unit FROM rms_master WHERE pair_id=?',(pair,))) != Counter((ref,*m) for ref,m in masters.items()):
                raise ValueError('RMS master mismatch for ' + digest)
            db.execute('DELETE FROM ath_basis_evidence WHERE pair_id=?',(pair,))
            db.executemany('INSERT INTO ath_basis_evidence VALUES (?,?,?,?)', [(pair,p[0],digest,'STANDARD-1') for p in positions if evidence.get(p[0]) and not p[7].strip() and p[8]=='1'])
            old_markers = {r[0]:r[7] for r in old}
            for p in positions:
                prior, current = old_markers[p[0]], p[7]
                if prior != current:
                    db.execute('UPDATE positions SET basis_extra=? WHERE pair_id=? AND position_id=?',(current,pair,p[0]))
                    stats['changed_positions'] += 1
                    if prior.strip() and not current.strip(): stats['cleared_review_markers'] += 1
                    if not prior.strip() and current.strip(): stats['added_review_markers'] += 1
            stats['replayed_sources'] += 1
            stats['replayed_positions'] += len(positions)
        stats['missing_sources'] = len(set(wanted)-seen)
        stats['legacy_sources_unchanged'] = db.execute('SELECT count(*) FROM estimates').fetchone()[0]-len(wanted)
        stats['native_basis_evidence'] = db.execute('SELECT count(*) FROM ath_basis_evidence').fetchone()[0]
        stats['normative_verified'] = 0
        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise ValueError('SQLite integrity check failed')
        db.commit()
        return dict(stats)
    except Exception:
        db.close(); output.unlink(missing_ok=True); raise
    finally:
        source.close(); db.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--base',required=True,type=Path)
    p.add_argument('--input',required=True,type=Path)
    p.add_argument('--output',required=True,type=Path)
    a = p.parse_args()
    files = [f for f in a.input.rglob('*') if f.is_file() and f.name.lower().endswith(('.ath','.ath.bin'))]
    print(json.dumps(requalify(a.base,files,a.output),indent=2))


def basis_options(rows, native_keys):
    """Keep RMS conflict metrics separate from explicit catalog-basis review.

    Only raw-source-backed modern records qualify for the extra option. No
    historical RMS is exported; differing descriptions are separate choices.
    """
    options = []
    for group, members, status in rows:
        variants = {}
        if status == 'HISTORICAL_CONFLICT':
            for p, sig in members:
                if (p['pair_id'], p['position_id']) in native_keys:
                    key = (' '.join(str(p['description'] or '').split()), p['unit_raw'])
                    variants.setdefault(key, []).append((p, sig))
        selected = [(members, status)] if not variants else [(v, 'CATALOG_BASIS_REVIEW') for _, v in sorted(variants.items())]
        for ms, state in selected:
            p = ms[0][0]
            options.append(dict(kind=group[0], catalog=group[1], position=group[2], edition=group[3], unit=group[4],
                unit_raw=p['unit_raw'], description=' '.join(str(p['description'] or '').split()), status=state,
                locator=';'.join(f"{q['pair_id']}:{q['position_id']}" for q, _ in ms)))
    return options


def load_native_keys(db):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='ath_basis_evidence'").fetchone():
        return set()
    return {tuple(r) for r in db.execute("SELECT e.pair_id,e.position_id FROM ath_basis_evidence e JOIN estimates s ON e.pair_id=s.pair_id AND e.source_sha256=s.ath_sha256 WHERE e.rule_version='STANDARD-1'")}


if __name__ == '__main__':
    main()
