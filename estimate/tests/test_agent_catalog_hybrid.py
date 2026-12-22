"""Synthetic-only tests for the opt-in catalog workflow."""
import sqlite3
import unittest
from unittest.mock import patch
from estimate.agent_catalog_hybrid import (PACKET, Retriever, compile_plan,
    digest_json, graph_status, intent, rrf, validate_plan)
from estimate.agent_catalog_eval import evaluate


def row(locator="r/pipe"):
    return dict(page=1,locator=locator,id=locator,description="montaz rury DN80 OD90",
                quantity="4",unit="m",basis_code="",basis_edition="",
                measurement=dict(source_locator="r",assumptions=["scenario"]),
                candidates=[dict(id="a",code="KNR 0-00 0001-01",edition="fixture",draft_eligible=True)])


def packet():
    return dict(schema=PACKET,review=dict(items=[row("r/pipe"),row("r/joint")],
        pdf_sha256="p",index_sha256="i",transcription_sha256="l",native_reference=None))


def choices(p):
    return dict(packet_sha256=digest_json(p),author="synthetic test",
        scope={"1:r":dict(required=["pipe","joint"],evidence="synthetic scope")},
        choices={"1:r/pipe":dict(candidate_id="a",reason="test",covers=["pipe"],scope_evidence="test"),
                 "1:r/joint":dict(candidate_id="a",reason="test",covers=["joint"],scope_evidence="test")})


class HybridTest(unittest.TestCase):
    def test_fusion_and_dimensions(self):
        order,_=rrf({"a":["x","y"],"b":["y","z"]})
        self.assertEqual(order[0],"y")
        w=intent(row())
        self.assertEqual(w["explicit_dn"],["80"])
        self.assertEqual(w["explicit_od"],["90"])

    def test_dimension_namespace_guard(self):
        from estimate.engineering_semantics import diameter_namespace_conflict
        self.assertTrue(diameter_namespace_conflict("zasuwa DN80","rura OD80"))
        self.assertTrue(diameter_namespace_conflict("DN80","DN90 OD80"))
        self.assertFalse(diameter_namespace_conflict("DN80","DN80"))
        self.assertFalse(diameter_namespace_conflict("DN80","DN50-100"))
        from estimate.engineering_semantics import typed_diameters
        from estimate.agent_catalog_rank import diameter_bounds
        from decimal import Decimal
        self.assertEqual(typed_diameters("od 50 do 100 mm"),{})
        self.assertEqual(typed_diameters("OD 90"),{"OD":{"90"}})
        self.assertEqual(typed_diameters("od90"),{"OD":{"90"}})
        self.assertIn((Decimal("50"),Decimal("100")),diameter_bounds("DN50-100"))

    def test_compile_scope_and_binding(self):
        p=packet()
        plan=compile_plan(p,choices(p))
        self.assertTrue(validate_plan(p["review"],plan)["1:r"]["complete"])
        self.assertFalse(plan["scope_graph"]["1:r"]["engineering_approved"])
        plan["index_sha256"]="wrong"
        with self.assertRaises(ValueError):
            validate_plan(p["review"],plan)

    def test_overlap_and_missing(self):
        p=packet();d=choices(p)
        d["choices"]["1:r/joint"]["covers"]=["pipe"]
        with self.assertRaises(ValueError):
            compile_plan(p,d)
        d["choices"]["1:r/joint"]["missing_facts"]=["joint diameter"]
        plan=compile_plan(p,d)
        self.assertEqual(plan["choices"]["1:r/joint"]["action"],"defer")
        self.assertEqual(plan["scope_graph"]["1:r"]["gaps"],["joint"])

    def test_reject_invented_and_conflict(self):
        p=packet();d=choices(p)
        d["choices"]["1:r/joint"]["candidate_id"]="invented"
        with self.assertRaises(ValueError):
            compile_plan(p,d)
        p["review"]["items"][0]["candidates"][0]["dimension_conflict"]=True
        with self.assertRaises(ValueError):
            compile_plan(p,choices(p))

    def test_workbench_shard_and_variant(self):
        from estimate.agent_workbench import assemble
        p=packet();d=choices(p)
        self.assertTrue(assemble(p,[d])["scope_graph"]["1:r"]["complete"])
        with self.assertRaisesRegex(ValueError,"Overlapping"):
            assemble(p,[d,d])
        partial=choices(p);partial["choices"].pop("1:r/joint")
        with self.assertRaisesRegex(ValueError,"complete source groups"):
            assemble(p,[partial])
        stale=choices(p);stale["packet_sha256"]="wrong"
        with self.assertRaisesRegex(ValueError,"Stale"):
            assemble(p,[stale])
        p["review"]["items"][0]["candidates"][0]["needs_dimension_confirmation"]=True
        d=choices(p);d["choices"]["1:r/pipe"]["dimension_evidence"]="scenario variant; verify"
        with self.assertRaises(ValueError): assemble(p,[d])
        self.assertTrue(assemble(p,[d],True)["choices"]["1:r/pipe"]["confirm_dimension"])
    def test_retrieval_uses_unit_filters_and_hard_conflicts(self):
        db=sqlite3.connect(":memory:")
        self.addCleanup(db.close)
        db.row_factory=sqlite3.Row
        db.executescript("CREATE TABLE entries(id,code,code_key,description,edition,raw_unit,unit_key);"
                         "CREATE VIRTUAL TABLE search USING fts5(id UNINDEXED, description);")
        for i,u in (("a","m"),("b","m"),("c","szt")):
            code="KNR 0-00 0001-0"+str(len(i)+ord(i)-96)
            db.execute("INSERT INTO entries VALUES (?,?,?,?,?,?,?)",
                       (i,code,code.lower(),"montaz rury dn80","fixture",u,u))
            db.execute("INSERT INTO search VALUES (?,?)",(i,"montaz rury dn80"))
        def assess(db,c,r,evidence):
            return dict(c,draft_eligible=True,dimension_conflict=c["id"]=="b")
        r=row()
        with patch("estimate.agent_draft.assess",side_effect=assess):
            result=Retriever()(db,r,{})
        self.assertEqual([x["id"] for x in result],["a"])
        self.assertNotIn("c",r["retrieval"]["union_ids"])
        self.assertEqual(r["retrieval"]["rejected_counts"]["dimension_conflict"],1)


