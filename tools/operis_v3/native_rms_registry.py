#!/usr/bin/env python3
"""Private native ATH observation registry and catalog-safe pricing plan.

Native observations are not approved norms, and prices are not copied from ATH.
No mutation of the native estimate, catalog fields, variant metadata or totals.
The plan is an auditable handoff; actual native price import/apply and save must
use licensed Norma. No claim that this CSV is a supported native price format.
"""
import argparse
import csv
import hashlib
import json
from collections import defaultdict, Counter
from decimal import Decimal
from pathlib import Path
from operis_pricing import native_observations, rates, dateval, txt, dec, evidence
from audit_catalog_handoff import basis


def canonical(obj):
    return json.dumps(obj,ensure_ascii=False,sort_keys=True,separators=(",",":")).encode("utf-8")


def digest(obj):
    return hashlib.sha256(canonical(obj)).hexdigest()


def native_identity(r):
    b=basis(r)
    p=r.get("pd5",[])
    u=r.get("unit",[])
    if not b or len(p)<3 or p[1]!="KATSRC_KATAL" or p[2]!=b[1] or len(u)!=2:
        return None
    if not u[0] or len(u[1])!=3 or not u[1].isdigit():
        return None
    return dict(edition=b[0],code=b[1],unit=u[0],unit_code=u[1])


def resource_record(link):
    m=link.get("resource")
    if not m:
        raise ValueError("Dangling RMS link")
    t=m["ty"].split("\t")[0]
    rid=m["id"].split("\t")[0]
    name=m["na"].split("\t")[0]
    u=m["jm"].split("\t")
    if t not in ("R","M","S") or not rid or not name or len(u)!=2 or not u[1].isdigit():
        raise ValueError("Incomplete native resource identity")
    # Keep raw identity and flags. Different observations are never
    # collapsed merely because their displayed names or codes agree.
    return dict(type=t,resource_id=rid,name=name,unit=u[0],unit_code=u[1],
        native_id=m["id"],native_type=m["ty"],nz=link["nz"],np=link["np"],op=link["op"],
        kind="percent" if u[0]=="%" or m["ty"].split("\t")[-1]=="1" else "absolute")


def registry(sources):
    """sources = [(source_kind, observation JSON), ...].
    Original ATH read by this tool is distinct from supplied JSON evidence.
    Full signatures preserve potentially variant-specific RMS fields. A
    conflict is a review requirement, never resolved by majority vote.
    """
    groups=defaultdict(list); excluded=Counter(); seen=set()
    for kind,doc in sources:
        sha=doc["source_sha256"]
        for r in doc["positions"]:
            key=(sha,r["id"])
            if key in seen:
                excluded["DUPLICATE_SOURCE_POSITION"]+=1;continue
            seen.add(key)
            ident=native_identity(r)
            if not ident:
                excluded["NOT_NATIVE_CATALOG"]+=1;continue
            if not r["links"]:
                excluded["NO_RMS"]+=1;continue
            try:
                resources=[resource_record(l) for l in r["links"]]
            except (KeyError,ValueError):
                excluded["INCOMPLETE_RESOURCE_IDENTITY"]+=1;continue
            # Retain exact raw fields but never carry historical prices.
            resources=sorted(resources,key=lambda x:canonical(x))
            sig=digest(resources)
            observation=dict(source_kind=kind,source_sha256=sha,position_id=r["id"],
                description=r["description"],issues=r.get("issues",[]),signature=sig,
                resources=resources)
            groups[digest(ident)].append((ident,observation))
    entries=[]
    for key,rows in sorted(groups.items()):
        ident=rows[0][0]; obs=[v for _,v in rows]
        signatures=sorted({v["signature"] for v in obs})
        entries.append(dict(key=key,identity=ident,signature_count=len(signatures),
            observations=obs,status="CONFLICTING_OBSERVATIONS" if len(signatures)>1 else
                "OBSERVED_REVIEW_REQUIRED",approved=False))
    return dict(schema=1,entries=entries,counts=dict(groups=len(entries),
        observations=sum(len(x["observations"]) for x in entries),
        conflicts=sum(x["signature_count"]>1 for x in entries),excluded=dict(excluded)),
        approved_norm_sets=0,prices_included=False)


