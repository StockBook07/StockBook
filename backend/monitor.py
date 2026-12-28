"""Health & threat checks for Stockbook, with email alerts.

Each check returns (name, issues). An issue is a dict:
    key      unique id (the same problem keeps the same key, so it is emailed once per `repeat_hours`)
    level    "warning" or "critical"
    title    one line, e.g. "Disk almost full"
    detail   what was found
    action   what to do about it
"""
import shutil
import smtplib
import socket
import ssl
import time
from email.message import EmailMessage
from email.utils import formatdate, make_msgid
from pathlib import Path
from typing import List, Optional, Tuple

GB = 1024 ** 3
BACKUP_FIRST = "Download a full backup now (Settings → Backups → Download full backup) and keep it on your computer."


def issue(key, level, title, detail, action=BACKUP_FIRST, repeat_hours=12):
    return {"key": key, "level": level, "title": title, "detail": detail, "action": action, "repeat_hours": repeat_hours}


def _size(n: float) -> str:
    return f"{n / GB:.1f} GB" if n >= GB else f"{n / 1024 ** 2:.0f} MB"


def check_disk(path: Path) -> Tuple[str, list]:
    try:
        u = shutil.disk_usage(str(path))
    except OSError as e:
        return "Disk space", [issue("disk-error", "critical", "Cannot read the disk", str(e))]
    free_pct = u.free * 100 / u.total if u.total else 100
    detail = f"{_size(u.free)} free of {_size(u.total)} ({free_pct:.0f}%)."
    if free_pct < 3 or u.free < 300 * 1024 ** 2:
        return "Disk space", [issue("disk-critical", "critical", "Disk is full — new entries and backups may fail", detail,
                                    BACKUP_FIRST + " Then delete old files or make the disk bigger.", 6)]
    if free_pct < 10 or u.free < GB:
        return "Disk space", [issue("disk-low", "warning", "Disk almost full", detail,
                                    BACKUP_FIRST + " Then delete old files or make the disk bigger.")]
    return "Disk space", []


def check_memory() -> Tuple[str, list]:
    try:
        info = {}
        for line in Path("/proc/meminfo").read_text().splitlines():
            k, v = line.split(":", 1)
            info[k] = int(v.split()[0]) * 1024
        total, avail = info["MemTotal"], info.get("MemAvailable", info.get("MemFree", 0))
    except (OSError, KeyError, ValueError):
        return "Memory", []  # not Linux: nothing to check
    pct = avail * 100 / total if total else 100
    if pct < 5:
        return "Memory", [issue("memory-low", "warning", "Server memory almost used up",
                                f"Only {_size(avail)} of {_size(total)} free ({pct:.0f}%). The app may slow down or restart.",
                                "Restart the server from the Oracle console if the app is slow. " + BACKUP_FIRST)]
    return "Memory", []


def check_backups(status: dict, last_download: str, db_age_days: float, now: Optional[float] = None) -> Tuple[str, list]:
    """status: backup.read_status(); last_download: ISO time of the last full-backup download (or '')."""
    now = now or time.time()
    out = []
    when = _parse_time(status.get("time")) if status else None
    if when is None:
        if db_age_days > 2:
            out.append(issue("backup-none", "warning", "No automatic backup found",
                             "The server has no record of a daily backup.", BACKUP_FIRST))
    elif now - when > 30 * 3600:
        out.append(issue("backup-stale", "warning", "Daily backup did not run",
                         f"The last automatic backup was {int((now - when) // 3600)} hours ago.", BACKUP_FIRST))
    if status and status.get("extra_ok") is False:
        out.append(issue("backup-extra", "warning", "Backup copy to the second drive failed",
                         status.get("extra_error") or "The extra backup folder could not be written.", BACKUP_FIRST))
    got = _parse_time(last_download)
    if db_age_days > 7 and (got is None or now - got > 7 * 86400):
        days = "never" if got is None else f"{int((now - got) // 86400)} days ago"
        out.append(issue("backup-offsite", "warning", "No backup on your own computer for over a week",
                         f"A full backup was last downloaded: {days}. If the server is lost, its own backups are lost with it.",
                         BACKUP_FIRST, repeat_hours=72))
    return "Backups", out


