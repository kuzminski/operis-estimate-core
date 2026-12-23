"""Agent-operated BOQ to price-free mixed ATH draft. Strict v2 export is unchanged."""
import argparse
import hashlib
import json
import re
from contextlib import closing
from decimal import Decimal, InvalidOperation
from pathlib import Path
from estimate import agent_core as core
from estimate import agent_catalog_rank as ranking
from estimate.agent_catalog_enrichment import FLAG_ORDER, SOURCE_BASIS_MASK

SCHEMA = 1
MAX_PAGES = 100
MAX_BYTES = 20 * 1024 * 1024
MAX_ROWS = 50000
MAX_TEXT = 2000


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path, obj):
    with Path(path).open("xb") as f:
        f.write(core.canonical(obj))


def flat(value):
    if not isinstance(value, str):
        raise ValueError("Text field expected")
    return " ".join(value.split())


def clean_field(value):
    return core.field(flat(value))


def qty(value):
    if not isinstance(value, str):
        raise ValueError("Quantity must be a verbatim decimal string")
    s = value.strip().replace("\u00a0"," ").replace("\u202f"," ").replace("−","-")
    if " " in s and not re.fullmatch(r"[+-]?\d{1,3}(?: \d{3})+(?:[.,]\d{1,12})?",s):
        raise ValueError("Invalid grouping of quantity digits")
    s = s.replace(" ","")
    if not re.fullmatch(r"[+-]?\d+(?:[.,]\d{1,12})?", s) or len(s)>40:
        raise ValueError("Ambiguous/unsupported quantity; transcribe final measured amount")
    try:
        n = Decimal(s.replace(",","."))
    except InvalidOperation as exc:
        raise ValueError("Invalid quantity") from exc
    if not n.is_finite() or n<0:
        raise ValueError("Negative/invalid quantity requires manual resolution")
    return format(n,"f")


def pdf_info(path, include_text=False):
    from pypdf import PdfReader
    from estimate.parsers import _active_pdf
    path = Path(path)
    if path.suffix.lower()!=".pdf" or path.stat().st_size>MAX_BYTES:
        raise ValueError("Expected bounded PDF")
    h=core.digest(path)
    reader=PdfReader(str(path),strict=True)
    if reader.is_encrypted or len(reader.pages)>MAX_PAGES or _active_pdf(reader):
        raise ValueError("Encrypted, active or oversized PDF")
    pages=[]
    for i,page in enumerate(reader.pages,1):
        p={"page":i}
        if include_text:
            raw=page.extract_text() or ""
            if len(raw)>100000:
                raise ValueError("Page text exceeds inspection bound")
            layout=page.extract_text(extraction_mode="layout") or ""
            if len(layout)>150000:
                raise ValueError("Page layout text exceeds inspection bound")
            p.update(text=raw,layout_text=layout,text_present=bool(raw.strip()))
        pages.append(p)
    if core.digest(path)!=h:
        raise ValueError("PDF changed during inspection")
    return dict(pdf_sha256=h,pages=pages)


def inspect_pdf(path):
    info=pdf_info(path,True)
    from estimate.parsers import parse_file, ParseError
    try:
        info["parser_hints"]=parse_file(str(path),Path(path).name,info["pdf_sha256"])
    except ParseError as exc:
        info["parser_error"]=str(exc)
    if core.digest(path)!=info["pdf_sha256"]:
        raise ValueError("PDF changed during inspection")
    return info


