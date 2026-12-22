#!/usr/bin/env python3
"""Read legacy user-supplied DBF price archives, produce private RMS candidates.

No data download, protected-format decoding, current-price claim, or automatic
approval. Match complete native identities; generic ETOs are not exact prices.
Only the explicitly selected folder/variant is read, never merged.
"""
import argparse,hashlib,json,re,struct,unicodedata,zipfile
from collections import defaultdict,Counter
from decimal import Decimal as D
from pathlib import Path
from operis_pricing import native_observations,dec,sha

def norm(s):
    return " ".join("".join(c for c in unicodedata.normalize("NFKD",s.casefold().replace("ł","l"))
        if not unicodedata.combining(c)).split())

def tokens(s):
    return {x[:5] if len(x)>5 and x.isalpha() else x for x in re.findall(r"[a-z]+|\d+(?:[.,]\d+)?",norm(s))
            if x not in ("do","od","fi","sr","na","oraz","lub","wg","nr","kat","mm","cm")}

def diameter(s):
    s=norm(s).replace(",",".")
    return set(re.findall(r"(?:\bdn|\bfi|\bsr\.?(?:\s+zewn(?:etrznej)?\.?)?|\bsrednic\w*|[ø⌀])\s*(\d+(?:\.\d+)?)",s))

def dbf(data):
    if len(data)<33:raise ValueError("Truncated DBF")
    count,h,r=struct.unpack_from("<IHH",data,4)
    if h<33 or h>len(data) or r<2 or h+count*r>len(data):raise ValueError("Invalid DBF lengths")
    fields=[];off=1
    for i in range(32,h,32):
        if data[i]==13:break
        if i+32>h:raise ValueError("Truncated field")
        f=data[i:i+32];name=f[:11].split(b"\0")[0].decode("ascii");typ=chr(f[11]);length=f[16]
        if typ not in ("C","N") or not length or name in {x[0] for x in fields}:raise ValueError("Unsupported DBF field")
        fields.append((name,typ,off,length));off+=length
    if off!=r or not fields:raise ValueError("DBF record width mismatch")
    for j in range(count):
        raw=data[h+j*r:h+(j+1)*r]
        if raw[:1]==b"*":continue
        if raw[:1]!=b" ":raise ValueError("Invalid DBF deletion marker")
        yield j+1,{name:raw[o:o+n].decode("cp852").strip() for name,_,o,n in fields}

def archive(path,folder,period):
    if not re.fullmatch(r"[A-Za-z0-9_-]+",folder) or not re.fullmatch(r"[1-4]\d{2}",period):
        raise ValueError("Explicit folder and period suffix e.g. 126 required")
    result=[]
    with zipfile.ZipFile(path) as z:
        names=z.namelist()
        for prefix,kind in (("CM","M"),("CS","S"),("ROB","R"),("CP","M")):
            name=f"{folder}/{prefix}{period}.dbf"
            if names.count(name)!=1:raise ValueError("Missing or repeated table "+name)
            info=z.getinfo(name)
            if info.file_size>100_000_000:raise ValueError("DBF exceeds supported size")
            data=z.read(info)
            for i,row in dbf(data):
                if prefix=="CP":
                    code=row["SYM_GRUPA"]+row["SYM_PROD"]+row["SYM_SZCZ"]
                    unit=row["JM_KOD"];price=row["CENA"];provider=row["PRODUC"]
                elif prefix=="CS":
                    code=row["SYMBOL"];unit="148";price=row["SR"];provider=""
                else:
                    code=row["SYM_ETO"];unit=row["JM"];price=row["SR"];provider=""
                if not price:continue
                try:p=dec(price)
                except ValueError:continue
                if p<=0 or not code or not unit or not row["NAZWA"]:continue
                result.append(dict(table=prefix,locator=f"{name}#record={i}",type=kind,code=code,
                    unit_code=unit,name=row["NAZWA"],price=price,provider=provider,
                    region=row.get("REGION"),labor_type=row.get("TYP"),minimum=row.get("MIN"),maximum=row.get("MAX")))
    return result

