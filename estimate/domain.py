from datetime import date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, localcontext

from rapidfuzz import fuzz, process

CENT = Decimal("0.01")


class DomainError(ValueError):
    pass


def parse_decimal(value):
    if isinstance(value, bool) or value is None:
        raise DomainError("Brak poprawnej liczby.")
    text = str(value).strip().replace("\u00a0", "").replace("\u202f", "")
    text = "".join(text.split()).replace("−", "-")
    if not text:
        raise DomainError("Brak poprawnej liczby.")

    if "," in text and "." in text:
        decimal_separator = "," if text.rfind(",") > text.rfind(".") else "."
        group_separator = "." if decimal_separator == "," else ","
        parts = text.split(decimal_separator)
        if len(parts) != 2 or not parts[1].isdigit():
            raise DomainError(f"Nieprawidłowa liczba: {value}")
        integer = parts[0]
        groups = integer.lstrip("+-").split(group_separator)
        if len(groups) > 1 and (not groups[0].isdigit() or any(len(group) != 3 or not group.isdigit() for group in groups[1:])):
            raise DomainError(f"Nieprawidłowa liczba: {value}")
        text = integer.replace(group_separator, "") + "." + parts[1]
    elif "," in text:
        if text.count(",") != 1:
            raise DomainError(f"Nieprawidłowa liczba: {value}")
        text = text.replace(",", ".")

    try:
        number = Decimal(text)
    except InvalidOperation as exc:
        raise DomainError(f"Nieprawidłowa liczba: {value}") from exc
    if not number.is_finite():
        raise DomainError(f"Nieprawidłowa liczba: {value}")
    if len(number.as_tuple().digits) > 38 or number.as_tuple().exponent < -18 or number.adjusted() > 18:
        raise DomainError("Liczba przekracza zakres obliczeń.")
    return number


def normalize_code(value):
    return " ".join(str(value or "").upper().split())


def normalize_unit(value):
    return " ".join(str(value or "").casefold().split())


def _permitted(reference):
    dataset = reference.dataset
    return dataset.allows_matching


def _reference_payload(reference):
    return {
        "id": reference.pk,
        "code": reference.code,
        "edition": reference.edition,
        "description": reference.description,
        "unit": reference.unit,
        "scope": reference.scope,
        "material": reference.material,
        "dimensions": reference.dimensions,
        "technology": reference.technology,
        "dataset": reference.dataset.name,
        "dataset_version": reference.dataset.version,
        "source_name": reference.dataset.source_name,
        "source_locator": reference.locator or reference.dataset.source_locator,
        "license_basis": reference.dataset.license_basis,
        "permitted_use": reference.dataset.permitted_use,
        "allows_export": reference.dataset.allows_export,
    }


def _price_payload(price):
    return {
        "id": price.pk,
        "amount": str(price.amount),
        "unit": price.unit,
        "currency": price.currency,
        "convention": price.convention,
        "region": price.region,
        "valid_from": price.valid_from.isoformat() if price.valid_from else "",
        "valid_until": price.valid_until.isoformat() if price.valid_until else "",
        "dataset": price.dataset.name,
        "dataset_version": price.dataset.version,
        "source_name": price.dataset.source_name,
        "evidence_locator": price.evidence_locator,
        "license_basis": price.dataset.license_basis,
        "permitted_use": price.dataset.permitted_use,
        "allows_export": price.dataset.allows_export,
    }


def calculate_line_total(quantity, unit_price):
    with localcontext() as context:
        context.prec = 60
        amount = parse_decimal(quantity) * parse_decimal(unit_price)
        return amount.quantize(CENT, rounding=ROUND_HALF_UP)


def _choose_price(reference, prices, on_date=None):
    on_date = on_date or date.today()
    matching = []
    for price in prices:
        if not price.dataset.allows_price_assignment:
            continue
        if normalize_code(price.code) != normalize_code(reference.code):
            continue
        if normalize_code(price.edition) != normalize_code(reference.edition):
            continue
        if normalize_unit(price.unit) != normalize_unit(reference.unit):
            continue
        if price.currency != "PLN" or price.convention != "PLN_NET_FULL_WORK":
            continue
        if price.valid_from and price.valid_from > on_date:
            continue
        if price.valid_until and price.valid_until < on_date:
            continue
        matching.append(price)
    if len(matching) == 1:
        return matching[0]
    return None


