#!/usr/bin/env python3
"""Agent-oriented historical price packet and evidence-bound resolution.

All prices remain resource-specific. Source permission, actual quarter,
owner labor evidence, exact native RMS identity and Kz basis are mandatory.
A packet is a candidate review, never a current quotation or approval.
"""
import argparse
import hashlib
import json
import re
from calendar import monthrange
from datetime import date
from pathlib import Path
from legacy_dbf_prices import report, resolve
from operis_pricing import dec, evidence, dateval, txt


def digest(obj):
    return hashlib.sha256(json.dumps(obj,sort_keys=True,ensure_ascii=False,
                                     separators=(",",":")).encode("utf-8")).hexdigest()


def validate_profile(profile):
    p=dict(profile)
    suffix=txt(p["period_suffix"])
    if not re.fullmatch(r"[1-4]\d{2}",suffix):
        raise ValueError("Explicit source quarter required")
    year=2000+int(suffix[1:]); start=3*(int(suffix[0])-1)+1; end=start+2
    first=date(year,start,1); last=date(year,end,monthrange(year,end)[1])
    if not first<=dateval(p["valuation_date"])<=last:
        raise ValueError("Historical valuation date must be inside source quarter")
    if p["folder"]!=f"{suffix[0]}kw{year}":
        raise ValueError("Use source folder without a when Kz is separate")
    txt(p["region"])
    if p.get("convention")!="PLN_NET_RESOURCE_WITHOUT_KZ":
        raise ValueError("Explicit net resource / separate Kz convention required")
    if dec(p["labor_rate"])<=0:
        raise ValueError("Positive explicit owner labor rate required")
    policy=p["policy"]
    if set(policy)!={"kp","kz","z","base"} or policy["base"]!="RS":
        raise ValueError("Explicit supported markup profile required")
    for k in ("kp","kz","z"):
        dec(policy[k])
    return p


def packet_from_report(source, profile):
    p=validate_profile(profile)
    if (source["folder"],source["period_suffix"],source["region"])!=(p["folder"],p["period_suffix"],p["region"]):
        raise ValueError("Price report does not match profile")
    seen=set(); queue=[]
    for row in source["matches"]:
        ref=txt(row["ref"])
        if ref in seen:
            raise ValueError("Duplicate native RMS reference")
        seen.add(ref)
        status=row["status"]
        if status=="PERCENT_DERIVED":
            task="DERIVE_FROM_NATIVE_PERCENT_BASE"
        elif row["identity"]["ty"]=="R\t0":
            task="USE_OWNER_RATE_AFTER_EVIDENCE"
        elif status=="EXACT_REVIEW":
            task="EXACT_PRICE_AFTER_SOURCE_AUTHORIZATION"
        elif status=="NO_MATCH":
            task="OBTAIN_PRICE_OR_SUPPLIER_QUOTE"
        else:
            task="REVIEW_RESOURCE_SPECIFICATION_AND_SELECT_LOCATOR"
        queue.append(dict(ref=ref,task=task,identity=row["identity"],
                          candidates=row["candidates"],status=status))
    return dict(schema="operis.price-packet.v1",source=source,profile=p,queue=queue,
                prices_approved=0,production_approved=False,
                valuation_state="HISTORICAL_BASELINE_NOT_CURRENT_MARKET_PRICE")


def prepare(ath,archive,profile):
    p=validate_profile(profile)
    return packet_from_report(report(ath,archive,p["folder"],p["period_suffix"],p["region"],limit=30),p)


