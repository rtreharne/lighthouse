import tempfile
import time
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, urlparse

import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from django.test import TestCase, override_settings

from . import canvas, crypto, lti, registration
from .models import CanvasToken, Platform

ROLE = "http://purl.imsglobal.org/vocab/lis/v2/membership#"
INST = "http://purl.imsglobal.org/vocab/lis/v2/institution/person#"
PLATFORM_KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)


def claims_with(roles, **custom):
    return {lti.CLAIM + "roles": roles, lti.CLAIM + "custom": custom}


class RolesTests(TestCase):
    def test_course_staff(self):
        for role in ("Instructor", "TeachingAssistant", "ContentDeveloper"):
            self.assertTrue(lti.is_staff(claims_with([ROLE + role])), role)

    def test_students_and_observers_refused(self):
        self.assertFalse(lti.is_staff(claims_with([ROLE + "Learner"])))
        self.assertFalse(lti.is_staff(claims_with([ROLE + "Mentor"])))

    def test_institution_instructor_studying_here_is_not_staff(self):
        self.assertFalse(lti.is_staff(claims_with([INST + "Instructor", ROLE + "Learner"])))

    def test_admin(self):
        claims = claims_with([INST + "Administrator"])
        self.assertTrue(lti.is_admin(claims))
        self.assertTrue(lti.is_staff(claims))
        self.assertFalse(lti.is_admin(claims_with([ROLE + "Instructor"])))

    def test_unsubstituted_custom_id(self):
        self.assertIsNone(lti.custom_id(claims_with([], canvas_course_id="$Canvas.course.id"), "canvas_course_id"))
        self.assertEqual(lti.custom_id(claims_with([], canvas_course_id=42), "canvas_course_id"), "42")


class RegistrationTests(TestCase):
    def test_tool_configuration(self):
        urls = {k: f"https://lh.example/{k}" for k in ("login", "launch", "jwks", "icon")}
        config = registration.tool_configuration(urls, "lh.example")
        tool = config[registration.TOOL_CONFIG]
        placements = [m["placements"][0] for m in tool["messages"]]
        self.assertEqual(placements, ["course_navigation", "assignment_menu", "account_navigation"])
        self.assertTrue(all(m["custom_parameters"]["placement"] == m["placements"][0] for m in tool["messages"]))
        self.assertEqual(tool["custom_parameters"]["canvas_user_id"], "$Canvas.user.id")
        self.assertEqual(config["scope"], "")  # no LTI services: the Canvas API goes through OAuth2


