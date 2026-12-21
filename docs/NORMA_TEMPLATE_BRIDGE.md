# Minimal Norma template bridge — draft

Goal: reuse the existing Core PDF/XLSX/CSV parsing and Norma for final norms,
RMS, prices, corrections and KST saving. No schema migration, web UI redesign,
new dependencies or hosting changes. The new bridge is a local Python CLI;
it is not wired into the Django web UI yet.

## Private data location

Keep authorized source files in a private folder outside Git (e.g. existing
Google Drive folder synced/mounted for local execution or temporary Colab
runtime only if processing in that environment is permitted). GitHub stores
only source code and synthetic tests. Never push commercial catalogs,
donor SQLite, JSONL indexes, runtime, price data or private review outputs.
Do not place an active Git working tree on a sync-mounted Drive; use a
local/runtime checkout and separate data paths. Do not mount or copy data
into a new cloud provider without documented authorization. The current
Drive folder remains unchanged.

## Usage (from repo root)

The source CSV must have header Lp;Podstawa;Opis;JM;Ilość and UTF-8 BOM
is supported. Use original normalized CSV or Core's trial CSV.
If Core marked its input incomplete, check missing rows against original
before treating the result as complete. No prices are required.

    python tools/norma_reuse/norma_template.py suggest --input PATH_TO_CSV --donors PATH_TO_SQLITE --tables PATH_TO_TABLES_JSONL --review PATH_TO_PRIVATE_REVIEW_JSON --license-basis "documented basis" --permitted-use "documented scope"

Review each candidate against the actual technology, material, dimensions,
edition and unit. Set only selected to 1, 2, 3 or the candidate ID; leave
unresolved items empty. Score is lexical overlap, not confidence.
HISTORICAL_REVIEW is an observation, not an original norm. Conflicted donors
cannot be exported as confirmed. TABLE_ONLY is a navigation hint, never a
column. SOURCE_DECLARED can carry an explicitly selected input code to CSV
but is not validated at column level. No unapproved selection is automatic.

    python tools/norma_reuse/norma_template.py export --input PATH_TO_CSV --donors PATH_TO_SQLITE --tables PATH_TO_TABLES_JSONL --review PATH_TO_PRIVATE_REVIEW_JSON --license-basis "documented basis" --permitted-use "documented scope" --csv PATH_TO_PROBA_INCOMPLETE_JOB.csv

CSV contains every row of this normalized input, preserves order, quantity
and unit, and leaves unresolved bases blank. It is an import candidate, not
an official native estimate. To test the sparse experimental ATH writer,
use --ath-probe PATH_TO_PROBA_JOB.ath on a separate small test file, all
rows explicitly selected from eligible historical donors. The writer emits
observed basis fields and native unit codes, no RMS, no prices, no fake
Norma producer identity, no invented checksum. A three-position probe opened successfully in the owner's Norma STANDARD
on 2026-12-21; catalog RMS restoration was observed. This is a limited
manual proof of concept, not general format validation. Do not bypass
import validation.
Do not implement ATH2 writing without resolving the permission notice
observed in the supplied export. ATH is the sole target export format of OPERIS. Optional native saves (KST/KSTX) remain the responsibility of licensed Norma.

## Acceptance

- Verify an original sample from licensed STANDARD, including header,
  basis resolution and actual unit/quantity.
- Open the small ATH probe and compare rows. If rejected, retain CSV
  fallback, obtain the supported format/permission or locate the original
  external exporter; do not fabricate metadata. Confirm import mapping
  of basis field on the actual installed version.
- Switch to estimate mode / resolve original catalog columns in Norma,
  confirm RMS against reference, save/reopen, then price in Norma.
- Evaluate actual candidate precision on an independently reviewed set
  (no overlap score is proof). Expand historical corpus as needed.
- Prioritize integrating the price-free ATH handoff and improving catalog
  column selection. Reopening the saved ATH and checking a larger mixed BOQ remain acceptance gates.

Manufacturer FAQ on CSV import:
https://ath.pl/pl-pl/pomoc/faq/id/2871/key/jak-zaimportowac-przedmiar-z-excela
Third-party unverified workflow lead:
https://ohmen.pl/norma/index.html

## Remote qualification

2026-12-21: local standard-library suite 8/8 PASS; no full Django suite.
Private input derived from the previously generated 31-position SUW ATH
(only description/unit/quantity, no AI bases/prices). All 31 rows preserved;
26 rows got historical lexical candidates, 12 had top donor overlap >=0.1;
all 31 got table hints. No adjudicated engineering accuracy, no verified
norms, no prices. The data remained outside Git.

## Owner acceptance evidence — 2026-12-21

- Owner screenshots show all three positions of PROBA_OPERIS_NORMA.ath
  opened in Norma STANDARD with descriptions, bases, units and quantities.
- After catalog RMS restoration, the second screenshot shows populated
  resource rows and consistent quantity multiplication for positions 1 and 2.
  Owner reports success; RMS for position 3 is outside the visible viewport.
- Price-free template import and catalog enrichment: manual PoC PASS for
  visible positions. No independent execution, exact installed build,
  batch restoration scope, or native save/reopen evidence yet.
- Keep Norma as the authority for original RMS and pricing; historical
  donors are search evidence, not the normative calculation engine.
- Next: save as native KST, reopen, export ATH from Norma if supported,
  compare all positions and resource rows. Then test a mixed real BOQ,
  including unresolved bases and analogies. Do not silently drop any item.
- Do not commit the owner's screenshots or private catalog/resource data.

## File-level qualification — 2026-12-21 (supersedes screenshot-only findings)

Owner supplied the saved ATH and KSTX. Both duplicate uploads are byte-identical to their respective earlier files. The saved ATH identifies Norma writer 5.17.400.5 (wf=5). Compared against the original sparse ATH:

- 3/3 positions preserved by position ID, including full seven-field basis, descriptions, units and quantities; all 3 marked KATSRC_KATAL in pd5.
- 17 RMS master entries, 20 position-RMS links, all resolved. All 18 non-percent links satisfy exact Decimal quantity times norm equals recorded total; 2 percentage material entries evaluated separately. All 17 master totals agree with sum of linked quantities. All master unit prices zero.
- Original position IDs ordered 1,2,3; saved IDs ordered 2,1,3 with renumbered ordinals. Cause unknown; do not assume automatic preservation of order. Compare semantic identity and order separately, and test order preservation on a larger sample.
- Native saved ATH has checksum section; presence observed, algorithm not independently verified. Do not synthesize checksum.
- KSTX is opaque binary, not a ZIP archive or readable XML. Native save file exists; native reopen has not been witnessed. No need to decode or generate it.
- Gate: sparse ATH import + RMS restoration + ATH export PASS for this three-position sample. General compatibility, restored norm equivalence beyond this sample, prices, larger BOQ and reopen remain unqualified. ATH is the selected sole export target; KSTX/PRDX/XML writers out of scope.
- Ingest audit caveat: native restored rows contain standard wcn/np fields and percentage RMS op markers. Existing conservative filter can exclude such legitimate rows; distinguish observed default fields from actual modifications using reference samples before relaxing. Do not add owner files or proprietary RMS to Git.
