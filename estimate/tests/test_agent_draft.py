import hashlib
import sqlite3
import tempfile
import unittest
from pathlib import Path
from estimate import agent_core as core
from estimate.agent_draft import transcribe, unit_for, assess, render_draft, native_evidence, qty


class AgentDraftTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.row_factory=sqlite3.Row
        self.db.executescript("""CREATE TABLE entries(id,code,code_key,edition,description,raw_unit,unit_key,unit_code,status);
        INSERT INTO entries VALUES ('a','KNR 9-99 9999-01','knr 9-99 9999-01','TEST','rura PE DN 90','m','m','040','CATALOG_REVIEW');
        INSERT INTO entries VALUES ('b','KNR 9-99 9999-02','knr 9-99 9999-02','TEST','rura PE DN 90','m','m','040','NATIVE_VARIANT_REQUIRED');
        INSERT INTO entries VALUES ('c','KNR 9-99 9999-03','knr 9-99 9999-03','TEST','rura PVC DN 90','m','m','040','CATALOG_REVIEW');
        INSERT INTO entries VALUES ('d','KNR 9-99 9999-04','knr 9-99 9999-04','TEST','rura PE DN 160','m','m','040','CATALOG_REVIEW');
        """)
        self.info=dict(pdf_sha256="a"*64,pages=[dict(page=1),dict(page=2)])
        self.ledger=dict(pdf_sha256="a"*64,author="agent",pages=[
            dict(page=1,disposition="no_positions",expected_rows=0,reason="cover",rows=[]),
            dict(page=2,disposition="positions",expected_rows=2,reason="table visually checked",rows=[
                dict(locator="row 1",position="1",description="rura PE DN 90",unit="m",quantity="2,50"),
                dict(locator="row 2",position="2",description="rura PE DN 90",unit="m",quantity="10")])])

    def tearDown(self):
        self.db.close()

    def review(self):
        rows,audit=transcribe(self.ledger,self.info)
        for row in rows: row["unit_mapping"]=unit_for(self.db,row)
        return dict(pdf_sha256=self.info["pdf_sha256"],index_sha256="b"*64,
                    coverage=audit,native_reference=None,items=rows)

    def decisions(self,review,cid="a"):
        a,b=review["items"]
        return dict(author="agent",review_sha256=hashlib.sha256(core.canonical(review)).hexdigest(),
                    choices={a["id"]:dict(action="select",candidate_id=cid,reason="match"),
                             b["id"]:dict(action="defer",reason="resolve in Norma",candidate_id="b")})

    def test_missing_page_and_duplicate_row_rejected(self):
        with self.assertRaises(ValueError): transcribe(dict(self.ledger,pages=self.ledger["pages"][1:]),self.info)
        self.ledger["pages"][1]["rows"][1]["locator"]="row 1"
        with self.assertRaises(ValueError): transcribe(self.ledger,self.info)

    def test_mixed_draft_preserves_rows_no_invented_basis(self):
        review=self.review()
        data,report=render_draft(self.db,review,self.decisions(review),"TEST",{})
        text=data.decode("cp1250")
        self.assertEqual(text.count("[POZYCJA]"),2)
        self.assertIn("pd="+"\t"*6+"0",text)
        self.assertIn("pd5=\tKATSRC_UNDEF\t\t",text)
        self.assertIn("ob=2,50\t2,50\t\t1",text)
        self.assertIn("ob=10\t10\t\t1",text)
        self.assertNotIn("9999-02",text)
        self.assertNotIn("[RMS",text)
        self.assertEqual(report["counts"]["UNRESOLVED_PLACEHOLDER"],1)
        self.assertEqual(report["output_positions"],report["input_positions"])

    def test_blocks_conflicts_and_unproven_variants(self):
        review=self.review()
        for cid in ("b","c","d","absent"):
            with self.assertRaises(ValueError): render_draft(self.db,review,self.decisions(review,cid),"TEST",{})

    def test_native_reference_qualification_exact(self):
        with tempfile.TemporaryDirectory() as root:
            a=Path(root)/"probe.ath"; b=Path(root)/"restored.ath"
            base="[KOSZTORYS ATHENASOFT]\r\n[POZYCJA]\r\nid=1\r\npd=TEST\tKNR\t9-99 9999-02\t9-99\t9999-02\t\t1\r\njm=m\t040\r\nna=rura PE DN 90\r\nob=2\t2\t\t1\r\n"
            a.write_bytes(base.encode("cp1250"))
            b.write_bytes((base.replace("[POZYCJA]","[RMS ZEST 5]\r\n[POZYCJA]")+"pd5=TEST\tKATSRC_KATAL\tKNR 9-99 9999-02\t\r\n[RMS 5]\r\n").encode("cp1250"))
            evidence,proof=native_evidence(a,b)
            self.assertEqual(proof["matched_bases"],1)
            review=self.review()
            data,report=render_draft(self.db,review,self.decisions(review,"b"),"TEST",evidence)
            self.assertEqual(report["counts"]["NATIVE_REFERENCE_DRAFT"],1)
            self.assertIn("9999-02",data.decode("cp1250"))
            b.write_bytes(b.read_bytes().replace(b"[RMS 5]",b"[RMS 6]"))
            self.assertEqual(native_evidence(a,b)[1]["matched_bases"],0)
            b.write_bytes((base.replace("[POZYCJA]","[RMS ZEST 5]\r\n[POZYCJA]")+"pd5=TEST\tKATSRC_KATAL\tKNR 9-99 9999-02\t\r\n[RMS 5]\r\n").replace("ob=2\t2","ob=3\t3").encode("cp1250"))
            self.assertEqual(native_evidence(a,b)[1]["matched_bases"],0)

    def test_never_silent_quantity_or_unit_changes(self):
        for v in ("-1","1.234,56","1e3","unknown","1 2","12 34",1):
            with self.assertRaises(ValueError): qty(v)
        review=self.review()
        review["items"][1]["unit_mapping"]=None
        with self.assertRaises(ValueError): render_draft(self.db,review,self.decisions(review),"TEST",{})
        review=self.review(); decisions=self.decisions(review); review["items"][0]["quantity"]="999"
        with self.assertRaises(ValueError): render_draft(self.db,review,decisions,"TEST",{})

    def test_declared_basis_change_requires_explicit_ack(self):
        review=self.review()
        review["items"][0]["basis_code"]="KNR 9-99 9999-05"
        decisions=self.decisions(review)
        with self.assertRaises(ValueError): render_draft(self.db,review,decisions,"TEST",{})
        decisions["choices"][review["items"][0]["id"]]["confirm_basis_change"]=True
        self.assertEqual(render_draft(self.db,review,decisions,"TEST",{})[1]["counts"]["CATALOG_DRAFT"],1)

    def test_explicit_diameter_and_install_remove_conflict(self):
        from estimate.agent_draft import diameters
        self.assertEqual(diameters("rura o śr. zewnętrznej 63 mm, ścianka 4 mm"),{"63"})
        self.assertEqual(diameters("armatura DN: 80"),{"80"})
        self.assertEqual(diameters("zasuwa DN50"),{"50"})
        self.assertEqual(diameters("rura fi90"),{"90"})
        self.assertEqual(diameters("redukcja DN80/50"),{"80","50"})
        self.assertEqual(diameters("trójnik DN80x80x80"),{"80"})
        self.assertEqual(diameters("podsypka grubość 150 mm"),set())
        review=self.review()
        review["items"][0]["description"]="demontaż rury PE DN 90"
        self.db.execute("UPDATE entries SET description='montaż rury PE DN 90' WHERE id='a'")
        with self.assertRaises(ValueError): render_draft(self.db,review,self.decisions(review),"TEST",{})
        self.assertEqual(qty("1 234,50"),"1234.50")

    def test_exact_printed_basis_pending_only_and_dictionary_abbreviation(self):
        from estimate.agent_catalog_enrichment import SOURCE_BASIS_MASK
        self.db.executescript("""
            CREATE TABLE native_flags(id,mask,root_match);
            CREATE TABLE native_units(raw_unit,unit_key,unit_code);
            INSERT INTO native_units VALUES ('m','m','040'),('próba','proba','172');
            UPDATE entries SET raw_unit='prób.',unit_key='prob.',unit_code='',description='Proba szczelnosci' WHERE id='b';
        """)
        self.db.execute("INSERT INTO native_flags VALUES ('b',?,1)",(SOURCE_BASIS_MASK,))
        self.ledger["pages"][1]["rows"][0].update(description="Proba szczelnosci",unit="prób.",basis_code="KNR 9-99 9999-02")
        review=self.review()
        row=review["items"][0]
        self.assertEqual(row["unit_mapping"]["unit_code"],"172")
        self.assertEqual(row["unit_mapping"]["evidence"],"NATIVE_DICTIONARY_ABBREVIATION_PROB")
        candidate=self.db.execute("SELECT * FROM entries WHERE id='b'").fetchone()
        self.assertTrue(assess(self.db,candidate,row,{})["source_basis_eligible"])
        decisions=self.decisions(review,"b")
        decisions["choices"][row["id"]]["action"]="source_basis"
        data,report=render_draft(self.db,review,decisions,"TEST",{})
        self.assertIn("jm=próba\t172",data.decode("cp1250"))
        self.assertEqual(report["counts"]["SOURCE_BASIS_NATIVE_REVIEW"],1)
        self.assertFalse(assess(self.db,candidate,dict(row,basis_code=""),{})["source_basis_eligible"])
        self.db.execute("UPDATE native_flags SET mask=mask|512 WHERE id='b'")
        with self.assertRaises(ValueError): render_draft(self.db,review,decisions,"TEST",{})
        self.db.execute("UPDATE native_flags SET mask=?,root_match=0 WHERE id='b'",(SOURCE_BASIS_MASK,))
        with self.assertRaises(ValueError): render_draft(self.db,review,decisions,"TEST",{})


    def test_propose_exact_and_ambiguous(self):
        from estimate.agent_catalog_rank import propose_decisions
        review=self.review()
        row=review["items"][0]
        row["candidates"]=[dict(assess(self.db,self.db.execute("SELECT * FROM entries WHERE id='a'").fetchone(),row,{}),
                                exact_description=True,rank_score=1)]
        choices=propose_decisions(review)["choices"]
        self.assertEqual(choices[row["id"]]["action"],"select")
        self.assertEqual(choices[review["items"][1]["id"]]["action"],"defer")
        row["candidates"].append(dict(row["candidates"][0],id="b",draft_eligible=False))
        self.assertEqual(propose_decisions(review)["choices"][row["id"]]["action"],"defer")

    def test_lookup_prefix_unit_alias_and_cable_conflict(self):
        from estimate.agent_draft import lookup_rows
        self.db.executescript("""
            CREATE VIRTUAL TABLE search USING fts5(id UNINDEXED, description);
            INSERT INTO search SELECT id,lower(description) FROM entries;
        """)
        row=dict(description="rura PE DN 90",unit="mb")
        self.assertEqual(unit_for(self.db,row)["unit_code"],"040")
        candidates=lookup_rows(self.db,row,{})
        self.assertTrue(any(x["id"]=="a" and x["draft_eligible"] for x in candidates))
        self.db.execute("UPDATE entries SET description='montaż kabla YKY 5x4' WHERE id='a'")
        row=dict(description="montaż kabla YKY 5x10",unit="m")
        x=assess(self.db,self.db.execute("SELECT * FROM entries WHERE id='a'").fetchone(),row,{})
        self.assertTrue(x["cable_conflict"])
        self.assertFalse(x["draft_eligible"])


    def test_inferred_native_basis_requires_explicit_pending_review(self):
        from estimate.agent_catalog_enrichment import SOURCE_BASIS_MASK
        self.db.executescript("""
            CREATE TABLE native_flags(id,mask,root_match);
            CREATE TABLE native_units(raw_unit,unit_key,unit_code);
            INSERT INTO native_units VALUES ('m','m','040');
        """)
        self.db.execute("INSERT INTO native_flags VALUES ('b',?,1)",(SOURCE_BASIS_MASK,))
        review=self.review()
        row=review["items"][0]
        candidate=assess(self.db,self.db.execute("SELECT * FROM entries WHERE id='b'").fetchone(),row,{})
        self.assertTrue(candidate["inferred_basis_review_eligible"])
        self.assertFalse(candidate["source_basis_eligible"])
        decisions=self.decisions(review,"b")
        choice=decisions["choices"][row["id"]]
        choice["action"]="native_review"
        with self.assertRaises(ValueError): render_draft(self.db,review,decisions,"TEST",{})
        choice["confirm_native_review"]=True
        data,report=render_draft(self.db,review,decisions,"TEST",{})
        self.assertIn("9999-02",data.decode("cp1250"))
        self.assertEqual(report["counts"]["INFERRED_BASIS_NATIVE_REVIEW"],1)
        self.assertEqual(report["norms_verified"],0)
        self.db.execute("UPDATE native_flags SET mask=mask|512 WHERE id='b'")
        with self.assertRaises(ValueError): render_draft(self.db,review,decisions,"TEST",{})


    def test_interpolation_probe_is_explicit_and_never_qualified(self):
        from estimate.agent_catalog_enrichment import FLAG_ORDER
        from estimate.agent_catalog_rank import propose_decisions
        self.db.executescript("""
            CREATE TABLE native_flags(id,mask,root_match);
            CREATE TABLE native_units(raw_unit,unit_key,unit_code);
            INSERT INTO native_units VALUES ('m','m','040');
        """)
        mask=1<<FLAG_ORDER.index("interpolation")
        self.db.execute("INSERT INTO native_flags VALUES ('b',?,1)",(mask,))
        review=self.review()
        row=review["items"][0]
        c=assess(self.db,self.db.execute("SELECT * FROM entries WHERE id='b'").fetchone(),row,{})
        self.assertTrue(c["experimental_probe_eligible"])
        self.assertFalse(c["draft_eligible"])
        self.assertFalse(c["inferred_basis_review_eligible"])
        row["candidates"]=[dict(c,exact_description=True,rank_score=1)]
        self.assertEqual(propose_decisions(review)["choices"][row["id"]]["action"],"defer")
        p=propose_decisions(review,allow_native_probe=True)
        self.assertEqual(p["choices"][row["id"]]["action"],"native_probe")
        data,report=render_draft(self.db,review,p,"TEST",{})
        self.assertIn("9999-02",data.decode("cp1250"))
        self.assertEqual(report["counts"]["EXPERIMENTAL_NATIVE_PROBE"],1)
        self.assertEqual(report["norms_verified"],0)
        self.db.execute("UPDATE native_flags SET mask=mask|512 WHERE id='b'")
        with self.assertRaises(ValueError): render_draft(self.db,review,p,"TEST",{})

    def test_joint_alias_resolves_dictionary_but_remains_pending(self):
        self.db.executescript("""
            CREATE TABLE native_flags(id,mask,root_match);
            CREATE TABLE native_units(raw_unit,unit_key,unit_code);
            INSERT INTO native_units VALUES ('zlacze','zlacze','171');
            UPDATE entries SET description='Połączenie rur PE DN 90',raw_unit='złącz.',unit_key='zlacz.',unit_code='' WHERE id='b';
            INSERT INTO native_flags VALUES ('b',1,1);
        """)
        row=dict(description="Połączenie rur PE DN 90",unit="złącz.")
        self.assertEqual(unit_for(self.db,row)["unit_code"],"171")
        c=assess(self.db,self.db.execute("SELECT * FROM entries WHERE id='b'").fetchone(),row,{})
        self.assertTrue(c["inferred_basis_review_eligible"])
        self.assertFalse(c["draft_eligible"])
        self.assertIsNone(unit_for(self.db,dict(row,unit="szt.")))
        self.db.execute("INSERT INTO native_units VALUES ('zlacza','zlacza','999')")
        self.assertIsNone(unit_for(self.db,row))


    def test_repeated_native_restore_reference_requires_all_occurrences(self):
        with tempfile.TemporaryDirectory() as root:
            a=Path(root)/"probe.ath"; b=Path(root)/"restored.ath"
            header="[KOSZTORYS ATHENASOFT]\r\n"
            pos="[POZYCJA]\r\nid=1\r\npd=TEST\tKNR\t9-99 9999-02\t9-99\t9999-02\t\t1\r\njm=m\t040\r\nna=rura PE DN 90\r\nob=2\t2\t\t1\r\n"
            pos2=pos.replace("id=1","id=2")
            link="pd5=TEST\tKATSRC_KATAL\tKNR 9-99 9999-02\t\r\n[RMS 5]\r\n"
            a.write_bytes((header+pos+pos2).encode("cp1250"))
            b.write_bytes((header+"[RMS ZEST 5]\r\n"+pos+link+pos2+link).encode("cp1250"))
            self.assertEqual(native_evidence(a,b)[1]["matched_bases"],1)
            b.write_bytes((header+"[RMS ZEST 5]\r\n"+pos+link+pos2).encode("cp1250"))
            self.assertEqual(native_evidence(a,b)[1]["matched_bases"],0)


    def test_compact_dn_does_not_reuse_wrong_native_reference(self):
        row=dict(description="Montaż zasuwy kołnierzowej DN50",unit="szt.")
        self.db.execute("UPDATE entries SET description='Zasuwy kołnierzowe o śr.80 mm',raw_unit='szt.',unit_key='szt',unit_code='020' WHERE id='a'")
        c=assess(self.db,self.db.execute("SELECT * FROM entries WHERE id='a'").fetchone(),row,{})
        self.assertTrue(c["dimension_conflict"])
        self.assertFalse(c["draft_eligible"])
