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