def compile_policy(packet, authorization, decisions):
    if packet.get("schema")!="operis.price-packet.v1" or decisions.get("packet_sha256")!=digest(packet):
        raise ValueError("Price decisions do not bind this packet")
    p=validate_profile(packet["profile"]);source=packet["source"]
    if authorization["archive_sha256"]!=source["archive_sha256"]:
        raise ValueError("Price authorization belongs to another archive")
    if authorization["convention"]!=p["convention"]:
        raise ValueError("Price convention mismatch")
    auth=evidence(authorization["source_evidence"])
    owner=evidence(authorization["labor_evidence"])
    choices={}
    inputs=decisions["choices"]
    rows={r["ref"]:r for r in source["matches"]}
    if set(inputs)-set(rows):
        raise ValueError("Unknown native resource decision")
    for ref,row in rows.items():
        choice=inputs.get(ref,{})
        if row["status"]=="PERCENT_DERIVED":
            if choice:raise ValueError("Percentage resources derive from native bases")
            continue
        if row["identity"]["ty"]=="R\t0":
            if choice:raise ValueError("Use profile owner labor rate, not individual override")
            choices[ref]=dict(owner_price=p["labor_rate"],evidence=owner)
            continue
        if choice.get("defer") is True:
            if set(choice)!={"defer","reason"}:raise ValueError("Defer cannot include price selection")
            choices[ref]=dict(defer=True,reason=txt(choice["reason"]))
        elif choice:
            hits=[c for c in row["candidates"] if c["locator"]==choice.get("locator")]
            if len(hits)!=1:
                raise ValueError("Unknown/ambiguous price locator for "+ref)
            if hits[0]["table"]=="CP" and choice.get("offer_unit_vat_kz_verified") is not True:
                raise ValueError("Producer offer requires unit, VAT and Kz confirmation")
            choices[ref]=dict(locator=hits[0]["locator"],evidence=evidence(choice["evidence"]))
            if hits[0]["table"]=="CP":
                choices[ref]["offer_unit_vat_kz_verified"]=True
        # Exact-review rows are resolved by the original resolver, only after
        # source authorization. Other missing choices remain unresolved.
    return dict(archive_sha256=source["archive_sha256"],convention=p["convention"],
                source_evidence=auth,choices=choices)


def resolve_packet(ath,archive,packet,authorization,decisions):
    # Rebuild from actual bytes; no stale packet or manually inserted candidates.
    fresh=prepare(ath,archive,packet["profile"])
    if digest(fresh)!=digest(packet):
        raise ValueError("Price packet/source changed")
    policy=compile_policy(fresh,authorization,decisions)
    p=fresh["profile"]
    book,result=resolve(ath,archive,p["folder"],p["period_suffix"],p["region"],
                        p["valuation_date"],policy)
    book["policy"]=p["policy"]
    rates={}
    for entry in book["resources"].values():
        if entry["price"] is None:continue
        k=digest(entry["identity"])
        if k in rates and rates[k]!=entry:
            raise ValueError("Conflicting resolved identity")
        rates[k]=entry
    result.update(packet_sha256=digest(fresh),valuation_state=fresh["valuation_state"],
                  profile=p,production_approved=False)
    return book,dict(resources=list(rates.values())),result


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_outputs(outputs):
    paths=list(outputs)
    if len(set(p.resolve() for p in paths))!=len(paths) or any(p.exists() for p in paths):
        raise FileExistsError("Use distinct new output paths")
    created=[]
    try:
        for path,obj in outputs.items():
            with path.open("x",encoding="utf-8") as f:
                created.append(path)
                json.dump(obj,f,ensure_ascii=False,indent=2)
    except BaseException:
        for path in created:path.unlink(missing_ok=True)
        raise


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="command",required=True)
    p=sub.add_parser("packet")
    for name in ("ath","archive","profile","output"):
        p.add_argument("--"+name,type=Path,required=True)
    p=sub.add_parser("resolve")
    for name in ("ath","archive","packet","authorization","decisions","book","library","report"):
        p.add_argument("--"+name,type=Path,required=True)
    a=parser.parse_args()
    if a.command=="packet":
        obj=prepare(a.ath,a.archive,read(a.profile))
        write_outputs({a.output:obj})
        print(json.dumps(dict(packet_sha256=digest(obj),counts=obj["source"]["counts"])))
    else:
        book,library,result=resolve_packet(a.ath,a.archive,read(a.packet),
                                          read(a.authorization),read(a.decisions))
        if len({a.book.resolve(),a.library.resolve(),a.report.resolve()})!=3:
            raise ValueError("Distinct new output paths required")
        write_outputs({a.book:book,a.library:library,a.report:result})
        print(json.dumps(dict(matched=result["matched"],unresolved=len(result["unresolved"]),
                              complete=result["complete"],production_approved=False)))


if __name__=="__main__":
    main()
