from uuid import uuid4

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db import models
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.http import require_GET, require_POST

from estimate.domain import DomainError, normalize_code, normalize_unit, price_summary
from estimate.files import ExportError, export_filename, make_norma_candidate_csv, make_xlsx
from estimate.forms import CorrectionForm, EstimateUploadForm
from estimate.models import Estimate, EstimateRevision, PriceEntry, SourceDataset
from estimate.parsers import ParseError
from estimate.services import ImportBusyError, create_correction_revision, create_estimate_from_upload


def _download(content, filename, content_type):
    response = HttpResponse(content, content_type=content_type)
    response["Content-Disposition"] = f'attachment; filename="{filename}"'
    response["X-Content-Type-Options"] = "nosniff"
    return response


@login_required
@require_GET
def estimate_list(request):
    estimates = Estimate.objects.filter(owner=request.user).select_related("current_revision")
    return render(request, "estimate/list.html", {"estimates": estimates})


@login_required
def estimate_create(request):
    if request.method == "POST":
        form = EstimateUploadForm(request.POST, request.FILES)
        if form.is_valid():
            try:
                estimate = create_estimate_from_upload(
                    request.user,
                    form.cleaned_data["title"],
                    form.cleaned_data["source_file"],
                    form.cleaned_data["idempotency_token"],
                )
            except ImportBusyError as exc:
                form.add_error(None, str(exc))
            except ParseError as exc:
                form.add_error("source_file", str(exc))
            else:
                return redirect("estimate-detail", estimate_id=estimate.pk)
    else:
        form = EstimateUploadForm(initial={"idempotency_token": uuid4()})
    return render(request, "estimate/create.html", {"form": form})


def _revision_for_request(request, estimate):
    revision_number = request.GET.get("revision")
    if not revision_number:
        return estimate.current_revision
    try:
        revision_number = int(revision_number)
    except ValueError:
        return None
    return estimate.revisions.filter(number=revision_number).first()


def _price_options_for_items(user, items):
    wanted = {
        (
            normalize_code((item.get("reference") or {}).get("code", "")),
            normalize_code((item.get("reference") or {}).get("edition", "")),
            normalize_unit((item.get("reference") or {}).get("unit", item.get("unit", ""))),
        )
        for item in items
        if (item.get("reference") or {}).get("id")
    }
    if not wanted:
        return {}
    options = {key: [] for key in wanted}
    entries = PriceEntry.objects.filter(
        dataset__owner=user,
        dataset__kind="prices",
        dataset__is_active=True,
        dataset__allows_price_assignment=True,
        currency="PLN",
        convention=PriceEntry.Convention.NET_FULL_WORK,
    ).filter(
        models.Q(valid_from__isnull=True) | models.Q(valid_from__lte=timezone.localdate()),
        models.Q(valid_until__isnull=True) | models.Q(valid_until__gte=timezone.localdate()),
    ).select_related("dataset").order_by("dataset__name", "amount")
    for price in entries:
        key = (normalize_code(price.code), normalize_code(price.edition), normalize_unit(price.unit))
        if key in options:
            options[key].append(price)
    return options


@login_required
@require_GET
def estimate_detail(request, estimate_id):
    estimate = get_object_or_404(
        Estimate.objects.filter(owner=request.user).prefetch_related("revisions"), pk=estimate_id
    )
    revision = _revision_for_request(request, estimate)
    if not revision:
        return redirect("estimate-list")
    is_current = revision.pk == estimate.current_revision_id
    price_options = _price_options_for_items(request.user, revision.items)
    rows = []
    for item in revision.items:
        display_item = dict(item)
        display_item.setdefault("previous_basis_code", "")
        display_item.setdefault("previous_basis_edition", "")
        reference = item.get("reference") or {}
        key = (
            normalize_code(reference.get("code", "")),
            normalize_code(reference.get("edition", "")),
            normalize_unit(reference.get("unit", item.get("unit", ""))),
        )
        rows.append({"item": display_item, "price_options": price_options.get(key, [])})
    return render(request, "estimate/detail.html", {
        "estimate": estimate,
        "revision": revision,
        "rows": rows,
        "is_current": is_current,
        "revisions": estimate.revisions.all(),
        "summary": price_summary(revision.items),
        "has_reference_sources": SourceDataset.objects.filter(
            owner=request.user, kind=SourceDataset.Kind.REFERENCES, is_active=True, allows_matching=True
        ).exists(),
    })


@login_required
@require_POST
def estimate_correct(request, estimate_id):
    estimate = get_object_or_404(Estimate.objects.filter(owner=request.user), pk=estimate_id)
    form = CorrectionForm(request.POST)
    if not form.is_valid():
        messages.error(request, "Nieprawidłowe dane korekty.")
        return redirect("estimate-detail", estimate_id=estimate_id)

    current = estimate.current_revision
    if not current or form.cleaned_data["expected_revision"] != current.number:
        messages.error(request, "Kosztorys zmienił się. Odśwież widok przed korektą.")
        return redirect("estimate-detail", estimate_id=estimate_id)
    original = next((item for item in current.items if item.get("id") == form.cleaned_data["item_id"]), None)
    if not original:
        messages.error(request, "Nie znaleziono pozycji.")
        return redirect("estimate-detail", estimate_id=estimate_id)

    changes = {}
    for field in ("description", "quantity", "unit", "basis_code", "basis_edition"):
        value = form.cleaned_data[field].strip()
        if value != str(original.get(field) or ""):
            changes[field] = value
    if not form.cleaned_data["reason"].strip():
        messages.error(request, "Podaj powód korekty.")
        return redirect("estimate-detail", estimate_id=estimate_id)

    try:
        revision = create_correction_revision(
            request.user,
            estimate,
            form.cleaned_data["expected_revision"],
            form.cleaned_data["item_id"],
            changes,
            form.cleaned_data["reason"],
            price_entry_id=form.cleaned_data["price_entry_id"],
        )
    except (ValueError, DomainError) as exc:
        messages.error(request, str(exc))
        return redirect("estimate-detail", estimate_id=estimate_id)
    return redirect("estimate-detail", estimate_id=estimate_id)


@login_required
@require_GET
def export_control_xlsx(request, estimate_id):
    estimate = get_object_or_404(
        Estimate.objects.filter(owner=request.user).select_related("current_revision"), pk=estimate_id
    )
    if not estimate.current_revision:
        return redirect("estimate-list")
    content = make_xlsx(estimate.current_revision)
    filename = export_filename(estimate.current_revision, "xlsx")
    return _download(
        content,
        filename,
        "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    )


@login_required
@require_GET
def export_norma_candidate(request, estimate_id):
    estimate = get_object_or_404(
        Estimate.objects.filter(owner=request.user).select_related("current_revision"), pk=estimate_id
    )
    if not estimate.current_revision:
        return redirect("estimate-list")
    try:
        content, partial, excluded = make_norma_candidate_csv(estimate.current_revision)
    except ExportError as exc:
        messages.error(request, str(exc))
        return redirect("estimate-detail", estimate_id=estimate_id)
    filename = export_filename(estimate.current_revision, "csv", partial=partial)
    if partial:
        detail = f" Plik pomija {len(excluded)} pozycji bez kompletnych pól." if excluded else ""
        messages.warning(request, f"CSV jest niepełnym, nieweryfikowanym plikiem próbnym.{detail}")
    response = _download(content, filename, "text/csv; charset=utf-8")
    response["X-Content-Type-Options"] = "nosniff"
    return response
