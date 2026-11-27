"""Canvas REST API through each staff member's own OAuth2 token (an API Developer Key with enforced scopes).

Lighthouse only ever reads. Every request must match one of SCOPES, which is also the exact list of
scopes to tick on the Developer Key. Tokens are stored encrypted; nothing Canvas returns is stored.
"""

import logging
import re
import secrets
from datetime import timedelta
from urllib.parse import urlencode

from django.db import transaction
from django.utils import timezone

from . import crypto, lti
from .models import CanvasToken

log = logging.getLogger(__name__)

SCOPES = [
    "url:GET|/api/v1/courses/:id",
    "url:GET|/api/v1/courses/:course_id/assignments",
    "url:GET|/api/v1/courses/:course_id/assignments/:id",
    "url:GET|/api/v1/courses/:course_id/assignments/:assignment_id/submissions",
    "url:GET|/api/v1/courses/:course_id/assignments/:assignment_id/submissions/:user_id",
    "url:GET|/api/v1/courses/:course_id/rubrics",
    "url:GET|/api/v1/courses/:course_id/rubrics/:id",
    "url:GET|/api/v1/courses/:course_id/users",
    "url:GET|/api/v1/courses/:course_id/group_categories",
    "url:GET|/api/v1/group_categories/:group_category_id/groups",
    "url:GET|/api/v1/groups/:group_id/users",
    "url:GET|/api/v1/accounts/:account_id/courses",
]

# The same list as patterns, so nothing outside it is ever requested.
ALLOWED = [
    re.compile("^" + re.sub(r":[a-z_]+", "[^/]+", scope.split("|", 1)[1]) + "$") for scope in SCOPES
]

REFRESH_MARGIN = timedelta(minutes=2)


class NeedsAuthorisation(Exception):
    """No usable token: the staff member must (re)authorise Lighthouse in Canvas."""


class NotConfigured(Exception):
    """The platform has no API Developer Key yet."""


class CanvasError(Exception):
    def __init__(self, message, status=0):
        super().__init__(message)
        self.status = status


# ---------------------------------------------------------------- OAuth2

def authorise_url(platform, redirect_uri, state):
    if not platform.api_ready:
        raise NotConfigured()
    query = {
        "client_id": platform.api_client_id,
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "state": state,
        "scope": " ".join(SCOPES),
    }
    return f"{platform.canvas_url}/login/oauth2/auth?{urlencode(query)}"


def new_state():
    return secrets.token_urlsafe(32)


def _token_request(platform, fields):
    body = urlencode({"client_id": platform.api_client_id, "client_secret": platform.api_client_secret, **fields}).encode()
    return lti.http_json(
        "POST", f"{platform.canvas_url}/login/oauth2/token", body,
        {"Content-Type": "application/x-www-form-urlencoded", "Accept": "application/json"},
    )


def exchange_code(platform, code, redirect_uri, expected_user_id):
    """Swap the authorisation code for tokens and save them, if they belong to the person who launched."""
    try:
        data = _token_request(platform, {"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri})
    except lti.ServiceError as exc:
        log.warning("OAuth code exchange failed: %s", exc)
        raise CanvasError("Canvas didn't accept the authorisation. Please try again.", exc.status)
    user = data.get("user") or {}
    if str(user.get("id", "")) != str(expected_user_id) or not data.get("refresh_token"):
        # Someone else signed in to Canvas in that tab. Throw the token away.
        _revoke_access_token(platform, data.get("access_token", ""))
        raise CanvasError(
            "You signed in to Canvas as a different person from the one who opened Lighthouse. "
            "Sign in to Canvas as yourself and try again."
        )
    token, _ = CanvasToken.objects.update_or_create(
        platform=platform, canvas_user_id=str(expected_user_id),
        defaults={
            "name": str(user.get("name") or "")[:255],
            "refresh_token_encrypted": crypto.encrypt(data["refresh_token"]),
            **_access_fields(data),
        },
    )
    return token


def _access_fields(data):
    expires_in = int(data.get("expires_in") or 3600)
    return {
        "access_token_encrypted": crypto.encrypt(data.get("access_token", "")),
        "access_expires_at": timezone.now() + timedelta(seconds=expires_in),
    }


def get_token(platform, user_id):
    return CanvasToken.objects.filter(platform=platform, canvas_user_id=str(user_id)).first()


def access_token(platform, user_id):
    """A current access token for this staff member, refreshing it when it's about to expire."""
    if not platform.api_ready:
        raise NotConfigured()
    dead = False
    with transaction.atomic():
        token = CanvasToken.objects.select_for_update().filter(platform=platform, canvas_user_id=str(user_id)).first()
        if not token:
            raise NeedsAuthorisation()
        if token.access_expires_at and token.access_expires_at - REFRESH_MARGIN > timezone.now():
            access = crypto.decrypt(token.access_token_encrypted)
        else:
            try:
                data = _token_request(platform, {
                    "grant_type": "refresh_token",
                    "refresh_token": crypto.decrypt(token.refresh_token_encrypted),
                })
            except lti.ServiceError as exc:
                if exc.status not in (400, 401):
                    raise CanvasError("Canvas couldn't be reached. Please try again shortly.", exc.status)
                dead = True  # revoked or expired grant
            except crypto.DecryptionError:
                dead = True
            if not dead:
                for field, value in _access_fields(data).items():
                    setattr(token, field, value)
                access = data.get("access_token", "")
        if dead:
            token.delete()  # committed with this block; raising inside it would roll the delete back
        else:
            token.last_used_at = timezone.now()
            token.save()
    if dead:
        raise NeedsAuthorisation()
    return access


def _revoke_access_token(platform, access):
    if not access:
        return
    try:
        lti.http_json("DELETE", f"{platform.canvas_url}/login/oauth2/token", headers={"Authorization": f"Bearer {access}"})
    except lti.ServiceError as exc:
        log.info("Token revoke failed (ignored): %s", exc)


def disconnect(platform, user_id):
    """Revoke the grant in Canvas (best effort) and forget the tokens."""
    try:
        access = access_token(platform, user_id)
    except (NeedsAuthorisation, NotConfigured, CanvasError):
        access = ""
    _revoke_access_token(platform, access)
    CanvasToken.objects.filter(platform=platform, canvas_user_id=str(user_id)).delete()


# ---------------------------------------------------------------- reading

def get(platform, user_id, path, params=None):
    """GET one allow-listed API path as this staff member. Paging comes in stage 3."""
    if not any(pattern.match(path) for pattern in ALLOWED):
        raise ValueError(f"Not an allowed Canvas path: {path}")
    access = access_token(platform, user_id)
    url = f"{platform.canvas_url}{path}" + (f"?{urlencode(params, doseq=True)}" if params else "")
    try:
        return lti.http_json("GET", url, headers={"Authorization": f"Bearer {access}", "Accept": "application/json"})
    except lti.ServiceError as exc:
        if exc.status == 401 and "scope" in str(exc).lower():
            # The Developer Key lacks a scope; re-authorising won't help.
            raise CanvasError("Lighthouse's API key in Canvas is missing a scope it needs. Ask your Canvas admin.", 403)
        if exc.status == 401:
            raise NeedsAuthorisation()
        if exc.status in (403, 404):
            raise CanvasError("Canvas doesn't let your account see this.", exc.status)
        raise CanvasError("Canvas couldn't be reached. Please try again shortly.", exc.status)
