#!/usr/bin/env python3
"""Independent, evidence-based OPERIS calculation; experimental ATH export.
Never treats a raw catalog BLOB or a historical price as an approved norm/price.
All catalog family identifiers are treated equally. Standard library only.
"""
import argparse, csv, hashlib, json, re
from collections import Counter
from datetime import date
from decimal import Decimal as D, ROUND_HALF_UP, localcontext
from pathlib import Path

MONEY=D("0.01")
def money(x): return x.quantize(MONEY,rounding=ROUND_HALF_UP)
def dec(s):
    if not isinstance(s,str) or not re.fullmatch(r"\d+(?:[.,]\d{1,12})?",s) or len(s)>40:
        raise ValueError(f"Expected nonnegative decimal string, got {s!r}")
    return D(s.replace(",","."))
def txt(s):
    if not isinstance(s,str) or not s.strip() or any(ord(c)<32 for c in s):
        raise ValueError("Missing or unsafe text")
    return s.strip()
def dateval(s): return date.fromisoformat(txt(s))
def require(x,msg):
    if not x: raise ValueError(msg)
def fmt(x): return format(x,"f")
def normcode(s):
    return " ".join(txt(s).casefold().split())
def evidence(e):
    require(isinstance(e,dict),"Evidence object required")
    txt(e.get("source"));txt(e.get("locator"));txt(e.get("license_basis"));txt(e.get("permitted_use"))
    require(e.get("approved") is True,"Evidence not approved")
    return e
def sha(p):
    with Path(p).open("rb") as f: return hashlib.file_digest(f,"sha256").hexdigest()
def load(p): return json.loads(Path(p).read_text(encoding="utf-8-sig"))
def key(r):
    t=txt(r["type"]); require(t in ("R","M","S"),"Unknown RMS type")
    return (t,txt(r["resource_id"]),txt(r["unit"]))
def rates(prices, day, region):
    result={}
    for p in prices:
        k=key(p); evidence(p["evidence"])
        require(p["currency"]=="PLN" and p["convention"]=="PLN_NET_RESOURCE","Incompatible price convention")
        require(p["region"]==region,"Price region differs")
        require(dateval(p["valid_from"])<=day<=dateval(p["valid_until"]),"Price outside effective dates")
        require(k not in result,"Conflicting duplicate resource price")
        result[k]=(dec(p["price"]),p["evidence"])
    return result
def full_rates(prices, day, region):
    result={}
    for p in prices:
        k=(txt(p["rate_id"]),txt(p["unit"]));evidence(p["evidence"])
        require(p["currency"]=="PLN" and p["convention"]=="PLN_NET_FULL_WORK","Not full-work net rate")
        require(p["region"]==region and dateval(p["valid_from"])<=day<=dateval(p["valid_until"]),"Inapplicable full-work rate")
        require(k not in result,"Conflicting full-work rate")
        result[k]=(dec(p["price"]),p["evidence"])
    return result

