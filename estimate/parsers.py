import csv
import hashlib
import io
import posixpath
import re
import zipfile
from pathlib import PurePosixPath

from defusedxml.ElementTree import fromstring, iterparse
import pdfplumber
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter
from pypdf import PdfReader
from pypdf.generic import IndirectObject, NameObject, NumberObject, FloatObject, NullObject
import math

from estimate.domain import DomainError, parse_decimal

MAX_UPLOAD_BYTES = 20 * 1024 * 1024
MAX_PDF_PAGES = 100
MAX_ROWS = 50_000
MAX_COLUMNS = 100
MAX_TEXT_LENGTH = 2_000
MAX_XLSX_ENTRIES = 1_000
MAX_XLSX_UNCOMPRESSED = 64 * 1024 * 1024
MAX_XLSX_ENTRY = 16 * 1024 * 1024

ALIASES = {
    "description": {"opis", "opis robot", "nazwa", "roboty", "opis i wyliczenia"},
    "unit": {"jednostka", "j m", "jm", "j.m", "jedn", "miara"},
    "quantity": {"ilosc", "obmiar", "razem", "quantity", "qty"},
    "basis_code": {"podstawa", "kod podstawy", "kod pozycji", "katalog", "norma"},
    "basis_edition": {"wydanie", "edycja", "edition"},
    "position": {"lp", "nr", "pozycja", "numer"},
}


class ParseError(ValueError):
    pass


def _header_key(value):
    text = str(value or "").casefold().strip()
    text = text.replace("ł", "l").replace("ą", "a").replace("ę", "e").replace("ó", "o")
    text = text.replace("ś", "s").replace("ć", "c").replace("ń", "n").replace("ż", "z").replace("ź", "z")
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return " ".join(text.split())


def _header_map(headers):
    normalized = [_header_key(value) for value in headers]
    result = {}
    for field, aliases in ALIASES.items():
        for index, key in enumerate(normalized):
            if key in aliases:
                result[field] = index
                break
    return result


def _new_item(upload_hash, locator, values):
    limits = {"description": MAX_TEXT_LENGTH, "unit": 80, "quantity": 100, "basis_code": 120, "basis_edition": 100}
    for field, limit in limits.items():
        value = str(values.get(field) or "").strip()
        if len(value) > limit:
            raise ParseError(f"{locator}: pole {field} przekracza limit {limit} znaków.")
    item_id = hashlib.sha256(f"{upload_hash}:{locator}".encode("utf-8")).hexdigest()[:20]
    description = str(values.get("description") or "").strip()
    unit = str(values.get("unit") or "").strip()
    quantity = str(values.get("quantity") or "").strip()
    item = {
        "id": item_id,
        "locator": locator,
        "description": description,
        "unit": unit,
        "quantity": quantity,
        "basis_code": str(values.get("basis_code") or "").strip(),
        "basis_edition": str(values.get("basis_edition") or "").strip(),
        "match_status": "REVIEW",
    }
    issues = []
    if not description:
        issues.append("Brak opisu.")
    if not unit:
        issues.append("Brak jednostki.")
    try:
        item["quantity"] = str(parse_decimal(quantity))
    except DomainError:
        issues.append("Brak lub nieprawidłowy obmiar.")
    if issues:
        item["match_status"] = "EXCEPTION"
        item["exception"] = " ".join(issues)
    return item


def parse_csv(path, upload_hash):
    with open(path, "rb") as source:
        raw = source.read()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = raw.decode("cp1250")
        except UnicodeDecodeError as exc:
            raise ParseError("CSV musi być zapisany w UTF-8 lub CP1250.") from exc

    sample = text[:8192]
    csv.field_size_limit(MAX_TEXT_LENGTH)
    parsed = None
    delimiter = None
    for candidate in (";", "\t", ","):
        reader = csv.reader(io.StringIO(sample), delimiter=candidate)
        headers = next(reader, [])
        found = _header_map(headers)
        if {"description", "unit", "quantity"}.issubset(found):
            parsed = found
            delimiter = candidate
            break
    if parsed is None:
        raise ParseError("Nie rozpoznano nagłówków CSV. Wymagane są Opis, Jednostka i Ilość.")

    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=delimiter)
    if len(reader.fieldnames or []) > MAX_COLUMNS:
        raise ParseError(f"CSV przekracza limit {MAX_COLUMNS} kolumn.")
    header_lookup = {}
    for header in reader.fieldnames or []:
        key = _header_key(header)
        for field, aliases in ALIASES.items():
            if key in aliases:
                if field in header_lookup:
                    raise ParseError(f"CSV ma więcej niż jedną kolumnę dla pola {field}.")
                header_lookup[field] = header
                break
    items = []
    try:
        for record in reader:
            if len(items) >= MAX_ROWS:
                raise ParseError(f"Plik przekracza limit {MAX_ROWS} wierszy.")
            if None in record or any(value is None for value in record.values()):
                raise ParseError(f"Wiersz {reader.line_num} ma inną liczbę kolumn niż nagłówek.")
            if not any(str(value or "").strip() for value in record.values()):
                continue
            values = {field: record.get(header) for field, header in header_lookup.items()}
            items.append(_new_item(upload_hash, f"wiersz {reader.line_num}", values))
    except csv.Error as exc:
        raise ParseError("CSV ma nieprawidłową strukturę lub zbyt długie pole.") from exc
    if not items:
        raise ParseError("Plik nie zawiera pozycji do odczytu.")
    return {"items": items, "coverage_issues": []}


