import tempfile,unittest,copy
from pathlib import Path
from decimal import Decimal as D
from native_full_pricing import template,calculate,render
from operis_pricing import native_observations
from audit_percent_links import audit as percent_audit

HEADER="[KOSZTORYS ATHENASOFT]\r\nwf=5\r\n"
MASTERS=("[RMS ZEST 5]\r\nty=M\t0\r\nna=TEST MATERIAL\t0\t\r\nid=100\t1\t\r\njm=szt.\t020\r\n"
         "[RMS ZEST 14]\r\nty=M\t1\r\nna=TEST PERCENT\t0\t\r\nid=0000000\t1\t\r\njm=%\t147\r\n"
         "[RMS ZEST 1]\r\nty=R\t0\r\nna=TEST R\t0\t\r\nid=999\t1\t\r\njm=r-g\t149\r\n")
def pos(i,linkid,desc="TEST"):
    return (f"[POZYCJA]\r\nid={i}\r\npd=TEST\tKNR\t9-99 9999-01\t9-99\t9999-01\t\t1\r\n"
      f"pd5=TEST\tKATSRC_KATAL\tKNR 9-99 9999-01\t\r\nna={desc}\r\nob=2\t2\t\t1\r\njm=m\t040\r\n"
      f"[RMS 5]\r\nid={linkid}\r\nnz=1\t0\t1\t\r\nnp=1\t0\t{linkid+1}\r\nwa=0\r\nil=2\r\nij=1\t1\r\n"
      f"[RMS 14]\r\nid={linkid+1}\r\nnz=1,5\t0\t1,5\t\r\nnp=0\t0\t0\r\nop=M\t0\r\nwa=0\r\nil=0\r\nij=0\t0\r\n"
      f"[RMS 1]\r\nid={linkid+2}\r\nnz=0,5\t0\t0,5\t\r\nnp=0\t0\t0\r\nwa=0\r\nil=1\r\nij=0,5\t0,5\r\n")
class FullNativePricingTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path=Path(self.tmp.name)/"native.ath"
        self.path.write_bytes((HEADER+MASTERS+pos(1,31)+pos(2,51)).encode("cp1250"))
        self.book=template(self.path)
        self.book["resources"]["5"]["price"]="10"
        self.book["resources"]["1"]["price"]="47"
    def test_shared_refs_percent_and_markups(self):
        data,r=render(self.path,self.book,"TEST",with_markup=True)
        self.assertTrue(r["complete"])
        self.assertEqual(r["direct"],[D("94"),D("40.60"),D(0)])
        self.assertEqual(r["kz"],[D(0),D("4.06"),D(0)])
        self.assertEqual(r["kp"],[D("61.10"),D(0),D(0)])
        self.assertEqual(r["z"],[D("18.62"),D(0),D(0)])
        self.assertEqual(r["net"],D("218.38"))
        out=Path(self.tmp.name)/"out.ath";out.write_bytes(data)
        actual=native_observations(out)["positions"]
        expected=native_observations(self.path)["positions"]
        for pa,pe in zip(actual,expected):
            for la,le in zip(pa["links"],pe["links"]):
                if la["resource"]["ty"]=="M\t1":
                    self.assertEqual(D(la["il"].replace(",",".")),D("0.3"))
                    self.assertEqual([D(x.replace(",",".")) for x in la["ij"].split("\t")],[D("0.15"),D("0.3")])
                    # Only monetary-equivalent amounts may differ; original
                    # percent norm, link identity and topology must survive.
                    la["il"]=le["il"];la["ij"]=le["ij"]
        self.assertEqual(actual,expected)
        raw=data.decode("cp1250")
        self.assertIn("kz=10\tgrupa1\t1",raw)
        self.assertEqual(raw.count("\nkz5="),2)
        self.assertIn("kz5=0\t4\t10\t\t0\t1\t1\t4\t0\t2\tgrupa1\t1\t4\t",raw)
        group=[line.split("=")[1].split("\t") for line in raw.splitlines() if line.startswith("kz5=")]
        self.assertTrue(any(D(g[7].replace(",","."))==D("0.6") and D(g[12].replace(",","."))==D("0.06") for g in group))
        self.assertIn("kz=4,06\t10%",raw)
        direct,_=render(self.path,self.book,"TEST")
        self.assertNotIn(b"kz5=",direct)
        self.assertNotIn(b"grupa1",direct)
        topology=percent_audit(out)
        self.assertTrue(topology["topology_complete"])
        self.assertEqual(topology["nonzero_calibration_rows"],2)
        self.assertEqual([x["difference"] for x in topology["rows"]],["0.00","0.00"])
        self.assertIn(b"[NARZUTY NEX 2]",data)
        self.assertNotIn(b"KATSRC_UNDEF",data)
    def test_missing_rate_not_zero(self):
        self.book["resources"]["5"]["price"]=None
        _,_,_,r=calculate(self.path,self.book)
        self.assertFalse(r["complete"])
        self.assertIsNone(r["net"])
        self.assertEqual(r["missing_price_refs"],["5"])
        with self.assertRaises(ValueError):render(self.path,self.book,"TEST")
    def test_wrong_identity_rejected(self):
        self.book["resources"]["5"]["identity"]["na"]="wrong"
        with self.assertRaises(ValueError):calculate(self.path,self.book)
    def test_source_mismatch_and_evidence(self):
        book=copy.deepcopy(self.book);book["source_sha256"]="0"*64
        with self.assertRaises(ValueError):calculate(self.path,book)
        self.book["purpose"]="EVIDENCED_PRICING_TRIAL"
        with self.assertRaises(ValueError):calculate(self.path,self.book)
    def test_semantic_conflict(self):
        self.path.write_bytes((HEADER+MASTERS.replace("TEST MATERIAL","zawór przelotowy")+pos(1,31,"zawór zwrotny")).encode("cp1250"))
        book=template(self.path)
        book["resources"]["5"]["price"]="10";book["resources"]["1"]["price"]="47"
        _,_,_,r=calculate(self.path,book)
        self.assertIn("VALVE_FUNCTION_CONFLICT",r["rows"][0]["issues"])
        book["engineering_review"]["1"]={"acknowledge_conflict_for_format_trial":True}
        _,_,_,r=calculate(self.path,book)
        self.assertTrue(r["complete"])
        self.assertEqual(r["engineering_warnings"],1)
        self.assertFalse(r["production_approved"])
