"""Synthetic real PDF -> reviewed ledger -> CLI mixed ATH, no commercial data."""
import hashlib
import json
import sqlite3
import tempfile
import unittest
import subprocess
import sys
from pathlib import Path
from pypdf import PdfWriter
from pypdf.generic import NameObject, DictionaryObject, DecodedStreamObject
from estimate import agent_core as core


class PDFDraftSmoke(unittest.TestCase):
    def test_cli_mixed_pdf(self):
        with tempfile.TemporaryDirectory() as root:
            p=Path(root); pdf=p/"boq.pdf"; index=p/"index.db"; permit=p/"permission.json"
            w=PdfWriter()
            page=w.add_blank_page(width=400,height=400)
            st=DecodedStreamObject()
            st.set_data(b"BT /F1 12 Tf 25 350 Td (1. Pipe PE DN 90 2.50 m) Tj 0 -18 Td (2. Special valve 1 szt) Tj ET")
            font=DictionaryObject({NameObject("/Type"):NameObject("/Font"),NameObject("/Subtype"):NameObject("/Type1"),NameObject("/BaseFont"):NameObject("/Helvetica")})
            page[NameObject("/Resources")]=DictionaryObject({NameObject("/Font"):DictionaryObject({NameObject("/F1"):font})})
            page[NameObject("/Contents")]=w._add_object(st)
            w.write(pdf)
            permission=dict(catalog_sha256="a"*64,units_sha256="b"*64,license_basis="synthetic",permitted_use="test only",matching=True,export=True)
            permit.write_text(json.dumps(permission),encoding="utf-8")
            with sqlite3.connect(index) as db:
                db.executescript("""CREATE TABLE meta(value TEXT);
                    CREATE TABLE entries(id,code,code_key,edition,description,raw_unit,unit_key,unit_code,status);
                    CREATE VIRTUAL TABLE search USING fts5(id UNINDEXED,description);
                    INSERT INTO entries VALUES ('a','KNR 9-99 9999-01','knr 9-99 9999-01','TEST','Pipe PE DN 90','m','m','040','CATALOG_REVIEW');
                    INSERT INTO entries VALUES ('b','KNR 9-99 9999-02','knr 9-99 9999-02','TEST','Special valve','szt','szt','020','NATIVE_VARIANT_REQUIRED');
                    INSERT INTO search VALUES ('a','pipe pe dn 90'),('b','special valve');
                """)
                db.execute("INSERT INTO meta VALUES (?)",(json.dumps(dict(schema=1,catalog_sha256="a"*64,units_sha256="b"*64,permission=permission)),))
            def run(*args):
                cp=subprocess.run([sys.executable,"-m","estimate.agent_draft",*map(str,args)],capture_output=True,text=True,timeout=60)
                self.assertEqual(cp.returncode,0,cp.stderr+cp.stdout)
                return cp.stdout
            inspection=p/"inspection.json"
            run("inspect-pdf","--pdf",pdf,"--output",inspection)
            ins=json.loads(inspection.read_text(encoding="utf-8"))
            self.assertIn("Pipe PE DN 90",ins["pages"][0]["layout_text"])
            ledger=p/"transcription.json"
            ledger.write_text(json.dumps(dict(pdf_sha256=ins["pdf_sha256"],author="synthetic agent",
                pages=[dict(page=1,disposition="positions",expected_rows=2,reason="synthetic source verified",
                    rows=[dict(locator="line 1",position="1",description="Pipe PE DN 90",unit="m",quantity="2.50"),
                          dict(locator="line 2",position="2",description="Special valve",unit="szt",quantity="1")])])),encoding="utf-8")
            review=p/"review.json"
            context=["--pdf",pdf,"--transcription",ledger,"--index",index,"--permission",permit,"--review",review]
            run("prepare",*context)
            rev=json.loads(review.read_text(encoding="utf-8"))
            self.assertEqual(len(rev["items"]),2)
            a,b=rev["items"]
            self.assertTrue(a["candidates"][0]["draft_eligible"])
            proposals=p/"proposals.json"
            run("propose","--review",review,"--decisions",proposals)
            self.assertEqual(json.loads(proposals.read_text())["choices"][a["id"]]["action"],"select")
            decisions=p/"decisions.json"
            decisions.write_text(json.dumps(dict(author="agent",review_sha256=hashlib.sha256(core.canonical(rev)).hexdigest(),
                choices={a["id"]:dict(action="select",candidate_id="a",reason="synthetic exact match"),
                         b["id"]:dict(action="defer",candidate_id="b",reason="native variant not qualified")})),encoding="utf-8")
            out=p/"PROBA_INCOMPLETE_test.ath"; report=p/"report.json"
            run("draft",*context,"--decisions",decisions,"--output",out,"--report",report)
            rr=json.loads(report.read_text(encoding="utf-8"))
            self.assertEqual(rr["input_positions"],rr["output_positions"])
            self.assertEqual(rr["counts"],{"CATALOG_DRAFT":1,"NATIVE_REFERENCE_DRAFT":0,"SOURCE_BASIS_NATIVE_REVIEW":0,"INFERRED_BASIS_NATIVE_REVIEW":0,"EXPERIMENTAL_NATIVE_PROBE":0,"UNRESOLVED_PLACEHOLDER":1})
            self.assertEqual(rr["ath_sha256"],core.digest(out))
            self.assertEqual(out.read_bytes().count(b"[POZYCJA]"),2)
            self.assertNotIn(b"[RMS",out.read_bytes())
            # One-command batch preserves the same explicit decisions and
            # source coverage without generating a falsely complete ATH.
            plan=p/"plan.json"
            plan.write_text(json.dumps(dict(author="agent",pdf_sha256=rev["pdf_sha256"],
                transcription_sha256=rev["transcription_sha256"],choices={
                    str(row["page"])+":"+row["locator"]:json.loads(decisions.read_text())["choices"][row["id"]]
                    for row in rev["items"]})),encoding="utf-8")
            from estimate.agent_catalog_batch import run as batch
            batch_out=p/"PROBA_INCOMPLETE_batch.ath"; batch_report=p/"batch.json"
            result=batch(index,pdf,ledger,permit,plan,batch_out,batch_report,title="OPERIS - PROBA")
            self.assertEqual(result["source_rows"],2)
            self.assertEqual(result["fully_catalog_assigned_source_rows"],1)
            self.assertEqual(result["counts"],rr["counts"])
            self.assertEqual(result["native_acceptance"],"REQUIRED")
            auto=batch(index,pdf,ledger,permit,None,p/"PROBA_INCOMPLETE_auto.ath",p/"auto.json",auto=True)
            self.assertEqual(auto["catalog_coverage"],0.5)
            self.assertEqual(auto["catalog_coverage_gate"],"INCOMPLETE")
            self.assertEqual(auto["delivery_state"],"CATALOG_SELECTION_REQUIRED")
            self.assertEqual(len(auto["unresolved_queue"]),1)
            self.assertEqual(auto["counts"],rr["counts"])
            # Hybrid agent packet -> scope compiler -> independent ATH exporter.
            from estimate.agent_draft import prepare,write_json
            from estimate.agent_catalog_hybrid import PACKET,Retriever,digest_json,compile_plan,key
            hrev=prepare(index,pdf,ledger,permit,candidate_provider=Retriever())
            hpacket=dict(schema=PACKET,review=hrev)
            ha,hb=hrev["items"]
            hchoices=dict(author="synthetic agent",packet_sha256=digest_json(hpacket),
                scope={key(ha):dict(required=["pipe"],evidence="synthetic PDF"),
                       key(hb):dict(required=["valve"],evidence="synthetic PDF")},
                choices={key(ha):dict(candidate_id="a",reason="exact synthetic basis",
                    covers=["pipe"],scope_evidence="synthetic text"),
                    key(hb):dict(reason="unqualified native variant",missing_facts=["variant"])})
            hplan=p/"hybrid-plan.json"
            from estimate.agent_workbench import refine,assemble,compact
            new=refine(hpacket,dict(packet_sha256=digest_json(hpacket),queries={
                key(ha):[dict(code="KNR 9-99 9999-01",reason="targeted fixture")]}),index,permit)
            self.assertEqual(new["review"]["items"][0]["agent_refinements"][0]["accepted_ids"],["a"])
            self.assertEqual(new["review"]["items"][0]["quantity"],ha["quantity"])
            self.assertEqual(compact(new)["packet_sha256"],digest_json(new))
            with self.assertRaises(ValueError):
                assemble(new,[hchoices])
            hchoices["packet_sha256"]=digest_json(new)
            hp=assemble(new,[hchoices])
            write_json(hplan,hp)
            hr=batch(index,pdf,ledger,permit,hplan,p/"PROBA_INCOMPLETE_hybrid.ath",p/"hybrid.json")
            self.assertEqual(hr["agent_scope_coverage"],.5)
            self.assertEqual(hr["counts"],rr["counts"])
            hp["index_sha256"]="wrong"
            hplan.write_text(json.dumps(hp))
            with self.assertRaises(ValueError):
                batch(index,pdf,ledger,permit,hplan,p/"PROBA_INCOMPLETE_bad_hybrid.ath",p/"bad-hybrid.json")
            bad=json.loads(plan.read_text());bad["choices"].pop(next(iter(bad["choices"])))
            plan.write_text(json.dumps(bad))
            with self.assertRaises(ValueError):
                batch(index,pdf,ledger,permit,plan,p/"PROBA_INCOMPLETE_bad.ath",p/"bad.json")

