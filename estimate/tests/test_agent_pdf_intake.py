import io
import sqlite3
import unittest
from pypdf import PdfReader, PdfWriter
from pypdf.generic import ArrayObject, DictionaryObject, NameObject, NullObject, NumberObject
from estimate.parsers import _active_pdf
from estimate.agent_draft import unit_for
from estimate.agent_catalog_rank import unit_keys


def reader(kind):
    w=PdfWriter()
    page=w.add_blank_page(width=200,height=200)
    if kind=='view':
        w._root_object[NameObject('/OpenAction')]=ArrayObject([page.indirect_reference,NameObject('/XYZ'),NullObject(),NullObject(),NullObject()])
    elif kind=='bad_view':
        w._root_object[NameObject('/OpenAction')]=ArrayObject([page.indirect_reference,NameObject('/XYZ'),NullObject(),NullObject()])
    elif kind=='action':
        w._root_object[NameObject('/OpenAction')]=DictionaryObject({NameObject('/S'):NameObject('/JavaScript')})
    elif kind=='view_and_aa':
        w._root_object[NameObject('/OpenAction')]=ArrayObject([page.indirect_reference,NameObject('/Fit')])
        page[NameObject('/AA')]=DictionaryObject()
    elif kind=='external':
        w._root_object[NameObject('/OpenAction')]=ArrayObject([NumberObject(0),NameObject('/Fit')])
    buf=io.BytesIO();w.write(buf);buf.seek(0)
    return PdfReader(buf)


class PdfIntakeTests(unittest.TestCase):
    def test_only_local_page_view_is_inert(self):
        self.assertFalse(_active_pdf(reader('view')))
        for kind in ('bad_view','action','view_and_aa','external'):
            with self.subTest(kind=kind):self.assertTrue(_active_pdf(reader(kind)))

    def test_200m_units_are_not_length_aliases(self):
        with sqlite3.connect(':memory:') as db:
            db.row_factory=sqlite3.Row
            db.execute('create table native_units(raw_unit text,unit_key text,unit_code text)')
            db.executemany('insert into native_units values(?,?,?)',[('próba','proba','172'),('odc.','odc.','101'),('m','m','040')])
            for printed,code in [('200m - 1 prób.','172'),('odc. 200m','101')]:
                mapped=unit_for(db,dict(unit=printed))
                self.assertEqual(mapped['unit_code'],code)
                self.assertEqual(mapped['source_display_unit'],printed)
                self.assertEqual(mapped['evidence'],'NATIVE_DICTIONARY_200M_COUNT_REVIEW')
                self.assertNotIn('m',unit_keys(printed))
            self.assertIsNone(unit_for(db,dict(unit='odc. 100m')))


if __name__=='__main__':unittest.main()
