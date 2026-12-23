# W4 — mixed priced/unpriced ATH calibration (V6)

Base: corrected PR #10 head 2f75cc50d9fce3e089fd48f01221f432f4a73799.
The ordinary scenario delivery remains report-only and the original full
unpriced ATH is kept unchanged. The delivery now additionally writes a
private scenario-book.json whose SHA-256 is bound in delivery.json.

## Explicit format probe

After a successful donor scenario delivery, use its own files:

    python tools/operis_v3/scenario_ath_probe.py --source PRIVATE_DELIVERY/PROBA_DONOR_UNPRICED_FULL.ath --book PRIVATE_DELIVERY/scenario-book.json --delivery PRIVATE_DELIVERY/delivery.json --output PRIVATE_PROBE/PROBA_MIXED_JOB.ath --report PRIVATE_PROBE/probe.json

The tool independently recalculates the scenario with the existing Decimal
engine, verifies the source/book bindings and the delivered subtotal,
preserves every active position, raw PRZEDMIAR body, basis and RMS link,
and annotates unresolved positions with BRAK WYCENY. Only completely priced
scenario positions receive financial fields. It never writes a native
catalog-restoration marker. Shared priced/unpriced resource masters are
split while retaining their actual identities, and local percent references
remain attached to the original link IDs. The displayed header sum is
only the scenario subtotal, never the whole investment value. Zero price
in a blocked position is an unresolved placeholder. This is a technical
probe, not a financial deliverable. Never use it to bid, approve, or report
the full project total.

## Native calibration gate

Check in the actual licensed Norma edition before enabling the format
in the operational delivery. Begin with the synthetic three-position
fixture (1 priced, 1 blocked with the same resources, 1 without RMS).
Expected first position:

- R = 47.00 PLN (1 r-g at 47.00)
- M = 20.30 PLN (2 units at 10.00 + 1.5% material auxiliary)
- Kz = 2.03; Kp = 30.55; Z = 9.31
- net = 109.19 PLN
- second and third positions are labelled BRAK WYCENY and show no priced
  amount; second must still retain its physical quantities and percent
  topology. All three positions remain present.

Check Costs, Positions, RMS, Markups and global resource view. In particular
Norma may unify two master records with the same resource identity on
open/recalculation/save. A merge that prices a blocked position, changes
the percentage base or changes the subtotal is a failure, even when
the file opens. Save a separate ATH in full Norma, reopen, inspect again
and retain it outside Git with screenshots and version identification.
Do not enable default mixed export until these checks pass. No native
acceptance, legal/price-source approval or production readiness is inferred
from synthetic tests.

## Native observation — Norma STANDARD 5.17.400.5 (2026-12-23)

The controlled D probe differed from the original by exactly two CRLF
separators (four bytes), before the first RMS section following PRZEDMIAR
in each of two positions. The owner observed all three positions and all
six RMS links, including both physical-material links and both percentage
links, with zero prices retained in the blocked position. A native save
retained six RMS links. The original lost the first link of each position.

The exporter now emits canonical CRLF and a blank terminating line for
PRZEDMIAR, preserving measurement formula records and tabs. A regression
test checks both mixed-position boundaries and multiple measurement lines.

The observed native subtotal is 109.18 PLN rather than the independent
calculator's 109.19 PLN. The native saved unit price is 54.59 PLN for
quantity 2; unit-price rounding is a plausible explanation, but this
single fixture is insufficient to establish the general rounding policy.
Do not globally change Decimal rounding or simply overwrite the header
to conceal a mismatch. Native financial parity and reopening the saved
probe remain open. Mixed-price export remains opt-in.

## Tests

    python -m unittest discover -s tools/operis_v3 -p "test_*.py"
    python -m unittest -v estimate.tests.test_agent_workspace

Local tests use synthetic prices and verify the split-master isolation,
blocked scope, no-RMS positions, nonzero percentage costs, original BOQ
formula preservation, expected totals and tampered price book rejection.
Actual project ATHs and prices remain private.
