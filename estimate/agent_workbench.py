"""Bot workbench: compact context, targeted retrieval and independent ATH export.

No API key or provider lock-in. The calling agent reads the PDF and makes
semantic choices. Refinement only alters search wording, never source facts.
Every revised packet invalidates decisions bound to the previous packet.
"""
import argparse
from collections import defaultdict
from contextlib import closing
from copy import deepcopy
from pathlib import Path
from estimate import agent_core as core, agent_draft as draft
from estimate import agent_catalog_hybrid as hybrid
from estimate import agent_catalog_batch as batch

def read(path):
    return draft.read_json(path)

def compact(packet, limit=12, source=None):
    if packet.get("schema") != hybrid.PACKET or not 1 <= limit <= 100:
        raise ValueError("Invalid packet/limit")
    groups = defaultdict(list)
    for row in packet["review"]["items"]:
        k = hybrid.source_key(row)
        if source is not None and source != k:
            continue
        candidates = []
        for c in row["candidates"][:limit]:
            candidates.append({f:c.get(f) for f in (
                "id", "code", "edition", "description", "raw_unit",
                "catalog_status", "native_flags", "native_reference_position",
                "needs_dimension_confirmation", "ambiguous_variant", "role_confirmed",
                *hybrid.ELIGIBLE)})
        groups[k].append(dict(operation=hybrid.key(row),
            description=row["description"], unit=row["unit"], quantity=row["quantity"],
            original=row.get("measurement") or {"source_description":row["source_description"],
                "source_quantity":row["source_quantity"],"source_unit":row["unit"]},
            source_basis=row.get("basis_code",""), total_candidates=len(row["candidates"]),
            candidates=candidates))
    if not groups:
        raise ValueError("Unknown source")
    return dict(packet_sha256=hybrid.digest_json(packet), groups=dict(groups),
                state="AGENT_REVIEW_NOT_APPROVAL")

def refine(packet, requests, index, permit, probe=None, restored=None):
    if packet.get("schema") != hybrid.PACKET or requests.get("packet_sha256") != hybrid.digest_json(packet):
        raise ValueError("Refinement must bind current packet")
    result = deepcopy(packet)
    review = result["review"]
    if core.digest(index) != review["index_sha256"]:
        raise ValueError("Index changed")
    evidence, proof = draft.native_evidence(probe, restored)
    if proof != review["native_reference"]:
        raise ValueError("Native reference changed")
    rows = {hybrid.key(r):r for r in review["items"]}
    query_map = requests["queries"]
    if not query_map or set(query_map)-set(rows):
        raise ValueError("Unknown operation or empty refinement")
    with closing(core.ro(index)) as db:
        draft.open_meta(db, permit)
        for k, queries in query_map.items():
            row = rows[k]
            if not isinstance(queries,list) or not 1 <= len(queries) <= 8:
                raise ValueError("Supply 1..8 targeted searches per operation")
            old = {c["id"]:c for c in row["candidates"]}
            added = {}
            traces = []
            for q in queries:
                reason = core.field(q["reason"])
                text = q.get("text")
                code = q.get("code")
                if bool(text)==bool(code):
                    raise ValueError("Provide either search text or exact code")
                if row.get("basis_code") and (not code or core.norm(code)!=core.norm(row["basis_code"])):
                    raise ValueError("Cannot replace source-declared basis")
                if text:
                    text = core.field(text)
                    if len(text)>400:
                        raise ValueError("Search text too long")
                    ids = hybrid.lexical_routes(db,dict(row,description=text),limit=200)
                else:
                    code = core.field(code)
                    if not core.BASIS.fullmatch(code):
                        raise ValueError("Invalid catalog code")
                    ids = [r["id"] for r in hybrid.exact_rows(db,row,code)]
                accepted=[]; rejected=defaultdict(int)
                for ident in ids:
                    raw=db.execute("SELECT * FROM entries WHERE id=?",(ident,)).fetchone()
                    if row.get("basis_edition") and draft.edition_key(row["basis_edition"])!=draft.edition_key(raw["edition"]):
                        rejected["edition"]+=1; continue
                    c=draft.assess(db,raw,row,evidence)
                    conflicts=[f for f in hybrid.CONFLICTS if c.get(f)]
                    if conflicts or not any(c.get(f) for f in hybrid.ELIGIBLE):
                        for f in conflicts or ["native_or_unit_ineligible"]:
                            rejected[f]+=1
                        continue
                    c["agent_query_reason"]=reason
                    added.setdefault(ident,c)
                    accepted.append(ident)
                traces.append(dict(query=text or code,reason=reason,accepted_ids=accepted,
                    retrieved=len(ids),rejected=dict(rejected)))
            # Put agent-targeted candidates first without deleting original
            # candidates or altering original work/quantity/measurement facts.
            row["candidates"]=list(added.values())+[c for i,c in old.items() if i not in added]
            row.setdefault("agent_refinements",[]).extend(traces)
    if core.digest(index)!=review["index_sha256"] or draft.native_evidence(probe,restored)[1]!=proof:
        raise ValueError("Sources changed during refinement")
    result["previous_packet_sha256"]=hybrid.digest_json(packet)
    return result

