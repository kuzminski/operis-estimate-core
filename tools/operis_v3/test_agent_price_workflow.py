import unittest
from agent_price_workflow import validate_profile, packet_from_report, compile_policy, digest, propose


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


    def test_variant_proposal_is_not_authorization(self):
        p=packet()
        m=next(r for r in p["queue"] if r["ref"]=="m")
        m["status"]="CANDIDATES_REVIEW"
        m["candidates"]=[
            dict(locator="s1",table="CM",name="Rura PE PN10 SDR17",price="12",quality="SPECIFICATION_REVIEW"),
            dict(locator="s2",table="CM",name="Rura PE PN16 SDR11",price="20",quality="SPECIFICATION_REVIEW")]
        q=propose(p)
        self.assertEqual(next(r for r in q["rows"] if r["ref"]=="m")["state"],"AMBIGUOUS_VARIANT")
        q=propose(p,{"m":dict(all_of=["PN10","SDR17"],reason="explicit specification",technology_evidence="synthetic BOQ")})
        r=next(r for r in q["rows"] if r["ref"]=="m")
        self.assertEqual(r["proposal"]["locator"],"s1")
        self.assertTrue(r["proposal"]["requires_source_authorization"])
        self.assertEqual(q["prices_approved"],0)
        self.assertIsNone(next(r for r in q["rows"] if r["ref"]=="n")["proposal"])
        with self.assertRaises(ValueError):propose(p,{"percent":dict(all_of=["x"],reason="x",technology_evidence="x")})