def check_gmail_backup(on: bool, last_ok: str, error: str, now: Optional[float] = None) -> Tuple[str, list]:
    now = now or time.time()
    if not on:
        return "Gmail backup", []
    got = _parse_time(last_ok)
    if got is None and not error:
        return "Gmail backup", []  # just switched on: the first one is on its way
    if got is None or now - got > 18 * 3600:  # it runs every 12 hours
        when = "never" if got is None else f"{int((now - got) // 3600)} hours ago"
        return "Gmail backup", [issue("gmail-backup", "warning", "The Gmail backup is not working",
                                      f"Last good Gmail backup: {when}." + (f" Error: {error}" if error else ""),
                                      "Open Settings → Gmail backup and tap Back up now. " + BACKUP_FIRST, 24)]
    return "Gmail backup", []


def check_every_shop_backup(states: list, broken: list) -> Tuple[str, list]:
    """states: (shop name, backup.state()) for every shop that is not deleted; broken: shops whose backup
    password must be set again. A failed nightly backup is reported at once, not only after 30 hours."""
    out = []
    failed = [n for n, s in states if s == "failed"]
    unseen = [n for n, s in states if s == "unverifiable"]
    if failed:
        out.append(issue("backup-failed", "critical", "Nightly backup failed",
                         "The last nightly backup did not work for: " + ", ".join(failed) + ".",
                         "Open Stockbook Master → Security to see which shop. " + BACKUP_FIRST, 12))
    if unseen:
        out.append(issue("backup-unverifiable", "warning", "Backup file not found",
                         "A backup was reported, but its file can't be found for: " + ", ".join(unseen) + ".",
                         BACKUP_FIRST, 24))
    if broken:
        out.append(issue("backup-password-reset", "warning", "Backup password must be set again",
                         "New backups are going out without their password lock for: " + ", ".join(broken) + ".",
                         "Open Settings → Backup password in that shop and set it again.", 72))
    return "Every shop's backup", out


OFFSITE_FREE_BYTES = 10 * 1024 ** 3


OFFSITE_PROBLEMS = {
    "unreadable": ("Off-site backup status can't be read",
                   "The status file is there, but Stockbook may not read it, so failures would go unseen.",
                   "Ask for help: the off-site status folder must stay readable by the app (owner root, group stockbook)."),
    "damaged": ("Off-site backup status is damaged",
                "The status file can't be understood, so it is not known whether the last off-site backup worked.",
                "Open the server and run: sudo bash offsite-backup.sh run. " + BACKUP_FIRST),
    "missing": ("Off-site backup status is missing",
                "The off-site backup was set up here before, but its status file is gone: it is not known whether it still runs.",
                "Open the server and run: sudo bash offsite-backup.sh status (and run). " + BACKUP_FIRST),
}


