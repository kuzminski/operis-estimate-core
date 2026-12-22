"""Engineering signals for catalog search and resource matching.

Rules are deliberately conservative: a generic catalog heading can be a
candidate, not a proof of a specific variant. No hardcoded KNR codes.
"""
import re
from estimate import agent_core as core

# Families encode compatible alternatives, not universal synonyms.
ROLES={
 "check_valve":r"\bzawor\w*\s+(?:\w+\s+){0,2}zwrotn\w*",
 "through_valve":r"\bzawor\w*\s+(?:\w+\s+){0,2}przelotow\w*",
 "gate_valve":r"\bzasuw\w*",
 "tee":r"\btrojnik\w*",
 "reducer":r"\bredukcj\w*|\bzwezk\w*",
 "elbow":r"\bkolan\w*|\bluk\w*",
 "coupler":r"\bmuf\w*",
 "flange_adapter":r"\btulej\w*",
 "socket":r"\bgniazd\w*",
 "cable":r"\bkabl\w*|\bprzewod\w*|\byky\b",
 "chamber":r"\bstudzien\w*|\bstudni\w*",
 "pipe":r"\brur\w*|\brurociag\w*|\bkanal\w*\s+rurow\w*",
 "excavate":r"\bwykop\w*|\bodspaj\w*|\bkopani\w*\s+row\w*",
 "backfill":r"\bzasyp\w*",
 "compact":r"\bzageszcz\w*",
 "bedding":r"\bpodsyp\w*|\bobsyp\w*",
 "insulate":r"\bociepl\w*|\bizolacj\w*\s+termiczn\w*|\botulin\w*",
}
GROUPS=(
 {"check_valve","through_valve","gate_valve"},
 {"tee","reducer","elbow","coupler","flange_adapter"},
 {"excavate","backfill","compact","bedding"},
)
GENERIC={
 "valve":r"\bzawor\w*|\barmatur\w*",
 "fitting":r"\bksztalt\w*|\bpolaczen\w*|\bzlacz\w*",
 "electrofusion":r"\belektroopor\w*",
 "butt_weld":r"\bdoczol\w*|\bzgrzewan\w*\s+czolow\w*",
 "flanged":r"\bkolnierz\w*",
 "threaded":r"\bgwint\w*",
 "water":r"\bwodociag\w*|\bwodn\w*",
 "sewer":r"\bkanaliz\w*|\bkanal\w*\s+rurow\w*",
}
RETRIEVAL={
 "check_valve":("zawor*","zwrotn*"),"gate_valve":("zasuw*",),
 "tee":("trojnik*",),"reducer":("redukcj*",),"elbow":("kolan*",),
 "coupler":("muf*",),"flange_adapter":("tulej*",),
 "socket":("gniazd*",),"chamber":("studzien*",),
 "pipe":("rur*",),"excavate":("wykop*",),"backfill":("zasyp*",),
 "compact":("zageszcz*",),"bedding":("podsyp*",),"insulate":("izolacj*",),
 "cable":("kabl*",),
}

def profile(text):
    s=core.norm(text)
    roles={k for k,p in ROLES.items() if re.search(p,s)}
    # Cable is a contextual object when installing a cable sleeve/socket.
    # A cable installed IN a trench is not an excavation operation.
    if "cable" in roles and re.search(r"\b(?:ukladani|ulozeni|montaz)\w*\s+(?:\w+\s+){0,2}kabl\w*",s):
        if not re.search(r"\b(?:wykopan|wykopywan|odspaj|kopani)\w*",s):
            roles.discard("excavate")
    if roles&{"coupler","socket","excavate","backfill","compact","bedding"}:roles.discard("cable")
    # Pipe is a contextual object when installing a fitting or earthworks.
    if roles&({"tee","reducer","elbow","coupler","flange_adapter","check_valve","gate_valve",
               "through_valve","excavate","backfill","compact","bedding","insulate","chamber"}):
        roles.discard("pipe")
    # A noun such as "wykopu" in a backfill description is not excavation.
    if "backfill" in roles and not re.search(r"\b(?:wykopan|wykopywan|odspaj)\w*",s):
        if not re.match(r"^(?:mechaniczn\w*\s+|reczn\w*\s+)?wykop\b",s):
            roles.discard("excavate")
    if "compact" in roles and not re.search(r"\bzasypywa\w*|\bzasypan\w*",s):
        roles.discard("backfill")
    tags={k for k,p in GENERIC.items() if re.search(p,s)}
    return roles,tags

