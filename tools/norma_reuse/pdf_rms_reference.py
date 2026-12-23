"""Private evidence packet for paired Norma detailed prints. Never a catalogue or ATH writer."""
import argparse
import hashlib
from difflib import SequenceMatcher
import json
import re
import subprocess
from collections import Counter
from decimal import Decimal, localcontext
from pathlib import Path

NUM = r'\d+(?:[.,]\d+)?'
UNITS = r'(?:r-g|m-g|m[23]?|kg|dm3|%|szt\.?|kpl\.?|t|100|l|km|mb|zł|odc\.?)'
GROUPS = {'Robocizna': 'R', 'Materiały': 'M', 'Sprzęt': 'S'}
MARKER = re.compile(r'-- (Robocizna|Materiały|Sprzęt) --')
# Capture the entire total line, never just a numeric prefix.
TOTAL = re.compile(r'(?m)(?:^|(?<=\f))[ \t]*Razem pozycja[ \t]+(\d+)(?=[ \t\r\n\f]|$)[ \t]*([^\r\n\f]*)')
GROUPED_NUM = r'[0-9]{1,3}(?:[ \u00a0\u202f][0-9]{3})+(?:[.,][0-9]+)?'
BOQ_TOTAL = re.compile(r'(?m)(?:^|(?<=\f))[ \t]*RAZEM[ \t]+('+NUM+'|'+GROUPED_NUM+r')[ \t]*(?=\r?$|\f)')
START = re.compile(r'(?m)(?:^|(?<=\f))[ \t]*(\d+)[ \t]+[^\n\f]*\n[ \t]*d\.\d')
CODE = re.compile(r'^([0-9][0-9A-Za-z_./-]*)(?:[ \t]{2,}|$)')
OVERHEAD = re.compile(r'^\s*(?:Koszty pośrednie od|Koszty zakupu od|Zysk od)')
EXPR = re.compile(r'[\d.,+*\s]+(?:=[\d.,+*\s]*)+=?')


def dec(value):
    if not re.fullmatch(NUM, value):
        raise ValueError('Unsupported printed decimal')
    return Decimal(value.replace(',', '.'))


def total_quantity(value, label, number):
    """Read one complete quantity, with unambiguous three-digit grouping."""
    value = value.strip(' \t')
    if re.fullmatch(GROUPED_NUM, value):
        value = re.sub(r'[ \u00a0\u202f]', '', value)
    if not re.fullmatch(NUM, value):
        raise ValueError(f'{label} position {number}: unsupported total quantity')
    return str(dec(value))


def detailed_total_value(value, priced, number):
    if not priced:
        return total_quantity(value, 'BLIND', number)
    # The priced unit-rate print can have several monetary columns. These
    # are not BOQ quantities; validate the numeric layout without importing
    # or interpreting the columns as physical quantities.
    cell = r'[+-]?(?:'+NUM+'|'+GROUPED_NUM+')'
    if not re.fullmatch(cell+r'(?:[ \t]+'+cell+r')*', value.strip(' \t')):
        raise ValueError(f'PRICED position {number}: unsupported total layout')
    return None


def compact(text):
    # Hyphenated line wraps and print spacing only; not a semantic match.
    return re.sub(r'[\s-]+', '', text).casefold()


def skip(line):
    return (not line.strip() or re.fullmatch(r'\s*-\s*\d+\s*-\s*', line)
            or 'Norma STD Wersja' in line or 'Norma PRO Wersja' in line
            or 'SZCZEGÓŁOWY KOSZTORYS INWESTORSKI' in line
            or 'KALKULACJA SZCZEGÓŁOWA CEN JEDNOSTKOWYCH POZYCJI' in line
            or ('Podstawa' in line and ('Nakład' in line or 'Opis' in line))
            or re.fullmatch(r'\s*wyceny\s+mia-\s+na jedn\.\s+tkowa\s+tkowy\s*',line)
            or re.fullmatch(r'\s*ry\s+zł\s+zł\s*',line))


def resource_like(line):
    """Treat ambiguous column or numeric lines as unresolved, not name text."""
    stripped = line.strip()
    return bool(CODE.match(stripped)
                or re.search(r'(?:\t| {2,})\S', stripped)
                or re.search(r'(?:^|\s)[+-]?\d[\d.,]*(?:[eE][+-]?\d+)?$', stripped))


def position_header(block, number, label):
    starts = list(START.finditer(block))
    if len(starts) != 1 or int(starts[0][1]) != number:
        raise ValueError(f'{label} position header not unique or unmatched: {number}')
    return starts[0].start()


