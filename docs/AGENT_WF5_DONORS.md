# Historical native ATH wf=5 donors

The donor workflow accepts original wf=4 and wf=5 historical files. The target
remains the existing flat unpriced working wf=5 ATH; this does not restore a
native catalogue position or certify catalogue norms.

Use the existing donor-packet / apply-donors stages, with a SHA-bound database,
original source files and exact position/RMS context. Do not convert an original
wf=5 source into wf=4 or replace its raw witness with the display index. The
V3/V4 importer may strip outer tabs and spaces in display columns; the adapter
checks that known projection against the actual source and requires the original
link fields in the context ledger.

- Neutral absolute unit norms may be transferred as historical observations
  after the usual unit, scope and variant checks.
- Modified positions, effective norms, compound bases and verified arithmetic
  expressions need a SCENARIO_ANALOGY choice with a nonempty
  `effective_norms_reason`. This is an agent engineering decision, not a
  catalogue approval. The original nz/ij/np and effective unit norm are
  retained in the trace. Supported expressions use bounded Decimal addition
  and multiplication of nonnegative decimals; no evaluation of arbitrary code.
- Fixed material totals require the existing explicit target material
  override. Never scale the source fixed total as a unit norm.
- Percentage material links are resolved by local RMS link identifiers.
  The historical amount and base must reconcile within bounded rounding;
  the new draft preserves percentage topology but no historical price.
- INDIVIDUAL_SCENARIO can select verified physical resources from either
  format and assign independently justified norms. A native custom material
  with an actual blank catalogue code and flag 3 retains that blank code.
  Do not fabricate a code or give an empty code exact-match price status.
- Unsupported formulas, negative source quantities, inconsistent percentage
  values and unidentified resources remain in the exception queue. A valid
  identity-only observation does not qualify the original full norm.

Use the existing price packet and delivery workflow afterwards. Read back the
new ATH, preserve the complete BOQ scope, and record native Norma acceptance
separately. Do not copy the historical valuation or publish private sources.


## Extended wf=4 and related source families

A newer Norma export can still declare wf=4 while using typed master
records (R/M/S with a zero flag) and a four-field position quantity. Its RMS
links still use the legacy three-field norm and scalar np flag, not wf=5
local link IDs. The adapter verifies the original layout rather than changing
the header. For this variant, or modified legacy positions, use explicit
scenario mode and a documented effective-norm reason. Transfer only norms
whose quantity reconciles to the source, including bounded Decimal
addition/multiplication when the stored result agrees. Do not infer hidden
modifiers from the final amount. Legacy material percentage bases consist
only of the physical material links flagged np=1; independent np=0 resources
do not contribute to that base.

Native custom materials may have an empty catalogue code with a supported
native flag. Preserve the code and name as stored; identity validation is
separate from full-position norm qualification.

For private donor imports, preserve the original source bytes, exact section
and link witnesses, SHA-256, historical values and the prior database.
Identify genuine same-investment complementary documents in the optional
`reference_source_family(pair_id, family_id, relationship)` table; such a
family receives one vote in technology-default comparisons, with conflicting
observations abstaining. Files remain separately searchable donors. A
trusted-designer label records the owner's assessment, not normative approval
or extra votes. The private databases and original source documents are not
repository assets.
