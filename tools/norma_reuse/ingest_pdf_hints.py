"""Conservative PDF basis observations, never authoritative catalog entries."""
import argparse
import hashlib
import json
import re
import sqlite3
import subprocess
from collections import Counter
from pathlib import Path

ROW = re.compile(r'^\s*\d[\d.]*\s+(KNR(?:-W)?|KNNR|KSNR)\s+((?:[0-9][0-9A-Z]*|AT)(?:-[0-9A-Z]+)?)\s+(.+)$', re.I)
COLUMN = re.compile(r'^(\d{4}-\d{2,4})(?:\s+|$)')
NEXT = re.compile(r'^\s*(?:(?:d\.[\d.]+|\d+)\s+)?(\d{4}-\d{2,4})(?:\s+|$)', re.I)
UNIT = re.compile(r'\s{2,}(m[23²³]?|km|cm|mm|szt\.?|kpl\.?|kg|t|ha|dm3|m-g|r-g|mb|m2|m3|odc\.?|próba|szt\.-?m)\s*(?:$|\s+[-\d])', re.I)
MOD = re.compile(r'\b(?:analogi\w*|anal\.|analiza|indywidual\w*|krotnoś\w*|współczynnik\w*)', re.I)


def observations(text):
    for page, chunk in enumerate(text.split('\f'), 1):
        lines = chunk.splitlines()
        for i, line in enumerate(lines):
            m = ROW.match(line)
            if not m:
                continue
            kind, catalog, rest = m.groups()
            unit = UNIT.search(rest)
            if unit is None:
                continue
            title = rest[:unit.start()].strip()
            direct = COLUMN.match(title)
            if direct:
                position = direct[1]
                title = title[direct.end():].strip()
            else:
                if i+1 >= len(lines):
                    continue
                next_line = NEXT.match(lines[i+1])
                if next_line is None:
                    continue
                position = next_line[1]
            # Keep only the first printed description line; do not infer missing continuation.
            if not title or not any(c.isalpha() for c in title):
                continue
            # Inspect adjacent lines until next position or measure total; marks are hints, not exhaustive.
            context = [line]
            for following in lines[i+1:i+5]:
                if ROW.match(following) or re.search(r'\bRAZEM\b', following):
                    break
                context.append(following)
            status = 'PDF_MODIFICATION_HINT' if MOD.search(' '.join(context)) else 'PDF_OBSERVED'
            yield (page, i+1, kind.upper(), catalog.upper(), position, unit[1], ' '.join(title.split()), status)


def ingest(base, paths, output):
    base, output = Path(base).resolve(strict=True), Path(output).resolve()
    output.touch(exist_ok=False)
    source = sqlite3.connect(base.as_uri()+'?mode=ro', uri=True)
    db = sqlite3.connect(output)
    stats = Counter()
    try:
        source.backup(db)
        db.executescript('''
        CREATE TABLE IF NOT EXISTS pdf_sources (sha256 TEXT PRIMARY KEY, source_name TEXT, status TEXT, pages INTEGER);
        CREATE TABLE IF NOT EXISTS pdf_hints (sha256 TEXT, page INTEGER, line INTEGER, kind TEXT, catalog TEXT, position TEXT, unit TEXT, description_excerpt TEXT, status TEXT, PRIMARY KEY(sha256,page,line));
        ''')
        known = {r[0] for r in db.execute('SELECT sha256 FROM pdf_sources')}
        for path in sorted(map(Path, paths)):
            stats['files_seen'] += 1
            digest = hashlib.sha256(path.read_bytes()).hexdigest()
            if digest in known:
                stats['duplicate_bytes'] += 1
                continue
            p = subprocess.run(['pdftotext','-layout',str(path),'-'], capture_output=True, timeout=120)
            if p.returncode:
                stats['extraction_errors'] += 1
                continue
            text = p.stdout.decode('utf-8',errors='strict')
            rows = list(observations(text))
            status = 'EXTRACTED' if rows else ('NO_TEXT' if not text.strip() else 'NO_SUPPORTED_ROWS')
            db.execute('INSERT INTO pdf_sources VALUES (?,?,?,?)',(digest,path.name,status,text.count('\f')))
            db.executemany('INSERT INTO pdf_hints VALUES (?,?,?,?,?,?,?,?,?)', [(digest,*r) for r in rows])
            known.add(digest)
            stats[status] += 1
            stats['observations'] += len(rows)
        db.commit()
        if db.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise ValueError('SQLite integrity check failed')
        ath = set(db.execute("SELECT DISTINCT catalog_type,catalog_no,position_no FROM positions WHERE catalog_type<>'' AND catalog_no<>'' AND position_no<>''"))
        pdf = set(db.execute('SELECT DISTINCT kind,catalog,position FROM pdf_hints'))
        stats.update(ath_bases=len(ath),pdf_bases=len(pdf),new_pdf_bases=len(pdf-ath),union_bases=len(ath|pdf),normative_verified=0)
        return dict(stats)
    except Exception:
        db.close()
        output.unlink(missing_ok=True)
        raise
    finally:
        db.close(); source.close()


def load_hints(database):
    """Return only navigation evidence; never add these rows to selectable donors."""
    path = Path(database).resolve(strict=True)
    with sqlite3.connect(path.as_uri()+'?mode=ro', uri=True) as db:
        db.row_factory = sqlite3.Row
        if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='pdf_hints'").fetchone():
            return []
        return [dict(row) for row in db.execute(
            'SELECT kind,catalog,position,unit,description_excerpt,status,sha256,page,line FROM pdf_hints ORDER BY sha256,page,line')]


def rank_hints(hints, query, unit, supplied, score, tokens, unit_key, norm):
    best = {}
    for h in hints:
        if unit_key(h['unit']) != unit_key(unit):
            continue
        code = f"{h['kind']} {h['catalog']} {h['position']}"
        if supplied and norm(code) != norm(supplied):
            continue
        value = score(query, tokens(h['description_excerpt']))
        if value <= 0 and not supplied:
            continue
        if code not in best or value > best[code][0]:
            best[code] = (value, dict(code=code, unit=h['unit'], description_excerpt=h['description_excerpt'],
                status=h['status'], rank_score=round(value, 4), locator=f"{h['sha256']}:p{h['page']}:l{h['line']}"))
    return [h for _, h in sorted(best.values(), key=lambda x: (-x[0], x[1]['code']))[:3]]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base',required=True,type=Path)
    parser.add_argument('--input',required=True,type=Path)
    parser.add_argument('--output',required=True,type=Path)
    parser.add_argument('--license-basis',required=True)
    parser.add_argument('--permitted-use',required=True)
    a = parser.parse_args()
    if not a.license_basis.strip() or not a.permitted_use.strip():
        parser.error('Documented permission required')
    print(json.dumps(ingest(a.base,[p for p in a.input.rglob('*') if p.is_file() and p.suffix.lower()=='.pdf'],a.output),indent=2))


if __name__ == '__main__':
    main()
