"""Append manifest-bound historical wf=4 observations to a private V5+ copy.
No price import, normative promotion, or independent votes for project variants.
"""
import argparse
import hashlib
import json
import re
import sqlite3
from collections import Counter
from contextlib import closing
from pathlib import Path

from ingest_ath import SECTION, parse

CANDIDATE = 'ATH_ONLY_CANDIDATE'
STATUSES = {CANDIDATE, 'REVIEW_PROJECT_VARIANT', 'BENCHMARK_INPUT', 'HOLDOUT_BENCHMARK'}
ELIGIBLE = {CANDIDATE, 'PAIRED_CANDIDATE'}


def sha(raw):
    return hashlib.sha256(raw).hexdigest()


def contexts(raw):
    """Retain source-bound quantity and link topology, not historical rates."""
    text = raw.decode('cp1250').replace('\r\n', '\n').replace('\r', '\n')
    sections = list(SECTION.finditer(text))
    out = {}
    current = None
    version = None
    for i, match in enumerate(sections):
        disabled, name = match.groups()
        end = sections[i+1].start() if i+1 < len(sections) else len(text)
        fields = [line.split('=', 1) for line in text[match.end():end].split('\n') if '=' in line]
        d = dict(fields)
        line = text.count('\n', 0, match.start()) + 1
        if name == 'POZYCJA' or name.startswith('ELEMENT '):
            current = None
        if disabled:
            continue
        if name == 'KOSZTORYS ATHENASOFT':
            if version is not None:
                raise ValueError('Repeated ATH header')
            version = d.get('wf')
        elif name == 'POZYCJA':
            current = dict(line=line, fields=[f for f in fields if f[0] in ('id','pd','pd5','na','jm','ob','nu','op','uw','krn','nsn','prn','wcn')], modifiers=[], links=[])
            out[d['id']] = current
        elif current is not None and re.fullmatch(r'RMS \d+', name):
            current['links'].append(dict(rms_ref=name.split()[-1], line=line, fields=[f for f in fields if f[0] in ('id','nz','np','op','ij','il','uw')]))
        elif current is not None and name == 'MNOŻNIKI RMS':
            current['modifiers'].append(fields)
    if version != '4':
        raise ValueError('Archive increment supports wf=4 only')
    return out


def keys(db):
    return {tuple((v or '').strip().casefold() for v in row) for row in db.execute('SELECT catalog_type,catalog_no,position_no FROM donor_catalog_candidates')}


