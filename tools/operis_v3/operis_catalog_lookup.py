#!/usr/bin/env python3
"""All-family review interface over the bound OPERIS index and private RMS map.
No family whitelist for search. Results are candidates, not authorized native bases.
No normative amounts, prices or vendor BLOBs are read.
Requires the official bound index and explicit documented permission for the
catalog + RMS-structure use in the current runtime.
"""
import argparse, hashlib, json, sqlite3, re, unicodedata
from pathlib import Path
from contextlib import closing

def sha(path):
    with Path(path).open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()
def ro(path):
    db=sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro",uri=True)
    db.row_factory=sqlite3.Row
    db.execute("PRAGMA query_only=ON")
    return db
def norm(x):
    return " ".join("".join(c for c in unicodedata.normalize("NFKD",str(x or "").casefold().replace("ł","l")) if not unicodedata.combining(c)).split())
def unit(x):return {"szt.":"szt","kpl.":"kpl"}.get(norm(x),norm(x))
def read(p):return json.loads(Path(p).read_text(encoding="utf-8-sig"))
def verify(ix,mp,perm,manifest,scope):
    with closing(ro(ix)) as db,closing(ro(mp)) as m:
        im=json.loads(db.execute("SELECT value FROM meta").fetchone()[0]);mm=json.loads(m.execute("SELECT value FROM meta").fetchone()[0])
        p=read(perm); s=read(scope); mf=read(manifest)
        if im.get("diagnostic") is not False or im.get("permission")!=p or p.get("matching") is not True:
            raise ValueError("Official index not bound for matching")
        if not all(isinstance(p.get(k),str) and p[k].strip() for k in ("license_basis","permitted_use")):
            raise ValueError("No documented matching permission")
        if im.get("diagnostic_index_sha256")!=mm.get("index_sha256"):
            raise ValueError("RMS map belongs to a different index")
        for k in ("catalog_sha256","units_sha256"):
            if not (im.get(k)==mm.get(k)==p.get(k)):raise ValueError("Source binding differs")
        if sha(mp)!=mf.get("output_sha256"):raise ValueError("RMS map SHA-256 mismatch")
        if s.get("rms_map_sha256")!=mf.get("output_sha256") or s.get("rms_structure_lookup") is not True:
            raise ValueError("No documented map authorization")
        if not all(isinstance(s.get(k),str) and s[k].strip() for k in ("license_basis","permitted_use","runtime")):
            raise ValueError("No documented scope/runtime for RMS lookup")
def search(db, description, u, code, limit):
    if not u.strip():raise ValueError("Explicit unit required")
    if not 1<=limit<=300:raise ValueError("Limit 1..300")
    if code:
        rows=db.execute("SELECT * FROM entries WHERE code_key=? AND unit_key=? ORDER BY edition,id",(norm(code),unit(u))).fetchall()
        return [dict(r) for r in rows],False
    tokens=set(re.findall(r"[a-z]+|\d+(?:[.,]\d+)?",norm(description)))-set("i z w na do o dla od lub po oraz przy".split())
    if not tokens:raise ValueError("Description required")
    query=" OR ".join('"'+x+'"' for x in sorted(tokens)[:40])
    rows=db.execute("""SELECT e.* FROM search JOIN entries e ON e.id=search.id
       WHERE search MATCH ? AND e.unit_key=? ORDER BY bm25(search),e.id LIMIT ?""",(query,unit(u),limit+1)).fetchall()
    return [dict(r) for r in rows[:limit]],len(rows)>limit
def main():
    a=argparse.ArgumentParser(description=__doc__)
    for k in ("index","map","permission","manifest","scope"):a.add_argument("--"+k,required=True,type=Path)
    s=a.add_subparsers(dest="cmd",required=True)
    l=s.add_parser("search");l.add_argument("--description",default="");l.add_argument("--unit",required=True);l.add_argument("--code",default="");l.add_argument("--limit",type=int,default=80)
    r=s.add_parser("resources");r.add_argument("--id",required=True)
    p=a.parse_args();verify(p.index,p.map,p.permission,p.manifest,p.scope)
    with closing(ro(p.index)) as db,closing(ro(p.map)) as mp:
        if p.cmd=="search":
            rows,truncated=search(db,p.description,p.unit,p.code,p.limit)
            for x in rows:
                c=mp.execute("SELECT links,R,M,S,variant_links,percent_links FROM position_coverage WHERE position_id=?",(bytes.fromhex(x["id"]),)).fetchone()
                if c is None:raise ValueError("Missing linked position")
                x["resource_coverage"]=dict(c)
            print(json.dumps(dict(candidates=rows,truncated=truncated,scope="ALL_FAMILIES",norm_amounts_included=False),ensure_ascii=False))
        else:
            if not re.fullmatch(r"[A-Fa-f0-9]{32}",p.id):raise ValueError("Invalid source position ID")
            item=db.execute("SELECT * FROM entries WHERE id=?",(p.id.upper(),)).fetchone()
            if item is None:raise ValueError("Unknown ID")
            rows=mp.execute("""SELECT hex(l.id) AS link_id,l.type,l.ordinal,l.measure_no,l.has_variant,l.has_project,
                l.has_project_multiplier,l.helper_base,l.norm_storage_bytes,hex(r.id) AS resource_id,r.name,r.unit,r.unit_code,
                r.resource_index,r.index_type FROM resource_links l JOIN resource_definitions r ON r.id=l.resource_id
                WHERE l.position_id=? ORDER BY l.ordinal,l.id""",(bytes.fromhex(p.id),)).fetchall()
            print(json.dumps(dict(position=dict(item),resources=[dict(r) for r in rows],norm_amounts_included=False,
                status="NATIVE_NORM_RESTORE_OR_APPROVED_INDIVIDUAL_CALCULATION_REQUIRED"),ensure_ascii=False))
if __name__=="__main__":main()
