# Autonomous scenario pricing (W4, first integrated slice)

Base: merged PR #8. Existing native catalogue valuation remains the default
when no donor revision is active. When a donor revision is active, both
price-packet and resolve-prices bind the donor ATH, not a stale native file.

## Private workflow

After donor-packet and apply-donors, run:

    python -m estimate.agent_workspace --job PRIVATE_JOB price-packet
    python -m estimate.agent_workspace --job PRIVATE_JOB resolve-prices --decisions PRIVATE_PRICE_CHOICES.json
    python -m estimate.agent_workspace --job PRIVATE_JOB deliver --scope PRIVATE_SCENARIO_SCOPE.json

The price archive, profile and actual authorization record are the same
inputs as before. Use the actual historical period and net resource price
without Kz when Kz is added separately. The price book is not a current
quotation. Do not invent an authorization, a price, or source metadata.

Copy the scope.template.json from the active donor revision. It binds the
original handoff hash, donor ATH hash and donor report hash. Per position:
scope_complete is a boolean, reason explains the engineering decision,
required_materials contains the existing material constraints. For a
donor previously marked incomplete, scope_completion_reason must explain
why the observed RMS now cover the operation (or leave it unresolved).
The agent may use the owner-authorized dominant historical technology
defaults from PR #8; current BOQ values and soil categories take precedence.

## Delivery

- PROBA_DONOR_UNPRICED_FULL.ath: exact copy of the active donor ATH.
- scenario-valuation.csv: all operations, scenario price where the whole
  operation has a supported scope and all rates, otherwise blank and reason.
- scenario-pricing.json: resource calculations, explicit percent base,
  per-link Decimal rounding and markups, source and rate evidence.
- scenario-price-matches.json: rate match/ambiguity diagnostics.
- delivery.json: partial_net, scenario_net (only if all operations and
  source scope are covered), task queue. The conventional net field is null;
  this is never a native catalogue total or a production approval.

No historical price is copied from a donor. No native catalogue marker is
fabricated to reach the existing arithmetic. The strict native calculation
and native ATH writer remain unchanged by default. Missing rates or
unresolved scope do not become zero. The scenario path uses the same
per-resource calculation and explicit local percentage topology.

Native read-only acceptance of Bialegi V4 has been observed by the owner
(including displayed RMS for a sample). That does not qualify prices,
mixed priced/unpriced ATH semantics, editing or native save/reopen.
This iteration deliberately does not embed scenario prices in the ATH.
The next slice must qualify mixed price states, shared resource prices,
percentage costs and native totals; extend RMS adaptations separately.

## Verification

Run the existing synthetic V3 suite and workspace end-to-end suite. The
new workspace test uses a real synthetic wf=4 file, SQLite observation,
donor application, synthetic DBF, price resolution and delivery; checks
114.30 PLN partial scenario net, absent full total, preserved unpriced ATH,
no fabricated native marker, stale scope rejection and price invalidation.
Actual private source archives, results and commercial price rows remain
outside Git.
