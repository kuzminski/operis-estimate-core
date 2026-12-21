import hashlib
import sqlite3
import unittest
from estimate.agent_core import candidates, canonical, dimensions, render, unit


class AgentCoreTests(unittest.TestCase):
    def setUp(self):
        self.db = sqlite3.connect(":memory:")
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""CREATE TABLE entries(id,code,code_key,edition,description,raw_unit,unit_key,unit_code,status);
            CREATE VIRTUAL TABLE search USING fts5(id UNINDEXED,description);""")
        for i,d,u,s in [("1","rura PE DN 90","m","CATALOG_REVIEW"),
                        ("2","rura PE DN 160","m","CATALOG_REVIEW"),
                        ("3","rura PE DN 90","szt","CATALOG_REVIEW"),
                        ("4","rura PE DN 90","m","NATIVE_VARIANT_REQUIRED")]:
            code = "KNR 9-99 9999-0"+i
            self.db.execute("INSERT INTO entries VALUES (?,?,?,?,?,?,?,?,?)",(i,code,code.lower(),"SYNTHETIC",d,u,u,"040",s))
            self.db.execute("INSERT INTO search VALUES (?,?)",(i,d.lower()))
        self.row = dict(id="r",description="rura PE DN 90",unit="m",quantity="2.50",match_status="REVIEW")

    def tearDown(self):
        self.db.close()

    def review(self):
        return dict(items=[dict(self.row,candidates=candidates(self.db,self.row))],coverage_issues=[])

    def decision(self, review, cid="1"):
        return dict(review_sha256=hashlib.sha256(canonical(review)).hexdigest(),author="agent-test",
                    choices={"r":dict(candidate_id=cid,reason="synthetic exact example")})

    def test_ranking_and_unit(self):
        result = candidates(self.db,self.row)
        self.assertEqual(result[0]["id"],"1")
        self.assertNotIn("3",[c["id"] for c in result])
        self.assertEqual(next(c for c in result if c["id"]=="2")["status"],"DIMENSION_REVIEW")
        self.assertEqual(unit("m³"),"m3")
        self.assertEqual(dimensions("rura DN 90"),{"90"})

    def test_supplied_code_is_exact(self):
        self.assertEqual(candidates(self.db,dict(self.row,basis_code="KNR 9-99 9999-03")),[])
        self.assertEqual(len(candidates(self.db,dict(self.row,basis_code="KNR 9-99 9999-01"))),1)

    def test_export_price_free_and_preserves_quantity(self):
        rev=self.review()
        s=render(rev,self.decision(rev),"SYNTHETIC").decode("cp1250")
        self.assertIn("pd=SYNTHETIC\tKNR\t9-99 9999-01",s)
        self.assertIn("ob=2,50\t2,50\t\t1",s)
        self.assertNotIn("[RMS",s)

    def test_refuses_complex_mismatch_and_unresolved(self):
        rev=self.review()
        for cid in ("2","4","missing"):
            with self.assertRaises(ValueError): render(rev,self.decision(rev,cid),"SYNTHETIC")
        with self.assertRaises(ValueError): render(rev,dict(self.decision(rev),choices={}),"SYNTHETIC")

    def test_refuses_coverage_and_tampered_review(self):
        rev=self.review(); dec=self.decision(rev)
        rev["items"][0]["quantity"]="100"
        with self.assertRaises(ValueError): render(rev,dec,"SYNTHETIC")
        rev["coverage_issues"]=["unparsed page"]
        with self.assertRaises(ValueError): render(rev,self.decision(rev),"SYNTHETIC")
