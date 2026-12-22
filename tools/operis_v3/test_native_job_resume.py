import tempfile,unittest,json
from pathlib import Path
from native_job_resume import resume,material_check
from operis_pricing import sha
from test_native_full_pricing import HEADER,MASTERS,pos
from native_full_pricing import template

EV=dict(source="SYNTHETIC",locator="test",license_basis="synthetic",permitted_use="test",approved=True)

class ResumeTests(unittest.TestCase):
    def test_scope_and_price_exception_queue(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp); draft=p/"draft.ath"; restored=p/"restored.ath"; report=p/"report.json"
            s=pos(1,31)
            draft.write_bytes((HEADER+s[:s.index("[RMS 5]")]).replace("pd5=TEST\tKATSRC_KATAL\tKNR 9-99 9999-01\t\r\n","").encode("cp1250"))
            restored.write_bytes((HEADER+MASTERS+s).encode("cp1250"))
            report.write_text(json.dumps(dict(ath_sha256=sha(draft),source_rows=1,
                rows=[dict(ath_position=1,page=1,locator="source row")])))
            book=template(restored)
            lib={"resources":[dict(identity=x["identity"],price="10",currency="PLN",convention="PLN_NET_RESOURCE",
                region="TEST",valid_from="2026-01-01",valid_until="2026-12-31",evidence=EV)
                for x in book["resources"].values()]}
            scope=dict(draft_sha256=sha(draft),positions={"1":dict(required_materials=[
                dict(label="required material",all_of=["TEST MATERIAL"])],engineering_evidence=EV)})
            _,r=resume(draft,report,restored,lib,"TEST","2026-12-22",scope)
            self.assertTrue(r["ready_for_priced_trial"])
            self.assertFalse(r["production_approved"])
            # A complete set of priced catalog positions is not sufficient if
            # the agent-declared source scope still has a missing activity.
            original=json.loads(report.read_text())
            graph={"1:source row":dict(required=["install","test"],covered=["install"],
                   gaps=["test"],unresolved=[],complete=False,engineering_approved=False)}
            report.write_text(json.dumps(dict(original,agent_scope_graph=graph)))
            _,r=resume(draft,report,restored,lib,"TEST","2026-12-22",scope)
            self.assertFalse(r["ready_for_priced_trial"])
            self.assertEqual(r["task_counts"]["REVIEW_SOURCE_SCOPE"],1)
            self.assertIsNone(r["net"])
            report.write_text(json.dumps(original))
            scope["positions"]["1"]["required_materials"][0]["all_of"]=["wrong material"]
            _,r=resume(draft,report,restored,lib,"TEST","2026-12-22",scope)
            self.assertFalse(r["ready_for_priced_trial"])
            self.assertIn("RESELECT_CATALOG_VARIANT",r["task_counts"])
            self.assertIsNone(r["net"])
            _,r=resume(draft,report,restored,{"resources":[]},"TEST","2026-12-22",scope)
            self.assertEqual(r["task_counts"]["OBTAIN_PRICE"],2)
            scope["draft_sha256"]="0"*64
            with self.assertRaises(ValueError):resume(draft,report,restored,lib,"TEST","2026-12-22",scope)
