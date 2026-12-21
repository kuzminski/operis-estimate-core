# Agent draft workflow — PDF to mixed ATH (2026-12-21)
Purpose: useful starting point for licensed Norma STANDARD, not a fully priced
estimate. No modifications to OPERIS Main or legacy web screens.

## P0 audit
- PDF parser only recognizes ruled tables and may miss unruled/multiline rows,
  repeated headers, totals, scanned pages and continuation rows. Page coverage
  must be reviewed independently by the agent/operator; no automatic completeness claim.
- Strict export rejects the entire file when any candidate is unresolved.
  Historical native ATH inspection found positions with all six basis fields
  empty, flag 0 and KATSRC_UNDEF. Mixed sparse ATH using this serialization is
  an experimental draft; actual Windows reopen is still required.
- The eight-candidate shortlist constrains an agent. Allow independent lookup
  and direct index-backed candidate selection, never an invented catalog code.
- Complex native criteria cannot be blanket waived. An exact native probe /
  restored pair can qualify the same code, edition and unit for a draft.
  This proves observed restore, not applicability to every technology.
- Quantity/unit mismatch, unknown native unit, missing page ledger, ambiguous
  source quantity, material/diameter conflict and source changes remain blocking.

## Private data setup
Use the existing private prepared index bound under a documented matching/export
scope, see AGENT_FIRST_V2.md. Store all input, reference, ledger, review, decisions
and outputs in private_data/. Do not upload them to Git. No automatic transfer
or fabricated permission. The cloud agent must have approved access separately.

## Workflow (from repo root)
1. Inspect the PDF and visually reconcile every page, including cover, sections,
   continued rows and totals. The inspection JSON contains page text and legacy
   table parser hints. For scans use actual visual evidence; no invented OCR.
   `python -m estimate.agent_draft inspect-pdf --pdf private_data/boq.pdf --output private_data/inspection.json`
2. Write private_data/transcription.json with one entry per page in order:
   `{"pdf_sha256":"<inspection hash>","author":"<agent id>","pages":[{"page":1,"disposition":"no_positions","expected_rows":0,"reason":"cover reviewed","rows":[]},{"page":2,"disposition":"positions","expected_rows":1,"reason":"all work rows checked, total excluded","rows":[{"locator":"table 1 row 4","position":"1.1","description":"<verbatim work description>","unit":"m","quantity":"2,50","basis_code":"","basis_edition":""}]}]}`
   Only final measured quantities; no implicit scale or unit conversion. For
   split rows, use the page of the start and record the continuation in locator.
   A page count declaration is not proof: compare to the rendered source.
3. `python -m estimate.agent_draft prepare --pdf private_data/boq.pdf --transcription private_data/transcription.json --index private_data/catalog_index.sqlite --permission private_data/permission.json --review private_data/review.json`
   Optional `--native-probe ... --native-restored ...` on prepare, lookup and draft
   uses an actual owner-approved restore pair. Native references do not license
   anything and never export RMS values.
4. Additional search:
   `python -m estimate.agent_draft lookup --index private_data/catalog_index.sqlite --permission private_data/permission.json --description "rura PE DN 90" --unit m --limit 40`
   Optional --code for exact code. Use evidence from the source PDF and compare
   descriptions, material, dimensions, unit, technology. Direct selections from
   a later search are rechecked against the index.
5. Write private_data/decisions.json. Every row ID must have a reason and action:
   `{"review_sha256":"<prepare output hash>","author":"<agent id>","choices":{"<row id>":{"action":"select","candidate_id":"<index id>","reason":"<engineering justification>"},"<other id>":{"action":"defer","reason":"native criterion unresolved","candidate_id":"<optional proposed index id>"}}}`
   confirm_dimension=true is allowed only with actual evidence if description
   does not state the dimension. confirm_basis_change=true requires an explicit
   reason for replacement of a source basis/edition. Never choose just to avoid
   a placeholder. A deferred row retains description, quantity and unit with
   blank basis; proposed code appears only in report.
6. `python -m estimate.agent_draft draft --pdf private_data/boq.pdf --transcription private_data/transcription.json --index private_data/catalog_index.sqlite --permission private_data/permission.json --review private_data/review.json --decisions private_data/decisions.json --output private_data/PROBA_INCOMPLETE_estimate.ath --report private_data/draft-report.json`
   Same optional reference pair as prepare. When no placeholders remain, PROBA_
   filename is allowed. All source rows must appear in both ATH and report.
   Unknown unit, unresolved source amount or encoding error stops generation;
   never silently omit/replace data. The older strict export remains unchanged.
7. Native acceptance: open in STANDARD, compare row order/count/description,
   unit and quantity; verify blank bases remain ordinary positions; restore
   catalog RMS individually/all, resolve placeholders/native questions, price.
   No prices/RMS are provided in draft. Do not treat successful Python generation
   as proof of native import.

## Verification
Synthetic tests cover coverage ledger, mixed rows, unsupported candidate, exact
native-reference evidence and dangling RMS, quantity/unit preservation, stale
review, basis change confirmation. Real PDF and mixed ATH Windows acceptance
remain separate. No assumption of external-user product readiness.

Second-pass refinements: include layout-preserving PDF text for unruled tables; reject invalid grouping of quantity digits; cache native units; separate explicit diameter signals from thickness; reject explicit install/remove conflicts; retain raw transcribed source description. Added a synthetic CLI smoke test using an actual PDF, private synthetic index and mixed ATH/report. The test is not a native Norma acceptance test.
