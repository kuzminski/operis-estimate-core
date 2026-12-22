#!/usr/bin/env python3
"""Catalog-preserving multi-position pricing trial from immutable restored ATH.

Absolute amounts and local percentage topology come from the restored file.
Percent monetary calculation and RS markup encoding are experimental. Missing
rates block the ATH, never become implicit zeroes. The report is not approval.
"""
import argparse,json,re,hashlib
from collections import defaultdict,Counter
from decimal import Decimal as D, localcontext, ROUND_HALF_UP
from pathlib import Path
from operis_pricing import native_observations,dec,money,txt,evidence,sha,dateval
from audit_catalog_handoff import basis
from audit_percent_links import read_links

def a(v): return format(D(v),"f").replace(".",",")
def unit_money(v): return v.quantize(D(".000001"),rounding=ROUND_HALF_UP)
def total(xs): return sum(xs,D(0))
def identity(m): return {k:m[k] for k in ("ty","na","id","jm")}
def is_percent(m): return m["ty"]=="M\t1" and m["jm"].split("\t")[0]=="%"
def sum7(xs): return "\t".join(a(x) for x in [total(xs),*xs,0,0,0])+"\t"

def inventory(path):
    doc=native_observations(path); local=read_links(path)
    masters={}; seen=set()
    for p in doc["positions"]:
        if p["id"] in seen or not p["id"]:raise ValueError("Duplicate position ID")
        seen.add(p["id"])
        for l in p["links"]:
            if "resource" not in l:raise ValueError("Dangling RMS")
            m=identity(l["resource"]); ref=l["ref"]
            if ref in masters and masters[ref]!=m:raise ValueError("Conflicting master")
            masters[ref]=m
    if doc["source_sha256"]!=sha(path):raise ValueError("Source changed")
    return doc,local,masters

def template(path):
    doc,_,masters=inventory(path)
    return dict(source_sha256=doc["source_sha256"],purpose="TECHNICAL_TRIAL_NOT_MARKET_PRICES",
        date=None,region=None,policy=dict(kp="65",kz="10",z="12",base="RS"),
        resources={ref:dict(identity=m,price=None,evidence=None) for ref,m in masters.items() if not is_percent(m)},
        engineering_review={p["id"]:None for p in doc["positions"]})