def transcribe(ledger, info):
    """Page ledger is an explicit human/agent review, NOT a proof of PDF coverage."""
    if ledger.get("pdf_sha256")!=info["pdf_sha256"]:
        raise ValueError("Transcription refers to a different PDF")
    author=clean_field(ledger.get("author"))
    pages=ledger.get("pages")
    expected=[p["page"] for p in info["pages"]]
    if not isinstance(pages,list) or [p.get("page") for p in pages]!=expected:
        raise ValueError("Transcription must account for every PDF page in order")
    items=[]; audit=[]; seen=set()
    for page in pages:
        pn=page["page"]
        reason=clean_field(page.get("reason"))
        rows=page.get("rows")
        n=page.get("expected_rows")
        if not isinstance(rows,list) or type(n) is not int or n!=len(rows):
            raise ValueError("Page row-count declaration mismatch")
        if page.get("disposition")!=("positions" if rows else "no_positions"):
            raise ValueError("Every page requires an explicit disposition")
        for row in rows:
            locator=clean_field(row.get("locator"))
            key=(pn,locator)
            if key in seen:
                raise ValueError("Duplicate source locator")
            seen.add(key)
            desc=clean_field(row.get("description"))
            unit=clean_field(row.get("unit"))
            if len(desc)>MAX_TEXT or len(unit)>80:
                raise ValueError("Transcribed field exceeds bound")
            basis=flat(row.get("basis_code",""))
            edition=flat(row.get("basis_edition",""))
            pos=flat(row.get("position",""))
            if len(basis)>120 or len(edition)>100 or len(pos)>80:
                raise ValueError("Transcribed source identifier exceeds bound")
            q=qty(row.get("quantity"))
            rid=hashlib.sha256(f"{info['pdf_sha256']}:{pn}:{locator}".encode()).hexdigest()[:20]
            items.append(dict(id=rid,page=pn,locator=locator,source_position=pos,
                              description=desc,source_description=row["description"],unit=unit,quantity=q,source_quantity=row["quantity"],
                              basis_code=basis,basis_edition=edition,match_status="REVIEW",
                              **({"search_code":flat(row["search_code"])} if row.get("search_code") else {}),
                              **({"measurement":row["measurement"]} if ledger.get("measurement_schema")==1 and "measurement" in row else {})))
            if len(items)>MAX_ROWS:
                raise ValueError("Too many rows")
        audit.append(dict(page=pn,expected_rows=n,disposition=page["disposition"],reason=reason,
                          **({"source_expected_rows":page["source_expected_rows"]} if ledger.get("measurement_schema")==1 and "source_expected_rows" in page else {})))
    if not items:
        raise ValueError("No BOQ positions transcribed")
    return items,dict(author=author,pages=audit,coverage="DECLARED_NOT_INDEPENDENTLY_VERIFIED")


def open_meta(db, permit, export=False):
    meta=json.loads(db.execute("SELECT value FROM meta").fetchone()[0])
    if meta.get("schema")!=core.VERSION or meta.get("diagnostic") is True or core.permission(permit,meta,export=export)!=meta.get("permission"):
        raise ValueError("Index is unbound or permission does not match")
    return meta


def edition_key(s):
    # Observed punctuation whitespace variation, not edition inference.
    return re.sub(r"\s*,\s*",",",core.norm(s))


def base_key(c):
    return (core.norm(c["code"]),edition_key(c["edition"]),core.unit(c["raw_unit"]),str(c["unit_code"]))


def native_rows(path):
    """Read only position identity and RMS reference topology; never norm values or prices."""
    text=Path(path).read_bytes().decode("cp1250")
    if not text.startswith("[KOSZTORYS ATHENASOFT]"):
        raise ValueError("Unsupported native reference header")
    sections=re.split(r"(?m)^\s*?(-?)\[([^\]\r\n]+)\][ \t]*\r?$",text)
    masters=set(); rows=[]; current=None
    for i in range(1,len(sections)-2,3):
        disabled,name,body=sections[i:i+3]
        if disabled:
            if name=="POZYCJA": current=None
            continue
        d=dict(l.split("=",1) for l in body.splitlines() if "=" in l)
        if name.startswith("ELEMENT "):
            current=None
        elif re.fullmatch(r"RMS ZEST \d+",name):
            masters.add(name.split()[-1])
        elif name=="POZYCJA":
            p=d.get("pd","").split("\t"); u=d.get("jm","").split("\t")
            current=None
            if len(p)==7 and len(u)==2 and p[6]=="1" and not p[5] and p[0] and p[2]==p[3]+" "+p[4] and core.BASIS.fullmatch(p[1]+" "+p[2]) and re.fullmatch(r"\d{3}",u[1]):
                c=dict(code=p[1]+" "+p[2],edition=p[0],raw_unit=u[0],unit_code=u[1])
                current=dict(key=base_key(c),pd5=d.get("pd5","").split("\t"),id=d.get("id",""),links=[],
                             description=d.get("na",""),quantity=d.get("ob","").split("\t")[0])
                rows.append(current)
        elif current is not None and re.fullmatch(r"RMS \d+",name):
            current["links"].append(name.split()[-1])
    return rows,masters


