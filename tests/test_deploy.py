import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch
from tempfile import TemporaryDirectory

from deploy import host_checks
from deploy.host_checks import MARKER, check_nginx, main, read_crontab, update_crontab


class DeploymentTests(unittest.TestCase):
    domain = "example.com"
    nginx = Path("deploy/nginx-host.conf.example").read_text().replace("listen 80;", "listen 443 ssl;")
    template = Path("deploy/login-history.cron").read_text()

    def test_unprivileged_deploy_reads_enabled_site_without_sudo(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "nginx.conf").write_text("http { include sites-enabled/*; }")
            (root / "sites-enabled").mkdir()
            (root / "sites-enabled/blog").symlink_to(root / "blog")
            (root / "blog").write_text(self.nginx)
            with patch("deploy.host_checks.subprocess.run") as run:
                check_nginx(host_checks.read_host_config(root), self.domain)
                run.assert_not_called()
            (root / "nginx.conf").write_text("http { # include sites-enabled/*;\n}")
            with self.assertRaises(SystemExit):
                check_nginx(host_checks.read_host_config(root), self.domain)

    @patch("sys.argv", ["host_checks.py", "check", "example.com"])
    @patch("deploy.host_checks.os.geteuid", return_value=1000)
    @patch("deploy.host_checks.subprocess.run")
    def test_check_as_deploy_user(self, run, uid):
        run.return_value = subprocess.CompletedProcess([], 0, "", "")
        with patch("deploy.host_checks.read_host_config", return_value=self.nginx):
            main()
        run.assert_called_once()
        self.assertEqual(run.call_args.args[0], ["crontab", "-l"])

    def test_missing_input_reports_read_error(self):
        with self.assertRaisesRegex(SystemExit, "kosong"):
            check_nginx("", self.domain)

    @patch("pathlib.Path.read_text", side_effect=PermissionError("denied"))
    def test_denied_config_identifies_access_problem(self, read):
        with self.assertRaisesRegex(SystemExit, "membaca"):
            host_checks.read_host_config()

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
