"""Opt-in agent-operated retrieval and scope planning, not engineering approval.

No model download, invented catalog IDs, probability claims or native RMS
inference. The legacy exporter still independently validates every choice.
"""
import argparse
import hashlib
import math
from collections import defaultdict
from pathlib import Path
from estimate import agent_core as core
from estimate import agent_draft as draft
from estimate import agent_catalog_rank as legacy
from estimate import engineering_semantics as semantics

PACKET = "operis.hybrid-packet.v1"
PLAN = "operis.hybrid-plan.v1"
CONFLICTS = ("dimension_conflict", "material_conflict", "action_conflict",
             "cable_conflict", "semantic_conflicts")
ELIGIBLE = ("draft_eligible", "source_basis_eligible",
            "inferred_basis_review_eligible", "experimental_probe_eligible")


def digest_json(value):
    return hashlib.sha256(core.canonical(value)).hexdigest()


def key(row):
    return str(row["page"]) + ":" + row["locator"]


def source_key(row):
    return str(row["page"]) + ":" + row.get("measurement", {}).get(
        "source_locator", row["locator"])


def intent(row):
    """Typed evidence, not a guessed specification. DN and OD stay distinct."""
    text = row["description"]
    dimensions = semantics.typed_diameters(text)
    roles, tags = semantics.profile(text)
    return dict(operation=key(row), source=source_key(row), description=text,
                quantity=row["quantity"], unit=row["unit"], roles=sorted(roles),
                tags=sorted(tags),
                explicit_dn=sorted(dimensions.get("DN",set())),
                explicit_od=sorted(dimensions.get("OD",set())),
                other_diameter_mentions=sorted(draft.diameters(text)),
                cable_sections=sorted(legacy.cable_sections(text)),
                source_basis=row.get("basis_code", ""),
                source_edition=row.get("basis_edition", ""),
                measurement=row.get("measurement", {}),
                inferred_facts=[], status="EXTRACTED_SIGNALS_NOT_SCOPE_APPROVAL")


def rrf(channels, constant=60):
    """Fuse ranks, not incomparable lexical/vector scores."""
    scores = defaultdict(float)
    for ids in channels.values():
        for i, ident in enumerate(dict.fromkeys(ids), 1):
            scores[ident] += 1 / (constant + i)
    return sorted(scores, key=lambda x: (-scores[x], x)), dict(scores)


def exact_rows(db, row, code):
    units = legacy.unit_keys(row["unit"])
    placeholders = ",".join("?" for _ in units)
    return db.execute("SELECT id FROM entries WHERE code_key=? AND unit_key IN (" +
                      placeholders + ") ORDER BY id", (core.norm(code), *units)).fetchall()


def lexical_routes(db, row, limit=80):
    units = legacy.unit_keys(row["unit"])
    placeholders = ",".join("?" for _ in units)
    words = sorted(core.words(row["description"]))[:40]
    if not words:
        return []
    terms = ['"' + w + '"' for w in words]
    stems = ['"' + (w[:5] if w.isalpha() and len(w)>6 else w) + '"' +
             ('*' if w.isalpha() and len(w)>6 else '') for w in words]
    queries = list(dict.fromkeys(semantics.queries(row["description"]) +
                                  [" AND ".join(stems), " OR ".join(terms), " OR ".join(stems)]))
    channels = {}
    for i, q in enumerate(queries):
        hits = db.execute("SELECT e.id FROM search JOIN entries e ON e.id=search.id "
                          "WHERE search MATCH ? AND e.unit_key IN (" + placeholders +
                          ") ORDER BY bm25(search),e.id LIMIT ?", (q, *units, limit))
        channels[str(i)] = [x["id"] for x in hits]
    return rrf(channels)[0][:limit]