def check_offsite(status: dict, now: Optional[float] = None) -> Tuple[str, list]:
    """status: offsite_status.json written by server-setup/offsite-backup.sh ({} = off-site backup never set up
    here; {"_state": ...} = set up, but its status can't be used: unreadable, damaged or missing)."""
    if not status:
        return "Off-site backup", []
    if status.get("_state"):
        title, detail, action = OFFSITE_PROBLEMS.get(status["_state"], OFFSITE_PROBLEMS["damaged"])
        return "Off-site backup", [issue("offsite-" + status["_state"], "warning", title, detail, action, 24)]
    now = now or time.time()
    got = _parse_time(status.get("last_ok"))
    if not status.get("ok"):
        return "Off-site backup", [issue("offsite-failed", "critical", "Off-site backup failed",
                                         "Last try: " + (status.get("message") or "unknown error") + ".",
                                         "Open the server and run: sudo bash offsite-backup.sh run. " + BACKUP_FIRST, 12)]
    if got is None or now - got > 36 * 3600:
        hours = "never" if got is None else f"{int((now - got) // 3600)} hours ago"
        return "Off-site backup", [issue("offsite-stale", "warning", "Off-site backup did not run",
                                         f"Last good off-site backup: {hours}.", BACKUP_FIRST, 24)]
    # The bucket keeps 31 nightly copies. The free Oracle storage is 10 GB standard (+10 GB archive):
    # warn well before 31 copies of today's size would pass the free 10 GB.
    size = int(status.get("bytes") or 0)
    if size * 31 > OFFSITE_FREE_BYTES * 0.8:
        return "Off-site backup", [issue("offsite-space", "warning", "Off-site storage is getting full",
                                         f"Each copy is {size // (1024 * 1024)} MB; 31 copies need about "
                                         f"{size * 31 // (1024 ** 3)} GB of the free 10 GB.",
                                         "Ask for help to keep fewer days or move old copies to archive storage, "
                                         "before Oracle charges anything.", 72)]
    return "Off-site backup", []


def check_database(conn) -> Tuple[str, list]:
    try:
        res = [r[0] for r in conn.execute("PRAGMA quick_check").fetchall()]
    except Exception as e:
        return "Database health", [issue("db-error", "critical", "Database cannot be checked", str(e))]
    if res != ["ok"]:
        return "Database health", [issue("db-corrupt", "critical", "Database damage found",
                                         "; ".join(res[:5]),
                                         "Do not delete anything. Download a full backup now, then restore the most recent good backup "
                                         "(Settings → Backups).", 6)]
    return "Database health", []


def check_database_updates(refused: list) -> Tuple[str, list]:
    """refused: (shop, reason) whose database could not be brought to the newest version."""
    if not refused:
        return "Database update", []
    return "Database update", [issue("db-not-updated", "critical", "A database could not be updated",
                                     "; ".join(f"{name}: {why}" for name, why in refused[:5]),
                                     "Nothing was changed in it and the shop can still work. Do not delete anything. Download a full "
                                     "backup now and ask for help: docs/DATABASE_UPDATE_RECOVERY.md has the steps.", 6)]


def check_certificate(host: str, now: Optional[float] = None) -> Tuple[str, list]:
    """Days until the https certificate of the site runs out (Caddy renews it by itself; this warns if that fails)."""
    host = (host or "").strip().lower()
    if not host or host in ("localhost",) or host.replace(".", "").isdigit() or ":" in host:
        return "HTTPS certificate", []
    try:
        ctx = ssl.create_default_context()
        with socket.create_connection((host, 443), timeout=10) as sock:
            with ctx.wrap_socket(sock, server_hostname=host) as tls:
                cert = tls.getpeercert()
        left = (ssl.cert_time_to_seconds(cert["notAfter"]) - (now or time.time())) / 86400
    except ssl.SSLCertVerificationError as e:
        return "HTTPS certificate", [issue("cert-invalid", "critical", "HTTPS certificate is not valid",
                                           f"{host}: {e.verify_message or e}",
                                           "Phones will show a security warning. Restart Caddy on the server: sudo systemctl restart caddy")]
    except Exception:
        return "HTTPS certificate", []  # could not reach it from here: not a sign of a problem by itself
    if left < 5:
        return "HTTPS certificate", [issue("cert-expiring", "critical", "HTTPS certificate runs out in a few days",
                                           f"{host}: {max(0, left):.0f} days left.",
                                           "Restart Caddy on the server: sudo systemctl restart caddy", 12)]
    if left < 14:
        return "HTTPS certificate", [issue("cert-soon", "warning", "HTTPS certificate is not being renewed",
                                           f"{host}: {left:.0f} days left (it normally renews 30 days before).",
                                           "Restart Caddy on the server: sudo systemctl restart caddy", 24)]
    return "HTTPS certificate", []


