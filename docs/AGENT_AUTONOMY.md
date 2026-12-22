# Agent autonomy — catalog-first P0

## Entry point

Use AGENTS.md as the routing contract. The legacy Django and individual RMS
exports are not the default for a catalog BOQ. Read scanned PDFs as images,
preserve original source row counts and create the transcription ledger.

```sh
python -m estimate.agent_catalog_batch --index INDEX.sqlite --pdf JOB.pdf --ledger ledger.json --permission permission.json --auto --allow-native-probe --output PROBA_INCOMPLETE_JOB.ath --report selection.json
```

The auto proposal adds work-function and joining-technology checks; all
conflicts must still pass the independent selection validation. Refine the
reported unresolved queue using exact IDs from the index. Use `--plan`
instead of `--auto` for explicitly justified choices. A 90% source coverage
gate is a minimum target; it neither approves engineering scope nor replaces
native restoration. Preserve all remaining source positions.

## Legacy RMS price archive

Use the supplied, permitted ZIP, keeping data private and out of Git.
The legacy DBF parser reads CM (average materials), CS (equipment),
ROB (regional/branch labor), and CP (producer offers). Select one folder,
never merge variants. For separate Kz, select the ordinary non-a folder,
verify that it contains net sales prices without Kz, and record the
source convention. The a folder has different pricing bases. Historical
reference: https://bzg.pl/poradnik/artykul/jak-w-pelni-wykorzystac-cenniki-promocji-i-orgbud-serwisu-w-programach-norma/id/19731

```sh
python tools/operis_v3/legacy_dbf_prices.py --ath RESTORED.ath --archive 1kw2026.zip --folder 1kw2026 --period 126 --region ZP --report price-candidates.json
```

Use the actual published quarter, not the current date. The report records
archive hash, DBF table and physical record, price and unit code, original
RMS identity, candidate rank and position context. Primary commodity and
specification conflicts are rejected; generic ETOs and unconfirmed pressure
classes, variants or producer offers must remain proposals. All candidates
are unapproved by default. A unique non-generic ETO + unit + compatible
name/parameters may be resolved after source authorization; exact code alone
is insufficient. The R rate can be supplied by the owner.

For an explicitly approved historical baseline, add `--date YYYY-MM-DD
--policy policy.json --book book.json --library-out rates.json` to the
command (use a new report path). The date must be in the actual quarter.
Policy keys: archive_sha256, convention = PLN_NET_RESOURCE_WITHOUT_KZ,
source_evidence, choices keyed by native RMS ref. Evidence fields: source,
locator, license_basis, permitted_use, approved. Choices for ambiguous
prices include locator (exact report DBF record) and engineering evidence;
CP choices also require offer_unit_vat_kz_verified=true. Owner labor override
uses owner_price and evidence. Do not invent permission records.

If missing or more recent prices are necessary, obtain actual supplier
quotes with technical specification, unit/pack, VAT, delivery costs and
timestamp. Convert to net resource-unit price only with documented evidence
and add to the existing native exact-identity library schema. Use the
correct publication/valuation date; never extend a historical date range
to claim that a price is current. No automatic network scraper included.

Resume via native_job_resume (rates.json, scope evidence, source draft report)
then native_full_pricing (see NATIVE_CATALOG_CLOSURE.md). If any price or
engineering scope is missing, deliver the exception queue, not a purported
complete estimate. User-supplied licensed data remains private.

## Acceptance

- Real PDF transcription and source row coverage, including unconfirmed
  geometry and contradictory cable sections.
- Native RMS restoration, correct technical roles, no disguised individual
  basis, no invented numeric norms.
- Differentiated price evidence and no duplicated Kz.
- Read-back and licensed Norma UI acceptance of a fresh CLI-generated ATH.
- No production claim based on synthetic CI alone.
