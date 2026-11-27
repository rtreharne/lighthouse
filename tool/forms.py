from django import forms


class ApiKeyForm(forms.Form):
    client_id = forms.RegexField(
        regex=r"^\d{1,30}$",
        label="Client ID",
        error_messages={"invalid": "The client ID is the number shown in the key's Details column."},
    )
    secret = forms.CharField(
        label="Secret",
        required=False,
        strip=True,
        widget=forms.PasswordInput(render_value=False, attrs={"autocomplete": "off"}),
    )

    def clean(self):
        data = super().clean()
        # A new client ID always needs its own secret.
        if data.get("client_id") and data["client_id"] != self.initial.get("client_id") and not data.get("secret"):
            self.add_error("secret", "Enter the key's secret (Show Key in Canvas).")
        return data