def native_evidence(probe, restored):
    if bool(probe)!=bool(restored):
        raise ValueError("Provide both original probe and restored native ATH")
    if not probe:
        return {},None
    ph,rh=core.digest(probe),core.digest(restored)
    a,_=native_rows(probe); b,masters=native_rows(restored)
    from collections import Counter, defaultdict
    ak=Counter(x["key"] for x in a); bk=Counter(x["key"] for x in b)
    ai=Counter(x["id"] for x in a); bi=Counter(x["id"] for x in b)
    prior={x["id"]:x for x in a}
    matched=defaultdict(list)
    for x in b:
        k=x["key"]; p=x["pd5"]; ident=x["id"]; old=prior.get(ident)
        if not old or not ident or ai[ident]!=1 or bi[ident]!=1:
            continue
        try:
            same_qty=Decimal(qty(old["quantity"]))==Decimal(qty(x["quantity"]))
        except ValueError:
            continue
        if (old["key"]==k and old["description"] and old["description"]==x["description"]
            and same_qty and ak[k]==bk[k] and len(p)>=3 and p[1]=="KATSRC_KATAL"
            and core.norm(p[2])==k[0] and x["links"] and all(z in masters for z in x["links"])):
            matched[k].append(ident)
    evidence={k:sorted(ids)[0] for k,ids in matched.items() if len(ids)==ak[k]==bk[k]}
    if ph!=core.digest(probe) or rh!=core.digest(restored):
        raise ValueError("Native reference changed")
    return evidence,dict(probe_sha256=ph,restored_sha256=rh,matched_bases=len(evidence),
                         scope="OBSERVED_NATIVE_RESTORE_ONLY")


def has_table(db,name):
    return bool(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(name,)).fetchone())


def unit_for(db,row):
    key=ranking.unit_key(row["unit"])
    # Resolve spelling aliases using the native dictionary, not a guessed code.
    if key!=core.unit(row["unit"]) and key=="m":
        return unit_for(db,dict(row,unit="m"))
    if has_table(db,"native_units"):
        # Exact native dictionary, then unique normalized spelling. No scale
        # conversion. The one explicit Polish abbreviation is source-observed.
        result=db.execute("SELECT raw_unit,unit_code FROM native_units WHERE raw_unit=? ORDER BY unit_code",(row["unit"],)).fetchall()
        basis="NATIVE_DICTIONARY_EXACT"
        if not result:
            keys=ranking.unit_keys(row["unit"])
            result=db.execute("SELECT raw_unit,unit_code FROM native_units WHERE unit_key IN ("+
                ",".join("?" for _ in keys)+") ORDER BY raw_unit",keys).fetchall()
            basis="NATIVE_DICTIONARY_NORMALIZED" if len(keys)==1 else "NATIVE_DICTIONARY_ALIAS_REVIEW"
        if not result and key=="prob.":
            result=db.execute("SELECT raw_unit,unit_code FROM native_units WHERE unit_key='proba' ORDER BY raw_unit").fetchall()
            basis="NATIVE_DICTIONARY_ABBREVIATION_PROB"
        if not result and key in ("200m -1 prob.","odc.200m"):
            # Observed printed unit counts of a 200 m test/segment; retain
            # original quantity and explicitly display its length in the ATH.
            # This does not qualify a catalogue basis lacking a native unit.
            native_key={"200m -1 prob.":"proba","odc.200m":"odc."}[key]
            result=db.execute("SELECT raw_unit,unit_code FROM native_units WHERE unit_key=? ORDER BY raw_unit",(native_key,)).fetchall()
            basis="NATIVE_DICTIONARY_200M_COUNT_REVIEW"
    else:
        result=db.execute("SELECT DISTINCT raw_unit,unit_code FROM entries WHERE unit_key=? AND unit_code<>'' ORDER BY raw_unit",(key,)).fetchall()
        basis="CATALOG_INDEX_UNIT"
    codes={str(r["unit_code"]) for r in result}
    if len(codes)!=1 or not re.fullmatch(r"\d{3}",next(iter(codes))):
        return None
    r=next((x for x in result if x["raw_unit"]==row["unit"]),result[0])
    out=dict(raw_unit=r["raw_unit"],unit_code=r["unit_code"],evidence=basis)
    if basis=="NATIVE_DICTIONARY_200M_COUNT_REVIEW":
        out["source_display_unit"]=row["unit"]
    return out


