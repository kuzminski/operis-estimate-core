#!/usr/bin/env python3
"""Verify the actual ATH monetary summary after native save, not its prose notes.

This checks observed explicit totals/markup labels. It does not infer a rate
from a document title or silently regard a missing markup as applied.
"""
import argparse,json,re
from decimal import Decimal as D
from pathlib import Path
from operis_pricing import money,sha


def value(s):
    v=D(s.replace(",","."))
    if not v.is_finite():raise ValueError("Nonfinite monetary field")
    return v


def summary(path):
    s=Path(path).read_bytes().decode("cp1250")
    if not s.startswith("[KOSZTORYS ATHENASOFT]"):raise ValueError("Unsupported ATH")
    # First project summary must precede all position/element/master sections.
    head=re.split(r"(?m)^\[PODSUMOWANIE\][ \t]*\r?$",s,maxsplit=1)
    if len(head)!=2 or re.search(r"(?m)^\[(POZYCJA|RMS ZEST |ELEMENT )",head[0]):
        raise ValueError("No project-level monetary summary")
    header=dict(line.split("=",1) for line in head[0].splitlines() if "=" in line)
    section=re.split(r"(?m)^\[",head[1],maxsplit=1)[0]
    totals={}; markups={}
    for line in section.splitlines():
        if line.startswith(("kb=","wc=")):
            k,raw=line.split("=",1);fields=raw.split("\t")
            if k in totals or len(fields)<4:raise ValueError("Ambiguous monetary total")
            totals[k]=[value(x) for x in fields[:4]]
        elif line.startswith("na="):
            fields=line[3:].split("\t")
            if len(fields)!=11 or fields[8] not in ("Kp","Kz","Z"):
                raise ValueError("Unrecognized markup row")
            k=fields[8]
            if k in markups:raise ValueError("Duplicate markup")
            m=re.fullmatch(r"(\d+(?:[.,]\d+)?)%\s*\((.*)\)",fields[10])
            if not m:raise ValueError("Unrecognized markup rate/base")
            markups[k]=dict(amount=value(fields[0]),R=value(fields[1]),M=value(fields[2]),S=value(fields[3]),
                            basis_value=value(fields[7]),rate=value(m[1]),basis=m[2])
    if set(totals)!={"kb","wc"} or "wk" not in header:raise ValueError("Missing summary totals")
    return header,totals,markups


def neutral_single_position_rounding(path,direct,net):
    """Recognize only the observed no-markup single-position rounding path.
    Require all position and project totals to reconcile; no blanket tolerance.
    """
    raw=Path(path).read_bytes().decode("cp1250")
    sections=re.split(r"(?m)^[ \t]*(-?)\[([^\]\r\n]+)\][ \t]*\r?$",raw)
    positions=[]; current=None
    for i in range(1,len(sections)-2,3):
        disabled,name,body=sections[i:i+3]
        if disabled:
            if name=="POZYCJA": current=None
            continue
        if name=="POZYCJA":
            current=dict(fields=dict(l.split("=",1) for l in body.splitlines() if "=" in l),summaries=[])
            positions.append(current)
        elif name.startswith("ELEMENT "):
            return None
        elif name=="PODSUMOWANIE" and current is not None:
            current["summaries"].append(body)
    if len(positions)!=1 or len(positions[0]["summaries"])!=1:
        return None
    p=positions[0]
    body=p["summaries"][0]
    if any(l.startswith("na=") for l in body.splitlines()):
        return None
    f=dict(l.split("=",1) for l in body.splitlines() if "=" in l)
    try:
        q=value(p["fields"]["ob"].split("\t")[0])
        def four(key):
            a=f[key].split("\t")
            if len(a)<4: raise ValueError("Missing summary components")
            return [value(x) for x in a[:4]]
        kd,kn,ud,un=(four(k) for k in ("kb","wc","kbj","wcj"))
        cj=value(p["fields"]["cj"].split("\t")[0])
    except (KeyError,ValueError,ArithmeticError):
        return None
    if not (q>0 and kd==direct and kn==net and direct[1:]==net[1:]
        and ud[1:]==un[1:] and ud[0]==sum(ud[1:])
        and direct[0]==sum(direct[1:])
        and direct[1:]==[money(q*x) for x in ud[1:]]
        and un[0]==cj==money(ud[0]) and net[0]==money(q*un[0])):
        return None
    return dict(method="OBSERVED_NEUTRAL_SINGLE_POSITION_UNIT_ROUNDING",
                direct_unit=str(ud[0]),rounded_unit=str(un[0]),quantity=str(q),
                difference=str(net[0]-direct[0]))


