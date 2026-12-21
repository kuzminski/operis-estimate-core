"""Append observed ATH positions to a private Stage 2 SQLite copy, without prices."""
import argparse
import hashlib
import json
import re
import sqlite3
from collections import Counter
from pathlib import Path

from ath_field_rules import position_markers, rms_requires_review

SECTION = re.compile(r'^(-?)\[([^\]\r\n]+)\][ \t]*$', re.M)


def parse(raw, *, evidence=None):
    text = raw.decode('cp1250').replace('\r\n', '\n').replace('\r', '\n')
    sections = list(SECTION.finditer(text))
    if not sections or sections[0].groups() != ('', 'KOSZTORYS ATHENASOFT'):
        raise ValueError('Not a supported ATH document')
    master, positions, links = {}, [], []
    current = None
    inactive = 0
    element = ''
    for i, match in enumerate(sections):
        disabled, name = match.groups()
        end = sections[i + 1].start() if i + 1 < len(sections) else len(text)
        fields = dict(line.split('=', 1) for line in text[match.end():end].split('\n') if '=' in line)
        if disabled:
            if name == 'POZYCJA':
                inactive += 1
                current = None
            continue
        if name.startswith('ELEMENT '):
            element = name.split(' ', 1)[1]
            current = None
        elif re.fullmatch(r'RMS ZEST \d+', name):
            ref = name.split()[-1]
            if ref in master:
                raise ValueError('Duplicate RMS master reference')
            master[ref] = tuple(fields.get(k, '') for k in ('ty', 'na', 'id', 'jm'))
        elif name == 'POZYCJA':
            basis = fields.get('pd', '').split('\t')
            if len(basis) != 7 or not fields.get('id'):
                raise ValueError('Unsupported position basis or missing ID')
            publisher, kind, full, catalog, position, extra, flag = basis
            # These are observed modifications, not authoritative interpretations of flags.
            markers, modern = position_markers(fields, basis)
            if evidence is not None: evidence[fields['id']] = modern
            if markers:
                extra += ' | REVIEW_FIELDS:' + ','.join(markers)
            current = [fields['id'], element, publisher, kind, full, catalog, position,
                       extra, flag, fields.get('na', ''), fields.get('nu', ''), fields.get('jm', '')]
            positions.append(current)
        elif name == 'MNOŻNIKI RMS' and current is not None:
            if any(fields.get(k, '').split('\t')[0] not in ('', '1', '1.0', '1,0') for k in ('wr', 'wm', 'ws')):
                current[7] += ' | REVIEW_MULTIPLIERS'
        elif re.fullmatch(r'RMS \d+', name):
            if current is None:
                raise ValueError('RMS outside active position')
            links.append((current[0], name.split()[-1], fields.get('nz', ''), fields.get('np', ''), fields.get('op', '')))
            if rms_requires_review(fields, master.get(name.split()[-1]), modern):
                if 'REVIEW_RMS_FLAGS' not in current[7]:
                    current[7] += ' | REVIEW_RMS_FLAGS'
    if len({p[0] for p in positions}) != len(positions) or any(r[1] not in master for r in links):
        raise ValueError('Duplicate position ID or dangling RMS')
    return positions, master, links, inactive


