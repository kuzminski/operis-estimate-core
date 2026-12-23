"""Catalog-first ranking and conservative agent decisions, all families.

Lexical signals are not probabilities or evidence of numeric norms.
No guessed catalog identity; no automatic variants; no permission changes.
"""
import hashlib
import re
from estimate import agent_core as core
from estimate import engineering_semantics as semantics


# Spelling only; never convert szt. to a joint, or 100 m3 to m3 here.
UNIT_ALIASES = {
    "mb":"m","m.b.":"m","m.b":"m","metr biezacy":"m",
    "zlacz.":"zlacze","zlacz":"zlacze","zlacza":"zlacze",
    # Same 200 m segment, typography only; never alias to a metre.
    "200m - 1 prob.":"200m -1 prob.",
    "odc. 200m":"odc.200m",
}

def unit_key(value):
    k=core.unit(value)
    return UNIT_ALIASES.get(k,k)

def unit_keys(value):
    key=unit_key(value)
    return sorted({key,*(k for k,v in UNIT_ALIASES.items() if v==key)})


def cable_sections(description):
    s=core.norm(description).replace(",",".")
    if not re.search(r"\b(?:kabl[a-z]*|przewod[a-z]*|yky|ydy|yaky)\b",s):
        return set()
    return set(re.findall(r"(?<![\w])(\d+)\s*[x×]\s*(\d+(?:\.\d+)?)(?![\w])",s))

def diameter_bounds(description):
    """Recognize only explicit diameter context, not layer thickness/length.
    Return range endpoints, without converting nominal DN to outer diameter.
    """
    # Preserve the engineering uppercase symbol OD before case-folding.
    s=core.norm(re.sub(r"(?<!\w)OD(?=\s|[:=\d])","od_explicit ",str(description or ""))).replace(",",".")
    prefix=r"(?:\bdn(?=\s|[:=\d])|\bfi(?=\s|[:=\d])|\bod(?=[:=\d])|\bod_explicit\b|[ø⌀]|\bsr\.?|\bsrednic[a-z]*)\s*(?:(?:zewn|wewn|nom)[a-z]*\.?\s*)?(?:[:=]\s*)?"
    out=[]
    from decimal import Decimal
    for m in re.finditer(prefix+r"(?:od\s*)?(\d+(?:\.\d+)?)\s*(?:-|–|do)\s*(\d+(?:\.\d+)?)",s):
        lo,hi=map(Decimal,m.groups())
        if lo<=hi: out.append((lo,hi))
    for m in re.finditer(prefix+r"do\s*(\d+(?:\.\d+)?)",s):
        out.append((Decimal(0),Decimal(m.group(1))))
    return out


def lexical_tokens(description):
    return {w[:5] if w.isalpha() and len(w)>6 else w for w in core.words(description)}


def lexical_score(query, candidate):
    q=lexical_tokens(query); c=lexical_tokens(candidate)
    if not q or not c:
        return 0.0
    return round(0.65*len(q & c)/len(q)+0.35*len(q & c)/len(q | c),6)


def rank(db,row,evidence,assess,edition_key,limit=30):
    """Multiple FTS retrieval routes; all families, bounded shortlist."""
    if not 1<=limit<=100:
        raise ValueError("limit must be 1..100")
    key=unit_key(row["unit"])
    keys=unit_keys(row["unit"])
    placeholders=",".join("?" for _ in keys)
    query=core.norm(row.get("basis_code"))
    if query:
        candidates=db.execute("SELECT * FROM entries WHERE code_key=? AND unit_key IN ("+placeholders+") ORDER BY id",(query,*keys)).fetchall()
    else:
        words=sorted(core.words(row["description"]))
        if not words or not key:
            return []
        terms=['"'+w+'"' for w in words[:40]]
        prefixes=['"'+(w[:5] if w.isalpha() and len(w)>6 else w)+'"'+('*' if w.isalpha() and len(w)>6 else '') for w in words[:40]]
        queries=list(dict.fromkeys(semantics.queries(row["description"])+[" AND ".join(prefixes)," OR ".join(terms)," OR ".join(prefixes)]))
        found={}
        hint=core.norm(row.get("search_code"))
        if hint:
            for candidate in db.execute("SELECT * FROM entries WHERE code_key=? AND unit_key IN ("+
                                        placeholders+") ORDER BY id",(hint,*keys)):
                found[candidate["id"]]=candidate
        for fts in queries:
            result=db.execute("SELECT e.* FROM search JOIN entries e ON e.id=search.id "
                "WHERE search MATCH ? AND e.unit_key IN ("+placeholders+") ORDER BY bm25(search),e.id LIMIT 400",(fts,*keys)).fetchall()
            found.update((r["id"],r) for r in result)
        candidates=list(found.values())
    ranked=[]
    for original in candidates:
        c=dict(original)
        if row.get("basis_edition") and edition_key(row["basis_edition"])!=edition_key(c["edition"]):
            continue
        a=assess(db,original,row,evidence)
        a["lexical_score"]=lexical_score(row["description"],c["description"])
        a["rank_score"]=round(0.75*a["lexical_score"]+0.25*a.get("role_coverage",0),6)
        a["exact_description"]=core.norm(row["description"])==core.norm(c["description"])
        a["search_hint_match"]=bool(row.get("search_code") and core.norm(row["search_code"])==core.norm(c["code"]))
        ranked.append(a)
    def order(a):
        conflict=any(a.get(k) for k in ("dimension_conflict","material_conflict","action_conflict","cable_conflict","semantic_conflicts"))
        native_supported=bool(core.BASIS.fullmatch(a["code"]))
        eligible=any(a.get(k) for k in ("draft_eligible","source_basis_eligible","inferred_basis_review_eligible","experimental_probe_eligible"))
        native_observed=bool(a.get("native_reference_position") and a.get("role_confirmed") and not a.get("ambiguous_variant") and not a.get("needs_dimension_confirmation"))
        return (conflict,not native_supported,not eligible,not a["exact_description"],not native_observed,not a["search_hint_match"],-a["rank_score"],a["code"],a["edition"],a["id"])
    return sorted(ranked,key=order)[:limit]


