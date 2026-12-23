# OPERIS agent contract — catalog-first cost estimate

For new jobs, use the private resumable workspace in docs/AGENT_WORKSPACE.md
(`python -m estimate.agent_workspace --job PATH ...`). The calling bot owns
engineering decisions and iterates on evidence. Return the best genuine ATH
and concise exceptions, including a priced subset only if clearly separate
from the full handoff. Never equate subset net with the job total.

When the user asks for an ATH from a BOQ, default to the autonomous
workspace, using catalog references and historical donors first. Native
Norma is an optional enrichment/acceptance path, not a prerequisite for
working estimates. Do not require manual approval of routine variants.

1. Read the actual PDF pages (images for scanned pages). Preserve all rows,
   quantities, units, supplied basis codes and conflicts. Create the page
   ledger per docs/AGENT_PDF_DRAFT.md. Treat unstated geometry and material
   variants as explicitly labelled scenario assumptions. For recurring pipe
   works, use `technology-defaults` in the workspace: prefer the current
   BOQ, then a historically dominant comparable technology. Adopt a strict
   document-balanced majority as a draft assumption without asking the owner
   about routine choices. If only a plurality is available, make a documented
   engineering scenario choice; never represent it as a source fact. Do not
   default soil category from history. Preserve source quantities. Distinguish
   bedding thickness, surround thickness, cover above crown and trench width;
   a bedding plan width is only a proxy, not a confirmed excavation width.
2. Locate the enriched catalogue index and permission record. Verify hashes
   and permissions; do not generate or assume license approvals. For a bot
   capable of reading structured candidates and writing decisions, use the
   hybrid packet -> agent choices -> scope compiler -> batch exporter route
   in docs/AGENT_HYBRID_CATALOG.md. Prefer this over iterating legacy regexes.
   Use docs/AGENT_WORKBENCH.md for compact review, targeted agent searches,
   decision shards and one-command provisional ATH export.
   Optional local embedding/reranker weights improve candidate retrieval only
   when actually available; report their absence explicitly. The legacy
   agent_catalog_batch --auto --allow-native-probe path remains a diagnostic
   fallback, not an engineering approval or proof of coverage. Every deferred
   source row must remain in the exception queue. Never call candidate text in
   a comment a catalog basis.
3. Use a first immutable native ATH from Norma STANDARD's bulk RMS restore,
   or an appropriately qualified and permission-bound native reference.
   Verify catalog identity, units, quantities and actual RMS against the
   source requirements. Do not copy historical modified norms by default.
   If native restoration is unavailable, the donor-packet and apply-donors
   workspace stages may produce an unpriced full-scope historical/scenario
   draft. Use explicit variant choices and keep the provenance report. Do not
   label this as native restoration or an approved catalogue norm. See
   docs/AGENT_DONOR_V2.md and docs/AGENT_TECHNOLOGY_DEFAULTS.md.
   Inspect recipe_context in every workspace donor-packet: use coherent
   historical documents to guide variant selection and scope review, not as
   a substitute for source BOQ quantities or authorization. If a useful
   observation is outside the shortlist, use source_pair_id with targeted
   search terms. See docs/AGENT_HISTORICAL_RECIPES.md.
   Original wf=4 and wf=5 donors are supported. For modified wf=5 effective
   norms, use SCENARIO_ANALOGY with a documented effective_norms_reason;
   preserve fixed-total and percentage semantics. Native custom materials
   retain their genuine identity, including an empty code if applicable.
   See docs/AGENT_WF5_DONORS.md.
   For compound fixed-count material variants, independently verified
   cross-donor substitutions and geometry-bound bedding conversions, use
   docs/AGENT_VARIANTS_AND_KST_BRIDGE.md. Never scale old fixed totals.
   If no complete donor norm is available, use INDIVIDUAL_SCENARIO with
   verified physical resource identities and explicitly justified unit
   norms. Do not invent catalogue norms or use unverified resource IDs.
   See docs/AGENT_AUTONOMOUS_WORKING_DELIVERY.md.
   If paired detailed Norma PDFs exist but the ATH lacks RMS, use the
   private evidence packet described in docs/AGENT_PDF_RMS_REFERENCE.md.
   Reuse only independently identified resources and justified scenario norms;
   printed effective norms and percentage/fixed totals need review.
   Prefer the match → queries → review → compile bridge in
   docs/AGENT_PDF_SCENARIO_BRIDGE.md for explicit agent choices and actual
   apply-donors integration. Do not repeat manual transcription of RMS.
   For missing physical resources, use source-bound SEKOCENBUD CM/CS
   queries with donor-packet --price-queries and select actual price_locator
   rows in INDIVIDUAL_SCENARIO. See docs/AGENT_SEKOCENBUD_RESOURCES.md.
   DBF rows witness identity and historical rates, not productivity. Exact
   selected rows are carried into price choices only after normal authorization.
   Use the isolated KST acquisition queue and hardened V1 converter only
   in a licensed dedicated Windows session; do not attach existing Norma.