def ingest(base, paths, output):
    base, output = Path(base).resolve(strict=True), Path(output).resolve()
    if output.exists():
        raise FileExistsError(output)
    source = sqlite3.connect(base.as_uri() + '?mode=ro', uri=True)
    # Exclusive creation; never alter the source.
    output.touch(exist_ok=False)
    db = sqlite3.connect(output)
    try:
        source.backup(db)
        # Strip original project metadata, prices, extended totals and quantities.
        db.executescript('''
        UPDATE estimates SET object='', address='', investor='', date='', price_level='', ath_total_wk='', kst_sha256='';
        UPDATE positions SET quantity='', unit_cost='', cost_components='', value_components='';
        UPDATE rms_master SET price_ce='', price_cw='', total_amount_il='', price_source='';
        UPDATE position_rms SET resource_price='', price_source='', wa='', wb='', amount_il='';
        DELETE FROM measure_lines;
        CREATE TABLE IF NOT EXISTS ath_basis_evidence (pair_id TEXT, position_id TEXT, source_sha256 TEXT, rule_version TEXT, PRIMARY KEY(pair_id,position_id));
        CREATE TABLE IF NOT EXISTS ingest_sources (sha256 TEXT PRIMARY KEY, source_name TEXT, status TEXT, active_count INTEGER, inactive_count INTEGER);
        ''')
        known = {r[0] for r in db.execute('SELECT ath_sha256 FROM estimates')}
        before = {tuple(r) for r in db.execute("SELECT catalog_type,catalog_no,position_no FROM positions WHERE catalog_type<>'' AND catalog_no<>'' AND position_no<>''")}
        stats = Counter()
        for path in sorted(map(Path, paths)):
            raw = path.read_bytes()
            digest = hashlib.sha256(raw).hexdigest()
            stats['files_seen'] += 1
            if digest in known:
                stats['duplicate_bytes'] += 1
                continue
            try:
                evidence = {}
                positions, master, links, inactive = parse(raw, evidence=evidence)
            except (UnicodeError, ValueError):
                stats['rejected_files'] += 1
                continue
            pair = 'ATH_' + digest
            db.execute('INSERT INTO estimates(pair_id,ath_sha256) VALUES (?,?)', (pair,digest))
            for p in positions:
                db.execute('INSERT INTO positions(pair_id,position_id,element_no,publisher,catalog_type,catalog_pos_full,catalog_no,position_no,basis_extra,basis_flag,description,ordinal,unit_raw) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)', (pair,*p))
            db.executemany('INSERT INTO ath_basis_evidence VALUES (?,?,?,?)', [(pair,p[0],digest,'STANDARD-1') for p in positions if evidence.get(p[0]) and not p[7].strip() and p[8]=='1'])
            for ref, m in master.items():
                db.execute('INSERT INTO rms_master(pair_id,rms_ref,type,resource_name,resource_id,unit) VALUES (?,?,?,?,?,?)', (pair,ref,*m))
            for pos, ref, nz, np, op in links:
                db.execute('INSERT INTO position_rms(pair_id,position_id,rms_ref,type,resource_name,resource_id,resource_unit,norm_nz,np) VALUES (?,?,?,?,?,?,?,?,?)', (pair,pos,ref,*master[ref],nz,np))
            db.execute('INSERT INTO ingest_sources VALUES (?,?,?,?,?)', (digest,path.name,'HISTORICAL_ONLY',len(positions),inactive))
            known.add(digest)
            stats.update(files_added=1, active_positions=len(positions), inactive_positions=inactive, rms_masters=len(master), rms_links=len(links))
        after = {tuple(r) for r in db.execute("SELECT catalog_type,catalog_no,position_no FROM positions WHERE catalog_type<>'' AND catalog_no<>'' AND position_no<>''")}
        stats.update(bases_before=len(before), bases_after=len(after), new_bases=len(after-before), normative_verified=0)
        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise ValueError('SQLite integrity check failed')
        db.commit()
        db.execute('VACUUM')
        return dict(stats)
    except Exception:
        db.close()
        output.unlink(missing_ok=True)
        raise
    finally:
        source.close()
        db.close()


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--base', required=True, type=Path)
    p.add_argument('--output', required=True, type=Path)
    p.add_argument('--input', required=True, type=Path, help='Directory containing ATH files')
    p.add_argument('--license-basis', required=True)
    p.add_argument('--permitted-use', required=True)
    args = p.parse_args()
    if not args.license_basis.strip() or not args.permitted_use.strip():
        p.error('Documented permission required')
    paths = [f for f in args.input.rglob('*') if f.is_file() and f.name.lower().endswith(('.ath', '.ath.bin'))]
    print(json.dumps(ingest(args.base, paths, args.output), indent=2))


if __name__ == '__main__':
    main()