def calculate(job, prices):
    """Fixed rounding policy: round each RMS line at money precision; Kz on M,
    Kp on R+S, Z on R+S+Kp, allocated per resource line; VAT on job total.
    Percent resources need an explicitly approved noncircular base.
    Full-work rates already include all overheads, never add them again.
    """
    day=dateval(job["date"]);region=txt(job["region"])
    policy=job["policy"]; p={k:dec(policy[k])/100 for k in ("kz","kp","z","vat")}
    rp=rates(prices.get("resources",[]),day,region)
    fp=full_rates(prices.get("full_work",[]),day,region)
    rows=job["rows"];require(isinstance(rows,list) and rows,"Empty job")
    ids=[txt(r["id"]) for r in rows];require(len(ids)==len(set(ids)),"Duplicate position IDs")
    output=[]
    with localcontext() as ctx:
        ctx.prec=80
        for row in rows:
            rid=txt(row["id"]); desc=txt(row["description"]);unit=txt(row["unit"]);q=dec(row["quantity"])
            require(q>0,f"{rid}: quantity must be positive for pricing")
            mode=row["mode"]
            base=dict(id=rid,description=desc,unit=unit,quantity=fmt(q),mode=mode)
            try:
                # Engineering decision is required independently of price evidence.
                evidence(row["scope_evidence"])
                require(row.get("unresolved") is not True,"Engineering scope unresolved")
                if mode=="full_work":
                    k=(txt(row["rate_id"]),unit);require(k in fp,"Full-work price missing")
                    price,ev=fp[k]; v=money(q*price)
                    output.append(dict(base,status="PRICED_FULL_WORK",net=fmt(v),unit_net=fmt(price),
                        resources=[],price_evidence=ev,native_basis=row.get("native_basis")));continue
                require(mode=="rms","Unsupported calculation mode")
                ns=row["norms"];require(isinstance(ns,list) and ns,"RMS norms missing")
                require(row.get("norm_set_complete") is True,"RMS list not declared complete")
                items=[]; sums={k:D(0) for k in "RMS"}
                seen=set()
                for n in ns:
                    k=key(n);require(k not in seen,"Duplicate resource within position; consolidate approved norm")
                    seen.add(k);evidence(n["evidence"]); txt(n["name"]); txt(n["unit_code"])
                    num=dec(n["norm"]);kind=n["kind"]
                    require(kind in ("absolute","percent"),"Unsupported norm kind")
                    if kind=="absolute":
                        require(k in rp,"Missing resource price: "+k[1])
                        rate,ev=rp[k];amt=q*num;cost=money(amt*rate)
                        sums[k[0]]+=cost
                        items.append(dict(n,key=k,amount=amt,price=rate,raw=cost,price_evidence=ev))
                # Explicit bases refer only to absolute resource direct costs before Kz/Kp/Z.
                for n in ns:
                    if n["kind"]!="percent": continue
                    k=key(n);require(k[0]=="M" and n["unit"]=="%","Only approved auxiliary material percentages supported")
                    b=txt(n["percent_base"])
                    require(b in ("R","M","S","RS","RMS"),"Unsupported percentage base")
                    v=money(sum((sums[x] for x in b),D(0))*dec(n["norm"])/100)
                    items.append(dict(n,key=k,amount=None,price=None,raw=v,price_evidence=None))
                tot={k:D(0) for k in ("R","M","S","kz","kp","z","net")}
                for n in items:
                    t=n["type"];c=n["raw"]
                    kz=money(c*p["kz"]) if t=="M" else D(0)
                    kp=money(c*p["kp"]) if t in "RS" else D(0)
                    z=money((c+kp)*p["z"]) if t in "RS" else D(0)
                    net=c+kz+kp+z
                    tot[t]+=c;tot["kz"]+=kz;tot["kp"]+=kp;tot["z"]+=z;tot["net"]+=net
                    n.update(kz=kz,kp=kp,z=z,net=net)
                require(sum((tot[k] for k in ("R","M","S","kz","kp","z")),D(0))==tot["net"],"Arithmetic reconciliation failure")
                output.append(dict(base,status="PRICED_RMS",net=fmt(tot["net"]),unit_net=fmt(tot["net"]/q),
                    breakdown={k:fmt(v) for k,v in tot.items()},resources=items,
                    unit_code=txt(row["unit_code"]),native_basis=row.get("native_basis")))
            except (KeyError,ValueError,TypeError) as exc:
                output.append(dict(base,status="BLOCKED",net=None,reason=str(exc),resources=[]))
        covered=[r for r in output if r["net"] is not None]
        subtotal=sum((D(r["net"]) for r in covered),D(0))
        complete=len(covered)==len(output)
        vat=money(subtotal*p["vat"]) if complete else None
        return dict(date=job["date"],region=region,policy=policy,method="PER_RESOURCE_ROUND_HALF_UP_V1",
            rows=output,counts=dict(Counter(r["status"] for r in output)),
            partial_net=fmt(subtotal),net=fmt(subtotal) if complete else None,
            vat=fmt(vat) if complete else None,gross=fmt(subtotal+vat) if complete else None,
            complete=complete,all_prices_evidenced=complete)