class EvaluationTest(unittest.TestCase):
    def gold(self):
        return dict(cases=[dict(case_id="1",project_id="p",source_id="r",split="locked_test",
                    family="fixture",reviewer="reviewer",evidence="synthetic",verified=True,
                    decomposition="acceptable",acceptable_ids=["a"],no_unique_basis=False),
                    dict(case_id="2",project_id="p",source_id="r",split="locked_test",
                    family="fixture",reviewer="reviewer",evidence="synthetic",verified=True,
                    decomposition="acceptable",acceptable_ids=["b"],no_unique_basis=False)])

    def test_stage_metrics(self):
        obs=dict(cases=[dict(case_id="1",retrieval_ids=["a"],ranked_ids=["a"],selected_id="a"),
                        dict(case_id="2",retrieval_ids=["c"],ranked_ids=["c"],selected_id="c")])
        r=evaluate(self.gold(),obs)
        self.assertEqual(r["metrics"]["accepted_precision"],.5)
        self.assertEqual(r["metrics"]["source_full_coverage"],1)
        self.assertEqual(r["metrics"]["source_correct_full_coverage"],0)
        self.assertEqual(r["error_stage"]["retrieval"],1)
        self.assertFalse(r["benchmark_pass"])

    def test_leakage(self):
        gold=self.gold()
        gold["cases"][1]["split"]="train"
        with self.assertRaisesRegex(ValueError,"leakage"):
            evaluate(gold,dict(cases=[]))


if __name__=="__main__":
    unittest.main()