def typed_diameters(text):
    """Recognize explicitly named nominal and outside diameter namespaces.

    Generic fi/diameter is deliberately not assigned to either namespace.
    Multi-value fittings retain every explicitly supplied endpoint.
    """
    s=core.norm(text).replace(",",".")
    number=r"(\d+(?:\.\d+)?(?:\s*[/x×]\s*\d+(?:\.\d+)?)*)"
    prefixes={
        "DN":r"(?:\bdn(?=\s|[:=\d])|\bsrednic\w*\s+nominaln\w*)",
        # Polish "od 80" means "from 80", not outside diameter.
        "OD":r"(?:\bod(?=[:=\d])|\bsr\.?\s+zewn\w*|\bsrednic\w*\s+zewn\w*)",
    }
    out={}
    for kind,prefix in prefixes.items():
        values=set()
        for m in re.finditer(prefix+r"\s*(?:[:=]\s*)?"+number,s):
            values.update(re.findall(r"\d+(?:\.\d+)?",m[1]))
        if values:out[kind]=values
    # Spaced uppercase OD is an explicit engineering symbol; lower-case
    # spaced od is ambiguous Polish prose and must not be interpreted.
    for m in re.finditer(r"(?<!\w)OD(?=\s|[:=\d])\s*(?:[:=]\s*)?"+number,
                         str(text or "").replace(",",".")):
        out.setdefault("OD",set()).update(re.findall(r"\d+(?:\.\d+)?",m[1]))
    return out


def diameter_namespace_conflict(source,candidate):
    a,b=typed_diameters(source),typed_diameters(candidate)
    if not a or not b:return False
    # A numerical match in different explicitly named namespaces is not evidence.
    shared=set(a)&set(b)
    if not shared:return True
    # For exact single/multi-value dimensions, enforce a shared namespace.
    # Ranges are left to the existing range validator rather than misread here.
    if re.search(r"\d\s*(?:-|–|do)\s*\d",core.norm(candidate)):
        return False
    return any(not a[k]<=b[k] for k in shared)

def compare(source,candidate):
    a,at=profile(source);b,bt=profile(candidate)
    conflicts=[]
    for group in GROUPS:
        aa=a&group;bb=b&group
        if aa and bb and aa.isdisjoint(bb):conflicts.append("WORK_FUNCTION")
    if at&{"electrofusion","butt_weld"} and bt&{"electrofusion","butt_weld"} and not (at&bt&{"electrofusion","butt_weld"}):
        conflicts.append("JOINING_TECHNOLOGY")
    if "flanged" in at and "threaded" in bt and "flanged" not in bt:
        conflicts.append("CONNECTION_TYPE")
    # Disjoint work types, except broad catalogue heading with no specific role.
    if a and b and a.isdisjoint(b):
        # A fitting can be described as a pipe connection rather than by shape.
        if not (a&{"tee","reducer","elbow","coupler","flange_adapter"} and
                b=={"pipe"} and "fitting" in bt):
            conflicts.append("WORK_ROLE")
    sa,ca=core.norm(source),core.norm(candidate)
    if re.search(r"\b(?:montaz|ukladan|ulozen|wykonan)\w*",sa) and re.search(r"\b(?:wymian|demontaz|rozbiork|remont|przekladani)\w*",ca):
        conflicts.append("INSTALLATION_VS_REPLACEMENT")
    # Explicit material of the installed fitting, not the existing pipe.
    material=r"(?:trojnik\w*|redukcj\w*|kolan\w*|ksztaltk\w*|zasuw\w*)\s+(zeliw\w*|stal\w*|mosiadz\w*)"
    sm=re.search(material,sa);cm=re.search(material,ca)
    if sm and cm and sm[1][:4]!=cm[1][:4]:conflicts.append("INSTALLED_MATERIAL")
    if a&{"excavate","backfill","compact"} and len(a&{"excavate","backfill","compact"})==1 and len(b&{"excavate","backfill","compact"})>1:
        conflicts.append("OVERLAPPING_COMBINED_EARTHWORK")
    if "cable" in a and re.search(r"\byky\b",sa) and re.search(r"\b(?:ytks\w*|swiatlowod\w*|teletransmis\w*)",ca):
        conflicts.append("CABLE_SERVICE")
    if "insulate" in a and not "insulate" in b and not re.search(r"\bizolacj\w*|\botulin\w*",ca):
        conflicts.append("INSULATION_SCOPE")
    ambiguous_variant=any(len(b&g)>1 and bool(a&g) for g in GROUPS)
    coverage=len(a&b)/len(a) if a else 0
    return dict(source_roles=sorted(a),candidate_roles=sorted(b),source_tags=sorted(at),
        candidate_tags=sorted(bt),semantic_conflicts=sorted(set(conflicts)),
        role_coverage=coverage,role_confirmed=bool(a and a<=b),
        generic_variant=bool(a and not a<=b and not conflicts),ambiguous_variant=ambiguous_variant)

def queries(description):
    roles,tags=profile(description)
    out=[]
    for role in sorted(roles):
        terms=RETRIEVAL.get(role)
        if terms:
            out.append(" AND ".join(terms))
            if "electrofusion" in tags and role in {"coupler","elbow","flange_adapter","tee"}:
                out.append("elektroopor* AND polaczen*")
            if role in {"tee","elbow","reducer","flange_adapter"} and "flanged" in tags:
                out.append("ksztalt* AND kolnierz*")
    return list(dict.fromkeys(out))