def native_observations(path):
    """Read existing native ATH as observations, not automatically approved norms.
    Preserve every active position and every RMS link, including all families.
    Do not copy prices, checksum, proprietary BLOBs or project header identity.
    """
    path=Path(path);s=path.read_bytes().decode("cp1250")
    require(s.startswith("[KOSZTORYS ATHENASOFT]"),"Unsupported ATH")
    sections=re.split(r"(?m)^[ \t]*(-?)\[([^\]\r\n]+)\][ \t]*\r?$",s)
    masters={};positions=[];current=None
    for i in range(1,len(sections)-2,3):
        disabled,name,body=sections[i:i+3]
        if disabled:
            if name=="POZYCJA":current=None
            continue
        d=dict(l.split("=",1) for l in body.splitlines() if "=" in l)
        if re.fullmatch(r"RMS ZEST \d+",name):
            k=name.split()[-1];require(k not in masters,"Duplicate master")
            masters[k]={k:d.get(k,"") for k in ("ty","na","id","jm")}
        elif name.startswith("ELEMENT "):current=None
        elif name=="POZYCJA":
            current=dict(id=d.get("id",""),description=d.get("na",""),pd=d.get("pd","").split("\t"),
                pd5=d.get("pd5","").split("\t"),unit=d.get("jm","").split("\t"),
                quantity=d.get("ob","").split("\t")[0],links=[],approved=False)
            positions.append(current)
        elif current is not None and re.fullmatch(r"RMS \d+",name):
            current["links"].append(dict(ref=name.split()[-1],
                 **{k:d.get(k,"") for k in ("nz","np","op","il","ij")}))
    for r in positions:
        issues=[];p=r["pd"];u=r["unit"]
        if len(p)!=7 or p[-1]!="1" or not p[0] or not p[2] or p[5]:issues.append("UNRESOLVED_OR_MODIFIED_BASIS")
        if len(u)!=2 or not re.fullmatch(r"\d{3}",u[1]):issues.append("UNKNOWN_UNIT")
        if not r["links"]:issues.append("NO_RMS")
        for l in r["links"]:
            if l["ref"] not in masters:issues.append("DANGLING_RMS");continue
            m=masters[l["ref"]];l["resource"]=m
            if m["jm"].split("\t")[0]=="%" or m["ty"].split("\t")[-1]=="1":
                issues.append("PERCENT_REQUIRES_EXPLICIT_BASE");continue
            try:
                nz=l["nz"].split("\t")
                if len(nz)<3 or dec(nz[0])!=dec(nz[2]) or dec(nz[1])!=0:issues.append("NORM_MODIFIER_REVIEW")
                if dec(r["quantity"])*dec(nz[2])!=dec(l["il"]):issues.append("QUANTITY_NORM_MISMATCH")
            except (ValueError,IndexError):issues.append("NORM_FORMAT_REVIEW")
        r["issues"]=sorted(set(issues));r["status"]="OBSERVED_REVIEW_REQUIRED"
    return dict(source_sha256=sha(path),positions=positions,positions_count=len(positions),
         links_count=sum(len(r["links"]) for r in positions),
         complete_norms_approved=0,prices_included=False)

def ath_price_draft(result,title):
    """Experimental direct/surcharge-free ATH; all absolute detailed rows only.
    No invented NORMA producer, checksum, native catalog identity or percentage.
    Use the complete JSON/CSV for other priced jobs until native qualification.
    """
    require(result["complete"],"Incomplete job: no total ATH")
    require(not any(r.get("native_basis") for r in result["rows"]),
            "Catalog basis must not be erased: use catalog-first ATH and restore RMS in Norma; priced JSON/CSV remains available")
    require(all(dec(result["policy"][k])==0 for k in ("kz","kp","z","vat")),
            "Priced ATH writer presently qualified for direct-only trial; use report for markups")
    require(all(r["status"]=="PRICED_RMS" for r in result["rows"]),"Full-work prices require a different native position contract")
    require(all(n["kind"]=="absolute" for r in result["rows"] for n in r["resources"]),
            "Native percentage encoding not qualified")
    def a(x):return fmt(D(x)).replace(".",",")
    def sum7(total,r,m,s):return "\t".join(map(a,[total,r,m,s,0,0,0]))+"\t"
    resources={}; refs={}; perrow=[]
    for r in result["rows"]:
        links=[]
        for n in r["resources"]:
            code=txt(n["unit_code"]);require(re.fullmatch(r"\d{3}",code),"Unrecognized native unit code")
            k=(n["type"],txt(n["resource_id"]),txt(n["name"]),txt(n["unit"]),code,fmt(n["price"]))
            if k not in refs:
                refs[k]=len(refs)+1;resources[k]=dict(amount=D(0),value=D(0))
            resources[k]["amount"]+=n["amount"];resources[k]["value"]+=n["raw"]
            links.append((refs[k],n))
        perrow.append(links)
    total=D(result["net"]); R=sum((D(r["breakdown"]["R"]) for r in result["rows"]),D(0))
    M=sum((D(r["breakdown"]["M"]) for r in result["rows"]),D(0))
    S=sum((D(r["breakdown"]["S"]) for r in result["rows"]),D(0))
    lines=["[KOSZTORYS ATHENASOFT]","wf=5","pr=OPERIS\t0.4","nan="+txt(title),"wan=PLN","wbn=PLN\tzł","wk="+a(total),"",
           "[PODSUMOWANIE]","wa=","kb="+sum7(total,R,M,S),"wc="+sum7(total,R,M,S),""]
    for k,i in refs.items():
        t,rid,name,unit,uc,price=k; x=resources[k]
        # Independent resource code, not a catalog resource identity claim.
        lines += [f"[RMS ZEST {i}]","ty="+t+"\t0","na="+name+"\t0\t",
           f"id={rid}\t3\t","jm="+unit+"\t"+uc,"ce="+a(price)+"\t\t\t\t\t0\t\t",
           "cw="+a(price)+"\tPLN\t"+a(price),"wa="+a(x["value"]),"il="+a(x["amount"]),""]
    linkid=0
    for i,(r,links) in enumerate(zip(result["rows"],perrow),1):
        q=D(r["quantity"]);u=txt(r["unit_code"]);require(re.fullmatch(r"\d{3}",u),"Unknown native position unit")
        R,M,S=(D(r["breakdown"][k]) for k in "RMS");v=D(r["net"])
        pd="\t"*6+"0";pd5="\tKATSRC_UNDEF\t\t"
        # This writer intentionally emits individual calculations, even when a
        # reviewed catalog association exists in the companion audit report.
        lines += ["[POZYCJA]",f"id={i}","pd="+pd,"pd5="+pd5,
                  "na="+txt(r["description"]),"uw=OPERIS - indywidualna kalkulacja, dowody w raporcie",
                  f"nu={i}","ob="+a(q)+"\t"+a(q)+"\t\t1","jm="+txt(r["unit"])+"\t"+u,
                  "kj="+"\t".join(a(x/q) for x in (R,M,S)),
                  "cj="+a(v/q)+"\t\t"+"\t".join(a(x/q) for x in (R,M,S)),
                  "", "[PODSUMOWANIE]","wa=","kb="+sum7(v,R,M,S),"wc="+sum7(v,R,M,S),"",
                  "[PRZEDMIAR]","wo="+a(q)+"\t1\t"+a(q),""]
        for ref,n in links:
            linkid+=1;norm=dec(n["norm"]);c=n["raw"]
            lines += [f"[RMS {ref}]",f"id={linkid}","nz="+a(norm)+"\t0\t"+a(norm)+"\t",
                      "np=0\t0\t0","wa="+a(c),"wb="+a(c),"il="+a(n["amount"]),"uw=",
                      "kj="+a(c/q),"ij="+a(norm)+"\t"+a(norm),""]
    return ("\r\n".join(lines)+"\r\n").encode("cp1250",errors="strict")

