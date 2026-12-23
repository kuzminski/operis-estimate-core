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

## Enriched diagnostic index and exact source-basis preservation
The private V2 enriched index has one mask/root-check record per 215,960 catalog
positions, plus 122 native dictionary unit records. Original index/source hashes
and classification are checked; original source data unchanged. The enriched
index is still unbound and must use the existing bind-index permission gate.
The reproducible builder is:
    python -m estimate.agent_catalog_enrichment --index private_data/old_index.sqlite --catalog private_data/katalogiS.db --units private_data/kartotekiS.db --output private_data/operis_catalog_index_v2_enriched.sqlite
In the agent review, source_basis_eligible allows a separate action source_basis
only when the PDF already prints the exact code, the edition/unit resolve
unambiguously, the index is enriched, catalog root matches, and the dependency
mask contains ONLY questions, criteria, description changes, or RMS variants.
It remains SOURCE_BASIS_NATIVE_REVIEW, not a fully qualified norm selection.
No variant answer, RMS or price is fabricated. Other dependency categories
including locked catalogs, multipliers, alternate units, interpolation,
calculators, parent/merged/variant identities remain blocked. An inferred code
from the agent must still use select or defer; no blanket relaxation.
Example decision: {"action":"source_basis","candidate_id":"<id>","reason":"Exact printed basis, native criteria to resolve in Norma"}.
Native dictionary fallback resolves previously unindexed units. The observed
abbreviation prób. -> próba (same measured unit, no scale conversion) is
explicitly recorded; ambiguous units still block. All native-pending and
unresolved rows require PROBA_INCOMPLETE_ filename and native operator review.
Diagnostic example: a three-page, 40-position historical BOQ had 8 simple
exact code/unit hits, 25 exact native-dependent hits with only the allowed
flag categories, 4 without exact code/unit and 3 own/individual calculations.
This is structural coverage only, not a validated cost estimate or an
independent benchmark. The dictionary provides the native code for the one
otherwise missing unit abbreviation. No real operational PDF export was
performed without documented authorization.

## Real Norma PDF intake
A root OpenAction that is only a local page destination array (for example
[page /XYZ null null null]) is a passive view setting. The importer permits
only that exact validated local form; active action dictionaries, scripts,
forms, embedded files and additional actions still fail closed.
Known printed 200 m test/segment count labels can be represented with the
native dictionary count unit, unchanged quantity and original displayed unit
in the ATH description and report. This does not qualify an otherwise
unsupported catalogue basis, nor convert the measured count to metres.