def candidates(master,rows,region,limit=8):
    kind=master["ty"].split("\t")[0];code=master["id"].split("\t")[0];name=master["na"].split("\t")[0]
    unit=master["jm"].split("\t")[-1]
    if master["ty"]=="M\t1":return dict(status="PERCENT_DERIVED",candidates=[])
    if kind=="R":
        rs=[x for x in rows if x["type"]=="R" and x["unit_code"]==unit and x["region"]==region and x["labor_type"]=="N"]
        return dict(status="OWNER_RATE_OR_BRANCH_REQUIRED",candidates=rs)
    q=tokens(name);dim=diameter(name); ranked=[]
    for x in rows:
        if x["type"]!=kind or x["unit_code"]!=unit:continue
        exact=x["table"] in ("CM","CS") and x["code"]==code
        c=tokens(x["name"]);d=diameter(x["name"])
        if dim and d and dim.isdisjoint(d):continue
        shared=q&c
        score=0.7*len(shared)/max(1,len(q))+0.3*len(shared)/max(1,len(q|c))
        if not exact and score<0.24:continue
        same=norm(name)==norm(x["name"])
        # Even exact ETO matches require name/dimension evidence. A lexical
        # hit for a generic code or manufacturer product remains a proposal.
        quality="EXACT_CODE_NAME_UNIT" if exact and same else "EXACT_CODE_REVIEW" if exact else "SPECIFICATION_REVIEW"
        ranked.append((not exact,not same,-score,x["table"]=="CP",x["locator"],dict(x,score=round(score,6),quality=quality,
            dimension_unconfirmed=bool(dim and not d))))
    ordered=[x[-1] for x in sorted(ranked,key=lambda x:x[:-1])]
    exact=[x for x in ordered if x["quality"]=="EXACT_CODE_NAME_UNIT"]
    status="EXACT_REVIEW" if len(exact)==1 else "CANDIDATES_REVIEW" if ordered else "NO_MATCH"
    return dict(status=status,candidates=ordered[:limit])

def report(ath,zip_path,folder,period,region,limit=8):
    rows=archive(zip_path,folder,period)
    obs=native_observations(ath)
    masters={}
    for p in obs["positions"]:
        for l in p["links"]:
            if "resource" not in l:raise ValueError("Dangling RMS")
            if l["ref"] in masters and masters[l["ref"]]!=l["resource"]:raise ValueError("Conflicting RMS")
            masters[l["ref"]]=l["resource"]
    results=[]
    for ref,m in masters.items():
        results.append(dict(ref=ref,identity=m,**candidates(m,rows,region,limit)))
    return dict(ath_sha256=obs["source_sha256"],archive_sha256=sha(zip_path),folder=folder,period_suffix=period,
        region=region,source_counts=dict(Counter(x["table"] for x in rows)),matches=results,
        counts=dict(Counter(x["status"] for x in results)),approved_prices=0,
        status="HISTORICAL_CANDIDATES_ONLY_VERIFY_LICENSE_PRICE_CONVENTION_AND_PERIOD")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("ath","archive","report"):p.add_argument("--"+k,type=Path,required=True)
    for k in ("folder","period","region"):p.add_argument("--"+k,required=True)
    p.add_argument("--limit",type=int,default=8)
    a=p.parse_args()
    if not 1<=a.limit<=30:raise ValueError("Limit 1..30")
    r=report(a.ath,a.archive,a.folder,a.period,a.region,a.limit)
    with a.report.open("x",encoding="utf-8") as f:json.dump(r,f,ensure_ascii=False,indent=2)
    print(json.dumps({k:r[k] for k in ("source_counts","counts","status")},ensure_ascii=False))
if __name__=="__main__":main()
