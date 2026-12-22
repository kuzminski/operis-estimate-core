"""Reuse exact native RMS observations from an explicitly paired first restore.

This is a headless REFERENCE trial, not a Norma save. Numeric norms are taken
only from neutral, actual native observations; variants are selected by the
agent with evidence. Unknown positions remain in the full handoff, unpriced.
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from decimal import Decimal, localcontext
from collections import Counter, defaultdict

sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
from estimate import agent_core as core, agent_draft as draft
from operis_pricing import native_observations, sha, dec
from native_full_pricing import calculate, template, is_percent
from audit_catalog_handoff import basis, audit
from audit_percent_links import read_links

SCHEMA="operis.native-reference-packet.v1"

def digest(obj):
    return hashlib.sha256(core.canonical(obj)).hexdigest()

def read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))

def write(path,obj):
    with Path(path).open("x",encoding="utf-8") as f:
        json.dump(obj,f,ensure_ascii=False,indent=2,default=str)

def key(row):
    b=basis(row)
    u=row["unit"]
    if not b or len(u)!=2:return None
    return (core.norm(b[1]),draft.edition_key(b[0]),core.unit(u[0]),u[1])

def topology(row,local):
    # Signature is independent of native master/local IDs and measured
    # quantity, but NOT of variant resource identity, norm or percent base.
    local_ids={l["id"]:i for i,l in enumerate(local)}
    if len(local_ids)!=len(local) or len(local)!=len(row["links"]):
        raise ValueError("Invalid native topology")
    result=[]
    for link,l in zip(row["links"],local):
        if link["ref"]!=l["ref"]:raise ValueError("Native parser disagreement")
        np=link["np"]
        target=None
        if np!="0\t0\t0":
            m=re.fullmatch(r"1\t0\t([1-9]\d*)",np)
            if not m or m[1] not in local_ids:raise ValueError("Unsupported native percent link")
            target=local_ids[m[1]]
        result.append(dict(resource=link["resource"],nz=link["nz"],op=link["op"],percent_target=target))
    return result

def packet(target,selection,probe,reference):
    sel=read(selection)
    if sel["ath_sha256"]!=sha(target):raise ValueError("Selection does not bind target")
    matches,proof=draft.native_evidence(probe,reference)
    if not proof or proof!=sel.get("native_reference"):
        raise ValueError("Native reference pair does not bind original selection")
    doc=native_observations(target)
    if any(p["links"] for p in doc["positions"]):raise ValueError("Expected unpriced catalog-only draft")
    source=native_observations(reference)
    source_ids={r["id"]:r for r in source["positions"]}
    target_ids={r["id"]:r for r in doc["positions"]}
    reports={str(r["ath_position"]):r for r in sel["rows"]}
    if len(reports)!=len(sel["rows"]) or set(reports)!=set(target_ids):
        raise ValueError("Selection positions do not reconcile")
    # Match the entire first native restore and check its actual numeric
    # patterns without assigning any price. A known conflicting source row
    # is excluded, not promoted by its catalog identity.
    pair_audit=audit(probe,reference)
    observed={r["position_id"] for r in pair_audit["rows"] if r["status"] in
        ("RMS_OBSERVED","RMS_OBSERVED_PERCENT_REVIEW")}
    _,_,_,calc=calculate(reference,template(reference))
    qualified={r["id"] for r in calc["rows"] if not any(
        not x.startswith("MISSING_PRICE:") for x in r["issues"])}
    local=read_links(reference)
    # If multiple first-restored positions share a basis but disagree on
    # the observed variant/norm signature, do not choose by majority.
    by_key=defaultdict(set)
    for r in source["positions"]:
        if r["id"] in observed and r["id"] in qualified:
            by_key[key(r)].add(digest(topology(r,local[r["id"]])))
        else:
            by_key[key(r)].add("UNQUALIFIED_OBSERVATION")
    rows=[]
    for ident,row in target_ids.items():
        item=reports[ident]; c=item.get("candidate") or {}; k=key(row)
        donor=matches.get(k)
        reason=None
        if item["status"]!="NATIVE_REFERENCE_DRAFT":reason="NO_REFERENCE_QUALIFIED_CATALOG_ASSIGNMENT"
        elif not donor or str(c.get("native_reference_position"))!=donor:reason="EXACT_REFERENCE_NOT_BOUND"
        elif c.get("dimension_unconfirmed"):reason="DIMENSION_UNCONFIRMED"
        elif donor not in observed or donor not in qualified:reason="NATIVE_REFERENCE_PATTERN_OR_SCOPE_UNSUPPORTED"
        elif len(by_key[k])!=1:reason="CONFLICTING_NATIVE_VARIANT_SIGNATURES"
        elif source_ids[donor]["unit"]!=row["unit"]:reason="UNIT_NOT_BYTE_EXACT"
        if reason:
            rows.append(dict(position_id=ident,description=row["description"],status=reason,candidate=None))
            continue
        donor_row=source_ids[donor]
        rows.append(dict(position_id=ident,description=row["description"],quantity=row["quantity"],
            status="AGENT_VARIANT_REVIEW_REQUIRED",candidate=dict(donor_position=donor,
                basis=basis(row),unit=row["unit"],source_description=donor_row["description"],
                source_quantity=donor_row["quantity"],resources=topology(donor_row,local[donor]),
                catalog_id=c["id"],signature=next(iter(by_key[k])))))
    return dict(schema=SCHEMA,target_sha256=sha(target),selection_sha256=sha(selection),
        reference=proof,rows=rows,eligible_positions=sum(bool(r["candidate"]) for r in rows),
        total_positions=len(rows),numeric_norms_are_observations=True,prices_included=False,
        production_approved=False)

def number(x):
    return format(x,"f").replace(".",",")

def seed(target,selection,probe,reference,record,choices,output,report):
    fresh=packet(target,selection,probe,reference)
    if digest(fresh)!=digest(record) or choices.get("packet_sha256")!=digest(fresh):
        raise ValueError("Reference packet/decisions changed")
    if not output.name.startswith("PROBA_REFERENCE_RMS_") or output.suffix.lower()!=".ath":
        raise ValueError("Use explicit reference trial filename")
    rows={r["position_id"]:r for r in fresh["rows"]}
    selected=choices["choices"]
    if not isinstance(selected,dict) or not selected or set(selected)-set(rows):
        raise ValueError("Explicit nonempty known reference choices required")
    donor_doc=native_observations(reference)
    donor_rows={p["id"]:p for p in donor_doc["positions"]}
    local=read_links(reference)
    target_doc=native_observations(target)
    masters={}; master_qty=defaultdict(Decimal); position_lines=[]; source_trace=[]; linkid=0
    with localcontext() as ctx:
        ctx.prec=60
        for p in target_doc["positions"]:
            ident=p["id"]; q=dec(p["quantity"])
            if q<=0:raise ValueError("Nonpositive target quantity")
            chosen=selected.get(ident)
            pd5=p["pd5"]
            links=[]
            if chosen is not None:
                c=rows[ident]["candidate"]
                if not c or chosen.get("donor_position")!=c["donor_position"] or chosen.get("variant_confirmed") is not True:
                    raise ValueError("Unqualified reference selection "+ident)
                reason=core.field(chosen.get("reason")); evidence=core.field(chosen.get("material_evidence"))
                source=donor_rows[c["donor_position"]]
                ls=local[source["id"]]
                new_ids={}
                for l in ls:
                    linkid+=1;new_ids[l["id"]]=str(linkid)
                for l,raw in zip(source["links"],ls):
                    m=l["resource"];ref=l["ref"]
                    if ref in masters and masters[ref]!=m:raise ValueError("Conflicting reference master")
                    masters[ref]=m
                    pct=is_percent(m)
                    norm=dec(l["nz"].split("\t")[2]);amount=Decimal(0) if pct else q*norm
                    master_qty[ref]+=amount
                    np=l["np"]
                    if np!="0\t0\t0":np="1\t0\t"+new_ids[np.split("\t")[2]]
                    links+=["[RMS "+ref+"]","id="+new_ids[raw["id"]],"nz="+l["nz"],"np="+np]
                    if l["op"]:links+=["op="+l["op"]]
                    links+=["wa=0","wb=0","il="+number(amount),"uw=","kj=0","ij="+l["ij"],""]
                # Catalog source identity is observed in the exact reference;
                # the producer is still OPERIS, not a claimed native save.
                pd5=[p["pd"][0],"KATSRC_KATAL",basis(p)[1],""]
                source_trace.append(dict(position_id=ident,donor_position=source["id"],
                    signature=c["signature"],reason=reason,material_evidence=evidence,
                    origin="REUSED_NATIVE_OBSERVATION_NOT_NORMA_SAVE"))
            position_lines+=["[POZYCJA]","id="+ident,"pd="+"\t".join(p["pd"])]
            if pd5 and any(pd5):position_lines+=["pd5="+"\t".join(pd5)]
            position_lines+=["na="+p["description"],"nu="+ident,"ob="+number(q)+"\t"+number(q)+"\t\t1",
                "jm="+"\t".join(p["unit"]),"","[PRZEDMIAR]","wo="+number(q)+"\t1\t"+number(q),"",*links]
    lines=["[KOSZTORYS ATHENASOFT]","wf=5","pr=OPERIS\tREFERENCE TRIAL",
           "nan=OPERIS - RMS Z REFERENCJI, BEZ CEN","wan=PLN",""]
    for ref,m in masters.items():
        lines+=["[RMS ZEST "+ref+"]",*[k+"="+m[k] for k in ("ty","na","id","jm")],
                "ce=0\t\t\t\t\t0\t\t","cw=0\tPLN\t0","wa=0","il="+number(master_qty[ref]),""]
    data=("\r\n".join(lines+position_lines)+"\r\n").encode("cp1250")
    with output.open("xb") as f:f.write(data)
    try:
        readback=audit(target,output)
        if readback["catalog_rms_restored"]!=len(selected) or readback["restored_positions"]!=len(rows):
            raise ValueError("Reference seed row coverage mismatch")
        reread=native_observations(output); reread_links=read_links(output)
        for p in reread["positions"]:
            old=next(r for r in target_doc["positions"] if r["id"]==p["id"])
            if p["pd"]!=old["pd"] or p["description"]!=old["description"] or p["unit"]!=old["unit"] or dec(p["quantity"])!=dec(old["quantity"]):
                raise ValueError("Reference seed changed target position")
            if p["id"] in selected:
                c=rows[p["id"]]["candidate"]
                if digest(topology(p,reread_links[p["id"]]))!=c["signature"]:
                    raise ValueError("Reference seed changed numeric norm or topology")
            elif p["links"]:raise ValueError("RMS injected into unresolved position")
        _,_,_,calc=calculate(output,template(output))
        for p in calc["rows"]:
            if p["id"] in selected and any(not i.startswith("MISSING_PRICE:") for i in p["issues"]):
                raise ValueError("Seeded RMS arithmetic or scope conflict: "+p["id"])
        result=dict(origin="REFERENCE_REUSED_NOT_NATIVE_SAVE",packet_sha256=digest(fresh),
            ath_sha256=sha(output),source_trace=source_trace,seeded_positions=len(selected),
            total_positions=len(rows),unseeded_positions=len(rows)-len(selected),
            native_audit=readback,prices_included=False,production_approved=False,
            native_ui_acceptance="REQUIRED")
        write(report,result)
    except BaseException:
        output.unlink(missing_ok=True)
        raise
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest="cmd",required=True)
    for cmd in ("packet","seed"):
        a=sub.add_parser(cmd)
        for k in ("target","selection","probe","reference","output"):
            a.add_argument("--"+k,type=Path,required=True)
        if cmd=="seed":
            for k in ("packet","choices","report"):a.add_argument("--"+k,type=Path,required=True)
    a=p.parse_args()
    if a.cmd=="packet":
        obj=packet(a.target,a.selection,a.probe,a.reference)
        write(a.output,obj);print(json.dumps(dict(packet_sha256=digest(obj),eligible_positions=obj["eligible_positions"])))
    else:
        r=seed(a.target,a.selection,a.probe,a.reference,read(a.packet),read(a.choices),a.output,a.report)
        print(json.dumps({k:r[k] for k in ("seeded_positions","total_positions","origin")}))
if __name__=="__main__":main()
