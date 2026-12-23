import tempfile
import unittest
from pathlib import Path

from estimate.agent_donor_legacy import normalize
from estimate.agent_donor_v2 import digest


def fixture(root):
    p = root / 'synthetic.ath'
    p.write_bytes(('''[KOSZTORYS ATHENASOFT]
wf=4
[RMS ZEST 5]
ty=M
na=material
id=1
jm=szt.\t020
[RMS ZEST 6]
ty=M\t1
na=auxiliary
id=2
jm=%\t147
[POZYCJA]
id=10
pd=Edition\tKNR\t1 0001-01\t1\t0001-01\t\t1
na=install
op=0\t0
ob=3
jm=szt.\t020
[RMS 5]
nz=2\t0\t2
np=1
wa=100
il=6
[RMS 6]
nz=2\t0\t2
np=0
op=M
wa=2
il=2
''').encode('cp1250'))
    o = dict(source_sha256=digest(p.read_bytes()), position_id='10', publisher='Edition',
             catalog_type='KNR', catalog_no='1', position_no='0001-01', description='install',
             unit_raw='szt.\t020', quantity='3', modifiers=[], rms=[
             dict(rms_ref='5', type='M', resource_name='material', resource_id='1', resource_unit='szt.\t020', norm_nz='2\t0\t2', np='1', amount_il='6'),
             dict(rms_ref='6', type='M\t1', resource_name='auxiliary', resource_id='2', resource_unit='%\t147', norm_nz='2\t0\t2', np='0', amount_il='2')])
    return p,o


class LegacyTests(unittest.TestCase):
    def test_explicit_base_and_no_prices(self):
        with tempfile.TemporaryDirectory() as tmp:
            p,o=fixture(Path(tmp))
            r=normalize(p,o)
            self.assertEqual(r['resources'][1]['base_refs'],['5'])
            self.assertEqual(r['resources'][0]['unit_norm'],'2')
            self.assertFalse(r['prices_included'])
            self.assertNotIn('amount_il',r['resources'][0])
            self.assertIn('NOT_APPROVED',r['status'])

    def test_historical_percent_mismatch_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            p,o=fixture(Path(tmp))
            p.write_bytes(p.read_bytes().replace(b'wa=100',b'wa=80'))
            o['source_sha256']=digest(p.read_bytes())
            with self.assertRaisesRegex(ValueError,'percentage base'):
                normalize(p,o)

    def test_modified_basis_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            p,o=fixture(Path(tmp))
            o['modifiers']=['unknown']
            with self.assertRaisesRegex(ValueError,'Modified'):
                normalize(p,o)

    def test_source_hash_mismatch_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            p,o=fixture(Path(tmp))
            p.write_bytes(p.read_bytes()+b'\n')
            with self.assertRaisesRegex(ValueError,'SHA mismatch'):
                normalize(p,o)



def wf5_fixture(root, *, effective=False, bad_base=False):
    from estimate.agent_donor_legacy import source_position
    p=root/'synthetic_wf5.ath'
    norm='3' if effective else '2'
    amount='9' if effective else '6'
    parent='999' if bad_base else '102'
    p.write_bytes(('[KOSZTORYS ATHENASOFT]\r\nwf=5\r\n\r\n'
        '[RMS ZEST 5]\r\nty=M\t0\r\nna=material\t0\t\r\nid=1\t2\t\r\njm=szt.\t020\r\n\r\n'
        '[RMS ZEST 6]\r\nty=M\t1\r\nna=auxiliary\t0\t\r\nid=2\t1\t\r\njm=%\t147\r\n\r\n'
        '[POZYCJA]\r\nid=10\r\npd=Edition\tKNR\t1 0001-01\t1\t0001-01\t\t1\r\n'
        'na=install\r\nop=0\t1\t0\t0\t0\t0\t0\t0\t0\r\nob=3\t3\t\t1\r\njm=szt.\t020\r\n\r\n'
        '[RMS 5]\r\nid=101\r\nnz=2\t0\t2\t\r\nnp=1\t0\t'+parent+'\r\nwa=100\r\nil='+amount+
        '\r\nij='+norm+'\t'+norm+'\r\n\r\n'
        '[RMS 6]\r\nid=102\r\nnz=3\t0\t3\t\r\nnp=0\t0\t0\r\nop=M\t0\r\nwa=3\r\nil=3\r\nij=1\t3\r\n\r\n').encode('cp1250'))
    pos,links,masters=source_position(p.read_bytes(),'10')
    o=dict(source_sha256=digest(p.read_bytes()),pair_id='valid',position_id='10',publisher='Edition',
        catalog_type='KNR',catalog_no='1',position_no='0001-01',description='install',
        unit_raw=pos['jm'],quantity=pos['ob'],modifiers=[],rms=[],link_evidence=[])
    for ref,raw in links:
        m=masters[ref]
        o['rms'].append(dict(rms_ref=ref,type=m['ty'],resource_name=m['na'],resource_id=m['id'],
            resource_unit=m['jm'],norm_nz=raw['nz'],np=raw['np'],amount_il=raw['il']))
        o['link_evidence'].append(dict(rms_ref=ref,line=1,
            fields=[[k,v] for k,v in raw.items() if k in ('id','nz','np','op','ij','il')]))
    return p,o