def build(base, output, manifest, directory):
    base, output, directory = Path(base).resolve(strict=True), Path(output).resolve(), Path(directory).resolve(strict=True)
    raw_base = base.read_bytes()
    if sha(raw_base) != manifest['base_sha256']:
        raise ValueError('Base database SHA mismatch')
    if not all(isinstance(manifest.get(k), str) and manifest[k].strip() for k in ('license_basis','permitted_use')):
        raise ValueError('Documented private-use basis required')
    entries = manifest['sources']
    if not entries:
        raise ValueError('Empty manifest')
    if len({e['sha256'] for e in entries}) != len(entries):
        raise ValueError('Duplicate source SHA in manifest')
    for e in entries:
        if not e['family_id'].strip() or e['status'] not in STATUSES or Path(e['file']).name != e['file']:
            raise ValueError('Invalid family, status or filename')
    holdout = {e['family_id'] for e in entries if e['status']=='HOLDOUT_BENCHMARK'}
    if any(e['family_id'] in holdout and e['status']==CANDIDATE for e in entries):
        raise ValueError('Holdout family overlaps candidate manifest')
    output.touch(exist_ok=False)
    try:
        with closing(sqlite3.connect(':memory:')) as src, closing(sqlite3.connect(output)) as db:
            src.deserialize(raw_base)
            src.backup(db)
            before = keys(db)
            known = {r[0] for r in db.execute('SELECT ath_sha256 FROM estimates')}
            active_families = {r[0] for r in db.execute("SELECT f.family_id FROM reference_source_family f JOIN donor_source s USING(pair_id) WHERE s.status IN ('PAIRED_CANDIDATE','ATH_ONLY_CANDIDATE')")}
            if holdout & active_families:
                raise ValueError('Holdout family already eligible in base')
            report = []
            for e in entries:
                path = directory/e['file']
                raw = path.read_bytes(); digest = sha(raw)
                if digest != e['sha256'] or digest in known:
                    raise ValueError('Source hash mismatch or already in base: '+path.name)
                pos, masters, links, inactive = parse(raw)
                ctx = contexts(raw)
                if set(ctx) != {p[0] for p in pos} or Counter((pid, x['rms_ref']) for pid,c in ctx.items() for x in c['links']) != Counter((l[0],l[1]) for l in links):
                    raise ValueError('Source context differs from structural parse')
                if e['status']==CANDIDATE and not links:
                    raise ValueError('Candidate source has no RMS')
                pair = 'ARCHIVE_'+digest
                report.append(dict(sha256=digest,pair_id=pair,family_id=e['family_id'],status=e['status'],positions=len(pos),rms_positions=len({l[0] for l in links}),rms_links=len(links),inactive=inactive))
                # Excluded families and revisions never enter the retrieval database.
                if e['status'] != CANDIDATE:
                    continue
                db.execute('INSERT INTO estimates(pair_id,ath_sha256) VALUES (?,?)',(pair,digest))
                db.execute('INSERT INTO donor_source(pair_id,source_file,source_path,source_drive_id,copy_drive_id,sha256,status,import_stage,import_note) VALUES (?,?,?,?,?,?,?,?,?)',(pair,path.name,path.name,e.get('source_drive_id',''),'',digest,e['status'],'archive_wf4_v1','Historical observation; not catalogue or price approval'))
                db.execute('INSERT INTO reference_source_family(pair_id,family_id,relationship) VALUES (?,?,?)',(pair,e['family_id'],e.get('relationship','SAME_PROJECT_NOT_INDEPENDENT')))
                for p in pos:
                    c = ctx[p[0]]; d = dict(c['fields'])
                    db.execute('INSERT INTO positions(pair_id,position_id,element_no,publisher,catalog_type,catalog_pos_full,catalog_no,position_no,basis_extra,basis_flag,description,ordinal,unit_raw,quantity) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)',(pair,*p,d.get('ob','')))
                    db.execute('INSERT INTO ath_position_context VALUES (?,?,?,?,?,?)',(pair,p[0],c['line'],json.dumps(c['fields'],ensure_ascii=False),json.dumps(c['modifiers'],ensure_ascii=False),json.dumps(c['links'],ensure_ascii=False)))
                    for x in c['links']:
                        f = dict(x['fields']); ref=x['rms_ref']
                        db.execute('INSERT INTO position_rms(pair_id,position_id,rms_ref,type,resource_name,resource_id,resource_unit,norm_nz,np,amount_il) VALUES (?,?,?,?,?,?,?,?,?,?)',(pair,p[0],ref,*masters[ref],f.get('nz',''),f.get('np',''),f.get('il','')))
                db.executemany('INSERT INTO rms_master(pair_id,rms_ref,type,resource_name,resource_id,unit) VALUES (?,?,?,?,?,?)',[(pair,ref,*m) for ref,m in masters.items()])
                known.add(digest)
            after=keys(db)
            if db.execute('PRAGMA integrity_check').fetchall()!=[('ok',)]:
                raise ValueError('SQLite integrity check failed')
            db.commit()
        return dict(base_sha256=manifest['base_sha256'],output_sha256=sha(output.read_bytes()),keys_before=len(before),keys_after=len(after),new_keys=len(after-before),sources=report,normative_verified=0,prices_imported=0)
    except BaseException:
        output.unlink(missing_ok=True)
        raise


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('base','output','manifest','directory','report'):
        p.add_argument('--'+name,required=True,type=Path)
    a=p.parse_args()
    if a.report.exists() or a.report.resolve() in (a.output.resolve(),a.base.resolve(),a.manifest.resolve()):
        p.error('Report path must be new and distinct')
    result=build(a.base,a.output,json.loads(a.manifest.read_text(encoding='utf-8')),a.directory)
    with a.report.open('x',encoding='utf-8') as f:
        json.dump(result,f,ensure_ascii=False,indent=2)


if __name__=='__main__':
    main()
