from django import forms

from expenses.models import Expense


class ReportFilterForm(forms.Form):
    date_from = forms.DateField(required=False)
    date_to = forms.DateField(required=False)
    status = forms.ChoiceField(required=False, choices=[("", "All statuses")] + Expense.Status.choices)
    category = forms.ChoiceField(required=False, choices=[("", "All categories")] + Expense.Category.choices)
    employee = forms.TypedChoiceField(required=False, coerce=int, choices=[])

    def __init__(self, *args, employees, **kwargs):
        """employees: [{"id", "name"}] the user may filter by; empty removes the employee filter."""
        super().__init__(*args, **kwargs)
        self.employees = employees
        if employees:
            self.fields["employee"].choices = [(e["id"], e["name"]) for e in employees]
        else:
            del self.fields["employee"]

    def clean(self):
        data = super().clean()
        if data.get("date_from") and data.get("date_to") and data["date_from"] > data["date_to"]:
            self.add_error("date_to", "End date must be after the start date.")
        return data

    def filters(self):
        """The filters that were filled in (none if the form is invalid)."""
        if not self.is_valid():
            return {}
        return {key: value for key, value in self.cleaned_data.items() if value}
