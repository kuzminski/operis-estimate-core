"""Independent, archive-bound M/S identity lookup; no catalogue norms."""
import re
from io import BytesIO
from pathlib import Path
from estimate.agent_donor_v2 import digest, read_target
from tools.operis_v3.legacy_dbf_prices import archive, norm, specification

# Supported ATH unit spellings. Unmapped units are not guessed.
UNITS={'020':'szt.','033':'kg','034':'t','040':'m','050':'m2','060':'m3',
       '066':'dm3','090':'kpl.','116':'ark.','148':'m-g'}

def words(s):
    s=norm(s)
    return set(re.findall(r'[a-z]+|\d+(?:[.,]\d+)?',s)) | set(re.findall(r'\d+x\d+(?:[.,]\d+)?',s))

def require(ok,msg):
    if not ok: raise ValueError(msg)

def identity(row):
    name=row['name']; code=row['code']; unit=row['unit_code']
    require(row['table'] in ('CM','CS') and row['type']==('M' if row['table']=='CM' else 'S'),'Unsupported source kind')
    require(unit in UNITS and re.fullmatch(r'\d+',code) and name and not any(ord(c)<32 for c in name),'Unsupported source identity')
    name.encode('cp1250')
    return dict(type=row['type'],name=name+'\t0',resource_id=code+'\t1',unit_raw=UNITS[unit]+'\t'+unit)

def packet(target, source, config, limit=8):
    require(isinstance(config,dict) and set(config)=={'archive_sha256','folder','period_suffix','queries'},'Invalid price resource configuration')
    require(isinstance(limit,int) and 1<=limit<=30,'Price resource limit 1..30')
    raw=Path(source).read_bytes()
    require(digest(raw)==config['archive_sha256'],'Price resource archive SHA mismatch')
    period=config['period_suffix']
    require(isinstance(period,str) and re.fullmatch(r'[1-4]\d{2}',period) and config['folder']==period[0]+'kw20'+period[1:],'Select base quarter without purchase cost variant')
    queries=config['queries']; target_raw=Path(target).read_bytes()
    require(isinstance(queries,dict) and set(queries)<={r['position_id'] for r in read_target(target_raw)},'Unknown price resource target')
    rows=archive(BytesIO(raw),config['folder'],period)
    eligible=[]
    for row in rows:
        try: ident=identity(row)
        except (ValueError,UnicodeError): continue
        eligible.append((row,ident,words(row['name'])))
    out={}
    for pos,requests in queries.items():
        require(isinstance(requests,list) and 1<=len(requests)<=8,'Expected 1..8 price resource searches')
        groups=[]
        for q in requests:
            require(isinstance(q,dict) and {'description','terms','type','reason'}<=set(q) and set(q)<={'description','terms','type','reason','unit_code'},'Invalid price resource query')
            require(q['type'] in ('M','S') and all(isinstance(q[k],str) and q[k].strip() for k in ('description','reason')),'Invalid resource query text/type')
            terms=q['terms']
            require(isinstance(terms,list) and 1<=len(terms)<=12 and all(isinstance(t,str) and re.fullmatch(r'[a-z]+|\d+(?:[.,]\d+)?|\d+x\d+(?:[.,]\d+)?',t) for t in terms),'Invalid resource search terms')
            matches=[]
            for row,ident,tokens in eligible:
                if row['type']!=q['type'] or ('unit_code' in q and row['unit_code']!=q['unit_code']):continue
                if not all(any(w==t if not t.isalpha() or len(t)<3 else w.startswith(t) for w in tokens) for t in terms):continue
                spec=specification(q['description'],row['name'])
                if spec is None or spec['dimension_unconfirmed']:continue
                matches.append(dict(row=row,identity=ident))
            matches.sort(key=lambda x:(norm(x['row']['name'])!=norm(q['description']),x['row']['locator']))
            groups.append(dict(query=q,count=len(matches),matches=matches[:limit]))
        out[pos]=groups
    return dict(schema='operis.price-resource-packet.v1',target_sha256=digest(target_raw),config=config,positions=out,prices_approved=0,qualified_norms=0)

def resolve(packet, pos, locator):
    hits={x['row']['locator']:x for g in packet['positions'].get(pos,[]) for x in g['matches'] if x['row']['locator']==locator}
    require(len(hits)==1,'Unknown price resource locator')
    hit=hits[locator]
    return dict(hit['identity']),dict(source='SEKOCENBUD_DBF',archive_sha256=packet['config']['archive_sha256'],
        folder=packet['config']['folder'],period_suffix=packet['config']['period_suffix'],row=hit['row'],
        price_status='HISTORICAL_CANDIDATE_NOT_AUTHORIZED')
