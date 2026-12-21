"""Private, headless, price-free Estimate Core v2. No vendor runtime required."""
import argparse
import hashlib
import json
import re
import sqlite3
import unicodedata
from collections import defaultdict
from contextlib import closing
from decimal import Decimal
from pathlib import Path

BASIS = re.compile(r"(KNR(?:-W)?|KNNR|KSNR) ([A-Z0-9-]+) (\d{4}-\d{2,4})", re.I)
VERSION = 1
STOP = set("i z w na do o dla od lub po oraz przy".split())


def digest(path):
    with Path(path).open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def norm(text):
    return " ".join("".join(c for c in unicodedata.normalize("NFKD", str(text or "").casefold().replace("ł", "l")) if not unicodedata.combining(c)).split())


def unit(text):
    x = norm(text)
    return {"szt.": "szt", "kpl.": "kpl"}.get(x, x)


def words(text):
    return set(re.findall(r"[a-z]+|\d+(?:[.,]\d+)?", norm(text))) - STOP


def dimensions(text):
    s = norm(text).replace(",", ".")
    return set(re.findall(r"(?:\bdn\s*|\bfi\s*|[ø⌀]\s*)(\d+(?:\.\d+)?)", s) +
               re.findall(r"\b(\d+(?:\.\d+)?)\s*mm\b", s))