def diameters(text):
    s=core.norm(text).replace(",",".")
    # DN50 and fi90 occur without whitespace in BOQs. Multiple explicit
    # nominal sizes (DN80/50, DN80x80x80) must not collapse to the first.
    out=set()
    pattern=r"(?:\bdn(?=\s|[:=\d])|\bfi(?=\s|[:=\d])|[ø⌀]|\bsr\.?|\bsrednic[a-z]*)\s*(?:(?:zewn|wewn|nom)[a-z]*\.?\s*)?(?:[:=]\s*)?(\d+(?:\.\d+)?(?:\s*[/x×]\s*\d+(?:\.\d+)?)*)"
    for m in re.finditer(pattern,s):
        values=re.findall(r"\d+(?:\.\d+)?",m[1])
        out.update(values)
    return out


def assess(db,c,row,evidence):
    x=dict(c)
    status=x["status"]
    x["catalog_status"]=status
    from estimate.engineering_semantics import compare
    x.update(compare(row["description"],x["description"]))
    # Keep catalog qualification and engineering warnings separate.
    from estimate.engineering_semantics import typed_diameters
    a=diameters(row["description"]); b=diameters(x["description"])
    for values in typed_diameters(row["description"]).values(): a.update(values)
    for values in typed_diameters(x["description"]).values(): b.update(values)
    bounds=ranking.diameter_bounds(x["description"])
    # The first endpoint of a range is also returned by diameters(). A range
    # must therefore be evaluated before using discrete diameter evidence.
    if bounds:
        covered={v for v in a if any(lo<=Decimal(v)<=hi for lo,hi in bounds)}
        x["dimension_conflict"]=bool(a and covered!=a)
        x["dimension_unconfirmed"]=False
        x["dimension_range_match"]=bool(a and covered==a)
    else:
        x["dimension_conflict"]=bool(a and b and not a.issubset(b))
        x["dimension_unconfirmed"]=bool(a and not b)
        x["dimension_range_match"]=False
    from estimate.engineering_semantics import diameter_namespace_conflict
    x["dimension_namespace_conflict"]=diameter_namespace_conflict(row["description"],x["description"])
    x["dimension_conflict"]|=x["dimension_namespace_conflict"]
    groups=(
        ("pe","pehd","hdpe"),("pvc","pcv"),("stal","stalowy","stalowe","stalowych"),
        ("zeliwo","zeliwny","zeliwne","zeliwnych"),("pp","polipropylen"),
    )
    def materials(s):
        w=core.words(s)
        return {i for i,g in enumerate(groups) if w.intersection(g)}
    am,bm=materials(row["description"]),materials(x["description"])
    x["material_conflict"]=bool(am and bm and am.isdisjoint(bm))
    def action(s):
        w=core.words(s)
        a=set()
        if any(t.startswith(("demontaz","rozbiork")) for t in w): a.add("remove")
        if any(t.startswith(("montaz","zamontow","ukladan")) for t in w): a.add("install")
        return a
    aa,ba=action(row["description"]),action(x["description"])
    x["action_conflict"]=bool(aa and ba and aa.isdisjoint(ba))
    ac=ranking.cable_sections(row["description"]); bc=ranking.cable_sections(x["description"])
    x["cable_conflict"]=bool(ac and bc and ac.isdisjoint(bc))
    x["cable_unconfirmed"]=bool(ac and not bc)
    exact=core.BASIS.fullmatch(x["code"])
    mapping=row["unit_mapping"] if "unit_mapping" in row else unit_for(db,row)
    same_unit=ranking.unit_key(row["unit"])==ranking.unit_key(x["raw_unit"])
    compatible_unit=bool(mapping and same_unit and (not x["unit_code"] or str(x["unit_code"])==str(mapping["unit_code"])))
    keys=ranking.unit_keys(x["raw_unit"])
    key_slots=",".join("?" for _ in keys)
    duplicates=db.execute("SELECT count(*) FROM entries WHERE code_key=? AND edition=? AND unit_key IN ("+key_slots+")",
                          (x["code_key"],x["edition"],*keys)).fetchone()[0]
    native=base_key(x) in evidence
    x["native_reference_position"]=evidence.get(base_key(x))
    x["draft_eligible"]=bool(exact and compatible_unit and x["edition"] and x["description"] and
        re.fullmatch(r"\d{3}",str(x["unit_code"])) and duplicates==1 and
        (status=="CATALOG_REVIEW" or (status=="NATIVE_VARIANT_REQUIRED" and native)) and
        not x["dimension_conflict"] and not x["material_conflict"] and not x["action_conflict"] and not x["cable_conflict"])
    x["needs_dimension_confirmation"]=x["dimension_unconfirmed"] or x["cable_unconfirmed"]
    x["native_flags"]=[]
    x["source_basis_eligible"]=False
    x["inferred_basis_review_eligible"]=False
    x["experimental_probe_eligible"]=False
    if has_table(db,"native_flags") and status=="NATIVE_VARIANT_REQUIRED":
        f=db.execute("SELECT mask,root_match FROM native_flags WHERE id=?",(x["id"],)).fetchone()
        if f:
            mask=f["mask"]
            x["native_flags"]=[k for i,k in enumerate(FLAG_ORDER) if mask & (1<<i)]
            source_code=core.norm(row.get("basis_code"))
            source_edition=row.get("basis_edition","")
            matching=db.execute("SELECT edition FROM entries WHERE code_key=? AND unit_key IN ("+key_slots+")",(x["code_key"],*keys)).fetchall()
            matching_editions=[z["edition"] for z in matching if not source_edition or edition_key(z["edition"])==edition_key(source_edition)]
            # Preserve a code printed in the source PDF, not an inferred variant.
            # Only question/criterion/description/RMS variant dependencies may
            # pass this distinct, explicitly incomplete draft state.
            native_pending=bool(exact and compatible_unit and f["root_match"]==1 and
                mask>0 and not mask & ~SOURCE_BASIS_MASK and duplicates==1 and len(matching_editions)==1 and
                x["edition"] and x["description"] and
                (not source_edition or edition_key(source_edition)==edition_key(x["edition"])) and
                not any(s in core.norm(x["edition"]) for s in ("wycofan","nigdy nie zatwierdz")) and
                not x["dimension_conflict"] and not x["material_conflict"] and not x["action_conflict"] and not x["cable_conflict"])
            x["source_basis_eligible"]=bool(native_pending and source_code==core.norm(x["code"]))
            # A real, uniquely identified index basis may be handed to Norma
            # as a pending experimental choice, not as a resolved variant.
            # No RMS or variant answer is inferred or serialized.
            x["inferred_basis_review_eligible"]=bool(native_pending and not source_code)
            # Interpolation flag alone or alongside existing question flags is
            # permitted ONLY for a separate explicitly incomplete probe.
            # No interpolation factor or answer is inferred. Native acceptance
            # must establish that the exact basis restores in licensed Norma.
            experimental_mask=SOURCE_BASIS_MASK | (1<<FLAG_ORDER.index("interpolation"))
            x["experimental_probe_eligible"]=bool(exact and compatible_unit and f["root_match"]==1 and
                mask>0 and not mask & ~experimental_mask and duplicates==1 and len(matching_editions)==1 and
                x["edition"] and x["description"] and not any(t in core.norm(x["edition"]) for t in ("wycofan","nigdy nie zatwierdz")) and
                (not source_edition or edition_key(source_edition)==edition_key(x["edition"])) and
                not x["dimension_conflict"] and not x["material_conflict"] and not x["action_conflict"] and not x["cable_conflict"])
    if x["semantic_conflicts"]:
        for key in ("draft_eligible","source_basis_eligible","inferred_basis_review_eligible","experimental_probe_eligible"):
            x[key]=False
    return x


