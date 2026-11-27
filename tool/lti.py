"""LTI 1.3 core: OIDC login, launch validation, roles and the tool's keys. Ported from Aletheia, slimmed."""

import base64
import hashlib
import json
import secrets
import time
import urllib.error
import urllib.request
from functools import lru_cache

import jwt
from django.conf import settings
from jwt.algorithms import RSAAlgorithm

from .models import Platform

CLAIM = "https://purl.imsglobal.org/spec/lti/claim/"
STAFF_ROLE_MARKERS = ("Instructor", "TeachingAssistant", "ContentDeveloper")
ADMIN_ROLE_SUFFIXES = (
    "institution/person#Administrator",
    "system/person#Administrator",
    "system/person#SysAdmin",
)
HTTP_TIMEOUT = 20
# Python's default "Python-urllib/x.y" is refused by some firewalls (e.g. Cloudflare's
# Browser Integrity Check, error 1010), so name ourselves.
USER_AGENT = "Lighthouse-LTI/1.0"
MAX_PENDING_LOGINS = 20


class LaunchError(Exception):
    pass


class ServiceError(Exception):
    """A call from Lighthouse to the LMS failed. `status` is the HTTP status (0 if none)."""

    def __init__(self, message, status=0):
        super().__init__(message)
        self.status = status


def http_json(method, url, data=None, headers=None, with_headers=False):
    """Make a request and return the decoded JSON body (or {} if empty).

    With `with_headers`, return (body, response headers), e.g. to follow Link paging.
    """
    request = urllib.request.Request(url, data=data, method=method, headers={"User-Agent": USER_AGENT, **(headers or {})})
    try:
        with urllib.request.urlopen(request, timeout=HTTP_TIMEOUT) as response:
            body = response.read()
            response_headers = response.headers
    except urllib.error.HTTPError as exc:
        detail = exc.read()[:500].decode("utf-8", "replace")
        raise ServiceError(f"{method} {url} returned {exc.code}: {detail}", status=exc.code)
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ServiceError(f"{method} {url} failed: {exc}")
    try:
        data = json.loads(body) if body.strip() else {}
    except json.JSONDecodeError:
        raise ServiceError(f"{method} {url} did not return JSON.")
    return (data, response_headers) if with_headers else data


# ---------------------------------------------------------------- tool keys

def generate_keys(force=False):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric import rsa

    priv_path, pub_path = settings.LTI_PRIVATE_KEY_PATH, settings.LTI_PUBLIC_KEY_PATH
    if priv_path.exists() and pub_path.exists() and not force:
        return False
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    priv_path.parent.mkdir(parents=True, exist_ok=True)
    priv_path.write_bytes(
        key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
    )
    priv_path.chmod(0o600)
    pub_path.write_bytes(
        key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)
    )
    _public_jwk.cache_clear()
    return True


def _b64url(raw):
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


@lru_cache(maxsize=1)
def _public_jwk():
    data = json.loads(RSAAlgorithm.to_jwk(RSAAlgorithm(RSAAlgorithm.SHA256).prepare_key(settings.LTI_PUBLIC_KEY_PATH.read_bytes())))
    data.pop("key_ops", None)  # PyJWT adds ["verify"]; platforms expect a plain signing key
    # RFC 7638 thumbprint as the key id
    canonical = json.dumps({k: data[k] for k in ("e", "kty", "n")}, separators=(",", ":"), sort_keys=True)
    data.update({"kid": _b64url(hashlib.sha256(canonical.encode()).digest()), "alg": "RS256", "use": "sig"})
    return data


def public_jwks():
    return {"keys": [_public_jwk()]}


# ---------------------------------------------------------------- login

def find_platform(issuer, client_id=None):
    platforms = Platform.objects.filter(issuer=issuer)
    if client_id:
        platforms = platforms.filter(client_id=client_id)
    platforms = list(platforms[:2])
    if len(platforms) != 1:
        raise LaunchError(
            "This Canvas is not registered with Lighthouse." if not platforms
            else "Several registrations match this Canvas; it must send client_id."
        )
    return platforms[0]


