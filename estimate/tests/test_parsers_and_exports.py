import csv
import io
import subprocess
import tempfile
import zipfile
from pathlib import Path
from unittest.mock import patch

from django.contrib.auth import get_user_model
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from openpyxl import Workbook, load_workbook
from pypdf import PdfWriter
from pypdf.generic import DictionaryObject, NameObject, TextStringObject

from estimate.files import ExportError, make_norma_candidate_csv, make_xlsx
from estimate.models import Estimate, EstimateRevision
from estimate.parsers import MAX_UPLOAD_BYTES, ParseError, parse_csv, parse_pdf, parse_xlsx
from estimate.services import parse_upload


class ParserAndExportTests(TestCase):
    def test_csv_recognizes_polish_headers_and_returns_locator(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "sample.csv"
            path.write_text("Opis;Jednostka;Ilość;Podstawa\nMontaż rury;m;8,40;KNR 2-02\n", encoding="utf-8-sig")
            parsed = parse_csv(str(path), "a" * 64)
        self.assertEqual(len(parsed["items"]), 1)
        self.assertEqual(parsed["items"][0]["quantity"], "8.40")
        self.assertEqual(parsed["items"][0]["locator"], "wiersz 2")

    def test_csv_extra_columns_are_rejected_without_silent_drop(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "sample.csv"
            path.write_text("Opis;Jednostka;Ilość\nRura;m;1;nieoczekiwane\n", encoding="utf-8")
            with self.assertRaises(ParseError):
                parse_csv(str(path), "a" * 64)

    def test_xlsx_formula_in_quantity_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "sample.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.append(["Opis", "Jednostka", "Ilość"])
            sheet.append(["Rura", "m", "=1+1"])
            workbook.save(path)
            with self.assertRaises(ParseError):
                parse_xlsx(str(path), "b" * 64)

    def test_xlsx_preserves_numeric_lexeme_from_workbook_xml(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "sample.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.append(["Opis", "Jednostka", "Ilość"])
            sheet.append(["Rura", "m", 8.4])
            workbook.save(path)
            with zipfile.ZipFile(path) as archive:
                members = {name: archive.read(name) for name in archive.namelist()}
            sheet_xml = members["xl/worksheets/sheet1.xml"]
            self.assertIn(b"<v>8.4</v>", sheet_xml)
            members["xl/worksheets/sheet1.xml"] = sheet_xml.replace(b"<v>8.4</v>", b"<v>8.4000000000000004</v>")
            with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
                for name, content in members.items():
                    archive.writestr(name, content)

            parsed = parse_xlsx(str(path), "b" * 64)

        self.assertEqual(parsed["items"][0]["quantity"], "8.4000000000000004")

    def test_pdf_with_javascript_open_action_is_rejected(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / "active.pdf"
            writer = PdfWriter()
            writer.add_blank_page(width=100, height=100)
            writer._root_object[NameObject("/OpenAction")] = DictionaryObject({
                NameObject("/S"): NameObject("/JavaScript"),
                NameObject("/JS"): TextStringObject("app.alert('test')"),
            })
            with path.open("wb") as output:
                writer.write(output)
            with self.assertRaisesRegex(ParseError, "skrypt lub akcję"):
                parse_pdf(str(path), "f" * 64)

    def test_upload_runs_parser_in_temporary_child_and_hashes_source(self):
        uploaded = SimpleUploadedFile(
            "sample.csv",
            "Opis;Jednostka;Ilość\nRura;m;2\n".encode("utf-8"),
            content_type="text/csv",
        )

        original, digest, parsed = parse_upload(uploaded)

        self.assertEqual(original, "sample.csv")
        self.assertEqual(len(digest), 64)
        self.assertEqual(parsed["items"][0]["quantity"], "2")

    def test_upload_size_limit_is_checked_before_reading(self):
        class OversizedUpload:
            size = MAX_UPLOAD_BYTES + 1
            name = "large.csv"

            def chunks(self):
                raise AssertionError("oversized upload must be rejected before reading")

        with self.assertRaises(ParseError):
            parse_upload(OversizedUpload())

    def test_parser_timeout_removes_temporary_input_and_result(self):
        uploaded = SimpleUploadedFile("sample.csv", b"Opis;Jednostka;Ilosc\nRura;m;2\n")
        paths = []

        def timeout(command, **kwargs):
            paths.extend((Path(command[3]), Path(command[6])))
            raise subprocess.TimeoutExpired(command, timeout=45)

        with patch("estimate.services.subprocess.run", side_effect=timeout):
            with self.assertRaises(ParseError):
                parse_upload(uploaded)
        self.assertTrue(paths)
        self.assertTrue(all(not path.exists() for path in paths))

    def test_norma_candidate_is_marked_as_unverified(self):
        user = get_user_model().objects.create_user(username="operator", password="test-password-long")
        estimate = Estimate.objects.create(owner=user, title="Próba")
        revision = EstimateRevision.objects.create(
            estimate=estimate,
            number=1,
            created_by=user,
            original_filename="sample.csv",
            input_sha256="c" * 64,
            items=[{
                "id": "one",
                "locator": "wiersz 2",
                "description": "Rurociąg",
                "unit": "m",
                "quantity": "2.5",
                "basis_code": "KNR 1-01",
                "match_status": "REVIEW",
            }],
        )

        content, partial, excluded = make_norma_candidate_csv(revision)
        rows = list(csv.reader(io.StringIO(content.decode("utf-8-sig")), delimiter=";"))

        self.assertTrue(partial)
        self.assertEqual(excluded, [])
        self.assertEqual(rows[1], ["1", "", "Rurociąg", "m", "2.5"])

    def test_xlsx_forces_user_text_to_string_cells(self):
        user = get_user_model().objects.create_user(username="operator", password="test-password-long")
        estimate = Estimate.objects.create(owner=user, title="Kontrola")
        revision = EstimateRevision.objects.create(
            estimate=estimate,
            number=1,
            created_by=user,
            items=[{"id": "one", "description": "=1+1", "unit": "m", "quantity": "2", "match_status": "REVIEW"}],
        )

        workbook = load_workbook(io.BytesIO(make_xlsx(revision)), data_only=False)

        self.assertEqual(workbook["Kontrola"]["C2"].value, "=1+1")
        self.assertEqual(workbook["Kontrola"]["C2"].data_type, "s")

    def test_norma_candidate_refuses_formula_like_user_text(self):
        user = get_user_model().objects.create_user(username="operator", password="test-password-long")
        estimate = Estimate.objects.create(owner=user, title="Kontrola")
        revision = EstimateRevision.objects.create(
            estimate=estimate,
            number=1,
            created_by=user,
            items=[{"id": "one", "description": "=1+1", "unit": "m", "quantity": "2", "match_status": "REVIEW"}],
        )

        with self.assertRaises(ExportError):
            make_norma_candidate_csv(revision)