def lookup_rows(db,row,evidence,limit=30):
    return ranking.rank(db,row,evidence,assess,edition_key,limit)


def prepare(index,pdf,ledger_path,permit,probe=None,restored=None,*,candidate_provider=None):
    info=pdf_info(pdf)
    lh=core.digest(ledger_path)
    ledger=read_json(ledger_path)
    if "measurement_schema" in ledger or any("measurement" in row for page in ledger["pages"] for row in page["rows"]):
        raise ValueError("Supply original source ledger; pre-expanded measurement is not accepted")
    # Derive from original source ledger on every prepare/export. Never trust
    # a separately edited derived ledger.
    if any("operations" in row for page in ledger["pages"] for row in page["rows"]):
        from estimate.agent_measurement import expand_ledger
        ledger=expand_ledger(ledger)
    items,audit=transcribe(ledger,info)
    ih=core.digest(index)
    evidence,proof=native_evidence(probe,restored)
    with closing(core.ro(index)) as db:
        open_meta(db,permit)
        units_cache={}
        for row in items:
            key=row["unit"]
            if key not in units_cache:
                units_cache[key]=unit_for(db,row)
            row["unit_mapping"]=units_cache[key]
            row["candidates"]=(candidate_provider or lookup_rows)(db,row,evidence)
    if ih!=core.digest(index) or info["pdf_sha256"]!=core.digest(pdf) or lh!=core.digest(ledger_path):
        raise ValueError("Input/index changed")
    return dict(schema=SCHEMA,pdf_sha256=info["pdf_sha256"],index_sha256=ih,
                transcription_sha256=lh,coverage=audit,
                native_reference=proof,items=items,prices_included=0,norms_verified=0)


