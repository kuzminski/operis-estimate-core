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

    def test_grouped_blind_quantity_does_not_match_numeric_prefix(self):
        for quantity in ('2 000,000','2\u00a0000,000','2\u202f000,000','2 000.000'):
            with self.subTest(quantity=quantity):
                blind=BLIND.replace('Razem pozycja 1    2.000',
                                    'Razem pozycja 1    '+quantity)
                r=compare(ATH,BOQ,blind,PRICED)
                self.assertEqual(r['positions'][0]['blind']['quantity'],'2000.000')
                self.assertIn('QUANTITY_MISMATCH',r['positions'][0]['issues'])
                self.assertEqual(r['summary']['quantity_agreement'],0)

    def test_grouped_boq_and_blind_quantities_can_match_ath(self):
        for quantity in ('2 000,000','2\u00a0000,000','2\u202f000,000',
                         '2 000.000','2 000','2000,000'):
            with self.subTest(quantity=quantity):
                ath=ATH.replace(b'ob=2\n',b'ob=2000\n')
                boq=BOQ.replace('RAZEM  2.000','RAZEM  '+quantity)
                blind=BLIND.replace('Razem pozycja 1    2.000',
                                    'Razem pozycja 1    '+quantity)
                r=compare(ath,boq,blind,PRICED)
                self.assertEqual(r['summary']['quantity_agreement'],1)
                self.assertEqual(r['positions'][0]['issues'],[])

    def test_incomplete_or_ambiguous_blind_total_is_rejected(self):
        for quantity in ('2.000abc','2,000,000','2.000.000','2 00,000',
                         '2  000,000','2\t000,000','2.000 3.000',
                         '2e3','2.','2,','2.000 m',''):
            with self.subTest(quantity=quantity):
                blind=BLIND.replace('Razem pozycja 1    2.000',
                                    'Razem pozycja 1    '+quantity)
                with self.assertRaisesRegex(ValueError,'BLIND position 1: unsupported total quantity'):
                    compare(ATH,BOQ,blind,PRICED)

    def test_priced_total_columns_are_not_physical_quantities(self):
        priced=PRICED.replace('Razem pozycja 1    2.000',
                              'Razem pozycja 1    2 000,00    10,20    -2,00')
        r=compare(ATH,BOQ,BLIND,priced)
        self.assertEqual(r['summary']['quantity_agreement'],1)
        self.assertEqual(r['summary']['prices_imported'],0)
        for total in ('2.000abc','2.000 10.00oops','2.000 10,',''):
            with self.subTest(total=total):
                priced=PRICED.replace('Razem pozycja 1    2.000',
                                      'Razem pozycja 1    '+total)
                with self.assertRaisesRegex(ValueError,'PRICED position 1: unsupported total layout'):
                    compare(ATH,BOQ,BLIND,priced)

    def test_invalid_nonfinal_total_cannot_disappear(self):
        ath=ATH+ATH[ATH.index(b'[POZYCJA]'):].replace(b'id=8',b'id=9').replace(b'nu=1',b'nu=2')
        second=lambda s: s.replace(' 1 KNR',' 2 KNR').replace('Razem pozycja 1','Razem pozycja 2')
        blind=BLIND.replace('Razem pozycja 1    2.000','Razem pozycja 1    2.000junk')
        with self.assertRaisesRegex(ValueError,'BLIND position 1: unsupported total quantity'):
            compare(ath,BOQ+second(BOQ),blind+second(BLIND),
                    PRICED+second(PRICED.split('\n',1)[1]))

    def test_missing_rms_kept(self):
        r=compare(ATH,BOQ,BLIND.split('-- Robocizna --')[0]+'Razem pozycja 1  2.000\n',PRICED)
        self.assertIn('NO_PRINTED_RMS',r['positions'][0]['issues'])
        self.assertEqual(r['summary']['positions'],1)

    def test_missing_print_row_rejected(self):
        with self.assertRaises(ValueError):
            compare(ATH,BOQ,BLIND.replace('Razem pozycja 1','Razem pozycja 2'),PRICED)

    def test_unsupported_resource_rows_stay_open_in_both_prints(self):
        for blind_row, priced_row in (
            ('456      Other material    ha    0.5000',
             '456      Other material    ha    0.5000  6.00  3.0000'),
            ('Uncoded material ha 0.5000',
             'Uncoded material ha 0.5000 6.00 3.0000'),
            ('456      Other material    kg    -0.5000',
             '456      Other material    kg    -0.5000  6.00  -3.0000'),
        ):
            with self.subTest(blind_row=blind_row):
                anchor='    0000000  materiały pomocnicze'
                a=BLIND.replace(anchor,'    '+blind_row+'\n    orphaned continuation\n'+anchor)
                b=PRICED.replace(anchor,'    '+priced_row+'\n    orphaned continuation\n'+anchor)
                r=compare(ATH,BOQ,a,b)
                p=r['positions'][0]
                self.assertIn('UNCLASSIFIED_PRINT_LINES',p['issues'])
                self.assertEqual(p['status'],'PRINT_CONFLICT_REVIEW')
                self.assertEqual(r['summary']['signature_agreement'],0)
                self.assertEqual(p['blind']['notes'],[blind_row,'orphaned continuation'])
                self.assertEqual(p['priced_reference']['notes'],[priced_row,'orphaned continuation'])
                self.assertEqual(p['blind']['rows'][1]['name_parts'],['Example material'])
                self.assertEqual(r['summary']['percentage_arithmetic'],
                                 {'PERCENTAGE_BASE_INCOMPLETE_REVIEW':1})

    def test_unsupported_row_in_one_print_blocks_agreement(self):
        for index in (1,2):
            with self.subTest(index=index):
                prints=[BOQ,BLIND,PRICED]
                prints[index]=prints[index].replace('    0000000  materiały pomocnicze',
                    '    456      Unknown material    ha    1.0\n    0000000  materiały pomocnicze')
                r=compare(ATH,*prints)
                self.assertIn('UNCLASSIFIED_PRINT_LINES',r['positions'][0]['issues'])
                self.assertEqual(r['summary']['signature_agreement'],0)
                self.assertEqual(r['summary']['percentage_arithmetic'],
                                 {'PERCENTAGE_BASE_INCOMPLETE_REVIEW':1})

    def test_real_name_and_expression_continuations_remain_supported(self):
        anchor='    0000000  materiały pomocnicze'
        a=BLIND.replace(anchor,'    wrapped material name\n    1+1=\n'+anchor)
        b=PRICED.replace(anchor,'    wrapped material name\n    1+1=\n'+anchor)
        r=compare(ATH,BOQ,a,b)
        row=r['positions'][0]['blind']['rows'][1]
        self.assertEqual(row['name_parts'],['Example material','wrapped material name'])
        self.assertEqual(row['continuation'],['wrapped material name','1+1='])
        self.assertEqual(row['expression_status'],'DISPLAY_ROUNDING_RECONCILED')
        self.assertEqual(r['summary']['signature_agreement'],1)
        self.assertEqual(r['positions'][0]['issues'],[])

    def test_unconsumed_position_rejected_in_each_print(self):
        tail=' 2 KNR 9-99      Extra task    m\n d.1.2 0001-01\n    -- Materiały --\n    123      Extra material    kg    2.0000\n'
        for index,label in enumerate(('BOQ','BLIND','PRICED')):
            for separator in ('','\f'):
                with self.subTest(label=label,separator=separator):
                    prints=[BOQ,BLIND,PRICED]
                    prints[index]+=separator+tail
                    with self.assertRaisesRegex(ValueError,label+' position header without recognized total: 2'):
                        compare(ATH,*prints)

    def test_extra_header_before_recognized_total_rejected(self):
        header=' 2 KNR 9-99      Extra task    m\n d.1.2 0001-01\n'
        for index,label in enumerate(('BOQ','BLIND','PRICED')):
            with self.subTest(label=label):
                prints=[BOQ,BLIND,PRICED]
                prints[index]=prints[index].replace(' 1 KNR',header+' 1 KNR')
                with self.assertRaisesRegex(ValueError,label+' position header not unique or unmatched'):
                    compare(ATH,*prints)

    def test_two_complete_positions_remain_supported(self):
        ath=ATH+ATH[ATH.index(b'[POZYCJA]'):].replace(b'id=8',b'id=9').replace(b'nu=1',b'nu=2')
        second=lambda s: s.replace(' 1 KNR',' 2 KNR').replace('Razem pozycja 1','Razem pozycja 2')
        r=compare(ath,BOQ+'\f'+second(BOQ),BLIND+'\f'+second(BLIND),
                  PRICED+'\f'+second(PRICED.split('\n',1)[1]))
        self.assertEqual(r['summary']['positions'],2)
        self.assertEqual(r['summary']['signature_agreement'],2)
        self.assertEqual(r['summary']['quantity_agreement'],2)
        self.assertEqual(r['positions'][1]['blind']['page'],2)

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