class LaunchTests(TestCase):
    def setUp(self):
        self.platform = Platform.objects.create(
            name="Test Canvas", issuer="https://canvas.test", client_id="10000000000001",
            auth_login_url="https://canvas.test/api/lti/authorize_redirect", jwks_url="https://canvas.test/jwks",
        )
        patcher = mock.patch.object(lti, "_platform_signing_key", return_value=PLATFORM_KEY.public_key())
        patcher.start()
        self.addCleanup(patcher.stop)

    def launch(self, roles, placement="course_navigation", context=None, **custom):
        response = self.client.get("/lti/login/", {"iss": self.platform.issuer, "login_hint": "x", "client_id": self.platform.client_id})
        query = parse_qs(urlparse(response["Location"]).query)
        now = int(time.time())
        claims = {
            "iss": self.platform.issuer, "aud": self.platform.client_id, "sub": "abc", "iat": now, "exp": now + 300,
            "nonce": query["nonce"][0], "name": "Ada Lovelace",
            lti.CLAIM + "version": "1.3.0",
            lti.CLAIM + "message_type": "LtiResourceLinkRequest",
            lti.CLAIM + "deployment_id": "1:abc",
            lti.CLAIM + "roles": roles,
            lti.CLAIM + "context": context or {},
            lti.CLAIM + "custom": {"placement": placement, "canvas_user_id": "7", "canvas_api_domain": "canvas.test", **custom},
        }
        token = jwt.encode(claims, PLATFORM_KEY, algorithm="RS256")
        return self.client.post("/lti/launch/", {"id_token": token, "state": query["state"][0]})

    def test_course_navigation(self):
        response = self.launch([ROLE + "Instructor"], canvas_course_id="12")
        self.assertRedirects(response, f"/p/{self.platform.pk}/c/12/", fetch_redirect_response=False)
        self.platform.refresh_from_db()
        self.assertEqual(self.platform.canvas_url, "https://canvas.test")
        self.assertEqual(self.client.get(response["Location"]).status_code, 200)

    def test_course_title_from_launch(self):
        self.launch([ROLE + "Instructor"], context={"title": "Marine Biology"}, canvas_course_id="12")
        self.assertEqual(self.client.session["staff"][str(self.platform.pk)]["titles"]["12"], "Marine Biology")

    def test_assignment_menu(self):
        response = self.launch([ROLE + "TeachingAssistant"], "assignment_menu", canvas_course_id="12", canvas_assignment_id="34")
        self.assertRedirects(response, f"/p/{self.platform.pk}/c/12/a/34/", target_status_code=200)

    def test_student_refused(self):
        self.assertEqual(self.launch([ROLE + "Learner"], canvas_course_id="12").status_code, 403)

    def test_account_navigation_admins_only(self):
        self.assertEqual(self.launch([ROLE + "Instructor"], "account_navigation", canvas_account_id="1").status_code, 403)
        response = self.launch([INST + "Administrator"], "account_navigation", canvas_account_id="1")
        self.assertRedirects(response, f"/p/{self.platform.pk}/account/1/", target_status_code=200)

    def test_only_courses_launched_into(self):
        self.launch([ROLE + "Instructor"], canvas_course_id="12")
        self.assertEqual(self.client.get(f"/p/{self.platform.pk}/c/99/").status_code, 403)
        self.assertEqual(self.client.get(f"/p/{self.platform.pk}/account/1/").status_code, 403)

    def test_replayed_state_refused(self):
        self.launch([ROLE + "Instructor"], canvas_course_id="12")
        self.assertEqual(self.client.get(f"/p/{self.platform.pk}/c/12/").status_code, 200)
        self.assertEqual(self.client.post("/lti/launch/", {"id_token": "x", "state": "nope"}).status_code, 400)

    def test_no_launch_no_access(self):
        self.assertEqual(self.client.get(f"/p/{self.platform.pk}/c/12/").status_code, 403)


@override_settings(DEV_LOGIN=True)
class DevLaunchTests(TestCase):
    def test_localhost_only(self):
        self.assertEqual(self.client.get("/dev/launch/course/", HTTP_HOST="localhost").status_code, 302)
        self.assertEqual(self.client.get("/dev/launch/course/", HTTP_HOST="localhost", HTTP_X_FORWARDED_FOR="1.2.3.4").status_code, 404)

    @override_settings(DEV_LOGIN=False)
    def test_off(self):
        self.assertEqual(self.client.get("/dev/launch/course/", HTTP_HOST="localhost").status_code, 404)


class KeysTests(TestCase):
    def test_jwks(self):
        with tempfile.TemporaryDirectory() as tmp, override_settings(
            LTI_PRIVATE_KEY_PATH=Path(tmp) / "private.pem", LTI_PUBLIC_KEY_PATH=Path(tmp) / "public.pem"
        ):
            lti.generate_keys(force=True)
            key = self.client.get("/lti/jwks/").json()["keys"][0]
            self.assertEqual((key["kty"], key["alg"], key["use"]), ("RSA", "RS256", "sig"))
            self.assertTrue(key["kid"])
            lti._public_jwk.cache_clear()


class SecretTests(TestCase):
    def test_api_secret_encrypted(self):
        platform = Platform(name="x", issuer="i", client_id="c", auth_login_url="https://a", jwks_url="https://j")
        platform.api_client_secret = "s3cret"
        self.assertNotIn("s3cret", platform.api_client_secret_encrypted)
        self.assertEqual(platform.api_client_secret, "s3cret")