def hierarchy_rows(db, row, seed_ids, limit=40):
    """Code/table siblings only. Flat source index has no chapter prose."""
    units = legacy.unit_keys(row["unit"])
    placeholders = ",".join("?" for _ in units)
    prefixes = set()
    for ident in seed_ids[:12]:
        hit = db.execute("SELECT code FROM entries WHERE id=?", (ident,)).fetchone()
        m = core.BASIS.fullmatch(hit["code"]) if hit else None
        if m:
            prefixes.add(core.norm(m[1] + " " + m[2] + " " + m[3].split("-")[0] + "-"))
    found = {}
    for p in sorted(prefixes):
        for hit in db.execute("SELECT id,description FROM entries WHERE code_key>=? AND code_key<? "
                              "AND unit_key IN (" + placeholders + ") ORDER BY code_key,id LIMIT 250",
                              (p, p + "\uffff", *units)):
            found[hit["id"]] = legacy.lexical_score(row["description"], hit["description"])
    return sorted(found, key=lambda x: (-found[x], x))[:limit]


def query_text(row):
    # Context helps distinguish work, but quantities are not model-generated.
    return row["description"] + " | jednostka: " + row["unit"]


def candidate_text(c):
    return " | ".join(str(c.get(x, "")) for x in ("description", "raw_unit", "code", "edition"))


class Retriever:
    def __init__(self, dense=None, reranker=None):
        self.dense, self.reranker = dense, reranker

    def __call__(self, db, row, evidence):
        channels = {}
        if row.get("basis_code"):
            # Printed basis takes priority; do not silently substitute it.
            channels["source_basis"] = [x["id"] for x in exact_rows(db, row, row["basis_code"])]
        else:
            channels["bm25"] = lexical_routes(db, row)
            if self.dense is not None:
                channels["dense"] = self.dense.search(query_text(row), legacy.unit_keys(row["unit"]), 80)
            if row.get("search_code"):
                channels["agent_hint"] = [x["id"] for x in exact_rows(db, row, row["search_code"])][:20]
            seeds = rrf(channels)[0]
            channels["code_table"] = hierarchy_rows(db, row, seeds)
        union, scores = rrf(channels)
        candidates = []
        rejected = defaultdict(int)
        for ident in union:
            raw = db.execute("SELECT * FROM entries WHERE id=?", (ident,)).fetchone()
            if raw is None:
                raise ValueError("Retrieval returned ID outside bound index")
            if row.get("basis_edition") and draft.edition_key(row["basis_edition"]) != draft.edition_key(raw["edition"]):
                rejected["edition"] += 1
                continue
            c = draft.assess(db, raw, row, evidence)
            conflicts = [flag for flag in CONFLICTS if c.get(flag)]
            if conflicts:
                for flag in conflicts:
                    rejected[flag] += 1
                continue
            if not any(c.get(flag) for flag in ELIGIBLE):
                rejected["native_or_unit_ineligible"] += 1
                continue
            c.update(retrieval_score=scores[ident],
                     retrieval_channels=[k for k, ids in channels.items() if ident in ids],
                     lexical_score=legacy.lexical_score(row["description"], c["description"]),
                     exact_description=core.norm(row["description"])==core.norm(c["description"]))
            candidates.append(c)
        filtered = [c["id"] for c in candidates]
        if self.reranker is not None and candidates:
            values = list(self.reranker.score(query_text(row), [candidate_text(c) for c in candidates]))
            if len(values) != len(candidates) or any(not math.isfinite(float(x)) for x in values):
                raise ValueError("Invalid reranker response")
            for c, value in zip(candidates, values):
                c["model_score"] = float(value)
            candidates.sort(key=lambda c: (-c["model_score"], -c["retrieval_score"], c["id"]))
        else:
            candidates.sort(key=lambda c: (-c["retrieval_score"], c["id"]))
        row["retrieval"] = dict(channels=channels, union_ids=union, filtered_ids=filtered,
                                rejected_counts=dict(rejected), scores_are_probabilities=False)
        row["work_intent"] = intent(row)
        return candidates[:100]