def main():
    p=argparse.ArgumentParser(description=__doc__);s=p.add_subparsers(dest="cmd",required=True)
    a=s.add_parser("observe-ath");a.add_argument("--ath",type=Path,required=True);a.add_argument("--output",type=Path,required=True)
    b=s.add_parser("price");b.add_argument("--job",type=Path,required=True);b.add_argument("--prices",type=Path,required=True)
    b.add_argument("--json",type=Path,required=True);b.add_argument("--csv",type=Path,required=True);b.add_argument("--ath",type=Path)
    b.add_argument("--allow-individual-ath",action="store_true",help="Explicit non-catalog trial only; never strips an existing basis")
    args=p.parse_args()
    if args.cmd=="observe-ath":
        r=native_observations(args.ath)
        with args.output.open("x",encoding="utf-8") as f:json.dump(r,f,ensure_ascii=False,indent=2)
        return
    r=calculate(load(args.job),load(args.prices))
    r["input_hashes"]={"job":sha(args.job),"prices":sha(args.prices)}
    if args.ath:
        require(args.allow_individual_ath,"Independent ATH is opt-in; catalog-first handoff is the default")
        require(args.ath.name.startswith("PROBA_PRICED_") and args.ath.suffix.lower()==".ath","Use PROBA_PRICED_*.ath")
        data=ath_price_draft(r,"OPERIS - PROBA WYCENY")
        r["ath_acceptance"]="REQUIRED"
    paths=[args.json,args.csv]+([args.ath] if args.ath else [])
    require(len({x.resolve() for x in paths})==len(paths) and not any(x.exists() for x in paths),"Outputs must be distinct new files")
    created=[]
    try:
        for path in paths:
            created.append(path)
            if path==args.json:
                with path.open("x",encoding="utf-8") as f:json.dump(r,f,ensure_ascii=False,indent=2,default=str)
            elif path==args.csv:
                with path.open("x",encoding="utf-8-sig",newline="") as f:
                    w=csv.writer(f,delimiter=";");w.writerow(["id","opis","jm","ilość","status","netto","uwagi","podstawa_katalogowa"])
                    for row in r["rows"]:w.writerow([row["id"],row["description"],row["unit"],row["quantity"],row["status"],row["net"],row.get("reason",""),json.dumps(row["native_basis"],ensure_ascii=False) if row.get("native_basis") else ""])
            else:
                with path.open("xb") as f:f.write(data)
    except BaseException:
        for path in created:path.unlink(missing_ok=True)
        raise
    print(json.dumps({k:r[k] for k in ("counts","partial_net","net","vat","gross","complete")},ensure_ascii=False))
if __name__=="__main__":main()
