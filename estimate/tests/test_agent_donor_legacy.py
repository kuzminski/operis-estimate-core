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


if __name__ == '__main__':
    unittest.main()