def assemble(packet, shards, allow_native_probe=False):
    """Combine independent source-group decisions, rejecting omissions/overlap."""
    binding=hybrid.digest_json(packet)
    choices={}; scope={}
    grouped=defaultdict(set)
    for row in packet["review"]["items"]:
        grouped[hybrid.source_key(row)].add(hybrid.key(row))
    for s in shards:
        if s.get("packet_sha256")!=binding:
            raise ValueError("Stale decision shard")
        if set(s["choices"])&set(choices) or set(s["scope"])&set(scope):
            raise ValueError("Overlapping decision shards")
        if not s["scope"] or set(s["scope"])-set(grouped):
            raise ValueError("Unknown or empty decision shard scope")
        if set(s["choices"])!=set().union(*(grouped[k] for k in s["scope"])):
            raise ValueError("Decision shard must contain complete source groups")
        choices.update(s["choices"]); scope.update(s["scope"])
    return hybrid.compile_plan(packet,dict(packet_sha256=binding,author="OPERIS agent workbench",
        choices=choices,scope=scope),allow_native_probe)

def main():
    p=argparse.ArgumentParser(description=__doc__)
    sub=p.add_subparsers(dest="cmd",required=True)
    view=sub.add_parser("view")
    for x in ("packet","output"):view.add_argument("--"+x,type=Path,required=True)
    view.add_argument("--source");view.add_argument("--limit",type=int,default=12)
    ref=sub.add_parser("refine")
    for x in ("packet","requests","index","permission","output"):
        ref.add_argument("--"+x,type=Path,required=True)
    exp=sub.add_parser("export")
    for x in ("packet","index","permission","pdf","ledger","plan","output","report"):
        exp.add_argument("--"+x,type=Path,required=True)
    exp.add_argument("--decisions",type=Path,action="append",required=True)
    exp.add_argument("--allow-native-probe",action="store_true")
    for cmd in (ref,exp):
        cmd.add_argument("--native-probe",type=Path)
        cmd.add_argument("--native-restored",type=Path)
    a=p.parse_args()
    packet=read(a.packet)
    if a.cmd=="view":
        draft.write_json(a.output,compact(packet,a.limit,a.source))
    elif a.cmd=="refine":
        obj=refine(packet,read(a.requests),a.index,a.permission,a.native_probe,a.native_restored)
        draft.write_json(a.output,obj)
        print(hybrid.digest_json(obj))
    else:
        if len({a.plan.resolve(),a.output.resolve(),a.report.resolve()})!=3 or any(
            x.exists() for x in (a.plan,a.output,a.report)):
            raise FileExistsError("Use distinct new output paths")
        plan=assemble(packet,[read(x) for x in a.decisions],a.allow_native_probe)
        draft.write_json(a.plan,plan)
        try:
            result=batch.run(a.index,a.pdf,a.ledger,a.permission,a.plan,a.output,a.report,
                probe=a.native_probe,restored=a.native_restored,allow_native_probe=a.allow_native_probe)
        except BaseException:
            a.plan.unlink(missing_ok=True)
            raise
        print(result["counts"],result["delivery_state"])

if __name__=="__main__":
    main()
