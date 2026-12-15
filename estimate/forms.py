from django import forms

from estimate.parsers import MAX_UPLOAD_BYTES


class EstimateUploadForm(forms.Form):
    title = forms.CharField(max_length=200, label="Nazwa kosztorysu")
    source_file = forms.FileField(label="Przedmiar PDF, XLSX lub CSV")
    idempotency_token = forms.UUIDField(widget=forms.HiddenInput)

    def clean_source_file(self):
        uploaded = self.cleaned_data["source_file"]
        if uploaded.size > MAX_UPLOAD_BYTES:
            raise forms.ValidationError("Plik przekracza limit 20 MiB.")
        suffix = uploaded.name.replace("\\", "/").rsplit("/", 1)[-1].lower().rsplit(".", 1)
        if len(suffix) != 2 or suffix[-1] not in {"pdf", "xlsx", "csv"}:
            raise forms.ValidationError("Obsługiwane formaty wejściowe to PDF, XLSX i CSV.")
        return uploaded


class CorrectionForm(forms.Form):
    item_id = forms.CharField(max_length=64, widget=forms.HiddenInput)
    expected_revision = forms.IntegerField(min_value=1, widget=forms.HiddenInput)
    description = forms.CharField(max_length=1000, label="Opis")
    quantity = forms.CharField(max_length=100, label="Ilość")
    unit = forms.CharField(max_length=80, label="Jednostka")
    basis_code = forms.CharField(max_length=120, required=False, label="Kod podstawy")
    basis_edition = forms.CharField(max_length=100, required=False, label="Wydanie")
    reason = forms.CharField(max_length=500, label="Powód korekty")
    price_entry_id = forms.CharField(max_length=20, required=False, widget=forms.HiddenInput)
