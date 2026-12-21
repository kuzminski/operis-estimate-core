import csv
import io
import json
from pathlib import Path
import unittest
import test_donor_audit as donor_tests
from norma_template import build_review, read_input, selected_rows, render_csv, render_ath


class TemplateTests(unittest.TestCase):
    setUp = donor_tests.DonorAuditTests.setUp
    add = donor_tests.DonorAuditTests.add
    def inputs(self):
        self.add('A', 'a')
        self.db.execute("UPDATE positions SET catalog_type='KNR', catalog_no='X-01', description='Montaż rurociągu'")
        self.db.commit()
        base = Path(self.tmp.name)
        input_path = base / 'input.csv'
        input_path.write_text('Lp;Podstawa;Opis;JM;Ilość\n1;;Montaż rurociągu;m;1,25\n2;;Inna robota;szt;2\n', encoding='utf-8-sig')
        tables = base / 'tables.jsonl'
        tables.write_text(json.dumps({'CatalogTitle':'SYN', 'Table':'9999','Name':'Montaż rurociągu'})+'\n', encoding='utf-8')
        return input_path, tables

    def test_suggest_preserves_rows_and_no_prices(self):
        inp, tables = self.inputs()
        review = build_review(inp, self.path, tables)
        self.assertEqual(len(review['rows']), 2)
        a, b = review['rows']
        self.assertEqual(a['quantity'], '1.25')
        self.assertEqual(len(a['candidates']), 1)
        self.assertEqual(a['selected'], '')
        self.assertEqual(a['table_hints'][0]['status'], 'TABLE_ONLY')
        self.assertEqual(b['candidates'], [])
        self.assertEqual(review['prices_included'], 0)
        self.assertEqual(review['catalog_norms_verified'], 0)

    def test_explicit_selection_and_partial_csv(self):
        inp, tables = self.inputs()
        review = build_review(inp, self.path, tables)
        fresh = build_review(inp, self.path, tables)
        review['rows'][0]['selected'] = 1
        rows = list(selected_rows(review, fresh))
        out = io.StringIO()
        render_csv(rows, out)
        records = list(csv.DictReader(io.StringIO(out.getvalue()), delimiter=';'))
        self.assertEqual(len(records), 2)
        self.assertEqual(records[0]['Podstawa'], 'KNR X-01 0001-01')
        self.assertEqual(records[0]['Ilość'], '1,25')
        self.assertEqual(records[1]['Podstawa'], '')
        with self.assertRaises(ValueError):
            render_ath(rows, 'test')
        # Single selected row is sufficient for a format probe only.
        text = render_ath(rows[:1], 'test').decode('cp1250')
        self.assertIn('pd=TEST\tKNR\tX-01 0001-01\tX-01\t0001-01\t\t1', text)
        self.assertIn('pr=OPERIS', text)
        self.assertNotIn('[RMS', text)
        self.assertNotIn('cj=', text)
        self.assertNotIn('[SUMA KONTROLNA]', text)

    def test_review_tampering_is_rejected(self):
        inp, tables = self.inputs()
        review = build_review(inp, self.path, tables)
        fresh = build_review(inp, self.path, tables)
        review['rows'][0]['quantity'] = '99'
        with self.assertRaises(ValueError):
            list(selected_rows(review, fresh))
        review = build_review(inp, self.path, tables)
        review['rows'][0]['selected'] = 'fabricated'
        with self.assertRaises(ValueError):
            list(selected_rows(review, fresh))

    def test_invalid_quantity_and_duplicate_row(self):
        inp, _ = self.inputs()
        inp.write_text('Lp;Podstawa;Opis;JM;Ilość\n1;;Test;m;NaN\n', encoding='utf-8-sig')
        with self.assertRaises(ValueError):
            read_input(inp)
        inp.write_text('Lp;Podstawa;Opis;JM;Ilość\n1;;Test;m;1\n1;;Test;m;1\n', encoding='utf-8-sig')
        with self.assertRaises(ValueError):
            read_input(inp)

    def test_existing_source_basis_is_distinct_from_donor(self):
        inp, tables = self.inputs()
        inp.write_text('Lp;Podstawa;Opis;JM;Ilość\n1;KNR X-02 9999-01;Test;m;3\n', encoding='utf-8-sig')
        review = build_review(inp, self.path, tables)
        fresh = build_review(inp, self.path, tables)
        row = review['rows'][0]
        self.assertEqual(row['candidates'][0]['status'], 'SOURCE_DECLARED')
        self.assertFalse(row['candidates'][0]['table_present'])
        row['selected'] = 1
        rows = list(selected_rows(review, fresh))
        out = io.StringIO()
        render_csv(rows, out)
        self.assertIn('KNR X-02 9999-01', out.getvalue())
        with self.assertRaises(ValueError):
            render_ath(rows, 'test')