def calculate(path,book,*,scenario=False):
    doc,local,masters=inventory(path)
    if book.get("source_sha256")!=doc["source_sha256"]:raise ValueError("Price book/source mismatch")
    purpose=book.get("purpose")
    if purpose not in ("TECHNICAL_TRIAL_NOT_MARKET_PRICES","EVIDENCED_PRICING_TRIAL"):raise ValueError("Explicit trial purpose required")
    if scenario and purpose!="EVIDENCED_PRICING_TRIAL":raise ValueError("Scenario requires evidenced prices")
    policy=book["policy"]
    if policy["base"]!="RS":raise ValueError("Only explicit RS markup policy supported")
    kp,kz,z=(dec(policy[k])/100 for k in ("kp","kz","z"))
    required={r:m for r,m in masters.items() if not is_percent(m)}
    entries=book["resources"]
    if set(entries)-set(required):raise ValueError("Unknown or percentage rate reference")
    prices={}; missing=[]; price_evidence={}
    for ref,m in required.items():
        e=entries.get(ref)
        if e is None:missing.append(ref);continue
        if e.get("identity")!=m:raise ValueError("Price identity mismatch: "+ref)
        if e.get("price") is None:missing.append(ref);continue
        if purpose=="EVIDENCED_PRICING_TRIAL":
            ev=evidence(e["evidence"])
            if e.get("currency")!="PLN" or e.get("convention")!="PLN_NET_RESOURCE" or e.get("region")!=txt(book["region"]) or not dateval(e["valid_from"])<=dateval(book["date"])<=dateval(e["valid_until"]):
                raise ValueError("Price convention/region/date mismatch: "+ref)
            price_evidence[ref]=ev
        prices[ref]=dec(e["price"])
    reviews=book.get("engineering_review",{})
    if set(reviews)-{p["id"] for p in doc["positions"]}:raise ValueError("Unknown engineering review ID")
    rows=[]; sums=[D(0)]*3; kt=[D(0)]*3; pt=[D(0)]*3; zt=[D(0)]*3
    for p in doc["positions"]:
        rid=p["id"]; q=dec(p["quantity"])
        row=dict(id=rid,description=p["description"],basis=basis(p),quantity=str(q),unit=p["unit"],issues=[],links=[])
        issues=row["issues"]; rawlinks=local[rid]
        if scenario:
            if q<=0 or not p["links"]:issues.append("SCENARIO_RMS_MISSING")
        elif q<=0 or not basis(p) or len(p["pd5"])<3 or p["pd5"][1]!="KATSRC_KATAL" or p["pd5"][2]!=basis(p)[1] or not p["links"]:
            issues.append("NATIVE_CATALOG_NOT_RESTORED")
        ignored={"PERCENT_REQUIRES_EXPLICIT_BASE"}
        if scenario:ignored.add("UNRESOLVED_OR_MODIFIED_BASIS")
        issues.extend(x for x in p["issues"] if x not in ignored)
        if len(rawlinks)!=len(p["links"]):raise ValueError("Link parser disagreement")
        ids=set(); percent={}; links=[]
        for raw,l in zip(rawlinks,p["links"]):
            if raw["ref"]!=l["ref"] or not raw["id"] or raw["id"] in ids:raise ValueError("Invalid local link identity")
            ids.add(raw["id"]); m=masters[l["ref"]]; ref=l["ref"]
            item=dict(id=raw["id"],ref=ref,nz=l["nz"],np=l["np"],op=l["op"],il=l["il"],ij=l["ij"],type=m["ty"][0])
            nz=l["nz"].split("\t"); ij=l["ij"].split("\t")
            if len(nz)<3 or dec(nz[0])!=dec(nz[2]) or dec(nz[1])!=0:issues.append("UNSUPPORTED_NORM:"+item["id"])
            norm=dec(nz[2]); item["norm"]=norm
            if is_percent(m):
                if l["np"]!="0\t0\t0" or l["op"]!="M\t0" or ij!=["0","0"] or dec(l["il"])!=0:
                    issues.append("UNSUPPORTED_PERCENT_PATTERN:"+item["id"])
                percent[item["id"]]=item;item["base_members"]=[];item["kind"]="percent"
            else:
                item["kind"]="absolute"
                if m["ty"] not in ("R\t0","M\t0","S\t0") or l["op"] or len(ij)!=2 or any(dec(x)!=norm for x in ij) or dec(l["il"])!=q*norm:
                    issues.append("UNSUPPORTED_ABSOLUTE_PATTERN:"+item["id"])
                if ref not in prices:issues.append("MISSING_PRICE:"+ref)
                else:
                    item["rate"]=prices[ref];item["value"]=money(dec(l["il"])*prices[ref])
            links.append(item)
        for l in links:
            if l["np"]=="0\t0\t0":continue
            match=re.fullmatch(r"1\t0\t([1-9]\d*)",l["np"])
            if not match or match[1] not in percent or l["type"]!="M" or l["kind"]!="absolute":
                issues.append("UNSUPPORTED_PERCENT_REFERENCE:"+l["id"]);continue
            percent[match[1]]["base_members"].append(l)
        for item in percent.values():
            members=item["base_members"]
            if not members:issues.append("EMPTY_PERCENT_BASE:"+item["id"])
            if members and all("value" in x for x in members):
                item["base_value"]=total(x["value"] for x in members)
                item["value"]=money(item["base_value"]*item["norm"]/100)
            item["base_members"]=[x["id"] for x in members]
        row["links"]=links
        row["engineering_review"]=reviews.get(rid)
        row["engineering_warnings"]=[]
        if scenario:
            review=reviews.get(rid)
            if not isinstance(review,dict) or review.get("scope_complete") is not True or not isinstance(review.get("reason"),str) or not review["reason"].strip():
                issues.append("SCENARIO_SCOPE_INCOMPLETE")
        elif purpose=="EVIDENCED_PRICING_TRIAL":
            try:evidence(reviews.get(rid))
            except (ValueError,TypeError):issues.append("ENGINEERING_REVIEW_REQUIRED")
        # A specific functional conflict is detectable even when the BOQ text
        # was copied verbatim into a wrong catalogue column.
        if "zwrotn" in p["description"].casefold() and any("przelotow" in masters[l["ref"]]["na"].casefold() for l in links):
            # Keep the known wrong basis visible in a format-only experiment,
            # never in evidenced pricing. Explicit acknowledgement required.
            if purpose=="TECHNICAL_TRIAL_NOT_MARKET_PRICES" and isinstance(reviews.get(rid),dict) and reviews[rid].get("acknowledge_conflict_for_format_trial") is True:
                row["engineering_warnings"].append("VALVE_FUNCTION_CONFLICT")
            else:
                issues.append("VALVE_FUNCTION_CONFLICT")
        if issues:row["status"]="BLOCKED";rows.append(row);continue
        for l in links:
            v=l["value"]; t=l["type"]
            l["kz"]=money(v*kz) if t=="M" else D(0)
            l["kp"]=money(v*kp) if t in "RS" else D(0)
            l["z"]=money((v+l["kp"])*z) if t in "RS" else D(0)
        direct=[total(l["value"] for l in links if l["type"]==k) for k in "RMS"]
        Kz,Kp,Z=([total(l[field] for l in links if l["type"]==k) for k in "RMS"] for field in ("kz","kp","z"))
        net=[total(x) for x in zip(direct,Kz,Kp,Z)]
        row.update(status="PRICED_TRIAL",direct=direct,kz=Kz,kp=Kp,z=Z,net=net)
        sums=[x+y for x,y in zip(sums,direct)]
        kt=[x+y for x,y in zip(kt,Kz)];pt=[x+y for x,y in zip(pt,Kp)];zt=[x+y for x,y in zip(zt,Z)]
        rows.append(row)
    report=dict(source_sha256=doc["source_sha256"],purpose=purpose,policy=policy,
        rows=rows,counts=dict(Counter(r["status"] for r in rows)),missing_price_refs=missing,
        price_evidence=price_evidence,direct=sums,kz=kt,kp=pt,z=zt,
        partial_net=total(sums+kt+pt+zt),net=None,complete=bool(rows) and all(r["status"]=="PRICED_TRIAL" for r in rows),
        engineering_warnings=sum(bool(r["engineering_warnings"]) for r in rows),rounding_policy="PER_LINK_HALF_UP",
        percent_monetary_calibration="REQUIRED",native_markup_calibration="REQUIRED",production_approved=False)
    if scenario:
        report["valuation_mode"]="SCENARIO_NOT_NATIVE_CATALOG_RESTORE"
        report["scenario_net"]=report["partial_net"] if report["complete"] else None
    elif report["complete"]:report["net"]=report["partial_net"]
    return doc,masters,prices,report

