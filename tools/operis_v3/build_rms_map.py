#!/usr/bin/env python3
"""OPERIS V3: all-catalog read-only structural repository builder.
No normative BLOB values, vendor passwords, prices or address book exported.
A diagnostic output is not an authorization or an operational license.
"""
import argparse, csv, hashlib, json, sqlite3, os
from pathlib import Path
from contextlib import closing

def sha(path):
    with Path(path).open("rb") as f: return hashlib.file_digest(f, "sha256").hexdigest()

def readonly(path):
    return sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro", uri=True)

def check(path):
    with closing(readonly(path)) as db:
        if db.execute("PRAGMA quick_check").fetchall() != [("ok",)]:
            raise ValueError(f"SQLite integrity failure: {Path(path).name}")

def build(catalog, units, index, manifest, output):
    catalog,units,index,manifest,output=map(Path,(catalog,units,index,manifest,output))
    expected=json.loads(manifest.read_text(encoding="utf-8-sig"))
    hashes={"catalog_sha256":sha(catalog),"units_sha256":sha(units),"index_sha256":sha(index)}
    if any(hashes[k]!=expected[k] for k in hashes):
        raise ValueError("Source/index SHA-256 mismatch; rebuild and requalify the index instead of substituting")
    for p in (catalog,units,index): check(p)
    with closing(readonly(index)) as x:
        meta=json.loads(x.execute("SELECT value FROM meta").fetchone()[0])
        if meta.get("diagnostic") is not True or meta.get("permission") is not None:
            raise ValueError("Expected unbound diagnostic index")
        if any(meta.get(k)!=hashes[k] for k in ("catalog_sha256","units_sha256")):
            raise ValueError("Index meta differs from source digests")
    output.touch(exist_ok=False)
    try:
        with closing(sqlite3.connect(output,uri=True)) as db:
            db.execute("PRAGMA foreign_keys=ON")
            for alias,path in (("cat",catalog),("ix",index)):
                db.execute(f"ATTACH DATABASE ? AS {alias}",(path.resolve().as_uri()+"?mode=ro",))
            db.executescript("""
            CREATE TABLE meta(value TEXT NOT NULL);
            CREATE TABLE catalog_nodes(
              id BLOB PRIMARY KEY,parent_id BLOB,root_id BLOB,basis TEXT,edition TEXT,
              name TEXT,locked INTEGER,has_multipliers INTEGER
            ) WITHOUT ROWID;
            CREATE TABLE position_map(
              id BLOB PRIMARY KEY,catalog_id BLOB NOT NULL REFERENCES catalog_nodes(id),
              root_id BLOB NOT NULL REFERENCES catalog_nodes(id),ordinal INTEGER,
              source_basis TEXT,source_unit TEXT,
              native_flag_mask INTEGER NOT NULL,root_match INTEGER NOT NULL
            ) WITHOUT ROWID;
            CREATE TABLE resource_definitions(
              id BLOB PRIMARY KEY,type TEXT,name TEXT,unit TEXT,unit_code TEXT,
              resource_index TEXT,index_type INTEGER,catalog_id BLOB,resource_code INTEGER
            ) WITHOUT ROWID;
            CREATE TABLE resource_links(
              id BLOB PRIMARY KEY,position_id BLOB NOT NULL REFERENCES position_map(id),
              resource_id BLOB NOT NULL REFERENCES resource_definitions(id),
              type TEXT,ordinal INTEGER,measure_no INTEGER,has_variant INTEGER,
              has_project INTEGER,has_project_multiplier INTEGER,helper_id BLOB,
              helper_base INTEGER,norm_storage_bytes INTEGER
            ) WITHOUT ROWID;
            CREATE TABLE resource_card(
              id INTEGER PRIMARY KEY,parent_id INTEGER,category INTEGER,resource_index TEXT,
              classification INTEGER,unit_code TEXT,type INTEGER,name TEXT,group_id INTEGER,branch_id INTEGER
            );
            CREATE TABLE native_units(raw_unit TEXT,unit_code TEXT,unit_key TEXT,
              PRIMARY KEY(raw_unit,unit_code)) WITHOUT ROWID;
            INSERT INTO catalog_nodes SELECT IDKatalogu,IDParent,IDKataloguRoot,Podstawa,Wydawnictwo,Nazwa,
              coalesce(Blokada,0),
              CASE WHEN coalesce(WspR,'') NOT IN ('','1') OR coalesce(WspM,'') NOT IN ('','1')
                OR coalesce(WspS,'') NOT IN ('','1') THEN 1 ELSE 0 END
              FROM cat.Katalogi;
            INSERT INTO position_map
              SELECT p.IDPozycji,p.IDKatalogu,p.IDKataloguRoot,p.LP,p.Podstawa,p.GlJednObm,f.mask,f.root_match
              FROM cat.Pozycje p JOIN ix.entries e ON e.id=hex(p.IDPozycji)
              JOIN ix.native_flags f ON f.id=e.id;
            INSERT INTO resource_definitions SELECT IDNakladu,TypRMS,Nazwa,Jm,KodJM,Indeks,TypIndeksu,IDKatalogu,KodNakladu
              FROM cat.Naklady;
            INSERT INTO resource_links SELECT IDRMSWPoz,IDPozycji,IDElementu,TypRMS,LP,NumerObmiaru,
              CASE WHEN trim(coalesce(KombinacjaWariantow,''))<>'' THEN 1 ELSE 0 END,
              coalesce(CzyProjekt,0),
              CASE WHEN WspProjekt IS NOT NULL AND WspProjekt NOT IN (0,1) THEN 1 ELSE 0 END,
              DoKtoregoPomocn,LiczPomOd,length(Normas)
              FROM cat.RMSWPozycji;
            INSERT INTO native_units SELECT raw_unit,unit_code,unit_key FROM ix.native_units;
            CREATE INDEX links_by_position ON resource_links(position_id);
            CREATE INDEX links_by_resource ON resource_links(resource_id);
            CREATE INDEX positions_by_root ON position_map(root_id);
            CREATE INDEX resources_by_code ON resource_definitions(type,resource_index,unit_code);
            CREATE INDEX cards_by_code ON resource_card(type,resource_index,unit_code);
            CREATE TABLE position_coverage AS
              SELECT p.id AS position_id,count(l.id) AS links,
                sum(CASE WHEN l.type='R' THEN 1 ELSE 0 END) AS R,
                sum(CASE WHEN l.type='M' THEN 1 ELSE 0 END) AS M,
                sum(CASE WHEN l.type='S' THEN 1 ELSE 0 END) AS S,
                sum(coalesce(l.has_variant,0)) AS variant_links,
                sum(CASE WHEN r.unit_code='147' OR r.unit='%' THEN 1 ELSE 0 END) AS percent_links
              FROM position_map p LEFT JOIN resource_links l ON l.position_id=p.id
              LEFT JOIN resource_definitions r ON r.id=l.resource_id GROUP BY p.id;
            CREATE UNIQUE INDEX coverage_by_position ON position_coverage(position_id);
            """)
            with closing(readonly(units)) as cards:
                card_count=cards.execute("SELECT count(*) FROM KartotekaRMS").fetchone()[0]
                db.executemany("INSERT INTO resource_card VALUES (?,?,?,?,?,?,?,?,?,?)",
                    cards.execute("SELECT ID,IDparent,Kategoria,IndeksETO,KlasyfikacjaETO,KodJM,TypRMS,Nazwa,IDGrupa,IDBranza FROM KartotekaRMS"))
            counts={}
            for dest,src in (("catalog_nodes","cat.Katalogi"),("position_map","cat.Pozycje"),
                             ("resource_definitions","cat.Naklady"),("resource_links","cat.RMSWPozycji"),
                             ("resource_card","cards.KartotekaRMS"),("native_units","ix.native_units"),
                             ("position_coverage","ix.entries")):
                n=db.execute(f"SELECT count(*) FROM {dest}").fetchone()[0]
                s=card_count if dest=="resource_card" else db.execute(f"SELECT count(*) FROM {src}").fetchone()[0]
                if n!=s: raise ValueError(f"Source coverage mismatch: {dest} {n} != {s}")
                counts[dest]=n
            if db.execute("PRAGMA foreign_key_check").fetchone():
                raise ValueError("Foreign key integrity failure")
            mismatch=db.execute("""SELECT count(*) FROM resource_links l
                 JOIN resource_definitions r ON r.id=l.resource_id WHERE l.type IS NOT r.type""").fetchone()[0]
            if mismatch: raise ValueError("Resource type mismatch")
            meta=dict(schema=1,diagnostic=True,permission=None,**hashes,counts=counts,
                resource_types=dict(db.execute("SELECT type,count(*) FROM resource_links GROUP BY type")),
                catalog_roots=db.execute("SELECT count(*) FROM catalog_nodes WHERE parent_id IS NULL").fetchone()[0],
                positions_without_links=db.execute("SELECT count(*) FROM position_coverage WHERE links=0").fetchone()[0],
                positions_with_percent_links=db.execute("SELECT count(*) FROM position_coverage WHERE percent_links>0").fetchone()[0],
                variant_links=db.execute("SELECT count(*) FROM resource_links WHERE has_variant<>0").fetchone()[0],
                norm_storage_histogram=dict(db.execute("SELECT norm_storage_bytes,count(*) FROM resource_links GROUP BY norm_storage_bytes")),
                norm_values_included=False,prices_included=False,foreign_key_violations=0,type_mismatch=0,
                scope="ALL_SOURCE_CATALOGS_NO_TRADE_FILTER",
                join_key="hex(position_map.id) = catalog_index.entries.id")
            db.execute("INSERT INTO meta VALUES (?)",(json.dumps(meta,sort_keys=True),))
            db.commit()
            if db.execute("PRAGMA main.quick_check").fetchall()!=[("ok",)]: raise ValueError("Output integrity failure")
        if hashes!={"catalog_sha256":sha(catalog),"units_sha256":sha(units),"index_sha256":sha(index)}:
            raise ValueError("Input changed")
        return dict(meta,output_sha256=sha(output),output_bytes=output.stat().st_size,integrity="ok")
    except BaseException:
        output.unlink(missing_ok=True)
        raise

def main():
    a=argparse.ArgumentParser(description=__doc__)
    for k in ("catalog","units","index","manifest","output","report"): a.add_argument("--"+k,required=True,type=Path)
    p=a.parse_args()
    if p.report.exists(): raise FileExistsError(p.report)
    report=build(p.catalog,p.units,p.index,p.manifest,p.output)
    with p.report.open("x",encoding="utf-8") as f: json.dump(report,f,ensure_ascii=False,indent=2)
    print(json.dumps(report,ensure_ascii=False))
if __name__=="__main__": main()