def rewrite_wf5(p, o, before, after):
    """Refresh synthetic observations from the modified original."""
    from estimate.agent_donor_legacy import source_position
    data=p.read_bytes()
    assert before in data
    p.write_bytes(data.replace(before,after,1))
    o['source_sha256']=digest(p.read_bytes())
    pos,links,masters=source_position(p.read_bytes(),'10')
    o['rms']=[]
    o['link_evidence']=[]
    for ref,raw in links:
        m=masters[ref]
        o['rms'].append(dict(rms_ref=ref,type=m['ty'],resource_name=m['na'],
            resource_id=m['id'],resource_unit=m['jm'],norm_nz=raw['nz'],
            np=raw['np'],amount_il=raw['il']))
        o['link_evidence'].append(dict(rms_ref=ref,line=1,
            fields=[[k,v] for k,v in raw.items() if k in ('id','nz','np','op','ij','il')]))


class Wf5Tests(unittest.TestCase):
    def test_native_percent_topology_and_identity(self):
        from estimate.agent_donor_legacy import absolute_identity
        with tempfile.TemporaryDirectory() as tmp:
            p,o=wf5_fixture(Path(tmp))
            r=normalize(p,o)
            self.assertEqual(r['source_format'],'5')
            self.assertEqual(r['resources'][0]['type'],'M')
            self.assertEqual(r['resources'][0]['name'],'material\t0')
            self.assertEqual(r['resources'][1]['base_refs'],['5'])
            self.assertEqual(r['resources'][1]['unit_norm'],'3')
            self.assertFalse(r['prices_included'])
            self.assertEqual(absolute_identity(p,o,'5')['resource_id'],'1\t2')
            with self.assertRaisesRegex(ValueError,'absolute RMS'):absolute_identity(p,o,'6')

    def test_effective_requires_explicit_scenario(self):
        with tempfile.TemporaryDirectory() as tmp:
            p,o=wf5_fixture(Path(tmp),effective=True)
            with self.assertRaisesRegex(ValueError,'explicit scenario'):normalize(p,o)
            r=normalize(p,o,allow_effective_norms=True)
            self.assertEqual(r['resources'][0]['unit_norm'],'3')
            self.assertEqual(r['resources'][0]['original_unit_norm'],'2')
            self.assertIn('EFFECTIVE_SCENARIO',r['status'])

    def test_wrong_local_id_or_edited_evidence_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p,o=wf5_fixture(Path(tmp),bad_base=True)
            with self.assertRaisesRegex(ValueError,'percentage base'):normalize(p,o)
            p,o=wf5_fixture(Path(tmp))
            o['link_evidence'][0]['fields'][0][1]='999'
            with self.assertRaisesRegex(ValueError,'topology mismatch'):normalize(p,o)

    def test_v4_display_projection_and_original_witness(self):
        with tempfile.TemporaryDirectory() as tmp:
            p,o=wf5_fixture(Path(tmp))
            for r in o['rms']:
                for k in ('resource_name','resource_id','norm_nz'):
                    r[k]=r[k].strip()
            self.assertEqual(normalize(p,o)['resources'][0]['unit_norm'],'2')
            o['rms'][0]['norm_nz']='2\t0\t3'
            with self.assertRaisesRegex(ValueError,'Database/source link mismatch'):
                normalize(p,o)

    def test_explicit_native_custom_material_has_no_invented_code(self):
        from estimate.agent_donor_legacy import absolute_identity
        with tempfile.TemporaryDirectory() as tmp:
            p,o=wf5_fixture(Path(tmp))
            rewrite_wf5(p,o,b'id=1\t2\t\r\n',b'id=\t3\t\r\n')
            o['rms'][0]['resource_id']='3' # historical indexed projection
            item=absolute_identity(p,o,'5')
            self.assertEqual(item['resource_id'],'\t3')
            self.assertEqual(item['resource_id_status'],'NATIVE_CUSTOM_NO_CATALOG_CODE')
            self.assertEqual(normalize(p,o)['resources'][0]['resource_id'],'\t3')

    def test_bounded_decimal_formula_and_reconciliation(self):
        from estimate.agent_donor_wf5 import expression_value
        from decimal import Decimal
        self.assertEqual(expression_value('0,0993+28*0,0096'),Decimal('0.3681'))
        for expression in ('1/2','1-2','1+__import__','1+2*','1+'+'2+'*20+'3'):
            with self.assertRaises(ValueError):expression_value(expression)
        with tempfile.TemporaryDirectory() as tmp:
            p,o=wf5_fixture(Path(tmp))
            rewrite_wf5(p,o,b'nz=2\t0\t2\t',b'nz=2\t0\t1+1\t')
            with self.assertRaisesRegex(ValueError,'explicit scenario'):normalize(p,o)
            r=normalize(p,o,allow_effective_norms=True)
            self.assertEqual(r['resources'][0]['unit_norm'],'2')
            self.assertEqual(r['resources'][0]['source_norm_expression'],'1+1')
            rewrite_wf5(p,o,b'nz=2\t0\t1+1\t',b'nz=2\t0\t3+1\t')
            with self.assertRaisesRegex(ValueError,'expression does not reconcile'):
                normalize(p,o,allow_effective_norms=True)

    def test_percent_amount_rounding_is_bounded(self):
        with tempfile.TemporaryDirectory() as tmp:
            p,o=wf5_fixture(Path(tmp))
            rewrite_wf5(p,o,b'ij=1\t3\r\n',b'ij=1\t3,001\r\n')
            self.assertEqual(normalize(p,o)['resources'][1]['base_refs'],['5'])
            rewrite_wf5(p,o,b'ij=1\t3,001\r\n',b'ij=1\t3,02\r\n')
            with self.assertRaisesRegex(ValueError,'Percentage amount/ij mismatch'):normalize(p,o)

    def test_fixed_material_is_not_a_unit_norm(self):
        with tempfile.TemporaryDirectory() as tmp:
            p,o=wf5_fixture(Path(tmp))
            rewrite_wf5(p,o,b'nz=2\t0\t2\t',b'nz=2\t1\t2\t')
            rewrite_wf5(p,o,b'il=6\r\nij=2\t2\r\n',b'il=2\r\nij=0,666666666667\t2\r\n')
            with self.assertRaisesRegex(ValueError,'fixed wf=5 norm'):normalize(p,o)
            item=normalize(p,o,fixed_materials=True)['resources'][0]
            self.assertEqual(item['historical_fixed_total'],'2')
            self.assertNotIn('unit_norm',item)


