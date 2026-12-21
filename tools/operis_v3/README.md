# OPERIS V3 — full catalog structure and independent pricing (draft)
 
Source-only, standard-library prototype. All owner data remains outside Git.
 
## Scope
- `build_rms_map.py` creates a private diagnostic SQLite sidecar linked to the existing enriched catalog index by source position ID and source SHA-256. It preserves all catalog families, catalog nodes, positions, resource definitions, resource links, resource card and native units. Only storage length of Normas is recorded; no proprietary BLOB values, passwords, prices or address book exported. It verifies source integrity, coverage, foreign keys and resource types. A diagnostic map is not permission or a verified norm database.
- `operis_catalog_lookup.py` searches all catalog families and reports structural resource coverage. Exact code queries do not have a family whitelist. It requires the official bound index plus an explicit documented private RMS-map scope. The older native basis writer remains unchanged; do not broaden native field semantics by guesswork.
- `operis_pricing.py observe-ath` imports observations from authorized existing ATH files, preserving active positions and resource links irrespective of family. Observations require approval; prices are not copied.
- `operis_pricing.py price` calculates explicitly approved RMS or full-work net rates using Decimal, evidence, units, effective dates and region. Policy: per-resource HALF_UP, Kz on M, Kp on R+S, Z on R+S+Kp, VAT on complete total; auxiliary material percentages require an explicit noncircular base. Full-work prices are not marked up twice. Blocked rows retain identity and prevent a complete total.
- Experimental priced ATH supports only complete absolute RMS with zero surcharges/VAT, as individual calculation positions; no vendor identity/checksum or unverified basis. Native acceptance is required. Other cases get complete JSON/CSV when evidence is sufficient, not a purported native priced estimate.
 
## Verification
```sh
python -m unittest discover -s tools/operis_v3 -p 'test_*.py' -v
```
14 local synthetic tests passed before the source-only upload. Full production regression and native Norma/ATH viewer qualification are outstanding. No production license or source amounts are asserted.
 
## Next gates
1. Owner-approved source permissions and licensed native RMS restoration/export, including variant and percentage evidence.
2. Build an approved reusable norm registry and dated, regional resource/full-work price registry. Do not treat historical observations as approved defaults.
3. Connect the existing agent PDF draft review to the pricing inputs and qualify a complete real job, with a paired comparison against licensed Norma. Do not claim autonomous production readiness before these gates.


## Catalog-first agent workflow (2026-12-21)
The default deliverable is an ATH with real catalog positions, not independent
pricing. Use the existing PDF ledger workflow; the agent reads/transcribes the
PDF and records any missing scope (e.g. trench cross-section or cable variant).
All catalog families enter ranking. FTS exact/AND/prefix routes improve recall;
unit alias mb -> m is not a scale conversion. A ranked candidate is not a
verified engineering match. Explicit diameter, material, action and cable
conflicts remain blocked. Complex/ambiguous catalog variants are not treated as resolved. A narrowly qualified, unique index basis with supported native flags can be preserved as INFERRED_BASIS_NATIVE_REVIEW, explicitly incomplete; its native questions/criteria/RMS variant must be resolved in Norma. No guessed column, variant answer or norm is serialized.

1. Restore the private enriched index from the owner-provided archive, verify
   its SHA-256 against its manifest, and keep it outside Git. The diagnostic
   index is not permission. Bind it using the documented private permission
   record, as in docs/AGENT_FIRST_V2.md.
2. Run `python -m estimate.agent_draft inspect-pdf --pdf JOB.pdf --output inspection.json`.
   Create the page ledger as described in docs/AGENT_PDF_DRAFT.md.
3. Run `python -m estimate.agent_draft prepare --pdf JOB.pdf --transcription ledger.json --index catalog_index.sqlite --permission permission.json --review review.json`.
4. Run `python -m estimate.agent_draft propose --review review.json --decisions choices.json`.
   Review the proposals as the agent. Unique exact or strongly separated
   lexical matches may be proposed; do not treat scores as probabilities.
   Resolve remaining rows using alternate catalog search and exact IDs with
   engineering reasons, or defer visibly. For a uniquely identified pending
   native variant use action native_review with confirm_native_review=true
   and a reason; the output must remain PROBA_INCOMPLETE_*.ath. Exact native evidence can be supplied
   via the existing paired probe/restored options to prepare and draft.
5. Run `python -m estimate.agent_draft draft --pdf JOB.pdf --transcription ledger.json --index catalog_index.sqlite --permission permission.json --review review.json --decisions choices.json --output PROBA_INCOMPLETE_JOB.ath --report handoff.json`.
   The draft preserves all quantities and native basis identities. The agent
   must report the catalog and unresolved counts. Do not equate complete
   transcription to complete catalog mapping.
6. Open draft in licensed Norma, restore original catalog RMS, resolve variants
   and export a separate ATH. Then run
   `python tools/operis_v3/audit_catalog_handoff.py --draft PROBA_INCOMPLETE_JOB.ath --restored NATIVE_JOB.ath --report restored.json`.
   The read-back checks ordered positions, units, quantities, bases, native
   marker, RMS links and arithmetic. Numeric RMS observations and percent
   warnings are preserved for review; they are not automatically approved.
7. Price approved RMS with the existing calculation engine and sourced
   effective regional prices. Keep JSON/CSV alongside the native estimate.
   The independent priced ATH path is explicitly opt-in
   (`--allow-individual-ath`) and refuses rows already carrying native_basis.
   Do not use it as a substitute for catalog-bound ATH; final native prices
   and markups are saved through licensed Norma until a catalog-preserving
   priced writer is qualified.

Acceptance: a real mixed BOQ must preserve every source row, report coverage,
reopen in Norma with correct catalog bases, restore RMS and independently
reconcile prices. No claim of production autonomy until these gates pass.