class OAuthTests(TestCase):
    """Connecting to Canvas: Canvas's HTTP endpoints are mocked at lti.http_json."""

    def setUp(self):
        self.platform = Platform.objects.create(
            name="Test Canvas", issuer="https://canvas.test", client_id="1", auth_login_url="https://canvas.test/a",
            jwks_url="https://canvas.test/j", canvas_url="https://canvas.test", api_client_id="20000000000001",
        )
        self.platform.api_client_secret = "secret"
        self.platform.save()
        session = self.client.session
        session["staff"] = {str(self.platform.pk): {"user": "7", "name": "Ada", "courses": ["12"], "accounts": [], "titles": {}}}
        session.save()
        self.course_url = f"/p/{self.platform.pk}/c/12/"

    def start(self):
        """Follow the Authorise link from the connect page; return the Canvas URL's query."""
        page = self.client.get(self.course_url)
        self.assertContains(page, "Authorise")
        start = page.context["start_url"]
        response = self.client.get(start)
        self.assertTrue(response["Location"].startswith("https://canvas.test/login/oauth2/auth?"))
        return parse_qs(urlparse(response["Location"]).query)

    def token_response(self, user_id="7"):
        return {"access_token": "acc", "refresh_token": "ref", "expires_in": 3600, "user": {"id": int(user_id), "name": "Ada L"}}

    def test_not_configured(self):
        self.platform.api_client_id = ""
        self.platform.save()
        self.assertContains(self.client.get(self.course_url), "Not connected to Canvas yet")

    def test_authorise_requests_the_scopes(self):
        query = self.start()
        self.assertEqual(query["scope"][0].split(" "), canvas.SCOPES)
        self.assertEqual(query["redirect_uri"][0], "http://testserver/oauth/callback/")

    def test_connect_stores_encrypted_tokens_and_reads(self):
        state = self.start()["state"][0]
        with mock.patch.object(lti, "http_json", return_value=self.token_response()) as http:
            done = self.client.get("/oauth/callback/", {"state": state, "code": "abc"})
        self.assertContains(done, "Connected")
        body = http.call_args.args[2].decode()
        self.assertIn("grant_type=authorization_code", body)
        token = CanvasToken.objects.get(platform=self.platform, canvas_user_id="7")
        self.assertNotIn("ref", token.refresh_token_encrypted)
        self.assertEqual(self.client.get(f"/p/{self.platform.pk}/connection/").json(), {"connected": True})
        with mock.patch.object(lti, "http_json", return_value={"name": "Marine Biology", "course_code": "MB101"}) as http:
            page = self.client.get(self.course_url)
        self.assertContains(page, "Marine Biology")
        self.assertEqual(http.call_args.args[1], "https://canvas.test/api/v1/courses/12")
        self.assertEqual(http.call_args.kwargs["headers"]["Authorization"], "Bearer acc")

    def test_state_used_once(self):
        state = self.start()["state"][0]
        with mock.patch.object(lti, "http_json", return_value=self.token_response()):
            self.client.get("/oauth/callback/", {"state": state, "code": "abc"})
            self.assertEqual(self.client.get("/oauth/callback/", {"state": state, "code": "abc"}).status_code, 400)

    def test_someone_else_signed_in(self):
        state = self.start()["state"][0]
        with mock.patch.object(lti, "http_json", return_value=self.token_response(user_id="99")) as http:
            response = self.client.get("/oauth/callback/", {"state": state, "code": "abc"})
        self.assertContains(response, "different person", status_code=400)
        self.assertFalse(CanvasToken.objects.exists())
        self.assertEqual(http.call_args.args[0], "DELETE")  # the stray token is revoked

    def test_access_denied(self):
        state = self.start()["state"][0]
        response = self.client.get("/oauth/callback/", {"state": state, "error": "access_denied"})
        self.assertContains(response, "chose not to authorise", status_code=400)

    def make_token(self, expired=False):
        from django.utils import timezone
        from datetime import timedelta
        return CanvasToken.objects.create(
            platform=self.platform, canvas_user_id="7", refresh_token_encrypted=crypto.encrypt("ref"),
            access_token_encrypted=crypto.encrypt("old"),
            access_expires_at=timezone.now() + (timedelta(minutes=-1) if expired else timedelta(hours=1)),
        )

    def test_refresh_when_expired(self):
        self.make_token(expired=True)
        with mock.patch.object(lti, "http_json", return_value={"access_token": "new", "expires_in": 3600}) as http:
            self.assertEqual(canvas.access_token(self.platform, "7"), "new")
        self.assertIn("grant_type=refresh_token", http.call_args.args[2].decode())

    def test_revoked_grant_means_authorise_again(self):
        self.make_token(expired=True)
        with mock.patch.object(lti, "http_json", side_effect=lti.ServiceError("invalid_grant", status=400)):
            with self.assertRaises(canvas.NeedsAuthorisation):
                canvas.access_token(self.platform, "7")
        self.assertFalse(CanvasToken.objects.exists())

    def test_only_allowed_paths(self):
        self.make_token()
        for path in ("/api/v1/users/self", "/api/v1/courses/12/files", "/api/v1/courses/12/assignments/3/submissions/4/x"):
            with self.assertRaises(ValueError, msg=path):
                canvas.get(self.platform, "7", path)
        with mock.patch.object(lti, "http_json", return_value=[]):
            canvas.get(self.platform, "7", "/api/v1/courses/12/assignments/3/submissions/self")

    def test_missing_scope_is_not_a_reauthorisation(self):
        self.make_token()
        with mock.patch.object(lti, "http_json", side_effect=lti.ServiceError("Insufficient scopes on access token.", status=401)):
            response = self.client.get(self.course_url)
        self.assertContains(response, "missing a scope", status_code=403)
        self.assertTrue(CanvasToken.objects.exists())

    def test_disconnect(self):
        self.make_token()
        with mock.patch.object(lti, "http_json", return_value={}) as http:
            response = self.client.post(f"/p/{self.platform.pk}/disconnect/", {"next": self.course_url})
        self.assertRedirects(response, self.course_url, fetch_redirect_response=False)
        self.assertEqual(http.call_args.args[0], "DELETE")
        self.assertFalse(CanvasToken.objects.exists())


