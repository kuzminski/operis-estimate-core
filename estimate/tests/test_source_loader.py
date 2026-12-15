import hashlib
from io import StringIO
import tempfile
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from estimate.models import PriceEntry, ReferenceEntry, SourceDataset


class SourceLoaderTests(TestCase):
    def setUp(self):
        self.user = get_user_model().objects.create_user(username="operator", password="test-password-long")

    def test_allowed_reference_file_is_hashed_and_versioned(self):
        content = "code;edition;description;unit\nKNR 2-02 0105;2024;Montaż rurociągu;m\n".encode("utf-8")
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "references.csv"
            path.write_bytes(content)
            call_command(
                "load_source_csv",
                kind="references",
                file=str(path),
                username="operator",
                name="Allowed test set",
                dataset_version="v1",
                source_name="test source",
                license_basis="test license",
                permitted_use="tests only",
                allow_matching=True,
                stdout=StringIO(),
            )

        dataset = SourceDataset.objects.get(owner=self.user, kind="references")
        entry = ReferenceEntry.objects.get(dataset=dataset)
        self.assertEqual(dataset.file_sha256, hashlib.sha256(content).hexdigest())
        self.assertTrue(dataset.allows_matching)
        self.assertEqual(entry.unit, "m")

    def test_unlicensed_reference_file_is_rejected(self):
        content = "code;edition;description;unit\nKNR 1;2024;Rura;m\n".encode("utf-8")
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "references.csv"
            path.write_bytes(content)
            with self.assertRaises(CommandError):
                call_command(
                    "load_source_csv",
                    kind="references",
                    file=str(path),
                    username="operator",
                    name="Disallowed test set",
                    dataset_version="v1",
                    source_name="test source",
                    license_basis=" ",
                    permitted_use="tests only",
                    allow_matching=True,
                )
        self.assertFalse(SourceDataset.objects.exists())

    def test_price_csv_import_preserves_comma_decimal_and_requires_evidence(self):
        content = (
            "code;edition;amount;unit;currency;convention;evidence_locator\n"
            "KNR 2-02 0105;2024;1,005;m;PLN;PLN_NET_FULL_WORK;page 4\n"
        ).encode("utf-8")
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "prices.csv"
            path.write_bytes(content)
            call_command(
                "load_source_csv",
                kind="prices",
                file=str(path),
                username="operator",
                name="Allowed test price",
                dataset_version="v1",
                source_name="test source",
                license_basis="test license",
                permitted_use="tests only",
                allow_price_assignment=True,
                allow_export=True,
                stdout=StringIO(),
            )

        entry = PriceEntry.objects.get()
        self.assertEqual(str(entry.amount), "1.0050")
        self.assertEqual(entry.evidence_locator, "page 4")
        self.assertTrue(entry.dataset.allows_export)

    def test_new_dataset_version_deactivates_the_previous_for_matching(self):
        with tempfile.TemporaryDirectory() as temporary:
            for version, description in (("v1", "Stara wersja"), ("v2", "Nowa wersja")):
                path = Path(temporary) / f"{version}.csv"
                path.write_text(
                    f"code;edition;description;unit\nKNR 2-02 0105;2024;{description};m\n",
                    encoding="utf-8",
                )
                call_command(
                    "load_source_csv",
                    kind="references",
                    file=str(path),
                    username="operator",
                    name="Reference versions",
                    dataset_version=version,
                    source_name="test source",
                    license_basis="test license",
                    permitted_use="tests only",
                    allow_matching=True,
                    stdout=StringIO(),
                )
        versions = list(SourceDataset.objects.filter(name="Reference versions").order_by("version"))
        self.assertEqual([dataset.is_active for dataset in versions], [False, True])

    def test_operator_command_enforces_two_account_limit(self):
        user_model = get_user_model()
        user_model.objects.create_user(username="operator2", password="test-password-long")
        with self.assertRaises(CommandError):
            call_command("create_operator", "operator3")
        self.assertEqual(user_model.objects.count(), 2)
