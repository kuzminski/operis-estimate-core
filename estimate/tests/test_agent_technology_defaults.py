import tempfile
import unittest
from pathlib import Path

from estimate.agent_donor_v2 import digest
from estimate.agent_technology_defaults import extract, resolve_one
from estimate.agent_technology_geometry import width_proxies


def donor(sha, position, description, unit='m2\t050', **kw):
    return dict(source_sha256=sha, pair_id=sha, position_id=str(position),
                description=description, unit_raw=unit, **kw)


class TechnologyTests(unittest.TestCase):
    def test_explicit_beats_history(self):
        rows=[donor('a',1,'Podłoża pod kanały grubości 10 cm'),
              donor('b',1,'Podłoża pod kanały grubości 10 cm')]
        r=resolve_one('Podsypka pod rurę grubość 15 cm','bedding_thickness_m',rows)
        self.assertEqual((r['status'],r['value']),('BOQ_EXPLICIT','0.15'))

    def test_one_document_one_vote(self):
        rows=[donor('a',i,'Podsypka grubość 20 cm') for i in range(10)]
        rows += [donor(s,1,'Podłoża pod kanały grubości 10 cm') for s in ('b','c')]
        r=resolve_one('Podsypka pod rury','bedding_thickness_m',rows)
        self.assertEqual((r['status'],r['value']),('HISTORICAL_MAJORITY_SCENARIO','0.1'))
        self.assertEqual(r['votes'],{'0.1':2,'0.2':1})

    def test_tie_and_mixed_document(self):
        rows=[donor('a',1,'Podsypka 10 cm'),donor('a',2,'Podsypka 20 cm'),
              donor('b',1,'Podsypka 10 cm'),donor('c',1,'Podsypka 20 cm')]
        r=resolve_one('Podsypka pod rury','bedding_thickness_m',rows)
        self.assertIsNone(r['value'])
        self.assertEqual(r['mixed_documents'],1)

    def test_plurarity_not_automatic(self):
        rows=[donor(s,1,'Podsypka '+v+' cm') for s,v in zip('abcde',['10','10','20','30','40'])]
        r=resolve_one('Podsypka pod rury','bedding_thickness_m',rows)
        self.assertEqual(r['status'],'HISTORICAL_PLURALITY_REVIEW')
        self.assertIsNone(r['value'])
        self.assertEqual(r['suggested_value'],'0.1')

    def test_soil_source_only(self):
        rows=[donor('a',1,'Wykop w gruncie kat. III','m3\t060')]
        self.assertEqual(resolve_one('Wykop w gruncie kat. III-IV','soil_category',rows)['value'],'3-4')
        self.assertEqual(resolve_one('Wykop','soil_category',rows)['status'],'BOQ_REQUIRED')
        self.assertEqual(extract('Roboty ziemne w ziemi kat. II')['soil_category'],['2'])

    def test_layers_and_ranges(self):
        self.assertEqual(extract('Obsypka 30 cm ponad wierzch rury'),{'cover_above_crown_m':['0.3']})
        self.assertEqual(extract('Kanały rurowe - obsypka o grubości 30 cm'),{'surround_thickness_m':['0.3']})
        self.assertEqual(extract('Nawierzchnia z kostki gr. 8 cm na podsypce'),{})
        r=resolve_one('Wykop DN90 o szerokości 0,8-1,5 m','trench_width_m',
                      [donor('a',1,'Wykop DN90 szerokość 1 m','m3\t060')])
        self.assertEqual(r['status'],'BOQ_DIMENSION_REVIEW')

    def test_width_needs_matching_diameter_namespace(self):
        rows=[donor(s,1,'Wykop OD90 szerokość 0,8 m','m3\t060') for s in ('a','b')]
        self.assertIsNone(resolve_one('Wykop DN90','trench_width_m',rows)['value'])
        self.assertEqual(resolve_one('Wykop OD90','trench_width_m',rows)['value'],'0.8')

    def test_width_proxy_reconciles_source(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/'synthetic.ath'
            p.write_bytes(('[KOSZTORYS ATHENASOFT]\nwf=4\n[POZYCJA]\nid=1\nna=Podsypka 10 cm\nob=8\n[PRZEDMIAR]\nwo=8\t1\t10*0,8\n[POZYCJA]\nid=2\nna=Montaz rurociagu OD90\nob=10\n').encode('cp1250'))
            sha=digest(p.read_bytes())
            rows=[donor(sha,1,'Podsypka 10 cm',quantity='8',element_no='1',ordinal='1'),
                  donor(sha,2,'Montaz rurociagu OD90','m\t040',quantity='10',element_no='1',ordinal='2')]
            result=width_proxies(rows,Path(tmp))
            self.assertEqual(len(result),1)
            self.assertEqual(result[0]['value'],'0.8')
            self.assertIn('NOT_EXCAVATION_WIDTH',result[0]['geometry_evidence']['meaning'])
            p.write_bytes(p.read_bytes().replace(b'10*0,8',b'10*0,9'))
            self.assertEqual(width_proxies(rows,Path(tmp)),[])


    def test_complementary_files_count_as_one_project(self):
        rows=[donor('a',1,'Podsypka 20 cm',source_family='f'),
              donor('b',1,'Podsypka 20 cm',source_family='f'),
              donor('c',1,'Podsypka 10 cm')]
        r=resolve_one('Podsypka pod rury','bedding_thickness_m',rows)
        self.assertEqual(r['votes'],{'0.1':1,'0.2':1})
        self.assertIsNone(r['value'])
        self.assertEqual(r['documents_with_evidence'],2)
        family=next(e for e in r['evidence'] if e.get('source_family')=='f')
        self.assertEqual(family['source_sha256s'],['a','b'])
        rows[1]['description']='Podsypka 30 cm'
        r=resolve_one('Podsypka pod rury','bedding_thickness_m',rows)
        self.assertEqual(r['mixed_documents'],1)



if __name__=='__main__':
    unittest.main()
