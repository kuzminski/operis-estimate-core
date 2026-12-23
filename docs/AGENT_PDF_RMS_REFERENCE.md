# Detailed PDF RMS evidence recovery (P0)

An ATH containing only a bill of quantities does not provide missing norms.
For matching Norma prints, recover the visible historical effective RMS
observations as an independent, private review packet:

    python tools/norma_reuse/pdf_rms_reference.py --ath PRIVATE_BOQ.ath --boq PRIVATE_BOQ.pdf --blind PRIVATE_BLIND.pdf --priced PRIVATE_COMPLETE.pdf --output PRIVATE_REFERENCE.json

Requires Poppler pdftotext on PATH (layout-preserving UTF-8 output). The
supported layout is the observed numbered Norma print with a final RAZEM
for BOQ rows, numbered detailed totals, and R/M/S sections; the priced
document must have the detailed unit-rate calculation section. No OCR.
Unsupported layouts and inconsistent position numbering fail explicitly.
Every recognized position header must belong to exactly one recognized total;
an extra or truncated final position is rejected, including after a page break.
BOQ and blind totals must contain a complete physical quantity, not merely
a numeric prefix. Ungrouped decimals and three-digit groups separated by
single spaces (including nonbreaking or narrow nonbreaking spaces) are
supported. Malformed or ambiguous quantities are rejected, not truncated.
Priced unit-rate totals can contain multiple numeric columns; these are
checked for numeric layout but are not interpreted as physical quantities.
Resource-like lines with unsupported units or numeric layouts remain explicit
unclassified notes, never extensions of a previous resource name. Ambiguous
numeric or multi-column continuations are conservatively flagged for review.
Any unclassified lines prevent full RMS signature agreement and percentage
base reconciliation for the position. This is not a general PDF table recognizer.

The packet preserves position IDs, ordered quantities, printed row
signatures, names, expressions, page/header anchors and review flags.
A missing RMS section remains an open row. The three prints and ATH are
hash-bound. Basis and description anchors are diagnostics, not exact
engineering equivalence; unit wrapping can cause review flags. Examine
actual pages, including all continuations and group totals. Even matching
signatures in two exports of one estimate are not independent norm evidence.

Use the private reference to guide the existing donor-packet and
INDIVIDUAL_SCENARIO process: first identify real resources in eligible
original ATH or authorized CM/CS records, then explicitly justify physical
norms using the reference. If a resource cannot be identified, defer it.
The PDF resource code alone is not a native identity. No PDF-derived
norm is promoted to the catalogue, and no fabricated original ATH is made.

A displayed arithmetic expression is checked using Decimal and its printed
precision. When the expression reconciles to the total instead of the
unit norm, mark FIXED_TOTAL_CANDIDATE_REVIEW; never multiply a historical
fixed total by the target quantity. Percentage rows are checked against
the displayed material cost base and printed rounding intervals when the
layout explicitly indicates a single M base. The result is not native
percentage topology; unsupported or conflicting cases stay open. Rates
are not imported to the current price database. Always reprice via the
existing price profile and completion workflow.

For generalization benchmarks, keep the reference and the complete family
outside the donor corpus under test. When using it as historical evidence,
do not count it as a new independent project. Private files/reports never
belong in Git. Native Norma readback and independent target-cost validation
remain separate.
