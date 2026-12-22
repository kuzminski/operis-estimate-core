import copy
import unittest
from native_rms_registry import registry, price_plan

def observation():
    resource=dict(ty="R\t0",na="robocizna\t0\t",id="999\t1\t",jm="r-g\t149")
    r=dict(id="1",description="SYNTHETIC",pd=["TEST","KNR","9-99 9999-01","9-99","9999-01","","1"],
           pd5=["TEST","KATSRC_KATAL","KNR 9-99 9999-01",""],unit=["m","040"],quantity="2",issues=[],
           links=[dict(ref="1",nz="1\t0\t1\t",np="0\t0\t0",op="",resource=resource)])
    return dict(source_sha256="a"*64,positions=[r])

class NativeRegistryTests(unittest.TestCase):
    def test_conflict_and_no_approval(self):
        a=observation();b=copy.deepcopy(a);b["source_sha256"]="b"*64
        b["positions"][0]["links"][0]["nz"]="2\t0\t2\t"
        result=registry([("RAW_NATIVE_ATH",a),("SUPPLIED_OBSERVATION_JSON",b)])
        self.assertEqual(result["counts"]["groups"],1)
        self.assertEqual(result["counts"]["conflicts"],1)
        self.assertEqual(result["approved_norm_sets"],0)
        self.assertFalse(result["prices_included"])
    def test_individual_excluded_and_missing_rate(self):
        a=observation()
        a["positions"].append(dict(a["positions"][0],id="2",pd=["","","","","","","0"]))
        result=registry([("RAW_NATIVE_ATH",a)])
        self.assertEqual(result["counts"]["excluded"],{"NOT_NATIVE_CATALOG":1})
        plan=price_plan(a,{},"2026-12-22","TEST")
        self.assertEqual(plan["counts"],{"MISSING_PRICE":1})
        self.assertFalse(plan["all_absolute_prices_ready"])
        self.assertFalse(plan["native_file_modified"])
    def test_approved_price_plan_not_native_rewrite(self):
        a=observation()
        e=dict(source="SYNTHETIC",locator="test",license_basis="synthetic",permitted_use="test",approved=True)
        prices=dict(resources=[dict(type="R",resource_id="999",unit="r-g",currency="PLN",
            convention="PLN_NET_RESOURCE",region="TEST",valid_from="2026-01-01",valid_until="2026-12-31",price="47",evidence=e)])
        plan=price_plan(a,prices,"2026-12-22","TEST")
        self.assertEqual(plan["rows"][0]["price"],"47")
        self.assertTrue(plan["all_absolute_prices_ready"])
        self.assertFalse(plan["native_file_modified"])
        b=copy.deepcopy(a["positions"][0]);b["id"]="2";b["links"][0]["resource"]["id"]="999\t2\t"
        a["positions"].append(b)
        plan=price_plan(a,prices,"2026-12-22","TEST")
        self.assertEqual(plan["counts"],{"AMBIGUOUS_NATIVE_RESOURCE":2})
