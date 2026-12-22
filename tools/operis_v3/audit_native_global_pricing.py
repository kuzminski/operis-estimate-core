#!/usr/bin/env python3
"""Read-back for the observed Norma STANDARD global-markup, zero-material case.

No tolerance-based acceptance. The observed R+M+S markup mode is not the
default engineering policy R+S. Nonzero materials and other markup modes
require separate calibration; a configured zero Kz is not a tested Kz.
"""
import argparse,json,re,hashlib
from decimal import Decimal as D, ROUND_HALF_UP
from pathlib import Path

def dec(v):
    x=D(v.replace(",","."))
    if not x.is_finite():raise ValueError("Nonfinite amount")
    return x

def money(v):
    return v.quantize(D(".01"),rounding=ROUND_HALF_UP)

def fields(body):
    return dict(l.split("=",1) for l in body.splitlines() if "=" in l)

def four(f,k):
    a=f[k].split("\t")
    if len(a)<4:raise ValueError("Missing summary components")
    return list(map(dec,a[:4]))

def audit(path):
    raw=Path(path).read_bytes()
    s=raw.decode("cp1250")
    if not s.startswith("[KOSZTORYS ATHENASOFT]"):raise ValueError("Unsupported ATH")
    sec=re.split(r"(?m)^[ \t]*(-?)\[([^\]\r\n]+)\][ \t]*\r?$",s)
    header=fields(sec[3]); root=None; positions=[]; current=None
    for i in range(1,len(sec)-2,3):
        disabled,name,body=sec[i:i+3]
        if disabled:
            if name=="POZYCJA":current=None
            continue
        if name.startswith("ELEMENT "):
            raise ValueError("Department-level markup not calibrated")
        if name=="POZYCJA":
            current=dict(p=fields(body),summaries=[])
            positions.append(current)
        elif name=="PODSUMOWANIE":
            if current is None:
                if root is not None:raise ValueError("Duplicate project summary")
                root=body
            else:current["summaries"].append(body)
    if root is None or not positions:raise ValueError("Missing project/position summary")
    rf=fields(root); direct=four(rf,"kb"); final=four(rf,"wc")
    kz=rf["kz"].split("\t")
    if len(kz)!=2 or not kz[1].endswith("%"):raise ValueError("Unsupported Kz row")
    kz_amount,kz_rate=dec(kz[0]),dec(kz[1][:-1])
    overheads={}
    for l in root.splitlines():
        if not l.startswith("do="):continue
        a=l[3:].split("\t")
        if len(a)!=5 or a[1] not in ("Kp","Z") or a[1] in overheads:
            raise ValueError("Unsupported global markup row")
        m=re.fullmatch(r"(\d+(?:[.,]\d+)?)%\((.*)\)",a[3])
        if not m:raise ValueError("Unsupported markup basis")
        overheads[a[1]]=dict(amount=dec(a[0]),rate=dec(m[1]),basis=m[2],base=dec(a[4]))
    if set(overheads)!={"Kp","Z"}:raise ValueError("Missing Kp/Z")
    issues=[]; rows=[]; ids=set(); dsum=[D(0)]*4; wsum=[D(0)]*4
    for r in positions:
        p=r["p"]; ident=p["id"]
        if ident in ids or not ident or len(r["summaries"])!=1:
            raise ValueError("Ambiguous position summary")
        ids.add(ident); body=r["summaries"][0]; f=fields(body)
        kb,wc,kbj,wcj=(four(f,k) for k in ("kb","wc","kbj","wcj"))
        q=dec(p["ob"].split("\t")[0])
        if any(l.startswith(("do=","na=")) for l in body.splitlines()):
            issues.append("POSITION_MARKUP_NOT_CALIBRATED:"+ident)
        if not (q>0 and kb[2]==wc[2]==kbj[2]==wcj[2]==0 and
                kb[0]==sum(kb[1:]) and kbj[0]==sum(kbj[1:]) and
                kb[1:]==wc[1:] and kbj[1:]==wcj[1:] and
                kb[1:]==[money(q*x) for x in kbj[1:]] and
                wcj[0]==money(kbj[0])==dec(p["cj"].split("\t")[0]) and
                wc[0]==money(q*wcj[0])):
            issues.append("POSITION_ROUNDING_NOT_RECONCILED:"+ident)
        if f.get("kz") and dec(f["kz"].split("\t")[0])!=0:
            issues.append("NONZERO_POSITION_KZ:"+ident)
        dsum=[a+b for a,b in zip(dsum,kb)];wsum=[a+b for a,b in zip(wsum,wc)]
        rows.append(dict(id=ident,quantity=str(q),direct=str(kb[0]),rounded_position_total=str(wc[0])))
    if dsum!=direct or final[1:]!=direct[1:] or direct[2]!=0 or kz_amount!=0:
        issues.append("PROJECT_COMPONENTS_NOT_RECONCILED_OR_NONZERO_MATERIALS")
    kp,z=overheads["Kp"],overheads["Z"]
    if kp["basis"]!="R+M+S" or z["basis"]!="R+M+S+Kp(RMS)":
        issues.append("OTHER_MARKUP_BASIS_NOT_CALIBRATED")
    if kp["base"]!=wsum[0] or kp["amount"]!=money(kp["base"]*kp["rate"]/100):
        issues.append("KP_NOT_RECONCILED")
    if z["base"]!=wsum[0]+kp["amount"] or z["amount"]!=money(z["base"]*z["rate"]/100):
        issues.append("Z_NOT_RECONCILED")
    if final[0]!=wsum[0]+kp["amount"]+z["amount"] or dec(header["wk"])!=final[0]:
        issues.append("PROJECT_FINAL_NOT_RECONCILED")
    return dict(source_sha256=hashlib.sha256(raw).hexdigest(),
        direct=str(direct[0]),rounded_position_sum=str(wsum[0]),final=str(final[0]),
        kp={k:str(v) for k,v in kp.items()},z={k:str(v) for k,v in z.items()},
        kz=dict(rate=str(kz_rate),amount=str(kz_amount),nonzero_calibration=False),
        basis_policy="RMS_NOT_RS",rows=rows,issues=issues,
        observed_arithmetic_pass=not issues,production_pricing_approved=False)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--ath",type=Path,required=True)
    p.add_argument("--report",type=Path,required=True)
    a=p.parse_args()
    r=audit(a.ath)
    with a.report.open("x",encoding="utf-8") as f:json.dump(r,f,ensure_ascii=False,indent=2)
    print(json.dumps({k:v for k,v in r.items() if k!="rows"},ensure_ascii=False))

if __name__=="__main__":main()
