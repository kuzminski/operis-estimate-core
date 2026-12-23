#!/usr/bin/env python3
"""Read legacy user-supplied DBF price archives, produce private RMS candidates.

No data download, protected-format decoding, current-price claim, or automatic
approval. Match complete native identities; generic ETOs are not exact prices.
Only the explicitly selected folder/variant is read, never merged.
"""
import argparse,hashlib,json,re,struct,unicodedata,zipfile
from collections import defaultdict,Counter
from functools import lru_cache
from decimal import Decimal as D
from pathlib import Path
if __package__:
    from .operis_pricing import native_observations,dec,sha,evidence,dateval,txt
else:
    from operis_pricing import native_observations,dec,sha,evidence,dateval,txt

@lru_cache(maxsize=200000)
def norm(s):
    return " ".join("".join(c for c in unicodedata.normalize("NFKD",s.casefold().replace("ł","l"))
        if not unicodedata.combining(c)).split())

@lru_cache(maxsize=200000)
def tokens(s):
    return {x[:5] if len(x)>5 and x.isalpha() else x for x in re.findall(r"[a-z]+|\d+(?:[.,]\d+)?",norm(s))
            if x not in ("do","od","fi","sr","na","oraz","lub","wg","nr","kat","mm","cm")}

@lru_cache(maxsize=200000)
def diameter(s):
    """Explicit diameter values and ends of slash/dash ranges, not arbitrary numbers."""
    s=norm(s).replace(",",".")
    out=set()
    for m in re.finditer(r"(?:\bdn|\bfi|\bsr\.?(?:\s+zewn(?:etrznej)?\.?)?|\bsrednic\w*(?:\s+nominaln\w*)?(?:\s+przelotu)?|[ø⌀])\s*(\d+(?:\.\d+)?)(?:\s*([/-])\s*(\d+(?:\.\d+)?))?",s):
        out.add(D(m[1]))
        if m[3] and D(m[3])>=10:out.add(D(m[3]))
    if re.match(r"^rur",s):
        for m in re.finditer(r"\b(\d{2,4}(?:\.\d+)?)\s*[x/]\s*\d+(?:\.\d+)?",s):
            out.add(D(m[1]))
    return out

@lru_cache(maxsize=200000)
def diameter_ranges(s):
    s=norm(s).replace(",",".")
    return [(D(a),D(b)) for a,b in re.findall(r"(?:\bfi|\bdn|\bsr\.?)\s*(\d+(?:\.\d+)?)\s*-\s*(\d+(?:\.\d+)?)",s)]

# Product class uses the head noun, not e.g. a valve's incidental gasket.
HEADS=(
    ("gate",r"zasuw\w*"),("valve",r"zawor\w*"),("gasket",r"uszczelk\w*"),
    ("housing",r"obudow\w*"),("box",r"skrzynk\w*"),("bolt",r"srub\w*"),
    ("foil",r"foli\w*"),("pipe",r"rur(?:a|y|e|om|ami|ach)?\b"),
    ("coupler",r"muf\w*"),("sleeve",r"nasuw\w*"),("stub",r"prostki?\b|krocc\w*|krociec"),
    ("fitting",r"ksztaltk\w*"),("elbow",r"kolan\w*"),("tee",r"trojnik\w*"),
    ("reducer",r"redukcj\w*|zwezk\w*"),("adapter",r"tulej\w*"),("connector",r"lacznik\w*|zlacz\w*"),
    ("compactor",r"zageszczark\w*"),("truck",r"samochod\w*"),("crane",r"zuraw\w*"),
    ("straightener",r"prosciark\w*"),("welder",r"zgrzewark\w*"),
    ("generator",r"agregat\w*\s+pradotwor\w*|zespol\w*\s+pradotwor\w*"),
    ("cable",r"kabl\w*|przewod\w*"),("socket",r"gniazd\w*"),("insulation",r"otulin\w*"),
    ("chamber",r"studzien\w*|studni\w*"),
)
# Every concrete refinement inherits the generic fitting constraints.
FITTING_SHAPES=frozenset(("tee","elbow","reducer","coupler","stub","adapter","sleeve"))
FITTING_FAMILY=FITTING_SHAPES|{"fitting"}
NOMINAL_SIZE_CLASSES=FITTING_FAMILY|{"valve","connector","gate","gasket"}

@lru_cache(maxsize=200000)
def head(s):
    s=norm(s)
    for k,p in HEADS:
        if re.match(r"^(?:"+p+")",s):
            if k=="fitting":
                # A generic ETO family can contain a concrete shape after
                # a dash, e.g. "ksztaltki ... - trojnik".
                shapes={name for name,pattern in HEADS if name in FITTING_SHAPES and re.search(r"\b(?:"+pattern+r")",s)}
                if len(shapes)==1:return next(iter(shapes))
            return k
    return None