def _safe_xlsx(path):
    try:
        with zipfile.ZipFile(path) as archive:
            names = archive.namelist()
            if len(names) > MAX_XLSX_ENTRIES:
                raise ParseError("Arkusz zawiera zbyt wiele elementów ZIP.")
            seen = set()
            total = 0
            for name in names:
                member = PurePosixPath(name)
                key = name.casefold()
                if member.is_absolute() or ".." in member.parts or "\\" in name or key in seen:
                    raise ParseError("Arkusz zawiera niedozwoloną lub powtórzoną ścieżkę ZIP.")
                seen.add(key)
                info = archive.getinfo(name)
                total += info.file_size
                if info.file_size > MAX_XLSX_ENTRY or total > MAX_XLSX_UNCOMPRESSED:
                    raise ParseError("Arkusz przekracza limit rozpakowanego rozmiaru.")
                if key.startswith("xl/externallinks/") or key.endswith("vbaproject.bin"):
                    raise ParseError("Arkusz z makrami lub zewnętrznymi powiązaniami jest niedozwolony.")
                if key.endswith((".xml", ".rels")):
                    xml = archive.read(name)
                    normalized_xml = xml.upper()
                    if b"<!DOCTYPE" in normalized_xml or b"<!ENTITY" in normalized_xml:
                        raise ParseError("Arkusz zawiera deklarację DTD lub encję XML.")
                    if key.endswith(".rels") and re.search(rb"targetmode\s*=\s*['\"]external['\"]", normalized_xml):
                        raise ParseError("Arkusz zawiera zewnętrzne powiązanie.")
    except (OSError, zipfile.BadZipFile) as exc:
        raise ParseError("Plik XLSX ma nieprawidłową strukturę ZIP.") from exc


def _sheet_xml_paths(path):
    workbook_namespace = "http://schemas.openxmlformats.org/spreadsheetml/2006/main"
    relationship_namespace = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
    try:
        with zipfile.ZipFile(path) as archive:
            workbook_xml = fromstring(archive.read("xl/workbook.xml"))
            relationships_xml = fromstring(archive.read("xl/_rels/workbook.xml.rels"))
    except Exception as exc:
        raise ParseError("Skoroszyt ma nieprawidłową strukturę XML.") from exc
    targets = {
        relation.get("Id"): relation.get("Target")
        for relation in relationships_xml
        if relation.tag.rsplit("}", 1)[-1] == "Relationship"
    }
    paths = {}
    for sheet in workbook_xml.iter(f"{{{workbook_namespace}}}sheet"):
        name = sheet.get("name")
        relationship_id = sheet.get(f"{{{relationship_namespace}}}id")
        target = targets.get(relationship_id, "")
        if not name or not target or (target.startswith("/") and not target.startswith("/xl/")):
            raise ParseError("Skoroszyt ma nieprawidłową ścieżkę arkusza.")
        if target.startswith("/xl/"):
            sheet_path = target.lstrip("/")
        elif target.startswith("xl/"):
            sheet_path = target
        else:
            sheet_path = posixpath.normpath(posixpath.join("xl", target))
        if not sheet_path.startswith("xl/") or ".." in PurePosixPath(sheet_path).parts:
            raise ParseError("Skoroszyt wskazuje arkusz poza własną strukturą.")
        paths[name] = sheet_path
    return paths


def _numeric_column_values(path, sheet_path, column_index):
    column = get_column_letter(column_index + 1)
    values = {}
    try:
        with zipfile.ZipFile(path) as archive, archive.open(sheet_path) as source:
            for _, element in iterparse(source, events=("end",)):
                local_name = element.tag.rsplit("}", 1)[-1]
                if local_name == "row":
                    element.clear()
                    continue
                if local_name != "c":
                    continue
                coordinate = element.get("r", "")
                if not coordinate.startswith(column) or not coordinate[len(column):].isdigit():
                    element.clear()
                    continue
                if element.get("t") not in (None, "n"):
                    element.clear()
                    continue
                raw_value = next(
                    (child.text for child in element if child.tag.rsplit("}", 1)[-1] == "v"),
                    None,
                )
                if raw_value is not None:
                    values[coordinate] = raw_value
                element.clear()
    except Exception as exc:
        raise ParseError("Nie można bezpiecznie odczytać wartości liczbowych z XLSX.") from exc
    return values


