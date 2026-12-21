# NormaDataAdapter reuse — qualification first

Status: draft, code only, 2026-12-21. No production deployment or database migration.
The existing Django reference/price loader remains unchanged.

## Run locally

    python tools/norma_reuse/donor_audit.py PATH_TO_DONOR_SQLITE
    python tools/norma_reuse/donor_audit.py PATH_TO_DONOR_SQLITE --review-csv private_data/donor_review.csv
    python -m unittest discover -s tools/norma_reuse -p "test_*.py" -v

Create private_data outside the source dataset before using the optional CSV.
Use a closed, immutable copy of the historical SQLite database. The audit never writes to it.
The optional review CSV is deliberately NOT accepted by load_source_csv.
It contains historical candidate identifiers and locators, not verified catalog entries or prices.
Do not commit it or the source data. Review output must remain within the permitted local environment.

## Evidence contract

- Catalog table metadata: candidate search only, not a complete catalog position.
- HISTORICAL_REVIEW: observed basis, publisher, unit and RMS signature; no detected difference inside the observed group. Not proof of unmodified normative quantities.
- HISTORICAL_CONFLICT: more than one observed description or RMS signature; no automatic choice.
- Original catalog norm: only after authorized comparison against the exact edition and position in the licensed application.
- Price: separately authorized source and date/region/unit; historical donor prices never automatically used.

The filter is deliberately conservative; basis flags and extra fields are not fully decoded. A matching signature is not sufficient to validate a norm. Textual differences may produce false conflicts. Catalog variants must not be collapsed based on fuzzy matching. Inspect complete ATH modifiers during human qualification.

## Integration gates

1. Reuse existing PowerShell adapter and JSONL indexes outside the app. No proprietary files, donor records, price data, runtime DLLs or executable files in Git, CI or cloud build contexts.
2. Confirm license/permission for local extraction, search and any further use; keep data external until confirmed.
3. On licensed Norma STANDARD, choose 10 representative positions and test an ATH/ATH2 import, exact basis selection, original RMS enrichment, save/reopen and semantic comparison. Preserve KST originals. No binary KAT/KST decoding or undocumented DLL dependency in this scope.
4. Only after verification map approved position-level metadata to current load_source_csv fields (code, edition, description, unit, locator etc.) using existing dataset permission controls. Table-only metadata must never be treated as a full position.
5. The present PriceEntry stores PLN_NET_FULL_WORK, not resource prices. Do not map RMS prices from MDB into it. Prefer pricing in Norma; only implement a resource price model if the round-trip demonstrates that it is necessary. Validate the licensed price source, validity and units.
6. Reuse external ATH generator only after locating its source and verifying compatibility. Compare a new representative estimate against a human-prepared one in Norma, including quantities, units, actual bases, RMS and totals.
7. No UI, infra or schema expansion unless these tests expose a concrete need.

## Stop rule

Draft remains unmerged until review. No claims of catalog verification, full-suite regression, or production readiness from a historical donor audit alone.
