import unittest,tempfile,copy
from pathlib import Path
from native_price_match import match
from native_full_pricing import template
from test_native_full_pricing import HEADER,MASTERS,pos
class NativePriceMatchTests(unittest.TestCase):
    def test_exact_identity_and_ambiguity(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"source.ath";p.write_bytes((HEADER+MASTERS+pos(1,31)).encode("cp1250"))
            m=template(p)["resources"]["5"]["identity"]
            e=dict(identity=m,price="12",currency="PLN",convention="PLN_NET_RESOURCE",region="TEST",
                   valid_from="2026-01-01",valid_until="2026-12-31",
                   evidence=dict(source="TEST",locator="TEST",license_basis="synthetic",permitted_use="test",approved=True))
            b,r=match(p,{"resources":[e]},"TEST","2026-12-22")
            self.assertEqual(r["counts"],{"MATCHED":1,"MISSING":1})
            self.assertEqual(b["resources"]["5"]["price"],"12")
            bad=copy.deepcopy(e);bad["identity"]["na"]="Other dimension"
            _,r=match(p,{"resources":[bad]},"TEST","2026-12-22")
            self.assertEqual(r["counts"],{"MISSING":2})
            _,r=match(p,{"resources":[e,e]},"TEST","2026-12-22")
            self.assertEqual(r["counts"],{"AMBIGUOUS":1,"MISSING":1})
            _,r=match(p,{"resources":[e]},"TEST","2027-01-01")
            self.assertEqual(r["counts"],{"MISSING":2})
