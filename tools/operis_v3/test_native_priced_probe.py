import tempfile,unittest
from pathlib import Path
from native_priced_probe import render
from operis_pricing import native_observations
from test_audit_catalog_handoff import HEADER,POS,MASTER,NATIVE,LINK

class NativePricedProbeTests(unittest.TestCase):
    def test_native_identity_and_norm_preserved(self):
        with tempfile.TemporaryDirectory() as tmp:
            source=Path(tmp)/"source.ath"; out=Path(tmp)/"probe.ath"
            source.write_bytes((HEADER+MASTER+POS+NATIVE+LINK).encode("cp1250"))
            orig=native_observations(source)
            scenario=dict(source_sha256=orig["source_sha256"],purpose="TECHNICAL_TRIAL_NOT_MARKET_PRICES",
                          position_ids=["1"],prices_by_native_ref={"1":"47"})
            data,report=render(source,scenario,"SYNTHETIC")
            out.write_bytes(data); saved=native_observations(out)
            self.assertEqual(report["direct_net"],"47.00")
            self.assertEqual(saved["positions"],orig["positions"])
            self.assertIn(b"pd5=TEST\tKATSRC_KATAL\tKNR 9-99 9999-01",data)
            self.assertIn(b"wk=47,00",data)
            self.assertNotIn(b"KATSRC_UNDEF",data)
            self.assertNotIn(b"[SUMA KONTROLNA]",data)
            self.assertFalse(report["markups_included"])
            bad=dict(scenario,prices_by_native_ref={"1":"47","2":"2"})
            with self.assertRaises(ValueError):render(source,bad,"SYNTHETIC")
            bad=dict(scenario,source_sha256="0"*64)
            with self.assertRaises(ValueError):render(source,bad,"SYNTHETIC")
            source.write_bytes(source.read_bytes().replace(b"np=0\t0\t0",b"np=1\t0\t21"))
            bad=dict(scenario,source_sha256=native_observations(source)["source_sha256"])
            with self.assertRaises(ValueError):render(source,bad,"SYNTHETIC")