def summary(d,kz,kp,z,policy,with_markup,unit=False):
    key="j" if unit else ""
    lines=["kb"+key+"="+sum7(d)]
    n=d
    if with_markup:
        if total(kz)!=0:
            lines+=["kz"+key+"="+a(total(kz))+"\t"+policy["kz"]+"%"]
        for name,label,v,base,formula in (
            ("Kp","Koszty pośrednie",kp,d[0]+d[2],"R+S"),
            ("Z","Zysk",z,d[0]+d[2]+total(kp),"R+S+Kp(R+S)")):
            lines+=["na"+key+"="+sum7(v)+a(base)+"\t"+name+"\t"+label+"\t"+policy[name.lower()]+"% ("+formula+")"]
        n=[total(t) for t in zip(d,kz,kp,z)]
    lines+=["wc"+key+"="+sum7(n)]
    return lines

def markup_defs(p):
    # Observed RS NARZUTY NEX 2 shape; Kz configuration observed separately.
    # This combination still requires native nonzero-material acceptance.
    lines=["[NARZUTY NORMA 2]","na=Koszty zakupu\tKz","wa="+p["kz"]+"\t1\t0\t","op=1\t1","nm=3","",
        "[NARZUTY NEX 1]","na=Koszt zakupu\tKz","kz="+p["kz"]+"\t\t1",""]
    if dec(p["kz"])>0:
        # Owner native save: group declaration AND per-master kz5 are required.
        lines+=["[NARZUTY NORMA 2]","na=Koszty zakupu\tKz","wa="+p["kz"]+"\t1\t0\t","op=1\t1","nm=3","",
                "[NARZUTY NEX 1]","na=Koszt zakupu\tKz","kz="+p["kz"]+"\tgrupa1\t1",""]
    for k,label,b in (("Kp","Koszty pośrednie",""),("Z","Zysk","+Kp")):
        rate=p[k.lower()]
        lines+=["[NARZUTY NORMA 2]","na="+label+"\t"+k,"wa="+rate+"\t1\t0\t","op=1\t0","nr=1","ns=1","",
            "[NARZUTY NEX 2]","na="+label+"\t"+k,"wa="+rate+"\t1\t1\t0","nr=1\tR"+b+"\t1\t"+rate+"\t0","ns=1\tS"+b+"\t1\t"+rate+"\t0",""]
    return lines