def atoms(value, label, empty=False):
    if not isinstance(value, list) or (not value and not empty):
        raise ValueError("Invalid " + label)
    result = [core.field(x) for x in value]
    if len(set(result)) != len(result):
        raise ValueError("Duplicate " + label)
    return set(result)


def graph_status(review, scope, choices):
    """Check exact coverage of declared scope atoms; scope itself is a proposal."""
    grouped = defaultdict(list)
    for row in review["items"]:
        grouped[source_key(row)].append(row)
    if set(scope) != set(grouped) or set(choices) != {key(r) for r in review["items"]}:
        raise ValueError("Scope and decisions must cover all source/operation IDs")
    result = {}
    for source, rows in grouped.items():
        required = atoms(scope[source]["required"], "required scope")
        core.field(scope[source]["evidence"])
        covered = set()
        unresolved = []
        assumptions = []
        for row in rows:
            choice = choices[key(row)]
            missing = atoms(choice.get("missing_facts", []), "missing facts", empty=True)
            selected = choice.get("action") != "defer"
            covers = atoms(choice.get("covers", []), "covered scope", empty=True)
            if selected:
                core.field(choice["scope_evidence"])
                if missing or not covers or not covers <= required or covered & covers:
                    raise ValueError("Missing, overlapping or undeclared operation scope: " + key(row))
                covered |= covers
            else:
                if covers:
                    raise ValueError("Deferred operation cannot cover scope")
                unresolved.append(key(row))
            assumptions.extend(row.get("measurement", {}).get("assumptions", []))
        result[source] = dict(required=sorted(required), covered=sorted(covered),
                              gaps=sorted(required-covered), unresolved=sorted(unresolved),
                              assumptions=sorted(set(assumptions)),
                              complete=covered==required and not unresolved,
                              engineering_approved=False)
    return result


def compile_plan(packet, decisions, allow_native_probe=False):
    if packet.get("schema") != PACKET or decisions.get("packet_sha256") != digest_json(packet):
        raise ValueError("Decisions do not bind this packet")
    review = packet["review"]
    rows = {key(r): r for r in review["items"]}
    if len(rows) != len(review["items"]) or set(rows) != set(decisions["choices"]):
        raise ValueError("Exactly one decision required per operation")
    choices = {}
    for k, row in rows.items():
        proposed = decisions["choices"][k]
        reason = core.field(proposed["reason"])
        missing = sorted(atoms(proposed.get("missing_facts", []), "missing facts", empty=True))
        ident = proposed.get("candidate_id")
        if not ident or missing:
            choices[k] = dict(action="defer", reason=reason, covers=[], missing_facts=missing)
            continue
        hits = [c for c in row["candidates"] if c["id"] == ident]
        if len(hits) != 1:
            raise ValueError("Choice absent/ambiguous in retrieved shortlist: " + k)
        c = hits[0]
        if any(c.get(flag) for flag in CONFLICTS):
            raise ValueError("Conflicting candidate: " + k)
        # Native variant selection is a provisional decision, not a proven
        # dimension. A bot can document the catalogue criterion for a trial.
        dimension_evidence = None
        if c.get("needs_dimension_confirmation"):
            if not allow_native_probe:
                raise ValueError("Dimension-unconfirmed candidate requires trial mode: " + k)
            dimension_evidence = core.field(proposed.get("dimension_evidence"))
            reason += "; VARIANT TO VERIFY IN NORMA: " + dimension_evidence
        if row.get("basis_code") and core.norm(row["basis_code"]) != core.norm(c["code"]):
            raise ValueError("Printed source basis cannot be replaced by agent")
        if row.get("basis_edition") and draft.edition_key(row["basis_edition"]) != draft.edition_key(c["edition"]):
            raise ValueError("Printed edition cannot be replaced by agent")
        if c.get("draft_eligible"):
            action = "select"
        elif c.get("source_basis_eligible") and row.get("basis_code"):
            action = "source_basis"
        elif c.get("inferred_basis_review_eligible") and not row.get("basis_code"):
            action = "native_review"
        elif allow_native_probe and c.get("experimental_probe_eligible"):
            action = "native_probe"
        else:
            raise ValueError("Candidate not eligible for native draft: " + k)
        choice = dict(action=action, candidate_id=ident, reason=reason, missing_facts=[],
                      covers=sorted(atoms(proposed["covers"], "covered scope")),
                      scope_evidence=core.field(proposed["scope_evidence"]))
        if dimension_evidence is not None:
            choice["confirm_dimension"] = True
            choice["dimension_evidence"] = dimension_evidence
        if action in ("native_review", "native_probe"):
            choice["confirm_" + action] = True
        choices[k] = choice
    scope = decisions["scope"]
    graph = graph_status(review, scope, choices)
    return dict(schema=PLAN, author=core.field(decisions["author"]), packet_sha256=digest_json(packet),
                pdf_sha256=review["pdf_sha256"], transcription_sha256=review["transcription_sha256"],
                index_sha256=review["index_sha256"], native_reference=review["native_reference"],
                choices=choices, scope=scope, scope_graph=graph,
                scope_state="AGENT_PROPOSED_NOT_ENGINEERING_APPROVED")


