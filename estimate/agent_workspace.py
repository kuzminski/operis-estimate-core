"""Private, resumable agent job workspace. No LLM API key or service required.

Run from the checkout using python -m estimate.agent_workspace --job PATH ...
Agents make engineering choices; stages call the existing independent engines.
All job data stays outside Git. Each successful stage is an immutable revision.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from contextlib import closing, contextmanager
from pathlib import Path
from estimate import agent_core as core, agent_draft as draft
from estimate import agent_catalog_hybrid as hybrid, agent_workbench as workbench

REPO = Path(__file__).resolve().parents[1]
TOOLS = REPO / "tools" / "operis_v3"
SCHEMA = "operis.agent-workspace.v1"
ORDER = ("inspection", "catalog", "handoff", "reference_packet", "native", "technology", "donor_packet", "donor", "price_packet", "rates", "delivery")


def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write(path, obj):
    with Path(path).open("x", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=2, default=str)


def private(path):
    path = Path(path).resolve()
    if path == REPO or REPO in path.parents or any((p / ".git").exists() for p in (path, *path.parents)):
        raise ValueError("Private job and source files must be outside Git worktrees")
    return path


def file_record(path):
    path = private(path)
    if not path.is_file():
        raise FileNotFoundError(path)
    return dict(path=str(path), sha256=core.digest(path), bytes=path.stat().st_size)


def verify(rec):
    p = Path(rec["path"])
    if not p.is_file() or p.stat().st_size != rec["bytes"] or core.digest(p) != rec["sha256"]:
        raise ValueError("Input or revision changed: " + p.name)
    return p


def copy_input(path, dest):
    src = file_record(path)
    shutil.copyfile(src["path"], dest)
    if core.digest(dest) != src["sha256"] or core.digest(src["path"]) != src["sha256"]:
        raise ValueError("Source changed during copy")
    return dest


def native_tool(script, *args):
    # No shell interpolation, no network, no package install in a job.
    subprocess.run([sys.executable, str(TOOLS / script), *map(str, args)], cwd=REPO, check=True, stdout=sys.stderr)


def state_file(job):
    return job / "state.json"


def load(job):
    job = private(job)
    s = read(state_file(job))
    if s.get("schema") != SCHEMA or Path(s["job"]).resolve() != job:
        raise ValueError("Invalid or relocated workspace; initialize a new job")
    return s


def save(job, s):
    fd, name = tempfile.mkstemp(prefix=".state-", suffix=".json", dir=job)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(s, f, indent=2, ensure_ascii=False)
            f.flush()
            os.fsync(f.fileno())
        os.replace(name, state_file(job))
    finally:
        Path(name).unlink(missing_ok=True)


@contextmanager
def lock(job):
    job = private(job)
    if not job.is_dir():
        raise FileNotFoundError(job)
    path = job / ".write-lock"
    try:
        path.mkdir()
    except FileExistsError:
        raise RuntimeError("Job already has a writer (or stale lock); inspect before removing")
    try:
        yield
    finally:
        path.rmdir()


def input_path(s, name, optional=False):
    rec = s["inputs"].get(name)
    if optional and rec is None:
        return None
    if rec is None:
        raise ValueError("Missing job source: " + name)
    return verify(rec)


def artifact(s, stage, name):
    if stage not in s["active"]:
        raise ValueError("Run stage first: " + stage)
    return verify(s["active"][stage]["files"][name])


def check_active(s):
    # A revision never silently resumes against edited or substituted files.
    for stage in s["active"].values():
        for rec in stage["files"].values():
            verify(rec)


def init(job, pdf, index, permission, archive=None, profile=None, authorization=None,
         context=(), native_probe=None, native_reference=None):
    job = private(job)
    if bool(archive) != bool(profile) or (authorization and not archive):
        raise ValueError("Archive and profile must be supplied together")
    if bool(native_probe) != bool(native_reference):
        raise ValueError("Both native reference files required")
    inputs = {}
    for key, path in dict(pdf=pdf, index=index, permission=permission, archive=archive,
                          profile=profile, authorization=authorization,
                          native_probe=native_probe, native_reference=native_reference).items():
        if path is not None:
            inputs[key] = file_record(path)
    with closing(core.ro(index)) as db:
        draft.open_meta(db, permission, export=True)
        if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise ValueError("Index integrity failure")
    if native_probe:
        draft.native_evidence(native_probe, native_reference)
    if job.exists():
        raise FileExistsError(job)
    job.parent.mkdir(parents=True, exist_ok=True)
    job.mkdir()
    try:
        (job / "inputs").mkdir()
        (job / "runs").mkdir()
        (job / "decisions").mkdir()
        # Copy project documents and small policy files, reference large bases
        # by hash instead of duplicating them for every job.
        for key in ("pdf", "permission", "profile", "authorization", "native_probe", "native_reference"):
            if key in inputs:
                src = Path(inputs[key]["path"])
                dest = job / "inputs" / (key + src.suffix)
                copy_input(src, dest)
                inputs[key] = file_record(dest)
        for i, path in enumerate(context, 1):
            dest = job / "inputs" / ("context-%03d" % i + Path(path).suffix)
            copy_input(path, dest)
            inputs["context-%03d" % i] = file_record(dest)
        s = dict(schema=SCHEMA, job=str(job), inputs=inputs, active={}, history=[], sequence=0)
        save(job, s)
        with revision(job, "inspection") as (s, out):
            info = draft.inspect_pdf(input_path(s, "pdf"))
            write(out / "inspection.json", info)
            write(out / "ledger.template.json", dict(pdf_sha256=info["pdf_sha256"], author="",
                pages=[dict(page=p["page"], disposition="", expected_rows=None, reason="", rows=[])
                       for p in info["pages"]]))
    except BaseException:
        shutil.rmtree(job)
        raise
    return status(job)


@contextmanager
def revision(job, stage):
    job = private(job)
    with lock(job):
        s = load(job)
        check_active(s)
        # Bind every original source to its initial bytes. No external
        # dataset upload or provider API is performed by this workspace.
        for rec in s["inputs"].values():
            verify(rec)
        seq = s["sequence"] + 1
        final = job / "runs" / ("%04d-%s" % (seq, stage))
        if final.exists():
            raise FileExistsError("Orphan revision from interrupted commit; inspect before recovery: " + str(final))
        temp = Path(tempfile.mkdtemp(prefix=".stage-", dir=job / "runs"))
        try:
            yield s, temp
            for rec in s["inputs"].values():
                verify(rec)
            check_active(s)
            files = {}
            for f in sorted(temp.rglob("*")):
                if f.is_file():
                    rel = f.relative_to(temp).as_posix()
                    files[rel] = dict(file_record(f), path=str(final / rel))
            if not files:
                raise ValueError("Stage produced no files")
            temp.rename(final)
            entry = dict(sequence=seq, stage=stage, files=files)
            downstream = ORDER[ORDER.index(stage):]
            s["active"] = {k:v for k,v in s["active"].items() if k not in downstream}
            s["active"][stage] = entry
            s["history"].append(entry)
            s["sequence"] = seq
            save(job, s)
        except BaseException:
            shutil.rmtree(temp, ignore_errors=True)
            raise


def catalog_args(s):
    return (input_path(s,"index"),input_path(s,"pdf"),input_path(s,"permission"),
            input_path(s,"native_probe",True),input_path(s,"native_reference",True))


def prepare(job, ledger, dense_sidecar=None, embedding_model=None, reranker_model=None, device="cpu"):
    if bool(dense_sidecar) != bool(embedding_model):
        raise ValueError("Dense sidecar and embedding model must be supplied together")
    with revision(job, "catalog") as (s, out):
        index,pdf,permit,probe,reference = catalog_args(s)
        copy_input(ledger, out/"ledger.json")
        dense = reranker = None
        if dense_sidecar or reranker_model:
            from estimate.agent_catalog_models import DenseIndex, Reranker
            if dense_sidecar:
                dense = DenseIndex(private(dense_sidecar), index, private(embedding_model), device, permission=permit)
            if reranker_model:
                reranker = Reranker(private(reranker_model), device)
        review = draft.prepare(index,pdf,out/"ledger.json",permit,probe,reference,
                               candidate_provider=hybrid.Retriever(dense,reranker))
        if dense is not None and dense.index_sha256 != review["index_sha256"]:
            raise ValueError("Dense index changed")
        packet = dict(schema=hybrid.PACKET,review=review,
            models=dict(dense=dense.manifest if dense else None,reranker_sha256=reranker.fingerprint if reranker else None),
            state="CANDIDATES_ONLY_NOT_ENGINEERING_APPROVED")
        write(out/"packet.json",packet)
        write(out/"review.json",workbench.compact(packet))


def refine(job, requests):
    with revision(job, "catalog") as (s, out):
        index,_,permit,probe,reference = catalog_args(s)
        copy_input(artifact(s,"catalog","ledger.json"),out/"ledger.json")
        copy_input(requests,out/"requests.json")
        packet = workbench.refine(read(artifact(s,"catalog","packet.json")),
            read(out/"requests.json"),index,permit,probe,reference)
        write(out/"packet.json",packet)
        write(out/"review.json",workbench.compact(packet))


def export(job, decisions, allow_native_probe=False):
    from estimate.agent_catalog_batch import run
    with revision(job, "handoff") as (s, out):
        index,pdf,permit,probe,reference = catalog_args(s)
        packet = read(artifact(s,"catalog","packet.json"))
        ledger = artifact(s,"catalog","ledger.json")
        shards = []
        for i, path in enumerate(decisions,1):
            dest = out/("choices-%03d.json"%i)
            copy_input(path,dest)
            shards.append(read(dest))
        plan = workbench.assemble(packet,shards,allow_native_probe)
        write(out/"plan.json",plan)
        run(index,pdf,ledger,permit,out/"plan.json",out/"PROBA_INCOMPLETE_JOB.ath",out/"selection.json",
            probe=probe,restored=reference,allow_native_probe=allow_native_probe)


def reference_packet(job):
    with revision(job, "reference_packet") as (s,out):
        native_tool("native_reference_seed.py","packet",
            "--target",artifact(s,"handoff","PROBA_INCOMPLETE_JOB.ath"),
            "--selection",artifact(s,"handoff","selection.json"),
            "--probe",input_path(s,"native_probe"),"--reference",input_path(s,"native_reference"),
            "--output",out/"reference-packet.json")
        packet=read(out/"reference-packet.json")
        write(out/"reference-choices.template.json",dict(packet_sha256=hybrid.digest_json(packet),choices={}))


def scope_template(out,r):
    write(out/"scope.template.json",dict(draft_sha256=r["draft_sha256"],
        restored_sha256=r["restored_sha256"],positions={
            str(row["position_id"]):dict(required_materials=[],engineering_evidence=None)
            for row in r["rows"] if row["status"] in ("RMS_OBSERVED","RMS_OBSERVED_PERCENT_REVIEW")}))


def seed_rms(job, choices):
    with revision(job, "native") as (s,out):
        copy_input(choices,out/"reference-choices.json")
        native_tool("native_reference_seed.py","seed",
            "--target",artifact(s,"handoff","PROBA_INCOMPLETE_JOB.ath"),
            "--selection",artifact(s,"handoff","selection.json"),
            "--probe",input_path(s,"native_probe"),"--reference",input_path(s,"native_reference"),
            "--packet",artifact(s,"reference_packet","reference-packet.json"),
            "--choices",out/"reference-choices.json",
            "--output",out/"PROBA_REFERENCE_RMS_JOB.ath","--report",out/"reference-seed.json")
        r=read(out/"reference-seed.json")
        write(out/"native-origin.json",dict(origin=r["origin"],ath_sha256=r["ath_sha256"],
            seeded_positions=r["seeded_positions"],native_ui_acceptance="REQUIRED"))
        write(out/"native-audit.json",r["native_audit"])
        scope_template(out,r["native_audit"])


def restored_artifact(s):
    name="PROBA_REFERENCE_RMS_JOB.ath" if "PROBA_REFERENCE_RMS_JOB.ath" in s["active"]["native"]["files"] else "restored.ath"
    return artifact(s,"native",name)


def attach_native(job, restored):
    with revision(job, "native") as (s,out):
        original = artifact(s,"handoff","PROBA_INCOMPLETE_JOB.ath")
        copy_input(restored,out/"restored.ath")
        native_tool("audit_catalog_handoff.py","--draft",original,"--restored",out/"restored.ath",
                    "--report",out/"native-audit.json")
        r = read(out/"native-audit.json")
        write(out/"native-origin.json",dict(origin="OPERATOR_SUPPLIED_ATH_OBSERVATION",ath_sha256=r["restored_sha256"],native_ui_acceptance="NOT_INDEPENDENTLY_OBSERVED"))
        scope_template(out,r)


def technology_defaults(job, db, expected_sha, requests, source_dir=None):
    """Use only the BOQ ledger for source text; context is separately linked."""
    from estimate.agent_technology_defaults import run
    with revision(job,"technology") as (s,out):
        rec=file_record(db)
        if rec["sha256"]!=expected_sha.lower():
            raise ValueError("Donor database SHA mismatch")
        ledger=read(artifact(s,"catalog","ledger.json"))
        source={}
        for page in ledger["pages"]:
            for row in page.get("rows",[]):
                ident=str(page["page"])+":"+row["locator"]
                if ident in source:
                    raise ValueError("Duplicate BOQ source locator")
                source[ident]=row["description"]
        copy_input(requests,out/"requests.json")
        bound=[]
        for req in read(out/"requests.json"):
            if set(req)-{"source_locator","parameter","context_locator"}:
                raise ValueError("Technology requests must refer to ledger rows, not free text")
            ident=req["source_locator"]
            context=req.get("context_locator")
            if ident not in source or (context is not None and context not in source):
                raise ValueError("Unknown BOQ source/context locator")
            bound.append(dict(source_locator=ident,source_text=source[ident],parameter=req["parameter"],
                context_locator=context,context_text=source[context] if context is not None else ""))
        if source_dir is not None:
            source_dir=private(source_dir)
            for p in source_dir.iterdir():
                if p.is_file():private(p)
        report=run(verify(rec),expected_sha,bound,source_dir)
        verify(rec)
        report["ledger_sha256"]=core.digest(artifact(s,"catalog","ledger.json"))
        write(out/"technology.json",report)


def donor_target(s):
    if "native" in s["active"]:
        return restored_artifact(s)
    return artifact(s,"handoff","PROBA_INCOMPLETE_JOB.ath")


def donor_packet(job, db, expected_sha, queries=None, limit=8, price_queries=None):
    from estimate.agent_donor_v2 import packet
    with revision(job,"donor_packet") as (s,out):
        rec=file_record(db)
        if rec["sha256"]!=expected_sha.lower():
            raise ValueError("Donor database SHA mismatch")
        q=None
        if queries is not None:
            copy_input(queries,out/"queries.json")
            q=read(out/"queries.json")
        target=donor_target(s)
        config=None; archive=None
        if price_queries is not None:
            copy_input(price_queries,out/"price-resource-queries.json")
            archive=input_path(s,"archive")
            profile=read(input_path(s,"profile"))
            config=dict(archive_sha256=core.digest(archive),folder=profile["folder"],
                period_suffix=profile["period_suffix"],queries=read(out/"price-resource-queries.json"))
        result=packet(verify(rec),target,expected_sha,limit,q,price_archive=archive,price_config=config,recipe_context=True)
        verify(rec)
        write(out/"database.json",rec)
        write(out/"donor-packet.json",result)
        write(out/"donor-choices.template.json",dict(packet_sha256=core.digest(out/"donor-packet.json"),
            target_sha256=core.digest(target),choices={}))


def apply_donors(job, choices, source_dir):
    from estimate.agent_donor_apply import apply
    with revision(job,"donor") as (s,out):
        source_dir=private(source_dir)
        for p in source_dir.iterdir():
            if p.is_file():private(p)
        rec=read(artifact(s,"donor_packet","database.json"))
        copy_input(choices,out/"donor-choices.json")
        target=donor_target(s)
        packet_path=artifact(s,"donor_packet","donor-packet.json")
        decision=read(out/"donor-choices.json")
        technology=artifact(s,"technology","technology.json") if "technology" in s["active"] else None
        assumptions={}
        technology_rows={(r["source_locator"],r["parameter"]):r for r in read(technology)["rows"]} if technology else {}
        selection=read(artifact(s,"handoff","selection.json"))
        source_by_position={str(r["ath_position"]):str(r["page"])+":"+r.get("measurement",{}).get("source_locator",r["locator"]) for r in selection["rows"]}
        for ident,choice in decision["choices"].items():
            chosen=choice.get("technology_assumptions",[])
            if not isinstance(chosen,list):
                raise ValueError("Invalid technology assumption list")
            if chosen and (not technology or decision.get("technology_report_sha256")!=core.digest(technology)):
                raise ValueError("Technology assumptions must bind active technology report")
            seen=set()
            for item in chosen:
                key=(source_by_position.get(ident),item["parameter"])
                row=technology_rows.get(key)
                if (key in seen or not row or row["status"]!="HISTORICAL_MAJORITY_SCENARIO"
                    or item["value"]!=row["value"] or not isinstance(item.get("reason"),str) or not item["reason"].strip()):
                    raise ValueError("Technology assumption must match a majority for this BOQ row")
                seen.add(key)
            if chosen:
                assumptions[ident]=chosen
        data,report=apply(verify(rec),target,rec["sha256"],packet_path,
            out/"donor-choices.json",source_dir,price_archive=input_path(s,"archive") if "price_resources" in read(packet_path) else None)
        verify(rec)
        if core.digest(target)!=report["target_sha256"]:
            raise ValueError("Donor target changed")
        with (out/"PROBA_DONOR_JOB.ath").open("xb") as f:f.write(data)
        if core.digest(out/"PROBA_DONOR_JOB.ath")!=report["output_sha256"]:
            raise ValueError("Donor output digest mismatch")
        if technology:
            report["technology_report_sha256"]=core.digest(technology)
        report["technology_assumptions"]=assumptions
        write(out/"donor-report.json",report)
        template=dict(draft_sha256=selection["ath_sha256"],
            restored_sha256=report["output_sha256"],donor_report_sha256=core.digest(out/"donor-report.json"),
            positions={str(r["ath_position"]):dict(scope_complete=False,reason="",required_materials=[],scope_completion_reason="") for r in selection["rows"]})
        write(out/"scope.template.json",template)
        from estimate.agent_completion import scope_from_trace
        write(out/"scope.agent.json",scope_from_trace(template,report))


def pricing_target(s):
    if "donor" in s["active"]:
        return artifact(s,"donor","PROBA_DONOR_JOB.ath")
    return restored_artifact(s)


def price_packet(job):
    with revision(job,"price_packet") as (s,out):
        native_tool("agent_price_workflow.py","packet","--ath",pricing_target(s),
            "--archive",input_path(s,"archive"),"--profile",input_path(s,"profile"),
            "--output",out/"price-packet.json")
        packet = read(out/"price-packet.json")
        write(out/"price-choices.template.json",dict(packet_sha256=hybrid.digest_json(packet),choices={}))


def resolve_prices(job, decisions, authorization=None):
    with revision(job,"rates") as (s,out):
        copy_input(decisions,out/"price-choices.json")
        copy_input(authorization or input_path(s,"authorization"),out/"authorization.json")
        decision_path=out/"price-choices.json"
        if "donor" in s["active"]:
            from estimate.agent_price_resources import carried_price_choices
            packet=read(artifact(s,"price_packet","price-packet.json"))
            donor=read(artifact(s,"donor","donor-report.json"))
            if any(r.get("identity_provenance",{}).get("source")=="SEKOCENBUD_DBF" for t in donor["trace"] for r in t["resources"]):
                decisions=read(decision_path)
                carried=carried_price_choices(donor,packet,read(out/"authorization.json"))
                added={k:v for k,v in carried.items() if k not in decisions["choices"]}
                effective=dict(decisions,choices={**added,**decisions["choices"]})
                decision_path=out/"effective-price-choices.json"
                write(decision_path,effective)
                write(out/"carried-prices.json",dict(refs=sorted(added),production_approved=False))
        native_tool("agent_price_workflow.py","resolve","--ath",pricing_target(s),
            "--archive",input_path(s,"archive"),"--packet",artifact(s,"price_packet","price-packet.json"),
            "--authorization",out/"authorization.json","--decisions",decision_path,
            "--book",out/"price-book.json","--library",out/"rates.json","--report",out/"price-report.json")


def deliver(job, scope, quotes=None, report_only=False):
    with revision(job,"delivery") as (s,out):
        copy_input(scope,out/"scope.json")
        # A second native restoration invalidates the scope review, even if
        # its catalogue basis and draft SHA happen to be unchanged.
        restored = pricing_target(s)
        if read(out/"scope.json").get("restored_sha256") != core.digest(restored):
            raise ValueError("Scope must bind the actual restored ATH")
        rates = read(artifact(s,"rates","rates.json"))
        if quotes:
            copy_input(quotes,out/"quotes.json")
            for r in read(out/"quotes.json")["resources"]:
                if r not in rates["resources"]:
                    rates["resources"].append(r)
        write(out/"combined-rates.json",rates)
        if "donor" in s["active"]:
            native_tool("agent_scenario_delivery.py","--source",restored,
                "--donor-report",artifact(s,"donor","donor-report.json"),
                "--selection",artifact(s,"handoff","selection.json"),
                "--library",out/"combined-rates.json","--scope",out/"scope.json",
                "--profile",input_path(s,"profile"),"--output-dir",out)
            result=read(out/"delivery.json")
            from estimate.agent_completion import completion_queue
            queue=completion_queue(result,read(out/"scenario-pricing.json"),
                read(artifact(s,"price_packet","price-packet.json")))
            write(out/"completion-queue.json",queue)
            # Working estimate, not final financial certification. Keep the
            # original unpriced full-scope file and exact independent result.
            if not report_only and result["priced_positions"]>0:
                native_tool("scenario_ath_probe.py","--source",out/result["full_handoff"],
                    "--book",out/"scenario-book.json","--delivery",out/"delivery.json",
                    "--output",out/"PROBA_MIXED_WORKING.ath","--report",out/"mixed-ath-report.json")
                mixed=read(out/"mixed-ath-report.json")
                if core.digest(out/"PROBA_MIXED_WORKING.ath")!=mixed["output_sha256"]:
                    raise ValueError("Mixed working ATH digest mismatch")
                primary="PROBA_MIXED_WORKING.ath"
            else:
                primary=result["full_handoff"]
            write(out/"working-handoff.json",dict(schema="operis.working-handoff.v1",
                primary_ath=primary,sha256=core.digest(out/primary),
                unpriced_ath=result["full_handoff"],valuation_csv="scenario-valuation.csv",
                priced_positions=result["priced_positions"],total_positions=result["total_positions"],
                partial_net=result["partial_net"],project_total=None,
                review_tasks=result["tasks"],completion_queue="completion-queue.json",production_approved=False,
                native_financial_parity="OPEN_NONBLOCKING_FOR_WORKING_DRAFT",
                calibration_note="Owner accepts the observed 0.01 PLN difference in the D fixture for development; no general rounding tolerance is established.",
                mixed_export=primary=="PROBA_MIXED_WORKING.ath",report_only_requested=report_only))
            return
        native_tool("agent_delivery.py","--draft",artifact(s,"handoff","PROBA_INCOMPLETE_JOB.ath"),
            "--draft-report",artifact(s,"handoff","selection.json"),"--restored",restored,
            "--library",out/"combined-rates.json","--scope",out/"scope.json",
            "--profile",input_path(s,"profile"),"--origin",artifact(s,"native","native-origin.json"),"--output-dir",out)


def finish_working(job, decisions=None, scope=None, quotes=None, report_only=None):
    """Resume the donor workflow using already recorded decisions.

    Each underlying stage commits atomically; the entire multi-stage call
    is deliberately resumable rather than one transaction. Explicit prior
    scope/quotes and price choices are never silently discarded.
    """
    s=load(job);check_active(s)
    for rec in s["inputs"].values():verify(rec)
    if "donor" not in s["active"]:raise ValueError("Apply donor decisions first")
    active=s["active"]
    if "delivery" in active:
        if decisions is None and scope is None and quotes is None and report_only is None:
            return status(job)
        if scope is None:scope=artifact(s,"delivery","scope.json")
        if quotes is None and "quotes.json" in active["delivery"]["files"]:
            quotes=artifact(s,"delivery","quotes.json")
        if report_only is None:
            h=read(artifact(s,"delivery","working-handoff.json"))
            # A zero-priced output is not evidence that report-only was requested.
            report_only=h.get("report_only_requested",False)
    if scope is None:
        scope=artifact(s,"donor","scope.agent.json")
    # Preflight the scope against the actual donor revision before writes.
    spec=read(private(scope))
    if (spec.get("restored_sha256")!=core.digest(pricing_target(s)) or
        spec.get("donor_report_sha256")!=core.digest(artifact(s,"donor","donor-report.json")) or
        spec.get("draft_sha256")!=read(artifact(s,"handoff","selection.json"))["ath_sha256"]):
        raise ValueError("Scope must bind active donor and handoff")
    if decisions is not None:private(decisions)
    if quotes is not None:private(quotes)
    if "price_packet" not in active:
        price_packet(job)
        s=load(job);check_active(s)
    if decisions is not None or "rates" not in s["active"]:
        decisions=decisions or artifact(s,"price_packet","price-choices.template.json")
        resolve_prices(job,decisions)
    deliver(job,scope,quotes,bool(report_only))
    return status(job)


def status(job):
    job = private(job)
    s = load(job)
    check_active(s)
    for rec in s["inputs"].values():
        verify(rec)
    a = s["active"]
    latest = next((k for k in reversed(ORDER) if k in a),None)
    next_action = dict(inspection="READ_PDF_AND_WRITE_LEDGER",catalog="REVIEW_REFINE_OR_EXPORT",
        handoff="TECHNOLOGY_DEFAULTS_OR_DONOR_PACKET_OR_NATIVE_RESTORE",reference_packet="CHOOSE_REFERENCE_RMS_OR_RESTORE_IN_NORMA",native="REVIEW_NATIVE_RMS_OR_DONOR_PACKET_OR_PREPARE_PRICES",
        technology="REVIEW_HISTORICAL_DEFAULTS_AND_PREPARE_DONORS",donor_packet="CHOOSE_DONOR_VARIANTS",donor="REVIEW_SCENARIO_RMS_AND_PREPARE_PRICES",
        price_packet="CHOOSE_RESOURCE_PRICES",rates="WRITE_SCOPE_AND_DELIVER",
        delivery="REVIEW_OUTPUT_IN_NORMA_AND_RESOLVE_EXCEPTIONS").get(latest)
    result = dict(job=str(job),active_stage=latest,next_action=next_action,
        inputs={k:v["path"] for k,v in s["inputs"].items()},
        artifacts={k:{n:r["path"] for n,r in v["files"].items()} for k,v in a.items()},
        revisions=len(s["history"]),production_approved=False)
    if "handoff" in a:
        r=read(artifact(s,"handoff","selection.json"))
        result["catalog"]={k:r[k] for k in ("counts","source_rows","catalog_coverage","delivery_state")}
    if "native" in a:
        result["native"]=read(artifact(s,"native","native-audit.json"))["counts"]
        result["native_origin"]=read(artifact(s,"native","native-origin.json"))
    if "technology" in a:
        report=read(artifact(s,"technology","technology.json"))
        result["technology"]={k:report[k] for k in ("policy","width_proxy_observations")}
    if "donor" in a:
        report=read(artifact(s,"donor","donor-report.json"))
        result["donor"]={k:report[k] for k in ("positions","rms_positions","new_rms_positions","modes","production_approved")}
    if "delivery" in a:
        r=read(artifact(s,"delivery","delivery.json"))
        result["delivery"]={k:r[k] for k in ("state","priced_positions","total_positions","net","task_counts")}
        if "scenario_net" in r:result["delivery"].update(scenario_net=r["scenario_net"],partial_net=r["partial_net"])
        if "completion-queue.json" in a["delivery"]["files"]:
            q=read(artifact(s,"delivery","completion-queue.json"))
            result["completion"]=q["counts"]
        if "working-handoff.json" in a["delivery"]["files"]:
            h=read(artifact(s,"delivery","working-handoff.json"))
            result["working_handoff"]={**h,"primary_ath":str(artifact(s,"delivery",h["primary_ath"]))}
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--job",type=Path,required=True)
    sub=p.add_subparsers(dest="command",required=True)
    i=sub.add_parser("init")
    for x in ("pdf","index","permission"):i.add_argument("--"+x,type=Path,required=True)
    for x in ("archive","profile","authorization","native-probe","native-reference"):i.add_argument("--"+x,type=Path)
    i.add_argument("--context",type=Path,action="append",default=[])
    sub.add_parser("status")
    prep=sub.add_parser("prepare");prep.add_argument("--ledger",type=Path,required=True)
    for x in ("dense-sidecar","embedding-model","reranker-model"):prep.add_argument("--"+x,type=Path)
    prep.add_argument("--device",default="cpu")
    v=sub.add_parser("view");v.add_argument("--source");v.add_argument("--limit",type=int,default=12)
    sub.add_parser("refine").add_argument("--requests",type=Path,required=True)
    e=sub.add_parser("export");e.add_argument("--decisions",type=Path,action="append",required=True)
    e.add_argument("--allow-native-probe",action="store_true")
    sub.add_parser("reference-packet")
    sub.add_parser("seed-rms").add_argument("--choices",type=Path,required=True)
    sub.add_parser("attach-native").add_argument("--restored",type=Path,required=True)
    t=sub.add_parser("technology-defaults")
    for x in ("db","requests"):t.add_argument("--"+x,type=Path,required=True)
    t.add_argument("--sha256",required=True);t.add_argument("--source-dir",type=Path)
    dp=sub.add_parser("donor-packet");dp.add_argument("--db",type=Path,required=True);dp.add_argument("--sha256",required=True)
    dp.add_argument("--queries",type=Path);dp.add_argument("--limit",type=int,default=8);dp.add_argument("--price-queries",type=Path)
    da=sub.add_parser("apply-donors");da.add_argument("--choices",type=Path,required=True);da.add_argument("--source-dir",type=Path,required=True)
    sub.add_parser("price-packet")
    q=sub.add_parser("resolve-prices");q.add_argument("--decisions",type=Path,required=True)
    q.add_argument("--authorization",type=Path)
    d=sub.add_parser("deliver");d.add_argument("--scope",type=Path,required=True)
    d.add_argument("--quotes",type=Path)
    d.add_argument("--report-only",action="store_true",help="Keep donor ATH unpriced even when scenario valuation is available")
    f=sub.add_parser("finish-working",help="Resume donor valuation from recorded decisions")
    f.add_argument("--decisions",type=Path);f.add_argument("--scope",type=Path)
    f.add_argument("--quotes",type=Path);f.add_argument("--report-only",action=argparse.BooleanOptionalAction,default=None)
    a=p.parse_args();job=private(a.job)
    if a.command=="init":
        init(job,a.pdf,a.index,a.permission,a.archive,a.profile,a.authorization,a.context,a.native_probe,a.native_reference)
    elif a.command=="prepare":
        prepare(job,a.ledger,a.dense_sidecar,a.embedding_model,a.reranker_model,a.device)
    elif a.command=="view":
        s=load(job);check_active(s)
        print(json.dumps(workbench.compact(read(artifact(s,"catalog","packet.json")),a.limit,a.source),ensure_ascii=False,indent=2))
        return
    elif a.command=="refine":refine(job,a.requests)
    elif a.command=="export":export(job,a.decisions,a.allow_native_probe)
    elif a.command=="reference-packet":reference_packet(job)
    elif a.command=="seed-rms":seed_rms(job,a.choices)
    elif a.command=="attach-native":attach_native(job,a.restored)
    elif a.command=="technology-defaults":technology_defaults(job,a.db,a.sha256,a.requests,a.source_dir)
    elif a.command=="donor-packet":donor_packet(job,a.db,a.sha256,a.queries,a.limit,a.price_queries)
    elif a.command=="apply-donors":apply_donors(job,a.choices,a.source_dir)
    elif a.command=="price-packet":price_packet(job)
    elif a.command=="resolve-prices":resolve_prices(job,a.decisions,a.authorization)
    elif a.command=="deliver":deliver(job,a.scope,a.quotes,a.report_only)
    elif a.command=="finish-working":finish_working(job,a.decisions,a.scope,a.quotes,a.report_only)
    print(json.dumps(status(job),ensure_ascii=False,indent=2))


if __name__=="__main__":
    main()