def kz_group_record(rate,quantity,percent=False):
    """Single all-material group, calibrated on owner STANDARD save.
    Do not generalize opaque fields to other group types.
    """
    q=a(quantity)
    tail=a(quantity*dec(rate)/100) if percent else q
    return "\t".join(("0","4",rate,"","0","1","1",q,"0","2","grupa1","1",tail,""))


def render(path,book,title,*,with_markup=False):
    with localcontext() as ctx:
        ctx.prec=60
        doc,masters,prices,r=calculate(path,book)
        if not r["complete"]:raise ValueError("Incomplete/blocked estimate; inspect report, never substitute zero rates")
        p=r["policy"]; d,kz,kp,z=(r[k] for k in ("direct","kz","kp","z"))
        amount=defaultdict(D); values=defaultdict(D)
        grouped=with_markup and dec(p["kz"])>0
        for row in r["rows"]:
            lookup={l["id"]:l for l in row["links"]}
            for l in row["links"]:
                qty=dec(l["il"])
                if grouped and l["kind"]=="percent":
                    # Observed native percentage amounts are monetary base
                    # equivalents, not physical quantities or catalogue norms.
                    qty=total(dec(lookup[i]["il"])*lookup[i]["rate"] for i in l["base_members"])*l["norm"]/100
                    l["native_percent_amount"]=qty
                amount[l["ref"]]+=qty;values[l["ref"]]+=l["value"]
        lines=["[KOSZTORYS ATHENASOFT]","wf=5","pr=OPERIS\t0.6","nan="+txt(title),
            "wan=PLN","wbn=PLN\tzł","wk="+a(r["net"] if with_markup else total(d))]
        if with_markup:lines+=["na=Koszty zakupu\tKoszty pośrednie\tZysk","wn="+"\t".join(a(total(x)) for x in (kz,kp,z))]
        lines+=["","[PODSUMOWANIE]","wa=",*summary(d,kz,kp,z,p,with_markup),""]
        if with_markup:lines+=markup_defs(p)
        for ref,m in masters.items():
            rate=prices.get(ref,D(0))
            ce=D(1) if grouped and is_percent(m) else rate
            lines+=["[RMS ZEST "+ref+"]",*[k+"="+m[k] for k in ("ty","na","id","jm")],
                "ce="+a(ce)+"\t\t\t\t\t0\t\t","cw="+a(rate)+("\t\t" if is_percent(m) else "\tPLN\t")+a(rate),
                "wa="+a(values[ref]),"il="+a(amount[ref])]
            if grouped and m["ty"] in ("M\t0","M\t1"):
                lines+=["kz5="+kz_group_record(p["kz"],amount[ref],is_percent(m))]
            lines+=[""]
        for i,(orig,row) in enumerate(zip(doc["positions"],r["rows"]),1):
            q=dec(row["quantity"]); d,kz,kp,z=(row[k] for k in ("direct","kz","kp","z"))
            un=[[unit_money(x/q) for x in v] for v in (d,kz,kp,z)]
            nets=[total(t) for t in zip(*un)] if with_markup else un[0]
            lines+=["[POZYCJA]","id="+orig["id"],"pd="+"\t".join(orig["pd"]),"pd5="+"\t".join(orig["pd5"]),
                "na="+txt(orig["description"]),"nu="+str(i),"ob="+a(q)+"\t"+a(q)+"\t\t1","jm="+"\t".join(orig["unit"]),
                "kj="+"\t".join(a(x) for x in un[0]),"cj="+a(total(nets))+"\t\t"+"\t".join(a(x) for x in nets)]
            if with_markup:lines+=["wn="+"\t".join(a(total(v)) for v in (kz,kp,z)),"wcn=1\t1\t1\t1\t1\t1\t1\t1"]
            lines+=["","[PODSUMOWANIE]","wa=",*summary(d,kz,kp,z,p,with_markup),"pr=2",
                *summary(*un,p,with_markup,unit=True),"","[PRZEDMIAR]","wo="+a(q)+"\t1\t"+a(q),""]
            # Preserve local link IDs; np refers to them, not master IDs.
            # For grouped Kz, reproduce the observed monetary-equivalent
            # percent quantities; no original unit norm or linkage changes.
            for l in row["links"]:
                lines+=["[RMS "+l["ref"]+"]","id="+l["id"],"nz="+l["nz"],"np="+l["np"]]
                if l["op"]:lines+=["op="+l["op"]]
                il=l["il"]; ij=l["ij"]
                if "native_percent_amount" in l:
                    v=l["native_percent_amount"];il=a(v);ij=a(v/q)+"\t"+a(v)
                lines+=["wa="+a(l["value"]),"wb="+a(l["value"]+l["kz"]+l["kp"]+l["z"] if with_markup else l["value"]),"il="+il,"uw=","kj="+a(unit_money(l["value"]/q)),"ij="+ij,""]
        data=("\r\n".join(lines)+"\r\n").encode("cp1250")
        r.update(ath_sha256=hashlib.sha256(data).hexdigest(),markups_included=with_markup,kz_group="grupa1" if grouped else None,native_acceptance="REQUIRED")
        return data,r