@lru_cache(maxsize=200000)
def applications(s):
    s=norm(s)
    tags=set()
    for k,pat in (("water",r"\bwodociag\w*|\bdo wody\b|\bwody pitnej\b"),
                  ("gas",r"\bdo gazu\b|\bgazow\w*"),
                  ("roof",r"\bdach\w*|\bodwadniania dachow\b"),
                  ("cable",r"\bdo kabli\b|\boslon\w*"),
                  ("drain",r"\bdrenarsk\w*"),
                  ("sewer",r"\bkanaliz\w*")):
        if re.search(pat,s):tags.add(k)
    return tags

@lru_cache(maxsize=200000)
def threads(s):
    return set(re.findall(r"\bm\s*-?\s*(\d+)\b",norm(s)))

def nominal_diameters(name,kind):
    values=diameter(name)
    if not values and kind in NOMINAL_SIZE_CLASSES:
        # Some native names end in a bare nominal size rather than fi/DN.
        bare=re.search(r"(\d+(?:[.,]\d+)?)\s*mm\s*$",norm(name))
        if bare:return {D(bare[1].replace(",","."))}
    return values

def specification(name,candidate,context=""):
    a,b=head(name),head(candidate)
    if a and a!=b and not (a=="fitting" and b in FITTING_FAMILY):
        return None
    d=nominal_diameters(name,a);cd=nominal_diameters(candidate,b)
    # Range membership or explicit matching diameter; no silent DN/OD conversion.
    if d and cd and d.isdisjoint(cd) and not any(lo<=v<=hi for v in d for lo,hi in diameter_ranges(candidate)):
        return None
    th=threads(name);ct=threads(candidate)
    if a=="bolt" and th and not th<=ct:return None
    n=norm(name);c=norm(candidate)
    # Material-specific constraints for the principal commodity. A generic
    # shape or coincident dimension is not enough (e.g. masonry vs iron fitting).
    if a in FITTING_FAMILY|{"gate","valve","connector"} and "zeliw" in n and "zeliw" not in c:
        return None
    if a=="gasket" and "gumow" in n and "gumow" not in c and "epdm" not in c:
        return None
    if a=="foil" and "alumini" in n and "alumini" not in c:
        return None
    if a in ("housing","box") and "zasuw" in n and "zasuw" not in c:
        return None
    if a in ("connector","valve") and "ocynk" in n and "ocynk" not in c:
        return None
    if a=="straightener" and "rur" in n and "pret" in c and "rur" not in c:return None
    if a=="valve":
        for tag in ("zwrotn","przelotow","kulow","antyskaz"):
            if tag in n and tag not in c:return None
    if a in FITTING_FAMILY|{"connector"}:
        work=norm(name+" "+context)
        if re.search(r"elektroopor|elektromuf",work) and not re.search(r"elektroopor|elektromuf",c):
            return None
        if re.search(r"\b(?:pe|pehd)\b|polietylen",n) and not re.search(r"\b(?:pe|pehd)\b|pe-hd|pe100|polietylen",c):
            return None
        required=applications(work); actual=applications(candidate)
        if actual&{"roof","cable","gas","drain"}-required:return None
    if a=="welder" and "elektroopor" in n and "elektroopor" not in c:return None
    if a=="pipe":
        # Application is supplied by source position or explicit source description.
        required=applications(name+" "+context);actual=applications(candidate)
        if len(required&{"water","sewer","gas"})==1 and actual and not required&actual:return None
        if not required and actual&{"roof","cable","gas","drain"}:return None
        if ("pehd" in n or "polietylen" in n or re.search(r"\bpe\b",n)) and not re.search(r"polietylen|pe-hd|pehd|\bpe\b",c):return None
        if re.search(r"\bp[vc][cv]\b",n) and not re.search(r"\bp[vc][cv](?:-u)?\b",c):return None
    return dict(dimension_unconfirmed=bool(d and not cd),head_match=bool(a and a==b),
                application_match=bool(applications(name+" "+context)&applications(candidate)))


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

def numeric_values(s):
    return {D(v.replace(",",".")) for v in re.findall(r"\d+(?:[.,]\d+)?",s)}

