# Agent workbench (private, provisional ATH)

The assistant is the decision maker, not a deterministic top-1 selector. The
existing hybrid packet is the starting point. Read the actual source PDF and
use an original ledger; distinguish material-only lines from installation,
avoid double-counting, and identify contradictory specifications. Agent
scenario assumptions are allowed but never presented as source facts.

1. Prepare the hybrid packet using the bound catalog as documented in
   AGENT_HYBRID_CATALOG.md.
2. Run `python -m estimate.agent_workbench view --packet packet.json --output view.json`.
   Use --source and --limit to inspect one source group in detail.
3. For an inadequate shortlist, write a private request JSON with
   packet_sha256 and queries keyed by operation. Each query has reason and
   either text (alternate technical terminology) or code (exact catalogue
   basis). Run `python -m estimate.agent_workbench refine --packet packet.json
   --requests search.json --index BOUND.sqlite --permission permit.json
   --output packet2.json` (same native reference arguments as initial packet).
   Search only expands candidates; original description, quantity, unit,
   measurement assumptions, printed basis and hard conflict checks remain.
   The new packet hash invalidates older decisions. Inspect the new view.
4. Write agent decisions in the existing hybrid format; one or more JSON
   shards, each with current packet_sha256, choices and scope. Shards must
   contain complete disjoint source groups; jointly every operation/source
   must be covered exactly once. Allow dimension-unconfirmed candidates
   only with --allow-native-probe and a nonempty dimension_evidence explaining
   the proposed criterion and what must be verified in Norma. Hard conflicts
   remain blocked. Use explicit defer for unknown source facts. A trial is
   not a native variant confirmation or engineering approval.
5. Export:
   `python -m estimate.agent_workbench export --packet packet2.json
   --decisions choices.json --index BOUND.sqlite --permission permit.json
   --pdf JOB.pdf --ledger ledger.json --plan plan.json
   --output PROBA_INCOMPLETE_JOB.ath --report selection.json --allow-native-probe`.
   The existing batch exporter independently rebuilds original source rows,
   checks IDs and actual catalogue eligibility, and produces all positions,
   including unresolved placeholders. No RMS values are guessed. Resume
   using actual native Norma-restored RMS, price packet and native_job_resume.

Private inputs, outputs, model weights, decisions and project data stay out of
Git even for a private repo. Do not equate catalogue assignment with correctness.

## Measured-length partitions

An agent may divide a measured source into exclusive same-unit
`partition_<label>` operations, each with a decimal-string
`inputs.part_quantity` and explicit assumptions. At least two parts are
required and their sum must equal the original source quantity exactly.
Do not mix with other roles or replace a printed source basis. Unknown
placement or technology is represented as a deferred part, not discarded.
For an explicit compiled plan the exporter rebuilds source and unit
bindings and independently reassesses the chosen IDs rather than repeating
the entire retrieval, reducing redundant database work.
