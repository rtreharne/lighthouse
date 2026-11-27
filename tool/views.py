import re
import time
from functools import wraps
from urllib.parse import urlencode

from django.conf import settings
from django.core import signing
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.templatetags.static import static
from django.urls import reverse
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from . import canvas, lti, registration
from .models import Platform

ICON_PATH = "tool/icon.svg"
MAX_REMEMBERED = 50  # courses/accounts remembered per session
DOMAIN_RE = re.compile(r"[A-Za-z0-9.-]+(:\d{1,5})?")


def home(request):
    return render(request, "tool/home.html")


def error(request, message, status=400):
    return render(request, "tool/error.html", {"message": message}, status=status)


# ---------------------------------------------------------------- LTI endpoints

@csrf_exempt
def lti_login(request):
    params = request.POST if request.method == "POST" else request.GET
    try:
        url, query = lti.begin_login(request.session, params, request.build_absolute_uri(reverse("lti_launch")))
    except lti.LaunchError as exc:
        return error(request, str(exc))
    return redirect(f"{url}?{urlencode(query)}")


@csrf_exempt
@require_POST
def lti_launch(request):
    try:
        platform, claims = lti.validate_launch(request.session, request.POST.get("id_token"), request.POST.get("state"))
    except lti.LaunchError as exc:
        return error(request, str(exc))
    if claims.get(lti.CLAIM + "message_type") != "LtiResourceLinkRequest":
        return error(request, "Unsupported LTI message type.")

    user_id = lti.custom_id(claims, "canvas_user_id")
    if not user_id:
        return error(request, "Canvas didn't send your user ID. Check the Lighthouse registration's custom fields.")
    domain = str(lti.custom(claims).get("canvas_api_domain") or "")
    if not platform.canvas_url and DOMAIN_RE.fullmatch(domain):
        platform.canvas_url = f"https://{domain}"
        platform.save(update_fields=["canvas_url"])

    placement = str(lti.custom(claims).get("placement") or "course_navigation")
    if placement == "account_navigation":
        if not lti.is_admin(claims):
            return error(request, "Lighthouse's account view is for Canvas account administrators.", status=403)
        account_id = lti.custom_id(claims, "canvas_account_id")
        if not account_id:
            return error(request, "Canvas didn't send the account ID.")
        _remember(request, platform, user_id, lti.display_name(claims), account=account_id, admin=True)
        return redirect("account", platform.pk, int(account_id))

    # Course navigation or assignment menu: teaching staff only. Students and observers get nothing.
    if not lti.is_staff(claims):
        return error(request, "Lighthouse is only available to the teaching staff on this course.", status=403)
    course_id = lti.custom_id(claims, "canvas_course_id")
    if not course_id:
        return error(request, "Canvas didn't send the course ID.")
    context = claims.get(lti.CLAIM + "context") or {}
    title = str(context.get("title") or context.get("label") or "")[:255]
    _remember(request, platform, user_id, lti.display_name(claims), course=course_id, title=title, admin=lti.is_admin(claims))
    assignment_id = lti.custom_id(claims, "canvas_assignment_id")
    if placement == "assignment_menu" and assignment_id:
        return redirect("assignment", platform.pk, int(course_id), int(assignment_id))
    return redirect("course", platform.pk, int(course_id))


def _remember(request, platform, user_id, name, course=None, account=None, title="", admin=False):
    """Record in the session what this staff member launched into, per Canvas."""
    staff = request.session.get("staff", {})
    entry = staff.get(str(platform.pk))
    if not entry or entry.get("user") != user_id:  # a different person on this browser: start afresh
        entry = {"user": user_id, "name": name, "courses": [], "accounts": []}
    entry["name"] = name
    entry["admin"] = admin  # from this launch's roles: a Canvas administrator may set up the API key
    for key, value in (("courses", course), ("accounts", account)):
        if value:
            entry[key] = ([v for v in entry[key] if v != value] + [value])[-MAX_REMEMBERED:]
    titles = entry.get("titles", {})
    if course and title:
        titles[course] = title
    entry["titles"] = {k: t for k, t in titles.items() if k in entry["courses"]}
    staff[str(platform.pk)] = entry
    request.session["staff"] = staff
    request.session.cycle_key()


def jwks(request):
    return JsonResponse(lti.public_jwks())


def register_canvas(request):
    """LTI Dynamic Registration: a Canvas admin enters this URL and Canvas opens it in a frame."""
    config_url = request.GET.get("openid_configuration")
    if not config_url:
        return render(request, "tool/register.html", {"url": request.build_absolute_uri()})
    urls = {
        name: request.build_absolute_uri(reverse(route))
        for name, route in (("login", "lti_login"), ("launch", "lti_launch"), ("jwks", "lti_jwks"))
    }
    urls["icon"] = request.build_absolute_uri(static(ICON_PATH))
    try:
        platform = registration.register(
            config_url, request.GET.get("registration_token", ""), urls, request.get_host().split(":")[0]
        )
    except registration.RegistrationError as exc:
        return render(request, "tool/register.html", {"problem": str(exc)}, status=400)
    return render(request, "tool/register.html", {"platform": platform})