def begin_login(session, params, redirect_uri):
    """Handle OIDC login initiation; return the platform authorisation URL and its query."""
    issuer = params.get("iss")
    login_hint = params.get("login_hint")
    if not issuer or not login_hint:
        raise LaunchError("Missing login parameters.")
    platform = find_platform(issuer, params.get("client_id"))

    state = secrets.token_urlsafe(32)
    nonce = secrets.token_urlsafe(32)
    pending = session.get("lti_pending", {})
    pending[state] = {"nonce": nonce, "platform": platform.pk, "at": int(time.time())}
    session["lti_pending"] = dict(sorted(pending.items(), key=lambda kv: kv[1]["at"])[-MAX_PENDING_LOGINS:])

    query = {
        "scope": "openid",
        "response_type": "id_token",
        "response_mode": "form_post",
        "prompt": "none",
        "client_id": platform.client_id,
        "redirect_uri": redirect_uri,
        "login_hint": login_hint,
        "state": state,
        "nonce": nonce,
    }
    if params.get("lti_message_hint"):
        query["lti_message_hint"] = params["lti_message_hint"]
    return platform.auth_login_url, query


# ---------------------------------------------------------------- launch

def _platform_signing_key(platform, id_token):
    client = jwt.PyJWKClient(platform.jwks_url, cache_keys=True, timeout=10, headers={"User-Agent": USER_AGENT})
    return client.get_signing_key_from_jwt(id_token).key


def validate_launch(session, id_token, state):
    """Validate an id_token from the platform and return (platform, claims)."""
    pending = session.get("lti_pending", {})
    login = pending.pop(state or "", None)
    session["lti_pending"] = pending
    if not id_token or not login:
        raise LaunchError("This launch has expired or its cookies were blocked. Please relaunch from Canvas.")

    platform = Platform.objects.filter(pk=login["platform"]).first()
    if not platform:
        raise LaunchError("This Canvas is not registered with Lighthouse.")

    try:
        claims = jwt.decode(
            id_token,
            _platform_signing_key(platform, id_token),
            algorithms=["RS256"],
            audience=platform.client_id,
            issuer=platform.issuer,
            leeway=60,
            options={"require": ["exp", "iat", "iss", "aud", "sub"]},
        )
    except jwt.PyJWTError as exc:
        raise LaunchError(f"The launch could not be verified ({exc}).")

    if claims.get("nonce") != login["nonce"]:
        raise LaunchError("The launch nonce did not match.")
    aud = claims.get("aud")
    if isinstance(aud, list) and len(aud) > 1 and claims.get("azp") != platform.client_id:
        raise LaunchError("The launch was not addressed to Lighthouse.")
    if claims.get(CLAIM + "version") != "1.3.0":
        raise LaunchError("Only LTI 1.3 launches are supported.")
    if not platform.accepts_deployment(claims.get(CLAIM + "deployment_id", "")):
        raise LaunchError("This deployment is not registered with Lighthouse.")
    return platform, claims


# ---------------------------------------------------------------- roles

def _roles(claims):
    return [str(role) for role in (claims.get(CLAIM + "roles") or [])]


def _course_roles(claims):
    """Roles in this course only. Canvas also sends institution roles, so someone who teaches
    elsewhere would otherwise look like staff in a course they study in."""
    return [
        role.rsplit("#", 1)[-1]
        for role in _roles(claims)
        if "/membership" in role or ("/" not in role and "#" not in role)
    ]


def is_admin(claims):
    """An institution or system administrator (Canvas account admins)."""
    return any(role.endswith(ADMIN_ROLE_SUFFIXES) for role in _roles(claims))


def is_staff(claims):
    """Teacher, TA or designer in this course, or an administrator. Students and observers are not."""
    if any(marker in role for role in _course_roles(claims) for marker in STAFF_ROLE_MARKERS):
        return True
    return is_admin(claims)


def custom(claims):
    return claims.get(CLAIM + "custom") or {}


def custom_id(claims, key):
    """A numeric Canvas id from the custom claims, or None (also when Canvas left '$Canvas…' unsubstituted)."""
    value = str(custom(claims).get(key) or "").strip()
    return value if value.isdigit() else None


def display_name(claims):
    name = " ".join(str(claims.get("name") or "").split())
    if not name:
        name = " ".join(p for p in (claims.get("given_name"), claims.get("family_name")) if p)
    return name or claims.get("email") or "Staff member"
