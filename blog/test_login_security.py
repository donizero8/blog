from datetime import timedelta

from axes.models import AccessAttempt, AccessFailureLog, AccessLog
from django.contrib.auth.models import Permission, User
from django.core.management import call_command
from django.test import Client, TestCase, override_settings
from django.utils import timezone


@override_settings(TRUST_NGINX_CLIENT_IP=False,
                   PASSWORD_HASHERS=["django.contrib.auth.hashers.MD5PasswordHasher"])
class LoginSecurityTests(TestCase):
    url = "/admin/login/"
    ip = "192.0.2.1"
    notice = "Terlalu banyak percobaan masuk."

    @classmethod
    def setUpTestData(cls):
        cls.owner = User.objects.create_superuser("owner", password="test-only")
        cls.staff = User.objects.create_user("staff", password="test-only", is_staff=True)

    def login(self, username="owner", password="wrong", ip=None, **headers):
        return Client().post(self.url, {"username": username, "password": password},
                             REMOTE_ADDR=ip or self.ip, **headers)

    def test_lockout_scope_notice_and_expiry(self):
        for n in range(4):
            self.assertNotContains(self.login(HTTP_USER_AGENT=f"Browser {n}"), self.notice)
        response = self.login()
        self.assertContains(response, self.notice, status_code=429)
        self.assertContains(response, 'role="alert"', count=1, status_code=429)
        self.assertContains(response, 'name="password"', status_code=429)
        attempt = AccessAttempt.objects.get()
        self.assertNotIn("wrong", attempt.post_data)
        self.assertEqual(self.login(password="test-only", ip="192.0.2.2").status_code, 302)
        self.assertEqual(self.login("staff", "test-only").status_code, 302)
        self.assertEqual(self.login(password="test-only", HTTP_X_REAL_IP="192.0.2.4",
                                    HTTP_X_FORWARDED_FOR="192.0.2.4").status_code, 429)
        self.assertEqual(AccessAttempt.objects.get().attempt_time, attempt.attempt_time)
        AccessAttempt.objects.update(attempt_time=timezone.now() - timedelta(minutes=14))
        self.assertEqual(self.login(password="test-only").status_code, 429)
        AccessAttempt.objects.update(attempt_time=timezone.now() - timedelta(minutes=16))
        self.assertEqual(self.login(password="test-only").status_code, 302)

    def test_reset_and_manual_unlock_keep_history(self):
        self.login()
        self.assertEqual(self.login(password="test-only").status_code, 302)
        self.assertFalse(AccessAttempt.objects.exists())
        for _ in range(5):
            self.login()
        self.login("staff")
        call_command("axes_reset_ip_username", self.ip, "owner")
        self.assertEqual(AccessAttempt.objects.get().username, "staff")
        self.assertEqual(AccessFailureLog.objects.count(), 7)
        self.assertEqual(self.login(password="test-only").status_code, 302)

    @override_settings(TRUST_NGINX_CLIENT_IP=True)
    def test_proxy_address(self):
        self.login(HTTP_X_REAL_IP="192.0.2.55", HTTP_X_FORWARDED_FOR="192.0.2.33")
        self.assertEqual(AccessAttempt.objects.get().ip_address, "192.0.2.55")
        self.assertEqual(self.login(HTTP_X_REAL_IP="invalid").status_code, 400)

    def test_retention_preserves_recent_logs_and_active_blocks(self):
        self.login(password="test-only")
        self.login()
        for model in (AccessLog, AccessFailureLog):
            model.objects.update(attempt_time=timezone.now() - timedelta(days=91))
        self.login(password="test-only")
        for _ in range(5):
            self.login()
        call_command("prune_login_history")
        self.assertEqual(AccessLog.objects.count(), 1)
        self.assertEqual(AccessFailureLog.objects.count(), 5)
        self.assertEqual(self.login(password="test-only").status_code, 429)

    def test_history_restricted_even_with_permissions(self):
        self.staff.user_permissions.add(*Permission.objects.filter(content_type__app_label="axes"))
        for user, status in ((self.staff, 403), (self.owner, 200)):
            self.client.force_login(user)
            for model in (AccessLog, AccessAttempt, AccessFailureLog):
                url = f"/admin/axes/{model._meta.model_name}/"
                self.assertEqual(self.client.get(url).status_code, status)
