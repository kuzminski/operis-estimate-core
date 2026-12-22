import tempfile
import unittest
from pathlib import Path
from audit_catalog_handoff import audit

HEADER="[KOSZTORYS ATHENASOFT]\r\nwf=5\r\n"
POS=("[POZYCJA]\r\nid=1\r\npd=TEST\tKNR\t9-99 9999-01\t9-99\t9999-01\t\t1\r\n"
     "na=TEST\r\njm=m\t040\r\nob=2\t2\t\t1\r\n")
MASTER="[RMS ZEST 1]\r\nty=R\t0\r\nna=TEST\t0\t\r\nid=999\t1\t\r\njm=r-g\t149\r\n"
LINK="[RMS 1]\r\nnz=0,5\t0\t0,5\t\r\nnp=0\t0\t0\r\nil=1\r\nij=0,5\t0,5\r\n"
NATIVE="pd5=TEST\tKATSRC_KATAL\tKNR 9-99 9999-01\t\r\n"

class HandoffTest(unittest.TestCase):
    def test_native_rms_and_changed_basis(self):
        with tempfile.TemporaryDirectory() as tmp:
            a=Path(tmp)/"draft.ath"; b=Path(tmp)/"native.ath"
            a.write_bytes((HEADER+POS).encode("cp1250"))
            text=HEADER+MASTER+POS+NATIVE+LINK
            b.write_bytes(text.encode("cp1250"))
            result=audit(a,b)
            self.assertEqual(result["catalog_rms_restored"],1)
            self.assertEqual(result["approved_norm_sets"],0)
            b.write_bytes(text.replace("il=1","il=9").encode("cp1250"))
            self.assertEqual(audit(a,b)["counts"],{"RMS_MISSING_OR_INCONSISTENT":1})
            b.write_bytes(text.replace("9999-01","9999-02").encode("cp1250"))
            self.assertEqual(audit(a,b)["counts"],{"CATALOG_BASIS_CHANGED":1})

    def test_missing_rms(self):
        with tempfile.TemporaryDirectory() as tmp:
            a=Path(tmp)/"draft.ath"; b=Path(tmp)/"native.ath"
            a.write_bytes((HEADER+POS).encode("cp1250"))
            b.write_bytes((HEADER+POS+NATIVE).encode("cp1250"))
            self.assertFalse(audit(a,b)["all_catalog_rms_observed"])


    def test_native_reorder_is_not_a_basis_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            a=Path(tmp)/"draft.ath"; b=Path(tmp)/"native.ath"
            pos2=POS.replace("id=1","id=2").replace("na=TEST","na=SECOND")
            a.write_bytes((HEADER+POS+pos2).encode("cp1250"))
            b.write_bytes((HEADER+MASTER+pos2+NATIVE+LINK+POS+NATIVE+LINK).encode("cp1250"))
            result=audit(a,b)
            self.assertEqual(result["catalog_rms_restored"],2)
            self.assertTrue(result["all_catalog_rms_observed"])
            self.assertFalse(result["order_preserved"])
            self.assertEqual(result["restored_order"],["2","1"])
            b.write_bytes((HEADER+MASTER+POS+NATIVE+LINK+POS+NATIVE+LINK).encode("cp1250"))
            with self.assertRaises(ValueError): audit(a,b)

    def test_description_change_is_review_not_pass(self):
        with tempfile.TemporaryDirectory() as tmp:
            a=Path(tmp)/"draft.ath"; b=Path(tmp)/"native.ath"
            a.write_bytes((HEADER+POS).encode("cp1250"))
            b.write_bytes((HEADER+MASTER+POS.replace("na=TEST","na=CHANGED")+NATIVE+LINK).encode("cp1250"))
            self.assertEqual(audit(a,b)["counts"],{"DESCRIPTION_CHANGED_REVIEW":1})


    def test_native_save_loses_catalog_source_marker_not_displayed_code(self):
        with tempfile.TemporaryDirectory() as tmp:
            a=Path(tmp)/"draft.ath"; b=Path(tmp)/"native.ath"
            a.write_bytes((HEADER+POS).encode("cp1250"))
            b.write_bytes((HEADER+MASTER+POS.replace("9999-01\t\t1","9999-01\t\t0")+
                           NATIVE.replace("KATSRC_KATAL","KATSRC_UNDEF")+LINK).encode("cp1250"))
            result=audit(a,b)
            self.assertEqual(result["counts"],{"CATALOG_SOURCE_STATUS_LOST":1})
            self.assertFalse(result["all_catalog_rms_observed"])
