import json
import tempfile
import unittest
from pathlib import Path
from estimate.agent_donor_apply import apply, inspect, digest
from estimate.agent_donor_v2 import packet
from estimate.agent_pdf_scenario import match, queries, review, compile_choices, SCHEMA, PERCENT
from estimate.tests.test_agent_donor_apply import fixture


def raw(obj):
    return json.dumps(obj).encode()


def ref_fixture(target, *, fixed=False):
    a=dict(type='M',code='1',unit='szt.',displayed_norm='2.0000',name_parts=['material'],
        name_print_agreement=True,identity_review=False,expression_status='FIXED_TOTAL_CANDIDATE_REVIEW' if fixed else 'NO_PRINTED_EXPRESSION')
    b=dict(type='M',code='2',unit='%',displayed_norm='2.0000',name_parts=['auxiliary'],
        name_print_agreement=True,identity_review=True,expression_status='NO_PRINTED_EXPRESSION',percentage_arithmetic=PERCENT)
    rows=[a,b]
    reference=raw(dict(schema='operis.pdf-rms-reference.v1',source_sha256={k:'a'*64 for k in ('ath','boq','blind','priced')},
        summary=dict(normative_verified=0,prices_imported=0),positions=[dict(position=1,
            ath=dict(basis=['Edition','KNR','1 0001-01','1','0001-01','','1'],unit='szt.',quantity='3',description='install'),
            boq=dict(quantity='3'),blind=dict(rows=rows,notes=[],quantity='3',page=2),priced_reference=dict(rows=rows,notes=[]),issues=[])]))
    mapping=raw(dict(schema=SCHEMA,target_sha256=digest(target),reference_sha256=digest(reference),
        positions={'1':dict(reference_position='1',reason='Comparable synthetic operation')}))
    return reference,mapping


def prepared(root, fixed=False):
    db,target,sha,p,d,source_dir=fixture(root); target_raw=target.read_bytes()
    reference,mapping=ref_fixture(target_raw,fixed=fixed)
    dq,pq=queries(target_raw,reference,mapping)
    p.write_bytes(raw(packet(db,target,sha,queries=dq)))
    packet_raw=p.read_bytes()
    rr=raw(review(target_raw,reference,mapping,packet_raw)); data=json.loads(rr)
    picks={x['reference_row']:dict(candidate_id=x['candidates'][0]['candidate_id'],evidence='Synthetic identity checked') for x in data['positions']['1']['rows']}
    picks['2']['percentage_base_review']='All physical material rows checked'
    dec=dict(review_sha256=digest(rr),positions={'1':dict(variant_reviewed=True,scope_complete=True,
        reason='Synthetic scenario',scope_evidence='All fixture work checked',review_note='Trial',resources=picks)})
    return db,target,sha,p,d,source_dir,reference,mapping,rr,dec


class BridgeTests(unittest.TestCase):
    def test_exact_code_and_percent_apply(self):
        with tempfile.TemporaryDirectory() as tmp:
            db,target,sha,p,d,source,ref,mapping,rr,dec=prepared(Path(tmp))
            self.assertTrue(match(target.read_bytes(),ref)['rows']['1']['candidates'][0]['exact_basis'])
            choices=compile_choices(target.read_bytes(),ref,mapping,p.read_bytes(),rr,raw(dec))
            d.write_bytes(raw(choices)); data,report=apply(db,target,sha,p,d,source)
            masters,positions,_=inspect(data)
            links=positions['1']['links']
            self.assertEqual(len(links),2)
            self.assertEqual(links[0][1]['il'],'4,0000')
            self.assertEqual(links[0][1]['np'],'1\t0\t'+links[1][1]['id'])
            self.assertEqual(links[1][1]['il'],'0')
            self.assertEqual(report['new_scope_complete_declared'],1)
            self.assertIn(digest(ref),report['trace'][0]['resources'][0]['norm_evidence'])
            self.assertFalse(report['prices_included'])

    def test_fixed_total_requires_new_count(self):
        with tempfile.TemporaryDirectory() as tmp:
            db,t,sha,p,d,source,ref,m,rr,dec=prepared(Path(tmp),fixed=True)
            args=(t.read_bytes(),ref,m,p.read_bytes(),rr)
            with self.assertRaisesRegex(ValueError,'current BOQ total'):compile_choices(*args,raw(dec))
            dec['positions']['1']['resources']['1']['target_total']='3'
            result=compile_choices(*args,raw(dec))
            self.assertEqual(result['choices']['1']['individual_resources'][0]['unit_norm'],'1.5')

    def test_partial_and_percentage_base(self):
        with tempfile.TemporaryDirectory() as tmp:
            db,t,sha,p,d,source,ref,m,rr,dec=prepared(Path(tmp))
            args=(t.read_bytes(),ref,m,p.read_bytes(),rr)
            del dec['positions']['1']['resources']['1']
            with self.assertRaisesRegex(ValueError,'close scope'):compile_choices(*args,raw(dec))
            dec['positions']['1']['scope_complete']=False
            with self.assertRaisesRegex(ValueError,'every printed physical material'):compile_choices(*args,raw(dec))

    def test_stale_review_and_conflict(self):
        with tempfile.TemporaryDirectory() as tmp:
            db,t,sha,p,d,source,ref,m,rr,dec=prepared(Path(tmp))
            data=json.loads(rr);data['positions']['1']['rows'][0]['displayed_norm']='999'
            with self.assertRaisesRegex(ValueError,'differs'):compile_choices(t.read_bytes(),ref,m,p.read_bytes(),raw(data),raw(dec))
            data=json.loads(ref);data['positions'][0]['priced_reference']['rows'][0]['displayed_norm']='9'
            changed=raw(data); mapping=json.loads(m);mapping['reference_sha256']=digest(changed)
            result=review(t.read_bytes(),changed,raw(mapping),p.read_bytes())
            self.assertTrue(all(not r['candidates'] for r in result['positions']['1']['rows']))

    def test_percent_cannot_use_nonmaterial_base(self):
        with tempfile.TemporaryDirectory() as tmp:
            db,t,sha,p,d,source,ref,m,rr,dec=prepared(Path(tmp))
            c=compile_choices(t.read_bytes(),ref,m,p.read_bytes(),rr,raw(dec))
            c['choices']['1']['individual_resources'][1]['base_refs']=['2']
            d.write_bytes(raw(c))
            with self.assertRaisesRegex(ValueError,'physical materials'):apply(db,t,sha,p,d,source)


if __name__=='__main__':unittest.main()
