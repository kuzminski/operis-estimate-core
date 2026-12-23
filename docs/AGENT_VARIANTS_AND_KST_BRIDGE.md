# Autonomous V5 — P0 variants and P1 KST acquisition

## P0: material variants and BOQ geometry

Use the existing donor-packet / apply-donors workflow. New optional choice
fields are valid only in SCENARIO_ANALOGY:

- material_exclusions: mapping donor RMS ref -> reason. Only physical M
  entries may be removed; the original observation and reason are retained.
- material_replacements: mapping donor RMS ref -> object with pair_id,
  donor_position, rms_ref and evidence. The alternative must be in the
  fresh target candidate packet. The original source SHA, position and
  linked resource identity are independently verified; no historical
  norm or price is transferred. Same raw material unit is required.
  Each replaced item also requires material_total_overrides with explicit
  target total and evidence. Do not copy a generic ID and silently rename it.
- Fixed legacy material amounts (nz middle flag = 1) are supported only in
  the scenario path when the original amount reconciles. Every fixed item
  must receive a fresh total or be explicitly excluded. Unsupported
  modifications or formula norms still fail closed.
- The existing 1:1 joint-unit alias stays supported. A second restricted
  conversion uses kind BEDDING_VOLUME_PER_LENGTH, from m3/060 to m/040,
  factor (m3/m, positive up to 1), target_volume_m3 and geometry_evidence.
  Target volume must equal target length times factor. Only bedding/sand
  context is allowed. This is a declared scenario, not geometry inference
  or a change to the original BOQ. Percent rates remain rates, not volumes.

Do not mistake RMS presence for scope completeness. A donor with a
conflicting commodity or missing scope must remain an explicit exception.
Preserve existing RMS and all original positions. Prior reports must be
retained when applying this CLI to a previously seeded ATH; the normal
workspace flow should reproduce all decisions from the original handoff.

## P0: price candidates and proposals

The price matcher distinguishes explicit fitting shapes even in generic ETO
families, electrofusion from other fitting types, and generator/welder
equipment. It excludes wrong applications and incompatible specifications.

    python tools/operis_v3/agent_price_workflow.py propose --packet PRIVATE_PRICE_PACKET.json --rules PRIVATE_RULES.json --output PRIVATE_PROPOSALS.json

Rules are optional and keyed by RMS ref, with all_of (nonempty text list),
none_of (optional), reason and technology_evidence. Only a single eligible
CM/CS candidate within the bounded packet is proposed. This is not a
guarantee of global uniqueness; criteria are text filters, not proof of
engineering compatibility. No CP offer is implicitly selected. Proposals
are not executable rate choices; existing source authorization and variant
review remain mandatory. No invented price, no fake approval.

## P1: Norma Bridge pilot

Existing owner V1 converter source: KST Batch to ATH V1 (private copy).
The bridge generates a SHA-addressed batch and verifies its V1 CSV manifest.
It does not decode KST or run the Windows application.

    python -m tools.norma_bridge.kst_queue inventory --root PRIVATE_KST --output INVENTORY.json
    python -m tools.norma_bridge.kst_queue prepare --root PRIVATE_KST --job PRIVATE_BATCH --limit 5

The queue stages one copy per unique supported KST hash, preserves aliases,
and records unknown headers. Use a new directory per batch; repeat with
--exclude SHA for completed, verified KST. Keep queue.json and staged input
files unchanged; carry the queue and outputs together across devices.

Inspection of V1 revealed a safety defect: Get-NormaProcess ignored its
NotBefore argument and could select an already open Norma process, which
could then be forcibly closed. Do not run that unmodified converter.
Generate a private hardened copy from the exact pinned script:

    python -m tools.norma_bridge.harden_v1 --source PRIVATE_KST_TO_ATH_BATCH.ps1 --output PRIVATE_BATCH/KST_TO_ATH_HARDENED.ps1

The patch requires the actual spawned PID and refuses existing sessions and
overwrite. It removes forced termination, global dialog keyboard fallbacks
and global UIA list selection. It requires the dedicated foreground window
before the remaining Save As shortcut. This still requires a dedicated
Windows session with no other activity and an actual licensed Norma PRO
pilot; UI automation has not been qualified. If the application launches
a child process or a dialog cannot be identified, stop and inspect.
Do not defeat the guard or license restrictions.

On that dedicated workstation, dry run the private script first; then run
without -DryRun only after inspection. The script's default input/output
folders are the staged queue directories; use the manifest emitted in logs.

    python -m tools.norma_bridge.kst_queue verify --job PRIVATE_BATCH --manifest PRIVATE_MANIFEST.csv --output PRIVATE_AUDIT.json

Verification binds staged KST bytes and actual output ATH hashes, checks
active position and RMS references, flags duplicate ATH outputs and retains
failures. Results are observation candidates only, not KST equivalence or
licensed catalogue norm approval. Subsequent import must use the existing
private Donor Library source qualification pipeline.

## Outstanding

- Material identities absent from current donors (especially electrical
  works, small chambers, insulation and some armature) need new sources or
  evidence-bound individual calculation.
- Mixed priced/unpriced single ATH and native recalculation/save acceptance
  are not completed. Existing full-scope unpriced ATH plus scenario report
  remains the safe operational delivery.
- No actual KST conversion or Windows UI qualification has been performed.
- Real price resolution requires a real authorization record and price
  convention. Private inputs, commercial price rows and real project
  outputs must never be committed.
