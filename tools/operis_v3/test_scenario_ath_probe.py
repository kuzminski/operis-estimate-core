import tempfile
import unittest
from pathlib import Path
from decimal import Decimal as D
from test_native_full_pricing import HEADER, MASTERS, pos
from test_agent_price_workflow import evidence
from native_full_pricing import template
from scenario_ath_probe import render, measurement_section
from operis_pricing import native_observations
from audit_percent_links import audit


def fixture(root):
    p=root/'source.ath'
    masters=MASTERS.replace('jm=szt.\t020\r\n','jm=szt.\t020\r\nce=0\r\ncw=0\r\nwa=0\r\nil=4\r\n').replace('jm=%\t147\r\n','jm=%\t147\r\nce=0\r\ncw=0\r\nwa=0\r\nil=0\r\n').replace('jm=r-g\t149\r\n','jm=r-g\t149\r\nce=0\r\ncw=0\r\nwa=0\r\nil=2\r\n')
    def row(i,link):
        return pos(i,link).replace('jm=m\t040\r\n','jm=m\t040\r\n[PRZEDMIAR]\r\nwo=1+1\t1\t2\r\n')
    p.write_bytes((HEADER+'nan=TEST UNPRICED\r\n'+masters+row(1,31)+row(2,51)+'[POZYCJA]\r\nid=3\r\nna=TEST NO RMS\r\nob=1\t1\t\t1\r\njm=szt.\t020\r\n').encode('cp1250'))
    book=template(p)
    book.update(purpose='EVIDENCED_PRICING_TRIAL',date='2026-03-01',region='TEST')
    for ref,rate in [('5','10'),('1','47')]:
        book['resources'][ref].update(price=rate,evidence=evidence(),currency='PLN',convention='PLN_NET_RESOURCE',region='TEST',valid_from='2026-01-01',valid_until='2026-03-31')
    book['engineering_review']['1']=dict(scope_complete=True,reason='synthetic complete')
    return p,book


class ProbeTests(unittest.TestCase):
    def test_mixed_shared_masters(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp);p,b=fixture(root);raw=p.read_bytes();data,r=render(p,b)
            self.assertEqual(p.read_bytes(),raw)
            self.assertEqual(r['priced_positions'],1)
            self.assertEqual(r['blocked_position_ids'],['2','3'])
            self.assertEqual(D(r['partial_net']),D('109.19'))
            self.assertIsNone(r['project_total'])
            self.assertEqual(len(r['shared_master_splits']),3)
            self.assertEqual(data.count(b'wo=1+1\t1\t2'),2)
            self.assertEqual(data.count(b'[PRZEDMIAR]\r\nwo=1+1\t1\t2\r\n\r\n[RMS '),2)
            out=root/'probe.ath';out.write_bytes(data)
            rows=native_observations(out)['positions']
            self.assertEqual(rows[1]['description'],'BRAK WYCENY - TEST')
            self.assertEqual(rows[0]['links'][0]['resource'],rows[1]['links'][0]['resource'])
            self.assertNotEqual(rows[0]['links'][0]['ref'],rows[1]['links'][0]['ref'])
            self.assertEqual(audit(out)['nonzero_calibration_rows'],1)
    def test_measurement_separator_preserves_records(self):
        expected='[PRZEDMIAR]\r\nwo=1+1\t1\t2\t\r\nwo=3*4\t1\t12\r\n\r\n'
        for body in ('\nwo=1+1\t1\t2\t\nwo=3*4\t1\t12\n',
                     '\nwo=1+1\t1\t2\t\r\nwo=3*4\t1\t12\r\n\r\n',
                     '\r\nwo=1+1\t1\t2\t\r\nwo=3*4\t1\t12'):
            self.assertEqual(measurement_section(body),expected)

    def test_no_priced_rows_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p,b=fixture(Path(tmp));b['engineering_review']['1']=None
            with self.assertRaisesRegex(ValueError,'No fully priced'):render(p,b)
    def test_missing_rate_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            p,b=fixture(Path(tmp));b['resources']['5']['price']=None
            with self.assertRaisesRegex(ValueError,'No fully priced'):render(p,b)
    def test_scope_closed_shared_masters_not_split(self):
        with tempfile.TemporaryDirectory() as tmp:
            p,b=fixture(Path(tmp));b['engineering_review']['2']=dict(scope_complete=True,reason='synthetic')
            _,r=render(p,b)
            self.assertEqual(r['priced_positions'],2)
            self.assertEqual(r['shared_master_splits'],{})
            self.assertEqual(D(r['partial_net']),D('218.38'))
            self.assertIsNone(r['project_total'])

if __name__=='__main__':unittest.main()
