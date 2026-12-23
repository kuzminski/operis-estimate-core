import json
import sqlite3
import tempfile
import unittest
from pathlib import Path

from ingest_archive import build, contexts, sha
from test_ingest_ath import SYN


SCHEMA = '''
CREATE TABLE estimates(pair_id TEXT PRIMARY KEY,ath_sha256 TEXT);
CREATE TABLE positions(pair_id,position_id,element_no,publisher,catalog_type,catalog_pos_full,catalog_no,position_no,basis_extra,basis_flag,description,ordinal,unit_raw,quantity);
CREATE TABLE rms_master(pair_id,rms_ref,type,resource_name,resource_id,unit);
CREATE TABLE position_rms(pair_id,position_id,rms_ref,type,resource_name,resource_id,resource_unit,norm_nz,np,amount_il);
CREATE TABLE donor_source(pair_id PRIMARY KEY,source_file,source_path,source_drive_id,copy_drive_id,sha256,status,import_stage,import_note);
CREATE TABLE reference_source_family(pair_id PRIMARY KEY,family_id,relationship);
CREATE TABLE ath_position_context(pair_id,position_id,source_line,fields_json,position_modifiers_json,rms_fields_json);
CREATE VIEW donor_catalog_candidates AS SELECT p.* FROM positions p JOIN donor_source s USING(pair_id)
WHERE s.status='ATH_ONLY_CANDIDATE' AND EXISTS(SELECT 1 FROM position_rms r WHERE r.pair_id=p.pair_id AND r.position_id=p.position_id);
'''


class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.base = self.root/'base.sqlite'
        self.out = self.root/'out.sqlite'
        with sqlite3.connect(self.base) as con:
            con.executescript(SCHEMA)
        con.close()
        self.raw = SYN.replace(b'pr=NORMA', b'wf=4\npr=NORMA').replace(b'nu=1\n',b'nu=1\nob=2\n').replace(b'np=1\n', b'np=1\nil=2\n')
        self.held = self.raw.replace(b'Test work',b'Holdout work').replace(b'X-01',b'Y-01')
        self.manifest = dict(base_sha256=sha(self.base.read_bytes()),license_basis='synthetic only',permitted_use='test',sources=[])
        for name, raw, family, status in (('a.ath',self.raw,'A','ATH_ONLY_CANDIDATE'),('b.ath',self.held,'B','HOLDOUT_BENCHMARK')):
            (self.root/name).write_bytes(raw)
            self.manifest['sources'].append(dict(file=name,sha256=sha(raw),family_id=family,status=status))

    def test_candidate_context_and_physical_holdout(self):
        before=self.base.read_bytes()
        result=build(self.base,self.out,self.manifest,self.root)
        self.assertEqual(self.base.read_bytes(),before)
        self.assertEqual(result['keys_after'],2)
        self.assertEqual(result['normative_verified'],0)
        self.assertEqual(result['prices_imported'],0)
        with sqlite3.connect(self.out) as db:
            self.assertEqual(db.execute('SELECT count(*) FROM donor_source').fetchone()[0],1)
            self.assertEqual(db.execute('SELECT family_id FROM reference_source_family').fetchone()[0],'A')
            self.assertEqual(db.execute('SELECT quantity FROM positions WHERE position_id="10"').fetchone()[0],'2')
            links=json.loads(db.execute('SELECT rms_fields_json FROM ath_position_context WHERE position_id="10"').fetchone()[0])
            self.assertEqual(dict(links[0]['fields'])['il'],'2')
            self.assertNotIn('ce',dict(links[0]['fields']))
            self.assertFalse(db.execute('SELECT 1 FROM estimates WHERE ath_sha256=?',(sha(self.held),)).fetchone())
        db.close()

    def test_family_conflict_rejected(self):
        self.manifest['sources'][1]['family_id']='A'
        with self.assertRaisesRegex(ValueError,'overlaps'):
            build(self.base,self.out,self.manifest,self.root)
        self.assertFalse(self.out.exists())

    def test_source_hash_mismatch_no_partial_output(self):
        (self.root/'b.ath').write_bytes(b'tampered')
        with self.assertRaisesRegex(ValueError,'hash mismatch'):
            build(self.base,self.out,self.manifest,self.root)
        self.assertFalse(self.out.exists())

    def test_unsupported_version(self):
        with self.assertRaises(ValueError):
            contexts(self.raw.replace(b'wf=4',b'wf=5'))


if __name__=='__main__':
    unittest.main()
