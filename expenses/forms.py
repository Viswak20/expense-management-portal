"""Validation for expense submissions and info-request responses."""
from decimal import Decimal

from django import forms
from django.core.files.uploadedfile import UploadedFile
from django.core.validators import FileExtensionValidator
from django.utils import timezone

from .models import Expense

MAX_RECEIPT_SIZE = 5 * 1024 * 1024  # 5 MB


class ExpenseForm(forms.Form):
    amount = forms.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0.01"))
    category = forms.ChoiceField(choices=Expense.Category.choices)
    date = forms.DateField()
    description = forms.CharField(widget=forms.Textarea)
    receipt = forms.FileField(
        max_length=100, validators=[FileExtensionValidator(["pdf", "jpg", "jpeg", "png"])]
    )

    def clean_date(self):
        date = self.cleaned_data["date"]
        if date > timezone.localdate():
            raise forms.ValidationError("Expense date cannot be in the future.")
        return date

    def clean_receipt(self):
        receipt = self.cleaned_data["receipt"]
        # Only check size on a fresh upload (not the file already on record)
        if isinstance(receipt, UploadedFile) and receipt.size > MAX_RECEIPT_SIZE:
            raise forms.ValidationError("Receipt file must be 5 MB or smaller.")
        return receipt


class ExpenseResponseForm(ExpenseForm):
    """Employee answers a manager's information request, optionally editing the claim."""

    response = forms.CharField(max_length=1000)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["receipt"].required = False  # keep the receipt on record unless a new one is sent

    def clean_response(self):
        response = self.cleaned_data["response"].strip()
        if not response:
            raise forms.ValidationError("Please respond to your manager's question.")
        return response
