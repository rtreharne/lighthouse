from django import forms
from django.contrib import admin

from .models import CanvasToken, Platform


class PlatformForm(forms.ModelForm):
    api_client_secret = forms.CharField(
        required=False,
        widget=forms.PasswordInput(render_value=False),
        help_text="The API Developer Key's secret. Stored encrypted; leave blank to keep the current one.",
    )

    class Meta:
        model = Platform
        fields = "__all__"

    def save(self, commit=True):
        platform = super().save(commit=False)
        secret = self.cleaned_data.get("api_client_secret")
        if secret:
            platform.api_client_secret = secret
        if commit:
            platform.save()
        return platform


@admin.register(Platform)
class PlatformAdmin(admin.ModelAdmin):
    form = PlatformForm
    list_display = ("name", "issuer", "client_id", "canvas_url", "api_ready")
    readonly_fields = ("api_secret_set", "created_at")
    fieldsets = (
        ("LTI key", {"fields": ("name", "issuer", "client_id", "deployment_ids", "auth_login_url", "jwks_url", "access_token_url")}),
        ("Canvas API (OAuth2)", {"fields": ("canvas_url", "api_client_id", "api_client_secret", "api_secret_set")}),
        (None, {"fields": ("created_at",)}),
    )

    @admin.display(boolean=True, description="API ready")
    def api_ready(self, obj):
        return obj.api_ready

    @admin.display(boolean=True, description="Secret stored")
    def api_secret_set(self, obj):
        return bool(obj.api_client_secret_encrypted)


@admin.register(CanvasToken)
class CanvasTokenAdmin(admin.ModelAdmin):
    list_display = ("name", "canvas_user_id", "platform", "created_at", "last_used_at")
    list_filter = ("platform",)
    readonly_fields = ("platform", "canvas_user_id", "name", "created_at", "last_used_at")

    def has_add_permission(self, request):
        return False
