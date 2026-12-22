#!/usr/bin/env python3
"""Experimental priced catalog ATH, restricted to observed neutral absolute RMS.

Fresh OPERIS file, never a modified or counterfeit native Norma file.
No new catalog basis, normative amount, producer checksum or variant answer.
Only actual restored native identities and exact scenario prices are used.
Percent links, modifiers, opaque material references and markups are not
qualified in this proof of concept. Do not extrapolate to production.
"""
import argparse
import hashlib
import json
from collections import defaultdict
from decimal import Decimal as D
from pathlib import Path
from operis_pricing import native_observations, money, dec, txt
from audit_catalog_handoff import basis


def a(v):
    return format(D(v),"f").replace(".",",")


def sum7(r,m,s):
    return "\t".join(a(x) for x in (r+m+s,r,m,s,0,0,0))+"\t"


def render(source,scenario,title):
    doc=native_observations(source)
    if scenario.get("source_sha256")!=doc["source_sha256"] or scenario.get("purpose")!="TECHNICAL_TRIAL_NOT_MARKET_PRICES":
        raise ValueError("Scenario must refer to exact source and explicit technical trial")
    ids=scenario["position_ids"]
    if not isinstance(ids,list) or not ids or len(ids)!=len(set(ids)):
        raise ValueError("Select unique native position IDs")
    byid={r["id"]:r for r in doc["positions"]}
    if len(byid)!=len(doc["positions"]) or any(i not in byid for i in ids):
        raise ValueError("Native source position identity invalid")
    prices=scenario["prices_by_native_ref"]
    selected=[]; masters={}; amounts=defaultdict(D); values=defaultdict(D); total=[D(0)]*3
    for rid in ids:
        r=byid[rid]; b=basis(r); p=r["pd5"]
        if not b or len(p)<3 or p[1]!="KATSRC_KATAL" or p[2]!=b[1] or r["issues"] or not r["links"]:
            raise ValueError("Only restored, issue-free catalog positions qualify")
        q=dec(r["quantity"])
        if q<=0:raise ValueError("Positive quantity required")
        sums=[D(0)]*3;links=[]; seen=set()
        for l in r["links"]:
            ref=l["ref"];m=l["resource"]
            if ref in seen or l["np"]!="0\t0\t0" or l["op"] or m["ty"] not in ("R\t0","M\t0","S\t0"):
                raise ValueError("Duplicate, non-neutral or percent RMS is out of trial scope")
            seen.add(ref)
            nz=l["nz"].split("\t"); ij=l["ij"].split("\t")
            if len(ij)!=2 or any(dec(x)!=dec(nz[2]) for x in ij):
                raise ValueError("Non-neutral native quantity fields")
            unit=m["jm"].split("\t")
            if len(unit)!=2 or unit[0]=="%" or not unit[1].isdigit():
                raise ValueError("Invalid native resource unit")
            if any("\r" in m[k] or "\n" in m[k] for k in ("na","id","jm","ty")):
                raise ValueError("Unsafe native fields")
            rate=dec(prices[ref]); amount=dec(l["il"]); value=money(rate*amount)
            if ref in masters and masters[ref]!=m:raise ValueError("Conflicting native resource identity")
            masters[ref]=m;amounts[ref]+=amount;values[ref]+=value
            sums["RMS".index(m["ty"][0])]+=value
            links.append((l,rate,value))
        total=[x+y for x,y in zip(total,sums)]
        selected.append((r,q,sums,links))
    if set(prices)!=set(masters):raise ValueError("Scenario prices must exactly cover selected native resources")
    lines=["[KOSZTORYS ATHENASOFT]","wf=5","pr=OPERIS\t0.5","nan="+txt(title),
           "wan=PLN","wbn=PLN\tzł","wk="+a(sum(total)),"",
           "[PODSUMOWANIE]","wa=","kb="+sum7(*total),"wc="+sum7(*total),""]
    for ref,m in masters.items():
        rate=dec(prices[ref])
        lines += ["[RMS ZEST "+ref+"]",*["%s=%s"%(k,m[k]) for k in ("ty","na","id","jm")],
                  "ce="+a(rate)+"\t\t\t\t\t0\t\t","cw="+a(rate)+"\tPLN\t"+a(rate),
                  "wa="+a(values[ref]),"il="+a(amounts[ref]),""]
    linkid=0; report=[]
    for i,(r,q,sums,links) in enumerate(selected,1):
        units=[x/q for x in sums]
        lines += ["[POZYCJA]","id="+r["id"],"pd="+"\t".join(r["pd"]),"pd5="+"\t".join(r["pd5"]),
                  "na="+txt(r["description"]),"nu="+str(i),"ob="+a(q)+"\t"+a(q)+"\t\t1",
                  "jm="+"\t".join(r["unit"]),"kj="+"\t".join(a(x) for x in units),
                  "cj="+a(sum(units))+"\t\t"+"\t".join(a(x) for x in units),"",
                  "[PODSUMOWANIE]","wa=","kb="+sum7(*sums),"wc="+sum7(*sums),"",
                  "[PRZEDMIAR]","wo="+a(q)+"\t1\t"+a(q),""]
        for l,rate,value in links:
            linkid+=1
            lines += ["[RMS "+l["ref"]+"]","id="+str(linkid),"nz="+l["nz"],"np="+l["np"],
                      "wa="+a(value),"wb="+a(value),"il="+l["il"],"uw=","kj="+a(value/q),"ij="+l["ij"],""]
        report.append(dict(id=r["id"],basis=basis(r),quantity=str(q),
                           R=str(sums[0]),M=str(sums[1]),S=str(sums[2]),direct=str(sum(sums))))
    data=("\r\n".join(lines)+"\r\n").encode("cp1250")
    return data,dict(source_sha256=doc["source_sha256"],ath_sha256=hashlib.sha256(data).hexdigest(),
                     scenario_prices=prices,positions=report,direct_net=str(sum(total)),
                     purpose=scenario["purpose"],markups_included=False,native_acceptance="REQUIRED")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("source","scenario","output","report"):p.add_argument("--"+k,type=Path,required=True)
    p.add_argument("--title",default="OPERIS - katalogowa proba cenowa")
    args=p.parse_args()
    if args.output.suffix.lower()!=".ath" or not args.output.name.startswith("PROBA_PRICED_NATIVE_"):
        raise ValueError("Use PROBA_PRICED_NATIVE_*.ath")
    if len({args.output.resolve(),args.report.resolve()})!=2 or args.output.exists() or args.report.exists():
        raise FileExistsError("Distinct new output/report required")
    scenario=json.loads(args.scenario.read_text(encoding="utf-8-sig"))
    data,report=render(args.source,scenario,args.title)
    with args.output.open("xb") as f:f.write(data)
    try:
        with args.report.open("x",encoding="utf-8") as f:json.dump(report,f,ensure_ascii=False,indent=2)
    except Exception:
        args.output.unlink(missing_ok=True);raise
    print(json.dumps(report,ensure_ascii=False))


if __name__=="__main__":main()