def validate_plan(review, plan):
    if plan.get("schema") != PLAN:
        raise ValueError("Unknown hybrid plan schema")
    for field in ("pdf_sha256", "transcription_sha256", "index_sha256", "native_reference"):
        if plan.get(field) != review[field]:
            raise ValueError("Hybrid plan source binding changed: " + field)
    graph = graph_status(review, plan["scope"], plan["choices"])
    if graph != plan.get("scope_graph"):
        raise ValueError("Hybrid scope graph changed")
    return graph


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    p = sub.add_parser("packet")
    for name in ("index", "pdf", "ledger", "permission", "output"):
        p.add_argument("--"+name, type=Path, required=True)
    for name in ("native-probe", "native-restored", "dense-sidecar", "embedding-model", "reranker-model"):
        p.add_argument("--"+name, type=Path)
    p.add_argument("--device", default="cpu")
    p = sub.add_parser("plan")
    for name in ("packet", "decisions", "output"):
        p.add_argument("--"+name, type=Path, required=True)
    p.add_argument("--allow-native-probe", action="store_true")
    a = parser.parse_args()
    if a.command == "packet":
        if bool(a.dense_sidecar) != bool(a.embedding_model):
            parser.error("Dense sidecar and embedding model must be supplied together")
        dense = reranker = None
        if a.dense_sidecar or a.reranker_model:
            from estimate.agent_catalog_models import DenseIndex, Reranker
            if a.dense_sidecar:
                dense = DenseIndex(a.dense_sidecar, a.index, a.embedding_model, a.device, permission=a.permission)
            if a.reranker_model:
                reranker = Reranker(a.reranker_model, a.device)
        review = draft.prepare(a.index, a.pdf, a.ledger, a.permission, a.native_probe,
                               a.native_restored, candidate_provider=Retriever(dense, reranker))
        if dense is not None and dense.index_sha256 != review["index_sha256"]:
            raise ValueError("Dense sidecar and prepared index do not match")
        packet = dict(schema=PACKET, review=review,
                      models=dict(dense=dense.manifest if dense else None,
                                  reranker_sha256=reranker.fingerprint if reranker else None),
                      state="CANDIDATES_ONLY_NOT_ENGINEERING_APPROVED")
        draft.write_json(a.output, packet)
        print(digest_json(packet))
    else:
        plan = compile_plan(draft.read_json(a.packet), draft.read_json(a.decisions), a.allow_native_probe)
        draft.write_json(a.output, plan)
        print("AGENT_PROPOSED_NOT_ENGINEERING_APPROVED")


if __name__ == "__main__":
    main()
