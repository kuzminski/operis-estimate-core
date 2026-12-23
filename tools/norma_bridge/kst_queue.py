"""Private KST acquisition queue and independent V1 converter manifest audit.

Does not execute Norma, decode KST, or approve catalog norms. A licensed
Windows runtime and explicit operator execution remain external.
"""
import argparse
import csv
import hashlib
import json
import re
import shutil
from collections import defaultdict, Counter
from pathlib import Path, PureWindowsPath


def sha(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as f:
        for block in iter(lambda:f.read(1024*1024),b''):
            h.update(block)
    return h.hexdigest()


def private(path):
    p=Path(path).resolve()
    repo=Path(__file__).resolve().parents[2]
    if p==repo or repo in p.parents or any((q/'.git').exists() for q in (p,*p.parents)):
        raise ValueError('Private bridge data must be outside Git worktrees')
    return p


def write(path,obj):
    with Path(path).open('x',encoding='utf-8') as f:
        json.dump(obj,f,ensure_ascii=False,indent=2)


def inventory(root):
    root=private(root)
    if not root.is_dir():raise ValueError('Expected source directory')
    rows=defaultdict(list); rejected=[]
    for p in sorted(root.rglob('*')):
        if not p.is_file() or not p.name.lower().endswith(('.kst','.kst.bin')):
            continue
        if p.is_symlink() or root not in private(p).parents:
            raise ValueError('KST source outside root or symlink')
        with p.open('rb') as f:header=f.read(32)
        match=re.match(rb'NORMA-KST(\d{6})',header)
        if not match:
            rejected.append(dict(path=p.relative_to(root).as_posix(),reason='UNKNOWN_KST_HEADER'))
            continue
        rows[sha(p)].append(dict(path=p.relative_to(root).as_posix(),bytes=p.stat().st_size,
            version=match[1].decode('ascii'),protected_marker=b'Szyfr' in header))
    return dict(schema='operis.kst-inventory.v1',root=str(root),unique=len(rows),
                original_files=sum(map(len,rows.values())),rejected=rejected,items=dict(sorted(rows.items())))


def prepare(root,job,limit=5,exclude=()):
    if not 1<=limit<=100:raise ValueError('Pilot batch must contain 1..100 unique KST')
    root=private(root);job=private(job)
    if root==job or root in job.parents or job in root.parents:
        raise ValueError('Source and job directories must be disjoint')
    inv=inventory(root); excluded=set(exclude)
    if excluded-set(inv['items']):raise ValueError('Unknown excluded KST hash')
    chosen=[(k,v) for k,v in inv['items'].items() if k not in excluded][:limit]
    if not chosen:raise ValueError('No new supported KST')
    job.mkdir(parents=True,exist_ok=False)
    try:
        (job/'input').mkdir();(job/'output').mkdir()
        for key,rows in chosen:
            source=root/rows[0]['path'];dest=job/'input'/(key+'.kst')
            shutil.copyfile(source,dest)
            if sha(dest)!=key or sha(source)!=key:raise ValueError('KST changed during staging')
        queue=dict(schema='operis.kst-queue.v1',source_root=str(root),
            inventory_unique=inv['unique'],inventory_files=inv['original_files'],inventory_rejected=inv['rejected'],
            items=[dict(kst_sha256=k,aliases=v,staged=k+'.kst',expected=k+'.ath') for k,v in chosen],
            native_conversion_performed=False)
        write(job/'queue.json',queue)
    except BaseException:
        shutil.rmtree(job)
        raise
    return queue


def inspect_ath(path):
    raw=Path(path).read_bytes()
    text=raw.decode('cp1250')
    if not text.startswith('[KOSZTORYS ATHENASOFT]'):
        raise ValueError('Invalid ATH header')
    parts=re.split(r'(?m)^(-?)\[([^\]\r\n]+)\][ \t]*\r?$',text)
    version=None; ids=set(); masters=set(); refs=[]; active=False
    for disabled,name,body in zip(parts[1::3],parts[2::3],parts[3::3]):
        if name=='POZYCJA' or name.startswith('ELEMENT '):active=False
        if disabled:continue
        d=dict(l.split('=',1) for l in body.splitlines() if '=' in l)
        if name=='KOSZTORYS ATHENASOFT':
            if version is not None:raise ValueError('Repeated ATH header')
            version=d.get('wf')
        elif re.fullmatch(r'RMS ZEST \d+',name):
            ref=name.split()[-1]
            if ref in masters:raise ValueError('Duplicate RMS master')
            masters.add(ref)
        elif name=='POZYCJA':
            ident=d.get('id')
            if not ident or ident in ids:raise ValueError('Missing or repeated position ID')
            ids.add(ident);active=True
        elif re.fullmatch(r'RMS \d+',name):
            if not active:raise ValueError('Orphan RMS link')
            refs.append(name.split()[-1])
    if version not in ('4','5') or not ids or not set(refs)<=masters:
        raise ValueError('Unsupported ATH version, empty scope or dangling RMS')
    return dict(version=version,positions=len(ids),rms_links=len(refs),
                checksum_present='[SUMA KONTROLNA]' in text)


def verify(job,manifest):
    job=private(job);manifest=private(manifest)
    queue=json.loads((job/'queue.json').read_text(encoding='utf-8-sig'))
    if queue['schema']!='operis.kst-queue.v1':raise ValueError('Unknown queue schema')
    expected={}
    for item in queue['items']:
        h=item['kst_sha256']
        if not re.fullmatch(r'[0-9a-f]{64}',h) or h in expected or item['staged']!=h+'.kst' or item['expected']!=h+'.ath':
            raise ValueError('Invalid queue identity')
        expected[h]=item
    logs={}
    with manifest.open(encoding='utf-8-sig',newline='') as f:
        reader=csv.DictReader(f,delimiter=';')
        if not {'source','source_sha256','output','status','ath_sha256'}<=set(reader.fieldnames or []):
            raise ValueError('Unsupported converter manifest')
        for r in reader:
            h=r['source_sha256'].lower()
            if h not in expected or h in logs:raise ValueError('Unqueued or repeated manifest source')
            if PureWindowsPath(r['source']).name.lower()!=h+'.kst' or PureWindowsPath(r['output']).name.lower()!=h+'.ath':
                raise ValueError('Manifest path does not bind staged identity')
            logs[h]=r
    rows=[]
    for h,item in expected.items():
        inp=job/'input'/item['staged'];out=job/'output'/item['expected']
        if inp.is_symlink() or out.is_symlink() or not inp.is_file() or sha(inp)!=h:
            raise ValueError('Staged input changed')
        log=logs.get(h); row=dict(kst_sha256=h,aliases=item['aliases'])
        if log is None or log['status']!='OK':
            row.update(status='PENDING_OR_FAILED',converter_status=log['status'] if log else None)
        elif not out.is_file() or sha(out)!=log['ath_sha256'].lower():
            row.update(status='OUTPUT_HASH_MISMATCH')
        else:
            try:meta=inspect_ath(out)
            except (UnicodeError,ValueError) as e:
                row.update(status='INVALID_ATH',reason=str(e))
            else:
                row.update(status='CONVERTED_OBSERVATION_CANDIDATE',ath_sha256=sha(out),
                           relative_ath='output/'+item['expected'],**meta)
        rows.append(row)
    # Byte-identical outputs from different KST cannot be assumed equivalent.
    counts=Counter(r['ath_sha256'] for r in rows if 'ath_sha256' in r)
    for row in rows:
        if 'ath_sha256' in row and counts[row['ath_sha256']]>1:
            row['status']='REVIEW_DUPLICATE_ATH'
    return dict(schema='operis.kst-acquisition-audit.v1',queue_sha256=sha(job/'queue.json'),
                converter_manifest_sha256=sha(manifest),counts=dict(Counter(r['status'] for r in rows)),
                rows=rows,approved_norms=0,native_equivalence_verified=False)


def main():
    p=argparse.ArgumentParser(description=__doc__);sub=p.add_subparsers(dest='command',required=True)
    i=sub.add_parser('inventory');i.add_argument('--root',type=Path,required=True);i.add_argument('--output',type=Path,required=True)
    q=sub.add_parser('prepare');q.add_argument('--root',type=Path,required=True);q.add_argument('--job',type=Path,required=True)
    q.add_argument('--limit',type=int,default=5);q.add_argument('--exclude',action='append',default=[])
    a=sub.add_parser('verify');a.add_argument('--job',type=Path,required=True);a.add_argument('--manifest',type=Path,required=True);a.add_argument('--output',type=Path,required=True)
    x=p.parse_args()
    if x.command=='prepare':
        obj=prepare(x.root,x.job,x.limit,x.exclude)
        print(json.dumps(dict(staged=len(obj['items']),native_conversion_performed=False)))
        return
    obj=inventory(x.root) if x.command=='inventory' else verify(x.job,x.manifest)
    write(private(x.output),obj)
    print(json.dumps({k:v for k,v in obj.items() if k in ('unique','original_files','counts','approved_norms')}))

if __name__=='__main__':main()
