# P0 — hybrid retrieval and agent-controlled catalog scope

This is a preferred bot-operated draft route, not P0 closure. It follows the
research direction: typed work intent, wide candidate retrieval, reranking,
hard validators, explicit structured scope, selective abstention and an
independent benchmark. Do not equate shortlist eligibility with correctness.

## Private inputs and local models

The index must be a permission-bound operational copy; the original diagnostic
index and all licensed sources stay outside Git. Existing agent_core bind-index
procedure and explicit documented license scope remain mandatory. The
embedding cache, IDs, model outputs, packets, plans and gold sets are private.
Never upload them to this public repo or to a hosted model without permission.

No dense model is downloaded automatically. In a separate environment with
numpy and sentence-transformers installed, supply an approved, already local
multilingual E5 or BGE model (and optionally a BGE cross-encoder). Test actual
model/version compatibility before production. Exact cosine scan is a
deliberate initial baseline; it avoids introducing a vector service or a
different approximate-neighbor error. For E5 use mode e5; BGE plain.

    python -m estimate.agent_catalog_models --index BOUND.sqlite --permission permit.json --model LOCAL_E5 --mode e5 --output PRIVATE_DENSE --device cpu

The sidecar is bound to the exact index, model fingerprint, IDs/order and
vector file hash. Rebuild if any source changes. The model path is not a
license grant. The baseline works without models.

## Bot workflow

1. Read the actual PDF and create an original transcription ledger, with
   explicit operations and evidence per the existing measurement contract.
   Preserve geometry uncertainty; do not fabricate dimensions. Generate:

       python -m estimate.agent_catalog_hybrid packet --index BOUND.sqlite --pdf JOB.pdf --ledger ledger.json --permission permit.json --output packet.json

   Optionally add --dense-sidecar PRIVATE_DENSE --embedding-model LOCAL_E5
   --reranker-model LOCAL_BGE_RERANKER --device cpu. Optional native probe and
   native restored reference have the same meanings as agent_catalog_batch.
   BM25 routes and table-code sibling expansion are available without ML.
   The flat catalog does not contain real chapter/assumption prose; code
   siblings are explicitly not a substitute for full hierarchical context.
   Model scores are ranking scores, never confidence probabilities.

2. Read packet.json and choose a candidate ID (not a fabricated KNR code),
   or defer. Compare function, material, DN/OD, connection, exact variant,
   unit, quantity, and explicit source evidence; do not automatically accept
   top-1. Read relevant project context. For each original source locator
   declare atomic non-overlapping required work scope and evidence. For each
   operation record which atoms its selected catalog base covers and why.
   Example (identities entirely synthetic):

       {
         "packet_sha256":"<canonical SHA printed by packet command>",
         "author":"agent",
         "scope":{"1:r1":{"required":["install","join"],"evidence":"Source specifies both activities"}},
         "choices":{
           "1:r1/operationA":{"candidate_id":"<exact ID from packet>","reason":"Compatible variant","covers":["install"],"scope_evidence":"Catalog description and source scope"},
           "1:r1/operationB":{"reason":"Joint technology unspecified","missing_facts":["joining technology"]}
         }
       }

   Every operation must have exactly one decision. Missing parameters defer
   that operation. Scope overlap or undeclared scope fails compilation. The
   graph checks the consistency of agent-declared scope, not the truth of
   engineering assumptions; all selections are draft proposals.

       python -m estimate.agent_catalog_hybrid plan --packet packet.json --decisions choices.json --output plan.json

   Only explicitly acknowledged experimental cases can use --allow-native-probe.
   No dimensions or native variant answers are manufactured.