def parse_xlsx(path, upload_hash):
    if path.lower().endswith(".xlsm"):
        raise ParseError("Pliki z makrami nie są obsługiwane.")
    _safe_xlsx(path)
    sheet_paths = _sheet_xml_paths(path)
    try:
        workbook = load_workbook(path, read_only=True, data_only=False, keep_links=False)
    except Exception as exc:
        raise ParseError("Nie można bezpiecznie odczytać skoroszytu.") from exc

    items = []
    coverage_issues = []
    counted_rows = 0
    try:
        for worksheet in workbook.worksheets:
            if worksheet.max_column and worksheet.max_column > MAX_COLUMNS:
                raise ParseError(f"Arkusz {worksheet.title} przekracza limit {MAX_COLUMNS} kolumn.")
            if worksheet.max_row and worksheet.max_row > MAX_ROWS + 10:
                raise ParseError(f"Arkusz {worksheet.title} przekracza limit {MAX_ROWS} wierszy.")
            header_row = None
            mapping = None
            for row_number, row in enumerate(worksheet.iter_rows(values_only=False), start=1):
                if row_number > 15:
                    break
                candidate = _header_map([cell.value for cell in row])
                if {"description", "unit", "quantity"}.issubset(candidate):
                    header_row = row_number
                    mapping = candidate
                    break
            if header_row is None:
                nonempty = any(any(cell.value is not None for cell in row) for row in worksheet.iter_rows(min_row=1, max_row=min(worksheet.max_row or 1, 5), values_only=False))
                if nonempty:
                    coverage_issues.append(f"Arkusz {worksheet.title}: nie znaleziono tabeli z wymaganymi nagłówkami.")
                continue

            raw_quantities = _numeric_column_values(path, sheet_paths[worksheet.title], mapping["quantity"])

            for row_number, row in enumerate(worksheet.iter_rows(min_row=header_row + 1, values_only=False), start=header_row + 1):
                counted_rows += 1
                if counted_rows > MAX_ROWS:
                    raise ParseError(f"Plik przekracza limit {MAX_ROWS} wierszy.")
                if not any(cell.value is not None and str(cell.value).strip() for cell in row):
                    continue
                selected = {field: row[index] if index < len(row) else None for field, index in mapping.items()}
                if any(cell.data_type == "f" for field, cell in selected.items() if field in {"description", "unit", "quantity", "basis_code", "basis_edition"}):
                    raise ParseError(f"Arkusz {worksheet.title}, wiersz {row_number}: formuła w polu pozycji jest niedozwolona.")
                values = {field: cell.value for field, cell in selected.items()}
                quantity_cell = selected["quantity"]
                if quantity_cell.data_type == "n" and quantity_cell.coordinate in raw_quantities:
                    values["quantity"] = raw_quantities[quantity_cell.coordinate]
                items.append(_new_item(upload_hash, f"arkusz {worksheet.title}, wiersz {row_number}", values))
    finally:
        workbook.close()

    if not items:
        raise ParseError("Nie znaleziono tabeli z pozycjami w skoroszycie.")
    return {"items": items, "coverage_issues": coverage_issues}


def _static_open_destination(value, reader):
    """Allow only an inert local page-view destination array, not an action."""
    if not isinstance(value, (list, tuple)) or len(value) < 2:
        return False
    page, mode = value[:2]
    arity = {"/XYZ": 3, "/Fit": 0, "/FitH": 1, "/FitV": 1,
             "/FitR": 4, "/FitB": 0, "/FitBH": 1, "/FitBV": 1}
    if not isinstance(page, IndirectObject) or not isinstance(mode, NameObject):
        return False
    if mode not in arity or len(value) != 2 + arity[mode]:
        return False
    if not any(p.indirect_reference == page for p in reader.pages):
        return False
    for v in value[2:]:
        if isinstance(v, NullObject):
            if mode == "/FitR":
                return False
        elif not isinstance(v, (NumberObject, FloatObject)) or not math.isfinite(float(v)):
            return False
    return True


