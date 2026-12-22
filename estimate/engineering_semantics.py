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
 "excavate":r"\bwykop\w*|\bodspaj\w*",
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
    if roles&{"coupler","socket"}:roles.discard("cable")
    # Pipe is a contextual object when installing a fitting or earthworks.
    if roles&({"tee","reducer","elbow","coupler","flange_adapter","check_valve","gate_valve",
               "through_valve","excavate","backfill","compact","bedding","insulate","chamber"}):
        roles.discard("pipe")
    if "compact" in roles:roles.discard("backfill")
    tags={k for k,p in GENERIC.items() if re.search(p,s)}
    return roles,tags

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
    if re.search(r"\b(?:montaz|ukladan|ulozen|wykonan)\w*",sa) and re.search(r"\b(?:wymian|demontaz|rozbiork|remont)\w*",ca):
        conflicts.append("INSTALLATION_VS_REPLACEMENT")
    coverage=len(a&b)/len(a) if a else 0
    return dict(source_roles=sorted(a),candidate_roles=sorted(b),source_tags=sorted(at),
        candidate_tags=sorted(bt),semantic_conflicts=sorted(set(conflicts)),
        role_coverage=coverage,role_confirmed=bool(a and a<=b),
        generic_variant=bool(a and not a<=b and not conflicts))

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