3. Existing independent exporter validates the choices against the actual
   bound index, source, ledger and native evidence. It also checks the scope
   graph and its input bindings for the new plan schema.

       python -m estimate.agent_catalog_batch --index BOUND.sqlite --pdf JOB.pdf --ledger ledger.json --permission permit.json --plan plan.json --output PROBA_INCOMPLETE_JOB.ath --report selection.json

   Supply the same native reference arguments used for packet if applicable.
   Catalog assignment and scope coverage remain distinct from engineering
   approval. Native restore may still be tried on a partial draft, but
   unresolved source-scope gaps block ready-for-priced-trial in the resume
   stage. RMS review and final price validation remain independent. Do not
   call a partial draft complete.

4. In licensed Norma restore RMS, then use legacy_dbf_prices.py and
   native_job_resume.py as documented in AGENT_AUTONOMY.md. User rate and
   markup profile are explicit; material/equipment prices use the actual
   source period, region, exact identity and net-without-Kz convention. A
   historical valuation is not a current supplier quotation. The bot may
   propose candidate locators but must never assert absent approvals or
   supplier evidence. Missing prices remain in the exception queue.

## Price packet and repeatable profile

After native RMS restore, create a private profile JSON with fields:
period_suffix (actual quarter), folder (base variant, not the a suffix),
valuation_date (inside that quarter), region, convention
(PLN_NET_RESOURCE_WITHOUT_KZ), labor_rate (positive decimal string), and
policy {kp, kz, z, base:"RS"} (decimal percentage strings). This does
not certify that the supplied archive convention is correct.

    python tools/operis_v3/agent_price_workflow.py packet --ath RESTORED.ath --archive SOURCE.zip --profile profile.json --output price-packet.json

The packet contains exact candidates and a queue for ambiguous/missing
prices. It does not assert approval. Authorization JSON must bind
archive_sha256, convention, source_evidence and labor_evidence; both
evidence objects must be explicitly approved with real source/locator,
license_basis and permitted_use. Agent decisions bind packet_sha256
printed by the packet command, plus choices keyed by native RMS ref
(the exact candidate locator and evidence, or defer:true with reason).
Producer offers require offer_unit_vat_kz_verified:true. Unique qualified
exact prices and approved owner labor rate resolve automatically; missing
or ambiguous prices stay unresolved.

    python tools/operis_v3/agent_price_workflow.py resolve --ath RESTORED.ath --archive SOURCE.zip --packet price-packet.json --authorization price-authorization.json --decisions price-choices.json --book price-book.json --library rates.json --report price-report.json

Pass rates.json and --profile profile.json to native_job_resume (same
region/date) so markups are not reset to defaults. Use its independent
engineering and native calculation gates. For a contemporary price use
evidenced current quotes through the existing exact-identity rate library,
not historical price escalation guessed by the bot.

## Benchmark

The previous diagnostic BOQ benchmark contains proposals, not gold labels.
Freeze it as a diagnostic case; do not tune against it as locked test.
Collect independently reviewed gold cases split by project. Each gold case:
case_id, project_id, source_id, family, split (train/validation/locked_test),
reviewer, evidence, verified=true, decomposition (acceptable/incorrect),
acceptable_ids (list of exact IDs, same bound index/version), no_unique_basis
(true when no acceptable unique basis). Record modified historical RMS norms
separately. Observations must contain the same split case IDs with
retrieval_ids, ranked_ids, selected_id (null on abstention), optionally
top_score from the same ranking method. Use packet retrieval.union_ids and
candidate IDs for the trace. All labels and observations stay private.

    python -m estimate.agent_catalog_eval --gold gold.json --observations results.json --split locked_test --output metrics.json

Report retrieval, ranking, decomposition, decision error, source coverage,
accepted precision, false accepts and risk/coverage of ranking scores
(separately from calibrated confidence). Initial minimum sample for empirical
gate: 200 cases and three projects; these are project policy, not statistical
proof. A passing benchmark is not native RMS or Norma round-trip acceptance.
No training or per-family calibration is claimed by this implementation.

Remaining P0: authorized real run, true hierarchy context, verified history,
family calibration, independent locked test, native RMS and price round-trip.
