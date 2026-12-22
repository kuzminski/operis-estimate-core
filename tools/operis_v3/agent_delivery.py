"""Deliver a full priced trial when possible, otherwise a genuine priced subset.

The entire original catalog handoff and native restore remain available in the
workspace. No missing rate becomes zero; a subset is never the job total.
"""
import argparse
import csv
import json
import re
from collections import Counter
from copy import deepcopy
from decimal import Decimal
from pathlib import Path
from operis_pricing import native_observations, sha, dec
from native_full_pricing import calculate, render
from native_job_resume import resume
from audit_percent_links import read_links, audit as percent_audit

def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))

def write(path,obj):
    with path.open("x",encoding="utf-8") as f:
        json.dump(obj,f,ensure_ascii=False,indent=2,default=str)

def subset(source, ids, output):
    """Project actual native sections onto the selected original position IDs.
    Preserve raw norm and percent-link fields, never infer values from catalog.
    """
    doc=native_observations(source)
    chosen=[p for p in doc["positions"] if p["id"] in ids]
    if not chosen or len(chosen)!=len(ids):
        raise ValueError("Unknown or empty subset")
    refs={l["ref"] for p in chosen for l in p["links"]}
    raw=Path(source).read_bytes().decode("cp1250")
    sections=re.split(r"(?m)^[ \t]*(-?)\[([^\]\r\n]+)\][ \t]*\r?$",raw)
    masters=[]; positions=[]; current=False
    for i in range(1,len(sections)-2,3):
        disabled,name,body=sections[i:i+3]
        if disabled:
            if name=="POZYCJA":current=False
            continue
        if name.startswith("ELEMENT "):current=False
        if name=="POZYCJA":
            fields=dict(l.split("=",1) for l in body.splitlines() if "=" in l)
            current=fields.get("id") in ids
        sec="["+name+"]"+body
        if re.fullmatch(r"RMS ZEST \d+",name) and name.split()[-1] in refs:
            masters.append(sec)
        if current and (name=="POZYCJA" or re.fullmatch(r"RMS \d+",name)):
            positions.append(sec)
    data=("[KOSZTORYS ATHENASOFT]\r\nwf=5\r\n"+"\r\n".join(masters+positions)).encode("cp1250")
    with output.open("xb") as f:f.write(data)
    actual=native_observations(output)["positions"]
    if actual!=chosen:
        raise ValueError("Subset changed original native observations")
    oldlinks=read_links(source); newlinks=read_links(output)
    if newlinks!={k:v for k,v in oldlinks.items() if k in ids}:
        raise ValueError("Subset changed local RMS topology")
    return refs

def validate_render(source,output,report):
    old=native_observations(source)["positions"]; new=native_observations(output)["positions"]
    if len(old)!=len(new):
        raise ValueError("Rendered row count changed")
    for a,b in zip(old,new):
        for k in ("id","description","pd","pd5","unit","quantity"):
            if k=="quantity":
                if dec(a[k])!=dec(b[k]):raise ValueError("Rendered quantity changed")
            elif a[k]!=b[k]:raise ValueError("Rendered identity changed: "+k)
        if len(a["links"])!=len(b["links"]):raise ValueError("Rendered RMS count changed")
        for l,r in zip(a["links"],b["links"]):
            for k in ("ref","nz","np","op","resource"):
                if l[k]!=r[k]:raise ValueError("Rendered RMS field changed: "+k)
            if l["resource"]["ty"]!="M\t1":
                for k in ("il","ij"):
                    if [dec(x) for x in l[k].split("\t")]!=[dec(x) for x in r[k].split("\t")]:
                        raise ValueError("Rendered absolute quantity changed")
    before=read_links(source);after=read_links(output)
    for k in before:
        if [{a:b for a,b in r.items() if a!="value"} for r in before[k]]!=[
            {a:b for a,b in r.items() if a!="value"} for r in after[k]]:
            raise ValueError("Rendered local RMS topology changed")
    raw=output.read_bytes().decode("cp1250")
    wk=re.findall(r"(?m)^wk=([^\r\n]+)",raw)
    if not wk or dec(wk[0])!=report["net"]:
        raise ValueError("Rendered header total mismatch")
    pct=percent_audit(output)
    if pct["issues"] or any(dec(r.get("difference","0"))!=0 for r in pct["rows"]):
        raise ValueError("Rendered percentage amounts not reconciled")
    return dict(ath_sha256=sha(output),positions=len(new),native_ui_acceptance="REQUIRED",
                percent_links=pct["percent_links"],identity_readback="PASS")

