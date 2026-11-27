"""LTI Dynamic Registration (as Canvas implements it).

A Canvas admin enters Lighthouse's registration URL. Canvas opens it with `openid_configuration`
and `registration_token`; Lighthouse reads the platform's configuration, posts its own tool
configuration, receives a client ID, saves the platform and tells Canvas it has finished.

This creates the LTI key only. The API Developer Key (OAuth2, enforced scopes) is created by hand
and its client ID and secret entered on the Platform in Django admin.
"""

import json
from urllib.parse import urlparse

from django.conf import settings

from . import lti
from .models import Platform

TOOL_CONFIG = "https://purl.imsglobal.org/spec/lti-tool-configuration"
PLATFORM_CONFIG = "https://purl.imsglobal.org/spec/lti-platform-configuration"
CANVAS_PRIVACY = "https://canvas.instructure.com/lti/privacy_level"
CANVAS_ACCOUNT_NAME = "https://canvas.instructure.com/lti/account_name"
CANVAS_VISIBILITY = "https://canvas.instructure.com/lti/visibility"

# Where Lighthouse appears in Canvas. The custom "placement" tells the launch which one was used.
PLACEMENTS = ("course_navigation", "assignment_menu", "account_navigation")

CUSTOM_PARAMETERS = {
    "canvas_user_id": "$Canvas.user.id",
    "canvas_course_id": "$Canvas.course.id",
    "canvas_assignment_id": "$Canvas.assignment.id",
    "canvas_account_id": "$Canvas.account.id",
    "canvas_api_domain": "$Canvas.api.domain",
}


class RegistrationError(Exception):
    pass


def _secure(url):
    scheme = urlparse(url or "").scheme
    return scheme == "https" or (settings.DEBUG and scheme == "http")


def fetch_platform_config(config_url, token):
    if not _secure(config_url):
        raise RegistrationError("The Canvas configuration address must use HTTPS.")
    headers = {"Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    try:
        config = lti.http_json("GET", config_url, headers=headers)
    except lti.ServiceError as exc:
        raise RegistrationError(f"Couldn't read the Canvas configuration ({exc}).")
    required = ["issuer", "authorization_endpoint", "token_endpoint", "jwks_uri", "registration_endpoint"]
    missing = [key for key in required if not config.get(key)]
    if missing:
        raise RegistrationError(f"The Canvas configuration is missing {', '.join(missing)}.")
    if not all(_secure(config[key]) for key in required[1:]):
        raise RegistrationError("The Canvas endpoints must use HTTPS.")
    return config


def tool_configuration(urls, host):
    """What Lighthouse asks Canvas for. `urls` holds absolute login, launch, jwks and icon URLs."""
    messages = []
    for placement in PLACEMENTS:
        message = {
            "type": "LtiResourceLinkRequest",
            "target_link_uri": urls["launch"],
            "label": "Lighthouse",
            "icon_uri": urls["icon"],
            "placements": [placement],
            "custom_parameters": {"placement": placement},
        }
        if placement == "course_navigation":
            message[CANVAS_VISIBILITY] = "admins"  # course staff only; hidden from students
        messages.append(message)
    return {
        "application_type": "web",
        "response_types": ["id_token"],
        "grant_types": ["implicit", "client_credentials"],
        "initiate_login_uri": urls["login"],
        "redirect_uris": [urls["launch"]],
        "client_name": "Lighthouse",
        "logo_uri": urls["icon"],
        "jwks_uri": urls["jwks"],
        "token_endpoint_auth_method": "private_key_jwt",
        "scope": "",
        TOOL_CONFIG: {
            "domain": host,
            "target_link_uri": urls["launch"],
            "description": "Reads a course's assignments, submissions, rubrics, comments and groups for teaching staff.",
            "claims": ["iss", "sub", "name", "given_name", "family_name", "email"],
            "custom_parameters": CUSTOM_PARAMETERS,
            "messages": messages,
            CANVAS_PRIVACY: "public",
        },
    }


def register(config_url, token, urls, host):
    """Run the registration and return the new Platform."""
    config = fetch_platform_config(config_url, token)
    headers = {"Content-Type": "application/json", "Accept": "application/json"}
    if token:
        headers["Authorization"] = f"Bearer {token}"
    body = json.dumps(tool_configuration(urls, host)).encode()
    try:
        response = lti.http_json("POST", config["registration_endpoint"], body, headers)
    except lti.ServiceError as exc:
        raise RegistrationError(f"Canvas refused the registration ({exc}).")
    client_id = str(response.get("client_id") or "")
    if not client_id:
        raise RegistrationError("Canvas did not return a client ID.")
    if Platform.objects.filter(issuer=config["issuer"], client_id=client_id).exists():
        # Never let a registration overwrite an existing platform's keys or endpoints.
        raise RegistrationError("This Canvas registration already exists in Lighthouse.")
    platform_config = config.get(PLATFORM_CONFIG) or {}
    account = platform_config.get(CANVAS_ACCOUNT_NAME) or urlparse(config_url).hostname
    return Platform.objects.create(
        name=f"Canvas: {account}"[:120],
        issuer=config["issuer"],
        client_id=client_id,
        deployment_ids="",  # accept any deployment of this registration
        auth_login_url=config["authorization_endpoint"],
        jwks_url=config["jwks_uri"],
        access_token_url=config["token_endpoint"],
    )
