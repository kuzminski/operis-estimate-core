# Native catalog closure — agent runbook

Status: experimental, source-only. The target is a native catalog estimate,
not an individual estimate with a KNR label. No private catalogue data in Git.

## Inputs and sequence

1. Use the existing authorized, bound enriched index and source PDF. The
   diagnostic index and a permission template do not establish license rights.
2. Transcribe each original PDF page to the existing ledger schema. Keep
   original descriptions, locators, quantities and units. For compound rows
   optionally add an operations array. Example (synthetic geometry):

```json
{"locator":"row 1","description":"Wykop i zasypanie","unit":"m","quantity":"15",
 "operations":[
   {"role":"trench_excavation","description":"Wykop mechaniczny",
    "inputs":{"width_m":"0.4","depth_m":"0.8","bedding_total_m":"0.2"},
    "assumptions":["Przekrój scenariuszowy, do potwierdzenia"]},
   {"role":"trench_backfill","description":"Zasypanie wykopu",
    "inputs":{"width_m":"0.4","depth_m":"0.8","bedding_total_m":"0.2"},
    "assumptions":["Przekrój scenariuszowy, do potwierdzenia"]}
 ]}
```

Other roles: identity, piece_set (explicit 1:1 complete assembly),
joints (explicit joints_per_item and RMS/material count reconciliation),
length, catalog_scale, trench_bedding, trench_bedding_length and
trench_compaction. A derived search_code is an agent hint, NOT source basis.
The prepare/draft workflow recomputes quantities with Decimal and tracks the
original and resulting row counts. Geometry is a rectangular approximation;
pipe displacement, chambers, shoring, compaction effects and excess soil
require separate engineering review. Never count both alternative bedding roles.

3. Run the existing prepare command. Then propose:
   `python -m estimate.agent_draft propose --review review.json --decisions choices.json --allow-native-probe`.
   Inspect exact candidates, engineering conflicts and assumptions. A real
   catalogue position with interpolation dependencies may be selected using
   action native_probe, confirm_native_probe=true, and a reason; this is a
   strictly incomplete trial, not resolved interpolation or an approved norm.
   Existing question/criterion/description/variant review remains separate.
   Locked, unsupported, duplicated or mismatched identities remain blocked.
   The złącz. / zlacze alias uses the actual dictionary; verify native import
   of this unit separately. No piece-to-joint conversion by alias.
4. Export via the existing draft command to PROBA_INCOMPLETE_*.ath.
   The sparse native pd contract is unchanged. No arbitrary RMS or vendor
   checksum is manufactured. Review counts separate qualified catalog,
   native-pending, experimental and unresolved rows.
5. Open in licensed Norma, restore RMS and resolve variants. Save/export a new
   ATH and use audit_catalog_handoff.py. Validate descriptions, units, quantity,
   basis and material counts, not simply the number of populated KNR fields.
6. Build a private reusable observation registry:
   `python tools/operis_v3/native_rms_registry.py registry --ath NATIVE.ath --report registry.json`.
   Repeat --ath for additional native exports. --observations accepts supplied
   observation JSON as a weaker source; it is not raw-native verification.
   Conflicting signatures are flagged. Nothing is approved automatically.
7. For approved dated regional resource rates:
   `python tools/operis_v3/native_rms_registry.py price-plan --ath NATIVE.ath --prices prices.json --date 2026-12-22 --region Zachodniopomorskie --report price-plan.json`.
   The output maps exact native resources to rates and reports missing or
   ambiguous prices and percentage bases. It deliberately does not rewrite
   ATH or claim a supported native price-import format. Apply via licensed
   Norma, recalculate with agreed markups, export and reconcile.

## Acceptance

Use a real mixed BOQ after rights and data are available. Measure coverage by
original source scope as well as derived row count. No false 90% target PASS
from splitting easy rows. Compare restored catalog identity, units, quantities,
variant responses and RMS with the licensed software. Compare final prices,
R/M/S and markups after recalculation. Native integration and catalog-preserving
priced ATH are not qualified by synthetic CI.


## Concrete bridge calibration (2026-12-22)

