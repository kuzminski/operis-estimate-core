# OPERIS agent contract — catalog-first cost estimate

For new jobs, use the private resumable workspace in docs/AGENT_WORKSPACE.md
(`python -m estimate.agent_workspace --job PATH ...`). The calling bot owns
engineering decisions and iterates on evidence. Return the best genuine ATH
and concise exceptions, including a priced subset only if clearly separate
from the full handoff. Never equate subset net with the job total.

When the user asks for an ATH from a BOQ, the default is a native catalog
workflow, not Django, CSV, full-work prices, or individual RMS synthesis.

1. Read the actual PDF pages (images for scanned pages). Preserve all rows,
   quantities, units, supplied basis codes and conflicts. Create the page
   ledger per docs/AGENT_PDF_DRAFT.md. Treat unstated geometry and material
   variants as unresolved or explicitly labelled scenario assumptions.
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
   Without native restoration, deliver the catalogue handoff as incomplete,
   not a priced individual estimate with fake catalogue labels.
4. For prices, prefer the user-supplied licensed RMS price source. Read legacy
   SEKOCENBUD DBF via `tools/operis_v3/legacy_dbf_prices.py` (see
   docs/AGENT_AUTONOMY.md). Prefer the unified price packet and explicit
   pricing profile in docs/AGENT_HYBRID_CATALOG.md for bot-controlled jobs.
   Use actual quarter, exact unit, full identity,
   evidence of source and pricing convention. Do not use the folder with
   purchase costs already included if adding Kz separately. Do not use
   one uniform material/sprzet rate unless user explicitly requests a
   technical scenario. Do not assert historical prices are today's prices.
   Missing or conflicting resource prices require an exception or a
   documented supplier quote, not an implicit zero or fabricated price.
5. Resume via native_job_resume and price via native_full_pricing; use the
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
