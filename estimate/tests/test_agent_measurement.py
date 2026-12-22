import unittest
from estimate.agent_measurement import transform, expand_ledger
from estimate.agent_catalog_rank import unit_key, unit_keys, diameter_bounds, cable_sections
from decimal import Decimal

class MeasurementTests(unittest.TestCase):
    def source(self,unit="m",quantity="15"):
        return dict(locator="row 1",position="1",description="source",unit=unit,quantity=quantity)
    def trench(self,role):
        return dict(role=role,description=role,assumptions=["scenario geometry; verify"],
            inputs=dict(width_m="0.4",depth_m="0.8",bedding_total_m="0.2"))
    def test_trench_exact_and_source_trace(self):
        roles=["trench_excavation","trench_bedding","trench_backfill","trench_compaction"]
        r=transform(self.source(),[self.trench(k) for k in roles])
        self.assertEqual([Decimal(x["quantity"]) for x in r],[Decimal(x) for x in ("4.8","1.2","3.6","3.6")])
        self.assertTrue(all(x["measurement"]["source_quantity"]=="15" for x in r))
        self.assertTrue(all(x["unit"]=="m3" for x in r))
        self.assertEqual(len({x["locator"] for x in r}),4)
    def test_trench_rejects_duplicate_geometry_and_overcount(self):
        ops=[self.trench("trench_excavation"),self.trench("trench_backfill")]
        ops[1]["inputs"]["width_m"]="0.5"
        with self.assertRaises(ValueError): transform(self.source(),ops)
        with self.assertRaises(ValueError): transform(self.source(),[self.trench("trench_excavation")])
        with self.assertRaises(ValueError):
            transform(self.source(),[self.trench(k) for k in ("trench_excavation","trench_backfill","trench_bedding","trench_bedding_length")])
    def test_joints_and_hint_are_not_source_basis(self):
        source=self.source("szt.","3")
        op=dict(role="joints",description="connections",search_code="KNR 9-99 9999-01",
            assumptions=["Two socket joints per item; RMS material count must be reconciled"],
            inputs={"joints_per_item":"2"})
        r=transform(source,[op])[0]
        self.assertEqual((r["quantity"],r["unit"],r["basis_code"],r["search_code"]),("6","złącz.","","KNR 9-99 9999-01"))
        op["assumptions"]=[]
        with self.assertRaises(ValueError): transform(source,[op])
    def test_piece_set_and_scale(self):
        x=transform(self.source("szt.","1"),[dict(role="piece_set",description="assembly",
            target_unit="kpl.",assumptions=["One complete assembly, no components counted twice"])])[0]
        self.assertEqual((x["quantity"],x["unit"]),("1","kpl."))
        op=dict(role="catalog_scale",description="scale",target_unit="100 m3",assumptions=["scale"],
            inputs={"units_per_catalog_unit":"100"})
        self.assertEqual(Decimal(transform(self.source("m3","25"),[op])[0]["quantity"]),Decimal("0.25"))
        with self.assertRaises(ValueError): transform(self.source("m","25"),[op])
    def test_exclusive_partitions(self):
        def part(role,q):
            return dict(role="partition_"+role,description=role,
                        inputs={"part_quantity":q},assumptions=["scenario"])
        parts=[part("a","10"),part("b","5")]
        self.assertEqual([x["quantity"] for x in transform(self.source(),parts)],["10","5"])
        with self.assertRaises(ValueError): transform(self.source(),[part("a","10"),part("b","6")])
        with self.assertRaises(ValueError): transform(self.source(),[part("a","15")])
        with self.assertRaises(ValueError): transform(dict(self.source(),basis_code="KNR 9-99 9999-01"),parts)
        with self.assertRaises(ValueError): transform(self.source(),parts+[self.trench("trench_excavation")])
    def test_page_counts_and_no_silent_drops(self):
        rows=[dict(self.source(),operations=[self.trench("trench_excavation"),self.trench("trench_backfill")]),
              dict(self.source("szt.","2"),locator="row 2")]
        ledger=dict(pages=[dict(page=1,expected_rows=2,disposition="positions",reason="verified",rows=rows)])
        out=expand_ledger(ledger)
        self.assertEqual(out["pages"][0]["source_expected_rows"],2)
        self.assertEqual(out["pages"][0]["expected_rows"],3)
        with self.assertRaises(ValueError): expand_ledger(out)
        ledger["pages"][0]["rows"][1]["operations"]=[]
        with self.assertRaises(ValueError): expand_ledger(ledger)
    def test_units_and_dimensions(self):
        self.assertEqual(unit_key("złącz."),"zlacze")
        self.assertIn("zlacz.",unit_keys("złącze"))
        self.assertNotEqual(unit_key("szt."),unit_key("złącz."))
        self.assertEqual(diameter_bounds("tuleja o śr. zewnętrznej do 90 mm"),[(Decimal(0),Decimal(90))])
        self.assertEqual(diameter_bounds("warstwa grubości do 90 mm"),[])
        self.assertEqual(cable_sections("trójnik DN80x80x80"),set())
        self.assertEqual(cable_sections("kabel YKY 5x10"),{("5","10")})