- The previous licensed STANDARD three-position probe reordered IDs 1,2,3 to
  2,1,3. Native read-back now matches by stable IDs and compares descriptions,
  quantities, units, bases and RMS consistency; reordering is reported
  separately. A new basis/description or renumbering requires explicit review.
- Use the batch command to run a complete explicit engineering proposal plan:
  `python -m estimate.agent_catalog_batch --index BOUND.sqlite --pdf JOB.pdf --ledger ledger.json --permission permission.json --plan plan.json --native-probe original.ath --native-restored native.ath --output PROBA_INCOMPLETE_JOB.ath --report result.json`.
  Plan schema: author, pdf_sha256, transcription_sha256, choices keyed by
  page:derived-locator, using the existing choose action contract. All
  resulting rows must be accounted for. It does not bypass permission checks.
- A narrow priced native probe now tests the missing combination of actual
  catalog identity, restored neutral absolute RMS and prices:
  `python tools/operis_v3/native_priced_probe.py --source NATIVE.ath --scenario trial.json --output PROBA_PRICED_NATIVE_TEST.ath --report result.json`.
  Trial scenario requires source_sha256, purpose
  TECHNICAL_TRIAL_NOT_MARKET_PRICES, position_ids, prices_by_native_ref.
  It creates a fresh OPERIS file, preserves pd/pd5/native master identities and
  exact observed neutral norm fields, never rewrites the original native
  file, copies no checksum, and has no markup/percent/opaque material
  reference support. Native import, editability and saved ATH read-back remain
  mandatory before extending this narrow contract.
- Verify actual native markup summary after save (not prose assumptions):
  `python tools/operis_v3/audit_native_pricing.py --ath NATIVE_PRICED.ath --kp 65 --kz 10 --z 12 --report markup.json`.
  This audit checks explicit rates, bases and allocations, direct/net totals,
  and reports differences from aggregate rounding. It does not establish
  UI behavior or original norm validity.

Keep original/reference ATH, diagnostic index and all case data outside Git.


## Owner UI acceptance — priced neutral RMS probe, 2026-12-22

Owner opened the single-position PROBA_PRICED_NATIVE_KNR_0236.ath in Norma
STANDARD and supplied a screenshot. The actual KNR basis, measured quantity,
both restored unit norms, both scenario rates, and direct net total match the
trial report. This establishes native opening and displayed arithmetic for one
absolute, neutral-RMS position with no markups. It does NOT establish editing
the catalog basis, native restore after edits, percentage material behavior,
multi-position compatibility, or save/reopen. The screenshot is kept outside
Git. Next owner check: change quantity, verify automatic recalculation, save
a separate ATH and return it for identity/RMS/price read-back; then open the
ten-position sparse catalog probe and restore RMS. Do not mark the complete
Białęgi job or production writer as accepted on this evidence alone.


## Owner quantity-change and native ATH save acceptance — 2026-12-22

Owner changed the measured quantity of the priced neutral-RMS probe from 3.25
to 10 m3, observed direct costs of PLN 58.88 and supplied the saved ATH.
Read-back confirms identical position ID, pd/pd5 (KATSRC_KATAL), resource
identities, both unit norms and unit prices. Both resource quantities and
direct line totals reconcile. Native writer is STANDARD 5.17.400.5; its saved
file contains a checksum section (not independently verified). Quantity
editing, recalculation and saving therefore pass for this one-position scope.
No native reopen or change of catalog column has yet been witnessed.

The saved project records direct cost 58.88 and final cost 58.90: the latter
equals 10 times the rounded unit price 5.89 (unrounded displayed direct unit
5.888). This specific no-markup single-position path is now recognized by
audit_native_pricing only when the project summary, position summary,
component unit costs, quantity and rounded unit price reconcile exactly.
No generic rounding tolerance or automatic extension to markup/multi-position
estimates. Next gate: restore and save the separate ten-position catalog probe.


## Owner batch restoration acceptance — 2026-12-22