class SettingsTests(TestCase):
    def setUp(self):
        self.platform = Platform.objects.create(
            name="Test Canvas", issuer="https://canvas.test", client_id="1", auth_login_url="https://canvas.test/a",
            jwks_url="https://canvas.test/j", canvas_url="https://canvas.test",
        )
        self.url = f"/p/{self.platform.pk}/settings/"

    def sign_in(self, admin):
        session = self.client.session
        session["staff"] = {str(self.platform.pk): {"user": "7", "name": "Ada", "courses": ["12"], "accounts": [], "titles": {}, "admin": admin}}
        session.save()

    def test_teachers_cannot(self):
        self.sign_in(admin=False)
        self.assertEqual(self.client.get(self.url).status_code, 403)
        self.assertEqual(self.client.post(self.url, {"client_id": "5", "secret": "x"}).status_code, 403)
        self.assertNotContains(self.client.get(f"/p/{self.platform.pk}/c/12/"), "Client ID")

    def test_admin_sets_key_from_the_not_configured_page(self):
        self.sign_in(admin=True)
        page = self.client.get(f"/p/{self.platform.pk}/c/12/")
        self.assertContains(page, "Client ID")
        self.assertContains(page, "GET /api/v1/courses/:id")
        self.assertContains(page, "https://testserver/oauth/callback/".replace("https", "http"))
        response = self.client.post(self.url, {"client_id": "10000000000020", "secret": "s3cret", "next": f"/p/{self.platform.pk}/c/12/"})
        self.assertRedirects(response, f"/p/{self.platform.pk}/c/12/", fetch_redirect_response=False)
        self.platform.refresh_from_db()
        self.assertTrue(self.platform.api_ready)
        self.assertEqual(self.platform.api_client_secret, "s3cret")
        self.assertContains(self.client.get(f"/p/{self.platform.pk}/c/12/"), "Authorise")

    def test_new_client_id_needs_secret_and_clears_tokens(self):
        self.sign_in(admin=True)
        self.client.post(self.url, {"client_id": "5", "secret": "one"})
        CanvasToken.objects.create(platform=self.platform, canvas_user_id="9", refresh_token_encrypted="x")
        self.assertContains(self.client.post(self.url, {"client_id": "6", "secret": ""}), "Enter the key")
        self.client.post(self.url, {"client_id": "5", "secret": ""})  # same key, keep secret
        self.platform.refresh_from_db()
        self.assertEqual(self.platform.api_client_secret, "one")
        self.assertTrue(CanvasToken.objects.exists())
        self.client.post(self.url, {"client_id": "6", "secret": "two"})
        self.assertFalse(CanvasToken.objects.exists())

    def test_secret_never_shown(self):
        self.sign_in(admin=True)
        self.client.post(self.url, {"client_id": "5", "secret": "topsecret"})
        self.assertNotContains(self.client.get(self.url), "topsecret")

    def test_rejects_offsite_next(self):
        self.sign_in(admin=True)
        response = self.client.post(self.url, {"client_id": "5", "secret": "x", "next": "https://evil.example/"})
        self.assertEqual(response.status_code, 200)
