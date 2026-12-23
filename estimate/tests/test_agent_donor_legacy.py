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


if __name__ == '__main__':
    unittest.main()
