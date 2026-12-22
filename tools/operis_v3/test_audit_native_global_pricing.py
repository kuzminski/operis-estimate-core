import tempfile,unittest
from pathlib import Path
from audit_native_global_pricing import audit

HEADER=("[KOSZTORYS ATHENASOFT]\r\nwf=5\r\nwk=29,57\r\n"
        "[PODSUMOWANIE]\r\nkb=16,01\t15,23\t0\t0,78\r\n"
        "kz=0\t10%\r\ndo=10,41\tKp\tTEST\t65%(R+M+S)\t16,01\r\n"
        "do=3,17\tZ\tTEST\t12%(R+M+S+Kp(RMS))\t26,42\r\n"
        "wc=29,59\t15,23\t0\t0,78\r\n")
POS=("[POZYCJA]\r\nid=1\r\nob=1\t1\t\t1\r\ncj=16,01\t\t15,228\t0\t0,777\r\n"
     "[PODSUMOWANIE]\r\nkb=16,01\t15,23\t0\t0,78\r\nwc=16,01\t15,23\t0\t0,78\r\n"
     "kbj=16,005\t15,228\t0\t0,777\r\nwcj=16,01\t15,228\t0\t0,777\r\n")
class GlobalPricingTests(unittest.TestCase):
    def test_exact_global_calibration(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"trial.ath"
            s=HEADER.replace("wk=29,57","wk=29,59")+POS
            p.write_bytes(s.encode("cp1250"))
            r=audit(p)
            self.assertTrue(r["observed_arithmetic_pass"])
            self.assertFalse(r["production_pricing_approved"])
            self.assertFalse(r["kz"]["nonzero_calibration"])
            self.assertEqual(r["basis_policy"],"RMS_NOT_RS")
            p.write_bytes(s.replace("650%","65%").replace("wk=29,59","wk=29,58").encode("cp1250"))
            self.assertIn("PROJECT_FINAL_NOT_RECONCILED",audit(p)["issues"])
    def test_reject_wrong_markup_basis(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"trial.ath"
            p.write_bytes((HEADER.replace("wk=29,57","wk=29,59").replace("65%(R+M+S)","65%(R+S)")+POS).encode("cp1250"))
            self.assertIn("OTHER_MARKUP_BASIS_NOT_CALIBRATED",audit(p)["issues"])
