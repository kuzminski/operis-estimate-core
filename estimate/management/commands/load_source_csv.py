import csv
import hashlib
import io
import re
import unicodedata
from datetime import date
from decimal import Decimal
from pathlib import Path

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from estimate.domain import DomainError, parse_decimal
from estimate.models import PriceEntry, ReferenceEntry, SourceDataset

MAX_SOURCE_BYTES = 20 * 1024 * 1024
MAX_SOURCE_ROWS = 50_000


def header_key(value):
    text = unicodedata.normalize("NFKD", str(value or ""))
    text = "".join(character for character in text if not unicodedata.combining(character))
    return re.sub(r"[^a-z0-9]+", "_", text.casefold()).strip("_")


def read_rows(path):
    path = Path(path)
    if path.stat().st_size > MAX_SOURCE_BYTES:
        raise CommandError("CSV źródła przekracza limit 20 MiB.")
    raw = path.read_bytes()
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = raw.decode("cp1250")
        except UnicodeDecodeError as exc:
            raise CommandError("CSV źródła musi być w UTF-8 lub CP1250.") from exc
    sample = text[:8192]
    csv.field_size_limit(2_000)
    dialect = None
    for delimiter in (";", "\t", ","):
        reader = csv.reader(io.StringIO(sample, newline=""), delimiter=delimiter)
        headers = [header_key(value) for value in next(reader, [])]
        if "code" in headers and "unit" in headers:
            dialect = delimiter
            break
    if dialect is None:
        raise CommandError("Nagłówki CSV muszą zawierać `code` i `unit`.")
    reader = csv.DictReader(io.StringIO(text, newline=""), delimiter=dialect)
    if len(reader.fieldnames or []) > 100:
        raise CommandError("CSV źródła przekracza limit 100 kolumn.")
    normalized_fields = {}
    for name in reader.fieldnames or []:
        normalized = header_key(name)
        if not normalized or normalized in normalized_fields:
            raise CommandError("CSV źródła zawiera puste lub powielone nagłówki.")
        normalized_fields[normalized] = name
    required = {"code", "unit"}
    if not required.issubset(normalized_fields):
        raise CommandError("CSV źródła nie zawiera wymaganych nagłówków.")
    rows = []
    for row in reader:
        if None in row or any(value is None for value in row.values()):
            raise CommandError(f"Wiersz {reader.line_num} ma inną liczbę kolumn niż nagłówek.")
        if not any(str(value or "").strip() for value in row.values()):
            continue
        if len(rows) >= MAX_SOURCE_ROWS:
            raise CommandError("CSV źródła przekracza limit 50 000 wierszy.")
        rows.append({key: str(row.get(original) or "").strip() for key, original in normalized_fields.items()})
    if not rows:
        raise CommandError("CSV źródła nie zawiera rekordów.")
    return raw, rows


def required(row, key):
    value = row.get(key, "").strip()
    if not value:
        raise CommandError(f"Rekord źródła nie zawiera pola `{key}`.")
    return value


def bounded(row, key, limit, required_field=False):
    value = required(row, key) if required_field else row.get(key, "").strip()
    if len(value) > limit:
        raise CommandError(f"Pole `{key}` przekracza limit {limit} znaków.")
    return value


def optional_date(value, field):
    if not value:
        return None
    try:
        return date.fromisoformat(value)
    except ValueError as exc:
        raise CommandError(f"Nieprawidłowa data w polu `{field}`: {value}") from exc


