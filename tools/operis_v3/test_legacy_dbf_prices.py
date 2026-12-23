import struct,unittest,tempfile,zipfile
from pathlib import Path
from legacy_dbf_prices import dbf,archive,candidates,resolve,specification
from test_native_full_pricing import HEADER,MASTERS,pos

def table(fields,records):
    h=33+32*len(fields);r=1+sum(n for _,_,n in fields)
    b=bytearray(h);b[0]=3;struct.pack_into("<IHH",b,4,len(records),h,r)
    for i,(name,typ,n) in enumerate(fields):
        o=32+32*i;b[o:o+len(name)]=name.encode();b[o+11]=ord(typ);b[o+16]=n
    b[-1]=13
    for row in records:
        b.extend(b" ")
        for name,typ,n in fields:
            v=row.get(name,"").encode("cp852")
            b.extend(v.rjust(n) if typ=="N" else v.ljust(n))
    return bytes(b)+b"\x1a"

class LegacyDBFTests(unittest.TestCase):
    def test_dbf_and_candidate_identity(self):
        f=[("SYM_ETO","C",7),("JM","C",3),("NAZWA","C",60),("SR","N",9)]
        raw=table(f,[dict(SYM_ETO="100",JM="020",NAZWA="Zasuwa fi 80 mm",SR="12.34")])
        self.assertEqual(list(dbf(raw))[0][1]["NAZWA"],"Zasuwa fi 80 mm")
        with self.assertRaises(ValueError):list(dbf(raw[:-10]))
        row=dict(table="CM",type="M",unit_code="020",code="100",name="Zasuwa fi 80 mm",price="12.34",locator="test")
        m=dict(ty="M\t0",id="100\t2\t",jm="szt.\t020",na="Zasuwa fi 80 mm\t0\t")
        self.assertEqual(candidates(m,[row],"ZP")["status"],"EXACT_REVIEW")
        self.assertEqual(candidates(m,[dict(row,name="Zasuwa fi 50 mm")],"ZP")["status"],"NO_MATCH")
        self.assertEqual(candidates(m,[dict(row,unit_code="040")],"ZP")["status"],"NO_MATCH")
        self.assertEqual(candidates(m,[row,row],"ZP")["status"],"CANDIDATES_REVIEW")
        self.assertEqual(candidates(m,[dict(row,code="101")],"ZP")["status"],"CANDIDATES_REVIEW")
    def test_price_semantics_reject_wrong_commodity(self):
        self.assertIsNone(specification("uszczelki gumowe fi 80 mm","Zasuwa klinowa z uszczelnieniem gumowym fi 80 mm"))
        self.assertIsNotNone(specification("uszczelki gumowe fi 80 mm","Uszczelka gumowa płaska fi 65-80mm"))
        self.assertIsNone(specification("śruby stalowe M14","Śruby stalowe M-16"))
        self.assertIsNone(specification("rury PE fi 90 mm","Rura PE do odwadniania dachów fi 90 mm","Rurociąg wodociągowy"))
        self.assertIsNone(specification("rury PE fi 90 mm","Rura PE do wody 63x5,8 mm","Rurociąg wodociągowy"))
        self.assertIsNotNone(specification("rury PE fi 90 mm","Rura PE do wody 90x8,2 mm","Rurociąg wodociągowy"))
        self.assertIsNone(specification("prościarka do rur PE","Prościarka do prętów"))
    def test_explicit_fitting_shape_and_joining_method(self):
        material="kształtki żeliwne ciśnieniowe kołnierzowe o śr. 80 mm - trójnik"
        self.assertIsNone(specification(material,"Króciec żeliwny kołnierzowy fi 80 mm"))
        self.assertIsNotNone(specification(material,"Trójnik żeliwny kołnierzowy fi 80 mm"))
        self.assertIsNone(specification("kolano PE, PEHD o śr. zewn. 90 mm","Kolano 90 st. bose z PE100, SDR 11, fi 90mm","montaż kolana elektrooporowego PE fi 90"))
        self.assertIsNotNone(specification("kolano PE, PEHD o śr. zewn. 90 mm","Kolano 90st. elektrooporowe z PE100, SDR 11, fi 90mm","montaż kolana elektrooporowego PE fi 90"))
        self.assertIsNone(specification("mufa elektrooporowa PE dn63","Mufa elektrooporowa do odwadniania dachów PE fi 63"))
        self.assertIsNone(specification("mufa elektrooporowa PE dn63","Mufa elektrooporowa PE dn90"))
        self.assertIsNone(specification("zgrzewarka do zgrzewania elektrooporowego kształtek PE","Zgrzewarka do folii - kpl."))
        self.assertIsNotNone(specification("agregat prądotwórczy","Zespół prądotwórczy trójfazowy, przewoźny 5 kVA"))

    def test_cast_iron_coupler_material_survives_head_refinement(self):
        compatible="Mufa żeliwna fi 80 mm"
        incompatible=("Mufa PVC fi 80 mm","Mufa PE fi 80 mm","Mufa fi 80 mm")
        for material in ("kształtki żeliwne - mufa fi 80 mm","Mufa żeliwna fi 80 mm"):
            with self.subTest(material=material):
                self.assertIsNotNone(specification(material,compatible))
                for wrong in incompatible:
                    self.assertIsNone(specification(material,wrong))
                master=dict(ty="M\t0",id="100\t2\t",jm="szt.\t020",na=material+"\t0\t")
                row=dict(table="CM",type="M",unit_code="020",code="100",price="12.34")
                rejected=[dict(row,name=wrong,locator="wrong"+str(i)) for i,wrong in enumerate(incompatible)]
                self.assertEqual(candidates(master,rejected,"ZP"),dict(status="NO_MATCH",candidates=[]))
                result=candidates(master,rejected+[dict(row,name=compatible,locator="iron")],"ZP")
                self.assertEqual([x["locator"] for x in result["candidates"]],["iron"])
        self.assertIsNotNone(specification("Mufa PVC fi 80 mm","Mufa PVC fi 80 mm"))

    def test_fitting_refinements_inherit_nominal_size_constraints(self):
        for shape in ("trójnik","kolano","redukcja","tuleja","mufa","króciec","nasuwka"):
            for prefix in ("kształtki żeliwne - ",""):
                with self.subTest(shape=shape,prefix=prefix):
                    material=prefix+shape+" żeliwny 80 mm"
                    wrong=shape+" żeliwny fi 100 mm"
                    bare_wrong=shape+" żeliwny 100 mm"
                    right=shape+" żeliwny fi 80 mm"
                    self.assertIsNone(specification(material,wrong))
                    self.assertIsNone(specification(material,bare_wrong))
                    self.assertIsNone(specification(right,bare_wrong))
                    self.assertIsNotNone(specification(material,right))
                    self.assertFalse(specification(material,right)["dimension_unconfirmed"])
                    self.assertTrue(specification(material,shape+" żeliwny")["dimension_unconfirmed"])
                    master=dict(ty="M\t0",id="100\t2\t",jm="szt.\t020",na=material+"\t0\t")
                    row=dict(table="CM",type="M",unit_code="020",code="100",price="12.34")
                    rejected=[dict(row,name=wrong,locator="wrong"),dict(row,name=bare_wrong,locator="bare")]
                    self.assertEqual(candidates(master,rejected,"ZP"),dict(status="NO_MATCH",candidates=[]))
                    result=candidates(master,rejected+[dict(row,name=right,locator="right")],"ZP")
                    self.assertEqual([x["locator"] for x in result["candidates"]],["right"])
        self.assertIsNone(specification("kształtki żeliwne - trójnik 80 mm",
                                        "Kształtki żeliwne - trójnik fi 100 mm"))

    def test_refined_stub_inherits_technology_constraints(self):
        material="kształtki PE - króciec fi 80 mm"
        self.assertIsNone(specification(material,"Króciec PVC fi 80 mm"))
        self.assertIsNone(specification(material,"Króciec PE fi 80 mm do gazu"))
        self.assertIsNone(specification(material,"Króciec PE fi 80 mm","montaż elektrooporowy"))
        self.assertIsNotNone(specification(material,"Króciec PE elektrooporowy fi 80 mm","montaż elektrooporowy"))

    def test_actual_material_identity_conflicts(self):
        self.assertIsNone(specification('kształtki żeliwne "F" fi 80 mm',"Kształtka silikatowa 80 mm"))
        self.assertIsNone(specification("obudowy żeliwne do zasuw fi 80 mm","Obudowa bezpieczników 80"))
        self.assertIsNone(specification("folia aluminiowa","Folia elastyczna w płynie"))
        self.assertIsNone(specification("zawór przelotowy 50 mm","Zawór przelotowy fi 15 mm"))
    def test_read_archive_and_resolve(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp);z=p/"source.zip";ath=p/"source.ath"
            ath.write_bytes((HEADER+MASTERS+pos(1,31)).encode("cp1250"))
            f=[("SYM_ETO","C",7),("JM","C",3),("NAZWA","C",60),("SR","N",9)]
            with zipfile.ZipFile(z,"w") as a:
                a.writestr("1kw2026/CM126.dbf",table(f,[dict(SYM_ETO="100",JM="020",NAZWA="TEST MATERIAL",SR="12.34")]))
                a.writestr("1kw2026/CS126.dbf",table([("SYMBOL","C",5),("NAZWA","C",60),("SR","N",9)],[]))
                a.writestr("1kw2026/ROB126.dbf",table(f+[("REGION","C",3),("TYP","C",1)],[]))
                a.writestr("1kw2026/CP126.dbf",table([("SYM_GRUPA","C",5),("SYM_PROD","C",3),("SYM_SZCZ","C",4),("JM_KOD","C",3),("NAZWA","C",60),("PRODUC","C",30),("CENA","N",9)],[]))
            from operis_pricing import sha
            e=dict(source="SYNTHETIC",locator="test",license_basis="synthetic",permitted_use="test",approved=True)
            policy=dict(archive_sha256=sha(z),convention="PLN_NET_RESOURCE_WITHOUT_KZ",source_evidence=e,
                choices={"1":dict(owner_price="47",evidence=e)})
            book,r=resolve(ath,z,"1kw2026","126","ZP","2026-03-01",policy)
            self.assertTrue(r["complete"])
            self.assertEqual(book["resources"]["5"]["price"],"12.34")
            self.assertEqual(book["resources"]["1"]["price"],"47")
            self.assertFalse(r["production_approved"])
            with self.assertRaises(ValueError):resolve(ath,z,"1kw2026","126","ZP","2026-12-01",policy)
