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

    def test_build_index_synthetic(self):
        import json
        import tempfile
        from pathlib import Path
        from estimate.agent_core import build_index, digest, ro
        with tempfile.TemporaryDirectory() as root:
            p=Path(root); catalog=p/"catalog.db"; units=p/"units.db"; out=p/"index.db"; permit=p/"permission.json"
            with sqlite3.connect(catalog) as db:
                db.executescript("""
                    CREATE TABLE Katalogi(IDKatalogu,Podstawa,Wydawnictwo,Blokada,WspR,WspM,WspS);
                    CREATE TABLE Pozycje(IDPozycji,IDKatalogu,IDKataloguRoot,Podstawa,Opis,GlJednObm,
                        IDInterpolacjiPozycji,IDKalkulatora,IDParenta,Wariant,PozycjaScalona,WspR,WspM,WspS);
                    CREATE TABLE PytaniaPozycje(IDPozycji);
                    CREATE TABLE KryteriaWyboru(IDPozycji);
                    CREATE TABLE JednostkiObmiaruPozycji(IDPozycji);
                    CREATE TABLE ZmianyOpisow(IDPozycji);
                    CREATE TABLE RMSWPozycji(IDPozycji,KombinacjaWariantow);
                    INSERT INTO Katalogi VALUES ('K','KNR 9-99','SYNTHETIC',0,'','','');
                    INSERT INTO Pozycje VALUES ('A','K','K','KNR 9-99 9999-01','rura PE DN 90','m',NULL,NULL,NULL,'','','','','');
                    INSERT INTO Pozycje VALUES ('B','K','K','KNR 9-99 9999-02','rura PE DN 160','m',NULL,NULL,NULL,'','','','','');
                    INSERT INTO Pozycje VALUES ('C','K','K','KNR 9-99 9999-03','rura PE DN 50','m',NULL,NULL,NULL,'','','','','');
                    INSERT INTO PytaniaPozycje VALUES ('B');
                    INSERT INTO RMSWPozycji VALUES ('C','variant');
                """)
            with sqlite3.connect(units) as db:
                db.executescript("CREATE TABLE Jednmiar(TxtJM,KodJM); INSERT INTO Jednmiar VALUES ('m','040');")
            permit.write_text(json.dumps(dict(catalog_sha256=digest(catalog),units_sha256=digest(units),
                license_basis="synthetic",permitted_use="tests only",matching=True,export=True)),encoding="utf-8")
            self.assertEqual(build_index(catalog,units,out,permit),{"CATALOG_REVIEW":1,"NATIVE_VARIANT_REQUIRED":2})
            db=ro(out)
            try:
                self.assertEqual(candidates(db,self.row)[0]["code"],"KNR 9-99 9999-01")
            finally:
                db.close()
            self.assertEqual(digest(catalog),json.loads(permit.read_text())["catalog_sha256"])
            with self.assertRaises(FileExistsError): build_index(catalog,units,out,permit)

    def test_bind_diagnostic_index_requires_hash_and_explicit_permission(self):
        import json
        import tempfile
        from pathlib import Path
        from estimate.agent_core import bind_index, digest
        with tempfile.TemporaryDirectory() as root:
            p=Path(root); source=p/"diagnostic.db"; out=p/"bound.db"; permit=p/"permission.json"
            meta=dict(schema=1,diagnostic=True,permission=None,catalog_sha256="a"*64,units_sha256="b"*64)
            with sqlite3.connect(source) as db:
                db.execute("CREATE TABLE meta(value TEXT)")
                db.execute("INSERT INTO meta VALUES (?)",(json.dumps(meta),))
            d=digest(source)
            permission=dict(catalog_sha256="a"*64,units_sha256="b"*64,
                            license_basis="synthetic test",permitted_use="tests only",matching=False,export=False)
            permit.write_text(json.dumps(permission),encoding="utf-8")
            with self.assertRaises(ValueError): bind_index(source,out,permit,d)
            self.assertFalse(out.exists())
            permission["matching"]=True
            permit.write_text(json.dumps(permission),encoding="utf-8")
            with self.assertRaises(ValueError): bind_index(source,out,permit,"c"*64)
            self.assertFalse(out.exists())
            report=bind_index(source,out,permit,d)
            self.assertFalse(report["export_allowed"])
            self.assertEqual(digest(source),d)
            with sqlite3.connect(out) as db:
                bound=json.loads(db.execute("SELECT value FROM meta").fetchone()[0])
            self.assertEqual(bound["permission"],permission)
            self.assertFalse(bound["diagnostic"])
            with self.assertRaises(FileExistsError): bind_index(source,out,permit,d)