def _fetch(url: str, timeout: int = 12, method: str = "GET") -> Tuple[int, bytes]:
    """(HTTP status, first bytes). Raises OSError when the address can't be reached at all."""
    import urllib.error
    import urllib.request
    req = urllib.request.Request(url, method=method, headers={"User-Agent": "Stockbook-health-check"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, (r.read(4096) if method == "GET" else b"")
    except urllib.error.HTTPError as e:
        return e.code, b""


def check_website(host: str) -> Tuple[str, list]:
    """The site as phones see it (through the internet address and Caddy): the page and the API answer."""
    host = (host or "").strip().lower()
    if not host or host in ("localhost",) or host.replace(".", "").isdigit() or ":" in host:
        return "Website", []
    try:
        page, html = _fetch(f"https://{host}/")
        api, _ = _fetch(f"https://{host}/api/health")
    except Exception:
        return "Website", []  # not reachable from the server itself (some home routers): not a sign of a problem by itself
    if page >= 400 or api >= 400:
        return "Website", [issue("website-down", "critical", "The website is not answering properly",
                                 f"https://{host}/ answered {page}, the app's API answered {api}.",
                                 "Restart Caddy and Stockbook on the server: sudo systemctl restart caddy stockbook", 3)]
    if b"Stockbook" not in html and b"root" not in html:
        return "Website", [issue("website-wrong", "warning", "The website shows a different page",
                                 f"https://{host}/ did not show Stockbook.", "Check the server's Caddy settings.", 12)]
    return "Website", []


ANDROID_RELEASE = "https://github.com/StockBook07/StockBook/releases/download/apk-latest/"


def check_android_app(release: str = ANDROID_RELEASE, local: Optional[dict] = None, problem: Optional[str] = "") -> Tuple[str, list]:
    """The phone app's update files. Phones download new versions from this server's own copy
    (local); GitHub's release is the fallback while the repository is public.
    problem: why the server couldn't copy the app (None = no app built yet: nothing to warn about)."""
    if local:
        return "Phone app updates", []
    try:
        status, data = _fetch(release + "version.json")
        apk, _ = _fetch(release + "Stockbook.apk", method="HEAD")
    except Exception:
        return "Phone app updates", []  # no internet from the server right now: the other checks show that
    if status == 200 and apk < 400:
        try:
            import json
            json.loads(data.decode("utf-8", "replace"))
            return "Phone app updates", []
        except ValueError:
            pass
    if problem is None:
        return "Phone app updates", []
    return "Phone app updates", [issue("android-update", "warning", "Phone app updates are not available",
                                       (problem + ". " if problem else "")
                                       + "Phones keep working, but they won't get new versions.",
                                       "Settings → Update Stockbook → Check again (if GitHub asks for a key, add it there). "
                                       "If that doesn't help: GitHub → Actions → Build Stockbook APK → Run workflow.", 24)]


def check_logins(failures: list, now: Optional[float] = None) -> Tuple[str, list]:
    """failures: [(time, address, username)] of wrong passwords."""
    now = now or time.time()
    recent = [f for f in failures if now - f[0] < 3600]
    if len(recent) < 20:
        return "Login attacks", []
    addrs = {}
    for _, a, _u in recent:
        addrs[a] = addrs.get(a, 0) + 1
    names = sorted({u for _, _a, u in recent if u})[:8]
    top = ", ".join(f"{a} ({n})" for a, n in sorted(addrs.items(), key=lambda x: -x[1])[:5])
    level = "critical" if len(recent) >= 100 else "warning"
    return "Login attacks", [issue("login-attack", level, "Someone is trying to guess passwords",
                                   f"{len(recent)} wrong passwords in the last hour from {len(addrs)} address(es): {top}. "
                                   f"Usernames tried: {', '.join(names) or '-'}.",
                                   "Make sure every admin password is long and not easy to guess (Settings → Team accounts). "
                                   "Logins are already blocked for a while after too many wrong tries. " + BACKUP_FIRST, 6)]


def check_errors(errors: list, now: Optional[float] = None) -> Tuple[str, list]:
    """errors: [time] of server errors (HTTP 500)."""
    now = now or time.time()
    n = sum(1 for t in errors if now - t < 3600)
    if n >= 20:
        return "Server errors", [issue("server-errors", "warning", "The app is hitting errors",
                                       f"{n} server errors in the last hour.",
                                       "Try Settings → Update now; if it continues, restart the server. " + BACKUP_FIRST)]
    return "Server errors", []


def compare_counts(before: dict, now: dict) -> list:
    """Big drops in the number of medicines / suppliers / users since the last check."""
    out = []
    labels = {"medicines": "medicines", "suppliers": "suppliers", "users": "logins"}
    for k, label in labels.items():
        a, b = int(before.get(k) or 0), int(now.get(k) or 0)
        lost = a - b
        if (k == "users" and lost >= 2) or (k != "users" and lost >= 50 and lost >= a * 0.2):
            out.append(issue(f"data-drop-{k}-{b}", "critical", f"Many {label} disappeared",
                             f"{label.title()}: {a:,} → {b:,} since the last check (10–15 minutes ago).",
                             "If you did not delete these yourself, someone may have access to an admin login: change the admin "
                             "passwords now, then restore the latest backup (Settings → Backups).", 24 * 365))
    return out


def compare_admins(before: dict, now: dict) -> list:
    """before/now: {user_id: {"name", "username", "v"}} of admin logins (v changes when the password changes)."""
    out = []
    if not before:
        return out
    for uid, a in now.items():
        if uid not in before:
            out.append(issue(f"admin-new-{uid}", "critical", "A new admin login was added",
                             f"{a['name']} ({a['username']}) can now see and change everything.",
                             "If this was not you, delete that login (Settings → Team accounts) and change your password now.", 24 * 365))
        elif str(a.get("v")) != str(before[uid].get("v")):
            out.append(issue(f"admin-pw-{uid}-{a.get('v')}", "warning", "An admin password was changed",
                             f"The password of {a['name']} ({a['username']}) was changed.",
                             "If this was not you, change it back now (Settings → Team accounts).", 24 * 365))
    for uid, a in before.items():
        if uid not in now:
            out.append(issue(f"admin-gone-{uid}", "warning", "An admin login was removed",
                             f"{a['name']} ({a['username']}) is no longer an admin.",
                             "If this was not you, check Settings → Team accounts.", 24 * 365))
    return out


def _parse_time(text) -> Optional[float]:
    if not text:
        return None
    from datetime import datetime
    try:
        d = datetime.fromisoformat(str(text).replace("Z", "+00:00"))
        return d.timestamp()
    except ValueError:
        return None


# ---------- Email ----------
def check_alert_email(st: dict, now: Optional[float] = None) -> Tuple[str, list]:
    """Can alert emails be sent? Shown on screen (Settings, Master), never emailed: email is what is broken."""
    if not (st.get("alert_email") and st.get("smtp_host")):
        return "Alert emails", []
    if st.get("alert_check_ok") == "0":
        return "Alert emails", [issue("alert-email-login", "critical", "Alert emails can't be sent",
                                      "The mail login check failed: " + (st.get("alert_check_error") or "unknown error")[:200],
                                      "If the login was refused: save the current Gmail app password (Team accounts → Gmail "
                                      "app password), then press Test. If the mail server can't be reached: check the "
                                      "server's internet.", 24)]
    t = _parse_time(st.get("alert_check_at"))
    if t and (now or time.time()) - t > 48 * 3600:
        return "Alert emails", [issue("alert-email-unchecked", "warning", "Alert email login not checked lately",
                                      f"Last check {int(((now or time.time()) - t) // 3600)} hours ago (it should be daily).",
                                      "Stockbook Master → Server → Health & alerts (Settings → Health & alerts if Master is not set up) → Check login. If it stays, ask for help.", 24)]
    if st.get("monitor_email_error"):
        return "Alert emails", [issue("alert-email-failed", "critical", "The last alert email could not be sent",
                                      st["monitor_email_error"][:200],
                                      "Stockbook Master → Server → Health & alerts (Settings → Health & alerts if Master is not set up): press Send test email. If it fails, save the Gmail app password again "
                                      "(shop Settings → Team accounts → Gmail app password).", 24)]
    return "Alert emails", []


def check_login(cfg: dict):
    """Only signs in to the mail server (sends nothing). Raises when the login is refused or can't be made."""
    server = _connect(cfg)
    try:
        if not (cfg.get("user") and cfg.get("password")):
            raise RuntimeError("No mail login (address and app password) is saved")
        try:
            server.login(cfg["user"].strip(), cfg["password"])
        except (smtplib.SMTPAuthenticationError, smtplib.SMTPServerDisconnected) as e:
            raise RuntimeError("The mail server refused the saved address and app password "
                               "(an old or removed Gmail app password?)") from e
    finally:
        try:
            server.quit()
        except Exception:
            pass


def _connect(cfg: dict):
    host, port = (cfg.get("host") or "").strip(), int(cfg.get("port") or 587)
    if not host:
        raise ValueError("Email settings are not complete")
    ctx = ssl.create_default_context()
    if port == 465:
        return smtplib.SMTP_SSL(host, port, timeout=20, context=ctx)
    server = smtplib.SMTP(host, port, timeout=20)
    server.ehlo()
    server.starttls(context=ctx)
    server.ehlo()
    return server


def send_email(cfg: dict, subject: str, body: str):
    """cfg: host, port, user, password, to. Port 465 = SSL, otherwise STARTTLS (587). Raises on failure."""
    host, port = (cfg.get("host") or "").strip(), int(cfg.get("port") or 587)
    to = [a.strip() for a in (cfg.get("to") or "").replace(";", ",").split(",") if a.strip()]
    if not host or not to:
        raise ValueError("Email settings are not complete")
    sender = (cfg.get("user") or "").strip() or to[0]
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = subject, f"Stockbook <{sender}>", ", ".join(to)
    msg["Date"], msg["Message-ID"] = formatdate(localtime=True), make_msgid(domain="stockbook")
    msg.set_content(body)
    ctx = ssl.create_default_context()
    if port == 465:
        server = smtplib.SMTP_SSL(host, port, timeout=20, context=ctx)
    else:
        server = smtplib.SMTP(host, port, timeout=20)
    try:
        if port != 465:
            server.ehlo()
            server.starttls(context=ctx)
            server.ehlo()
        if cfg.get("user") and cfg.get("password"):
            server.login(cfg["user"].strip(), cfg["password"])
        server.send_message(msg)
    finally:
        try:
            server.quit()
        except Exception:
            pass


def alert_email(issues: List[dict], site: str) -> Tuple[str, str]:
    worst = "critical" if any(i["level"] == "critical" for i in issues) else "warning"
    first = issues[0]["title"]
    more = f" (+{len(issues) - 1} more)" if len(issues) > 1 else ""
    subject = f"{'URGENT — ' if worst == 'critical' else ''}Stockbook alert: {first}{more}"
    lines = ["Stockbook found something that needs your attention.", ""]
    for n, i in enumerate(issues, 1):
        lines += [f"{n}. {'[URGENT] ' if i['level'] == 'critical' else ''}{i['title']}",
                  f"   {i['detail']}", f"   What to do: {i['action']}", ""]
    if site:
        lines += [f"Open Stockbook: https://{site}/settings", ""]
    lines += ["— Stockbook checks itself every 15 minutes. You get each alert again after a while if it is not fixed.",
              f"Sent {time.strftime('%d %b %Y %H:%M')}."]
    return subject, "\n".join(lines)

