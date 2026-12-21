import csv
import sqlite3
import tempfile
import unittest
from pathlib import Path
from donor_audit import audit


class DonorAuditTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / 'source.sqlite'
        self.db = sqlite3.connect(self.path)
        self.addCleanup(self.db.close)
        self.db.executescript('''
        CREATE TABLE estimates(pair_id, ath_sha256);
        CREATE TABLE positions(pair_id, position_id, catalog_type, catalog_no, position_no, publisher, unit_raw, description, basis_extra, basis_flag);
        CREATE TABLE position_rms(pair_id, position_id, rms_ref, type, resource_id, resource_unit, norm_nz);
        CREATE TABLE rms_master(pair_id, rms_ref);
        ''')

    def add(self, pair, digest, norm='1', extra='', master=True):
        self.db.execute('INSERT INTO estimates VALUES (?,?)', (pair, digest * 64))
        self.db.execute('INSERT INTO positions VALUES (?,?,?,?,?,?,?,?,?,?)', (pair, '1', 'SYN', '01', '0001-01', 'TEST', 'm\t040', 'Test work', extra, '1'))
        self.db.execute('INSERT INTO position_rms VALUES (?,?,?,?,?,?,?)', (pair, '1', '1', 'R', 'R1', 'r-g', norm))
        if master:
            self.db.execute('INSERT INTO rms_master VALUES (?,?)', (pair, '1'))
        self.db.commit()

    def test_conflict_never_verified(self):
        self.add('A', 'a')
        self.add('B', 'b', norm='2')
        result = audit(self.path)
        self.assertEqual(result['candidate_status'], {'HISTORICAL_CONFLICT': 1})
        self.assertEqual(result['normative_verified'], 0)
        self.assertEqual(result['prices_imported'], 0)

    def test_duplicates_and_missing_links_excluded(self):
        self.add('A', 'a')
        self.add('B', 'a')
        self.add('C', 'c', master=False)
        self.add('D', 'd', extra='test extra')
        result = audit(self.path)
        self.assertEqual(result['candidate_groups'], 0)
        self.assertEqual(result['excluded_source_pairs'], 2)
        self.assertEqual(result['dangling_or_ambiguous_links'], 1)
        self.assertEqual(sum(result['excluded_positions'].values()), 4)

    def test_review_csv_is_not_import_ready(self):
        self.add('A', 'a')
        output = Path(self.tmp.name) / 'review.csv'
        before = self.path.read_bytes()
        result = audit(self.path, output)
        self.assertEqual(result['candidate_status'], {'HISTORICAL_REVIEW': 1})
        with output.open(encoding='utf-8-sig', newline='') as f:
            row = next(csv.DictReader(f))
        self.assertNotIn('code', row)
        self.assertNotIn('unit', row)
        self.assertEqual(row['status'], 'HISTORICAL_REVIEW')
        self.assertEqual(self.path.read_bytes(), before)
        with self.assertRaises(FileExistsError):
            audit(self.path, output)
        with self.assertRaises(ValueError):
            audit(self.path, self.path)


if __name__ == '__main__':
    unittest.main()