def choose(db,row,decision,evidence):
    reason=clean_field(decision.get("reason"))
    action=decision.get("action")
    if action=="defer":
        m=row["unit_mapping"]
        if not m:
            raise ValueError("Unknown/ambiguous native unit: "+row["id"])
        hint=decision.get("candidate_id")
        if hint:
            c=db.execute("SELECT * FROM entries WHERE id=?",(hint,)).fetchone()
            if c is None:
                raise ValueError("Deferred candidate ID not in index")
            hint=dict(code=c["code"],edition=c["edition"],id=c["id"],status=c["status"])
        return dict(pd="\t"*6+"0",pd5="\tKATSRC_UNDEF\t\t",unit=m,status="UNRESOLVED_PLACEHOLDER",
                    reason=reason,candidate=hint)
    if action not in ("select","source_basis","native_review","native_probe"):
        raise ValueError("Decision action must be select, source_basis, native_review, native_probe or defer")
    c=db.execute("SELECT * FROM entries WHERE id=?",(decision.get("candidate_id"),)).fetchone()
    if c is None:
        raise ValueError("Unknown candidate ID")
    x=assess(db,c,row,evidence)
    if action=="source_basis":
        if not x["source_basis_eligible"]:
            raise ValueError("Exact source-basis native review not supported; defer: "+row["id"])
    elif action=="native_review":
        if not x["inferred_basis_review_eligible"] or decision.get("confirm_native_review") is not True:
            raise ValueError("Inferred basis requires explicit experimental native review; defer: "+row["id"])
    elif action=="native_probe":
        if not x["experimental_probe_eligible"] or decision.get("confirm_native_probe") is not True:
            raise ValueError("Native probe requires a qualified candidate and explicit trial acknowledgement")
    elif not x["draft_eligible"]:
        raise ValueError("Candidate blocked; defer or resolve with native evidence: "+row["id"])
    if action in ("select","native_review","native_probe") and x["needs_dimension_confirmation"] and decision.get("confirm_dimension") is not True:
        raise ValueError("Dimension not explicit in catalog description; confirm or defer")
    if row["basis_code"] and core.norm(row["basis_code"])!=core.norm(x["code"]) and decision.get("confirm_basis_change") is not True:
        raise ValueError("Original basis differs; confirm change or defer")
    if row["basis_edition"] and edition_key(row["basis_edition"])!=edition_key(x["edition"]) and decision.get("confirm_basis_change") is not True:
        raise ValueError("Original edition differs; confirm change or defer")
    kind,catalog,position=core.BASIS.fullmatch(x["code"]).groups()
    pd="\t".join((core.field(x["edition"]),kind,catalog+" "+position,catalog,position,"","1"))
    native_pending=action in ("source_basis","native_review","native_probe")
    native_unit=row["unit_mapping"] if native_pending else dict(raw_unit=x["raw_unit"],unit_code=x["unit_code"],evidence="EXACT_CATALOG_UNIT")
    return dict(pd=pd,pd5=None,unit=native_unit,
                status=("EXPERIMENTAL_NATIVE_PROBE" if action=="native_probe" else "INFERRED_BASIS_NATIVE_REVIEW" if action=="native_review" else "SOURCE_BASIS_NATIVE_REVIEW") if native_pending else ("NATIVE_REFERENCE_DRAFT" if x["native_reference_position"] is not None else "CATALOG_DRAFT"),
                reason=reason,candidate=dict(id=x["id"],code=x["code"],edition=x["edition"],
                  catalog_status=x["catalog_status"],native_flags=x["native_flags"],
                  dimension_unconfirmed=x["dimension_unconfirmed"],native_reference_position=x["native_reference_position"]))