def match_item(item, references, prices, on_date=None):
    row = dict(item)
    supplied_code = normalize_code(row.get("basis_code"))
    supplied_edition = normalize_code(row.get("basis_edition"))
    unit = normalize_unit(row.get("unit"))
    permitted = [reference for reference in references if _permitted(reference)]
    same_code = [reference for reference in permitted if normalize_code(reference.code) == supplied_code] if supplied_code else []
    candidates = same_code
    if supplied_edition:
        candidates = [reference for reference in candidates if normalize_code(reference.edition) == supplied_edition]

    exact = [reference for reference in candidates if normalize_unit(reference.unit) == unit]
    row.update({"reference": None, "suggestions": [], "price": None, "line_total": None, "match_status": "REVIEW"})

    if supplied_code and supplied_edition and same_code and not candidates:
        row["match_status"] = "CONFLICT"
        row["exception"] = "Wydanie podstawy nie występuje w dozwolonym źródle."
        return row
    if supplied_code and same_code and not exact:
        row["match_status"] = "CONFLICT"
        row["exception"] = "Kod podstawy występuje w źródle, ale jednostka lub wydanie nie pasuje."
        return row

    selected = exact[0] if len(exact) == 1 else None
    if selected:
        row["reference"] = _reference_payload(selected)
        row["match_status"] = "MATCHED"
        row.pop("exception", None)
        price = _choose_price(selected, prices, on_date)
        if price:
            row["price"] = _price_payload(price)
            row["line_total"] = str(calculate_line_total(row.get("quantity"), price.amount))
        else:
            row["exception"] = "Brak jednej porównywalnej ceny z dozwolonego źródła."
        return row

    if supplied_code and candidates:
        row["match_status"] = "REVIEW"
        row["exception"] = "Kod podstawy ma więcej niż jeden zgodny wariant. Wybierz wydanie ręcznie."
        row["suggestions"] = [_reference_payload(reference) for reference in candidates[:3]]
        return row

    description = str(row.get("description") or "").strip()
    eligible = [reference for reference in permitted if normalize_unit(reference.unit) == unit]
    if description and eligible:
        choices = {reference.pk: reference.description for reference in eligible}
        best = process.extract(description, choices, scorer=fuzz.WRatio, limit=3)
        by_id = {reference.pk: reference for reference in eligible}
        row["suggestions"] = [
            {**_reference_payload(by_id[entry_id]), "score": score}
            for _, score, entry_id in best if score >= 35
        ]
    row["exception"] = "Wybór podstawy wymaga potwierdzenia." if row["suggestions"] else "Brak zgodnej podstawy w dozwolonym źródle."
    return row


def price_summary(items):
    priced = [item for item in items if item.get("line_total") is not None]
    with localcontext() as context:
        context.prec = 60
        total = sum((Decimal(item["line_total"]) for item in priced), Decimal("0"))
        total_text = str(total.quantize(CENT, rounding=ROUND_HALF_UP)) if priced else None
    return {
        "priced_count": len(priced),
        "item_count": len(items),
        "total": total_text,
    }


def apply_correction(item, changes, references, prices, on_date=None):
    updated = dict(item)
    description_changed = "description" in changes and changes["description"] != item.get("description", "")
    basis_explicitly_changed = any(
        field in changes and normalize_code(changes[field]) != normalize_code(item.get(field, ""))
        for field in ("basis_code", "basis_edition")
    )
    for field in ("description", "quantity", "unit", "basis_code", "basis_edition"):
        if field in changes:
            updated[field] = changes[field]
    if "quantity" in changes:
        updated["quantity"] = str(parse_decimal(updated["quantity"]))
    if any(field in changes for field in ("description", "unit", "basis_code", "basis_edition")):
        if description_changed and not basis_explicitly_changed and updated.get("basis_code"):
            updated["previous_basis_code"] = updated["basis_code"]
            updated["previous_basis_edition"] = updated.get("basis_edition", "")
            updated["basis_code"] = ""
            updated["basis_edition"] = ""
        for field in ("reference", "price", "line_total", "suggestions"):
            updated.pop(field, None)
        updated = match_item(updated, references, prices, on_date)
    elif updated.get("reference") and updated.get("price"):
        updated["line_total"] = str(calculate_line_total(updated["quantity"], updated["price"]["amount"]))
    return updated