def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest="cmd",required=True)
    t=sub.add_parser("template");t.add_argument("--source",type=Path,required=True);t.add_argument("--report",type=Path,required=True)
    b=sub.add_parser("price")
    for k in ("source","book","report"):b.add_argument("--"+k,type=Path,required=True)
    b.add_argument("--ath",type=Path);b.add_argument("--experimental-markups",action="store_true")
    b.add_argument("--title",default="OPERIS - PROBA katalogowa")
    a0=p.parse_args()
    if a0.cmd=="template":r=template(a0.source);data=None
    else:
        book=json.loads(a0.book.read_text(encoding="utf-8-sig"))
        _,_,_,r=calculate(a0.source,book);data=None
        if a0.ath and r["complete"]:
            if not a0.ath.name.startswith("PROBA_PRICED_NATIVE_") or a0.ath.suffix.lower()!=".ath":raise ValueError("Use trial filename")
            data,r=render(a0.source,book,a0.title,with_markup=a0.experimental_markups)
    paths=[a0.report]+([a0.ath] if data is not None else [])
    if len(set(x.resolve() for x in paths))!=len(paths) or any(x.exists() for x in paths):raise FileExistsError("Distinct new paths required")
    with a0.report.open("x",encoding="utf-8") as f:json.dump(r,f,ensure_ascii=False,indent=2,default=str)
    if data is not None:
        try:
            with a0.ath.open("xb") as f:f.write(data)
        except Exception:a0.report.unlink(missing_ok=True);raise
    if a0.cmd=="price":print(json.dumps({k:r[k] for k in ("counts","missing_price_refs","net","complete")},default=str))

if __name__=="__main__":main()
