from decimal import Decimal

from django.contrib.auth import get_user_model
from django.test import TestCase

from estimate.domain import apply_correction, match_item, parse_decimal, price_summary
from estimate.models import PriceEntry, ReferenceEntry, SourceDataset


class EstimateDomainTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="operator", password="a-long-test-password")
        reference_set = SourceDataset.objects.create(
            owner=self.user,
            kind="references",
            name="Synthetic references",
            version="test-v1",
            source_name="test-only",
            license_basis="synthetic test data",
            permitted_use="tests only",
            allows_matching=True,
            allows_export=True,
            file_sha256="1" * 64,
        )
        price_set = SourceDataset.objects.create(
            owner=self.user,
            kind="prices",
            name="Synthetic prices",
            version="test-v1",
            source_name="test-only",
            license_basis="synthetic test data",
            permitted_use="tests only",
            allows_price_assignment=True,
            allows_export=True,
            file_sha256="2" * 64,
        )
        self.reference = ReferenceEntry.objects.create(
            dataset=reference_set,
            code="KNR 2-02 0105",
            edition="2024",
            description="Montaż rurociągu",
            unit="m",
            locator="test row 1",
        )
        self.price = PriceEntry.objects.create(
            dataset=price_set,
            code=self.reference.code,
            edition=self.reference.edition,
            amount=Decimal("120.0000"),
            unit="m",
            currency="PLN",
            convention=PriceEntry.Convention.NET_FULL_WORK,
            evidence_locator="test evidence 1",
        )

    def test_exact_allowed_match_and_price_have_source_lineage(self):
        item = {
            "id": "one",
            "locator": "row 2",
            "description": "Montaż rurociągu",
            "unit": "m",
            "quantity": "8.40",
            "basis_code": self.reference.code,
            "basis_edition": self.reference.edition,
        }

        matched = match_item(item, [self.reference], [self.price])

        self.assertEqual(matched["match_status"], "MATCHED")
        self.assertEqual(matched["line_total"], "1008.00")
        self.assertEqual(matched["reference"]["source_locator"], "test row 1")
        self.assertEqual(matched["price"]["evidence_locator"], "test evidence 1")
        self.assertEqual(price_summary([matched]), {"priced_count": 1, "item_count": 1, "total": "1008.00"})

    def test_different_unit_is_conflict_and_no_price(self):
        item = {
            "description": "Montaż rurociągu",
            "unit": "100 m",
            "quantity": "1",
            "basis_code": self.reference.code,
            "basis_edition": self.reference.edition,
        }

        matched = match_item(item, [self.reference], [self.price])

        self.assertEqual(matched["match_status"], "CONFLICT")
        self.assertIsNone(matched["price"])
        self.assertIsNone(price_summary([matched])["total"])

    def test_fuzzy_suggestion_requires_human_confirmation(self):
        item = {
            "description": "Montaż rurociągu z tworzywa",
            "unit": "m",
            "quantity": "5",
        }

        matched = match_item(item, [self.reference], [self.price])

        self.assertEqual(matched["match_status"], "REVIEW")
        self.assertEqual(matched["reference"], None)
        self.assertTrue(matched["suggestions"])
        self.assertIsNone(matched["line_total"])

    def test_no_price_is_missing_not_zero_and_documented_zero_is_valid(self):
        item = {
            "description": "Montaż rurociągu",
            "unit": "m",
            "quantity": "1",
            "basis_code": self.reference.code,
            "basis_edition": self.reference.edition,
        }
        without_price = match_item(item, [self.reference], [])
        self.assertIsNone(without_price["price"])
        self.assertIsNone(without_price["line_total"])

        self.price.amount = Decimal("0.0000")
        self.price.save(update_fields=("amount",))
        with_zero = match_item(item, [self.reference], [self.price])
        self.assertEqual(with_zero["line_total"], "0.00")
        self.assertEqual(with_zero["price"]["evidence_locator"], "test evidence 1")

    def test_rounding_is_half_up_and_correction_creates_new_math(self):
        self.price.amount = Decimal("1.0050")
        self.price.save(update_fields=("amount",))
        item = {
            "id": "one",
            "description": "Montaż rurociągu",
            "unit": "m",
            "quantity": "1",
            "basis_code": self.reference.code,
            "basis_edition": self.reference.edition,
        }
        matched = match_item(item, [self.reference], [self.price])
        self.assertEqual(matched["line_total"], "1.01")

        changed_quantity = apply_correction(matched, {"quantity": "2"}, [self.reference], [self.price])
        self.assertEqual(changed_quantity["line_total"], "2.01")
        changed_unit = apply_correction(changed_quantity, {"unit": "100 m"}, [self.reference], [self.price])
        self.assertIsNone(changed_unit["reference"])
        self.assertIsNone(changed_unit["price"])

    def test_description_change_requires_reconfirmation_of_existing_basis(self):
        item = match_item({
            "description": self.reference.description,
            "unit": self.reference.unit,
            "quantity": "2",
            "basis_code": self.reference.code,
            "basis_edition": self.reference.edition,
        }, [self.reference], [self.price])

        corrected = apply_correction(
            item,
            {"description": "Inna technologia rurociągu"},
            [self.reference],
            [self.price],
        )

        self.assertEqual(corrected["basis_code"], "")
        self.assertEqual(corrected["previous_basis_code"], self.reference.code)
        self.assertIsNone(corrected["reference"])
        self.assertIsNone(corrected["price"])
        self.assertEqual(corrected["match_status"], "REVIEW")

    def test_synthetic_reference_estimate_totals_2133_pln(self):
        rows = [
            ("KNR 2-02 0108", "m", "8.40", "120.00"),
            ("KNR 2-02 0106", "szt", "5", "85"),
            ("KNR 2-02 0107", "kpl", "1", "700"),
        ]
        matched_items = []
        for index, (code, unit, quantity, amount) in enumerate(rows, start=1):
            reference = ReferenceEntry.objects.create(
                dataset=self.reference.dataset,
                code=code,
                edition="2024",
                description=f"Test work {index}",
                unit=unit,
            )
            price = PriceEntry.objects.create(
                dataset=self.price.dataset,
                code=code,
                edition="2024",
                amount=Decimal(amount),
                unit=unit,
                currency="PLN",
                convention=PriceEntry.Convention.NET_FULL_WORK,
                evidence_locator=f"test evidence {index}",
            )
            matched_items.append(match_item({
                "description": reference.description,
                "unit": unit,
                "quantity": quantity,
                "basis_code": code,
                "basis_edition": "2024",
            }, [reference], [price]))

        self.assertEqual(price_summary(matched_items)["total"], "2133.00")

    def test_decimal_parser_preserves_localized_value_and_rejects_nonfinite(self):
        self.assertEqual(parse_decimal("1 234,50"), Decimal("1234.50"))
        self.assertEqual(parse_decimal("1.234,50"), Decimal("1234.50"))
        with self.assertRaises(ValueError):
            parse_decimal("NaN")
        with self.assertRaises(ValueError):
            parse_decimal("1e99999")
