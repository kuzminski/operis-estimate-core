"""Local, price-free bridge from a Core CSV to reviewed Norma candidates."""
import argparse
import csv
import hashlib
import io
import json
import math
import re
import unicodedata
from collections import Counter
from decimal import Decimal, InvalidOperation
from pathlib import Path

from donor_audit import audit
from ingest_pdf_hints import load_hints, rank_hints

HEADERS = ('Lp', 'Podstawa', 'Opis', 'JM', 'Ilość')
BASIS = re.compile(r'(KNR(?:-W)?|KNNR|KSNR) ([A-Z0-9-]+) (\d{4}-\d{2,4})', re.I)


def norm(text):
    text = unicodedata.normalize('NFKD', str(text).casefold().replace('ł', 'l'))
    return ' '.join(''.join(c for c in text if not unicodedata.combining(c)).split())


def unit_key(text):
    value = norm(text)
    return {'szt.': 'szt', 'kpl.': 'kpl'}.get(value, value)


def tokens(text):
    return set(re.findall(r'[a-z]+|\d+(?:[.,]\d+)?', norm(text))) - {'i', 'z', 'w', 'na', 'do', 'o', 'dla', 'od', 'lub', 'po', 'oraz'}


def field(text):
    if not isinstance(text, str) or not text.strip() or any(ord(c) < 32 for c in text):
        raise ValueError('Missing field or control character')
    return text.strip()


def quantity(text):
    text = field(text).replace(',', '.')
    if not re.fullmatch(r'[+-]?\d+(?:\.\d{1,12})?', text) or len(text) > 40:
        raise ValueError('Invalid quantity; no implicit unit conversion')
    try:
        value = Decimal(text)
    except InvalidOperation as exc:
        raise ValueError('Invalid quantity') from exc
    return format(value, 'f')


def read_input(path):
    with Path(path).open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f, delimiter=';')
        if tuple(reader.fieldnames or ()) != HEADERS:
            raise ValueError('Expected Core CSV: ' + ';'.join(HEADERS))
        rows = []
        seen = set()
        for row in reader:
            if None in row or None in row.values():
                raise ValueError('Malformed input row')
            ordinal = field(row['Lp'])
            if not ordinal.isdecimal() or ordinal in seen:
                raise ValueError('Duplicate or invalid ordinal')
            seen.add(ordinal)
            rows.append(dict(ordinal=ordinal, description=field(row['Opis']), unit=field(row['JM']),
                             quantity=quantity(row['Ilość']), supplied=row['Podstawa'].strip()))
    if not rows:
        raise ValueError('No input rows')
    return rows


def code(c):
    return f"{c['kind']} {c['catalog']} {c['position']}"


