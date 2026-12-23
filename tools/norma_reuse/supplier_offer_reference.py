"""Private supplier offer observations, never a current price import or catalogue RMS."""
import argparse
import hashlib
import json
import re
from datetime import datetime
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path


DATE=r'\d{2}\.\d{2}\.\d{4}'


def number(text):
    s=text.replace(' ','').replace('\xa0','').replace(',','.')
    if not re.fullmatch(r'\d+(?:\.\d+)?',s):raise ValueError('Unsupported offer amount')
    return Decimal(s)


def iso(text):return datetime.strptime(text,'%d.%m.%Y').date().isoformat()


def parse_offer(pages):
    """Pages: ordered (text, tables); target observed Ekonom Polish net layout."""
    rows=[]; identifiers=set(); dates=set(); validity=set(); totals=[]
    for i,(text,tables) in enumerate(pages,1):
        for m in re.finditer(r'nr:\s*(\S+)\s+('+DATE+r')',text):
            identifiers.add(m[1]);dates.add(iso(m[2]))
        validity.update(iso(m) for m in re.findall(r'Data ważności:\s*('+DATE+r')',text))
        totals.extend(number(m) for m in re.findall(r'Razem:\s*([\d ]+,\d{2})',text))
        for table in tables:
            if not table or len(table[0])!=8 or table[0][0]!='Lp.' or table[0][1]!='Kod towaru' or not table[0][2].startswith('Nazwa towaru'):
                continue
            for row in table[1:]:
                if len(row)!=8 or any(x is None for x in row):raise ValueError('Unsupported offer row')
                ordinal,code,name,unit,q,p,net,vat=row
                if ordinal!=str(len(rows)+1)+'.' or not all((code.strip(),name.strip(),unit.strip())) or not re.fullmatch(r'\d+(?:,\d+)?%',vat):
                    raise ValueError('Offer row identity mismatch')
                quantity,price,value=map(number,(q,p,net))
                if (quantity*price).quantize(Decimal('.01'),rounding=ROUND_HALF_UP)!=value:
                    raise ValueError('Offer line arithmetic mismatch')
                transport=code.upper().startswith('TRANSPORT')
                rows.append(dict(ordinal=len(rows)+1,page=i,product_code_raw=code,name_raw=name,unit=unit,quantity=str(quantity),unit_net_pln=str(price),net_pln=str(value),vat=vat,kind='TRANSPORT_SERVICE' if transport else 'PRODUCT_OBSERVATION',identity_state='GENERIC_CODE_VARIANT_REVIEW' if code.strip().upper()=='TOWAR' else 'SUPPLIER_IDENTITY_REVIEW'))
    if not rows or len(identifiers)!=1 or len(dates)!=1 or len(validity)!=1 or len(totals)!=1:
        raise ValueError('Missing or conflicting offer header/total')
    total=sum((Decimal(r['net_pln']) for r in rows),Decimal(0))
    if total!=totals[0]:raise ValueError('Offer subtotal mismatch')
    return dict(schema='operis.supplier-offer-reference.v1',offer_id=identifiers.pop(),issue_date=dates.pop(),valid_until=validity.pop(),currency='PLN',tax_basis='NET',rows=rows,net_total=str(total),current_price_approved=False,purchase_cost_convention='REVIEW_TRANSPORT_AND_KZ',price_imported=False)


def main():
    import pdfplumber
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--pdf',required=True,type=Path);p.add_argument('--output',required=True,type=Path);a=p.parse_args();raw=a.pdf.read_bytes()
    with pdfplumber.open(a.pdf) as pdf:
        result=parse_offer([(page.extract_text(layout=True),page.extract_tables()) for page in pdf.pages])
    if a.pdf.read_bytes()!=raw:raise ValueError('Offer source changed')
    result['source_sha256']=hashlib.sha256(raw).hexdigest()
    with a.output.open('x',encoding='utf-8') as f:json.dump(result,f,ensure_ascii=False,indent=2)
    print(json.dumps({k:result[k] for k in ('issue_date','valid_until','net_total')},ensure_ascii=False))


if __name__=='__main__':main()
