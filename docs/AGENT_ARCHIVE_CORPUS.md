# Private archive increment — family-safe donor corpus

The generic ingest_ath importer alone does not populate the V5+ donor_source,
ath_position_context and reference_source_family contracts. New rows without
those records cannot be used by donor-packet or technology-defaults.
Use this additive wf=4 archive importer for an independently reviewed manifest.

    python tools/norma_reuse/ingest_archive.py --base PRIVATE_V5.sqlite --output PRIVATE_V6.sqlite --manifest PRIVATE_MANIFEST.json --directory PRIVATE_FLAT_ATH --report PRIVATE_AUDIT.json

Manifest example (replace placeholders with verified values):

    {"base_sha256":"EXPECTED_SHA", "license_basis":"DOCUMENTED_BASIS",
     "permitted_use":"PRIVATE_WORKING_OBSERVATIONS",
     "sources":[{"file":"sample.ath","sha256":"EXPECTED_SOURCE_SHA",
                 "family_id":"PROJECT_A","status":"ATH_ONLY_CANDIDATE"},
                {"file":"heldout.ath","sha256":"EXPECTED_SOURCE_SHA_2",
                 "family_id":"PROJECT_B","status":"HOLDOUT_BENCHMARK"}]}

Only ATH_ONLY_CANDIDATE sources enter the output. REVIEW_PROJECT_VARIANT,
BENCHMARK_INPUT and HOLDOUT_BENCHMARK are parsed and counted but not inserted.
Group complementary scopes under a single family ID. An operator must check
all older aliases/revisions in the base before calling a family independent:
the importer cannot infer undeclared historical family identities. Do not
classify a combined estimate and its component documents as independent.
Retain original ATH files outside Git; apply-donors needs the source bytes.
Use the output SHA in the existing workspace donor-packet and
technology-defaults commands; then apply-donors and finish-working.
New observations retain source quantities and exact RMS topology for
reconciliation, not current BOQ quantities or historical price rates.

Compare candidate-key and eligible RMS coverage before/after, then evaluate
on a physically separate project family. Freeze inputs, mask source bases
only on copies, measure per-row catalogue identity, edition, unit, variant,
RMS, false completions and price coverage. A candidate key is not a
qualified norm. Native Norma save/reopen remains separate. Never publish
actual manifests, sources, prices, private DBs or project names in Git.
