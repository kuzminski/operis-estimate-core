import hashlib
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from django.conf import settings
from django.db import connection, transaction
from django.utils import timezone

from estimate.models import Estimate, EstimateRevision, PriceEntry, ReferenceEntry, SourceDataset
from estimate.parsers import MAX_UPLOAD_BYTES, ParseError

MAX_PARSE_SECONDS = 45
MAX_RESULT_BYTES = 32 * 1024 * 1024
ACTIVE_IMPORT_LOCK_KEY = 1_218_293_476
LOCAL_IMPORT_LOCK = threading.Lock()


class ImportBusyError(RuntimeError):
    pass


def safe_original_name(name):
    return str(name or "przedmiar").replace("\\", "/").rsplit("/", 1)[-1][:255]


def _process_environment(temp_dir):
    allowed = ("PATH", "SYSTEMROOT", "WINDIR", "LANG", "LC_ALL")
    environment = {key: os.environ[key] for key in allowed if key in os.environ}
    environment["PYTHONPATH"] = str(settings.BASE_DIR)
    environment["TMP"] = str(temp_dir)
    environment["TEMP"] = str(temp_dir)
    environment["TMPDIR"] = str(temp_dir)
    return environment


def parse_upload(uploaded_file, deadline=None):
    deadline = deadline or (time.monotonic() + MAX_PARSE_SECONDS)
    if uploaded_file.size > MAX_UPLOAD_BYTES:
        raise ParseError("Plik przekracza limit 20 MiB.")
    original_name = safe_original_name(uploaded_file.name)
    suffix = Path(original_name).suffix.lower()
    if suffix not in {".pdf", ".xlsx", ".csv"}:
        raise ParseError("Obsługiwane formaty wejściowe to PDF, XLSX i CSV.")

    with tempfile.TemporaryDirectory(prefix="operis-estimate-") as temp_name:
        temp_dir = Path(temp_name)
        input_path = temp_dir / f"{uuid.uuid4().hex}{suffix}"
        output_path = temp_dir / f"{uuid.uuid4().hex}.json"
        digest = hashlib.sha256()
        written = 0
        with input_path.open("xb") as output:
            for chunk in uploaded_file.chunks():
                written += len(chunk)
                if written > MAX_UPLOAD_BYTES:
                    raise ParseError("Plik przekracza limit 20 MiB.")
                digest.update(chunk)
                output.write(chunk)
        input_path.chmod(0o600)
        timeout = deadline - time.monotonic()
        if timeout <= 0:
            raise ParseError("Import przekroczył limit 45 sekund.")

        command = [
            sys.executable,
            "-m",
            "estimate.parse_worker",
            str(input_path),
            original_name,
            digest.hexdigest(),
            str(output_path),
        ]
        try:
            result = subprocess.run(
                command,
                cwd=settings.BASE_DIR,
                env=_process_environment(temp_dir),
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                timeout=timeout,
                check=False,
            )
        except subprocess.TimeoutExpired as exc:
            raise ParseError("Import przekroczył limit 45 sekund. Popraw plik i spróbuj ponownie.") from exc
        if result.returncode != 0 or not output_path.is_file():
            raise ParseError("Nie udało się bezpiecznie odczytać pliku. Sprawdź jego strukturę i spróbuj ponownie.")
        if output_path.stat().st_size > MAX_RESULT_BYTES:
            raise ParseError("Wynik odczytu przekracza limit rozmiaru.")
        try:
            parsed = json.loads(output_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ParseError("Proces odczytu zwrócił nieprawidłowy wynik.") from exc
        if parsed.get("error"):
            raise ParseError(parsed["error"])
        return original_name, digest.hexdigest(), parsed


@contextmanager
def processing_slot():
    if connection.vendor == "postgresql":
        with transaction.atomic():
            with connection.cursor() as cursor:
                cursor.execute("SELECT pg_try_advisory_xact_lock(%s)", [ACTIVE_IMPORT_LOCK_KEY])
                acquired = cursor.fetchone()[0]
            if not acquired:
                raise ImportBusyError("Trwa już inne obliczenie. Spróbuj ponownie za chwilę.")
            yield
        return

    if not LOCAL_IMPORT_LOCK.acquire(blocking=False):
        raise ImportBusyError("Trwa już inne obliczenie. Spróbuj ponownie za chwilę.")
    try:
        yield
    finally:
        LOCAL_IMPORT_LOCK.release()


def current_sources(user):
    references = ReferenceEntry.objects.filter(
        dataset__owner=user,
        dataset__kind="references",
        dataset__is_active=True,
        dataset__allows_matching=True,
    ).select_related("dataset")
    prices = PriceEntry.objects.filter(
        dataset__owner=user,
        dataset__kind="prices",
        dataset__is_active=True,
        dataset__allows_price_assignment=True,
    ).select_related("dataset")
    return references, prices


def create_estimate_from_upload(user, title, uploaded_file, idempotency_token):
    deadline = time.monotonic() + MAX_PARSE_SECONDS
    duplicate = EstimateRevision.objects.filter(
        created_by=user, idempotency_token=idempotency_token
    ).select_related("estimate").first()
    if duplicate:
        return duplicate.estimate

    with processing_slot():
        duplicate = EstimateRevision.objects.filter(
            created_by=user, idempotency_token=idempotency_token
        ).select_related("estimate").first()
        if duplicate:
            return duplicate.estimate

        original_name, digest, parsed = parse_upload(uploaded_file, deadline)
        references, prices = current_sources(user)
        from estimate.domain import match_item

        items = []
        for index, row in enumerate(parsed["items"]):
            if index % 100 == 0 and time.monotonic() >= deadline:
                raise ParseError("Import przekroczył limit 45 sekund.")
            if row.get("match_status") == "EXCEPTION":
                items.append(row)
            else:
                items.append(match_item(row, references, prices, timezone.localdate()))
        if time.monotonic() >= deadline:
            raise ParseError("Import przekroczył limit 45 sekund.")
        with transaction.atomic():
            estimate = Estimate.objects.create(owner=user, title=title[:200])
            revision = EstimateRevision.objects.create(
                estimate=estimate,
                number=1,
                created_by=user,
                original_filename=original_name,
                input_sha256=digest,
                items=items,
                coverage_issues=parsed.get("coverage_issues", []),
                idempotency_token=idempotency_token,
            )
            estimate.current_revision = revision
            estimate.save(update_fields=("current_revision", "updated_at"))
            return estimate


def create_correction_revision(user, estimate, expected_revision, item_id, changes, reason, price_entry_id=""):
    references, prices = current_sources(user)
    from estimate.domain import apply_correction

    with transaction.atomic():
        locked = Estimate.objects.select_for_update().get(pk=estimate.pk, owner=user)
        current = locked.current_revision
        if not current or current.number != expected_revision:
            raise ValueError("Kosztorys zmienił się od chwili otwarcia. Odśwież widok przed korektą.")
        items = [dict(item) for item in current.items]
        found = False
        for index, item in enumerate(items):
            if item.get("id") == item_id:
                items[index] = apply_correction(item, changes, references, prices, timezone.localdate())
                if price_entry_id:
                    _apply_price_choice(items[index], price_entry_id, user)
                found = True
                break
        if not found:
            raise ValueError("Nie znaleziono pozycji w bieżącej rewizji.")
        revision = EstimateRevision.objects.create(
            estimate=locked,
            number=current.number + 1,
            parent=current,
            created_by=user,
            reason=reason[:500],
            original_filename=current.original_filename,
            input_sha256=current.input_sha256,
            items=items,
            coverage_issues=current.coverage_issues,
        )
        locked.current_revision = revision
        locked.save(update_fields=("current_revision", "updated_at"))
        return revision


def _apply_price_choice(item, price_entry_id, user):
    if price_entry_id == "remove":
        item.pop("price", None)
        item.pop("line_total", None)
        item["match_status"] = "NO_PRICE"
        item["exception"] = "Cena została usunięta z bieżącej rewizji."
        return

    reference = item.get("reference") or {}
    if not reference:
        raise ValueError("Najpierw wybierz zgodną podstawę ze źródła.")
    try:
        entry = PriceEntry.objects.select_related("dataset").get(
            pk=int(price_entry_id),
            dataset__owner=user,
            dataset__kind=SourceDataset.Kind.PRICES,
            dataset__is_active=True,
            dataset__allows_price_assignment=True,
            currency="PLN",
            convention=PriceEntry.Convention.NET_FULL_WORK,
        )
    except (ValueError, KeyError, PriceEntry.DoesNotExist) as exc:
        raise ValueError("Wybrana cena nie należy do dozwolonego, zgodnego źródła.") from exc
    from estimate.domain import normalize_code, normalize_unit

    if (
        normalize_code(entry.code) != normalize_code(reference.get("code", ""))
        or normalize_code(entry.edition) != normalize_code(reference.get("edition", ""))
        or normalize_unit(entry.unit) != normalize_unit(reference.get("unit", ""))
    ):
        raise ValueError("Wybrana cena nie należy do dozwolonego, zgodnego źródła.")
    today = timezone.localdate()
    if (entry.valid_from and entry.valid_from > today) or (entry.valid_until and entry.valid_until < today):
        raise ValueError("Wybrana cena jest poza okresem obowiązywania.")
    if not entry.evidence_locator:
        raise ValueError("Cena bez lokalizatora dowodu nie może zostać zatwierdzona.")

    from estimate.domain import _price_payload, calculate_line_total

    item["price"] = _price_payload(entry)
    item["line_total"] = str(calculate_line_total(item["quantity"], entry.amount))
    item.pop("exception", None)
