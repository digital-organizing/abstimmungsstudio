"""The two-factor login and the settings it comes with."""

import datetime
import os
import subprocess
import sys
import time
from unittest.mock import patch

from django.conf import settings
from django.contrib.auth.models import Permission, User
from django.test import SimpleTestCase, TestCase, override_settings
from django.urls import reverse
from django_otp.oath import totp
from django_otp.plugins.otp_totp.models import TOTPDevice

from abst.models import Abstimmungstag, Gemeinde, GeoStand, Kanton, Vorlage
from conf import mfa

PASSWORD = "pw-12345678"
INDEX = "/admin/"
LOGIN = "/admin/login/"
VERIFY = "/admin/login/code/"
SETUP = "/admin/mfa/"


def code_for(device: TOTPDevice) -> str:
    return f"{totp(device.bin_key, step=device.step, t0=device.t0, digits=device.digits):06d}"


@override_settings(
    MFA_REQUIRED=False,
    STORAGES={
        **settings.STORAGES,
        "staticfiles": {
            "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage"
        },
    },
)
class MfaTestCase(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = User.objects.create_superuser("redaktion", password=PASSWORD)

    def login_password(self, next_url=INDEX):
        return self.client.post(
            LOGIN, {"username": "redaktion", "password": PASSWORD, "next": next_url}
        )

    def login_with_code(self, device):
        self.login_password()
        return self.client.post(VERIFY, {"code": code_for(device)})

    def confirmed_device(self, user=None) -> TOTPDevice:
        return TOTPDevice.objects.create(
            user=user or self.user, name="App", confirmed=True
        )

    def allow_next_code(self, device):
        """A wrong code blocks an immediate retry, a right one its reuse."""
        device.refresh_from_db()
        device.throttling_failure_timestamp = None
        device.throttling_failure_count = 0
        device.last_t = -1
        device.save()

    def assertLoggedIn(self):
        self.assertEqual(self.client.session.get("_auth_user_id"), str(self.user.pk))

    def assertNotLoggedIn(self):
        self.assertNotIn("_auth_user_id", self.client.session)

    def assertRedirectsTo(self, response, url):
        self.assertRedirects(response, url, fetch_redirect_response=False)


class OptionalMfaTests(MfaTestCase):
    def test_without_authenticator_the_password_is_enough(self):
        TOTPDevice.objects.create(user=self.user, name="unfinished", confirmed=False)
        self.assertContains(self.client.get(LOGIN), "password")
        self.assertRedirectsTo(self.login_password(), INDEX)
        self.assertLoggedIn()
        self.assertEqual(self.client.get(INDEX).status_code, 200)

    def test_with_authenticator_the_code_is_asked_for(self):
        device = self.confirmed_device()
        self.assertRedirectsTo(self.login_password("/manual-entry/"), VERIFY)
        self.assertNotLoggedIn()
        self.assertContains(self.client.get(VERIFY), "Bestätigungscode")

        wrong = self.client.post(VERIFY, {"code": "000000"})
        self.assertContains(wrong, "Der Code stimmt nicht.")
        # Right after a wrong code not even the right one counts.
        blocked = self.client.post(VERIFY, {"code": code_for(device)})
        self.assertContains(blocked, "Zu viele falsche Codes")
        self.assertNotLoggedIn()

        self.allow_next_code(device)
        right = self.client.post(VERIFY, {"code": code_for(device)})
        self.assertRedirectsTo(right, "/manual-entry/")
        self.assertLoggedIn()

    def test_code_step_needs_a_fresh_password_step(self):
        device = self.confirmed_device()
        self.assertRedirectsTo(self.client.get(VERIFY), LOGIN)

        def expire():
            session = self.client.session
            session[mfa.PENDING_KEY]["at"] = time.time() - mfa.PENDING_SECONDS - 1
            session.save()

        def block_the_user():
            User.objects.update(is_active=False)

        def change_the_password():
            self.user.is_active = True
            self.user.set_password("another-one-123")
            self.user.save()

        for change in (expire, block_the_user, change_the_password):
            with self.subTest(change.__name__):
                self.assertRedirectsTo(self.login_password(), VERIFY)
                change()
                response = self.client.post(VERIFY, {"code": code_for(device)})
                self.assertRedirectsTo(response, LOGIN)
                self.assertNotLoggedIn()
                User.objects.update(is_active=True)

    def test_redirect_after_the_code_stays_on_the_site(self):
        device = self.confirmed_device()
        self.login_password("https://evil.example.org/")
        response = self.client.post(VERIFY, {"code": code_for(device)})
        self.assertRedirectsTo(response, INDEX)

    def test_setup_confirms_the_authenticator_with_a_code(self):
        self.assertRedirectsTo(self.client.get(SETUP), f"{LOGIN}?next={SETUP}")

        self.client.force_login(self.user)
        self.assertContains(self.client.get(SETUP), "<svg")
        # Reloading keeps the key that is perhaps already in the app.
        self.client.get(SETUP)
        device = TOTPDevice.objects.get(user=self.user)
        self.client.post(SETUP, {"code": "000000"})
        self.assertFalse(TOTPDevice.objects.get(user=self.user).confirmed)

        self.allow_next_code(device)
        self.client.post(SETUP, {"code": code_for(device)})
        self.client.logout()
        self.assertRedirectsTo(self.login_password(), VERIFY)

    def test_turning_off_needs_a_current_code(self):
        device = self.confirmed_device()
        self.client.force_login(self.user)
        self.client.post(SETUP, {"code": "000000"})
        self.assertTrue(TOTPDevice.objects.filter(pk=device.pk).exists())

        self.allow_next_code(device)
        self.client.post(SETUP, {"code": code_for(device)})
        self.assertFalse(TOTPDevice.objects.filter(user=self.user).exists())

    def test_admin_links_setup_and_password_change(self):
        self.client.force_login(self.user)
        page = self.client.get(INDEX)
        self.assertContains(page, f'href="{SETUP}"')
        self.assertContains(page, 'href="/admin/password_change/"')


class DeviceAdminTests(MfaTestCase):
    def setUp(self):
        self.staff = User.objects.create_user("staff", password=PASSWORD, is_staff=True)
        self.device = self.confirmed_device(self.staff)

    def url(self, page):
        args = [] if page == "changelist" else [self.device.pk]
        return reverse(f"admin:otp_totp_totpdevice_{page}", args=args)

    def test_superuser_removes_a_lost_authenticator(self):
        self.client.force_login(self.user)
        self.assertContains(self.client.get(self.url("changelist")), "staff")
        self.client.post(self.url("delete"), {"post": "yes"})
        self.assertFalse(TOTPDevice.objects.filter(pk=self.device.pk).exists())

    def test_secret_stays_hidden(self):
        self.client.force_login(self.user)
        for page in ("changelist", "change"):
            response = self.client.get(self.url(page))
            self.assertNotContains(response, self.device.key)
            self.assertNotContains(response, mfa.secret_text(self.device))
        for page in ("config", "qrcode"):
            self.assertEqual(self.client.get(self.url(page)).status_code, 403)

    def test_staff_cannot_remove_authenticators_even_with_the_permission(self):
        self.staff.user_permissions.add(
            *Permission.objects.filter(content_type__app_label="otp_totp")
        )
        self.client.force_login(self.staff)
        self.assertEqual(self.client.get(self.url("changelist")).status_code, 403)
        self.client.post(self.url("delete"), {"post": "yes"})
        self.assertTrue(TOTPDevice.objects.filter(pk=self.device.pk).exists())


@override_settings(MFA_REQUIRED=True)
class RequiredMfaTests(MfaTestCase):
    def test_without_authenticator_only_the_setup_is_open(self):
        self.login_password()
        for url in (INDEX, "/admin/auth/user/", "/admin/password_change/", "/manual-entry/"):
            with self.subTest(url):
                self.assertRedirectsTo(self.client.get(url), SETUP)
        delete = f"/admin/auth/user/{self.user.pk}/delete/"
        self.assertRedirectsTo(self.client.post(delete, {"post": "yes"}), SETUP)
        self.assertTrue(User.objects.filter(pk=self.user.pk).exists())

        self.assertContains(self.client.get(SETUP), "vorgeschrieben")
        device = TOTPDevice.objects.get(user=self.user)
        self.client.post(SETUP, {"code": code_for(device)})
        self.assertEqual(self.client.get(INDEX).status_code, 200)

    def test_logout_stays_open(self):
        self.client.force_login(self.user)
        self.client.post("/admin/logout/")
        self.assertNotLoggedIn()

    def test_old_session_must_log_in_again(self):
        device = self.confirmed_device()
        for url in (INDEX, SETUP, "/manual-entry/"):
            self.client.force_login(self.user)
            self.assertRedirectsTo(self.client.get(url), f"{LOGIN}?next={url}")
            self.assertNotLoggedIn()

        self.login_with_code(device)
        self.assertEqual(self.client.get(INDEX).status_code, 200)

    def test_json_requests_get_403(self):
        for with_device in (False, True):
            if with_device:
                self.confirmed_device()
            for headers in ({"Accept": "application/json"}, {"X-Requested-With": "XMLHttpRequest"}):
                self.client.force_login(self.user)
                response = self.client.get("/admin/autocomplete/", headers=headers)
                self.assertEqual(response.status_code, 403)
                self.assertIn("detail", response.json())

    def test_turning_off_is_not_offered(self):
        device = self.confirmed_device()
        self.login_with_code(device)
        self.assertNotContains(self.client.get(SETUP), 'id="mfa-disable"')

        # Nor does a hand-made request do it, with a code that would be valid.
        self.allow_next_code(device)
        self.client.post(SETUP, {"code": code_for(device)})
        self.assertTrue(TOTPDevice.objects.filter(pk=device.pk).exists())


@override_settings(TICKER_API_TOKEN="t", INGEST_TOKENS=["ingest"], EXPORT_TOKENS=["export"])
class AccessTests(MfaTestCase):
    """Who gets in with the switch on and off, with and without a session that
    lacks the second factor."""

    def setUp(self):
        self.device = self.confirmed_device()
        stand = GeoStand.objects.create(url="http://test", date=datetime.date(2026, 1, 1))
        Kanton.objects.create(name="Basel-Stadt", short="BS", kanton_id=12)
        Gemeinde.objects.create(name="Riehen", geo_id=2703, kanton="BS", kanton_id=12, stand=stand)
        tag = Abstimmungstag.objects.create(date=datetime.date(2026, 11, 29), name="Test", stand=stand)
        Vorlage.objects.create(name="Test", vorlagen_id=7001, tag=tag, region="CH")

    def each_case(self):
        for required in (False, True):
            for session in (False, True):
                with (
                    self.subTest(required=required, session=session),
                    self.settings(MFA_REQUIRED=required),
                ):
                    self.client.logout()
                    if session:
                        self.client.force_login(self.user)
                    yield required, session

    def enter_result(self, **headers):
        with (
            patch("abst.api.get_abst_results", return_value=None),
            patch("abst.store.store_results") as store_results,
            patch("abst.store.update_vorlage"),
            patch("abst.tasks.predict_results_task"),
        ):
            response = self.client.post(
                "/api/abst/manual-results",
                {
                    "geo_id": 2703, "anzahl_stimmberechtigte": 1000,
                    "results": [{"vorlage_id": 7001, "ja_stimmen": 300, "nein_stimmen": 200}],
                },
                content_type="application/json",
                headers=headers,
            )
        self.assertEqual(store_results.called, response.status_code == 200)
        return response.status_code

    def test_public_pages_and_tokens_work_in_every_case(self):
        for _case in self.each_case():
            for url in ("/", "/ticker/", "/7001/table/", "/api/abst/tage/", "/api/abst/vorlagen"):
                self.assertEqual(self.client.get(url).status_code, 200, url)
            ticker = self.client.get("/api/ticker/status", headers={"Authorization": "Bearer t"})
            self.assertEqual(ticker.status_code, 200)
            export = self.client.get("/api/export/vorlagen", headers={"X-Abst-Token": "export"})
            self.assertEqual(export.status_code, 200)
            self.assertEqual(self.enter_result(**{"X-Abst-Token": "ingest"}), 200)

    def test_results_need_the_second_factor_when_required(self):
        for required, session in self.each_case():
            expected = 401 if not session else 403 if required else 200
            self.assertEqual(self.enter_result(), expected)

        with self.settings(MFA_REQUIRED=True):
            self.client.logout()
            self.login_with_code(self.device)
            self.assertEqual(self.enter_result(), 200)


class SettingsTests(SimpleTestCase):
    """In processes of their own: the test runner changes DEBUG and logging."""

    ERROR_SCRIPT = """
import django
django.setup()
from django.core.handlers.exception import response_for_exception
from django.test import RequestFactory
try:
    raise RuntimeError("broken page")
except RuntimeError as error:
    response_for_exception(RequestFactory().get("/broken"), error)
"""

    def run_python(self, *args, **env):
        return subprocess.run(
            [sys.executable, *args],
            cwd=settings.BASE_DIR,
            env={
                "PATH": os.environ["PATH"],
                "DJANGO_SETTINGS_MODULE": "core.settings",
                "ALLOWED_HOSTS": "testserver",
                "SENTRY_DSN": "",
                **env,
            },
            capture_output=True,
            text=True,
        )

    def test_needs_a_secret_key_unless_debug_is_on(self):
        for env, starts in (
            ({"DEBUG": "False", "SECRET_KEY": ""}, False),
            ({"DEBUG": "False", "SECRET_KEY": "django-insecure-CHANGE_ME"}, False),
            ({"DEBUG": "False", "SECRET_KEY": "a-real-one"}, True),
            ({"DEBUG": "True"}, True),
        ):
            with self.subTest(env=env):
                result = self.run_python("-c", "import core.settings", **env)
                self.assertEqual(result.returncode == 0, starts, result.stderr)
                self.assertEqual("Set SECRET_KEY" in result.stderr, not starts)

    def test_errors_reach_the_console_once(self):
        for debug in ("False", "True"):
            with self.subTest(debug=debug):
                result = self.run_python(
                    "-c", self.ERROR_SCRIPT, DEBUG=debug, SECRET_KEY="a-real-one"
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                message = "RuntimeError: broken page"
                self.assertEqual(result.stderr.count(message), 1, result.stderr)
