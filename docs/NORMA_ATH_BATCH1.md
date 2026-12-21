# Incremental ATH acquisition — 2026-12-21

This batch extends the historical Stage 2 SQLite database, not the manufacturer's normative catalog. No production migration or verified norms. All source data stays outside Git. Existing prices, quantities, header identities and measurement lines are removed in the derived copy; work descriptions and source filenames can still be confidential. No claim of full anonymization.

Run on permitted private data:
    python tools/norma_reuse/ingest_ath.py --base PATH_TO_STAGE2.sqlite --input PATH_TO_ATH_DIR --output PATH_TO_NEW.sqlite --license-basis "documented basis" --permitted-use "documented scope"
    python tools/norma_reuse/donor_audit.py PATH_TO_NEW.sqlite
Use the resulting SQLite as --donors in norma_template.py. No UI change. Do not copy data into Git or cloud builds.

## Results: first supplied batch
- Folder inventory: 892 files (407 KST, 34 ATH); KST not decoded.
- ATH: 34 input files, 30 added, 4 skipped by SHA-256, 0 parser rejections. 202 inactive positions excluded from newly added files.
- 14 -> 44 source records; 670 -> 1822 positions; 1194 -> 3319 RMS definitions; 2615 -> 7070 links.
- 201 -> 408 distinct nonempty observed catalog/type/position triples; +207, not verified normative entries.
- Existing conservative qualification: 171 -> 221 groups; 112 -> 148 with no detected conflict; 59 -> 73 conflicts; 420 -> 686 eligible observations. This does not certify original RMS.
- SQLite integrity OK; 0 dangling RMS links; explicit price and project header fields empty.
- New synthetic importer tests: 4/4 PASS. Full Django suite not run.
- Inactive variants, extra basis fields and observed modification flags handled conservatively; original ATH flags are not fully decoded. Source byte deduplication is not semantic deduplication of revisions.
- KST and other formats are not included in this batch; convert KST in licensed Norma, keep originals. Current output remains private and needs licensed use and Norma round-trip.

Do not claim production readiness, price coverage, normative equivalence or fully independent evidence from the source count.