def render_draft(db,review,decisions,title,evidence):
    review_hash=hashlib.sha256(core.canonical(review)).hexdigest()
    if decisions.get("review_sha256")!=review_hash:
        raise ValueError("Decisions refer to different review")
    author=clean_field(decisions.get("author"))
    choices=decisions.get("choices")
    if not isinstance(choices,dict) or set(choices)!={r["id"] for r in review["items"]}:
        raise ValueError("Every source row requires one explicit select/defer decision")
    if not review["items"]:
        raise ValueError("No rows")
    lines=["[KOSZTORYS ATHENASOFT]","wf=5","pr=OPERIS\t0.3","nan="+clean_field(title),"wan=PLN",""]
    report=[]
    for i,row in enumerate(review["items"],1):
        x=choose(db,row,choices[row["id"]],evidence)
        u=x["unit"]; q=qty(row["quantity"]).replace(".",",")
        lines+=["[POZYCJA]",f"id={i}","pd="+x["pd"]]
        if x["pd5"] is not None:
            lines+=["pd5="+x["pd5"]]
        description=row["description"]
        if u.get("source_display_unit"):
            description+=" [jedn. przedmiaru: "+u["source_display_unit"]+"]"
        lines+=["na="+clean_field(description),f"nu={i}","ob="+q+"\t"+q+"\t\t1",
                "jm="+core.field(u["raw_unit"])+"\t"+u["unit_code"],"",
                "[PRZEDMIAR]","wo="+q+"\t1\t"+q,""]
        report.append(dict(ath_position=i,row_id=row["id"],page=row["page"],locator=row["locator"],
            source_position=row["source_position"],description=description,source_description=row["source_description"],source_unit=row["unit"],
            source_quantity=row["source_quantity"],quantity=row["quantity"],source_basis=row["basis_code"],
            native_unit=u,status=x["status"],candidate=x["candidate"],reason=x["reason"],
            **({"measurement":row["measurement"]} if "measurement" in row else {})))
    data=("\r\n".join(lines)+"\r\n").encode("cp1250",errors="strict")
    counts={s:sum(r["status"]==s for r in report) for s in ("CATALOG_DRAFT","NATIVE_REFERENCE_DRAFT","SOURCE_BASIS_NATIVE_REVIEW","INFERRED_BASIS_NATIVE_REVIEW","EXPERIMENTAL_NATIVE_PROBE","UNRESOLVED_PLACEHOLDER")}
    return data,dict(review_sha256=review_hash,pdf_sha256=review["pdf_sha256"],index_sha256=review["index_sha256"],
                     ath_sha256=hashlib.sha256(data).hexdigest(),author=author,coverage=review["coverage"],
                     input_positions=len(review["items"]),output_positions=len(report),counts=counts,rows=report,
                     native_reference=review["native_reference"],prices_included=0,norms_verified=0,
                     native_acceptance="REQUIRED")


