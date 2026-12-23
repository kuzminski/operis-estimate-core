# PDF RMS → individual scenario bridge (P0)

The printed reference packet from AGENT_PDF_RMS_REFERENCE.md is evidence,
not a new native donor. This bridge reduces the bot's manual work: it
finds comparable reference operations, emits exact resource-code queries
against the existing donor and SEKOCENBUD packet builders, compacts those
results, and compiles explicit agent decisions to the normal apply-donors
format. No new ATH serializer or price calculator is introduced.

From the repo root, after workspace export, use the actual active unpriced
ATH target (the same file donor-packet uses):

    python -m estimate.agent_pdf_scenario match --target TARGET.ath --reference REFERENCE.json --output MATCH.json

Read the candidates and check the current BOQ/project description, source
technology, unit, modifiers and edition. Fill mapping_template, e.g.:

    {"schema":"operis.pdf-scenario-map.v1","target_sha256":"...","reference_sha256":"...",
     "positions":{"TARGET_ID":{"reference_position":"1","reason":"Comparable operation; evidence..."}}}

Do not map by ordinal alone. Matching unit spelling does not imply matching
geometry or material variant. A different unit requires a separate
engineering conversion using existing scenario tools. An empty mapping is
allowed for retrieval but cannot manufacture an estimate.

    python -m estimate.agent_pdf_scenario queries --target TARGET.ath --reference REFERENCE.json --mapping MAP.json --donor-queries DQ.json --price-queries PQ.json
    python -m estimate.agent_workspace --job JOB donor-packet --db DONORS.sqlite --sha256 SHA --queries DQ.json --price-queries PQ.json --limit 30

If no price archive/profile is available, omit --price-queries. The exact-code
query form allows more than eight (up to 100) resource searches for complex
operations without relaxing the old term-query limit. Code and unit are
not proof of name/specification compatibility; select actual identities
only after reviewing them. DBF queries remain subject to the existing
dimension/rating checks. The code match is literal, not a fuzzy code
conversion. A percentage identity can be retrieved only by explicit
percentage code/type/unit from eligible original ATH.

    python -m estimate.agent_pdf_scenario review --target TARGET.ath --reference REFERENCE.json --mapping MAP.json --packet DONOR_PACKET.json --output REVIEW.json

For each chosen position author the decision JSON, bound to SHA256 of
REVIEW.json. Omit unresolvable resources or positions and keep scope false.
Use actual candidate_id values from the review:

    {"review_sha256":"...","positions":{"TARGET_ID":{"variant_reviewed":true,
      "scope_complete":false,"reason":"...","scope_evidence":"...","review_note":"...",
      "resources":{"1":{"candidate_id":"...","evidence":"Current material and effective norm applicable"},
                   "2":{"candidate_id":"...","evidence":"Current BOQ physical count",
                        "target_total":"3"}}}}}

The optional target_total is mandatory ONLY for a detected fixed-material
total; the bridge divides the actual current total by the actual target
quantity exactly. It never scales the old total. Other supported absolute
rows use the printed effective norm after explicit agent review. If the
current norm needs a different productivity or quantity, use the existing
agent-authored individual scenario instead. Conflicting/unclassified print
rows stay open. The bridge never silently treats missing rows as zero.

A single reconciled material percentage can be carried only after explicit
percentage_base_review text, an original verified ATH percentage identity,
and selection of every printed physical material row in that base. No
percentage rate from DBF, no synthetic resource code, no assumed topology.
The generic INDIVIDUAL_SCENARIO writer now also supports a single explicit
material percentage: add base_refs (the 1-based resource-list indices of
the actual absolute M rows) to a verified historical percentage resource
spec. No empty, repeated, nonmaterial or self base. The existing ATH
readback and calculation handle the remapped topology.

    python -m estimate.agent_pdf_scenario compile --target TARGET.ath --reference REFERENCE.json --mapping MAP.json --packet DONOR_PACKET.json --review REVIEW.json --decisions REVIEW_CHOICES.json --output DONOR_CHOICES.json
    python -m estimate.agent_workspace --job JOB apply-donors --choices DONOR_CHOICES.json --source-dir ORIGINAL_ATH_DIR
    python -m estimate.agent_workspace --job JOB finish-working

Review is rebuilt against the exact target, reference, mapping and donor
packet. The output retains source digests and per-resource print position,
page, row and agent evidence; application reopens genuine source files.
The reference packet remains a derived observation: regenerate it with the
latest parser from the original ATH and three PDFs before use. An agent's
scope declaration is allowed only if every reference row is represented
and no position print issue remains; this is not human engineering signoff.
If no valid choices exist, continue the regular donor/individual workflow.
Use the normal price authorization, profile and rate decisions. The bridge
does not approve prices or certify a total, and is not native Norma
acceptance. Keep all input/output files private. Do not use the target's
reference as independent generalization evidence.