def candidates(master,rows,region,limit=8,context=""):
    kind=master["ty"].split("\t")[0];code=master["id"].split("\t")[0];name=master["na"].split("\t")[0]
    unit=master["jm"].split("\t")[-1]
    if master["ty"]=="M\t1":return dict(status="PERCENT_DERIVED",candidates=[])
    if kind=="R":
        rs=[x for x in rows if x["type"]=="R" and x["unit_code"]==unit and x["region"]==region and x["labor_type"]=="N"]
        return dict(status="OWNER_RATE_OR_BRANCH_REQUIRED",candidates=rs)
    q=tokens(name); ranked=[]
    for x in rows:
        if x["type"]!=kind or x["unit_code"]!=unit:continue
        exact=bool(code) and x["table"] in ("CM","CS") and x["code"]==code
        spec=specification(name,x["name"],context)
        if spec is None:continue
        c=tokens(x["name"])
        shared=q&c
        score=0.7*len(shared)/max(1,len(q))+0.3*len(shared)/max(1,len(q|c))
        score+=0.12*spec["application_match"]+0.08*spec["head_match"]
        if not exact and score<0.24:continue
        same=norm(name)==norm(x["name"])
        # Even exact ETO matches require name/dimension evidence. A lexical
        # hit for a generic code or manufacturer product remains a proposal.
        strong=bool(exact and not code.endswith("99") and spec["head_match"]
            and not spec["dimension_unconfirmed"] and numeric_values(name)<=numeric_values(x["name"])
            and len(shared)>=2 and len(shared)/max(1,len(q))>=0.60)
        quality="EXACT_CODE_NAME_UNIT" if exact and same and not code.endswith("99") else "EXACT_CODE_COMPATIBLE" if strong else "EXACT_CODE_REVIEW" if exact else "SPECIFICATION_REVIEW"
        ranked.append((not exact,not same,-score,x["table"]=="CP",x["locator"],dict(x,score=round(score,6),quality=quality,
            **spec)))
    ordered=[x[-1] for x in sorted(ranked,key=lambda x:x[:-1])]
    exact=[x for x in ordered if x["quality"] in ("EXACT_CODE_NAME_UNIT","EXACT_CODE_COMPATIBLE")]
    code_hits=[x for x in ordered if x["quality"].startswith("EXACT_CODE")]
    status="EXACT_REVIEW" if len(exact)==1 and len(code_hits)==1 else "CANDIDATES_REVIEW" if ordered else "NO_MATCH"
    return dict(status=status,candidates=ordered[:limit])

def report(ath,zip_path,folder,period,region,limit=8):
    rows=archive(zip_path,folder,period)
    obs=native_observations(ath)
    masters={};contexts=defaultdict(list)
    for p in obs["positions"]:
        for l in p["links"]:
            if "resource" not in l:raise ValueError("Dangling RMS")
            if l["ref"] in masters and masters[l["ref"]]!=l["resource"]:raise ValueError("Conflicting RMS")
            masters[l["ref"]]=l["resource"];contexts[l["ref"]].append(p["description"])
    by_type_unit=defaultdict(list)
    for x in rows:by_type_unit[(x["type"],x["unit_code"])].append(x)
    results=[]
    for ref,m in masters.items():
        results.append(dict(ref=ref,identity=m,context=contexts[ref],**candidates(m,by_type_unit[(m["ty"].split("\t")[0],m["jm"].split("\t")[-1])],region,limit,context=" ".join(contexts[ref]))))
    return dict(ath_sha256=obs["source_sha256"],archive_sha256=sha(zip_path),folder=folder,period_suffix=period,
        region=region,source_counts=dict(Counter(x["table"] for x in rows)),matches=results,
        counts=dict(Counter(x["status"] for x in results)),approved_prices=0,
        status="HISTORICAL_CANDIDATES_ONLY_VERIFY_LICENSE_PRICE_CONVENTION_AND_PERIOD")

