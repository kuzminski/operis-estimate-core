import unittest
from ath_field_rules import position_markers, rms_requires_review, basis_options, load_native_keys
import sqlite3


class FieldTests(unittest.TestCase):
    basis = ['TEST','KNR','9-99 9999-01','9-99','9999-01','','1']
    native = {'pd5':'TEST\tKATSRC_KATAL\tKNR 9-99 9999-01\t','wcn':'\t'.join(['1']*8)}

    def test_native_default_and_modified_fields(self):
        self.assertEqual(position_markers(self.native,self.basis),([],True))
        self.assertEqual(position_markers(dict(self.native,uw='analogia',krn='2'),self.basis),(['uw','krn'],True))
        self.assertEqual(position_markers(dict(self.native,wcn='1\t2'),self.basis),(['wcn'],True))

    def test_basis_mismatch_and_legacy(self):
        for pd5 in ('TEST\tKATSRC_UNDEF\tKNR 9-99 9999-01','TEST\tKATSRC_KATAL\tKNR 9-99 9999-02'):
            self.assertEqual(position_markers(dict(self.native,pd5=pd5),self.basis),(['wcn','pd5'],False))
        self.assertEqual(position_markers({'wcn':self.native['wcn']},self.basis),(['wcn'],False))

    def test_rms_flags(self):
        self.assertFalse(rms_requires_review({'np':'0\t0\t0'},None,True))
        self.assertFalse(rms_requires_review({'np':'1\t0\t123'},None,True))
        for np in ('1\t1\t123','0\t0\t1','1\t0\tx'):
            self.assertTrue(rms_requires_review({'np':np},None,True))
        self.assertTrue(rms_requires_review({'np':'0\t0\t0'},None,False))
        self.assertTrue(rms_requires_review({'np':'0\t0\t0','uw':'modified'},None,True))

    def test_percentage_type_checked(self):
        f={'np':'0\t0\t0','op':'M\t0'}
        self.assertFalse(rms_requires_review(f,('M\t1','test','1','%\t147'),True))
        self.assertTrue(rms_requires_review(f,('M','test','1','kg\t1'),True))
        self.assertTrue(rms_requires_review(f,None,True))
        self.assertTrue(rms_requires_review(dict(f,op='R\t82'),('R','test','1','%\t147'),True))

    def test_conflicts_separate_and_native_only(self):
        group=('KNR','9-99','9999-01','TEST','m')
        a={'pair_id':'A','position_id':'1','description':'work A','unit_raw':'m\t040'}
        b=dict(a,pair_id='B',description='work B')
        rows=[(group,[(a,('old',)),(b,('other',))],'HISTORICAL_CONFLICT')]
        self.assertEqual(basis_options(rows,set())[0]['status'],'HISTORICAL_CONFLICT')
        opts=basis_options(rows,{('B','1')})
        self.assertEqual(len(opts),1)
        self.assertEqual(opts[0]['status'],'CATALOG_BASIS_REVIEW')
        self.assertEqual(opts[0]['description'],'work B')
        self.assertEqual(opts[0]['locator'],'B:1')

    def test_evidence_join_rejects_hash_mismatch(self):
        with sqlite3.connect(':memory:') as db:
            self.assertEqual(load_native_keys(db),set())
            db.executescript("CREATE TABLE estimates(pair_id,ath_sha256); CREATE TABLE ath_basis_evidence(pair_id,position_id,source_sha256,rule_version); INSERT INTO estimates VALUES ('A','abc'); INSERT INTO ath_basis_evidence VALUES ('A','1','wrong','STANDARD-1'),('A','2','abc','STANDARD-1'),('A','3','abc','unknown');")
            self.assertEqual(load_native_keys(db),{('A','2')})


if __name__ == '__main__':
    unittest.main()