def propose_decisions(review, author="OPERIS catalog-first agent", *, allow_native_probe=False):
    """Automatic proposals only; ambiguous or complex rows remain visible.
    Agent may revise choices and select other exact catalog IDs with reasons.
    Final exporter independently rebuilds review and validates decisions.
    """
    choices={}
    def eligible(c):
        return c.get("draft_eligible") or c.get("inferred_basis_review_eligible") or (
            allow_native_probe and c.get("experimental_probe_eligible"))
    for row in review["items"]:
        candidates=row.get("candidates",[])
        valid=[x for x in candidates if not any(x.get(k) for k in
            ("dimension_conflict","material_conflict","action_conflict","cable_conflict","needs_dimension_confirmation","semantic_conflicts"))]
        selected=None; action="select"; reason=""
        if row.get("basis_code"):
            # Never replace a supplied basis automatically.
            exact=[x for x in valid if core.norm(x["code"])==core.norm(row["basis_code"]) and
                (not row.get("basis_edition") or core.norm(x["edition"])==core.norm(row["basis_edition"]))]
            if len(exact)==1:
                c=exact[0]
                if c.get("draft_eligible") or c.get("source_basis_eligible") or (allow_native_probe and c.get("experimental_probe_eligible")):
                    selected=c;action="select" if c.get("draft_eligible") else "source_basis" if c.get("source_basis_eligible") else "native_probe"
                    reason="Unique source-declared catalog basis; native RMS restoration required"
        else:
            exact=[x for x in valid if x.get("exact_description")]
            observed=[x for x in valid if x.get("draft_eligible") and x.get("native_reference_position")
                and x.get("role_confirmed") and not x.get("ambiguous_variant") and x.get("rank_score",0)>=0.35]
            if len(observed)==1:
                selected=observed[0];reason="Matching work role and dimensions; exact basis previously restored in Norma; engineering scope still requires review"
            elif len(exact)==1 and eligible(exact[0]):
                selected=exact[0];reason="Unique exact description and compatible native unit; draft pending Norma"
            elif not exact and valid:
                ordered=sorted([x for x in valid if eligible(x)],key=lambda x:(-x.get("rank_score",0),x["id"]))
                c=ordered[0] if ordered else {}; runner=ordered[1].get("rank_score",0) if len(ordered)>1 else 0
                if eligible(c) and ((c.get("role_confirmed") and c.get("lexical_score",0)>=0.60 and c.get("rank_score",0)>=0.70 and c["rank_score"]-runner>=0.12) or (c.get("rank_score",0)>=0.86 and c["rank_score"]-runner>=0.15)):
                    selected=c;reason="Strong separated lexical match; engineering and native RMS review required"
        if selected:
            if not selected.get("draft_eligible") and selected.get("inferred_basis_review_eligible") and not row.get("basis_code"):
                action="native_review"
                reason+="; native variant unresolved, no norms asserted"
            if action=="select" and not selected.get("draft_eligible") and allow_native_probe and selected.get("experimental_probe_eligible"):
                action="native_probe"
            if action=="native_probe":
                reason+="; interpolation-dependent experimental probe, no norms asserted"
            choices[row["id"]]=dict(action=action,candidate_id=selected["id"],reason=reason)
            if action=="native_review":
                choices[row["id"]]["confirm_native_review"]=True
            if action=="native_probe":
                choices[row["id"]]["confirm_native_probe"]=True
        else:
            choice=dict(action="defer",reason="No unique safe automatic selection; inspect candidates/native variant")
            if candidates:
                choice["candidate_id"]=candidates[0]["id"]
            choices[row["id"]]=choice
    return dict(author=core.field(author),review_sha256=hashlib.sha256(core.canonical(review)).hexdigest(),choices=choices)
