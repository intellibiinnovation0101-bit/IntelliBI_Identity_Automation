"""A read-only check of one machine's IntelliBI sign-in set-up. Prints OK / WARN / FAIL lines; changes nothing; never prints a secret.

    python tools/check_setup.py                                   the identity service itself
    python tools/check_setup.py --app sales=<counsellor_app folder> --app hr=<hrintel_app folder> --app ops=<operations_app folder>

Identity: signing key present and not readable by others (Linux/Mac), client secrets for every enabled application, public key file,
certificate and its days left, a recent backup, apps listed. Each application: sso.json state (off / shadow / enforce / break-glass),
that its public key and client secret files are present, that its public key is one the identity service publishes, and that its
copy of sso_client.py / sso_switcher.py is identical to the identity service's."""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import stat
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)

from identity import backup as backup_mod  # noqa: E402
from identity.config import load_settings  # noqa: E402
from identity.server import cert_days_left  # noqa: E402
from identity.service import sha  # noqa: E402

LEVELS = {"OK": 0, "WARN": 1, "FAIL": 2}
worst = 0


def say(level: str, text: str) -> None:
    global worst
    worst = max(worst, LEVELS[level])
    print(f"{level:4}  {text}")


def private_ok(path: str) -> bool:
    try:
        return not (os.stat(path).st_mode & (stat.S_IRWXG | stat.S_IRWXO)) if os.name != "nt" else True
    except OSError:
        return False


def md5(path: str) -> str:
    """Same content = same answer, whether the file has Windows (CRLF) or Unix (LF) line endings (git on Windows converts them)."""
    return hashlib.md5(open(path, "rb").read().replace(b"\r\n", b"\n")).hexdigest()


def check_identity(s) -> None:
    key = s.path(s.key_path)
    say("OK" if os.path.exists(key) else "FAIL", "signing key " + ("present" if os.path.exists(key) else "missing (run tools/provision.py)"))
    if os.path.exists(key):
        say("OK" if private_ok(key) else "WARN", "signing key permissions " + ("private" if private_ok(key) else "readable by others"))
    if os.path.exists(key + ".old"):
        say("WARN", "a key rotation is in progress (credentials/identity_signing.key.old): finish it with tools/rotate_keys.py --retire-old")
    clients = {}
    try:
        clients = json.load(open(s.path(s.clients_path)))
    except (OSError, ValueError):
        pass
    for k, a in s.apps.items():
        if a.enabled:
            say("OK" if k in clients else "FAIL", f"client secret for {k} " + ("registered" if k in clients else "missing"))
    say("OK" if os.path.exists(s.path("config/identity_public.pem")) else "FAIL", "public key file config/identity_public.pem")
    days = cert_days_left(s.path(s.tls_cert)) if s.tls_cert else None
    say("FAIL" if days is None and s.cookie_secure else ("WARN" if days is None or days < 30 else "OK"),
        "certificate " + ("not found" if days is None else f"{days} day(s) left"))
    last = backup_mod.latest(os.path.join(os.path.dirname(os.path.abspath(s.path(s.db_path))), "backups")) if not s.backup_folder else backup_mod.latest(s.path(s.backup_folder))
    say("OK" if last and time.time() - last < 36 * 3600 else "WARN", "backup " + ("none yet" if not last else f"{(time.time() - last) / 3600:.0f} h old"))
    say("OK" if s.cookie_secure else "WARN", "cookies are " + ("Secure (HTTPS)" if s.cookie_secure else "not Secure (plain HTTP)"))
    say("OK", "applications listed: " + ", ".join(k + ("" if a.enabled else " (off)") for k, a in s.apps.items()))


def check_app(s, key: str, root: str) -> None:
    if key == "hr" and os.path.exists(os.path.join(root, "run.py")) and os.path.isdir(os.path.join(root, "hrintel")):
        root = os.path.dirname(os.path.abspath(root))             # HRIntel's config/ and credentials/ are in the project folder
    cfgp = os.path.join(root, "config", "sso.json")
    if not os.path.exists(cfgp):
        say("OK", f"{key}: sign-in not set up (the application uses its own login)")
        return
    d = json.load(open(cfgp, encoding="utf-8"))
    if not d.get("enabled"):
        say("OK", f"{key}: IntelliBI sign-in is OFF in sso.json")
    else:
        mode = d.get("mode", "shadow")
        say("OK" if mode == "enforce" else "WARN", f"{key}: mode {mode}" + (" (own login still open)" if mode != "enforce" else ""))
        if d.get("break_glass"):
            say("WARN", f"{key}: break-glass is ON for {', '.join(d.get('break_glass_ids', ['IBI-0001']))}: switch it off when the emergency is over")
        if d.get("app") != key:
            say("FAIL", f"{key}: sso.json says app '{d.get('app')}'")
        if not str(d.get("identity_url", "")).startswith("https://"):
            say("WARN", f"{key}: identity_url is not HTTPS")
    sec = os.path.join(root, "credentials", "sso_client.secret")
    if d.get("enabled"):
        ok = os.path.exists(sec)
        if ok:
            ids = s.path(s.clients_path)
            try:
                reg = json.load(open(ids)).get(key, "")
                ok = reg == sha(open(sec).read().strip())
            except (OSError, ValueError):
                ok = False
        say("OK" if ok else "FAIL", f"{key}: client secret " + ("matches the identity service" if ok else "missing or different from the registered one"))
        pub = os.path.join(root, "config", d.get("public_key", "identity_public.pem"))
        mine = s.path("config/identity_public.pem")
        same = os.path.exists(pub) and os.path.exists(mine) and open(pub).read().strip() == open(mine).read().strip()
        say("OK" if same else "FAIL", f"{key}: public key file " + ("is the identity service's current one" if same else "missing or out of date (run tools/enable_sso.py --apply)"))
    for f in ("sso_client.py", "sso_switcher.py"):
        cands = [os.path.join(root, "app", f), os.path.join(root, "hrintel", f), os.path.join(root, "hrintel_app", "hrintel", f), os.path.join(root, "placementintel", "crm", f)]
        c = next((x for x in cands if os.path.exists(x)), None)
        if c:
            say("OK" if md5(c) == md5(os.path.join(HERE, "identity", f)) else "FAIL", f"{key}: {f} " + ("identical" if md5(c) == md5(os.path.join(HERE, "identity", f)) else "DIFFERS from the identity service's copy"))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--config", default=None)
    ap.add_argument("--app", action="append", default=[], help="key=folder, e.g. sales=C:\\...\\counsellor_app")
    a = ap.parse_args(argv)
    s = load_settings(a.config)
    check_identity(s)
    for item in a.app:
        k, _, root = item.partition("=")
        check_app(s, k, root)
    print({0: "All good.", 1: "Warnings only.", 2: "Something needs fixing."}[worst])
    return worst


if __name__ == "__main__":
    sys.exit(main())
