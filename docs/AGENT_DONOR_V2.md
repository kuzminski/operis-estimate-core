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

    python -m unittest -v estimate.tests.test_agent_donor_v2 estimate.tests.test_agent_donor_legacy

The new tests use synthetic records only. Run the existing PR #6 suites separately before merge. Native Windows and Norma round-trip acceptance remains open.

## Planned integration (not implemented)

1. Bind donor inputs and explicit candidate decisions to workspace stage hashes; improve retrieval with technical synonyms, units and variant conflicts.
2. Build canonical resource IDs and explicit source-bound RMS selection/adaptation. Recompute amounts from target quantity, map percentage topology and maintain historical-observation provenance. Keep catalogue/native authority distinct from engineering analogies and individual estimates.
3. Render a single full-scope working ATH with existing and newly supported RMS, marked incomplete where needed; read back every identity and link. Do not expose a false full-project total.
4. Implement pricing by the existing independent Decimal engine, with price-source authorization, explicit missing-rate states and separately reported scenario assumptions.
5. Implement an optional local Norma Bridge for KST-to-ATH acquisition, with an immutable queue, manifest, original preservation, retry and native acceptance. No KST decoding or proprietary BLOB extraction is part of this slice.
6. Import verified corrections and evaluate locked independent projects; keep diagnostic replays separate from generalization.

No source data or results from real projects are stored in this branch.
