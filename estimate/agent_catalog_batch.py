"""Headless, permission-bound catalog ATH handoff in one invocation.

Selections are explicit engineering proposals keyed by the derived source
locator. They never masquerade as bases printed in the source BOQ.
"""
import argparse
import hashlib
import json
from contextlib import closing
from pathlib import Path
from estimate import agent_core as core
from estimate import agent_draft as draft
from estimate import agent_catalog_rank as rank


def run(index,pdf,ledger,permit,plan,output,report,*,probe=None,restored=None,title="OPERIS - katalogowa proba",auto=False,allow_native_probe=False):
    if not output.name.startswith("PROBA_INCOMPLETE_") or output.suffix.lower()!=".ath":
        raise ValueError("Use PROBA_INCOMPLETE_*.ath until native acceptance")
    if len({output.resolve(),report.resolve()})!=2 or output.exists() or report.exists():
        raise FileExistsError("Output and report must be distinct new paths")
    # Explicit plans need fresh source/units and selected-ID validation,
    # not a second exhaustive retrieval. Auto mode still needs candidates.
    review=draft.prepare(index,pdf,ledger,permit,probe,restored,
                         candidate_provider=None if auto else lambda db,row,evidence: [])
    if auto:
        if plan is not None:raise ValueError("Automatic plan must not override explicit plan")
        proposed=rank.propose_decisions(review,allow_native_probe=allow_native_probe)
        p=dict(author=proposed["author"],pdf_sha256=review["pdf_sha256"],
            transcription_sha256=review["transcription_sha256"],choices={
                str(row["page"])+":"+row["locator"]:proposed["choices"][row["id"]]
                for row in review["items"]})
        plan_hash=hashlib.sha256(core.canonical(p)).hexdigest()
    else:
        if plan is None:raise ValueError("Supply plan or --auto")
        plan_hash=core.digest(plan);p=draft.read_json(plan)
    if p.get("pdf_sha256")!=review["pdf_sha256"] or p.get("transcription_sha256")!=review["transcription_sha256"]:
        raise ValueError("Plan belongs to a different source or ledger")
    if not isinstance(p.get("choices"),dict):
        raise ValueError("Explicit plan choices required")
    # Use original locator for ordinary rows and generated locator for derived
    # rows. Page number prevents accidental cross-page reuse.
    by_key={str(r["page"])+":"+r["locator"]:r for r in review["items"]}
    if len(by_key)!=len(review["items"]) or set(p["choices"])!=set(by_key):
        raise ValueError("Plan must cover each resulting source locator exactly once")
    agent_scope=None
    if p.get("schema")=="operis.hybrid-plan.v1":
        from estimate.agent_catalog_hybrid import validate_plan
        agent_scope=validate_plan(review,p)
    decisions=dict(author=core.field(p["author"]),review_sha256=hashlib.sha256(core.canonical(review)).hexdigest(),
                   choices={r["id"]:p["choices"][k] for k,r in by_key.items()})
    evidence,proof=draft.native_evidence(probe,restored)
    if proof!=review["native_reference"]:
        raise ValueError("Native reference changed")
    with closing(core.ro(index)) as db:
        draft.open_meta(db,permit,export=True)
        if agent_scope is not None:
            from estimate.agent_catalog_hybrid import CONFLICTS
            for k,row in by_key.items():
                choice=p["choices"][k]
                if choice["action"]=="defer":continue
                raw=db.execute("SELECT * FROM entries WHERE id=?",(choice["candidate_id"],)).fetchone()
                if raw is None:
                    raise ValueError("Unknown hybrid candidate: "+k)
                assessed=draft.assess(db,raw,row,evidence)
                if any(assessed.get(flag) for flag in CONFLICTS):
                    raise ValueError("Independent hybrid conflict check failed: "+k)
        data,rr=draft.render_draft(db,review,decisions,title,evidence)
    for f,k in ((index,"index_sha256"),(pdf,"pdf_sha256"),(ledger,"transcription_sha256")):
        if core.digest(f)!=review[k]:
            raise ValueError("Source changed during handoff")
    if not auto and plan_hash!=core.digest(plan):
        raise ValueError("Choice plan changed")
    rr["plan_sha256"]=plan_hash
    if agent_scope is not None:
        rr["agent_scope_graph"]=agent_scope
        rr["agent_scope_coverage"]=sum(x["complete"] for x in agent_scope.values())/len(agent_scope)
        rr["agent_scope_state"]="AGENT_PROPOSED_NOT_ENGINEERING_APPROVED"
    rr["coverage_by_source"]={}
    for r in rr["rows"]:
        key=str(r["page"])+":"+r.get("measurement",{}).get("source_locator",r["locator"])
        rr["coverage_by_source"].setdefault(key,[]).append(r["status"])
    rr["fully_catalog_assigned_source_rows"]=sum(all(s!="UNRESOLVED_PLACEHOLDER" for s in v)
        for v in rr["coverage_by_source"].values())
    rr["source_rows"]=len(rr["coverage_by_source"])
    rr["native_acceptance"]="REQUIRED"
    rr["automatic_plan"]=p if auto else None
    rr["catalog_coverage"]=rr["fully_catalog_assigned_source_rows"]/rr["source_rows"]
    rr["catalog_coverage_gate"]="PASS" if rr["catalog_coverage"]>=0.9 else "INCOMPLETE"
    rr["unresolved_queue"]=[dict(ath_position=x["ath_position"],locator=x["locator"],
        description=x["description"],reason=x["reason"],candidate=x["candidate"]) for x in rr["rows"]
        if x["status"]=="UNRESOLVED_PLACEHOLDER"]
    rr["delivery_state"]="CATALOG_RESTORE_REQUIRED" if rr["catalog_coverage_gate"]=="PASS" else "CATALOG_SELECTION_REQUIRED"
    if agent_scope is not None and not all(x["complete"] for x in agent_scope.values()):
        rr["delivery_state"]="AGENT_SCOPE_REVIEW_REQUIRED" if rr["catalog_coverage_gate"]=="PASS" else "CATALOG_SELECTION_REQUIRED"
    with output.open("xb") as f:
        try: f.write(data)
        except Exception:
            f.close();output.unlink(missing_ok=True);raise
    try: draft.write_json(report,rr)
    except Exception:
        output.unlink(missing_ok=True);raise
    return rr


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    for key in ("index","pdf","ledger","permission","output","report"):
        parser.add_argument("--"+key,type=Path,required=True)
    g=parser.add_mutually_exclusive_group(required=True)
    g.add_argument("--plan",type=Path)
    g.add_argument("--auto",action="store_true")
    parser.add_argument("--allow-native-probe",action="store_true")
    parser.add_argument("--native-probe",type=Path)
    parser.add_argument("--native-restored",type=Path)
    parser.add_argument("--title",default="OPERIS - katalogowa proba")
    a=parser.parse_args()
    rr=run(a.index,a.pdf,a.ledger,a.permission,a.plan,a.output,a.report,
           probe=a.native_probe,restored=a.native_restored,title=a.title,auto=a.auto,allow_native_probe=a.allow_native_probe)
    print(json.dumps({k:rr[k] for k in ("counts","source_rows","fully_catalog_assigned_source_rows","native_acceptance")},ensure_ascii=False))


if __name__=="__main__":
    main()