Owner restored the ten-position sparse probe in one batch in a few seconds
and supplied the resulting native ATH. File-level read-back: 10/10 IDs,
bases, units, measured quantities and descriptions preserved, all ten with
KATSRC_KATAL; order preserved. 42 RMS links, 21 distinct master references.
37 absolute links reconcile to measured quantity times unit norm. Five
percentage links require monetary calibration, not a normative approval.
Five distinct positions share the compaction basis and resource masters.

Native percent topology: five local percent links, 14 material base-member
links. The observed np=1/0/<id> references the percentage link's position-local
id, not the global RMS master number. All five references resolve. Because
rates in this export are zero, monetary percent semantics and rounding are
still unqualified. Added audit_percent_links.py to check topology and compare
observed nonzero values with the linked material base calculation. Next:
calibrate a priced native export with explicit Kp/Kz/Z and nonzero rates.

Import success is distinct from engineering selection. At least one restored
position reveals a material/function mismatch (a through valve in a check
valve BOQ item); the proposed basis must be corrected before pricing. The
five compaction quantities are scenario-only, not final measurements.
No case data or commercial catalog content committed.


## Owner multi-position pricing and markup calibration — 2026-12-22

Owner supplied a native save after changing the labor and one equipment rate
and configuring Kp/Kz/Z. All ten displayed KNR identifiers, measured quantities
and existing 42 RMS links are retained, but all ten pd source flags change
from 1 to 0 and pd5 from KATSRC_KATAL to KATSRC_UNDEF. One additional empty
zero-quantity, zero-value material link/master appears. Cause and actual UI
catalog editability are not established. Treat this as a failed native
source-status preservation gate, not proof that prices alone cause the loss.
Do not repair the marker mechanically or fabricate a native checksum.

The actual native global-markup summary uses kz= and do= rows, rather than
the earlier explicit na= representation. Position totals are rounded using
rounded unit prices before global Kp and Z calculation. Observed Kp basis
R+M+S and Z basis R+M+S+Kp(RMS), which differs from the intended R+S
engineering pricing convention. All material rates are zero: the configured
10% Kz and percentage-material monetary calculation remain uncalibrated.
The new audit_native_global_pricing.py handles only this observed zero-material
global RMS case, checks exact position and project reconciliation, and does
not approve production pricing. audit_catalog_handoff now reports
CATALOG_SOURCE_STATUS_LOST separately from CATALOG_BASIS_CHANGED.

Isolation gate: start again from the restored price-free file, change only an
existing RMS rate (no insertion, deletion, mode or markup change), save a
separate ATH; then isolate markup configuration and a nonzero existing
material rate in separate saves. Check native source flags and RMS identity
after each step. No owner files, catalog data or project monetary data in Git.


## Owner isolated labor-rate trial — 2026-12-22

Owner reopened the previously restored unpriced ten-position ATH, changed
only the existing labor rate and saved another native ATH. Direct byte-level
field comparison confirms: same ten position IDs, codes, descriptions, units,
quantities, position coefficients, 21 RMS masters and 42 link identities,
norms, quantities and percent topology. Only the labor master's rate
fields and monetary values changed; no new material or markup. Nevertheless
all ten pd flags changed from 1 to 0 and pd5 from KATSRC_KATAL to
KATSRC_UNDEF. This reproduces the source-status loss without markups or
resource insertion. In contrast, the earlier priced single-position probe
retained KATSRC_KATAL after quantity editing and native save.

The isolated trial does not distinguish loss on opening a Norma-authored ATH,
editing a rate, or resaving. Do not equate this marker change with confirmed
loss of UI catalog functionality. Next minimal control: reopen the original
restored unpriced ten-position ATH and save as a separate ATH without any
edits or restoration. Then compare markers. If the no-op control retains
KATSRC_KATAL, isolate price editing; if not, investigate the native ATH
round-trip and a supported save/reopen workflow. Check actual catalog
navigation/editability separately. No forced marker repair or checksum
fabrication. Prefer a fresh OPERIS priced handoff from the intact restored
native observation as an alternative experimental path, not a claim that
the complete multi-position writer is qualified.

The prior CI revision f613e67 passed both suites. No raw owner files or
case-specific monetary data committed.


## Owner no-edit ATH round-trip control — 2026-12-22

