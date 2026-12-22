"""Traceable measured-work transformations; no inferred geometry or norm values.

Each source row is represented by one or more output rows, with exact Decimal
arithmetic and explicit engineering assumptions. This is a measurement ledger,
not a claim that the chosen technology or catalog resources are correct.
"""
from decimal import Decimal
import re

def number(value):
    if not isinstance(value,str) or not re.fullmatch(r"\d+(?:[.,]\d{1,12})?",value):
        raise ValueError("Expected explicit nonnegative decimal string")
    n=Decimal(value.replace(",","."))
    if n<=0:
        raise ValueError("Measurement must be positive")
    return n

def unit(value):
    from estimate.agent_catalog_rank import unit_key
    return unit_key(value)

def text(value):
    if not isinstance(value,str) or not value.strip() or any(ord(c)<32 for c in value):
        raise ValueError("Missing or unsafe measurement evidence")
    return value.strip()

def transform(source, operations):
    """Emit derived rows; source quantity is never overwritten.
    Supported roles: identity, piece_set, joints, trench_excavation, trench_bedding,
    trench_backfill, trench_compaction, trench_bedding_length, length,
    catalog_scale, partition_<label>. Explicit assumptions required for nonidentity rows.
    """
    source_id=text(source["locator"])
    original=number(source["quantity"])
    source_unit=unit(source["unit"])
    if not isinstance(operations,list) or not operations:
        raise ValueError("Every source needs at least one operation")
    out=[]; seen=set(); trench=None
    for op in operations:
        role=text(op["role"])
        if role in seen:
            raise ValueError("Duplicate operation role for source "+source_id)
        seen.add(role)
        desc=text(op["description"])
        assumptions=op.get("assumptions",[])
        if not isinstance(assumptions,list):
            raise ValueError("Assumptions must be a list")
        assumptions=[text(a) for a in assumptions]
        if role=="joints" and not any("RMS" in a.upper() for a in assumptions):
            raise ValueError("Joint transformation requires a documented RMS/material reconciliation assumption")
        if role!="identity" and not assumptions:
            raise ValueError("Explicit assumptions required for "+role)
        inputs=op.get("inputs",{})
        if not isinstance(inputs,dict):
            raise ValueError("Inputs must be an object")
        if "basis_code" in op or "basis_edition" in op:
            raise ValueError("Use search_code for inferred catalog hints; never forge a source basis")
        expected=set()
        if role=="identity":
            q=original; u=source["unit"]; formula="source_quantity"
        elif re.fullmatch(r"partition_[a-z0-9_]+",role):
            expected={"part_quantity"}
            q=number(inputs["part_quantity"]);u=source["unit"]
            formula="explicit partition of source_quantity"
        elif role=="piece_set":
            # 1:1 only when the agent explicitly documents the assembly
            # corresponding to a single piece; never a spelling alias.
            u=text(op["target_unit"])
            if {source_unit,unit(u)}!={"szt","kpl"} or original!=original.to_integral_value():
                raise ValueError("Piece/set conversion needs an explicit whole-item mapping")
            q=original;formula="source_quantity * 1 (declared complete assembly)"
        elif role=="joints":
            if source_unit not in ("szt","kpl"):
                raise ValueError("Joint conversion requires piece/set source")
            expected={"joints_per_item"}
            n=number(inputs["joints_per_item"])
            if original!=original.to_integral_value() or n!=n.to_integral_value():
                raise ValueError("Joint counts must be integer")
            q=original*n;u="złącz.";formula="source_quantity * joints_per_item"
        elif role=="length":
            if source_unit not in ("szt","kpl"):
                raise ValueError("Length conversion requires piece/set source")
            expected={"length_per_item_m"}
            q=original*number(inputs["length_per_item_m"]);u="m";formula="source_quantity * length_per_item_m"
        elif role.startswith("trench_"):
            if source_unit!="m":
                raise ValueError("Trench decomposition requires a measured length")
            expected={"width_m","depth_m","bedding_total_m"}
            w=number(inputs["width_m"]); h=number(inputs["depth_m"]); b=number(inputs["bedding_total_m"])
            if b>=h:
                raise ValueError("Bedding must be below total depth")
            geometry=(w,h,b)
            if trench is not None and trench!=geometry:
                raise ValueError("Inconsistent trench geometry across operations")
            trench=geometry
            if role=="trench_excavation":
                q=original*w*h;u="m3";formula="L * W * H"
            elif role=="trench_bedding":
                q=original*w*b;u="m3";formula="L * W * B"
            elif role in ("trench_backfill","trench_compaction"):
                q=original*w*(h-b);u="m3";formula="L * W * (H - B)"
            elif role=="trench_bedding_length":
                q=original;u="m";formula="L (catalog length unit; verify layer count)"
            else:
                raise ValueError("Unsupported trench role")
        elif role=="catalog_scale":
            expected={"units_per_catalog_unit"}
            scale=number(inputs["units_per_catalog_unit"])
            u=text(op["target_unit"])
            # Only same-dimensional literal scaling, no arbitrary unit mapping.
            match=re.fullmatch(r"(\d+) (.+)",unit(u))
            if not match or unit(match[2])!=source_unit or Decimal(match[1])!=scale:
                raise ValueError("Catalog scale must match the declared target unit")
            q=original/scale;formula="source_quantity / units_per_catalog_unit"
        else:
            raise ValueError("Unsupported measurement role "+role)
        if set(inputs)!=expected:
            raise ValueError("Unexpected or missing measurement input")
        if "target_unit" in op and unit(op["target_unit"])!=unit(u):
            raise ValueError("Target unit does not match formula")
        out.append(dict(locator=source_id+"/"+role,position=source.get("position",""),
            description=desc,unit=u,quantity=format(q,"f"),
            basis_code=source.get("basis_code","") if role=="identity" else "",
            basis_edition=source.get("basis_edition","") if role=="identity" else "",
            search_code=op.get("search_code",""),
            measurement=dict(source_locator=source_id,source_description=source["description"],
                source_unit=source["unit"],source_quantity=source["quantity"],source_basis=source.get("basis_code",""),role=role,
                formula=formula,inputs=inputs,assumptions=assumptions)))
    partitions=[r for r in out if r["measurement"]["role"].startswith("partition_")]
    if partitions:
        if source.get("basis_code") or len(partitions)!=len(out) or len(partitions)<2:
            raise ValueError("Partition requires at least two exclusive parts and no printed basis")
        if sum((Decimal(r["quantity"]) for r in partitions),Decimal(0))!=original:
            raise ValueError("Partition quantities must sum exactly to source quantity")
    if "identity" in seen and len(seen)!=1:
        raise ValueError("Identity cannot overlap decomposed operations")
    if "trench_bedding" in seen and "trench_bedding_length" in seen:
        raise ValueError("Alternative bedding measurements cannot both be counted")
    if trench is not None and not {"trench_excavation","trench_backfill"}.issubset(seen):
        raise ValueError("Trench source requires excavation and backfill")
    return out

def expand_ledger(source_ledger):
    """Replace source rows by explicit operations before PDF draft prepare.
    Existing ledger page accounting remains intact; original and derived row
    counts are separate. No input rows may disappear.
    """
    if "measurement_schema" in source_ledger:
        raise ValueError("Supply original source ledger only")
    pages=[]
    for page in source_ledger["pages"]:
        rows=page["rows"]
        if page["expected_rows"]!=len(rows):
            raise ValueError("Source row count mismatch")
        if len({r["locator"] for r in rows})!=len(rows):
            raise ValueError("Duplicate source locator")
        derived=[]
        for row in rows:
            if "measurement" in row:
                raise ValueError("Supply original source rows, not a pre-expanded ledger")
            ops=row["operations"] if "operations" in row else [dict(
                role="identity",description=row["description"],search_code=row.get("search_code",""))]
            derived.extend(transform(row,ops))
        if len({r["locator"] for r in derived})!=len(derived):
            raise ValueError("Duplicate derived locator")
        pages.append(dict(page,rows=derived,source_expected_rows=len(rows),expected_rows=len(derived)))
    return dict(source_ledger,pages=pages,measurement_schema=1)
