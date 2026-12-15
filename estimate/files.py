import csv
import io
import re

from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from estimate.domain import DomainError, parse_decimal, price_summary


class ExportError(ValueError):
    pass


def _safe_csv_text(value):
    text = str(value or "")
    if text.lstrip().startswith(("=", "+", "-", "@")):
        raise ExportError("Tekst pozycji zaczyna się od znaku formuły. Popraw go przed eksportem.")
    return text


def _number_cell(value):
    number = parse_decimal(value)
    text = format(number, "f")
    significant_digits = len(number.normalize().as_tuple().digits)
    decimal_places = max(0, -number.as_tuple().exponent)
    if significant_digits > 15 or decimal_places > 12:
        return text
    if number == number.to_integral_value():
        return int(number)
    return float(number)


def make_xlsx(revision):
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "Kontrola"
    headers = [
        "ID pozycji", "Lokalizator", "Opis", "Jednostka", "Ilość", "Podstawa",
        "Wydanie", "Cena PLN netto", "Wartość wiersza", "Status", "Wyjątek",
        "Źródło podstawy", "Wersja podstawy", "Lokalizator podstawy",
        "Źródło ceny", "Wersja ceny", "Region ceny", "Obowiązuje od", "Obowiązuje do", "Dowód ceny",
    ]
    sheet.append(headers)
    for cell in sheet[1]:
        cell.font = Font(bold=True, color="FFFFFF")
        cell.fill = PatternFill("solid", fgColor="17324D")

    for item in revision.items:
        reference = item.get("reference") or {}
        price = item.get("price") or {}
        reference_visible = reference.get("allows_export", False)
        price_visible = price.get("allows_export", False)
        values = [
            item.get("id", ""),
            item.get("locator", ""),
            item.get("description", ""),
            item.get("unit", ""),
            item.get("quantity", ""),
            reference.get("code", item.get("basis_code", "")) if reference_visible else "",
            reference.get("edition", item.get("basis_edition", "")) if reference_visible else "",
            price.get("amount", "") if price_visible else "",
            item.get("line_total", "") if price_visible else "",
            item.get("match_status", "REVIEW"),
            item.get("exception", ""),
            reference.get("source_name", "") if reference_visible else "",
            reference.get("dataset_version", "") if reference_visible else "",
            reference.get("source_locator", "") if reference_visible else "",
            price.get("source_name", "") if price_visible else "",
            price.get("dataset_version", "") if price_visible else "",
            price.get("region", "") if price_visible else "",
            price.get("valid_from", "") if price_visible else "",
            price.get("valid_until", "") if price_visible else "",
            price.get("evidence_locator", "") if price_visible else "",
        ]
        sheet.append(values)
        row = sheet.max_row
        for column in (1, 2, 3, 4, 6, 7, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19, 20):
            sheet.cell(row, column).data_type = "s"
        for column in (5, 8, 9):
            cell = sheet.cell(row, column)
            if cell.value not in (None, ""):
                try:
                    cell.value = _number_cell(cell.value)
                except DomainError:
                    cell.data_type = "s"

    for column, width in enumerate((22, 32, 54, 14, 16, 22, 16, 18, 18, 16, 56, 24, 16, 30, 24, 16, 20, 16, 16, 38), start=1):
        sheet.column_dimensions[chr(64 + column)].width = width
    sheet.freeze_panes = "A2"
    sheet.auto_filter.ref = sheet.dimensions

    metadata = workbook.create_sheet("Pochodzenie")
    metadata.append(("Pole", "Wartość"))
    exportable_items = [
        item for item in revision.items
        if (item.get("price") or {}).get("allows_export", False)
    ]
    summary = price_summary(exportable_items)
    metadata_rows = [
        ("Kosztorys", revision.estimate.title),
        ("Rewizja", revision.number),
        ("Plik źródłowy", revision.original_filename),
        ("SHA-256 pliku", revision.input_sha256),
        ("Utworzono", revision.created_at.isoformat()),
        ("Pozycje", len(revision.items)),
        ("Wycenione pozycje możliwe do eksportu", summary["priced_count"]),
        ("Suma cen PLN netto możliwych do eksportu", summary["total"]),
        ("Reguła liczb", "Wartości wymagające większej precyzji są zapisane jako tekst."),
    ]
    for row_values in metadata_rows:
        metadata.append(row_values)
    for issue in revision.coverage_issues:
        metadata.append(("Niepewne pokrycie", issue))
    for row in metadata.iter_rows(min_row=2):
        for cell in row:
            if isinstance(cell.value, str):
                cell.data_type = "s"
    for cell in metadata[1]:
        cell.font = Font(bold=True)
    metadata.column_dimensions["A"].width = 38
    metadata.column_dimensions["B"].width = 100

    output = io.BytesIO()
    workbook.save(output)
    return output.getvalue()


def make_norma_candidate_csv(revision):
    buffer = io.StringIO(newline="")
    writer = csv.writer(buffer, delimiter=";", lineterminator="\r\n")
    writer.writerow(("Lp", "Podstawa", "Opis", "JM", "Ilość"))
    excluded = []
    written = 0
    for position, item in enumerate(revision.items, start=1):
        description = str(item.get("description") or "").strip()
        unit = str(item.get("unit") or "").strip()
        quantity = str(item.get("quantity") or "").strip()
        if not description or not unit:
            excluded.append(item.get("locator", f"pozycja {position}"))
            continue
        try:
            quantity_value = parse_decimal(quantity)
        except DomainError:
            excluded.append(item.get("locator", f"pozycja {position}"))
            continue
        reference = item.get("reference") or {}
        code = reference.get("code", "") if reference.get("allows_export") else ""
        writer.writerow((
            position,
            _safe_csv_text(code),
            _safe_csv_text(description),
            _safe_csv_text(unit),
            format(quantity_value, "f"),
        ))
        written += 1
    if written == 0:
        raise ExportError("Brak kompletnych pozycji do pliku próbnego.")
    unresolved = any(item.get("match_status") in {"EXCEPTION", "CONFLICT", "REVIEW"} for item in revision.items)
    withheld_basis = any(
        item.get("reference") and not item["reference"].get("allows_export", False)
        for item in revision.items
    )
    partial = bool(revision.coverage_issues or excluded or unresolved or withheld_basis)
    return buffer.getvalue().encode("utf-8-sig"), partial, excluded


def export_filename(revision, extension, partial=False):
    if extension == "csv":
        prefix = "PROBA_INCOMPLETE_" if partial else "PROBA_"
    else:
        prefix = ""
    title = re.sub(r"[^A-Za-z0-9_-]+", "_", revision.estimate.title).strip("_")[:40] or "estimate"
    return f"{prefix}{title}_r{revision.number}.{extension}"