def reject_unconsumed_positions(text, start, label):
    remaining = [m[1] for m in START.finditer(text, start)]
    if remaining:
        raise ValueError(f'{label} position header without recognized total: {", ".join(remaining)}')


def blocks(text, priced=False):
    if priced:
        marker = 'KALKULACJA SZCZEGÓŁOWA CEN JEDNOSTKOWYCH POZYCJI'
        if marker not in text:
            raise ValueError('Missing detailed unit-rate section')
        offset = text.index(marker)
        text = '\f'*text[:offset].count('\f') + text[offset:]
    result = {}
    start = 0
    for end in TOTAL.finditer(text):
        number = int(end[1]); block = text[start:end.start()]
        if number in result or number != len(result)+1:
            raise ValueError('Duplicate or discontinuous printed position totals')
        quantity = detailed_total_value(end[2], priced, number)
        first = position_header(block, number, 'PRICED' if priced else 'BLIND')
        page = text.count('\f',0,start+first)+1
        body = block[first:]; marker = MARKER.search(body)
        boundary = marker.start() if marker else len(body)
        header = body[:boundary]
        group = None; rows = []; notes = []; current = None
        suffix = re.compile(r'\s+('+UNITS+r')[ \t]+('+NUM+r')'+(r'[ \t]+('+NUM+r')[ \t]+('+NUM+r')' if priced else '')+r'[ \t]*$')
        for line in body[boundary:].split('\n'):
            found = MARKER.search(line)
            if found:
                group = GROUPS[found[1]]; current = None; continue
            if skip(line) or OVERHEAD.match(line):
                continue
            match = suffix.search(line)
            if match and group:
                pref = line[:match.start()].strip(); code = CODE.match(pref)
                name = pref[code.end():].strip() if code else pref
                current = dict(type=group, code=code[1] if code else '', name_parts=[name] if name else [], unit=match[1], displayed_norm=str(dec(match[2])), raw_line=line, continuation=[])
                if priced:
                    current['_printed_price']=match[3]; current['_printed_cost']=match[4]
                rows.append(current)
            elif current is not None and EXPR.fullmatch(line.strip()):
                current['continuation'].append(line.strip())
            elif current is not None and not resource_like(line):
                current['continuation'].append(line.strip())
                current['name_parts'].append(line.strip())
            else:
                # An unsupported resource row also breaks continuation ownership.
                notes.append(line.strip())
                current = None
        result[number] = dict(page=page, header=header, rows=rows, notes=notes, quantity=quantity)
        start = end.end()
    reject_unconsumed_positions(text, start, 'PRICED' if priced else 'BLIND')
    if not result:
        raise ValueError('No detailed positions')
    return result


def ath_positions(raw):
    text = raw.decode('cp1250').replace('\r\n','\n')
    sections = re.split(r'(?m)^(-?)\[([^\]\r\n]+)\][ \t]*$',text)
    out = {}
    for disabled, name, body in zip(sections[1::3],sections[2::3],sections[3::3]):
        if disabled or name != 'POZYCJA':
            continue
        d = dict(line.split('=',1) for line in body.splitlines() if '=' in line)
        number = int(d['nu']); basis = d['pd'].split('\t')
        if number in out or len(basis)!=7:
            raise ValueError('Ambiguous ATH position identity')
        out[number] = dict(id=d['id'], description=d['na'], basis=basis, unit=d['jm'].split('\t')[0], quantity=str(dec(d['ob'].split('\t')[0])))
    if not out or list(out)!=list(range(1,len(out)+1)) or len({d['id'] for d in out.values()})!=len(out):
        raise ValueError('ATH positions not uniquely sequential')
    return out


def signature(row):
    return row['type'],row['code'],row['unit'],Decimal(row['displayed_norm'])


def expr_check(row, quantity):
    # Only simple displayed addition/product formulas. Do not invent a base.
    exprs = [x for x in row['name_parts']+row['continuation'] if EXPR.fullmatch(x)]
    if not exprs:
        return 'NO_PRINTED_EXPRESSION'
    fixed_total = False
    for expr in exprs:
        formula = expr.split('=')[0].replace(' ','')
        if not re.fullmatch(NUM+r'(?:[+*]'+NUM+r')*',formula):
            return 'EXPRESSION_REVIEW'
        with localcontext() as ctx:
            ctx.prec = 100
            value = Decimal(0)
            for term in formula.split('+'):
                product = Decimal(1)
                for part in term.split('*'):
                    product *= dec(part)
                value += product
            shown=Decimal(row['displayed_norm'])
            tolerance=Decimal('.5')*Decimal(10)**shown.as_tuple().exponent
            if abs(value-shown)>tolerance:
                q=Decimal(quantity)
                if row['type']=='M' and row['unit']!='%' and q>0 and abs(value-shown*q)<=tolerance*q:
                    fixed_total=True
                else:
                    return 'EXPRESSION_REVIEW'
    return 'FIXED_TOTAL_CANDIDATE_REVIEW' if fixed_total else 'DISPLAY_ROUNDING_RECONCILED'


