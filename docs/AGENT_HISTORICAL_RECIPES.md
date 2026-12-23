# Historical work recipes — document-level retrieval

The earlier Office Workflow Assistant concept proposed technology recipes and
a representative master estimate rather than individually replacing isolated
positions. OPERIS already implements source-bound geometry defaults, measured
partitions, historical RMS, pricing and genuine working ATH delivery. This
increment adds cross-position document context to the existing donor packet
instead of another estimator or a hardcoded company recipe.

## Agent execution

1. Read the BOQ and prepare/export using the existing workspace.
2. Run donor-packet using the newest qualified private donor SQLite and its
   independently verified SHA-256. The workspace includes recipe_context.
   For standalone donor retrieval, use --recipe-context explicitly.
3. Inspect the best historical documents: potential target matches, exact
   identity/edition/unit observations, weaker same-unit lexical observations
   and distinct donor positions. A single donor may match several target
   rows; these are not verified one-to-one correspondences. Only documents
   with at least two distinct donor positions are shown, at most five.
4. Use unmatched historical position descriptions as a checklist to inspect
   the actual BOQ, drawings and specification: e.g. bedding, spoil disposal,
   backfill, reinstatement, pressure tests, disinfection or survey. Do not
   silently add works outside the specified scope. Explicitly reconcile
   combined/split rows; retain uncertain scope in the existing exception
   queue. Do not substitute historical quantities, norms or prices.
5. Where a useful document is absent from a row's bounded shortlist, rerun
   donor-packet with the normal private query file, using e.g.:

       {"17":{"terms":["rur","pe"],"source_pair_id":"ACTUAL_PACKET_PAIR_ID",
              "reason":"Review consistent technology in comparable historical job"}}

   The selector only prioritizes matching observations in that eligible
   document; other candidates are still available subject to the shortlist
   limit. A targeted query is not approval. Select only from the fresh
   packet, verify the original ATH and apply the existing donor choice
   contract. The original source SHA, variants, materials, scope and unit
   checks remain mandatory.

6. Complete RMS with individual scenarios if needed, resolve prices and use
   finish-working. Keep unpriced rows and a concise exception report;
   do not present a partial total as project total.

## Scope of this increment

Document context is a reproducible retrieval hint, not a normative recipe,
source of quantities or price, a proof of completeness, or a new source of
KNR. It does not change standard per-row rankings unless a document-targeted
query is explicitly requested. Duplicate and noneligible documents are
excluded using the existing donor eligibility rules. The apply stage
rebuilds the packet, including the optional context when present; old
packets without context are still replayable. No commercial content, private
Drive IDs or historical prices are committed.

Next empirical qualification: blinded complete-estimate holdout by source
document hash; measure scope recall, catalog/variant correctness, RMS and
priced row coverage, false additions, time to usable ATH and native Norma
readback. Report observed improvements, not synthetic PASS as domain proof.

Source concept: shared Office Workflow Assistant discussion, sections on
technology recipes, variants, and reuse of complete master estimates.
The older CSV-only decision is not adopted: current ATH workflow supersedes it.