Owner reopened the restored, unpriced ten-position ATH and saved a separate
ATH without changing any position, rate or markup. Direct field comparison
of both files establishes:

- All 10 position IDs, order, catalog codes, editions, descriptions, units
  and quantities are identical.
- All 21 resource master dictionaries and all 42 position RMS link
  dictionaries are identical, including norms, quantities, prices and
  percentage topology.
- Every pd final flag changes from 1 to 0; every pd5 source marker changes
  from KATSRC_KATAL to KATSRC_UNDEF. No other position fields change.
- Outside those fields, only three title-page fields are added and the
  native checksum changes.

The no-edit control establishes source-marker loss somewhere in the tested
Norma-authored ATH reopen/save path, independently of pricing, markups or
RMS changes. It does not isolate opening versus saving, nor establish loss
of catalog navigation in the UI. Do not treat KATSRC_UNDEF alone as loss of
the numerical estimate, nor claim full native catalog editability.

Decision for the next implementation: keep the original restored ATH as
immutable catalog/RMS evidence; avoid repeated ATH round-trips as a normal
workflow. Test fresh OPERIS priced handoff and a native KST/KSTX working
document save/reopen separately. A KST/KSTX writer is not in scope. Use
native UI to verify catalog navigation/editability; test nonzero material
rates, percentage materials, and explicit markup bases separately.
Do not relabel an unqualified position by editing marker fields alone,
and never manufacture a native checksum. The current native marker gate
continues to fail closed. Prior revision 2f792bf passed both CI suites.


## Multi-position pricing and agent resume — 2026-12-22

New commands (private files outside Git):

1. Prepare native price book from intact restored ATH:
   `python tools/operis_v3/native_full_pricing.py template --source RESTORED.ath --report book.json`
2. Resolve a reusable approved price library (resource identity is the
   complete ty/na/id/jm tuple, including native variant and unit):
   `python tools/operis_v3/native_price_match.py --source RESTORED.ath --library rates.json --region REGION --date YYYY-MM-DD --book book.json --report rate-match.json`
   Each library resource contains identity, price, PLN currency,
   PLN_NET_RESOURCE convention, region, valid_from, valid_until and an
   approved evidence object (source, locator, license_basis, permitted_use,
   approved). Equal general resource IDs are not enough to assign a rate.
   Missing or duplicate applicable exact identities remain unresolved.
3. For an agent job with a draft report, resume through the combined
   acceptance and exception queue:
   `python tools/operis_v3/native_job_resume.py --draft DRAFT.ath --draft-report draft.json --restored RESTORED.ath --library rates.json --scope scope.json --region REGION --date YYYY-MM-DD --book book.json --report resume.json`
   Scope JSON: draft_sha256 and positions mapping (native position ID to
   required_materials rules with label/all_of/none_of lists and independent
   engineering_evidence). Rules must be based on the actual source scope,
   not guessed from a catalogue label. The queue identifies missing or
   altered native bases, material conflicts, missing engineering approval,
   missing rates and calculation gates. Every original row/ID must reconcile.
4. Calculate and optionally export:
   `python tools/operis_v3/native_full_pricing.py price --source RESTORED.ath --book book.json --report pricing.json --ath PROBA_PRICED_NATIVE_JOB.ath --experimental-markups`
   Omit --experimental-markups for a direct-cost ATH. No ATH emitted for an
   incomplete/blocked job. The report retains the partial net and all blocked
   rows; never substitute zero for an unknown price. Explicit zero is a
   separately supplied scenario/evidenced decision.
5. Native acceptance: open the new OPERIS ATH once, verify catalog navigation
   and prices, percentage values, actual markup configuration and final
   total. Save KSTX for the working copy; do not overwrite the restored source
   or rely on repeated native ATH round-trips. Compare a subsequent export
   for audit, including any known source-marker loss.