def boq_blocks(text):
    out={}; start=0
    for end in BOQ_TOTAL.finditer(text):
        n=len(out)+1; body=text[start:end.start()]
        at=position_header(body,n,'BOQ')
        out[n]=dict(header=body[at:],page=text.count('\f',0,start+at)+1,quantity=total_quantity(end[1],'BOQ',n))
        start=end.end()
    reject_unconsumed_positions(text,start,'BOQ')
    return out


def basis_anchor(header, basis):
    kind, catalog, position=basis[1],basis[3],basis[4]
    if not all((kind,catalog,position)):
        return None
    lines=header.splitlines()
    first=re.sub(r'^\s*\d+\s+', '',lines[0],count=1)
    second=re.sub(r'^\s*d\.[\d.]+\s*','',lines[1],count=1) if len(lines)>1 else ''
    base=re.match(re.escape(kind.strip())+r'\s+'+re.escape(catalog.strip())+r'(?![\w-])',first,re.I)
    if not base:
        return False
    tail=first[base.end():].lstrip(); code=position.strip()
    def leading(text, token):
        return bool(re.match(re.escape(token)+r'(?![\w-])',text))
    if leading(tail,code) or leading(second,code):
        return True
    for i,c in enumerate(code):
        if c=='-' and leading(tail,code[:i+1]) and leading(second,code[i+1:]):
            return True
    return False


def description_coverage(source,header):
    # Diagnostic ordered character agreement. Interleaved table columns and
    # wrapped descriptions prevent treating this as exact identity approval.
    a=compact(source.replace('\x1b13',' ').replace('\x1b10',' ')); b=compact(header)
    if not a:
        return 0
    covered=sum(m.size for m in SequenceMatcher(None,a,b,autojunk=False).get_matching_blocks())
    return round(covered/len(a),4)


def uncertainty(text):
    return Decimal('.5')*Decimal(10)**dec(text).as_tuple().exponent


def percentage_check(rows,i):
    row=rows[i]
    if row['type']!='M' or row['unit']!='%':
        return 'UNSUPPORTED_PERCENTAGE_TYPE'
    if '(odm)' not in compact(' '.join(row['name_parts'])):
        return 'PERCENTAGE_BASE_LABEL_REVIEW'
    with localcontext() as ctx:
        ctx.prec=100
        bases=[r for r in rows if r['type']=='M' and r['unit']!='%']
        if not bases or sum(r['unit']=='%' for r in rows)!=1:
            return 'PERCENTAGE_BASE_TOPOLOGY_REVIEW'
        printed_base=dec(row['_printed_price']); printed_cost=dec(row['_printed_cost'])
        direct=sum((dec(r['_printed_cost']) for r in bases),Decimal(0))
        base_error=sum((uncertainty(r['_printed_cost']) for r in bases),uncertainty(row['_printed_price']))
        if abs(printed_base-direct)>base_error:
            return 'PERCENTAGE_BASE_REVIEW'
        rate=dec(row['displayed_norm']); dr=uncertainty(row['displayed_norm']); db=uncertainty(row['_printed_price'])
        err=(abs(rate)*db+abs(printed_base)*dr+dr*db)/100+uncertainty(row['_printed_cost'])
        if abs(printed_base*rate/100-printed_cost)>err:
            return 'PERCENTAGE_VALUE_REVIEW'
    return 'DISPLAYED_M_BASE_RECONCILED_TOPOLOGY_REVIEW'


