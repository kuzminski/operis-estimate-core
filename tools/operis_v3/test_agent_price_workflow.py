import unittest
from agent_price_workflow import validate_profile, packet_from_report, compile_policy, digest


def profile():
    return dict(period_suffix="126",folder="1kw2026",valuation_date="2026-03-01",region="TEST",
                convention="PLN_NET_RESOURCE_WITHOUT_KZ",labor_rate="50",
                policy=dict(kp="60",kz="5",z="10",base="RS"))


def evidence():
    return dict(source="SYNTHETIC",locator="test",license_basis="synthetic",permitted_use="test",approved=True)


def packet():
    source=dict(folder="1kw2026",period_suffix="126",region="TEST",archive_sha256="hash",
        matches=[
            dict(ref="r",identity=dict(ty="R\t0"),status="OWNER_RATE_OR_BRANCH_REQUIRED",candidates=[]),
            dict(ref="m",identity=dict(ty="M\t0"),status="EXACT_REVIEW",candidates=[dict(locator="c",table="CM")]),
            dict(ref="n",identity=dict(ty="M\t0"),status="CANDIDATES_REVIEW",candidates=[dict(locator="p",table="CP")]),
            dict(ref="x",identity=dict(ty="M\t0"),status="NO_MATCH",candidates=[]),
            dict(ref="percent",identity=dict(ty="M\t1"),status="PERCENT_DERIVED",candidates=[])])
    return packet_from_report(source,profile())


def authorization():
    return dict(archive_sha256="hash",convention="PLN_NET_RESOURCE_WITHOUT_KZ",
                source_evidence=evidence(),labor_evidence=evidence())


class PriceAgentTests(unittest.TestCase):
    def test_profile_rejects_stale_period_and_included_kz(self):
        for k,v in (("valuation_date","2026-12-01"),("folder","1kw2026a")):
            p=profile();p[k]=v
            with self.assertRaises(ValueError):validate_profile(p)

    def test_explicit_owner_rate_and_abstention(self):
        p=packet()
        choices=dict(packet_sha256=digest(p),choices={"m":dict(defer=True,reason="ambiguous identity")})
        policy=compile_policy(p,authorization(),choices)
        self.assertEqual(policy["choices"]["r"]["owner_price"],"50")
        self.assertTrue(policy["choices"]["m"]["defer"])
        self.assertNotIn("x",policy["choices"])
        self.assertNotIn("percent",policy["choices"])
        self.assertEqual(p["prices_approved"],0)

    def test_cp_confirmation_and_approval(self):
        p=packet();c=dict(packet_sha256=digest(p),choices={"n":dict(locator="p",evidence=evidence())})
        with self.assertRaises(ValueError):compile_policy(p,authorization(),c)
        c["choices"]["n"]["offer_unit_vat_kz_verified"]=True
        a=authorization();a["source_evidence"]["approved"]=False
        with self.assertRaises(ValueError):compile_policy(p,a,c)
        self.assertTrue(compile_policy(p,authorization(),c)["choices"]["n"]["offer_unit_vat_kz_verified"])
        c["packet_sha256"]="wrong"
        with self.assertRaises(ValueError):compile_policy(p,authorization(),c)
