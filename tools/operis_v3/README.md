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
