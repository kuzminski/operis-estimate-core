# SEKOCENBUD resource identities (V9)

Use this optional path when historical ATH donors do not contain the correct
material or equipment variant. A DBF row is a resource identity and a historical
rate candidate, **not** a catalogue norm, a supplier offer, or an approval.

In a private workspace with the archive and valuation profile already bound:

```sh
python -m estimate.agent_workspace --job JOB donor-packet --db DONORS.sqlite --sha256 DONOR_SHA --price-queries queries.json
```

The optional price query file maps target ATH position IDs to one or more
requests (up to eight per position):

```json
{"28":[{"description":"Kolano kołnierzowe DN50","terms":["kolan","kolnierz","50"],"type":"M","unit_code":"020","reason":"BOQ DN50; select matching flange variant"}]}
```

Terms are normalized ASCII lowercase tokens; numerical tokens are exact.
All terms must occur in the same source name. Technical selection checks
commodity and nominal diameter; explicit PN/SDR/SN tags must match the
record, with no silent pressure-unit conversion. The agent still checks
connection, dimensions, materials, application, variants and BOQ scope.
Only CM and CS rows of the base quarter are used for new resource identities.
ROB owner labor rates and CP supplier offers remain separate pricing paths.
Only supported ATH unit codes and CP1250 encodable names are emitted;
the DBF code is retained in a generated working ATH identity, not asserted
to be a native catalogue restoration.

Select an actual locator from the position's price-resource packet, in the
normal donor choice:

```json
{"mode":"INDIVIDUAL_SCENARIO","variant_reviewed":true,"scope_complete":false,
"reason":"Explicit scenario","scope_evidence":"BOQ and source variant",
"review_note":"Check accessories and labor","individual_resources":[
{"price_locator":"<exact locator from packet>","unit_norm":"1",
"calculation":"One fitting per installation","evidence":"BOQ quantity"}]}
```

A position can combine DBF resources and verified historical identities.
Every norm is independently justified by the agent. Do not copy a price
record as a labor norm. An empty valid donor database and empty original-ATH
directory also work for individual operations built entirely from DBF
resources. The packet and archive are checked again on application.

Run the existing apply-donors, price-packet, resolve-prices and deliver stages.
For a matching active donor report, exact selected DBF rates are carried
into effective price choices after normal source authorization. A fresh
candidate must agree with the entire selected row, and ambiguous/missing
identities are not carried. Explicit choices/deferrals override carry.
No automatic authorization is created; historical date and Kz convention
are still verified by the standard resolver. Trace files retain the
original and effective price decisions. No rate or amount is included in
the unpriced donor ATH.

Scope completion is a separate engineering decision. An incomplete
scenario stays in the review queue even if all its resource rates exist.
The mixed working ATH does not establish a certified project total.
Keep all project archives, source rows, packets and reports private.
