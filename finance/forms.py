"""Validation for finance verification and payments."""
from decimal import Decimal

from django import forms
from django.utils import timezone

from .models import Reimbursement


class FinanceReviewForm(forms.Form):
    DECISIONS = [("verify", "Verify"), ("reject", "Reject")]
    decision = forms.ChoiceField(choices=DECISIONS)
    confirm_policy = forms.BooleanField(required=False)
    comment = forms.CharField(required=False, max_length=1000)

    def clean(self):
        data = super().clean()
        decision = data.get("decision")
        if decision == "verify" and not data.get("confirm_policy"):
            self.add_error("confirm_policy", "Confirm that you've checked policy compliance.")
        if decision == "reject" and not data.get("comment", "").strip():
            self.add_error("comment", "Please give the policy reason for rejecting.")
        return data


class PaymentForm(forms.Form):
    method = forms.ChoiceField(choices=Reimbursement.Method.choices)
    reference = forms.CharField(max_length=100)
    amount = forms.DecimalField(max_digits=10, decimal_places=2, min_value=Decimal("0.01"))
    paid_on = forms.DateField()
    notes = forms.CharField(required=False, widget=forms.Textarea)

    def __init__(self, *args, expense, **kwargs):
        self.expense = expense
        super().__init__(*args, **kwargs)

    def clean_amount(self):
        amount = self.cleaned_data["amount"]
        if amount > self.expense.amount:
            raise forms.ValidationError(f"Cannot pay more than the claimed ₹{self.expense.amount:,.2f}.")
        return amount

    def clean_paid_on(self):
        paid_on = self.cleaned_data["paid_on"]
        if paid_on > timezone.localdate():
            raise forms.ValidationError("Payment date cannot be in the future.")
        return paid_on

    def clean_reference(self):
        return self.cleaned_data["reference"].strip()
