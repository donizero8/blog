"""Check the Droplet before rollout and manage only this project's cron entry."""

import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

MARKER = "# donysnotebook:login-history"


def check_nginx(config, domain):
    # Match the host layout in nginx-host.conf.example, with TLS added by Certbot.
    # Extract the root location separately so headers from other routes cannot pass.
    config = re.sub(r"(?m)#.*$", "", config)
    for server in re.split(r"(?m)^\s*server\s*\{", config)[1:]:
        locations = re.findall(r"\blocation\s+/\s*\{([^{}]*)\}", server)
        directives = re.sub(r"\{[^{}]*\}", "", server).split("}", 1)[0]
        names = re.findall(r"\bserver_name\s+([^;]+);", directives)
        if not any(domain in name.split() for name in names):
            continue
        if not re.search(r"\blisten\s+(?:[^;\s]+:)?443\b", directives):
            continue
        for route in locations:
            if not re.search(r"\bproxy_pass\s+http://127\.0\.0\.1:8080/?;", route):
                continue
            headers = re.findall(r"\bproxy_set_header\s+X-Real-IP\s+([^;]+);", route, re.I)
            if [value.strip() for value in headers] == ["$remote_addr"]:
                return
    raise SystemExit("Periksa Nginx HTTPS untuk domain ini, proxy_pass dan X-Real-IP $remote_addr.")


def read_crontab():
    result = subprocess.run(["crontab", "-l"], capture_output=True, text=True,
                            env={**os.environ, "LC_ALL": "C"})
    if result.returncode == 0:
        return result.stdout
    if result.returncode == 1 and result.stderr.startswith("no crontab for "):
        return ""
    raise SystemExit("Gagal membaca crontab pengguna deployment. Jadwal tidak diubah.")


def update_crontab(current, template, project):
    if any(c in project for c in "%\r\n"):
        raise SystemExit("PROJECT_PATH tidak aman untuk crontab.")
    jobs = [line.strip() for line in template.splitlines()
            if line.strip() and not line.lstrip().startswith("#")]
    if len(jobs) != 1 or "@PROJECT_PATH@" not in jobs[0] or "%" in jobs[0]:
        raise SystemExit("Template cron Axes tidak valid.")
    job = jobs[0].replace("@PROJECT_PATH@", shlex.quote(project))
    keep = []
    for line in current.splitlines():
        if line.rstrip().endswith(MARKER) or line.strip() == job:
            continue
        if not line.lstrip().startswith("#") and "manage.py prune_login_history" in line:
            raise SystemExit("Jadwal Axes manual ditemukan. Periksa agar tidak ada duplikasi.")
        keep.append(line)
    return "\n".join([*keep, f"{job} {MARKER}", ""])


def main():
    if sys.argv[1] == "check":
        check_nginx(sys.stdin.read(), sys.argv[2])
    template = Path("deploy/login-history.cron").read_text()
    current = read_crontab()
    updated = update_crontab(current, template, str(Path.cwd()))
    if sys.argv[1] == "sync" and updated != current:
        subprocess.run(["crontab", "-"], input=updated, text=True, check=True)
        if read_crontab() != updated:
            raise SystemExit("Verifikasi jadwal Axes gagal.")
        print("Jadwal Axes diperbarui.")


if __name__ == "__main__":
    main()