def deliver(draft,draft_report,restored,library,scope,profile,out,origin=None):
    out=Path(out)
    if origin is not None and origin.get("ath_sha256")!=sha(restored):
        raise ValueError("Native origin must bind input ATH")
    if scope.get("restored_sha256")!=sha(restored):
        raise ValueError("Scope review must bind restored bytes")
    book, result=resume(draft,draft_report,restored,library,profile["region"],profile["valuation_date"],
                       scope,profile=profile)
    write(out/"resume-book.json",book)
    write(out/"resume-report.json",result)
    _,_,_,calc=calculate(restored,book)
    blocked={str(t["position_id"]) for t in result["tasks"] if "position_id" in t}
    ids={str(r["id"]) for r in calc["rows"] if r["status"]=="PRICED_TRIAL" and str(r["id"]) not in blocked}
    total_positions=result["resulting_positions"]
    full=result["ready_for_priced_trial"] and len(ids)==total_positions
    priced_positions=0; net=None; partial_net=None; output=None
    if full:
        output=out/"PROBA_PRICED_NATIVE_JOB.ath"
        data,rr=render(restored,book,"OPERIS - kosztorys roboczy",with_markup=True)
        with output.open("xb") as f:f.write(data)
        write(out/"readback.json",validate_render(restored,output,rr))
        write(out/"pricing.json",rr)
        priced_positions=len(ids);net=rr["net"]
        state="FULL_PRICED_TRIAL_NATIVE_UI_REQUIRED"
    elif ids:
        # Even with incomplete source scope, usable individual operations can
        # be priced in a separately named subset; never merge its net with
        # missing operations or present it as a complete estimate.
        source=out/"native-priced-subset-source.ath"
        refs=subset(restored,ids,source)
        b=deepcopy(book)
        b["source_sha256"]=sha(source)
        b["resources"]={k:v for k,v in b["resources"].items() if k in refs}
        b["engineering_review"]={k:v for k,v in b["engineering_review"].items() if k in ids}
        output=out/"PROBA_PRICED_SUBSET_NOT_TOTAL.ath"
        data,rr=render(source,b,"OPERIS - WYCENIONA CZESC, NIE CALOSC",with_markup=True)
        with output.open("xb") as f:f.write(data)
        write(out/"readback.json",validate_render(source,output,rr))
        write(out/"pricing.json",rr)
        priced_positions=len(ids);partial_net=rr["net"]
        state="PARTIAL_PRICED_SUBSET_AND_FULL_HANDOFF"
    else:
        state="FULL_HANDOFF_ONLY_NO_QUALIFIED_PRICES"
    # Preserve the full coverage artifact even when the only priced ATH is
    # a subset. Its contents are the independently validated catalog handoff.
    original=out/"PROBA_INCOMPLETE_FULL_HANDOFF.ath"
    with original.open("xb") as f:f.write(Path(draft).read_bytes())
    if sha(original)!=result["source_sha256"]:raise ValueError("Draft copy changed")
    rows={str(r["id"]):r for r in calc["rows"]}
    selection=read(draft_report)["rows"]
    with (out/"exceptions.csv").open("x",encoding="utf-8-sig",newline="") as f:
        w=csv.writer(f,delimiter=";")
        w.writerow(["position_id","source_locator","description","status","issues"])
        for r in selection:
            k=str(r["ath_position"]); row=rows.get(k,{})
            issues=[t.get("task","")+": "+str(t.get("reason","")) for t in result["tasks"] if str(t.get("position_id",""))==k]
            w.writerow([k,r.get("locator",""),r["description"],"PRICED_TRIAL" if k in ids else "REVIEW", " | ".join(issues+row.get("issues",[]))])
        for t in result["tasks"]:
            if "position_id" not in t:
                w.writerow(["",t.get("source_key",t.get("resource_ref","")),"",t["task"],json.dumps(t,ensure_ascii=False)])
    write(out/"delivery.json",dict(state=state,priced_positions=priced_positions,total_positions=total_positions,
        net=net,partial_net=partial_net,priced_ath=output.name if output else None,full_handoff=original.name,
        tasks=result["tasks"],task_counts=result["task_counts"],valuation_date=profile["valuation_date"],
        region=profile["region"],native_origin=origin or {"origin":"ATH_OBSERVATION_NOT_INDEPENDENTLY_QUALIFIED"},
        production_approved=False,native_ui_acceptance="REQUIRED",
        note="Subset amount is not the job total. Full handoff contains every source operation."))
    return read(out/"delivery.json")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("draft","draft-report","restored","library","scope","profile","output-dir"):
        p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--origin",type=Path)
    a=p.parse_args()
    r=deliver(a.draft,a.draft_report,a.restored,read(a.library),read(a.scope),read(a.profile),a.output_dir,read(a.origin) if a.origin else None)
    print(json.dumps({k:r[k] for k in ("state","priced_positions","total_positions","net","partial_net")}))
if __name__=="__main__":main()
