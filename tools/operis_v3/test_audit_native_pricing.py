import tempfile,unittest
from pathlib import Path
from audit_native_pricing import audit

HEADER="[KOSZTORYS ATHENASOFT]\r\nwf=5\r\nwk=182.28\r\n[PODSUMOWANIE]\r\n"
# direct: R=50, M=30, S=20; Kp=45.5, Kz=3, Z=13.86; total=162.36
BODY=("kb=100\t50\t30\t20\t0\t0\t0\t\r\n"
      "na=45,5\t32,5\t0\t13\t0\t0\t0\t70\tKp\tKoszty posrednie\t65% (R+S)\r\n"
      "na=3\t0\t3\t0\t0\t0\t0\t30\tKz\tKoszty zakupu\t10% (M)\r\n"
      "na=13,86\t9,9\t0\t3,96\t0\t0\t0\t115,5\tZ\tZysk\t12% (R+S+Kp(R+S))\r\n"
      "wc=162,36\t92,4\t33\t36,96\t0\t0\t0\t\r\n")
class NativePricingAuditTests(unittest.TestCase):
    def test_explicit_summary_and_missing_kz(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"test.ath"
            p.write_bytes((HEADER.replace("182.28","162.36")+BODY).encode("cp1250"))
            policy=dict(kp="65",kz="10",z="12")
            self.assertTrue(audit(p,policy)["pass_explicit_summary"])
            body="\r\n".join(x for x in BODY.split("\r\n") if "\tKz\t" not in x)
            p.write_bytes((HEADER.replace("182.28","159.36")+body.replace("162,36\t92,4\t33","159,36\t92,4\t30")).encode("cp1250"))
            self.assertIn("MISSING_Kz",audit(p,policy)["issues"])
    def test_wrong_z_rate(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"test.ath"
            p.write_bytes((HEADER.replace("182.28","162.36")+BODY).encode("cp1250"))
            self.assertIn("RATE_MISMATCH_Z",audit(p,dict(kp="65",kz="10",z="10"))["issues"])


    def test_native_single_position_rounding_requires_exact_reconciliation(self):
        # Synthetic analogue of the owner quantity-change/save observation.
        content=("[KOSZTORYS ATHENASOFT]\r\nwf=5\r\nwk=58,9\r\n"
                 "[PODSUMOWANIE]\r\nkb=58,88\t48,03\t0\t10,85\r\nwc=58,9\t48,03\t0\t10,85\r\n"
                 "[POZYCJA]\r\nid=1\r\nob=10\t10\t\t1\r\ncj=5,89\t\t4,803\t0\t1,085\r\n"
                 "[PODSUMOWANIE]\r\nkb=58,88\t48,03\t0\t10,85\r\nwc=58,9\t48,03\t0\t10,85\r\n"
                 "kbj=5,888\t4,803\t0\t1,085\r\nwcj=5,89\t4,803\t0\t1,085\r\n")
        policy=dict(kp="0",kz="0",z="0")
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"test.ath"; p.write_bytes(content.encode("cp1250"))
            result=audit(p,policy)
            self.assertTrue(result["pass_explicit_summary"])
            self.assertEqual(result["rounding_reconciliation"]["difference"],"0.02")
            self.assertIn("MISSING_Kp",audit(p,dict(policy,kp="65"))["issues"])
            p.write_bytes(content.replace("wcj=5,89","wcj=5,90").encode("cp1250"))
            self.assertFalse(audit(p,policy)["pass_explicit_summary"])
