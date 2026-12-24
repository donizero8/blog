import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from deploy.host_checks import MARKER, check_nginx, main, read_crontab, update_crontab


class DeploymentTests(unittest.TestCase):
    domain = "example.com"
    nginx = Path("deploy/nginx-host.conf.example").read_text().replace("listen 80;", "listen 443 ssl;")
    template = Path("deploy/login-history.cron").read_text()

    def test_https_site_and_route(self):
        check_nginx(self.nginx, self.domain)
        check_nginx(self.nginx.replace("location / {", "location /media/ { return 404; }\n location / {"),
                    self.domain)
        for config in (
            self.nginx.replace("443", "80"),
            self.nginx.replace("$remote_addr", "$http_x_real_ip"),
            self.nginx.replace("X-Real-IP", "Other"),
            self.nginx.replace("8080", "8000"),
            self.nginx.replace("location /", "location /other"),
            self.nginx.replace(self.domain, "other.example") + self.nginx.replace("X-Real-IP", "Other"),
        ):
            with self.subTest(config=config), self.assertRaises(SystemExit):
                check_nginx(config, self.domain)

    def test_preserve_jobs_and_change_schedule_once(self):
        original = "# backup\n0 2 * * * /opt/backup\n"
        first = update_crontab(original, self.template, "/srv/my blog")
        self.assertTrue(first.startswith(original))
        self.assertIn("cd '/srv/my blog'", first)
        self.assertEqual(first, update_crontab(first, self.template, "/srv/my blog"))
        changed = update_crontab(first, self.template.replace("15 3", "30 1"), "/opt/blog")
        self.assertEqual(changed.count(MARKER), 1)
        self.assertIn("30 1 * * * cd /opt/blog", changed)
        self.assertNotIn("/srv/my blog", changed)

    def test_manual_job_conflict(self):
        with self.assertRaises(SystemExit):
            update_crontab("0 1 * * * python manage.py prune_login_history", self.template, "/srv/blog")

    @patch("deploy.host_checks.subprocess.run")
    def test_read_errors_are_not_empty_crontabs(self, run):
        run.return_value = subprocess.CompletedProcess([], 1, "", "no crontab for deploy\n")
        self.assertEqual(read_crontab(), "")
        run.return_value = subprocess.CompletedProcess([], 1, "", "permission denied")
        with self.assertRaises(SystemExit):
            read_crontab()

    @patch("sys.argv", ["host_checks.py", "sync"])
    @patch("deploy.host_checks.subprocess.run")
    @patch("deploy.host_checks.read_crontab")
    def test_sync_and_repeat(self, read, run):
        expected = update_crontab("", self.template, str(Path.cwd()))
        read.side_effect = ["", expected, expected]
        main()
        main()
        run.assert_called_once_with(["crontab", "-"], input=expected, text=True, check=True)
