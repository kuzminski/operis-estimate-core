# Autonomous estimate architecture V2 — W1/W2 first slice

Base: PR #6, a516cf697c0740916ee4fb94cdf126e873bc34bb. This is an additive prototype; the existing native-first workspace is unchanged.

## Usage (private runtime, Python 3.12)

Use an authorized local copy of the donor V2 SQLite and obtain its expected SHA-256 from the source manifest independently. Do not commit the database, actual ATH/KST, packets, private source locators, or price files.

    python -m estimate.agent_donor_v2 --db PRIVATE_DONORS.sqlite --target DRAFT.ath --sha256 EXPECTED_SHA --output PRIVATE_PACKET.json

This is candidate retrieval, not reconstruction. Exact catalogue ID, edition and raw unit are candidate metadata, not variant approval. Description-only results are lexical review suggestions, not semantic confidence. Duplicate source hashes, excluded status, and inconsistent reference multiplicity are excluded. The candidate packet retains historical source identity, raw RMS and modifier evidence; it does not set prices.

For a selected exact-identity historical candidate, supply the original ATH and select the target and donor position explicitly:

    python -m estimate.agent_donor_legacy --packet PRIVATE_PACKET.json --source ORIGINAL.ath --target-position TARGET_ID --pair-id SOURCE_ID --donor-position SOURCE_POSITION_ID --output PRIVATE_OBSERVATION.json

This narrow wf=4 adapter compares the original hash, source fields and RMS master identity to the observation; handles neutral numeric norms and the observed single M-percent base when historical direct values reconcile. It does not carry historical price values or absolute quantities into the normalized resources. It rejects unsupported patterns. It is not a general legacy converter and does not qualify engineering scope, licensed catalogue status, or native save.

## Tests

    python -m unittest -v estimate.tests.test_agent_donor_v2 estimate.tests.test_agent_donor_legacy estimate.tests.test_agent_donor_apply

The new tests use synthetic records only. Run the existing PR #6 suites separately before merge. Native Windows and Norma round-trip acceptance remains open.

## Targeted retrieval and application

When the default lexical packet misses suitable candidates, the agent can supply optional per-position requests. Each request has terms (1–8 lowercase token prefixes; numeric tokens match exactly), optional raw donor unit and a reason. The query searches descriptions and resource names; the result remains a candidate, not an engineering decision. For example (synthetic):

    {"1":{"terms":["install","fitt"],"unit_raw":"szt.\t020","reason":"Search by technical vocabulary"}}

    python -m estimate.agent_donor_v2 --db PRIVATE_DONORS.sqlite --target DRAFT.ath --sha256 EXPECTED_SHA --queries PRIVATE_QUERIES.json --limit 16 --output PRIVATE_PACKET.json

An agent must inspect the variant and actual source, then create a separate private decision file with packet_sha256 (SHA-256 of exact packet bytes), target_sha256 and choices keyed by target position ID. Each choice supplies pair_id, donor_position, mode (EXACT_OBSERVATION or SCENARIO_ANALOGY), variant_reviewed:true, reason, scope_evidence, review_note, and scope_complete (explicit boolean; a draft declaration, not approval).

    python -m estimate.agent_donor_apply --db PRIVATE_DONORS.sqlite --target DRAFT.ath --sha256 EXPECTED_SHA --packet PRIVATE_PACKET.json --decisions PRIVATE_CHOICES.json --source-dir PRIVATE_ATH_DIR --output PROBA_DONOR_DRAFT.ath --report PRIVATE_REPORT.json

Retrieval always records `candidate_limit` (1–50), including when no targeted queries are supplied. Application replays the exact recorded limit. Older packets without this field retain the historical fallback; regenerate old non-default packets if replay fails, then rebind decisions to the new packet hash.

The new module independently regenerates the retrieval packet, checks hashes, reopens the original donor, keeps all source positions and existing RMS, recomputes quantities with Decimal, remaps local percentage links and gives new resource masters collision-free IDs. No native catalogue-restoration flag is assigned. Only flat unpriced wf=5 drafts and supported neutral wf=4 source patterns are accepted; hierarchical or priced inputs fail closed.

SCENARIO_ANALOGY supports explicitly documented joint-unit alias złącz./000 to zlacze/171 (factor "1", evidence mandatory; no general unit conversion). For physical materials, material_total_overrides keyed by donor RMS ref supplies total and evidence; all physical material totals are required with this alias to avoid counting fittings twice. The original unit norm is recorded. Labor and equipment norms stay observed scenarios. Percentage bases are retained, prices remain absent. The output must be reviewed together with the report; a position with RMS is not necessarily complete or correctly costed. Never report a project total from this draft.

## Planned integration (remaining)

1. Bind the new standalone donor commands to workspace stages; improve semantic retrieval, variant conflict review and schema validation.
2. Extend controlled adaptations to complex/modified donors and further unit relationships. Keep catalogue/native authority distinct from engineering analogies and individual estimates.
3. Native Norma read/save qualification and mixed priced/unpriced unified ATH; verify scenario visibility and totals. No false full-project total.
4. Implement pricing by the existing independent Decimal engine, with price-source authorization, explicit missing-rate states and separately reported scenario assumptions.
5. Implement an optional local Norma Bridge for KST-to-ATH acquisition, with an immutable queue, manifest, original preservation, retry and native acceptance. No KST decoding or proprietary BLOB extraction is part of this slice.
6. Import verified corrections and evaluate locked independent projects; keep diagnostic replays separate from generalization.

No source data or results from real projects are stored in this branch.

## Workspace integration

The new workspace commands `technology-defaults`, `donor-packet` and `apply-donors` retain immutable revisions. See `docs/AGENT_TECHNOLOGY_DEFAULTS.md`. Native pricing remains a separate path; donor assumptions must not be presented as native catalogue restoration.
