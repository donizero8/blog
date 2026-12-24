"""Check the Droplet before rollout and manage only this project's cron entry."""

import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

MARKER = "# donysnotebook:login-history"


def read_host_config(root=Path("/etc/nginx")):
    # Ubuntu's enabled vhosts are normally readable without TLS private key access.
    path = root / "nginx.conf"
    try:
        main_config = path.read_text()
        parts = [main_config]
        directives = re.sub(r"(?m)#.*$", "", main_config)
        for include in re.findall(r"\binclude\s+([^;\s]+)\s*;", directives):
            pattern = root / include.strip("'\"")
            if pattern.parent not in (root / "sites-enabled", root / "conf.d"):
                continue
            for path in sorted(pattern.parent.glob(pattern.name)):
                if not path.name.startswith("."):
                    parts.append(path.read_text())
    except OSError as exc:
        raise SystemExit(f"Gagal membaca konfigurasi Nginx {path}: {exc}") from exc
    if len(parts) == 1 and not re.search(r"\bserver\s*\{", directives):
        raise SystemExit("Tidak ada konfigurasi situs Nginx yang terbaca. Periksa include dan izin baca.")
    return "\n".join(parts)


def check_nginx(config, domain):
    if not config.strip():
        raise SystemExit("Konfigurasi Nginx kosong. Periksa akses baca pengguna deployment.")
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
        if os.geteuid() == 0:
            result = subprocess.run(["/usr/sbin/nginx", "-T"], stdout=subprocess.PIPE, text=True)
            if result.returncode:
                raise SystemExit("Pemeriksaan nginx -T gagal. Lihat kesalahan Nginx di atas.")
            config = result.stdout
        else:
            config = read_host_config()
        check_nginx(config, sys.argv[2])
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
