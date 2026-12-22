#!/usr/bin/env python3
"""Read-back audit: compare catalog-first draft against licensed Norma export.

Never manufactures a catalog basis or considers an observation an approved norm.
The native Norma export is supplied by the operator/authorized runtime.
"""
import argparse
import json
from collections import Counter
from decimal import Decimal
from pathlib import Path
from operis_pricing import native_observations


def basis(row):
    p=row["pd"]
    if len(p)==7 and p[0] and p[1] and p[2] and p[2]==p[3]+" "+p[4] and not p[5] and p[6]=="1":
        return (p[0],p[1]+" "+p[2])
    return None


def decimal_quantity(value):
    q=Decimal(value.replace(",","."))
    if not q.is_finite() or q<0:
        raise ValueError("Invalid native quantity")
    return q


def audit(draft,restored):
    a=native_observations(draft); b=native_observations(restored)
    def by_id(doc):
        rows=doc["positions"]
        ids=[r["id"] for r in rows]
        if any(not x for x in ids) or len(set(ids))!=len(ids):
            raise ValueError("Missing or duplicate native position ID")
        return {r["id"]:r for r in rows}
    old_by_id=by_id(a); new_by_id=by_id(b)
    rows=[]
    # Norma 5.17.400.5 is observed to reorder positions while preserving IDs.
    # No ordinal/description fallback: renumbering needs a separately reviewed mapping.
    for ident in [*old_by_id,*(i for i in new_by_id if i not in old_by_id)]:
        old=old_by_id.get(ident); new=new_by_id.get(ident)
        if not old or not new:
            rows.append(dict(position_id=ident,status="ROW_ID_MISMATCH",draft=old,restored=new));continue
        old_basis=basis(old); new_basis=basis(new)
        quantity_ok=decimal_quantity(old["quantity"])==decimal_quantity(new["quantity"])
        unit_ok=old["unit"]==new["unit"]
        description_ok=old["description"]==new["description"]
        if not quantity_ok or not unit_ok:
            state="QUANTITY_OR_UNIT_CHANGED"
        elif not old_basis:
            state="UNRESOLVED_OR_CHANGED_IN_NORMA"
        elif old_basis and len(new["pd"])==7 and old["pd"][:6]==new["pd"][:6] and (
            new["pd"][6]!="1" or (len(new["pd5"])>=2 and new["pd5"][1]=="KATSRC_UNDEF")):
            # Observed in the owner's native priced multi-position save.
            # Displayed code survives, but native source qualification does not.
            state="CATALOG_SOURCE_STATUS_LOST"
        elif old_basis!=new_basis:
            state="CATALOG_BASIS_CHANGED"
        elif not description_ok:
            state="DESCRIPTION_CHANGED_REVIEW"
        elif len(new["pd5"])<3 or new["pd5"][1]!="KATSRC_KATAL" or new["pd5"][2]!=new_basis[1]:
            state="NATIVE_BASIS_MARKER_MISSING"
        elif not new["links"] or any(x!="PERCENT_REQUIRES_EXPLICIT_BASE" for x in new["issues"]):
            state="RMS_MISSING_OR_INCONSISTENT"
        elif new["issues"]:
            state="RMS_OBSERVED_PERCENT_REVIEW"
        else:
            state="RMS_OBSERVED"
        rows.append(dict(position_id=ident,status=state,quantity_ok=quantity_ok,unit_ok=unit_ok,
                         description_ok=description_ok,draft_basis=old_basis,restored_basis=new_basis,
                         draft_description=old["description"],restored_description=new["description"],
                         restored_quantity=new["quantity"],restored_unit=new["unit"],
                         native_issues=new["issues"],observed_rms=new["links"]))
    counts=dict(Counter(r["status"] for r in rows))
    restored_count=counts.get("RMS_OBSERVED",0)+counts.get("RMS_OBSERVED_PERCENT_REVIEW",0)
    return dict(draft_sha256=a["source_sha256"],restored_sha256=b["source_sha256"],
                draft_positions=a["positions_count"],restored_positions=b["positions_count"],
                draft_order=list(old_by_id),restored_order=list(new_by_id),
                order_preserved=list(old_by_id)==list(new_by_id),
                catalog_rms_restored=restored_count,counts=counts,rows=rows,
                all_catalog_rms_observed=bool(rows) and restored_count==len(rows),
                approved_norm_sets=0,prices_included=False,
                status="OBSERVATION_ONLY_ENGINEERING_REVIEW_REQUIRED")


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for k in ("draft","restored","report"):
        p.add_argument("--"+k,required=True,type=Path)
    a=p.parse_args()
    report=audit(a.draft,a.restored)
    with a.report.open("x",encoding="utf-8") as f:
        json.dump(report,f,ensure_ascii=False,indent=2)
    print(json.dumps({k:v for k,v in report.items() if k!="rows"},ensure_ascii=False))


if __name__=="__main__":
    main()
