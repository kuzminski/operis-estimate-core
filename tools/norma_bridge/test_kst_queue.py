import csv
import tempfile
import unittest
from pathlib import Path

from tools.norma_bridge.kst_queue import inventory, prepare, verify, sha
from tools.norma_bridge.harden_v1 import harden


class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        self.source=self.root/'sources';self.source.mkdir()
        (self.source/'a.kst').write_bytes(b'NORMA-KST004062Szyfr synthetic a')
        (self.source/'same.KST.bin').write_bytes((self.source/'a.kst').read_bytes())
        (self.source/'b.kst').write_bytes(b'NORMA-KST004067Szyfr synthetic b')
        (self.source/'bad.kst').write_bytes(b'unknown')
        self.job=self.root/'job'
        self.queue=prepare(self.source,self.job,2)
        self.manifest=self.root/'manifest.csv'

    def log(self, identical=False, malformed=False):
        rows=[]
        for i,item in enumerate(self.queue['items']):
            path=self.job/'output'/item['expected']
            data=b'[KOSZTORYS ATHENASOFT]\r\nwf=4\r\n[RMS ZEST 1]\r\nid=1\r\n[POZYCJA]\r\nid=1\r\n[RMS 1]\r\n'
            if not identical:data+=('na=synthetic '+str(i)).encode()
            if malformed and i==0:data=data.replace(b'[RMS 1]',b'[RMS 99]')
            path.write_bytes(data)
            rows.append(dict(source=r'C:\private\input\{}'.format(item['staged']),source_sha256=item['kst_sha256'],
                output=r'C:\private\output\{}'.format(item['expected']),status='OK',ath_sha256=sha(path)))
        with self.manifest.open('w',encoding='utf-8-sig',newline='') as f:
            w=csv.DictWriter(f,fieldnames=list(rows[0]),delimiter=';');w.writeheader();w.writerows(rows)

    def test_inventory_and_queue_deduplicate(self):
        inv=inventory(self.source)
        self.assertEqual((inv['unique'],inv['original_files']), (2,3))
        self.assertEqual(len(inv['rejected']),1)
        self.assertEqual(len(list((self.job/'input').glob('*.kst'))),2)
        self.assertFalse(self.queue['native_conversion_performed'])
        self.assertEqual(sha(self.source/'a.kst'),sha(self.source/'same.KST.bin'))

    def test_valid_manifest_only_candidate(self):
        self.log()
        r=verify(self.job,self.manifest)
        self.assertEqual(r['counts'],{'CONVERTED_OBSERVATION_CANDIDATE':2})
        self.assertEqual(r['approved_norms'],0)
        self.assertFalse(r['native_equivalence_verified'])

    def test_duplicate_ath_needs_review(self):
        self.log(identical=True)
        self.assertEqual(verify(self.job,self.manifest)['counts'],{'REVIEW_DUPLICATE_ATH':2})

    def test_bad_ath_and_changed_source(self):
        self.log(malformed=True)
        self.assertEqual(verify(self.job,self.manifest)['counts']['INVALID_ATH'],1)
        (self.job/'input'/self.queue['items'][0]['staged']).write_bytes(b'tampered')
        with self.assertRaisesRegex(ValueError,'Staged input changed'):verify(self.job,self.manifest)

    def test_hash_mismatch(self):
        self.log()
        p=self.job/'output'/self.queue['items'][0]['expected'];p.write_bytes(p.read_bytes()+b'x')
        self.assertEqual(verify(self.job,self.manifest)['counts']['OUTPUT_HASH_MISMATCH'],1)

    def test_unknown_converter_never_patched(self):
        with self.assertRaisesRegex(ValueError,'Unknown V1'):harden(b'unknown')


if __name__=='__main__':unittest.main()