def resolve(ath,zip_path,folder,period,region,day,policy):
    """Select exact prices or explicitly reviewed candidates; never invent price.
    A historical valuation date and documented source authorization are required.
    CP offers require explicit confirmation of unit, VAT and purchase-cost basis.
    """
    from native_full_pricing import template
    from calendar import monthrange
    from datetime import date
    source=report(ath,zip_path,folder,period,region,limit=30)
    year=2000+int(period[1:]); start=3*(int(period[0])-1)+1; end=start+2
    first=date(year,start,1);last=date(year,end,monthrange(year,end)[1])
    if not first<=dateval(day)<=last:raise ValueError("Valuation date outside source quarter; historical benchmark only")
    if folder!=f"{period[0]}kw{year}":raise ValueError("Use base folder without a when Kz is separate")
    if policy.get("archive_sha256")!=source["archive_sha256"]:raise ValueError("Price permission/source mismatch")
    if policy.get("convention")!="PLN_NET_RESOURCE_WITHOUT_KZ":raise ValueError("Unverified price convention")
    auth=evidence(policy["source_evidence"])
    book=template(ath);book.update(purpose="EVIDENCED_PRICING_TRIAL",region=region,date=day)
    choices=policy.get("choices",{})
    if set(choices)-set(book["resources"]):raise ValueError("Unknown resource selection")
    queue=[]
    for row in source["matches"]:
        ref=row["ref"]
        if row["status"]=="PERCENT_DERIVED":continue
        choice=choices.get(ref,{})
        cand=None;override=None
        if choice.get("defer") is True:
            if set(choice)!={"defer","reason"}:raise ValueError("Defer cannot include price selection")
            txt(choice["reason"])
        elif "owner_price" in choice:
            if row["identity"]["ty"]!="R\t0":raise ValueError("Owner labor override only; other rates require priced evidence")
            override=dec(choice["owner_price"]);ev=evidence(choice["evidence"])
        elif choice:
            selected=[x for x in row["candidates"] if x["locator"]==choice.get("locator")]
            if len(selected)!=1:raise ValueError("Selected price row absent from fresh candidate report: "+ref)
            cand=selected[0]
            evidence(choice["evidence"])
            if cand["table"]=="CP" and choice.get("offer_unit_vat_kz_verified") is not True:
                raise ValueError("Supplier price convention must be confirmed")
        else:
            exact=[x for x in row["candidates"] if x["quality"] in ("EXACT_CODE_NAME_UNIT","EXACT_CODE_COMPATIBLE")] if row["status"]=="EXACT_REVIEW" else []
            if len(exact)==1:cand=exact[0]
        if cand is None and override is None:
            queue.append(dict(ref=ref,identity=row["identity"],status=row["status"],candidates=row["candidates"]))
            continue
        if cand:
            ev=dict(auth,locator=cand["locator"],archive_sha256=source["archive_sha256"],
                    selection_evidence=choice.get("evidence"),published_quarter=period)
            value=cand["price"]
        else:value=str(override)
        book["resources"][ref].update(price=value,evidence=ev,currency="PLN",convention="PLN_NET_RESOURCE",
            region=region,valid_from=first.isoformat(),valid_until=last.isoformat())
    return book,dict(source_sha256=source["ath_sha256"],archive_sha256=source["archive_sha256"],
        matched=len(book["resources"])-len(queue),unresolved=queue,complete=not queue,
        engineering_review_required=True,production_approved=False)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("ath","archive","report"):p.add_argument("--"+k,type=Path,required=True)
    for k in ("folder","period","region"):p.add_argument("--"+k,required=True)
    p.add_argument("--limit",type=int,default=8)
    p.add_argument("--policy",type=Path)
    p.add_argument("--date")
    p.add_argument("--book",type=Path)
    p.add_argument("--library-out",type=Path,help="Reusable resolved exact-identity rates for native_job_resume")
    a=p.parse_args()
    if not 1<=a.limit<=30:raise ValueError("Limit 1..30")
    if a.policy:
        if not a.date or not a.book:raise ValueError("Policy resolution requires --date and --book")
        paths=[a.book,a.report]+([a.library_out] if a.library_out else [])
        if len(set(p.resolve() for p in paths))!=len(paths) or any(p.exists() for p in paths):
            raise FileExistsError("New distinct outputs required")
        book,r=resolve(a.ath,a.archive,a.folder,a.period,a.region,a.date,json.loads(a.policy.read_text(encoding="utf-8-sig")))
        with a.book.open("x",encoding="utf-8") as f:json.dump(book,f,ensure_ascii=False,indent=2)
        created=[a.book]
        try:
            with a.report.open("x",encoding="utf-8") as f:
                created.append(a.report);json.dump(r,f,ensure_ascii=False,indent=2)
            if a.library_out:
                rates={}
                for x in book["resources"].values():
                    if x["price"] is None:continue
                    k=json.dumps(x["identity"],sort_keys=True,ensure_ascii=False)
                    if k in rates and rates[k]!=x:raise ValueError("Conflicting resolved identity")
                    rates[k]=x
                with a.library_out.open("x",encoding="utf-8") as f:
                    created.append(a.library_out);json.dump(dict(resources=list(rates.values())),f,ensure_ascii=False,indent=2)
        except Exception:
            for p in created:p.unlink(missing_ok=True)
            raise
        print(json.dumps({"matched":r["matched"],"unresolved":len(r["unresolved"])}))
    else:
        if a.book or a.date or a.library_out:raise ValueError("Book/date/library require policy")
        r=report(a.ath,a.archive,a.folder,a.period,a.region,a.limit)
        with a.report.open("x",encoding="utf-8") as f:json.dump(r,f,ensure_ascii=False,indent=2)
        print(json.dumps({k:r[k] for k in ("source_counts","counts","status")},ensure_ascii=False))
if __name__=="__main__":main()