def _active_pdf(reader):
    forbidden = {"/OpenAction", "/AA", "/AcroForm", "/JavaScript", "/JS", "/Launch", "/EmbeddedFiles"}
    visited = set()
    root = reader.trailer.get("/Root", {})
    catalog = root.get_object() if isinstance(root, IndirectObject) else root
    pending = [(root, 0)]
    while pending:
        value, depth = pending.pop()
        if depth > 30:
            return True
        if isinstance(value, IndirectObject):
            identity = (value.idnum, value.generation)
            if identity in visited:
                continue
            visited.add(identity)
            if len(visited) > 50_000:
                return True
            value = value.get_object()
        if isinstance(value, dict):
            blocked = forbidden.intersection(value.keys())
            if (value is catalog and "/OpenAction" in blocked
                    and _static_open_destination(value.get("/OpenAction"), reader)):
                blocked.remove("/OpenAction")
            if blocked:
                return True
            if str(value.get("/S", "")) in {"/JavaScript", "/Launch", "/SubmitForm", "/ImportData"}:
                return True
            pending.extend((child, depth + 1) for child in value.values())
        elif isinstance(value, (list, tuple)):
            pending.extend((child, depth + 1) for child in value)
    return False


def parse_pdf(path, upload_hash):
    try:
        reader = PdfReader(path, strict=True)
        if reader.is_encrypted:
            raise ParseError("Zaszyfrowany PDF nie jest obsługiwany.")
        if len(reader.pages) > MAX_PDF_PAGES:
            raise ParseError(f"PDF przekracza limit {MAX_PDF_PAGES} stron.")
        if _active_pdf(reader):
            raise ParseError("PDF zawiera formularz, skrypt lub akcję, której aplikacja nie przyjmuje.")
    except ParseError:
        raise
    except Exception as exc:
        raise ParseError("Nie można bezpiecznie odczytać PDF.") from exc

    items = []
    coverage_issues = []
    try:
        with pdfplumber.open(path) as pdf:
            for page_number, page in enumerate(pdf.pages, start=1):
                tables = page.extract_tables()
                found_table = False
                for table_number, table in enumerate(tables, start=1):
                    if not table:
                        continue
                    header_position = None
                    mapping = None
                    for row_index, row in enumerate(table[:15]):
                        candidate = _header_map(row)
                        if {"description", "unit", "quantity"}.issubset(candidate):
                            header_position, mapping = row_index, candidate
                            break
                    if mapping is None:
                        if any(str(value or "").strip() for row in table for value in row):
                            coverage_issues.append(
                                f"Strona {page_number}, tabela {table_number}: nie rozpoznano układu tabeli."
                            )
                        continue
                    found_table = True
                    current = None
                    for row_index, row in enumerate(table[header_position + 1:], start=header_position + 2):
                        values = {field: row[index] if index < len(row) else "" for field, index in mapping.items()}
                        description = str(values.get("description") or "").strip()
                        quantity = str(values.get("quantity") or "").strip()
                        unit = str(values.get("unit") or "").strip()
                        if description and quantity and unit:
                            item = _new_item(
                                upload_hash,
                                f"strona {page_number}, tabela {table_number}, wiersz {row_index}",
                                values,
                            )
                            items.append(item)
                            current = item
                        elif current and description and not quantity and not values.get("position"):
                            combined_description = current["description"] + " " + description
                            if len(combined_description) > MAX_TEXT_LENGTH:
                                raise ParseError(f"Strona {page_number}, wiersz {row_index}: opis przekracza limit.")
                            current["description"] = combined_description
                        elif any(str(value or "").strip() for value in values.values()):
                            coverage_issues.append(
                                f"Strona {page_number}, tabela {table_number}, wiersz {row_index}: niepełny lub nierozpoznany wiersz."
                            )
                    if len(items) > MAX_ROWS:
                        raise ParseError(f"PDF przekracza limit {MAX_ROWS} pozycji.")
                if not found_table:
                    text = page.extract_text() or ""
                    if text.strip():
                        coverage_issues.append(f"Strona {page_number}: nie rozpoznano tabeli przedmiaru.")
                    else:
                        coverage_issues.append(f"Strona {page_number}: brak warstwy tekstowej, wymagany poprawiony XLSX.")
    except ParseError:
        raise
    except Exception as exc:
        raise ParseError("Błąd odczytu tabel PDF.") from exc

    if not items:
        raise ParseError("Nie znaleziono rozpoznawalnych pozycji PDF. Użyj tabeli XLSX po kontroli.")
    return {"items": items, "coverage_issues": coverage_issues}


def parse_file(path, original_name, upload_hash):
    suffix = original_name.rsplit(".", 1)[-1].lower() if "." in original_name else ""
    if suffix == "csv":
        return parse_csv(path, upload_hash)
    if suffix == "xlsx":
        return parse_xlsx(path, upload_hash)
    if suffix == "pdf":
        return parse_pdf(path, upload_hash)
    raise ParseError("Obsługiwane formaty wejściowe to PDF, XLSX i CSV.")
