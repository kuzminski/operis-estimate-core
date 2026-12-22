import unittest
from estimate.engineering_semantics import compare,queries
class EngineeringSemanticTests(unittest.TestCase):
    def test_function_and_technology(self):
        self.assertIn("WORK_FUNCTION",compare("Montaż zaworu zwrotnego DN50","Zawór przelotowy DN50")["semantic_conflicts"])
        self.assertFalse(compare("Montaż zaworu zwrotnego DN50","Zawory zaporowe i zwrotne kołnierzowe")["semantic_conflicts"])
        self.assertIn("WORK_FUNCTION",compare("Montaż kolana PE","Montaż trójnika PE")["semantic_conflicts"])
        self.assertIn("JOINING_TECHNOLOGY",compare("Mufa elektrooporowa PE","Mufa zgrzewana doczołowo PE")["semantic_conflicts"])
        self.assertFalse(compare("Montaż kolana elektrooporowego PE","Połączenia elektrooporowe rur PE")["semantic_conflicts"])
    def test_actual_catalog_wording(self):
        self.assertIn("INSTALLATION_VS_REPLACEMENT",compare("Montaż zaworu zwrotnego DN50","Wymiana zaworu zwrotnego o śr. 50 mm")["semantic_conflicts"])
        self.assertIn("JOINING_TECHNOLOGY",compare("Montaż kolana elektrooporowego PE","Połączenie rur PE metodą zgrzewania czołowego")["semantic_conflicts"])
    def test_roles(self):
        self.assertTrue(compare("Zagęszczenie zasypki","Zagęszczanie gruntu")["role_confirmed"])
        self.assertIn("WORK_FUNCTION",compare("Zagęszczanie gruntu","Wykop mechaniczny")["semantic_conflicts"])
        self.assertIn("elektroopor* AND polaczen*",queries("Montaż kolana elektrooporowego PE"))