def candidate_id(c):
    return hashlib.sha256(json.dumps(c, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def build_review(input_path, database, tables_path):
    rows = read_input(input_path)
    report = audit(database, include_candidates=True)
    candidates = [c for c in report['candidates'] if BASIS.fullmatch(code(c))]
    pdf_hints = load_hints(database)
    tables = []
    with Path(tables_path).open(encoding='utf-8-sig') as f:
        for line in f:
            if line.strip():
                t = json.loads(line)
                title, number, name = (t[k] for k in ('CatalogTitle', 'Table', 'Name'))
                if name and isinstance(name, str) and isinstance(title, str) and isinstance(number, str):
                    tables.append((title, number, name, tokens(name)))
    table_keys = {(norm(title), number) for title, number, _, _ in tables}
    frequencies = Counter(word for _, _, _, words in tables for word in words)
    weights = {word: math.log1p(len(tables) / count) for word, count in frequencies.items()}
    def score(query, words):
        # Ranking only, not a probability or confirmation of technological equivalence.
        overlap = query & words
        return sum(weights.get(w, 1) for w in sorted(overlap)) / max(1, sum(weights.get(w, 1) for w in sorted(query | words)))
    for row in rows:
        query = tokens(row['description'])
        matching = [c for c in candidates if unit_key(c['unit']) == unit_key(row['unit'])]
        if row['supplied']:
            matching = [c for c in matching if norm(code(c)) == norm(row['supplied'])]
        ranked = sorted(((score(query, tokens(c['description'])), c) for c in matching),
                        key=lambda pair: (-pair[0], code(pair[1]), pair[1]['edition']))
        row['candidates'] = [dict(c, id=candidate_id(c), code=code(c), rank_score=round(s, 4), weak_overlap=s < 0.1)
                             for s, c in ranked if s > 0 or row['supplied']][:3]
        supplied = BASIS.fullmatch(row['supplied'])
        if supplied and not row['candidates']:
            kind, catalog, position = supplied.groups()
            declared = dict(code=row['supplied'], status='SOURCE_DECLARED',
                            table_present=(norm(kind + ' ' + catalog), position[:4]) in table_keys,
                            unit=row['unit'], description=row['description'], locator='input:' + row['ordinal'])
            row['candidates'].append(dict(declared, id=candidate_id(declared)))
        ranked_tables = sorted(((score(query, words), title, number, name) for title, number, name, words in tables), reverse=True)
        seen = set()
        row['table_hints'] = []
        for s, title, number, name in ranked_tables:
            if s <= 0 or len(row['table_hints']) == 3:
                break
            if (title, number) in seen:
                continue
            seen.add((title, number))
            row['table_hints'].append(dict(catalog=title, table=number, name=name, rank_score=round(s, 4), weak_overlap=s < 0.1, status='TABLE_ONLY'))
        if pdf_hints:
            row['pdf_hints'] = rank_hints(pdf_hints, query, row['unit'], row['supplied'], score, tokens, unit_key, norm)
        row['selected'] = ''
    return dict(schema=1, rows=rows, donor_sha256=report['source_sha256'],
                table_sha256=hashlib.sha256(Path(tables_path).read_bytes()).hexdigest(),
                input_sha256=hashlib.sha256(Path(input_path).read_bytes()).hexdigest(),
                catalog_norms_verified=0, prices_included=0)


def csv_safe(text):
    if text.lstrip().startswith(('=', '+', '-', '@')):
        raise ValueError('Unsafe spreadsheet text')
    return text


def selected_rows(review, fresh):
    if any(review.get(k) != fresh[k] for k in ('schema', 'donor_sha256', 'table_sha256', 'input_sha256')):
        raise ValueError('Stale review or different source')
    if len(review['rows']) != len(fresh['rows']):
        raise ValueError('Review row count changed')
    for old, row in zip(review['rows'], fresh['rows']):
        if {k: v for k, v in old.items() if k != 'selected'} != {k: v for k, v in row.items() if k != 'selected'}:
            raise ValueError('Review was modified outside selected field')
        selected = old['selected']
        if type(selected) is int and 1 <= selected <= len(row['candidates']):
            selected = row['candidates'][selected - 1]['id']
        if not isinstance(selected, str):
            raise ValueError('Selection must be empty, candidate ID or index 1-3')
        candidate = next((c for c in row['candidates'] if c['id'] == selected), None)
        if selected and (candidate is None or candidate['status'] not in ('HISTORICAL_REVIEW', 'CATALOG_BASIS_REVIEW', 'SOURCE_DECLARED')):
            raise ValueError('Selection missing or conflicted; resolve in Norma')
        yield row, candidate


def render_csv(rows, stream):
    writer = csv.writer(stream, delimiter=';', lineterminator='\r\n')
    writer.writerow(HEADERS)
    for row, c in rows:
        writer.writerow((row['ordinal'], csv_safe(c['code']) if c else '', csv_safe(row['description']),
                         csv_safe(row['unit']), row['quantity'].replace('.', ',')))


def render_ath(rows, title):
    # Experimental sparse ATH, not a Norma-authored document or a verified import format.
    # Never invent a producer serial, checksum, unit code, norm, price or catalog column.
    lines = ['[KOSZTORYS ATHENASOFT]', 'wf=5', 'pr=OPERIS\t0.1', 'nan=' + field(title), 'wan=PLN', '']
    for index, (row, c) in enumerate(rows, 1):
        if c is None or c['status'] not in ('HISTORICAL_REVIEW', 'CATALOG_BASIS_REVIEW'):
            raise ValueError('ATH probe requires reviewed, eligible catalog bases; historical RMS is never exported')
        unit = c['unit_raw'].split('\t')
        if len(unit) != 2 or not re.fullmatch(r'\d{3}', unit[1]) or unit_key(unit[0]) != unit_key(row['unit']):
            raise ValueError('Unknown or incompatible native unit code')
        pd = '\t'.join([field(c['edition']), field(c['kind']), field(c['catalog'] + ' ' + c['position']),
                        field(c['catalog']), field(c['position']), '', '1'])
        q = row['quantity'].replace('.', ',')
        lines += ['[POZYCJA]', f'id={index}', 'pd=' + pd, 'na=' + field(row['description']),
                  f'nu={index}', 'ob=' + q + '\t' + q + '\t\t1', 'jm=' + field(unit[0]) + '\t' + unit[1],
                  '', '[PRZEDMIAR]', 'wo=' + q + '\t1\t' + q, '']
    return ('\r\n'.join(lines) + '\r\n').encode('cp1250', errors='strict')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('suggest', 'export'))
    parser.add_argument('--input', required=True, type=Path)
    parser.add_argument('--donors', required=True, type=Path)
    parser.add_argument('--tables', required=True, type=Path)
    parser.add_argument('--review', required=True, type=Path)
    parser.add_argument('--license-basis', required=True, help='Documented permission for local data use')
    parser.add_argument('--permitted-use', required=True, help='Documented allowed scope including export if used')
    parser.add_argument('--csv', type=Path)
    parser.add_argument('--ath-probe', type=Path)
    parser.add_argument('--title', default='OPERIS - PROBA')
    args = parser.parse_args()
    permission = dict(license_basis=field(args.license_basis), permitted_use=field(args.permitted_use))
    fresh = build_review(args.input, args.donors, args.tables)
    fresh['permission'] = permission
    if args.mode == 'suggest':
        with args.review.open('x', encoding='utf-8') as f:
            json.dump(fresh, f, ensure_ascii=False, indent=2)
        print(json.dumps({'positions': len(fresh['rows']), 'with_donor_candidates': sum(bool(r['candidates']) for r in fresh['rows']),
                          'with_table_hints': sum(bool(r['table_hints']) for r in fresh['rows']), 'norms_verified': 0}))
        return
    if not args.csv and not args.ath_probe:
        parser.error('Specify --csv and/or --ath-probe')
    review = json.loads(args.review.read_text(encoding='utf-8'))
    if review.get('permission') != permission:
        raise ValueError('Permission record changed since review')
    rows = list(selected_rows(review, fresh))
    ath = render_ath(rows, args.title) if args.ath_probe else None
    if args.ath_probe and (args.ath_probe.suffix.lower() != '.ath' or not args.ath_probe.name.startswith('PROBA_')):
        parser.error('Experimental ATH filename must start with PROBA_')
    if args.csv and (args.csv.suffix.lower() != '.csv' or not args.csv.name.startswith('PROBA_')):
        parser.error('CSV filename must start with PROBA_')
    if args.csv and any(c is None for _, c in rows) and not args.csv.name.startswith('PROBA_INCOMPLETE_'):
        parser.error('Unresolved rows require PROBA_INCOMPLETE_ filename')
    # Prepare and validate the entire output before opening any output path.
    csv_text = None
    if args.csv:
        buffer = io.StringIO(newline='')
        render_csv(rows, buffer)
        csv_text = buffer.getvalue()
    for path in (args.csv, args.ath_probe):
        if path and path.exists():
            raise FileExistsError(path)
    if args.csv:
        with args.csv.open('x', encoding='utf-8-sig', newline='') as f:
            f.write(csv_text)
    if args.ath_probe:
        with args.ath_probe.open('xb') as f:
            f.write(ath)
    print(json.dumps({'positions': len(rows), 'selected': sum(c is not None for _, c in rows), 'norms_verified': 0, 'prices_included': 0}))


if __name__ == '__main__':
    main()