# ---------------------------------------------------------------- staff pages

def staff_only(view):
    """Require a staff launch on this Canvas, into this course (or as an admin) or this account."""

    @wraps(view)
    def wrapper(request, platform_id, course_id=None, account_id=None, **kwargs):
        staff = request.session.get("staff", {}).get(str(platform_id))
        if not staff:
            return error(request, "Please open Lighthouse from Canvas.", status=403)
        if account_id is not None:
            allowed = str(account_id) in staff["accounts"]
        else:
            # Account admins may open any course; Canvas still decides what their token can read.
            allowed = str(course_id) in staff["courses"] or bool(staff["accounts"])
        if not allowed:
            return error(request, "Please open Lighthouse from this course in Canvas.", status=403)
        request.staff = staff
        request.platform = get_object_or_404(Platform, pk=platform_id)
        ids = {"course_id": course_id} if account_id is None else {"account_id": account_id}
        request.course_title = staff.get("titles", {}).get(str(course_id), "")
        return view(request, **ids, **kwargs)

    return wrapper


def _not_configured(request):
    return render(request, "tool/not_configured.html", {
        "form": _api_key_form(request.platform), "next": request.path, "scopes": READABLE_SCOPES,
    })


def _api_gate(request):
    """None when this staff member can read Canvas; otherwise the page to show instead."""
    if not request.platform.api_ready:
        return _not_configured(request)
    if not canvas.get_token(request.platform, request.staff["user"]):
        return _connect_page(request)
    return None


def _read(request, path, params=None):
    """(data, None) or (None, the page to show instead)."""
    try:
        return canvas.get(request.platform, request.staff["user"], path, params), None
    except canvas.NeedsAuthorisation:
        return None, _connect_page(request)
    except canvas.NotConfigured:
        return None, _not_configured(request)
    except canvas.CanvasError as exc:
        return None, error(request, str(exc), status=502 if not exc.status else 403)


@staff_only
def course(request, course_id):
    page = _api_gate(request)
    if page:
        return page
    data, page = _read(request, f"/api/v1/courses/{course_id}")
    if page:
        return page
    return render(request, "tool/launched.html", {"kind": "Course", "course_id": course_id, "canvas_course": data})


@staff_only
def assignment(request, course_id, assignment_id):
    page = _api_gate(request)
    if page:
        return page
    data, page = _read(request, f"/api/v1/courses/{course_id}/assignments/{assignment_id}")
    if page:
        return page
    return render(
        request, "tool/launched.html",
        {"kind": "Assignment", "course_id": course_id, "assignment_id": assignment_id, "canvas_assignment": data},
    )


@staff_only
def account(request, account_id):
    page = _api_gate(request)
    if page:
        return page
    return render(request, "tool/launched.html", {"kind": "Account", "account_id": account_id})


# ---------------------------------------------------------------- settings (Canvas administrators)

READABLE_SCOPES = [scope.replace("url:GET|", "GET ") for scope in canvas.SCOPES]  # as Canvas lists them


def _api_key_form(platform, data=None):
    from .forms import ApiKeyForm

    return ApiKeyForm(data, initial={"client_id": platform.api_client_id})


def settings_view(request, platform_id):
    """The Canvas API Developer Key, set by a Canvas administrator from inside Canvas."""
    staff = request.session.get("staff", {}).get(str(platform_id))
    if not staff:
        return error(request, "Please open Lighthouse from Canvas.", status=403)
    if not staff.get("admin"):
        return error(request, "Only Canvas administrators can change Lighthouse's settings.", status=403)
    request.staff = staff
    request.platform = platform = get_object_or_404(Platform, pk=platform_id)
    back = request.POST.get("next") or request.GET.get("next") or ""
    back = back if back.startswith(f"/p/{platform_id}/") else ""
    form = _api_key_form(platform, request.POST if request.method == "POST" else None)
    saved = False
    if request.method == "POST" and form.is_valid():
        client_id, secret = form.cleaned_data["client_id"], form.cleaned_data["secret"]
        if client_id != platform.api_client_id:
            # Tokens belong to the old key and won't refresh under a new one.
            platform.tokens.all().delete()
        platform.api_client_id = client_id
        if secret:
            platform.api_client_secret = secret
        platform.save(update_fields=["api_client_id", "api_client_secret_encrypted"])
        if back and platform.api_ready:
            return redirect(back)
        saved = True
        form = _api_key_form(platform)
    return render(request, "tool/settings.html", {"form": form, "saved": saved, "next": back, "scopes": READABLE_SCOPES})


# ---------------------------------------------------------------- connecting to Canvas (OAuth2)

HANDOFF_SALT = "lighthouse.oauth-handoff"
HANDOFF_MAX_AGE = 15 * 60
MAX_PENDING_OAUTH = 5


