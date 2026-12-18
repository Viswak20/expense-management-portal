from django import forms


class ManagerDecisionForm(forms.Form):
    DECISIONS = [("approve", "Approve"), ("request_info", "Request info"), ("reject", "Reject")]
    decision = forms.ChoiceField(choices=DECISIONS)
    comment = forms.CharField(required=False, max_length=1000)

    def clean(self):
        data = super().clean()
        decision = data.get("decision")
        if decision == "reject" and not data.get("comment", "").strip():
            self.add_error("comment", "Please give a reason for rejecting this expense.")
        if decision == "request_info" and not data.get("comment", "").strip():
            self.add_error("comment", "Please say what additional information you need.")
        return data
