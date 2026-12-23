import unittest

from boq_aggregate_reference import read_summary, compare
from supplier_offer_reference import parse_offer


SUMMARY='ZESTAWIENIE ROBOCIZNY\n 1. Labor  r-g  1,0000\n RAZEM\n\fZESTAWIENIE MATERIAŁÓW\n 1. Pipe DN100  m  2,0000\n 2. materiały pomocnicze  zł\n RAZEM\n\fZESTAWIENIE SPRZĘTU\n 1. Machine  m-g  0,5000\n RAZEM'
HEADER=['Lp.','Kod towaru','Nazwa towaru','JM','Ilość','Cena','Netto','VAT']
OFFER='nr: SYNTHETIC 01.01.2020\nData ważności: 02.01.2020\nRazem: 25,00'
TABLE=[HEADER,['1.','TOWAR','Variant A','szt','2','10,00','20,00','23%'],['2.','TRANSPORT','Delivery','szt','1','5,00','5,00','23%']]


class IndependentReferencesTests(unittest.TestCase):
    def test_summary_never_allocates(self):
        rows=read_summary(SUMMARY)
        self.assertEqual(len(rows),4)
        self.assertIsNone(rows[2]['quantity'])
        self.assertEqual(rows[1]['quantity'],'2.0000')

    def test_compare_missing_extra_and_quantity(self):
        rows=read_summary(SUMMARY)
        proposed=[dict(type='R',name='Labor',unit='r-g',quantity='1'),dict(type='M',name='Pipe DN100',unit='m',quantity='1'),dict(type='M',name='Pipe DN110',unit='m',quantity='1')]
        r=compare(rows,proposed)
        self.assertEqual(r['counts'],{'DISPLAYED_QUANTITY_MATCH':1,'AGGREGATE_QUANTITY_REVIEW':1,'MISSING_RESOURCE_REVIEW':2,'ADDED_RESOURCE_REVIEW':1})
        self.assertFalse(r['scope_approved'])

    def test_incomplete_summary_rejected(self):
        with self.assertRaises(ValueError):read_summary(SUMMARY.split('\f') [0])

    def test_offer_arithmetic_and_generic_identity(self):
        r=parse_offer([(OFFER,[TABLE])])
        self.assertEqual(r['net_total'],'25.00')
        self.assertEqual(r['rows'][0]['identity_state'],'GENERIC_CODE_VARIANT_REVIEW')
        self.assertEqual(r['rows'][1]['kind'],'TRANSPORT_SERVICE')
        self.assertFalse(r['current_price_approved'])

    def test_offer_rejects_bad_line_or_total(self):
        with self.assertRaises(ValueError):parse_offer([(OFFER.replace('25,00','24,00'),[TABLE])])
        with self.assertRaises(ValueError):parse_offer([(OFFER,[[HEADER,['1.','TOWAR','Variant A','szt','2','10,00','21,00','23%']]])])


if __name__=='__main__':unittest.main()