The multi-position writer preserves observed pd/pd5, exact RMS identity,
link IDs and np/op topology, not a reconstructed or fabricated catalogue
entry. Percent arithmetic is a candidate calculation on the actual linked
material values before markups. Kz on M, Kp on R+S and Z on R+S+Kp are
allocated per link with Decimal half-up rounding. Native monetary rounding,
nonzero percentage il/ij behavior and combined Kz/RS markup serialization
remain unqualified; the fresh trial writer deliberately retains the observed
zero-amount percent shape. Never call this output an accepted production
estimate. All output filenames remain PROBA. The known valve-function
conflict blocks evidenced pricing; only explicit format-only acknowledgment
in a technical scenario allows testing it without approving its scope.

Workflow invariant: preserve the first intact restored native export as
read-only evidence. The index's permission-binding gate remains unchanged.
Real BOQ geometry, cable cross-section, valve variants and material rates
are not silently assumed. Source code/synthetic tests only in Git.


## Owner multi-position priced ATH UI acceptance — 2026-12-22

Owner opened the fresh OPERIS multi-position trial with catalog identities,
priced absolute RMS, linked percentage materials and requested RS markups.
Screenshots confirm all ten positions loaded, visible KNR identities and
nonzero percentage material calculation (one visible PVC example agrees
exactly with its linked material cost times the percentage). Direct costs,
Kp on R+S and Z on R+S+Kp agree with OPERIS to minor rounding differences.
Kz, however, displays **0%** rather than the requested 10%; the combined
markup encoding does not pass full native acceptance. Removing the expected
Kz from the OPERIS scenario total leaves a one-grosz difference from the
native UI total. Do not mask the missing Kz as rounding or claim complete
pricing acceptance. No native save/read-back for this priced multi-position
trial yet, and technical scenario rates are not market evidence.

Next minimal calibration: in the currently opened OPERIS trial, change only
Kz to 10%, leaving Kp/Z and all rates unchanged. Inspect the nonzero Kz
summary and save a separate ATH directly from that session; compare actual
native definition fields, placement, bases and monetary results. Retain the
native file privately. Native KSTX working-file editability and independent
engineering scope/price approval remain separate gates.


## Owner nonzero Kz calibration — 2026-12-22

Owner found the missing condition: assigning materials to Kz group 1 with
the configured rate. Native saved ATH confirms a named grupa1 NEX
declaration and kz5 records on all 15 material masters (including the
percentage master), none on R/S. All ten positions retain KATSRC_KATAL.
The priced native result including Kz differs from the OPERIS scenario
by PLN 0.10, consistent with differing aggregation/rounding methods.
This establishes the manual group workflow, not automatic group import.

The fresh trial writer now emits the observed single-group pattern and
native kz/kzj summary fields, with calculated monetary-equivalent percent
il/ij and group quantity fields based on exact linked material quantities
and rates. Original percentage norms and np/op links remain unchanged.
This limited shape must be tested by opening a fresh OPERIS ATH; no
automatic-import PASS yet. Multiple groups, excluded materials and other
opaque kz5 patterns remain outside scope. No checksum or vendor identity
fabricated. The previously observed source-marker loss on a repeated
native ATH round-trip remains a separate issue. The initial corrected
case file is a targeted private patch of the earlier trial using the
owner's observed group records, not an independent invocation of the
repo writer. No case files or commercial data committed.


## Owner automatic Kz import acceptance — 2026-12-22

Owner opened the corrected fresh OPERIS Kz-group trial and confirmed it
works without manual group assignment. UI screenshot shows ten positions,
Kz 10% with nonzero material purchase cost, Kp 65% on R+S, Z 12% on
R+S+Kp, and the same final net value as the prior manually corrected
native trial. Difference versus independent OPERIS scenario arithmetic
is PLN 0.10. This closes the format-level Kz group proof for the tested
single-group case. Both CI suites on revision 31ca289 passed.

Qualification boundary: the accepted case file was a targeted patch of
the earlier generated trial using observed native fields; it was not
generated directly by the current repository CLI. Therefore the exact
writer-to-Norma integration remains conditional on a fresh CLI-generated
case and read-back. No claim of production readiness, full BOQ coverage,
market-price accuracy, or native KSTX reopen acceptance. Prior known
native ATH round-trip marker loss remains documented. Prioritize
end-to-end agent execution on a real BOQ, engineering candidate quality,
price evidence, and exception handling; avoid repetitive format trials
unless a new case exposes a substantive failure.
