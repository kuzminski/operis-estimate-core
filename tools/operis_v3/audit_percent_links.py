#!/usr/bin/env python3
"""Read native percentage-material linkage without inventing norm or price semantics.

Calibrated on a licensed STANDARD export. The np third field is a reference
to a position-local RMS link ID (not the RMS master number). Only the observed
M/0, neutral-norm pattern is recognized. Values are observations, not approvals.
"""
import argparse,json,re
from collections import Counter
from decimal import Decimal
from pathlib import Path
from operis_pricing import native_observations,dec,money,sha

def read_links(path):
    raw=Path(path).read_bytes().decode("cp1250")
    sections=re.split(r"(?m)^[ \t]*(-?)\[([^\]\r\n]+)\][ \t]*\r?$",raw)
    positions={}; current=None
    for i in range(1,len(sections)-2,3):
        disabled,name,body=sections[i:i+3]
        if disabled:
            if name=="POZYCJA":current=None
            continue
        d=dict(l.split("=",1) for l in body.splitlines() if "=" in l)
        if name.startswith("ELEMENT "):current=None
        elif name=="POZYCJA":
            ident=d.get("id","")
            if not ident or ident in positions:raise ValueError("Invalid position ID")
            current=[];positions[ident]=current
        elif current is not None and re.fullmatch(r"RMS \d+",name):
            current.append(dict(ref=name.split()[-1],id=d.get("id",""),np=d.get("np",""),
                                op=d.get("op",""),value=d.get("wa","")))
    return positions

def audit(path):
    h=sha(path); doc=native_observations(path); raw=read_links(path)
    rows=[]; issues=[]
    for p in doc["positions"]:
        links=raw[p["id"]]
        if len(links)!=len(p["links"]):raise ValueError("Link parser disagreement")
        byid={}
        for l,o in zip(links,p["links"]):
            if l["ref"]!=o["ref"]:raise ValueError("Link order disagreement")
            if not l["id"] or l["id"] in byid:raise ValueError("Missing or repeated RMS link ID")
            byid[l["id"]]=dict(l,observed=o)
        pct={}
        for ident,l in byid.items():
            o=l["observed"]; m=o.get("resource",{})
            is_percent=m.get("jm","").split("\t")[0]=="%" or m.get("ty","")=="M\t1"
            if is_percent:
                if not(m.get("ty")=="M\t1" and m.get("jm","").split("\t")[0]=="%"
                       and l["np"]=="0\t0\t0" and l["op"]=="M\t0"):
                    issues.append(dict(position=p["id"],link=ident,issue="UNSUPPORTED_PERCENT_PATTERN"))
                    continue
                nz=o["nz"].split("\t")
                if len(nz)<3 or dec(nz[0])!=dec(nz[2]) or dec(nz[1])!=0:
                    issues.append(dict(position=p["id"],link=ident,issue="UNSUPPORTED_PERCENT_NORM"));continue
                pct[ident]=dict(position=p["id"],percent_link_id=ident,master_ref=l["ref"],
                                rate=str(dec(nz[2])),observed_value=l["value"],base_members=[])
        for ident,l in byid.items():
            if l["np"] in ("","0\t0\t0"):continue
            match=re.fullmatch(r"1\t0\t([1-9]\d*)",l["np"])
            m=l["observed"].get("resource",{})
            if not match or match[1] not in pct or m.get("ty")!="M\t0":
                issues.append(dict(position=p["id"],link=ident,issue="UNSUPPORTED_OR_DANGLING_PERCENT_REFERENCE"));continue
            pct[match[1]]["base_members"].append(dict(link_id=ident,master_ref=l["ref"],value=l["value"]))
        for ident,r in pct.items():
            if not r["base_members"]:
                issues.append(dict(position=p["id"],link=ident,issue="EMPTY_PERCENT_BASE"))
            if all(x["value"]!="" for x in r["base_members"]) and r["observed_value"]!="":
                base=sum((dec(x["value"]) for x in r["base_members"]),Decimal(0))
                expected=money(base*dec(r["rate"])/100)
                actual=dec(r["observed_value"])
                r.update(observed_base=str(base),expected_from_linked_values=str(expected),
                         difference=str(actual-expected),nonzero_calibration=bool(base))
            rows.append(r)
    if sha(path)!=h:raise ValueError("Source changed during audit")
    return dict(source_sha256=h,percent_positions=len({r["position"] for r in rows}),
                percent_links=len(rows),linked_base_members=sum(len(r["base_members"]) for r in rows),
                rows=rows,issues=issues,topology_complete=not issues and bool(rows),
                nonzero_calibration_rows=sum(r.get("nonzero_calibration",False) for r in rows),
                scope="OBSERVED_TOPOLOGY_ONLY_NOT_APPROVED_PERCENT_CALCULATION")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ath",required=True,type=Path);p.add_argument("--report",required=True,type=Path)
    a=p.parse_args(); r=audit(a.ath)
    with a.report.open("x",encoding="utf-8") as f:json.dump(r,f,ensure_ascii=False,indent=2)
    print(json.dumps({k:v for k,v in r.items() if k!="rows"},ensure_ascii=False))

if __name__=="__main__":main()
