import sqlite3
import tempfile
import unittest
from pathlib import Path
from ingest_pdf_hints import observations, load_hints, rank_hints


class PdfHintTests(unittest.TestCase):
    def test_split_basis_and_modification(self):
        data = '  1 KNR 9-99     Montaż przewodu    m\n d.1 9999-01     opis\n     analogia\n  RAZEM 5\f'
        self.assertEqual(list(observations(data)), [(1,1,'KNR','9-99','9999-01','m','Montaż przewodu','PDF_MODIFICATION_HINT')])

    def test_road_layout(self):
        data = '  1.1. KNR AT-03      Roboty próbne     m2\n    7 9999-01\n'
        self.assertEqual(list(observations(data))[0][2:6], ('KNR','AT-03','9999-01','m2'))

    def test_no_guessing(self):
        self.assertEqual(list(observations('  1 KNR 999/1/1    Roboty     m\n')), [])
        self.assertEqual(list(observations('  1 KNR 9-99    Roboty     m\n d.1 9999\n')), [])

    def test_rank_separate_nonselectable(self):
        with tempfile.TemporaryDirectory() as d:
            path = Path(d)/'test.sqlite'
            db = sqlite3.connect(path)
            self.assertEqual(load_hints(path), [])
            db.execute('CREATE TABLE pdf_hints(kind,catalog,position,unit,description_excerpt,status,sha256,page,line)')
            db.executemany('INSERT INTO pdf_hints VALUES (?,?,?,?,?,?,?,?,?)', [
                ('KNR','9-99','9999-01','m','montaż przewodu','PDF_OBSERVED','a',2,1),
                ('KNR','9-99','9999-01','m','montaż','PDF_MODIFICATION_HINT','b',3,2),
                ('KNR','9-99','9999-02','kg','montaż przewodu','PDF_OBSERVED','c',1,1)])
            db.commit(); db.close()
            rows = rank_hints(load_hints(path), {'montaż','przewodu'}, 'm', '', lambda q,w:len(q&w)/len(q|w), lambda s:set(s.split()), str.lower, str.lower)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]['code'], 'KNR 9-99 9999-01')
            self.assertEqual(rows[0]['locator'], 'a:p2:l1')
            self.assertNotIn('id', rows[0])


if __name__ == '__main__':
    unittest.main()