def compare(ath, boq_text, blind_text, priced_text):
    src=ath_positions(ath); boq=boq_blocks(boq_text); blind=blocks(blind_text); priced=blocks(priced_text,True)
    if set(boq)!=set(src) or set(blind)!=set(src) or set(priced)!=set(src):
        raise ValueError('Print/ATH position coverage mismatch')
    result=[]
    for n, expected in src.items():
        a,b=blind[n],priced[n]
        issues=[]; anchors={}
        if Decimal(expected['quantity'])!=Decimal(boq[n]['quantity']) or Decimal(a['quantity'])!=Decimal(expected['quantity']):
            issues.append('QUANTITY_MISMATCH')
        for label, item in (('BOQ',boq[n]),('BLIND',a),('PRICED',b)):
            basis=basis_anchor(item['header'],expected['basis'])
            unit=bool(re.search(r'(?<!\S)'+re.escape(expected['unit'])+r'(?!\S)',item['header']))
            description=description_coverage(expected['description'],item['header'])
            anchors[label]=dict(basis_anchor=basis,unit_token=unit,description_coverage=description)
            if basis is False:issues.append(label+'_BASIS_REVIEW')
            if not unit:issues.append(label+'_UNIT_REVIEW')
            if description<1:issues.append(label+'_DESCRIPTION_REVIEW')
        if not a['rows']:
            issues.append('NO_PRINTED_RMS')
        if [signature(r) for r in a['rows']]!=[signature(r) for r in b['rows']]:
            issues.append('RMS_SIGNATURE_MISMATCH')
        if a['notes'] or b['notes']:
            issues.append('UNCLASSIFIED_PRINT_LINES')
        for i,r in enumerate(a['rows']):
            r['expression_status']=expr_check(r,expected['quantity'])
            r['percentage_review']=r['unit']=='%'
            r['identity_review']=not bool(r['code']) or r['unit']=='%'
            if i<len(b['rows']):
                other=b['rows'][i]
                name_a=compact(' '.join(r['name_parts'])); name_b=compact(' '.join(other['name_parts']))
                r['name_print_agreement']=name_a==name_b
                if not r['name_print_agreement']:
                    r['identity_review']=True
                if signature(r)==signature(other) and r['unit']=='%':
                    r['percentage_arithmetic']=(
                        'PERCENTAGE_BASE_INCOMPLETE_REVIEW' if a['notes'] or b['notes']
                        else percentage_check(b['rows'],i))
        result.append(dict(position=n,ath=expected,boq=boq[n],anchors=anchors,blind=a,priced_reference=dict(page=b['page'],header=b['header'],rows=[{k:v for k,v in r.items() if not k.startswith('_') and k!='raw_line'} for r in b['rows']],notes=b['notes']),issues=issues,status='PRINT_SIGNATURE_AGREEMENT_REVIEW' if not issues else 'PRINT_CONFLICT_REVIEW'))
    rms=[x for r in result for x in r['blind']['rows']]
    return dict(schema='operis.pdf-rms-reference.v1',positions=result,summary=dict(positions=len(result),signature_agreement=sum(bool(r['blind']['rows']) and not {'RMS_SIGNATURE_MISMATCH','UNCLASSIFIED_PRINT_LINES'}.intersection(r['issues']) for r in result),quantity_agreement=sum('QUANTITY_MISMATCH' not in r['issues'] for r in result),blind_rms=len(rms),priced_rms=sum(len(r['priced_reference']['rows']) for r in result),resource_name_agreement=sum(x.get('name_print_agreement',False) for x in rms),expression_status=dict(Counter(x['expression_status'] for x in rms)),percentage_arithmetic=dict(Counter(x.get('percentage_arithmetic','UNPAIRED') for x in rms if x['percentage_review'])),issues=dict(Counter(i for r in result for i in r['issues'])),normative_verified=0,prices_imported=0))


def extract(path):
    return subprocess.run(['pdftotext','-layout','-enc','UTF-8',str(path),'-'],check=True,capture_output=True).stdout.decode('utf-8')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    for name in ('ath','boq','blind','priced','output'):
        p.add_argument('--'+name,required=True,type=Path)
    a=p.parse_args(); paths={k:getattr(a,k) for k in ('ath','boq','blind','priced')}
    if a.output.exists():raise FileExistsError(a.output)
    raw={k:v.read_bytes() for k,v in paths.items()}
    report=compare(raw['ath'],*(extract(paths[k]) for k in ('boq','blind','priced')))
    if any(v.read_bytes()!=raw[k] for k,v in paths.items()):raise ValueError('Source changed during extraction')
    report['source_sha256']={k:hashlib.sha256(v).hexdigest() for k,v in raw.items()}
    with a.output.open('x',encoding='utf-8') as f:json.dump(report,f,ensure_ascii=False,indent=2)
    print(json.dumps(report['summary'],ensure_ascii=False))


if __name__=='__main__':main()
