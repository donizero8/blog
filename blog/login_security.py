from ipaddress import ip_address

from axes.handlers.database import AxesDatabaseHandler
from django.conf import settings
from django.core.exceptions import SuspiciousOperation


def client_ip(request):
    # Only production's private web service sits behind the two Nginx proxies.
    if not request.path and not request.META.get("REMOTE_ADDR"):
        return None  # Programmatic login without an HTTP client.
    key = "HTTP_X_REAL_IP" if settings.TRUST_NGINX_CLIENT_IP else "REMOTE_ADDR"
    try:
        return str(ip_address(request.META.get(key)))
    except ValueError as exc:
        raise SuspiciousOperation("Missing or invalid login client IP") from exc


def lockout_response(request, original_response, credentials):
    # Django has already rendered the bound login form, CSRF token and safe next URL.
    original_response.status_code = 429
    return original_response


class LoginHandler(AxesDatabaseHandler):
    def user_login_failed(self, sender, credentials, request=None, **kwargs):
        # Axes stores separate counters per user agent. A single row keeps the
        # full 15-minute lock even when earlier failures used another browser.
        if request is not None:
            request.axes_user_agent = ""
        return super().user_login_failed(sender, credentials, request, **kwargs)

    def remove_out_of_limit_failure_logs(self, *, username, limit=None):
        # The daily retention job replaces Axes' per-username count limit.
        return 0
