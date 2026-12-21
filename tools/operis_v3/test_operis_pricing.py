import unittest, copy
from decimal import Decimal
from operis_pricing import calculate, ath_price_draft, dec

E={"source":"SYNTHETIC","locator":"fixture","license_basis":"synthetic self-authored",
   "permitted_use":"tests only","approved":True}
def norm(t,rid,u,uc,n):
    return dict(type=t,resource_id=rid,name="TEST "+rid,unit=u,unit_code=uc,norm=n,kind="absolute",evidence=E)
def price(t,rid,u,p):
    return dict(type=t,resource_id=rid,unit=u,price=p,evidence=E,currency="PLN",
       convention="PLN_NET_RESOURCE",region="TEST",valid_from="2026-01-01",valid_until="2026-12-31")
def fixture():
    job=dict(date="2026-12-21",region="TEST",policy=dict(kz="8",kp="65",z="10",vat="23"),
      rows=[dict(id="1",description="SYNTETYCZNA pozycja",unit="m",unit_code="040",
          quantity="2",mode="rms",scope_evidence=E,norm_set_complete=True,
          norms=[norm("R","R1","r-g","149","1"),norm("M","M1","szt.","020","3"),
                 norm("S","S1","m-g","148","0.5")])])
    prices=dict(resources=[price("R","R1","r-g","40"),price("M","M1","szt.","10"),price("S","S1","m-g","50")])
    return job,prices
class Pricing(unittest.TestCase):
    def test_rms(self):
        j,p=fixture();r=calculate(j,p)
        self.assertTrue(r["complete"])
        self.assertEqual(r["rows"][0]["breakdown"],dict(R="80.00",M="60.00",S="50.00",kz="4.80",kp="84.50",z="21.45",net="300.75"))
        self.assertEqual(r["vat"],"69.17");self.assertEqual(r["gross"],"369.92")
    def test_missing_price(self):
        j,p=fixture();p["resources"].pop()
        r=calculate(j,p);self.assertFalse(r["complete"]);self.assertIsNone(r["net"]);self.assertEqual(r["rows"][0]["status"],"BLOCKED")
    def test_zero_with_evidence(self):
        j,p=fixture();p["resources"][0]["price"]="0"
        self.assertTrue(calculate(j,p)["complete"])
        p["resources"][0]["evidence"]=dict(E,approved=False)
        with self.assertRaises(ValueError):calculate(j,p)
    def test_percentage(self):
        j,p=fixture();j["rows"][0]["norms"].append(dict(norm("M","MP","%","147","1.5"),kind="percent",percent_base="M"))
        r=calculate(j,p);self.assertEqual(r["rows"][0]["breakdown"]["M"],"60.90")
        self.assertEqual(r["net"],"301.72")
        with self.assertRaises(ValueError):ath_price_draft(r,"TEST")
    def test_full_work_no_double_markup(self):
        j,p=fixture();j["rows"].append(dict(id="2",description="TEST FULL",unit="m",quantity="3",mode="full_work",rate_id="x",scope_evidence=E))
        p["full_work"]=[dict(rate_id="x",unit="m",price="100",currency="PLN",convention="PLN_NET_FULL_WORK",region="TEST",valid_from="2026-01-01",valid_until="2026-12-31",evidence=E)]
        r=calculate(j,p);self.assertEqual(r["net"],"600.75")
    def test_conflicting_prices(self):
        j,p=fixture();p["resources"].append(p["resources"][0])
        with self.assertRaises(ValueError):calculate(j,p)
    def test_date_region(self):
        j,p=fixture();j["region"]="OTHER"
        with self.assertRaises(ValueError):calculate(j,p)
    def test_no_invented_basis_and_ath(self):
        j,p=fixture();j["policy"]=dict(kz="0",kp="0",z="0",vat="0")
        r=calculate(j,p);d=ath_price_draft(r,"SYNTHETIC").decode("cp1250")
        self.assertEqual(r["net"],"190.00")
        self.assertEqual(d.count("[POZYCJA]"),1)
        self.assertEqual(d.count("[RMS ZEST "),3)
        self.assertEqual(d.count("[RMS "),6)
        self.assertIn("wk=190,00",d)
        self.assertIn("KATSRC_UNDEF",d);self.assertNotIn("pr=NORMA",d)
        self.assertNotIn("[SUMA KONTROLNA]",d)
    def test_catalog_basis_cannot_be_erased(self):
        j,p=fixture();j["policy"]=dict(kz="0",kp="0",z="0",vat="0")
        j["rows"][0]["native_basis"]={"code":"KNR 9-99 9999-01","edition":"SYNTHETIC"}
        r=calculate(j,p)
        self.assertTrue(r["complete"])
        self.assertEqual(r["rows"][0]["native_basis"],j["rows"][0]["native_basis"])
        with self.assertRaisesRegex(ValueError,"Catalog basis must not be erased"):
            ath_price_draft(r,"TEST")
    def test_unresolved_scope(self):
        j,p=fixture();j["rows"][0]["unresolved"]=True
        self.assertIsNone(calculate(j,p)["net"])
    def test_unknown_norm_set(self):
        j,p=fixture();j["rows"][0]["norm_set_complete"]=False
        self.assertIsNone(calculate(j,p)["net"])
if __name__=="__main__":unittest.main()
