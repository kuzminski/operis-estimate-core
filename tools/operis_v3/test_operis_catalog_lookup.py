import sqlite3, unittest
from operis_catalog_lookup import search
class Lookup(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(":memory:")
        self.db.row_factory=sqlite3.Row
        self.db.executescript("""CREATE TABLE entries(id,code,code_key,edition,description,raw_unit,unit_key,unit_code,status);
            CREATE VIRTUAL TABLE search USING fts5(id UNINDEXED, description);""")
        for i,k in enumerate(("KNR","KNNR","KNP","TZKNBK","KNNR-W","E-0508")):
            code=k+" 1234-01"
            self.db.execute("INSERT INTO entries VALUES (?,?,?,?,?,?,?,?,?)",(str(i),code,code.casefold(),"SYNTHETIC","montaz rury","m","m","040","REVIEW"))
            self.db.execute("INSERT INTO search VALUES (?,?)",(str(i),"montaz rury"))
    def tearDown(self):self.db.close()
    def test_equal_families(self):
        rows,truncated=search(self.db,"montaż rury","m","",20)
        self.assertEqual(len(rows),6);self.assertFalse(truncated)
    def test_exact_unsupported_family(self):
        rows,truncated=search(self.db,"","m","KNP 1234-01",20)
        self.assertEqual(len(rows),1);self.assertTrue(rows[0]["code"].startswith("KNP"))
    def test_no_unit_conversion(self):
        self.assertEqual(search(self.db,"montaż rury","m3","",20)[0],[])
    def test_truncation(self):
        self.assertTrue(search(self.db,"montaż rury","m","",2)[1])
if __name__=="__main__":unittest.main()
