from django.db import models

from . import crypto


class Platform(models.Model):
    """A Canvas LTI registration (one per issuer + client ID), plus its API Developer Key."""

    name = models.CharField(max_length=120, help_text="A label, e.g. 'Canvas: University of Liverpool'.")
    issuer = models.CharField(max_length=255, help_text="The platform's 'iss' value.")
    client_id = models.CharField(max_length=255, help_text="The LTI key's client ID.")
    deployment_ids = models.TextField(
        blank=True, help_text="Accepted deployment IDs, one per line. Leave blank to accept any."
    )
    auth_login_url = models.URLField(help_text="Platform OIDC authorisation endpoint.")
    jwks_url = models.URLField(help_text="Platform public keyset URL.")
    access_token_url = models.URLField(blank=True, help_text="Platform OAuth2 token endpoint (LTI services).")

    canvas_url = models.URLField(
        blank=True,
        help_text="This Canvas's own address, e.g. https://canvas.uniwebdev.co.uk. Filled in from the first launch.",
    )
    api_client_id = models.CharField(
        max_length=255, blank=True, help_text="The Canvas API Developer Key's client ID (for OAuth2)."
    )
    api_client_secret_encrypted = models.TextField(blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        unique_together = [("issuer", "client_id")]

    def __str__(self):
        return self.name

    def accepts_deployment(self, deployment_id):
        allowed = [line.strip() for line in self.deployment_ids.splitlines() if line.strip()]
        return not allowed or deployment_id in allowed

    @property
    def api_client_secret(self):
        return crypto.decrypt(self.api_client_secret_encrypted)

    @api_client_secret.setter
    def api_client_secret(self, value):
        self.api_client_secret_encrypted = crypto.encrypt(value.strip())

    @property
    def api_ready(self):
        return bool(self.canvas_url and self.api_client_id and self.api_client_secret_encrypted)


class CanvasToken(models.Model):
    """One staff member's OAuth2 grant on one Canvas. Tokens are encrypted; nothing else about them is kept."""

    platform = models.ForeignKey(Platform, on_delete=models.CASCADE, related_name="tokens")
    canvas_user_id = models.CharField(max_length=64)
    name = models.CharField(max_length=255, blank=True)
    refresh_token_encrypted = models.TextField(editable=False)
    access_token_encrypted = models.TextField(blank=True, editable=False)
    access_expires_at = models.DateTimeField(null=True, blank=True, editable=False)
    created_at = models.DateTimeField(auto_now_add=True)
    last_used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        unique_together = [("platform", "canvas_user_id")]

    def __str__(self):
        return f"{self.name or self.canvas_user_id} on {self.platform}"
