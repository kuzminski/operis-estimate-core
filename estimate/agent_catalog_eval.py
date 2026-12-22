"""Independent project-split benchmark; never treats candidate eligibility as gold."""
import argparse
import json
import math
from collections import defaultdict
from pathlib import Path
from estimate import agent_core as core
from estimate import agent_draft as draft


def ratio(a, b):
    return a/b if b else None


def evaluate(gold, observations, split="locked_test", min_cases=200, min_projects=3):
    if split not in ("validation","locked_test"):
        raise ValueError("Use validation or locked_test for evaluation")
    cases = gold["cases"]
    projects = defaultdict(set)
    by_id = {}
    for c in cases:
        ident = core.field(c["case_id"])
        project = core.field(c["project_id"])
        if ident in by_id or c["split"] not in ("train","validation","locked_test"):
            raise ValueError("Duplicate case or unknown split")
        projects[project].add(c["split"])
        by_id[ident] = c
    if any(len(s)>1 for s in projects.values()):
        raise ValueError("Project leakage across benchmark splits")
    expected = {i:c for i,c in by_id.items() if c["split"]==split}
    observed = {}
    for o in observations["cases"]:
        ident = core.field(o["case_id"])
        if ident in observed:
            raise ValueError("Duplicate observation")
        observed[ident] = o
    if not expected or set(expected) != set(observed):
        raise ValueError("Observations must cover the exact selected split")
    recall = {10:0,50:0,100:0}
    top1 = mrr = eligible = accepted = correct = decomp = 0
    source_rows = defaultdict(list)
    scores = []
    errors = defaultdict(int)
    for ident,c in expected.items():
        if c.get("verified") is not True:
            raise ValueError("Gold decision must be independently reviewed")
        core.field(c["reviewer"]); core.field(c["evidence"]); core.field(c["family"])
        source = (c["project_id"],core.field(c["source_id"]))
        if c["decomposition"] not in ("acceptable","incorrect"):
            raise ValueError("Independent decomposition label required")
        d = c["decomposition"] == "acceptable"
        decomp += d
        acceptable = c["acceptable_ids"]
        if not isinstance(acceptable,list) or len(set(acceptable)) != len(acceptable):
            raise ValueError("Invalid gold identities")
        if bool(acceptable) == bool(c.get("no_unique_basis")):
            raise ValueError("Label acceptable identities OR no unique basis")
        o = observed[ident]
        retrieved, ranked = o["retrieval_ids"],o["ranked_ids"]
        if (not isinstance(retrieved,list) or not isinstance(ranked,list)
            or len(set(retrieved))!=len(retrieved) or len(set(ranked))!=len(ranked)
            or not set(ranked)<=set(retrieved)):
            raise ValueError("Invalid retrieval/ranking trace")
        selected = o.get("selected_id")
        if selected is not None and selected not in ranked:
            raise ValueError("Selected identity outside ranking")
        hit = bool(d and selected is not None and selected in acceptable)
        assigned = selected is not None
        accepted += assigned
        correct += hit
        source_rows[source].append((assigned,hit))
        if d and acceptable:
            eligible += 1
            for k in recall:
                recall[k] += bool(set(retrieved[:k]) & set(acceptable))
            top1 += bool(ranked and ranked[0] in acceptable)
            first = next((i for i,x in enumerate(ranked,1) if x in acceptable),None)
            mrr += 1/first if first else 0
        if not d:
            errors["decomposition"] += 1
        elif acceptable and not set(retrieved)&set(acceptable):
            errors["retrieval"] += 1
        elif acceptable and (not ranked or ranked[0] not in acceptable):
            errors["ranking_or_filter"] += 1
        elif not hit and (assigned or acceptable):
            errors["decision"] += 1
        score = o.get("top_score")
        if score is not None:
            if not isinstance(score,(float,int)) or isinstance(score,bool) or not math.isfinite(score):
                raise ValueError("Invalid ranking score")
            scores.append((score, bool(d and ranked and ranked[0] in acceptable)))
    n = len(expected)
    metrics = dict(cases=n, projects=len({c["project_id"] for c in expected.values()}),
                   decomposition_acceptable=ratio(decomp,n),
                   recall_at_10=ratio(recall[10],eligible),recall_at_50=ratio(recall[50],eligible),
                   recall_at_100=ratio(recall[100],eligible),top1=ratio(top1,eligible),
                   mrr=ratio(mrr,eligible),accepted=accepted,accepted_precision=ratio(correct,accepted),
                   false_accept_rate=ratio(accepted-correct,accepted),operation_coverage=ratio(accepted,n),
                   source_count=len(source_rows),
                   source_full_coverage=ratio(sum(all(x[0] for x in v) for v in source_rows.values()),len(source_rows)),
                   source_correct_full_coverage=ratio(sum(all(x[1] for x in v) for v in source_rows.values()),len(source_rows)))
    curve = []
    # Tied scores enter together. This is diagnostic ranking-score risk, not calibration.
    if len(scores)==n:
        groups=defaultdict(list)
        for score,hit in scores:
            groups[score].append(hit)
        seen=good=0
        for threshold in sorted(groups,reverse=True):
            group=groups[threshold];seen+=len(group);good+=sum(group)
            curve.append(dict(threshold=threshold,coverage=seen/n,risk=1-good/seen))
    bounds = {"recall_at_10":.95,"recall_at_50":.98,"top1":.92,
              "accepted_precision":.98,"operation_coverage":.85,"source_full_coverage":.90}
    gates = {k:metrics[k] is not None and metrics[k]>=v for k,v in bounds.items()}
    enough = n>=min_cases and metrics["projects"]>=min_projects
    return dict(split=split,metrics=metrics,error_stage=dict(errors),risk_coverage=curve,
                empirical_gates=gates,minimum_sample_met=enough,
                benchmark_pass=split=="locked_test" and enough and all(gates.values()),
                native_rms_and_norma_roundtrip="NOT_EVALUATED",
                production_approved=False)


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ("gold","observations","output"):
        p.add_argument("--"+name,type=Path,required=True)
    p.add_argument("--split",choices=("validation","locked_test"),default="locked_test")
    a=p.parse_args()
    result=evaluate(draft.read_json(a.gold),draft.read_json(a.observations),a.split)
    draft.write_json(a.output,result)
    print(json.dumps(result["metrics"]))


if __name__=="__main__":
    main()