def add_context(p):
    for k in ("index","permission"): p.add_argument("--"+k,required=True,type=Path)
    p.add_argument("--native-probe",type=Path)
    p.add_argument("--native-restored",type=Path)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="action",required=True)
    propose=sub.add_parser("propose")
    propose.add_argument("--review",required=True,type=Path)
    propose.add_argument("--decisions",required=True,type=Path)
    propose.add_argument("--allow-native-probe",action="store_true",help="Permit explicitly incomplete trial proposals for interpolation-dependent bases")
    ins=sub.add_parser("inspect-pdf")
    ins.add_argument("--pdf",required=True,type=Path); ins.add_argument("--output",required=True,type=Path)
    lookup=sub.add_parser("lookup")
    add_context(lookup)
    lookup.add_argument("--description",required=True)
    lookup.add_argument("--unit",required=True)
    lookup.add_argument("--code",default="")
    lookup.add_argument("--limit",type=int,default=30)
    for action in ("prepare","draft"):
        p=sub.add_parser(action); add_context(p)
        for k in ("pdf","transcription","review"): p.add_argument("--"+k,required=True,type=Path)
        if action=="draft":
            for k in ("decisions","output","report"): p.add_argument("--"+k,required=True,type=Path)
            p.add_argument("--title",default="OPERIS - PROBA")
    a=parser.parse_args()
    if a.action=="propose":
        decisions=ranking.propose_decisions(read_json(a.review),allow_native_probe=a.allow_native_probe)
        write_json(a.decisions,decisions)
        print(json.dumps({k:sum(c["action"]==k for c in decisions["choices"].values()) for k in ("select","source_basis","native_review","native_probe","defer")}))
        return
    if a.action=="inspect-pdf":
        write_json(a.output,inspect_pdf(a.pdf)); return
    if a.action=="lookup":
        evidence,_=native_evidence(a.native_probe,a.native_restored)
        if not 1<=a.limit<=100: parser.error("limit must be 1..100")
        with closing(core.ro(a.index)) as db:
            open_meta(db,a.permission)
            print(json.dumps(lookup_rows(db,dict(description=a.description,unit=a.unit,basis_code=a.code),evidence,a.limit),ensure_ascii=False))
        return
    fresh=prepare(a.index,a.pdf,a.transcription,a.permission,a.native_probe,a.native_restored)
    if a.action=="prepare":
        write_json(a.review,fresh)
        print(json.dumps(dict(rows=len(fresh["items"]),review_sha256=hashlib.sha256(core.canonical(fresh)).hexdigest(),
                              unknown_units=sum(r["unit_mapping"] is None for r in fresh["items"]))))
        return
    if read_json(a.review)!=fresh:
        raise ValueError("Stale/modified review")
    if a.output.suffix.lower()!=".ath" or not a.output.name.startswith("PROBA_"):
        parser.error("Use PROBA_*.ath")
    if a.output.resolve()==a.report.resolve() or a.output.exists() or a.report.exists():
        raise FileExistsError("Output/report must be distinct new files")
    evidence,proof=native_evidence(a.native_probe,a.native_restored)
    if proof!=fresh["native_reference"]:
        raise ValueError("Native evidence changed")
    with closing(core.ro(a.index)) as db:
        open_meta(db,a.permission,export=True)
        data,report=render_draft(db,fresh,read_json(a.decisions),a.title,evidence)
    if core.digest(a.index)!=fresh["index_sha256"] or core.digest(a.pdf)!=fresh["pdf_sha256"] or core.digest(a.transcription)!=fresh["transcription_sha256"]:
        raise ValueError("Source changed during export")
    if (report["counts"]["UNRESOLVED_PLACEHOLDER"] or report["counts"]["SOURCE_BASIS_NATIVE_REVIEW"] or report["counts"]["INFERRED_BASIS_NATIVE_REVIEW"] or report["counts"]["EXPERIMENTAL_NATIVE_PROBE"]) and not a.output.name.startswith("PROBA_INCOMPLETE_"):
        parser.error("Use PROBA_INCOMPLETE_*.ath when unresolved or native-pending rows remain")
    # Keep paired output atomic from the caller's perspective, no overwrite.
    with a.output.open("xb") as f:
        try:
            f.write(data)
        except Exception:
            f.close(); a.output.unlink(missing_ok=True); raise
    try:
        write_json(a.report,report)
    except Exception:
        a.output.unlink(missing_ok=True); raise
    print(json.dumps(dict(input_positions=report["input_positions"],output_positions=report["output_positions"],
                          counts=report["counts"],ath_sha256=report["ath_sha256"]),ensure_ascii=False))


if __name__=="__main__":
    main()
