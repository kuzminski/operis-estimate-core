from uuid import uuid4

from django.contrib.auth import get_user_model
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase
from django.urls import reverse

from estimate.domain import match_item
from estimate.models import Estimate, EstimateRevision, PriceEntry, ReferenceEntry, SourceDataset


class EstimateWebTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="operator1", password="test-password-long")
        self.other = get_user_model().objects.create_user(username="operator2", password="test-password-long")
        self.estimate = Estimate.objects.create(owner=self.user, title="Moje pozycje")
        self.revision = EstimateRevision.objects.create(
            estimate=self.estimate,
            number=1,
            created_by=self.user,
            original_filename="source.csv",
            input_sha256="d" * 64,
            items=[{
                "id": "one",
                "locator": "wiersz 2",
                "description": "Rurociąg",
                "unit": "m",
                "quantity": "2",
                "basis_code": "",
                "basis_edition": "",
                "match_status": "REVIEW",
                "exception": "Brak zgodnej podstawy.",
            }],
        )
        self.estimate.current_revision = self.revision
        self.estimate.save(update_fields=("current_revision",))

    def test_login_is_required_for_estimates_and_downloads(self):
        detail = self.client.get(reverse("estimate-detail", args=(self.estimate.pk,)))
        export = self.client.get(reverse("export-control-xlsx", args=(self.estimate.pk,)))
        self.assertEqual(detail.status_code, 302)
        self.assertEqual(export.status_code, 302)

    def test_other_user_cannot_open_estimate_by_changing_url(self):
        self.client.login(username="operator2", password="test-password-long")
        detail = self.client.get(reverse("estimate-detail", args=(self.estimate.pk,)))
        export = self.client.get(reverse("export-control-xlsx", args=(self.estimate.pk,)))
        self.assertEqual(detail.status_code, 404)
        self.assertEqual(export.status_code, 404)

    def test_owner_can_reopen_saved_revision_after_login(self):
        self.client.login(username="operator1", password="test-password-long")
        response = self.client.get(reverse("estimate-detail", args=(self.estimate.pk,)))
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, "Rurociąg")
        self.assertContains(response, "wiersz 2")

    def test_owner_correction_creates_immutable_revision(self):
        self.client.login(username="operator1", password="test-password-long")
        response = self.client.post(reverse("estimate-correct", args=(self.estimate.pk,)), {
            "item_id": "one",
            "expected_revision": "1",
            "description": "Rurociąg po korekcie",
            "quantity": "3",
            "unit": "m",
            "basis_code": "",
            "basis_edition": "",
            "reason": "Potwierdzono ilość",
            "price_entry_id": "",
        })
        self.assertEqual(response.status_code, 302)
        self.estimate.refresh_from_db()
        self.assertEqual(self.estimate.current_revision.number, 2)
        self.assertEqual(self.estimate.current_revision.parent_id, self.revision.pk)
        self.assertEqual(self.estimate.current_revision.items[0]["quantity"], "3")
        self.assertEqual(self.estimate.current_revision.reason, "Potwierdzono ilość")
        self.assertEqual(self.revision.items[0]["quantity"], "2")

    def test_correction_accepts_price_only_from_owned_evidenced_source(self):
        reference_set = SourceDataset.objects.create(
            owner=self.user, kind="references", name="Test refs", version="v1", source_name="test",
            license_basis="test only", permitted_use="tests", allows_matching=True, file_sha256="e" * 64,
        )
        price_set = SourceDataset.objects.create(
            owner=self.user, kind="prices", name="Test prices", version="v1", source_name="test",
            license_basis="test only", permitted_use="tests", allows_price_assignment=True, file_sha256="f" * 64,
        )
        ReferenceEntry.objects.create(
            dataset=reference_set, code="KNR 2-02 0105", edition="2024", description="Rurociąg", unit="m"
        )
        north_price = PriceEntry.objects.create(
            dataset=price_set, code="knr 2-02   0105", edition="2024", amount="120.0000", unit="M",
            currency="PLN", convention=PriceEntry.Convention.NET_FULL_WORK, region="North",
            evidence_locator="test evidence north",
        )
        PriceEntry.objects.create(
            dataset=price_set, code="knr 2-02   0105", edition="2024", amount="121.0000", unit="M",
            currency="PLN", convention=PriceEntry.Convention.NET_FULL_WORK, region="South",
            evidence_locator="test evidence south",
        )
        self.revision.items = [match_item({
            "id": "one", "locator": "wiersz 2", "description": "Rurociąg", "unit": "m",
            "quantity": "2", "basis_code": "KNR 2-02 0105", "basis_edition": "2024",
        }, [ReferenceEntry.objects.get(dataset=reference_set)], list(PriceEntry.objects.filter(dataset=price_set)))]
        self.revision.save(update_fields=("items",))
        self.client.login(username="operator1", password="test-password-long")
        detail = self.client.get(reverse("estimate-detail", args=(self.estimate.pk,)))
        self.assertContains(detail, str(north_price.pk))
        self.assertContains(detail, "test evidence north")
        self.assertContains(detail, "test evidence south")

        response = self.client.post(reverse("estimate-correct", args=(self.estimate.pk,)), {
            "item_id": "one",
            "expected_revision": "1",
            "description": "Rurociąg",
            "quantity": "2",
            "unit": "m",
            "basis_code": "KNR 2-02 0105",
            "basis_edition": "2024",
            "reason": "Dobór z dozwolonego źródła",
            "price_entry_id": str(north_price.pk),
        })

        self.assertEqual(response.status_code, 302)
        self.estimate.refresh_from_db()
        item = self.estimate.current_revision.items[0]
        self.assertEqual(item["price"]["evidence_locator"], "test evidence north")
        self.assertEqual(item["line_total"], "240.00")

    def test_csrf_is_required_for_corrections(self):
        csrf_client = Client(enforce_csrf_checks=True)
        csrf_client.login(username="operator1", password="test-password-long")
        response = csrf_client.post(reverse("estimate-correct", args=(self.estimate.pk,)), {})
        self.assertEqual(response.status_code, 403)

    def test_login_posts_are_rate_limited(self):
        cache.clear()
        for _ in range(5):
            response = self.client.post(reverse("login"), {"username": "missing", "password": "wrong"})
            self.assertEqual(response.status_code, 200)
        response = self.client.post(reverse("login"), {"username": "missing", "password": "wrong"})
        self.assertEqual(response.status_code, 429)
        cache.clear()

    def test_upload_creates_revision_and_retry_returns_same_estimate(self):
        self.client.login(username="operator1", password="test-password-long")
        token = uuid4()
        content = "Opis;Jednostka;Ilość\nRura;m;2,5\n".encode("utf-8")
        first = self.client.post(reverse("estimate-create"), {
            "title": "Nowy kosztorys",
            "idempotency_token": str(token),
            "source_file": SimpleUploadedFile("bill.csv", content, content_type="text/csv"),
        })
        self.assertEqual(first.status_code, 302)
        created = Estimate.objects.get(title="Nowy kosztorys", owner=self.user)
        second = self.client.post(reverse("estimate-create"), {
            "title": "Ponowienie",
            "idempotency_token": str(token),
            "source_file": SimpleUploadedFile("bill.csv", content, content_type="text/csv"),
        })
        self.assertEqual(second.status_code, 302)
        self.assertEqual(Estimate.objects.filter(owner=self.user, current_revision__isnull=False).count(), 2)
        self.assertEqual(EstimateRevision.objects.filter(estimate=created).count(), 1)
