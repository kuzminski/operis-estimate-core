# STANDARD ATH qualification — 2026-12-21

Scope: interpret known native serialization defaults conservatively, and separate catalog basis identification from historical RMS equivalence. Owner's three-position restored ATH is a limited calibration sample. It is not a vendor specification. No automatic catalog assignment, price export, or assertion that a donor's RMS is original. The authoritatively restored RMS remains Norma's responsibility.

Recognize wcn eight ones, np=0/0/0 or 1/0/positive numeric reference, and op=M/0 only for percentage material with the neutral np pattern, only when pd5 KATSRC_KATAL agrees with the full pd code. Preserve additional basis text, analogies, multipliers, unknown flags, and unsupported legacy fields for review. Raw-source-backed qualifying rows receive STANDARD-1 evidence keyed to source SHA-256. No clearing of flags inferred from summarized data.

Replay into a new private copy:
    python tools/norma_reuse/ath_field_rules.py --base EXISTING.sqlite --input ORIGINAL_ATH_DIRECTORY --output QUALIFIED.sqlite

Replay checks all retained position identity fields (except regenerated review markers), raw RMS links and master identity. Missing original SHA-256 leaves the old rows unchanged. Run donor_audit.py against the new database. Future ingest uses the same rules.

Historical conflict statistics are preserved. When such a group contains a source-backed native catalog basis with no remaining review markers, offer CATALOG_BASIS_REVIEW (separate description/native-unit variants) for explicit human selection in the existing price-free ATH template. Do not copy RMS. Ordinary conflicts without native evidence remain blocked. PDF hints remain non-selectable.

Results from the 64-record private ATH + PDF database:
- 49/50 appended source files replayed (2,249 positions); one expected source hash missing, 14 Stage 2 sources unchanged.
- 1,077 marker strings changed, 412 cleared; 412 raw-backed native basis evidence rows.
- 691 -> 1,103 eligible historical observations; 222 -> 270 historical groups.
- 149 -> 152 nonconflicted groups; 73 -> 118 conflict groups (new observations expose differences).
- 148 -> 293 candidate variants with accepted status, supported basis syntax and native unit shape; 147 -> 227 distinct codes meeting these technical export preconditions. These are reviewable, not verified or automatically assigned.
- All 2,950 positions, 11,536 RMS links, 4,663 master rows and 1,678 PDF observations unchanged in count; no dangling links, no prices imported, SQLite integrity OK.
- Six new synthetic helper tests passed locally; reference replay 3/3 positions cleared of default markers, 20 RMS links preserved. Full Django suite and Windows acceptance for broader exports not yet executed.
- Private database remains outside Git. No private source names, norms, or raw data committed.
