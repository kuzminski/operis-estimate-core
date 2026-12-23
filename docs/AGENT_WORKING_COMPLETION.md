# Resumable working completion V11

After apply-donors, the immutable donor revision contains both:

- scope.template.json: deliberately incomplete manual review template.
- scope.agent.json: the same SHA-bound template, carrying only explicit,
  evidence-backed scope_complete=true declarations made by the calling
  agent in its donor choices. No scope is inferred from RMS presence.
  Preexisting RMS without a donor decision and incomplete scenarios stay open.

To finish a working estimate from recorded donor decisions:

```sh
python -m estimate.agent_workspace --job PRIVATE_JOB finish-working
```

This prepares the price packet if missing, resolves authorized exact prices
and previously selected source-bound DBF identities through the existing
resolver if rates are missing, then calls the normal delivery stage.
The job must already have the archive/profile and appropriate authorization
(or a previously resolved active rates revision). No permission, owner
labor rate, quote, ambiguous variant, or missing RMS is invented.

Optional --decisions PATH uses a complete price-choices document bound to
the active packet; explicit deferrals are respected. Without new price
decisions the active rates are reused. Optional --scope PATH supplies an
explicit SHA-bound engineering review, and --quotes PATH uses the existing
evidenced quote workflow. When revising an existing delivery, omitted scope
and quote files are preserved from that delivery. An unmodified call with an
active delivery is idempotent. --report-only / --no-report-only explicitly
controls the mixed ATH export mode. For an older donor revision created
before scope.agent.json existed, provide the reviewed --scope file or
reapply its original donor decisions under the new version.

Each stage is independently immutable and commits under the existing job
lock. This is a resumable single-writer workflow, not an all-or-nothing
transaction across stages. An unsuccessful stage leaves earlier successful
stages available for a later explicit retry. The normal delivery checks
still validate source scope, material constraints, actual RMS and prices;
an explicit incomplete scenario is never silently closed.

## Completion queue

The donor delivery emits completion-queue.json. It retains all blocked
positions and distinguishes:

- missing RMS;
- scope, material, and format issues;
- missing shared resource rates;
- BOQ-level source scope gaps.

Shared rate tasks are sorted first by the number of operations blocked only
by that one missing rate, then by the total affected operations. This is
decision-impact prioritization, not a financial ranking or guarantee that
repricing makes the operation complete. Candidate counts come from the
bound packet; the actual price rows remain there. The queue is generated
from the actual calculator and delivery results, so an evidenced supplier
quote already used in the calculation does not remain a false blocker.

Status reports separate RMS coverage, priced coverage and remaining
blockers. The working ATH, independent scenario report, and unpriced full
scope remain unchanged in meaning. A partial subtotal is never the project
total; the native Norma acceptance and financial certification remain open.
