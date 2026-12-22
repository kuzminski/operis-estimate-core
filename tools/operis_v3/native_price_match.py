#!/usr/bin/env python3
"""Resolve reusable approved rate records to the exact native RMS identity.

No fuzzy price assignment, no default zero price, no reuse of an expired
or region-incompatible rate. Agent can supply separate quote evidence.
"""
import argparse,json,hashlib
from collections import defaultdict,Counter
from pathlib import Path
from operis_pricing import evidence,dec,dateval,txt
from native_full_pricing import template

def key(m):
    # General resource IDs may repeat for different diameters and materials.
    return tuple(txt(m[k].replace("\t"," ")) for k in ("ty","na","id","jm"))

def match(source,library,region,day):
    date=dateval(day); region=txt(region)
    book=template(source)
    book.update(purpose="EVIDENCED_PRICING_TRIAL",region=region,date=day)
    by_key=defaultdict(list); rejected=Counter()
    for entry in library["resources"]:
        try:
            k=key(entry["identity"])
            evidence(entry["evidence"])
            dec(entry["price"])
            if entry["currency"]!="PLN" or entry["convention"]!="PLN_NET_RESOURCE":
                raise ValueError("PRICE_CONVENTION")
            if entry["region"]!=region:
                raise ValueError("OTHER_REGION")
            if not dateval(entry["valid_from"])<=date<=dateval(entry["valid_until"]):
                raise ValueError("DATE_OUTSIDE_WINDOW")
            by_key[k].append(entry)
        except (KeyError,TypeError,ValueError) as e:
            rejected[str(e)]+=1
    matches=[]
    for ref, row in book["resources"].items():
        candidates=by_key.get(key(row["identity"]),[])
        # Exact byte-level identity after the lookup, including variant and
        # unit code; normalization is navigation only, not a match permission.
        candidates=[e for e in candidates if e["identity"]==row["identity"]]
        if len(candidates)==1:
            e=candidates[0]
            row.update({k:e[k] for k in ("price","evidence","currency","convention","region","valid_from","valid_until")})
            status="MATCHED"
        elif not candidates:
            status="MISSING"
        else:
            status="AMBIGUOUS"
        matches.append(dict(ref=ref,identity=row["identity"],status=status,candidates=len(candidates)))
    return book,dict(source_sha256=book["source_sha256"],region=region,date=day,
        matches=matches,counts=dict(Counter(x["status"] for x in matches)),
        rejected=dict(rejected),engineering_review_required=True)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("source","library","book","report"):p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--region",required=True);p.add_argument("--date",required=True)
    a=p.parse_args()
    raw=a.library.read_bytes()
    book,r=match(a.source,json.loads(raw.decode("utf-8-sig")),a.region,a.date)
    r["library_sha256"]=hashlib.sha256(raw).hexdigest()
    paths=[a.book,a.report]
    if len(set(x.resolve() for x in paths))!=2 or any(x.exists() for x in paths):raise FileExistsError("Distinct new paths")
    with a.book.open("x",encoding="utf-8") as f:json.dump(book,f,ensure_ascii=False,indent=2)
    try:
        with a.report.open("x",encoding="utf-8") as f:json.dump(r,f,ensure_ascii=False,indent=2)
    except Exception:a.book.unlink(missing_ok=True);raise
    print(json.dumps(r["counts"]))
if __name__=="__main__":main()
