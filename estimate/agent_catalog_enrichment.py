"""Enrich an existing private diagnostic catalog index without reading norm values."""
import argparse
import collections
import json
import re
import sqlite3
from contextlib import closing
from pathlib import Path
from estimate import agent_core as core

FLAG_EXPRESSIONS = {
    "q": "EXISTS(SELECT 1 FROM PytaniaPozycje q WHERE q.IDPozycji=p.IDPozycji)",
    "criteria": "EXISTS(SELECT 1 FROM KryteriaWyboru q WHERE q.IDPozycji=p.IDPozycji)",
    "other_unit": "EXISTS(SELECT 1 FROM JednostkiObmiaruPozycji q WHERE q.IDPozycji=p.IDPozycji)",
    "desc_change": "EXISTS(SELECT 1 FROM ZmianyOpisow q WHERE q.IDPozycji=p.IDPozycji)",
    "interpolation": "p.IDInterpolacjiPozycji IS NOT NULL",
    "calculator": "p.IDKalkulatora IS NOT NULL",
    "parent": "p.IDParenta IS NOT NULL",
    "variant": "trim(coalesce(p.Wariant,''))<>''",
    "merged": "trim(coalesce(p.PozycjaScalona,''))<>''",
    "locked": "coalesce(k.Blokada,0)<>0 OR coalesce(n.Blokada,0)<>0",
    "multiplier": " OR ".join(f"coalesce({a}.Wsp{b},'') NOT IN ('','1')" for a in ('p','k','n') for b in ('R','M','S')),
    "rms_variant": "EXISTS(SELECT 1 FROM RMSWPozycji rp WHERE rp.IDPozycji=p.IDPozycji AND trim(coalesce(rp.KombinacjaWariantow,''))<>'')",
}
FLAG_ORDER=list(FLAG_EXPRESSIONS)
SOURCE_BASIS_MASK=sum(1<<FLAG_ORDER.index(k) for k in ("q","criteria","desc_change","rms_variant"))
QUERY="SELECT hex(p.IDPozycji),p.Podstawa,k.Wydawnictwo,p.GlJednObm,k.Podstawa, "+ \
    "+".join(f"{1<<i}*({expr})" for i,expr in enumerate(FLAG_EXPRESSIONS.values()))+ \
    " FROM Pozycje p JOIN Katalogi k ON k.IDKatalogu=p.IDKataloguRoot JOIN Katalogi n ON n.IDKatalogu=p.IDKatalogu"


def enrich(index,catalog,units,output):
    # This operation retains the diagnostic/unbound state. It cannot grant
    # matching or export authorization and never mutates the source.
    hashes=dict(base_index_sha256=core.digest(index),catalog_sha256=core.digest(catalog),units_sha256=core.digest(units))
    with closing(core.ro(index)) as prior, closing(core.ro(catalog)) as c, closing(core.ro(units)) as u:
        meta=json.loads(prior.execute("SELECT value FROM meta").fetchone()[0])
        if meta.get("schema")!=core.VERSION or meta.get("diagnostic") is not True or meta.get("permission") is not None or meta.get("native_enrichment"):
            raise ValueError("Expected unbound diagnostic base index")
        if any(meta.get(k)!=hashes[k] for k in ("catalog_sha256","units_sha256")):
            raise ValueError("Native source SHA-256 mismatch")
        if any(x.execute("PRAGMA quick_check").fetchone()[0]!="ok" for x in (prior,c,u)):
            raise ValueError("Source integrity failed")
        out=Path(output)
        out.touch(exist_ok=False)
        try:
            with closing(sqlite3.connect(out)) as dest,dest:
                prior.backup(dest)
                dest.executescript("""CREATE TABLE native_flags(id TEXT PRIMARY KEY,mask INTEGER NOT NULL,root_match INTEGER NOT NULL);
                    CREATE TABLE native_units(raw_unit TEXT NOT NULL,unit_key TEXT NOT NULL,unit_code TEXT NOT NULL,PRIMARY KEY(raw_unit,unit_code));
                    CREATE INDEX native_units_by_key ON native_units(unit_key);""")
                old={x[0]:x[1:] for x in dest.execute("SELECT id,code,edition,raw_unit,status FROM entries")}
                stats=collections.Counter(); batch=[]
                for ident,code,edition,raw,root,mask in c.execute(QUERY):
                    code,edition,raw=[str(v or "").strip() for v in (code,edition,raw)]
                    if ident not in old:
                        raise ValueError("Missing or repeated native position")
                    a,b,d,status=old.pop(ident)
                    if (code,edition,raw)!=(a,b,d) or bool(mask)!=(status=="NATIVE_VARIANT_REQUIRED"):
                        raise ValueError("Native position identity or classification mismatch")
                    match=core.BASIS.fullmatch(code)
                    root_match=bool(match and core.norm(root or "")==core.norm(match[1]+" "+match[2]))
                    batch.append((ident,mask,int(root_match)))
                    if len(batch)>=5000:
                        dest.executemany("INSERT INTO native_flags VALUES (?,?,?)",batch);batch=[]
                    stats["rows"]+=1
                    stats["with_native_flags"]+=bool(mask)
                    stats["root_match"]+=root_match
                dest.executemany("INSERT INTO native_flags VALUES (?,?,?)",batch)
                if old:
                    raise ValueError("Native join lost positions")
                records={(str(name).strip(),core.unit(str(name)),str(code)) for name,code in
                         u.execute("SELECT TxtJM,KodJM FROM Jednmiar") if name and re.fullmatch(r"\d{3}",str(code))}
                dest.executemany("INSERT INTO native_units VALUES (?,?,?)",sorted(records))
                meta.update(native_enrichment=1,native_flag_order=FLAG_ORDER,base_index_sha256=hashes["base_index_sha256"])
                dest.execute("UPDATE meta SET value=?",(json.dumps(meta,sort_keys=True),))
                if dest.execute("PRAGMA quick_check").fetchone()[0]!="ok":
                    raise ValueError("Enriched index integrity failed")
                if any(core.digest(p)!=hashes[k] for k,p in (("base_index_sha256",index),("catalog_sha256",catalog),("units_sha256",units))):
                    raise ValueError("Source changed during enrichment")
                stats["native_units"]=len(records)
            return dict(stats,index_sha256=core.digest(out))
        except Exception:
            out.unlink(missing_ok=True)
            raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("index","catalog","units","output"): p.add_argument("--"+k,required=True,type=Path)
    a=p.parse_args()
    print(json.dumps(enrich(a.index,a.catalog,a.units,a.output),ensure_ascii=False))


if __name__=="__main__":
    main()
