"""End-to-end synthetic workspace contract, no real catalog rows or prices."""
import json
import sqlite3
import tempfile
import unittest
import sys
import zipfile
from pathlib import Path
from contextlib import closing
from pypdf import PdfWriter
from pypdf.generic import NameObject, DictionaryObject, DecodedStreamObject
from estimate import agent_workspace as ws, agent_catalog_hybrid as h, agent_core as core

sys.path.insert(0,str(ws.TOOLS))
from test_native_full_pricing import HEADER,MASTERS,pos
from test_legacy_dbf_prices import table
from test_agent_price_workflow import profile,evidence
sys.path.pop(0)


class WorkspaceTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        p=self.p=Path(self.tmp.name)
        self.job=p/"Job with spaces"
        self.pdf=p/"boq.pdf";self.index=p/"bound.sqlite";self.permit=p/"permission.json"
        w=PdfWriter();page=w.add_blank_page(width=400,height=400)
        st=DecodedStreamObject();st.set_data(b"BT /F1 12 Tf 25 350 Td (1. Pipe PE DN 90 2 m) Tj 0 -18 Td (2. Pipe PE DN 90 2 m) Tj ET")
        font=DictionaryObject({NameObject("/Type"):NameObject("/Font"),NameObject("/Subtype"):NameObject("/Type1"),NameObject("/BaseFont"):NameObject("/Helvetica")})
        page[NameObject("/Resources")]=DictionaryObject({NameObject("/Font"):DictionaryObject({NameObject("/F1"):font})})
        page[NameObject("/Contents")]=w._add_object(st);w.write(self.pdf)
        permit=dict(catalog_sha256="a"*64,units_sha256="b"*64,license_basis="synthetic",permitted_use="test only",matching=True,export=True)
        ws.write(self.permit,permit)
        with closing(sqlite3.connect(self.index)) as db, db:
            db.executescript("""CREATE TABLE meta(value TEXT);
                CREATE TABLE entries(id,code,code_key,edition,description,raw_unit,unit_key,unit_code,status);
                CREATE VIRTUAL TABLE search USING fts5(id UNINDEXED,description);
                INSERT INTO entries VALUES ('a','KNR 9-99 9999-01','knr 9-99 9999-01','TEST','Pipe PE DN 90','m','m','040','CATALOG_REVIEW');
                INSERT INTO search VALUES ('a','pipe pe dn 90');""")
            db.execute("INSERT INTO meta VALUES (?)",(json.dumps(dict(schema=1,diagnostic=False,catalog_sha256="a"*64,units_sha256="b"*64,permission=permit)),))
        self.archive=p/"prices.zip";self.profile=p/"profile.json";self.auth=p/"authorization.json"
        ws.write(self.profile,profile())
        f=[("SYM_ETO","C",7),("JM","C",3),("NAZWA","C",60),("SR","N",9)]
        with zipfile.ZipFile(self.archive,"w") as a:
            a.writestr("1kw2026/CM126.dbf",table(f,[dict(SYM_ETO="100",JM="020",NAZWA="TEST MATERIAL",SR="12.34")]))
            a.writestr("1kw2026/CS126.dbf",table([("SYMBOL","C",5),("NAZWA","C",60),("SR","N",9)],[]))
            a.writestr("1kw2026/ROB126.dbf",table(f+[("REGION","C",3),("TYP","C",1)],[]))
            a.writestr("1kw2026/CP126.dbf",table([("SYM_GRUPA","C",5),("SYM_PROD","C",3),("SYM_SZCZ","C",4),("JM_KOD","C",3),("NAZWA","C",60),("PRODUC","C",30),("CENA","N",9)],[]))
        ws.write(self.auth,dict(archive_sha256=core.digest(self.archive),convention="PLN_NET_RESOURCE_WITHOUT_KZ",
            source_evidence=evidence(),labor_evidence=evidence()))
        ws.init(self.job,self.pdf,self.index,self.permit,self.archive,self.profile,self.auth)
        self.ledger=p/"ledger.json"
        ws.write(self.ledger,dict(pdf_sha256=core.digest(self.pdf),author="synthetic agent",
            pages=[dict(page=1,disposition="positions",expected_rows=2,reason="synthetic PDF",
                rows=[dict(locator="line "+str(i),position=str(i),description="Pipe PE DN 90",unit="m",quantity="2")
                      for i in (1,2)])]))

    def get(self,stage,name):
        return ws.artifact(ws.load(self.job),stage,name)

    def prepare_export(self):
        ws.prepare(self.job,self.ledger)
        p=ws.read(self.get("catalog","packet.json"))
        req=self.p/"requests.json"
        ws.write(req,dict(packet_sha256=h.digest_json(p),queries={
            "1:line 1":[dict(code="KNR 9-99 9999-01",reason="targeted synthetic")]}))
        ws.refine(self.job,req)
        p=ws.read(self.get("catalog","packet.json"))
        ch=self.p/"choices.json"
        ws.write(ch,dict(author="synthetic agent",packet_sha256=h.digest_json(p),
            scope={h.source_key(r):dict(required=["install"],evidence="synthetic PDF") for r in p["review"]["items"]},
            choices={h.key(r):dict(candidate_id="a",reason="fixture",covers=["install"],scope_evidence="fixture")
                for r in p["review"]["items"]}))
        ws.export(self.job,[ch])
        self.assertEqual(ws.status(self.job)["catalog"]["source_rows"],2)

    def test_end_to_end_and_partial(self):
        self.prepare_export()
        original=self.get("handoff","PROBA_INCOMPLETE_JOB.ath")
        native=self.p/"native.ath"
        native.write_bytes((HEADER+MASTERS+pos(1,31,"Pipe PE DN 90")+pos(2,51,"Pipe PE DN 90")).encode("cp1250"))
        ws.attach_native(self.job,native)
        ws.price_packet(self.job)
        choice=self.p/"price-choices.json"
        ws.write(choice,ws.read(self.get("price_packet","price-choices.template.json")))
        ws.resolve_prices(self.job,choice)
        scope=ws.read(self.get("native","scope.template.json"))
        for r in scope["positions"].values():
            r["required_materials"]=[dict(label="fixture",all_of=["TEST MATERIAL"])]
            r["engineering_evidence"]=evidence()
        scope_path=self.p/"scope.json";ws.write(scope_path,scope)
        ws.deliver(self.job,scope_path)
        result=ws.status(self.job)["delivery"]
        self.assertEqual(result["state"],"FULL_PRICED_TRIAL_NATIVE_UI_REQUIRED")
        self.assertEqual(result["priced_positions"],2)
        self.assertIsNotNone(result["net"])
        full=self.get("delivery","PROBA_PRICED_NATIVE_JOB.ath")
        # Same shared material and percentage references, but second
        # position explicitly unresolved: no job total and no lost full handoff.
        scope["positions"]["2"]["engineering_evidence"]=None
        s2=self.p/"scope2.json";ws.write(s2,scope)
        ws.deliver(self.job,s2)
        r=ws.status(self.job)["delivery"]
        self.assertEqual(r["state"],"PARTIAL_PRICED_SUBSET_AND_FULL_HANDOFF")
        self.assertEqual(r["priced_positions"],1)
        self.assertIsNone(r["net"])
        self.assertTrue(full.exists())
        self.assertEqual(core.digest(original),core.digest(self.get("delivery","PROBA_INCOMPLETE_FULL_HANDOFF.ath")))
        self.assertTrue(self.get("delivery","PROBA_PRICED_SUBSET_NOT_TOTAL.ath").exists())
        ws.prepare(self.job,self.ledger)
        self.assertEqual(ws.status(self.job)["active_stage"],"catalog")
        self.assertTrue(full.exists())

    def test_reference_seed_and_priced_subset(self):
        # Paired first native restore has a smaller measured quantity;
        # the same exact neutral norm may be reused at the target quantity.
        probe=self.p/"probe.ath"; reference=self.p/"reference.ath"
        s=pos(1,31,"Pipe PE DN 90")
        s=s.replace("ob=2\t2\t\t1","ob=1\t1\t\t1").replace("il=2\r\n","il=1\r\n").replace("il=1\r\nij=0,5","il=0,5\r\nij=0,5")
        probe.write_bytes((HEADER+s[:s.index("[RMS 5]")]).replace(
            "pd5=TEST\tKATSRC_KATAL\tKNR 9-99 9999-01\t\r\n","").encode("cp1250"))
        reference.write_bytes((HEADER+MASTERS+s).encode("cp1250"))
        self.job=self.p/"Reference job"
        ws.init(self.job,self.pdf,self.index,self.permit,self.archive,self.profile,self.auth,
                native_probe=probe,native_reference=reference)
        self.prepare_export()
        ws.reference_packet(self.job)
        packet=ws.read(self.get("reference_packet","reference-packet.json"))
        self.assertEqual(packet["eligible_positions"],2)
        choice=ws.read(self.get("reference_packet","reference-choices.template.json"))
        choice["choices"]={"1":dict(donor_position="1",variant_confirmed=True,reason="synthetic exact reference",
            material_evidence="same synthetic material and size")}
        bad=self.p/"bad-reference-choice.json"
        wrong=json.loads(json.dumps(choice));wrong["choices"]["1"]["donor_position"]="wrong"
        ws.write(bad,wrong)
        with self.assertRaises(Exception):ws.seed_rms(self.job,bad)
        self.assertEqual(ws.status(self.job)["active_stage"],"reference_packet")
        cp=self.p/"reference-choice.json";ws.write(cp,choice)
        ws.seed_rms(self.job,cp)
        self.assertEqual(ws.status(self.job)["native_origin"]["origin"],"REFERENCE_REUSED_NOT_NATIVE_SAVE")
        seeded=self.get("native","PROBA_REFERENCE_RMS_JOB.ath").read_bytes()
        self.assertEqual(seeded.count(b"[POZYCJA]"),2)
        self.assertIn(b"il=2",seeded)
        ws.price_packet(self.job)
        price=self.p/"ref-price.json";ws.write(price,ws.read(self.get("price_packet","price-choices.template.json")))
        ws.resolve_prices(self.job,price)
        scope=ws.read(self.get("native","scope.template.json"))
        scope["positions"]["1"]["engineering_evidence"]=evidence()
        sp=self.p/"ref-scope.json";ws.write(sp,scope)
        ws.deliver(self.job,sp)
        r=ws.status(self.job)["delivery"]
        self.assertEqual(r["priced_positions"],1)
        self.assertEqual(r["total_positions"],2)
        self.assertIsNone(r["net"])

    def test_failed_revision_and_input_mutation(self):
        ws.prepare(self.job,self.ledger)
        before=ws.status(self.job)
        wrong=self.p/"wrong.json";ws.write(wrong,dict(packet_sha256="stale",queries={}))
        with self.assertRaises(ValueError):ws.refine(self.job,wrong)
        self.assertEqual(ws.status(self.job),before)
        self.assertFalse((self.job/".write-lock").exists())
        self.get("catalog","review.json").write_text("{}")
        with self.assertRaisesRegex(ValueError,"changed"):ws.status(self.job)

    def test_technology_binds_ledger_and_rejects_free_text(self):
        self.prepare_export()
        db=self.p/"tech.sqlite"
        with closing(sqlite3.connect(db)) as con, con:
            con.executescript("""
                CREATE TABLE donor_source(pair_id,sha256,status);
                CREATE TABLE positions(pair_id,position_id,description,unit_raw,quantity,element_no,ordinal);
                INSERT INTO donor_source VALUES ('a','aaa','PAIRED_CANDIDATE');
                INSERT INTO positions VALUES ('a','1','Wykop kat. III','m3','10','1','1');
            """)
        req=self.p/"technology-req.json"
        ws.write(req,[dict(source_locator="1:line 1",parameter="soil_category")])
        ws.technology_defaults(self.job,db,core.digest(db),req)
        report=ws.read(self.get("technology","technology.json"))
        self.assertEqual(report["rows"][0]["source_text"],"Pipe PE DN 90")
        self.assertEqual(report["rows"][0]["status"],"BOQ_REQUIRED")
        self.assertEqual(report["ledger_sha256"],core.digest(self.get("catalog","ledger.json")))
        before=ws.status(self.job)
        bad=self.p/"technology-bad.json"
        ws.write(bad,[dict(source_locator="1:line 1",parameter="soil_category",source_text="Wykop kat. III")])
        with self.assertRaisesRegex(ValueError,"ledger rows"):
            ws.technology_defaults(self.job,db,core.digest(db),bad)
        self.assertEqual(ws.status(self.job),before)
        ws.prepare(self.job,self.ledger)
        self.assertNotIn("technology",ws.load(self.job)["active"])

    def test_donor_to_scenario_pricing(self):
        self.prepare_export()
        donors=self.p/"donors";donors.mkdir()
        source=donors/"synthetic.ath"
        source.write_bytes(("[KOSZTORYS ATHENASOFT]\nwf=4\n"
            "[RMS ZEST 5]\nty=M\nna=TEST MATERIAL\t0\nid=100\t1\njm=szt.\t020\n"
            "[RMS ZEST 14]\nty=M\t1\nna=TEST PERCENT\t0\nid=0000000\t1\njm=%\t147\n"
            "[RMS ZEST 1]\nty=R\nna=TEST R\t0\nid=999\t1\njm=r-g\t149\n"
            "[POZYCJA]\nid=10\npd=TEST\tKNR\t9-99 9999-01\t9-99\t9999-01\t\t1\n"
            "na=Pipe PE DN 90\nob=1\njm=m\t040\n"
            "[RMS 5]\nnz=1\t0\t1\nnp=1\nwa=10\nil=1\n"
            "[RMS 14]\nnz=1,5\t0\t1,5\nnp=0\nop=M\nwa=0,15\nil=0,15\n"
            "[RMS 1]\nnz=0,5\t0\t0,5\nnp=1\nwa=5\nil=0,5\n").encode("cp1250"))
        db=self.p/"donors.sqlite"
        with closing(sqlite3.connect(db)) as con,con:
            con.executescript("""CREATE TABLE donor_source(pair_id,sha256,status);
                CREATE TABLE positions(pair_id,position_id,publisher,catalog_type,catalog_no,position_no,description,unit_raw,basis_extra,basis_flag,quantity);
                CREATE TABLE position_rms(pair_id,position_id,rms_ref,type,resource_name,resource_id,resource_unit,norm_nz,np,amount_il);
                CREATE TABLE ath_position_context(pair_id,position_id,source_line,position_modifiers_json,rms_fields_json);""")
            con.execute("INSERT INTO donor_source VALUES(?,?,?)",("s",core.digest(source),"ATH_ONLY_CANDIDATE"))
            con.execute("INSERT INTO positions VALUES(?,?,?,?,?,?,?,?,?,?,?)",("s","10","TEST","KNR","9-99","9999-01","Pipe PE DN 90","m\t040","","1","1"))
            for row in [("5","M","TEST MATERIAL\t0","100\t1","szt.\t020","1\t0\t1","1","1"),
                        ("14","M\t1","TEST PERCENT\t0","0000000\t1","%\t147","1,5\t0\t1,5","0","0,15"),
                        ("1","R","TEST R\t0","999\t1","r-g\t149","0,5\t0\t0,5","1","0,5")]:
                con.execute("INSERT INTO position_rms VALUES(?,?,?,?,?,?,?,?,?,?)",("s","10",*row))
            links=[dict(rms_ref=ref,line=i,fields=[]) for i,ref in enumerate(("5","14","1"),1)]
            con.execute("INSERT INTO ath_position_context VALUES(?,?,?,?,?)",("s","10",1,"[]",json.dumps(links)))
        ws.donor_packet(self.job,db,core.digest(db))
        choices=ws.read(self.get("donor_packet","donor-choices.template.json"))
        choice=dict(pair_id="s",donor_position="10",mode="EXACT_OBSERVATION",variant_reviewed=True,
            scope_complete=True,reason="synthetic variant",scope_evidence="synthetic BOQ",review_note="scenario")
        choices["choices"]={"1":choice}
        cp=self.p/"donor-choice.json";ws.write(cp,choices)
        ws.apply_donors(self.job,cp,donors)
        ws.price_packet(self.job)
        self.assertEqual(ws.read(self.get("price_packet","price-packet.json"))["source"]["ath_sha256"],core.digest(self.get("donor","PROBA_DONOR_JOB.ath")))
        pp=self.p/"donor-price-choices.json";ws.write(pp,ws.read(self.get("price_packet","price-choices.template.json")))
        ws.resolve_prices(self.job,pp)
        scope=ws.read(self.get("donor","scope.template.json"))
        scope["positions"]["1"].update(scope_complete=True,reason="synthetic complete operation")
        scope_path=self.p/"donor-scope.json";ws.write(scope_path,scope)
        ws.deliver(self.job,scope_path)
        r=ws.status(self.job)["delivery"]
        self.assertEqual(r["state"],"SCENARIO_VALUATION_REPORT_ONLY")
        self.assertEqual(r["priced_positions"],1)
        self.assertEqual(r["partial_net"],"114.30")
        self.assertIsNone(r["net"]);self.assertIsNone(r["scenario_net"])
        self.assertEqual(core.digest(self.get("delivery","PROBA_DONOR_UNPRICED_FULL.ath")),core.digest(self.get("donor","PROBA_DONOR_JOB.ath")))
        self.assertNotIn(b"KATSRC_KATAL",self.get("donor","PROBA_DONOR_JOB.ath").read_bytes())
        self.assertTrue(self.get("delivery","scenario-valuation.csv").exists())
        h=ws.status(self.job)["working_handoff"]
        self.assertTrue(h["mixed_export"])
        self.assertEqual(h["sha256"],core.digest(self.get("delivery","PROBA_MIXED_WORKING.ath")))
        self.assertIsNone(h["project_total"])
        self.assertFalse(h["production_approved"])
        self.assertEqual(h["priced_positions"],1)
        self.assertIn(b"BRAK WYCENY",Path(h["primary_ath"]).read_bytes())
        probe=self.p/"PROBA_MIXED_WORKSPACE.ath"; probe_report=self.p/"probe.json"
        book=self.get("delivery","scenario-book.json")
        delivery=self.get("delivery","delivery.json")
        self.assertEqual(ws.read(delivery)["scenario_book_sha256"],core.digest(book))
        import subprocess
        args=[sys.executable,str(ws.TOOLS/"scenario_ath_probe.py"),
            "--source",str(self.get("delivery","PROBA_DONOR_UNPRICED_FULL.ath")),
            "--book",str(book),"--delivery",str(delivery),"--output",str(probe),
            "--report",str(probe_report)]
        subprocess.run(args,check=True)
        pr=ws.read(probe_report)
        self.assertEqual(pr["priced_positions"],1)
        self.assertEqual(pr["total_positions"],2)
        self.assertEqual(pr["partial_net"],"114.30")
        self.assertIsNone(pr["project_total"])
        self.assertIn(b"BRAK WYCENY",probe.read_bytes())
        self.assertNotIn(b"KATSRC_KATAL",probe.read_bytes())
        # A modified price book must not be used by a delivered calibration.
        tampered=self.p/"tampered-book.json"
        tb=ws.read(book);tb["policy"]["kp"]="0";ws.write(tampered,tb)
        args[args.index("--book")+1]=str(tampered)
        args[args.index("--output")+1]=str(self.p/"PROBA_MIXED_TAMPERED.ath")
        args[args.index("--report")+1]=str(self.p/"tampered-report.json")
        self.assertNotEqual(subprocess.run(args,capture_output=True).returncode,0)
        self.assertFalse((self.p/"PROBA_MIXED_TAMPERED.ath").exists())
        before=ws.status(self.job)
        scope["donor_report_sha256"]="0"*64
        bad=self.p/"stale-donor-scope.json";ws.write(bad,scope)
        with self.assertRaises(Exception):ws.deliver(self.job,bad)
        self.assertEqual(ws.status(self.job),before)
        ws.deliver(self.job,scope_path,report_only=True)
        self.assertFalse(ws.status(self.job)["working_handoff"]["mixed_export"])
        self.assertNotIn("PROBA_MIXED_WORKING.ath",ws.load(self.job)["active"]["delivery"]["files"])
        # A new donor revision must invalidate the old price book and delivery.
        choices["choices"]["2"]=dict(choice,mode="SCENARIO_ANALOGY",scope_complete=False)
        cp2=self.p/"donor-choice2.json";ws.write(cp2,choices)
        ws.apply_donors(self.job,cp2,donors)
        self.assertNotIn("rates",ws.load(self.job)["active"])
        self.assertNotIn("delivery",ws.load(self.job)["active"])
        ws.price_packet(self.job)
        pp2=self.p/"donor-price-choices2.json";ws.write(pp2,ws.read(self.get("price_packet","price-choices.template.json")))
        ws.resolve_prices(self.job,pp2)
        scope=ws.read(self.get("donor","scope.template.json"))
        for item in scope["positions"].values():item.update(scope_complete=True,reason="synthetic complete operation")
        sp2=self.p/"donor-scope2.json";ws.write(sp2,scope)
        ws.deliver(self.job,sp2)
        self.assertEqual(ws.status(self.job)["delivery"]["priced_positions"],1)
        self.assertIsNone(ws.status(self.job)["delivery"]["scenario_net"])
        scope["positions"]["2"]["scope_completion_reason"]="Reviewed synthetic scope against its BOQ"
        sp3=self.p/"donor-scope3.json";ws.write(sp3,scope)
        ws.deliver(self.job,sp3)
        r=ws.status(self.job)["delivery"]
        self.assertEqual(r["priced_positions"],2)
        self.assertEqual(r["scenario_net"],"228.60")
        self.assertIsNone(r["net"])
        self.assertTrue(ws.status(self.job)["working_handoff"]["mixed_export"])
        for item in scope["positions"].values():item["scope_complete"]=False
        sp4=self.p/"donor-scope4.json";ws.write(sp4,scope)
        ws.deliver(self.job,sp4)
        h=ws.status(self.job)["working_handoff"]
        self.assertFalse(h["mixed_export"])
        self.assertEqual(h["priced_positions"],0)
        self.assertIsNone(h["partial_net"])

    def test_dbf_only_individual_to_authorized_mixed_ath(self):
        # No historical positions or original ATH files. The source archive
        # and the explicit synthetic individual norm supply the entire test operation.
        self.prepare_export()
        donors=self.p/"empty-donors";donors.mkdir()
        db=self.p/"empty-donors.sqlite"
        with closing(sqlite3.connect(db)) as con,con:
            con.executescript("""CREATE TABLE donor_source(pair_id,sha256,status);
                CREATE TABLE positions(pair_id,position_id,publisher,catalog_type,catalog_no,position_no,description,unit_raw,basis_extra,basis_flag,quantity);
                CREATE TABLE position_rms(pair_id,position_id,rms_ref,type,resource_name,resource_id,resource_unit,norm_nz,np,amount_il);
                CREATE TABLE ath_position_context(pair_id,position_id,source_line,position_modifiers_json,rms_fields_json);""")
        queries=self.p/"dbf-queries.json"
        ws.write(queries,{"1":[dict(description="TEST MATERIAL",terms=["test","material"],
            type="M",unit_code="020",reason="synthetic unit resource per operation")]})
        ws.donor_packet(self.job,db,core.digest(db),price_queries=queries)
        packet=ws.read(self.get("donor_packet","donor-packet.json"))
        matches=packet["price_resources"]["positions"]["1"][0]["matches"]
        self.assertEqual(len(matches),1)
        locator=matches[0]["row"]["locator"]
        choices=ws.read(self.get("donor_packet","donor-choices.template.json"))
        choices["choices"]={"1":dict(mode="INDIVIDUAL_SCENARIO",variant_reviewed=True,
            scope_complete=True,reason="synthetic material-only operation",
            scope_evidence="synthetic BOQ",review_note="test only",
            individual_resources=[dict(price_locator=locator,unit_norm="1",
                calculation="one unit per metre of synthetic operation",evidence="synthetic assumption")])}
        cp=self.p/"dbf-choice.json";ws.write(cp,choices)
        ws.apply_donors(self.job,cp,donors)
        self.assertEqual(ws.read(self.get("donor","donor-report.json"))["rms_positions"],1)
        # No second manual material price or scope choice is needed after
        # the explicit donor scope declaration and source authorization.
        auto=ws.read(self.get("donor","scope.agent.json"))
        self.assertTrue(auto["positions"]["1"]["scope_complete"])
        self.assertFalse(auto["positions"]["2"]["scope_complete"])
        self.assertIn("synthetic BOQ",auto["positions"]["1"]["reason"])
        ws.finish_working(self.job)
        pp=self.p/"dbf-price.json";ws.write(pp,ws.read(self.get("price_packet","price-choices.template.json")))
        carried=ws.read(self.get("rates","carried-prices.json"))
        self.assertEqual(len(carried["refs"]),1)
        effective=ws.read(self.get("rates","effective-price-choices.json"))
        self.assertEqual(effective["choices"][carried["refs"][0]]["locator"],locator)
        result=ws.status(self.job)["delivery"]
        self.assertEqual(result["priced_positions"],1)
        self.assertEqual(result["partial_net"],"25.91")
        self.assertIsNone(result["scenario_net"])
        self.assertTrue(ws.status(self.job)["working_handoff"]["mixed_export"])
        before=ws.status(self.job)
        self.assertEqual(ws.finish_working(self.job),before)
        self.assertEqual(before["completion"]["rms_positions"],1)
        self.assertEqual(before["completion"]["priced_positions"],1)
        self.assertEqual(before["completion"]["blocked_positions"],1)
        scope=ws.read(self.get("delivery","scope.json"))
        scope["positions"]["1"]["reason"]="Updated explicit engineering review"
        sp=self.p/"dbf-scope.json";ws.write(sp,scope)
        ws.finish_working(self.job,scope=sp)
        # Explicit defer is authoritative even when the exact DBF row is carried.
        override=ws.read(pp)
        override["choices"][carried["refs"][0]]=dict(defer=True,reason="synthetic deferral")
        op=self.p/"dbf-defer.json";ws.write(op,override)
        ws.finish_working(self.job,decisions=op)
        self.assertEqual(ws.read(self.get("rates","carried-prices.json"))["refs"],[])
        self.assertEqual(ws.read(self.get("delivery","scope.json"))["positions"]["1"]["reason"],
            "Updated explicit engineering review")
        self.assertEqual(ws.status(self.job)["delivery"]["priced_positions"],0)
        self.assertFalse(ws.status(self.job)["working_handoff"]["mixed_export"])
        queue=ws.read(self.get("delivery","completion-queue.json"))
        self.assertEqual(queue["counts"]["price_only_blocked_positions"],1)
        self.assertEqual(queue["shared_rate_tasks"][0]["single_rate_unlock_positions"],["1"])
        self.assertEqual(ws.finish_working(self.job)["delivery"]["priced_positions"],0)

    def test_completion_queue_prioritizes_shared_rates(self):
        from estimate.agent_completion import completion_queue, scope_from_trace
        sha="a"*64
        entries=[
            ("1",["MISSING_PRICE:7"],True),
            ("2",["MISSING_PRICE:7","MISSING_PRICE:8"],True),
            ("3",["MISSING_PRICE:8","SCENARIO_SCOPE_INCOMPLETE"],True),
            ("4",["SCENARIO_RMS_MISSING","SCENARIO_SCOPE_INCOMPLETE"],False),
            ("5",[],True)]
        calc=dict(source_sha256=sha,rows=[dict(id=i,issues=issues,links=[{}] if rms else [],
            status="BLOCKED" if issues else "PRICED_TRIAL") for i,issues,rms in entries])
        delivery=dict(source_sha256=sha,total_positions=5,priced_positions=1,
            rows=[dict(position_id=i,description="synthetic",quantity="1",unit=["m","040"],
                source_locator="1:"+i,origin="synthetic",status="REVIEW" if issues else "PRICED_SCENARIO")
                for i,issues,_ in entries],tasks=[dict(task="REVIEW_SOURCE_SCOPE",source_key="1:4")])
        packet=dict(source=dict(ath_sha256=sha),queue=[dict(ref=ref,identity={},status="NO_MATCH",
            candidates=[]) for ref in ("7","8")])
        q=completion_queue(delivery,calc,packet)
        self.assertEqual(q["counts"]["price_only_blocked_positions"],2)
        self.assertEqual(q["counts"]["rms_positions"],4)
        self.assertEqual(q["shared_rate_tasks"][0]["ref"],"7")
        self.assertEqual(q["shared_rate_tasks"][0]["single_rate_unlock_positions"],["1"])
        self.assertEqual(q["shared_rate_tasks"][0]["affected_positions"],["1","2"])
        self.assertEqual(q["shared_rate_tasks"][1]["single_rate_unlock_positions"],[])
        self.assertEqual(q["source_scope_tasks"],delivery["tasks"])
        self.assertEqual(q["position_tasks"][-1]["action"],"RECONSTRUCT_RMS")
        packet["source"]["ath_sha256"]="b"*64
        with self.assertRaisesRegex(ValueError,"different ATHs"):
            completion_queue(delivery,calc,packet)
        template=dict(restored_sha256=sha,positions={"1":{"scope_complete":False},"2":{"scope_complete":False}})
        donor=dict(schema="operis.donor-apply.v1",output_sha256=sha,positions=2,prices_included=False,
            unseeded_positions=["2"],trace=[dict(position_id="1",scope_complete=True,reason="r",
                scope_evidence="e",review_note="n",resources=[{}])])
        scope=scope_from_trace(template,donor)
        self.assertTrue(scope["positions"]["1"]["scope_complete"])
        self.assertFalse(scope["positions"]["2"]["scope_complete"])
        self.assertFalse(template["positions"]["1"]["scope_complete"])
        donor["trace"][0]["scope_evidence"]=""
        with self.assertRaisesRegex(ValueError,"lacks evidence"):scope_from_trace(template,donor)

    def test_reject_git_worktree(self):
        with self.assertRaisesRegex(ValueError,"outside Git"):ws.private(ws.REPO/"private-jobs")


if __name__=="__main__":
    unittest.main()