4. For prices, prefer the user-supplied licensed RMS price source. Read legacy
   SEKOCENBUD DBF via `tools/operis_v3/legacy_dbf_prices.py` (see
   docs/AGENT_AUTONOMY.md). Prefer the unified price packet and explicit
   pricing profile in docs/AGENT_HYBRID_CATALOG.md for bot-controlled jobs.
   Use actual quarter, exact unit, full identity,
   evidence of source and pricing convention. Do not use the folder with
   purchase costs already included if adding Kz separately. Do not use
   one uniform material/sprzet rate unless user explicitly requests a
   technical scenario. Do not assert historical prices are today's prices.
   Use the optional propose command to narrow candidates via explicit
   technology rules. A unique candidate within the packet is not approval.
   Missing or conflicting resource prices require an exception or a
   documented supplier quote, not an implicit zero or fabricated price.
   When a BOQ contains printed aggregate R/M/S, use the independent comparison
   in docs/AGENT_INDEPENDENT_REFERENCES.md for missing or added resources.
   Supplier offers can be extracted there as dated review observations only.
5. After apply-donors, prefer finish-working for the first working valuation.
   It carries only explicit evidence-backed donor scope declarations and
   authorized rates, and emits completion-queue.json. Resolve remaining
   shared-rate, scope and RMS blockers in impact order. See
   docs/AGENT_WORKING_COMPLETION.md. For explicit stage control, run
   price-packet and resolve-prices against the active
   donor ATH, then use its scope.template.json and deliver. Record complete
   scenario scope only after review; explicit completion reason is required
   for an earlier incomplete donor. Scenario totals belong in JSON/CSV,
   not a claimed native catalogue total. Keep the full unpriced ATH intact.
   See docs/AGENT_SCENARIO_PRICING.md. Donor delivery now automatically
   produces a full-scope mixed-price working ATH if at least one operation
   is priced. Return the primary ATH in working-handoff.json and the review
   queue. Use --report-only for an unpriced handoff. The owner's acceptance
   of the observed one-cent fixture discrepancy permits working deployment,
   not a general financial tolerance or a certified project total. For native jobs without a donor stage,
   resume via native_job_resume and price via native_full_pricing; use the
   explicit native Kz group for the tested single-group contract. Read back
   every output ATH and compare identities, source scope, RMS and amounts.
   Native UI acceptance remains separate; report the tested version and
   actual observed results. Save a working KSTX in Norma where supported.
6. Do not route a catalogue job to operis_pricing.ath_price_draft,
   synthetic RMS, or a handwritten ATH writer. If tools or data are missing,
   return the best genuine partial handoff with a concrete queue and report.
   Never describe it as a complete catalogue estimate.
7. Do not publish private databases, source files, commercial rows, or user
   project documents in Git. Synthetic tests only.

For development work, run both existing CI suites. No synthetic green CI
substitutes for the real PDF → catalogue → native RMS → prices acceptance.