def price_plan(observed, prices, day, region):
    """Resolve approved dated rates against native absolute resource identities.
    Exact rate keys follow the existing pricing engine. If the same key refers
    to multiple native identities, mark it ambiguous rather than guess.
    """
    lookup=rates(prices.get("resources",[]),dateval(day),region)
    groups=defaultdict(dict); pct=[]; blocked=[]
    for r in observed["positions"]:
        ident=native_identity(r)
        if not ident:
            blocked.append(dict(position=r["id"],reason="NOT_NATIVE_CATALOG"));continue
        if not r["links"] or any(x!="PERCENT_REQUIRES_EXPLICIT_BASE" for x in r.get("issues",[])):
            blocked.append(dict(position=r["id"],reason="RMS_MISSING_OR_INCONSISTENT"));continue
        for link in r["links"]:
            n=resource_record(link)
            if n["kind"]=="percent":
                pct.append(dict(position=r["id"],basis=ident,resource=n));continue
            k=(n["type"],n["resource_id"],n["unit"])
            identity=(n["native_id"],n["native_type"],n["unit_code"],n["name"])
            item=groups[k].setdefault(identity,dict(resource={a:n[a] for a in
                ("type","resource_id","name","unit","unit_code","native_id","native_type")},
                positions=[]))
            item["positions"].append(dict(id=r["id"],basis=ident,ref=link["ref"]))
    rows=[]
    for k,variants in sorted(groups.items()):
        for identity,item in sorted(variants.items()):
            rate=lookup.get(k)
            if len(variants)!=1:
                status="AMBIGUOUS_NATIVE_RESOURCE"
            elif not rate:
                status="MISSING_PRICE"
            else:
                status="PRICE_READY"
            rows.append(dict(item,status=status,price=str(rate[0]) if status=="PRICE_READY" else None,
                             price_evidence=rate[1] if status=="PRICE_READY" else None))
    counts=dict(Counter(r["status"] for r in rows))
    return dict(schema=1,source_sha256=observed["source_sha256"],date=day,region=region,
        native_file_modified=False,rows=rows,counts=counts,percentage_review=pct,blocked_positions=blocked,
        all_absolute_prices_ready=bool(rows) and not blocked and all(r["status"]=="PRICE_READY" for r in rows),
        status="NATIVE_APPLY_AND_RECALCULATE_REQUIRED")


def write(path,doc):
    with Path(path).open("x",encoding="utf-8") as f:json.dump(doc,f,ensure_ascii=False,indent=2)


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest="cmd",required=True)
    a=sub.add_parser("registry")
    a.add_argument("--ath",type=Path,action="append",default=[])
    a.add_argument("--observations",type=Path,action="append",default=[])
    a.add_argument("--report",type=Path,required=True)
    b=sub.add_parser("price-plan")
    for k in ("ath","prices","report"):
        b.add_argument("--"+k,type=Path,required=True)
    b.add_argument("--date",required=True);b.add_argument("--region",required=True)
    args=p.parse_args()
    if args.cmd=="registry":
        sources=[("RAW_NATIVE_ATH",native_observations(f)) for f in args.ath]
        sources.extend(("SUPPLIED_OBSERVATION_JSON",json.loads(f.read_text(encoding="utf-8-sig"))) for f in args.observations)
        if not sources:raise ValueError("Supply at least one observation source")
        result=registry(sources)
    else:
        result=price_plan(native_observations(args.ath),json.loads(args.prices.read_text(encoding="utf-8-sig")),args.date,args.region)
    write(args.report,result)
    print(json.dumps(result["counts"],ensure_ascii=False))


if __name__=="__main__":
    main()
