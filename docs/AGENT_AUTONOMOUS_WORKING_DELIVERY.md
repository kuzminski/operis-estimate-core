# Autonomous working delivery V7

The owner accepts the observed 0.01 PLN difference between OPERIS (109.19)
and Norma STANDARD 5.17.400.5 (109.18) for the D calibration fixture.
Financial parity remains documented, but does not block working draft
deployment. This is not a general tolerance, an adjustment to stored
amounts, or a production approval.

## Agent execution

Follow the existing private workspace stages: init, prepare, refine when
needed, export, technology-defaults, donor-packet, apply-donors,
price-packet, resolve-prices, deliver. The calling AI owns engineering
decisions. Use current BOQ values, then the dominant comparable historical
technology; soil category is source-only. Routine choices need not wait for
owner confirmation. Missing evidence is an exception, not an invented norm.

### Individual calculations

When no full donor pattern fits, a donor choice may now specify:

    {
      "mode": "INDIVIDUAL_SCENARIO",
      "variant_reviewed": true,
      "scope_complete": false,
      "reason": "Individual engineering calculation",
      "scope_evidence": "Actual BOQ scope and technology",
      "review_note": "Check any remaining missing component",
      "individual_resources": [
        {
          "pair_id": "SOURCE_ID",
          "donor_position": "POSITION_ID",
          "rms_ref": "RMS_REF",
          "unit_norm": "0.75",
          "calculation": "1.5 resource units / 2 operation units",
          "evidence": "Explicit engineering input or documented scenario"
        }
      ]
    }

Every resource identity (R, physical M, or S) must occur in a fresh
candidate packet for the target position and be verified against the
original SHA-bound historical ATH. The norm is an agent-authored scenario
quantity, not the historical norm; each resource carries its provenance
and calculation. No invented catalogue resource codes, no percentage
resources in this first individual adapter, no overwrite of existing RMS.
An individual scenario may be marked complete only after the agent has
reviewed the full operation. Do not copy donor prices. Use targeted
retrieval to locate resources, including resources from different donors.
If a needed identity is absent, retain the exception.

### Delivery

    python -m estimate.agent_workspace --job PRIVATE_JOB deliver --scope PRIVATE_SCOPE.json

The existing report-only scenario calculation remains intact. Delivery now
also emits PROBA_MIXED_WORKING.ath when at least one operation is priced,
and working-handoff.json identifies the primary ATH, its hash, the full
unpriced fallback, the valuation CSV and the review queue. If no operation
is priced, the primary ATH remains unpriced. Explicit --report-only
suppresses mixed export. All files remain in the private job revision.
Upstream revisions invalidate downstream delivery as before.

Do not claim the partial subtotal as total investment value. Zero in a
blocked ATH position is not an actual quote. Return the primary ATH with
its exception report. The native financial parity check remains open.
The native catalogue workflow is unchanged when no donor stage is active.

## Qualification

Regression tests cover source identity, explicit norms, rejection of
percentage resources and missing evidence, default mixed export, report-only
mode, zero-priced fallback and existing revision invalidation. Evaluate
on real BOQs and in Norma separately. No commercial data in Git.
