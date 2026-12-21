# Estimate Core — agent-first v2 (phase 1)
Standalone browser application in this repository; OPERIS Main is out of scope.
The existing Django web screens are unchanged and are legacy in this phase.
The new CLI has no Django server/login dependency. It reuses the bounded input
parsers from estimate.parsers; dependencies from requirements.txt are needed.
No vendor DLL is loaded. No Normas BLOB, prices, address book, RMS or license
keys are read by the new index builder. No vendor DB or derived index in Git,
container build context, public service, or external agent without documented rights.

## Private data setup
Place authorized source snapshots and generated files under private_data/
(or an authorized private runtime volume). Close Norma before taking snapshots.
Create permission.json privately (not in Git), with:
- catalog_sha256 and units_sha256: actual SHA-256 of both snapshots
- license_basis, permitted_use: documented, not invented
- matching: true only if permitted; export: true only if permitted.
This declaration is an operational gate, not evidence that the vendor granted rights.
Use sha256sum or PowerShell Get-FileHash. The same permission file is required for all stages.

## Agent contract (from repository root)
    python -m estimate.agent_core index --catalog private_data/katalogiS.db --units private_data/kartotekiS.db --permission private_data/permission.json --output private_data/catalog_index.sqlite
    python -m estimate.agent_core suggest --index private_data/catalog_index.sqlite --input private_data/boq.xlsx --permission private_data/permission.json --review private_data/review.json
The second command accepts PDF (text tables), XLSX or CSV. It returns row IDs,
original descriptions, quantities and locators, exact candidate IDs and reasons
for native-variant or dimension review. A supplied catalog code is an exact filter.
Review rankings are not probabilities. No silent change of quantity or unit.
Read review.json and use the reported review_sha256. Create private decisions.json:
    {"review_sha256":"<reported digest>","author":"<agent or operator identifier>","choices":{"<row id>":{"candidate_id":"<id from this row>","reason":"<engineering explanation>"}}}
An agent can propose decisions, but the result is a draft for the licensed operator.
Do not invent catalog codes, quantities, units, authorization, or ignore coverage issues.
Use all row IDs. If a row is unresolved, report it and stop; do not silently omit it.
    python -m estimate.agent_core export --index private_data/catalog_index.sqlite --input private_data/boq.xlsx --permission private_data/permission.json --review private_data/review.json --decisions private_data/decisions.json --output private_data/PROBA_estimate.ath
The exporter recomputes the review, rejects altered/stale input or index and refuses
ambiguous/complex/unresolved records. ATH contains catalog basis and quantity only.
Native Norma must reopen the draft, restore RMS and price it. Human validates final output.
No automatic pricing, no KSTX, no browser automation, no deployment in this phase.

## Acceptance and next work
- Synthetic tests: python -m unittest estimate.tests.test_agent_core
- Full regression: python manage.py test estimate.tests (with existing environment).
- Index query based on observed STANDARD SQLite schema. Test index build with real
  authorized sources, inspect coverage and speed, test larger mixed BOQ in Norma.
- Native questions/interpolation/criteria/extra units stay blocked until a supported
  mechanism or actual Norma evidence qualifies them. Historical ATH/PDF tools are
  retained separately; merge evidence/ranking later after benchmark.
- Add a minimal web workflow over the same service only after headless acceptance.
- A cloud agent needs private authorized runtime data, not a cloud-hosted Norma;
  no public deployment or vendor database distribution is authorized by this commit.

## Prepared diagnostic index (2026-12-21)
A separate, unbound diagnostic index was constructed from the two owner-provided
SQLite snapshots, using the current query and qualification rules. It contains
215,960 catalog rows and an equal number of FTS records. The SQLite quick_check
passed. There are 50,385 CATALOG_REVIEW records (50,382 distinct normalized codes),
80,682 NATIVE_VARIANT_REQUIRED, 82,195 UNSUPPORTED_BASIS_OR_UNIT,
2,602 AMBIGUOUS_BASIS and 96 WITHDRAWN_REVIEW. All statuses remain searchable;
only CATALOG_REVIEW passes the current status precondition for ATH export.
The three previously tested native Norma bases are currently variant-blocked;
their success does not prove that all positions with questions/interpolation
can be exported safely. Keep this limitation explicit.
The prepared index contains catalog text, so treat it as private licensed data.
It is NOT an operational permission record. Its meta.permission is null.
Once documented rights for the intended runtime are established, fill the
permission file using the source hashes in the accompanying private manifest.
Bind a new copy, without rebuilding the catalog:
    python -m estimate.agent_core bind-index --index private_data/operis_catalog_index_v2.sqlite --output private_data/catalog_index.sqlite --permission private_data/permission.json --expected-index-sha256 HASH_FROM_MANIFEST
Then use suggest/export as described above. Binding never grants rights;
it records an independently verified scope. No automatic transfer to any
cloud agent or public hosting.

## Agent-operated PDF draft
See [AGENT_PDF_DRAFT.md](AGENT_PDF_DRAFT.md) for a separate, mixed draft workflow that preserves unresolved rows without inventing bases. The strict export described above remains available.
