import uuid

from django.conf import settings
from django.db import models


class SourceDataset(models.Model):
    class Kind(models.TextChoices):
        REFERENCES = "references", "Podstawy"
        PRICES = "prices", "Ceny"

    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE)
    kind = models.CharField(max_length=16, choices=Kind.choices)
    name = models.CharField(max_length=200)
    version = models.CharField(max_length=100)
    source_name = models.CharField(max_length=200)
    source_locator = models.CharField(max_length=500, blank=True)
    license_basis = models.CharField(max_length=300)
    permitted_use = models.CharField(max_length=500)
    allows_matching = models.BooleanField(default=False)
    allows_price_assignment = models.BooleanField(default=False)
    allows_export = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    file_sha256 = models.CharField(max_length=64)
    imported_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("owner", "kind", "name", "version"), name="unique_source_dataset_version"),
        ]
        ordering = ("name", "version")

    def __str__(self):
        return f"{self.name} {self.version}"


class ReferenceEntry(models.Model):
    dataset = models.ForeignKey(SourceDataset, on_delete=models.CASCADE, related_name="references")
    code = models.CharField(max_length=120)
    edition = models.CharField(max_length=100, blank=True)
    description = models.CharField(max_length=1000)
    unit = models.CharField(max_length=80)
    scope = models.CharField(max_length=500, blank=True)
    material = models.CharField(max_length=300, blank=True)
    dimensions = models.CharField(max_length=300, blank=True)
    technology = models.CharField(max_length=300, blank=True)
    locator = models.CharField(max_length=300, blank=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("dataset", "code", "edition"), name="unique_reference_in_dataset"),
        ]
        indexes = [models.Index(fields=("code", "edition"))]


class PriceEntry(models.Model):
    class Convention(models.TextChoices):
        NET_FULL_WORK = "PLN_NET_FULL_WORK", "PLN netto, pełna cena roboty"

    dataset = models.ForeignKey(SourceDataset, on_delete=models.CASCADE, related_name="prices")
    code = models.CharField(max_length=120)
    edition = models.CharField(max_length=100, blank=True)
    amount = models.DecimalField(max_digits=18, decimal_places=4)
    unit = models.CharField(max_length=80)
    currency = models.CharField(max_length=3)
    convention = models.CharField(max_length=24, choices=Convention.choices)
    region = models.CharField(max_length=120, blank=True)
    valid_from = models.DateField(null=True, blank=True)
    valid_until = models.DateField(null=True, blank=True)
    evidence_locator = models.CharField(max_length=500)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("dataset", "code", "edition", "unit", "region"), name="unique_price_in_dataset"),
        ]
        indexes = [models.Index(fields=("code", "edition", "unit"))]


class Estimate(models.Model):
    owner = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="estimates")
    title = models.CharField(max_length=200)
    current_revision = models.ForeignKey(
        "EstimateRevision", null=True, blank=True, on_delete=models.SET_NULL, related_name="current_for"
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-updated_at", "title")


class EstimateRevision(models.Model):
    estimate = models.ForeignKey(Estimate, on_delete=models.CASCADE, related_name="revisions")
    number = models.PositiveIntegerField()
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT)
    reason = models.CharField(max_length=500, blank=True)
    original_filename = models.CharField(max_length=255, blank=True)
    input_sha256 = models.CharField(max_length=64, blank=True)
    items = models.JSONField(default=list)
    coverage_issues = models.JSONField(default=list)
    idempotency_token = models.UUIDField(default=uuid.uuid4)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [
            models.UniqueConstraint(fields=("estimate", "number"), name="unique_estimate_revision_number"),
            models.UniqueConstraint(fields=("created_by", "idempotency_token"), name="unique_user_import_token"),
        ]
        ordering = ("-number",)