def _connect_page(request):
    """Inside Canvas's frame: Canvas's sign-in can't run reliably there, so authorise in a new tab.

    The link is signed and short-lived. It needn't be single-use: whoever follows it, Canvas tells us
    who actually signed in, and the token is discarded unless it's the person who launched.
    """
    handoff = signing.dumps(
        {"p": request.platform.pk, "u": request.staff["user"], "n": request.staff.get("name", "")},
        salt=HANDOFF_SALT, compress=True,
    )
    return render(request, "tool/connect.html", {
        "start_url": f"{reverse('oauth_start')}?{urlencode({'t': handoff})}",
        "status_url": reverse("connection_status", args=[request.platform.pk]),
    })


def oauth_start(request):
    """In the new tab: remember who's authorising, then send them to Canvas."""
    try:
        data = signing.loads(request.GET.get("t", ""), salt=HANDOFF_SALT, max_age=HANDOFF_MAX_AGE)
    except signing.BadSignature:
        return error(request, "This link has expired. Go back to Canvas, open Lighthouse again and click Authorise.", status=403)
    platform = get_object_or_404(Platform, pk=data["p"])
    state = canvas.new_state()
    pending = request.session.get("oauth_pending", {})
    pending[state] = {"p": platform.pk, "u": data["u"], "n": data.get("n", ""), "at": int(time.time())}
    request.session["oauth_pending"] = dict(sorted(pending.items(), key=lambda kv: kv[1]["at"])[-MAX_PENDING_OAUTH:])
    try:
        return redirect(canvas.authorise_url(platform, request.build_absolute_uri(reverse("oauth_callback")), state))
    except canvas.NotConfigured:
        return render(request, "tool/not_configured.html")


def oauth_callback(request):
    """Canvas sends the staff member back here (in the new tab) with a code, or an error."""
    pending = request.session.get("oauth_pending", {})
    login = pending.pop(request.GET.get("state", ""), None)
    request.session["oauth_pending"] = pending
    if not login or login["at"] < time.time() - HANDOFF_MAX_AGE:
        return error(request, "This sign-in has expired. Go back to Canvas, open Lighthouse again and click Authorise.")
    if request.GET.get("error"):
        reason = "You chose not to authorise Lighthouse." if request.GET["error"] == "access_denied" else (
            f"Canvas said: {request.GET.get('error_description') or request.GET['error']}")
        return error(request, f"{reason} Go back to Canvas to try again.")
    platform = get_object_or_404(Platform, pk=login["p"])
    try:
        token = canvas.exchange_code(
            platform, request.GET.get("code", ""), request.build_absolute_uri(reverse("oauth_callback")), login["u"]
        )
    except canvas.CanvasError as exc:
        return error(request, str(exc))
    return render(request, "tool/oauth_done.html", {"token": token})


def connection_status(request, platform_id):
    """Polled by the connect page in Canvas's frame while the new tab is open."""
    staff = request.session.get("staff", {}).get(str(platform_id))
    connected = bool(staff) and canvas.get_token(get_object_or_404(Platform, pk=platform_id), staff["user"]) is not None
    return JsonResponse({"connected": connected})


@require_POST
def disconnect(request, platform_id):
    staff = request.session.get("staff", {}).get(str(platform_id))
    if not staff:
        return error(request, "Please open Lighthouse from Canvas.", status=403)
    canvas.disconnect(get_object_or_404(Platform, pk=platform_id), staff["user"])
    back = request.POST.get("next", "")
    return redirect(back if back.startswith(f"/p/{platform_id}/") else "home")


# ---------------------------------------------------------------- local development

LOCAL_HOSTS = {"localhost", "127.0.0.1"}
PROXY_HEADERS = ("HTTP_CF_RAY", "HTTP_CF_CONNECTING_IP", "HTTP_X_FORWARDED_FOR", "HTTP_X_FORWARDED_HOST")


def dev_allowed(request):
    """Dev launch is for this machine only: never through a tunnel or proxy."""
    return (
        settings.DEV_LOGIN
        and request.get_host().split(":")[0] in LOCAL_HOSTS
        and not any(request.META.get(h) for h in PROXY_HEADERS)
    )


def dev_launch(request, placement):
    """Simulate a staff launch (local development only), as if from course nav, an assignment or the account."""
    if not dev_allowed(request) or placement not in ("course", "assignment", "account"):
        raise Http404
    platform, _ = Platform.objects.get_or_create(
        issuer="http://localhost", client_id="dev",
        defaults={"name": "Local development", "auth_login_url": "http://localhost/", "jwks_url": "http://localhost/"},
    )
    if placement == "account":
        _remember(request, platform, "1", "Dev Admin", account="1", admin=True)
        return redirect("account", platform.pk, 1)
    _remember(request, platform, "1", "Dev Teacher", course="1")
    if placement == "assignment":
        return redirect("assignment", platform.pk, 1, 1)
    return redirect("course", platform.pk, 1)
