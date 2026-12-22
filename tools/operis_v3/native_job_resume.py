#!/usr/bin/env python3
"""Resume an agent catalog job after the single native Norma restore step.

Produces an actionable exception queue and a reusable price book. Never
approves engineering scope, changes catalog markers, or fills missing rates.
"""
import argparse,json,unicodedata
from collections import Counter
from pathlib import Path
from operis_pricing import sha,txt,evidence
from audit_catalog_handoff import audit
from native_price_match import match
from native_full_pricing import calculate,render

def norm(s):
    return " ".join("".join(c for c in unicodedata.normalize("NFKD",s.casefold().replace("ł","l"))
        if not unicodedata.combining(c)).split())

def material_check(row,rules):
    materials=[norm(l["resource"]["na"].split("\t")[0]) for l in row.get("observed_rms",[])
               if l.get("resource",{}).get("ty")=="M\t0"]
    issues=[]
    for rule in rules:
        label=txt(rule["label"])
        yes=rule["all_of"];no=rule.get("none_of",[])
        if not isinstance(yes,list) or not yes or not isinstance(no,list):
            raise ValueError("Material constraint requires explicit terms")
        yes=[norm(txt(x)) for x in yes];no=[norm(txt(x)) for x in no]
        if not any(all(t in m for t in yes) and not any(t in m for t in no) for m in materials):
            issues.append(dict(reason="REQUIRED_MATERIAL_NOT_OBSERVED",label=label,required=yes,forbidden=no))
    return issues

def resume(draft,draft_report,restored,library,region,day,scope,*,profile=None):
    original=json.loads(Path(draft_report).read_text(encoding="utf-8-sig"))
    if original["ath_sha256"]!=sha(draft):raise ValueError("Draft report does not bind supplied ATH")
    hr=audit(draft,restored)
    expected={str(r["ath_position"]):r for r in original["rows"]}
    actual={str(r["position_id"]):r for r in hr["rows"]}
    if len(expected)!=len(original["rows"]) or set(expected)!=set(actual):
        raise ValueError("Draft/source IDs do not reconcile; explicit mapping required")
    if scope.get("draft_sha256")!=hr["draft_sha256"]:
        raise ValueError("Scope review belongs to another draft")
    specs=scope.get("positions",{})
    if set(specs)-set(expected):raise ValueError("Unknown scope review position")
    book,prices=match(restored,library,region,day)
    if profile is not None:
        from agent_price_workflow import validate_profile
        p=validate_profile(profile)
        if p["region"]!=region or p["valuation_date"]!=day:
            raise ValueError("Resume profile region/date mismatch")
        book["policy"]=p["policy"]
    tasks=[]
    if "agent_scope_graph" in original:
        graph=original["agent_scope_graph"]
        source_keys={str(x["page"])+":"+x.get("measurement",{}).get("source_locator",x["locator"])
                     for x in expected.values()}
        if not isinstance(graph,dict) or set(graph)!=source_keys:
            raise ValueError("Agent scope graph does not reconcile to source rows")
        for source,g in graph.items():
            required,covered=g.get("required"),g.get("covered")
            if (not isinstance(required,list) or not required or not isinstance(covered,list)
                or len(set(required))!=len(required) or len(set(covered))!=len(covered)
                or not set(covered)<=set(required)
                or set(g.get("gaps",[]))!=set(required)-set(covered)):
                raise ValueError("Invalid source scope graph")
            if g.get("complete") is not True or g.get("gaps") or g.get("unresolved"):
                tasks.append(dict(task="REVIEW_SOURCE_SCOPE",source_key=source,
                                  gaps=g.get("gaps",[]),unresolved=g.get("unresolved",[])))
            elif set(required)!=set(covered):
                raise ValueError("Incomplete source scope marked complete")
    for ident,row in actual.items():
        src=expected[ident];spec=specs.get(ident,{})
        locator=src.get("measurement",{}).get("source_locator",src["locator"])
        source=dict(position_id=ident,page=src["page"],source_locator=locator)
        if row["status"] not in ("RMS_OBSERVED","RMS_OBSERVED_PERCENT_REVIEW"):
            tasks.append(dict(source,task="REPAIR_CATALOG_OR_RESTORE",reason=row["status"]))
            continue
        issues=material_check(row,spec.get("required_materials",[]))
        for issue in issues:tasks.append(dict(source,task="RESELECT_CATALOG_VARIANT",**issue))
        if not issues:
            try:ev=evidence(spec.get("engineering_evidence"))
            except (TypeError,ValueError):
                tasks.append(dict(source,task="REVIEW_ENGINEERING_SCOPE"))
            else:book["engineering_review"][ident]=ev
    for m in prices["matches"]:
        if m["status"]!="MATCHED":
            tasks.append(dict(task="OBTAIN_PRICE" if m["status"]=="MISSING" else "RESOLVE_PRICE_CONFLICT",
                resource_ref=m["ref"],identity=m["identity"]))
    _,_,_,calc=calculate(restored,book)
    for row in calc["rows"]:
        for issue in row["issues"]:
            tasks.append(dict(task="RESOLVE_CALCULATION_GATE",position_id=row["id"],reason=issue))
    # Passing arithmetic is distinct from engineering coverage and native
    # output qualification. Never create an ATH if any exception remains.
    result=dict(source_sha256=hr["draft_sha256"],restored_sha256=hr["restored_sha256"],
        draft_report_sha256=sha(draft_report),source_rows=original.get("source_rows"),
        resulting_positions=len(expected),native_restoration=hr["counts"],prices=prices["counts"],
        calculations=calc["counts"],partial_net=calc["partial_net"],net=calc["net"] if not tasks else None,
        tasks=tasks,task_counts=dict(Counter(x["task"] for x in tasks)),
        ready_for_priced_trial=not tasks and calc["complete"],production_approved=False)
    return book,result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("draft","draft-report","restored","library","scope","book","report"):
        p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--region",required=True);p.add_argument("--date",required=True)
    p.add_argument("--profile",type=Path)
    a=p.parse_args()
    book,result=resume(a.draft,a.draft_report,a.restored,json.loads(a.library.read_text(encoding="utf-8-sig")),
        a.region,a.date,json.loads(a.scope.read_text(encoding="utf-8-sig")),
        profile=json.loads(a.profile.read_text(encoding="utf-8-sig")) if a.profile else None)
    paths=[a.book,a.report]
    if len(set(x.resolve() for x in paths))!=2 or any(x.exists() for x in paths):raise FileExistsError("Distinct new paths")
    with a.book.open("x",encoding="utf-8") as f:json.dump(book,f,ensure_ascii=False,indent=2)
    try:
        with a.report.open("x",encoding="utf-8") as f:json.dump(result,f,ensure_ascii=False,indent=2,default=str)
    except Exception:a.book.unlink(missing_ok=True);raise
    print(json.dumps({k:result[k] for k in ("task_counts","ready_for_priced_trial","production_approved")}))
if __name__=="__main__":main()
