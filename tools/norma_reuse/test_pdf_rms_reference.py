import unittest

from pdf_rms_reference import compare, expr_check, basis_anchor, percentage_check


ATH = ('[KOSZTORYS ATHENASOFT]\nwf=4\n[POZYCJA]\nid=8\nnu=1\npd=TEST\tKNR\t9-99 0001-01\t9-99\t0001-01\t\t1\nna=Synthetic task\njm=m\t040\nob=2\n').encode('cp1250')
BOQ = ' 1 KNR 9-99      Synthetic task    m\n d.1.1 0001-01\n    RAZEM  2.000\n'
BLIND = ' 1 KNR 9-99      Synthetic task    m\n d.1.1 0001-01\n    -- Robocizna --\n    999      0.5*2=    r-g    1.0000\n    -- Materiały --\n    123      Example material    kg    2.0000\n    0000000  materiały pomocnicze(od M)    %    1.5000\n    Razem pozycja 1    2.000\n'
PRICED = 'KALKULACJA SZCZEGÓŁOWA CEN JEDNOSTKOWYCH POZYCJI\n'+BLIND.replace('1.0000\n','1.0000  10.00  10.0000\n').replace('2.0000\n','2.0000  5.00  10.0000\n').replace('1.5000\n','1.5000  10.00  0.1500\n')


class ReferenceTests(unittest.TestCase):
    def test_paired_evidence_and_percent(self):
        r=compare(ATH,BOQ,BLIND,PRICED)
        self.assertEqual(r['summary']['signature_agreement'],1)
        self.assertEqual(r['summary']['quantity_agreement'],1)
        self.assertEqual(r['summary']['blind_rms'],3)
        self.assertEqual(r['summary']['normative_verified'],0)
        self.assertEqual(r['summary']['prices_imported'],0)
        self.assertEqual(r['summary']['percentage_arithmetic'],{'DISPLAYED_M_BASE_RECONCILED_TOPOLOGY_REVIEW':1})
        self.assertEqual(r['positions'][0]['blind']['rows'][0]['expression_status'],'DISPLAY_ROUNDING_RECONCILED')
        self.assertNotIn('_printed_price',r['positions'][0]['priced_reference']['rows'][0])

    def test_scope_and_norm_conflict(self):
        r=compare(ATH,BOQ.replace('2.000','3.000'),BLIND,PRICED.replace('2.0000  5.00','3.0000  5.00'))
        self.assertIn('QUANTITY_MISMATCH',r['positions'][0]['issues'])
        self.assertIn('RMS_SIGNATURE_MISMATCH',r['positions'][0]['issues'])

    def test_missing_rms_kept(self):
        r=compare(ATH,BOQ,BLIND.split('-- Robocizna --')[0]+'Razem pozycja 1  2.000\n',PRICED)
        self.assertIn('NO_PRINTED_RMS',r['positions'][0]['issues'])
        self.assertEqual(r['summary']['positions'],1)

    def test_missing_print_row_rejected(self):
        with self.assertRaises(ValueError):
            compare(ATH,BOQ,BLIND.replace('Razem pozycja 1','Razem pozycja 2'),PRICED)

    def test_fixed_total_is_not_transferable_norm(self):
        row=dict(type='M',unit='kg',displayed_norm='5.0000',name_parts=[],continuation=['2*5='])
        self.assertEqual(expr_check(row,'2'),'FIXED_TOTAL_CANDIDATE_REVIEW')
        self.assertEqual(expr_check(row,'3'),'EXPRESSION_REVIEW')

    def test_basis_split_and_wrong_code(self):
        basis=['','KNR','','9-99','0001-01','','1']
        self.assertTrue(basis_anchor(' 1 KNR 9-99 0001- Task\n d.1.1 01  continuation',basis))
        self.assertFalse(basis_anchor(' 1 KNR 9-99 0001-02 Task\n d.1.1',basis))

    def test_percent_wrong_base(self):
        rows=[dict(type='M',unit='kg',_printed_cost='10.0000'),
              dict(type='M',unit='%',name_parts=['materiały pomocnicze(od M)'],_printed_price='20.00',_printed_cost='0.3000',displayed_norm='1.5000')]
        self.assertEqual(percentage_check(rows,1),'PERCENTAGE_BASE_REVIEW')


if __name__=='__main__':unittest.main()