class Command(BaseCommand):
    help = "Ładuje wersjonowane źródło podstaw lub cen z jawnie dozwolonego CSV."

    def add_arguments(self, parser):
        parser.add_argument("--kind", choices=("references", "prices"), required=True)
        parser.add_argument("--file", required=True)
        parser.add_argument("--username", required=True)
        parser.add_argument("--name", required=True)
        parser.add_argument("--dataset-version", required=True)
        parser.add_argument("--source-name", required=True)
        parser.add_argument("--source-locator", default="")
        parser.add_argument("--license-basis", required=True)
        parser.add_argument("--permitted-use", required=True)
        parser.add_argument("--allow-matching", action="store_true")
        parser.add_argument("--allow-price-assignment", action="store_true")
        parser.add_argument("--allow-export", action="store_true")

    def handle(self, *args, **options):
        kind = options["kind"]
        limits = {
            "name": 200,
            "dataset_version": 100,
            "source_name": 200,
            "source_locator": 500,
            "license_basis": 300,
            "permitted_use": 500,
        }
        for field, limit in limits.items():
            if not options[field].strip():
                if field in {"source_locator"}:
                    continue
                raise CommandError(f"Pole {field} nie może być puste.")
            if len(options[field]) > limit:
                raise CommandError(f"Pole {field} przekracza limit {limit} znaków.")
        if kind == "references" and options["allow_price_assignment"]:
            raise CommandError("Podstawy nie przyjmują flagi allow-price-assignment.")
        if kind == "prices" and options["allow_matching"]:
            raise CommandError("Ceny nie przyjmują flagi allow-matching.")
        user = get_user_model().objects.filter(username=options["username"], is_superuser=False).first()
        if not user:
            raise CommandError("Nie znaleziono konta operatora.")
        try:
            raw, rows = read_rows(options["file"])
            validated = self.validate_rows(kind, rows)
        except (OSError, DomainError, csv.Error) as exc:
            raise CommandError(f"Nie można wczytać lub zweryfikować CSV: {exc}") from exc

        digest = hashlib.sha256(raw).hexdigest()
        if SourceDataset.objects.filter(
            owner=user, kind=kind, name=options["name"], version=options["dataset_version"]
        ).exists():
            raise CommandError("Wersja źródła już istnieje. Zmień wersję zamiast nadpisywać dane.")

        with transaction.atomic():
            SourceDataset.objects.filter(
                owner=user,
                kind=kind,
                name=options["name"],
                is_active=True,
            ).update(is_active=False)
            dataset = SourceDataset.objects.create(
                owner=user,
                kind=kind,
                name=options["name"],
                version=options["dataset_version"],
                source_name=options["source_name"],
                source_locator=options["source_locator"],
                license_basis=options["license_basis"],
                permitted_use=options["permitted_use"],
                allows_matching=options["allow_matching"],
                allows_price_assignment=options["allow_price_assignment"],
                allows_export=options["allow_export"],
                is_active=True,
                file_sha256=digest,
            )
            model = ReferenceEntry if kind == "references" else PriceEntry
            model.objects.bulk_create([model(dataset=dataset, **row) for row in validated], batch_size=500)
        self.stdout.write(self.style.SUCCESS(f"Załadowano {len(validated)} rekordów. SHA-256: {digest}"))

    def validate_rows(self, kind, rows):
        result = []
        seen = set()
        for row_number, row in enumerate(rows, start=2):
            code = bounded(row, "code", 120, required_field=True)
            edition = bounded(row, "edition", 100)
            unit = bounded(row, "unit", 80, required_field=True)
            if kind == "references":
                description = bounded(row, "description", 1_000, required_field=True)
                key = (code.casefold(), edition.casefold())
                values = {
                    "code": code, "edition": edition, "unit": unit,
                    "description": description, "scope": bounded(row, "scope", 500),
                    "material": bounded(row, "material", 300), "dimensions": bounded(row, "dimensions", 300),
                    "technology": bounded(row, "technology", 300), "locator": bounded(row, "locator", 300),
                }
            else:
                evidence = bounded(row, "evidence_locator", 500, required_field=True)
                if required(row, "currency") != "PLN" or required(row, "convention") != "PLN_NET_FULL_WORK":
                    raise CommandError(f"Wiersz {row_number}: cena musi być PLN_NET_FULL_WORK.")
                try:
                    amount = parse_decimal(required(row, "amount"))
                except DomainError as exc:
                    raise CommandError(f"Wiersz {row_number}: nieprawidłowa cena.") from exc
                if not amount.is_finite() or amount < 0 or amount > Decimal("99999999999999.9999"):
                    raise CommandError(f"Wiersz {row_number}: cena poza obsługiwanym zakresem.")
                region = bounded(row, "region", 120)
                key = (code.casefold(), edition.casefold(), unit.casefold(), region.casefold())
                valid_from = optional_date(row.get("valid_from", ""), "valid_from")
                valid_until = optional_date(row.get("valid_until", ""), "valid_until")
                if valid_from and valid_until and valid_until < valid_from:
                    raise CommandError(f"Wiersz {row_number}: koniec okresu jest wcześniejszy niż początek.")
                values = {
                    "code": code, "edition": edition, "unit": unit,
                    "amount": amount, "currency": "PLN", "convention": "PLN_NET_FULL_WORK",
                    "region": region, "valid_from": valid_from,
                    "valid_until": valid_until, "evidence_locator": evidence[:500],
                }
            if key in seen:
                raise CommandError(f"Wiersz {row_number}: powielony kod w pliku.")
            seen.add(key)
            result.append(values)
        return result
