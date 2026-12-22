import tempfile,unittest
from pathlib import Path
from audit_percent_links import audit
from test_audit_catalog_handoff import HEADER,POS,NATIVE

MASTERS=("[RMS ZEST 5]\r\nty=M\t0\r\nna=TEST MATERIAL\t0\t\r\nid=100\t1\t\r\njm=szt.\t020\r\n"
         "[RMS ZEST 14]\r\nty=M\t1\r\nna=TEST PERCENT\t0\t\r\nid=0000000\t1\t\r\njm=%\t147\r\n")
LINKS=("[RMS 5]\r\nid=31\r\nnz=1\t0\t1\t\r\nnp=1\t0\t32\r\nwa=200\r\nil=2\r\nij=1\t1\r\n"
       "[RMS 14]\r\nid=32\r\nnz=1,5\t0\t1,5\t\r\nnp=0\t0\t0\r\nop=M\t0\r\nwa=3\r\nil=0\r\nij=0\t0\r\n")
class PercentTopologyTests(unittest.TestCase):
    def test_position_link_id_not_master_id(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"test.ath"; s=HEADER+MASTERS+POS+NATIVE+LINKS
            p.write_bytes(s.encode("cp1250"))
            r=audit(p)
            self.assertTrue(r["topology_complete"])
            self.assertEqual(r["linked_base_members"],1)
            self.assertEqual(r["rows"][0]["expected_from_linked_values"],"3.00")
            self.assertEqual(r["nonzero_calibration_rows"],1)
            p.write_bytes(s.replace("np=1\t0\t32","np=1\t0\t14").encode("cp1250"))
            self.assertFalse(audit(p)["topology_complete"])
