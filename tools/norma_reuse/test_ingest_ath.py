import sqlite3
import tempfile
import unittest
from pathlib import Path
from ingest_ath import ingest, parse


SYN = '''[KOSZTORYS ATHENASOFT]
pr=NORMA\tTEST
[RMS ZEST 1]
ty=R
na=Test resource\t0
id=999\t1
jm=r-g\t149
ce=9999
[POZYCJA]
id=10
pd=TEST\tKNR\tX-01 0001-01\tX-01\t0001-01\t\t1
na=Test work
nu=1
jm=m\t040
cj=12345
[RMS 1]
nz=1\t0\t1
np=1
-[POZYCJA]
id=11
pd=TEST\tKNR\tX-01 0001-02\tX-01\t0001-02\t\t1
na=Inactive
-[RMS 1]
nz=999\t0\t999
[POZYCJA]
id=12
pd=TEST\tKNR\tX-01 0001-03\tX-01\t0001-03\t\t1
na=Modified test work
jm=m\t040
[MNOŻNIKI RMS]
wr=2\t\t2
[RMS 1]
nz=2\t0\t2
np=1
'''.encode('cp1250')


class IngestTests(unittest.TestCase):
    def test_inactive_and_modifiers(self):
        positions, masters, links, inactive = parse(SYN)
        self.assertEqual([p[0] for p in positions], ['10', '12'])
        self.assertEqual(inactive, 1)
        self.assertEqual(len(masters), 1)
        self.assertEqual(len(links), 2)
        self.assertEqual(positions[0][7], '')
        self.assertIn('REVIEW_MULTIPLIERS', positions[1][7])
        self.assertEqual(links[0][2], '1\t0\t1')

    def test_orphan_and_duplicate_ids_rejected(self):
        with self.assertRaises(ValueError):
            parse(SYN.replace(b'[RMS 1]', b'[RMS 2]'))
        with self.assertRaises(ValueError):
            parse(SYN.replace(b'id=12', b'id=10'))

    def test_binary_or_invalid_input_rejected(self):
        with self.assertRaises(ValueError):
            parse(b'NORMA-KST004062 Szyfr')

    def test_append_duplicate_and_scrub(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            base, out = root/'base.sqlite', root/'out.sqlite'
            db = sqlite3.connect(base)
            db.executescript('''
            CREATE TABLE estimates(pair_id TEXT PRIMARY KEY, kst_version, ath_writer_version, object, address, investor, date, price_level, ath_total_wk, ath_sha256, kst_sha256);
            CREATE TABLE positions(pair_id,position_id,element_no,publisher,catalog_type,catalog_pos_full,catalog_no,position_no,basis_extra,basis_flag,description,ordinal,quantity,unit_raw,unit_cost,cost_components,value_components);
            CREATE TABLE rms_master(pair_id,rms_ref,type,resource_name,resource_id,unit,price_ce,price_cw,total_amount_il,price_source);
            CREATE TABLE position_rms(pair_id,position_id,rms_ref,type,resource_name,resource_id,resource_unit,resource_price,price_source,norm_nz,np,wa,wb,amount_il);
            CREATE TABLE measure_lines(pair_id,position_id,line_no,kind,raw);
            INSERT INTO estimates(pair_id,ath_sha256,investor,ath_total_wk) VALUES('OLD','test','private','12345');
            INSERT INTO measure_lines VALUES('OLD','1',1,'test','private');
            ''')
            db.close()
            a, b = root/'a.ath', root/'b.ath'
            a.write_bytes(SYN); b.write_bytes(SYN)
            before = base.read_bytes()
            stats = ingest(base, [a,b], out)
            self.assertEqual(stats['files_added'], 1)
            self.assertEqual(stats['duplicate_bytes'], 1)
            self.assertEqual(stats['active_positions'], 2)
            self.assertEqual(stats['normative_verified'], 0)
            self.assertEqual(base.read_bytes(), before)
            db = sqlite3.connect(out)
            self.assertEqual(db.execute('SELECT count(*) FROM positions').fetchone()[0], 2)
            self.assertEqual(db.execute("SELECT investor,ath_total_wk FROM estimates WHERE pair_id='OLD'").fetchone(), ('',''))
            self.assertEqual(db.execute('SELECT count(*) FROM measure_lines').fetchone()[0], 0)
            self.assertEqual(db.execute("SELECT count(*) FROM rms_master WHERE coalesce(price_ce,'')<>''").fetchone()[0], 0)
            db.close()
            with self.assertRaises(FileExistsError):
                ingest(base, [a], out)


if __name__ == '__main__':
    unittest.main()
