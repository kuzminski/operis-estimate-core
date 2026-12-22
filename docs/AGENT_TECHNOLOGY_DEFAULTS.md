# Technology defaults and donor workspace (experimental)

The owner permits autonomous draft decisions for recurring water/sewer works
where the current BOQ does not specify technology parameters. Soil category
is never inferred from previous jobs. Current BOQ quantities and explicitly
given parameters always take precedence.

## Defaults

Run after prepare/export (and after optional native reference seeding). Use
the private donor SQLite database and its independently recorded SHA-256.
Requests reference original ledger locators, not invented source text:

    [{"source_locator":"1:line 3","parameter":"bedding_thickness_m"},
     {"source_locator":"1:line 3","parameter":"bedding_plan_width_m","context_locator":"1:line 5"}]

The second request can link the relevant pipe description in the same BOQ.
Only link actual corresponding sections. This is not a geometry designer.

    python -m estimate.agent_workspace --job PRIVATE_JOB technology-defaults --db PRIVATE_DONORS.sqlite --sha256 EXPECTED_SHA --requests PRIVATE_REQUESTS.json --source-dir PRIVATE_ATH_DIR

A strict majority of relevant document hashes (minimum two voting documents)
provides a labelled draft assumption. Repeated positions in one document
do not increase its weight; mixed documents abstain but count against a
majority. A unique plurality is a suggestion, not an automatic default.
Ties, ambiguity, conflicts, and absent soil category remain unresolved.
Do not mistake the thickness of a pavement layer, the full pipe surround,
or cover above the pipe crown for bedding thickness. Trench width requires
matching diameter namespaces; bedding plan width is a separately labelled
proxy from reconciled simple original measurement formulas and a unique
nearby pipe length. The limited parser does not resolve all formulas, pipe
sections, ranges or project requirements. No historic total quantity or
historical price is copied to the new job.

## Donors in the workspace

    python -m estimate.agent_workspace --job PRIVATE_JOB donor-packet --db PRIVATE_DONORS.sqlite --sha256 EXPECTED_SHA --limit 16
    python -m estimate.agent_workspace --job PRIVATE_JOB apply-donors --choices PRIVATE_CHOICES.json --source-dir PRIVATE_ATH_DIR

Optional targeted requery: pass --queries PRIVATE_QUERIES.json to donor-packet.
Use the generated choices template. Every selected variant requires the
existing donor decision contract. Where the agent adopts a majority-based
assumption, include technology_report_sha256 at the decision root and
technology_assumptions in the corresponding choice:

    [{"parameter":"bedding_thickness_m","value":"0.1","reason":"Comparable historical majority; current BOQ does not specify thickness"}]

This example is illustrative, not a hardcoded company standard. The
workspace binds the assumption to the relevant original source row and
the current technology report. Do not select a conflicting donor because
its basis code or lexical rank matches. An explicitly justified plurality
scenario belongs in the existing decision reason/review_note, not in the
majority assumption field. No quantity is changed automatically.

The output PROBA_DONOR_JOB.ath contains unpriced historical/scenario RMS
and all original positions. The donor report records assumptions and source
hashes. The native workflow remains unchanged and separate. A native save,
mixed priced/unpriced delivery, independent qualification, and integrated
scenario valuation remain outstanding. Run both regression suites before
merge; native Norma UI acceptance is separate.