def audit(path,policy):
    header,t,markups=summary(path)
    direct=t["kb"];net=t["wc"];issues=[]
    rounding=None
    if not markups and all(value(policy[k])==0 for k in ("kp","kz","z")) and net[0]!=direct[0]:
        rounding=neutral_single_position_rounding(path,direct,net)
    if direct[0]!=sum(direct[1:]) or (net[0]!=sum(net[1:]) and rounding is None):
        issues.append("RMS_SUM_MISMATCH")
    if value(header["wk"])!=net[0]:
        issues.append("HEADER_TOTAL_MISMATCH")
    bases={"Kz":"M","Kp":"R+S","Z":"R+S+Kp(R+S)"}
    expected={"Kz":value(policy["kz"]),"Kp":value(policy["kp"]),"Z":value(policy["z"])}
    for k,rate in expected.items():
        m=markups.get(k)
        if not m:
            if rate:issues.append("MISSING_"+k)
            continue
        if rate!=m["rate"]:issues.append("RATE_MISMATCH_"+k)
        if m["basis"]!=bases[k]:issues.append("BASE_MISMATCH_"+k)
        if m["amount"]!=m["R"]+m["M"]+m["S"]:issues.append("COMPONENT_MISMATCH_"+k)
        # Native rounding may be per component/position; report discrepancy
        # rather than silently overwrite the software total.
        if k=="Kz":
            b=direct[2]
            if m["R"] or m["S"]:issues.append("ALLOCATION_MISMATCH_"+k)
        elif k=="Kp":
            b=direct[1]+direct[3]
            if m["M"]:issues.append("ALLOCATION_MISMATCH_"+k)
        else:
            b=direct[1]+direct[3]+markups.get("Kp",{}).get("amount",D(0))
            if m["M"]:issues.append("ALLOCATION_MISMATCH_"+k)
        if b!=m["basis_value"]:issues.append("BASE_AMOUNT_MISMATCH_"+k)
        difference=m["amount"]-money(m["basis_value"]*m["rate"]/100)
        m["difference_vs_aggregate_rounding"]=difference
    for i,k in enumerate(("R","M","S"),1):
        if direct[i]+sum((m[k] for m in markups.values()),D(0))!=net[i]:
            issues.append("NET_COMPONENT_MISMATCH_"+k)
    if direct[0]+sum((m["amount"] for m in markups.values()),D(0))!=net[0] and rounding is None:
        issues.append("NET_TOTAL_MISMATCH")
    return dict(source_sha256=sha(path),direct_net=str(direct[0]),net=str(net[0]),
        markups={k:{a:str(b) for a,b in m.items()} for k,m in markups.items()},
        expected_policy=policy,rounding_reconciliation=rounding,issues=issues,pass_explicit_summary=not issues,
        scope="EXPLICIT_ATH_SUMMARY_ONLY_NOT_NATIVE_UI_OR_NORM_VALIDATION")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ath",type=Path,required=True)
    p.add_argument("--report",type=Path,required=True)
    for k in ("kz","kp","z"):p.add_argument("--"+k,required=True)
    a=p.parse_args()
    r=audit(a.ath,dict(kz=a.kz,kp=a.kp,z=a.z))
    with a.report.open("x",encoding="utf-8") as f:json.dump(r,f,ensure_ascii=False,indent=2)
    print(json.dumps(r,ensure_ascii=False))


if __name__=="__main__":main()
