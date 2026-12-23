# Independent BOQ and supplier references

Some otherwise unpriced BOQs contain aggregate RMS summaries. These are
valuable holdout targets, not unit norms or a basis for allocating the
aggregate to individual operations.

    python tools/norma_reuse/boq_aggregate_reference.py --pdf PRIVATE_BOQ.pdf --output PRIVATE_AGGREGATE.json

This narrow parser requires the numbered Polish Norma R/M/S sections and
Poppler pdftotext. Optional --proposed supplies an array of reconstructed
aggregate rows with type, name, unit, quantity. It reports exact identity
matches, missing/added resources, ambiguous identities and quantity
differences with the reference display precision. Different names or units
remain review tasks; there is no fuzzy automatic equivalence or implicit
unit conversion. A monetary materials-auxiliary placeholder is not zero.
The source summary remains a holdout for evaluation; do not use it to
derive per-position norms and then claim independent validation.
Agent should reconcile the source ledger and scope graph, including
compound rows and source requirements, before finish-working. A matching
aggregate is useful but cannot prove correct per-position allocation.

For the observed Polish Ekonom supplier PDF layout:

    python tools/norma_reuse/supplier_offer_reference.py --pdf PRIVATE_OFFER.pdf --output PRIVATE_OFFER.json

Uses pdfplumber and preserves supplier identifiers, full technical names,
units, quantities, dated net prices and validity. All line arithmetic and
printed net total must reconcile. Generic product codes do not identify
variants; transport is a separate service. Prices remain private historical
observations, not authorized current rates. Before using any quote in the
existing pricing workflow, verify dates, identity, delivery, purchase-cost
convention (Kz), and explicit authorization. Do not equate PN/DN/SDR/SN
or different pipe materials. Do not use the historical amount as a current
supplier quote. The extracted observation is not a licensed catalogue norm.

These two reference tools do not replace the existing workspace, source
transcription, scope compiler, price packet or genuine ATH handoff.