def ro(path):
    db = sqlite3.connect(Path(path).resolve(strict=True).as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA query_only=ON")
    db.execute("PRAGMA trusted_schema=OFF")
    return db


def field(value):
    if not isinstance(value, str) or not value.strip() or any(ord(c) < 32 for c in value):
        raise ValueError("Missing or unsafe ATH field")
    return value.strip()


def permission(path, expected=None, export=False):
    p = json.loads(Path(path).read_text(encoding="utf-8"))
    for k in ("license_basis", "permitted_use"):
        field(p.get(k))
    if p.get("matching") is not True or (export and p.get("export") is not True):
        raise ValueError("Matching/export permission not recorded")
    for k in ("catalog_sha256", "units_sha256"):
        if not re.fullmatch(r"[a-f0-9]{64}", str(p.get(k, ""))):
            raise ValueError("Missing source digest")
    if expected and any(p[k] != expected[k] for k in ("catalog_sha256", "units_sha256")):
        raise ValueError("Permission bound to different sources")
    return p


QUERY = """SELECT hex(p.IDPozycji) AS source_id,p.Podstawa AS code,
    k.Podstawa AS root_code,k.Wydawnictwo AS edition,p.Opis AS description,
    p.GlJednObm AS raw_unit,
    (EXISTS(SELECT 1 FROM PytaniaPozycje q WHERE q.IDPozycji=p.IDPozycji)
    OR EXISTS(SELECT 1 FROM KryteriaWyboru q WHERE q.IDPozycji=p.IDPozycji)
    OR p.IDPozycji IN (SELECT IDPozycji FROM JednostkiObmiaruPozycji)
    OR EXISTS(SELECT 1 FROM ZmianyOpisow q WHERE q.IDPozycji=p.IDPozycji)
    OR p.IDInterpolacjiPozycji IS NOT NULL OR p.IDKalkulatora IS NOT NULL
    OR p.IDParenta IS NOT NULL OR trim(coalesce(p.Wariant,''))<>''
    OR trim(coalesce(p.PozycjaScalona,''))<>''
    OR coalesce(k.Blokada,0)<>0 OR coalesce(n.Blokada,0)<>0
    OR coalesce(p.WspR,'') NOT IN ('','1') OR coalesce(p.WspM,'') NOT IN ('','1')
    OR coalesce(p.WspS,'') NOT IN ('','1')
    OR coalesce(k.WspR,'') NOT IN ('','1') OR coalesce(k.WspM,'') NOT IN ('','1')
    OR coalesce(k.WspS,'') NOT IN ('','1')
    OR coalesce(n.WspR,'') NOT IN ('','1') OR coalesce(n.WspM,'') NOT IN ('','1')
    OR coalesce(n.WspS,'') NOT IN ('','1')
    OR EXISTS(SELECT 1 FROM RMSWPozycji rp WHERE rp.IDPozycji=p.IDPozycji AND trim(coalesce(rp.KombinacjaWariantow,''))<>'')) AS complex
    FROM Pozycje p JOIN Katalogi k ON k.IDKatalogu=p.IDKataloguRoot
    JOIN Katalogi n ON n.IDKatalogu=p.IDKatalogu"""


def build_index(catalog, units, output, permit):
    hashes = {"catalog_sha256": digest(catalog), "units_sha256": digest(units)}
    p = permission(permit, hashes)
    out = Path(output)
    out.touch(exist_ok=False)
    try:
        with closing(ro(units)) as u, closing(ro(catalog)) as c, closing(sqlite3.connect(out)) as db, db:
            if c.execute("PRAGMA quick_check").fetchone()[0] != "ok" or u.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                raise ValueError("Source integrity check failed")
            mapping = defaultdict(set)
            for name, code in u.execute("SELECT TxtJM,KodJM FROM Jednmiar"):
                if name and re.fullmatch(r"\d{3}", str(code)):
                    mapping[unit(name)].add(code)
            db.executescript("""CREATE TABLE meta (value TEXT NOT NULL);
                CREATE TABLE entries (id TEXT PRIMARY KEY, code TEXT, code_key TEXT, edition TEXT,
                description TEXT, raw_unit TEXT, unit_key TEXT, unit_code TEXT, status TEXT);
                CREATE INDEX by_code ON entries(code_key,unit_key);
                CREATE VIRTUAL TABLE search USING fts5(id UNINDEXED, description, tokenize='unicode61 remove_diacritics 2');""")
            db.execute("INSERT INTO meta VALUES (?)", (json.dumps(dict(schema=VERSION, **hashes, permission=p), sort_keys=True),))
            for x in c.execute(QUERY):
                code, edition, desc, raw_unit = (str(x[k] or "").strip() for k in ("code","edition","description","raw_unit"))
                m = BASIS.fullmatch(code)
                codes = mapping[unit(raw_unit)]
                unit_code = next(iter(codes)) if len(codes) == 1 else ""
                status = "CATALOG_REVIEW"
                if x["complex"]:
                    status = "NATIVE_VARIANT_REQUIRED"
                elif not (m and norm(x["root_code"]) == norm(m[1]+" "+m[2]) and edition and desc and raw_unit and unit_code):
                    status = "UNSUPPORTED_BASIS_OR_UNIT"
                elif any(s in norm(edition) for s in ("wycofan", "nigdy nie zatwierdz")):
                    status = "WITHDRAWN_REVIEW"
                db.execute("INSERT INTO entries VALUES (?,?,?,?,?,?,?,?,?)",
                           (x["source_id"],code,norm(code),edition,desc,raw_unit,unit(raw_unit),unit_code,status))
                db.execute("INSERT INTO search VALUES (?,?)",(x["source_id"],norm(desc)))
            if db.execute("SELECT count(*) FROM entries").fetchone()[0] != c.execute("SELECT count(*) FROM Pozycje").fetchone()[0]:
                raise ValueError("Catalog join lost positions")
            # Ambiguous identifiers cannot be exported even if one variant appears simple.
            db.execute("""UPDATE entries SET status='AMBIGUOUS_BASIS'
                WHERE status='CATALOG_REVIEW' AND (code_key,edition,unit_key) IN
                (SELECT code_key,edition,unit_key FROM entries GROUP BY code_key,edition,unit_key HAVING count(*)>1)""")
            if hashes != {"catalog_sha256": digest(catalog), "units_sha256": digest(units)}:
                raise ValueError("Source changed during indexing")
            return dict(db.execute("SELECT status,count(*) FROM entries GROUP BY status"))
    except Exception:
        out.unlink(missing_ok=True)
        raise



def bind_index(index, output, permit, expected_index_sha256):
    """Make an operational copy of a diagnostic index after explicit approval.
    Does not create or imply a license. The declared scope must be verified by
    the owner before preparing the permission record.
    """
    if digest(index) != expected_index_sha256:
        raise ValueError("Unexpected diagnostic index SHA-256")
    with closing(ro(index)) as source:
        meta = json.loads(source.execute("SELECT value FROM meta").fetchone()[0])
        if meta.get("schema") != VERSION or meta.get("diagnostic") is not True or meta.get("permission") is not None:
            raise ValueError("Expected unbound diagnostic index")
        p = permission(permit, meta)
        if source.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("Diagnostic index integrity failed")
        out = Path(output)
        out.touch(exist_ok=False)
        try:
            with closing(sqlite3.connect(out)) as dest, dest:
                source.backup(dest)
                if digest(index) != expected_index_sha256:
                    raise ValueError("Diagnostic index changed")
                bound = dict(meta, permission=p, diagnostic=False, diagnostic_index_sha256=expected_index_sha256)
                dest.execute("UPDATE meta SET value=?", (json.dumps(bound, sort_keys=True),))
                if dest.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    raise ValueError("Operational index integrity failed")
            return dict(index_sha256=digest(out), catalog_sha256=meta["catalog_sha256"],
                        units_sha256=meta["units_sha256"], export_allowed=p.get("export") is True)
        except Exception:
            out.unlink(missing_ok=True)
            raise


def candidates(db, item, limit=8):
    supplied = norm(item.get("basis_code"))
    u = unit(item.get("unit"))
    q = words(item.get("description"))
    dims = dimensions(item.get("description"))
    if supplied:
        rows = db.execute("SELECT * FROM entries WHERE code_key=? AND unit_key=? ORDER BY id", (supplied,u))
    else:
        if not q or not u:
            return []
        query = " OR ".join('"'+w+'"' for w in sorted(q)[:40])
        rows = db.execute("""SELECT e.* FROM search JOIN entries e ON e.id=search.id
            WHERE search MATCH ? AND e.unit_key=? ORDER BY bm25(search),e.id LIMIT 300""",(query,u))
    result = []
    for row in rows:
        c = dict(row)
        if item.get("basis_edition") and norm(item["basis_edition"]) != norm(c["edition"]):
            continue
        w = words(c["description"])
        d = dimensions(c["description"])
        conflict = bool(dims and d and dims.isdisjoint(d))
        score = len(q & w)/max(1,len(q | w))
        c["rank_score"] = round(score + (0.25 if dims and dims & d else 0),6)
        c["dimension_conflict"] = conflict
        c["dimension_unconfirmed"] = bool(dims and not d)
        if conflict or c["dimension_unconfirmed"]:
            c["status"] = "DIMENSION_REVIEW"
        result.append(c)
    return sorted(result,key=lambda c:(c["dimension_conflict"],-c["rank_score"],c["code"],c["edition"],c["id"]))[:limit]


def suggest(index, input_path, permit):
    from estimate.parsers import parse_file, MAX_UPLOAD_BYTES
    source = Path(input_path)
    if source.stat().st_size > MAX_UPLOAD_BYTES:
        raise ValueError("Input exceeds parser size limit")
    ih, dh = digest(source), digest(index)
    with closing(ro(index)) as db:
        meta = json.loads(db.execute("SELECT value FROM meta").fetchone()[0])
        if meta["schema"] != VERSION or permission(permit,meta) != meta["permission"]:
            raise ValueError("Index permission or schema changed")
        parsed = parse_file(str(source),source.name,ih)
        items = []
        for row in parsed["items"]:
            items.append(dict(row,candidates=[] if row["match_status"]=="EXCEPTION" else candidates(db,row)))
    if ih != digest(source) or dh != digest(index):
        raise ValueError("Input or index changed")
    return dict(schema=VERSION,input_sha256=ih,index_sha256=dh,items=items,
                coverage_issues=parsed["coverage_issues"],prices_included=0,norms_verified=0)


def render(review, decisions, title):
    if review["coverage_issues"]:
        raise ValueError("Input coverage issues must be resolved; no silent omission")
    if decisions.get("review_sha256") != hashlib.sha256(canonical(review)).hexdigest():
        raise ValueError("Decisions refer to a different review")
    field(decisions.get("author"))
    choices = decisions.get("choices")
    if not isinstance(choices,dict) or set(choices) != {x["id"] for x in review["items"]}:
        raise ValueError("All input rows require explicit decisions")
    if not review["items"]:
        raise ValueError("Empty estimate")
    lines = ["[KOSZTORYS ATHENASOFT]","wf=5","pr=OPERIS\t0.2","nan="+field(title),"wan=PLN",""]
    for i, row in enumerate(review["items"],1):
        choice = choices[row["id"]]
        field(choice.get("reason"))
        c = next((x for x in row["candidates"] if x["id"]==choice.get("candidate_id")),None)
        if row["match_status"]=="EXCEPTION" or not c or c["status"]!="CATALOG_REVIEW" or c["dimension_conflict"] or c["dimension_unconfirmed"]:
            raise ValueError("Unresolved/complex row: "+row["id"])
        m = BASIS.fullmatch(c["code"])
        if not m or not re.fullmatch(r"\d{3}",c["unit_code"]) or unit(row["unit"])!=unit(c["raw_unit"]):
            raise ValueError("Basis or unit not supported")
        value = Decimal(row["quantity"])
        if not value.is_finite() or value < 0:
            raise ValueError("Invalid quantity")
        q = format(value,"f").replace(".",",")
        kind, catalog, position = m.groups()
        pd = "\t".join((field(c["edition"]),kind,catalog+" "+position,catalog,position,"","1"))
        lines += ["[POZYCJA]",f"id={i}","pd="+pd,"na="+field(row["description"]),f"nu={i}",
                  "ob="+q+"\t"+q+"\t\t1","jm="+field(c["raw_unit"])+"\t"+c["unit_code"],"",
                  "[PRZEDMIAR]","wo="+q+"\t1\t"+q,""]
    return ("\r\n".join(lines)+"\r\n").encode("cp1250",errors="strict")


def canonical(obj):
    return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action",required=True)
    b = sub.add_parser("index")
    for k in ("catalog","units","output","permission"): b.add_argument("--"+k,required=True,type=Path)
    bind = sub.add_parser("bind-index")
    for k in ("index","output","permission"): bind.add_argument("--"+k,required=True,type=Path)
    bind.add_argument("--expected-index-sha256",required=True)
    for action in ("suggest","export"):
        s = sub.add_parser(action)
        for k in ("index","input","permission","review"): s.add_argument("--"+k,required=True,type=Path)
        if action=="export":
            s.add_argument("--decisions",required=True,type=Path)
            s.add_argument("--output",required=True,type=Path)
            s.add_argument("--title",default="OPERIS - PROBA")
    a = parser.parse_args()
    if a.action=="index":
        print(json.dumps(build_index(a.catalog,a.units,a.output,a.permission),ensure_ascii=False)); return
    if a.action=="bind-index":
        print(json.dumps(bind_index(a.index,a.output,a.permission,a.expected_index_sha256),ensure_ascii=False)); return
    fresh = suggest(a.index,a.input,a.permission)
    if a.action=="suggest":
        with a.review.open("xb") as f: f.write(canonical(fresh))
        print(json.dumps(dict(rows=len(fresh["items"]),review_sha256=hashlib.sha256(canonical(fresh)).hexdigest(),
                              coverage_issues=len(fresh["coverage_issues"]))))
        return
    with closing(ro(a.index)) as db:
        meta = json.loads(db.execute("SELECT value FROM meta").fetchone()[0])
    if permission(a.permission,meta,export=True) != meta["permission"] or digest(a.index) != fresh["index_sha256"]:
        raise ValueError("Index or permission changed during export")
    if json.loads(a.review.read_text(encoding="utf-8")) != fresh:
        raise ValueError("Stale or modified review")
    if a.output.suffix.lower()!=".ath" or not a.output.name.startswith("PROBA_"):
        raise ValueError("Use PROBA_*.ath")
    data = render(fresh,json.loads(a.decisions.read_text(encoding="utf-8")),a.title)
    with a.output.open("xb") as f: f.write(data)
    print(json.dumps(dict(rows=len(fresh["items"]),ath_sha256=digest(a.output),prices_included=0,norms_verified=0)))


if __name__=="__main__":
    main()