class TypedLegacyTests(unittest.TestCase):
    def test_typed_wf4_structured_quantity_and_selective_percent_base(self):
        from estimate.agent_donor_legacy import absolute_identity
        with tempfile.TemporaryDirectory() as tmp:
            p,o=fixture(Path(tmp))
            o['pair_id']='valid'
            rewrite_wf5(p,o,b'ty=M\nna=material\nid=1',b'ty=M\t0\nna=material\t0\nid=\t0')
            rewrite_wf5(p,o,b'ob=3\n',b'ob=3\t3\t\t1\n')
            o['quantity']='3\t3\t\t1'
            rewrite_wf5(p,o,b'op=0\t0\n',b'op=0\t1\t0\t0\t1\t0\t0\t0\n')
            rewrite_wf5(p,o,b'[POZYCJA]',b'[RMS ZEST 7]\nty=M\t0\nna=independent\t0\nid=7\t2\njm=szt.\t020\n[POZYCJA]')
            rewrite_wf5(p,o,b'[RMS 6]',b'[RMS 7]\nnz=1\t0\t1\nnp=0\nwa=30\nil=3\n[RMS 6]')
            o['rms'][0]['resource_id']='0'
            with self.assertRaises(ValueError):normalize(p,o)
            r=normalize(p,o,allow_effective_norms=True)
            self.assertEqual(r['resources'][-1]['base_refs'],['5'])
            self.assertEqual(r['resources'][0]['resource_id'],'\t0')
            self.assertEqual(r['source_format'],'4')
            self.assertIn('EFFECTIVE_SCENARIO',r['status'])
            self.assertEqual(absolute_identity(p,o,'5')['resource_id'],'\t0')
            rewrite_wf5(p,o,b'np=0\nwa=30\nil=3',b'np=0\nwa=30\nil=4')
            with self.assertRaisesRegex(ValueError,'does not reconcile'):
                normalize(p,o,allow_effective_norms=True)

    def test_legacy_formula_requires_explicit_scenario(self):
        with tempfile.TemporaryDirectory() as tmp:
            p,o=fixture(Path(tmp))
            rewrite_wf5(p,o,b'nz=2\t0\t2\n',b'nz=2\t0\t1+1\n')
            with self.assertRaises(ValueError):normalize(p,o)
            r=normalize(p,o,allow_effective_norms=True)
            self.assertEqual(r['resources'][0]['source_norm_expression'],'1+1')



if __name__ == '__main__':
    unittest.main()
