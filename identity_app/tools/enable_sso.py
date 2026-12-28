"""Switch IntelliBI sign-in on (or off, or from shadow to enforce) for ONE application.

    python tools/enable_sso.py --app sales --root <counsellor_app folder> --identity-url https://id.intellibi.internal            (dry run)
    python tools/enable_sso.py --app hr    --root <hrintel_app folder>    --identity-url https://id.intellibi.internal --apply
    python tools/enable_sso.py --app sales --root <...> --mode enforce --apply        (after the shadow period)
    python tools/enable_sso.py --app sales --root <...> --off --apply                 (rollback: back to the application's own login)
    python tools/enable_sso.py --app sales --root <...> --status

It writes <root>/config/sso.json, copies config/identity_public.pem to <root>/config/ and this application's client secret
(credentials/app_secrets/<app>.secret) to <root>/credentials/sso_client.secret. The secret is never printed. An existing
sso.json is backed up first; nothing else in the application is touched. The application reads the file at start-up:
restart it after a change. Dry run by default."""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--app", required=True, choices=["sales", "hr", "ops", "placement"])
    ap.add_argument("--root", required=True, help="the application's folder (the one holding config/ and credentials/)")
    ap.add_argument("--identity-url", default="")
    ap.add_argument("--identity-internal-url", default="", help="only when the application reaches the identity service by another address")
    ap.add_argument("--mode", choices=["shadow", "enforce"], default=None)
    ap.add_argument("--break-glass", action="store_true", help="enforce mode: the listed people (default the Director) may still use the application's own login")
    ap.add_argument("--off", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--identity-dir", default=HERE, help="the identity service's folder (default: this one)")
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args(argv)
    if a.app == "hr" and os.path.exists(os.path.join(a.root, "run.py")) and os.path.isdir(os.path.join(a.root, "hrintel")):
        # HRIntel reads config/ and credentials/ from the PROJECT folder (run.py: ROOT = parent of hrintel_app), not from hrintel_app itself
        a.root = os.path.dirname(os.path.abspath(a.root))
        print("note: HRIntel keeps its settings in the project folder, so the files go to " + a.root)
    cfg_dir, cred_dir = os.path.join(a.root, "config"), os.path.join(a.root, "credentials")
    target = os.path.join(cfg_dir, "sso.json")
    cur = {}
    if os.path.exists(target):
        try:
            cur = json.load(open(target, encoding="utf-8"))
        except ValueError:
            cur = {}
    if a.status:
        print(json.dumps({"enabled": bool(cur.get("enabled")), "mode": cur.get("mode", "shadow") if cur.get("enabled") else "off", "app": cur.get("app", ""),
                          "identity_url": cur.get("identity_url", ""), "break_glass": bool(cur.get("break_glass")),
                          "secret_present": os.path.exists(os.path.join(cred_dir, "sso_client.secret"))}, indent=1))
        return 0
    new = dict(cur)
    if a.off:
        new["enabled"] = False
    else:
        url = a.identity_url or cur.get("identity_url", "")
        if not url:
            print("--identity-url is needed the first time.", file=sys.stderr)
            return 2
        new.update(enabled=True, app=a.app, identity_url=url.rstrip("/"), public_key="identity_public.pem", secure_cookie=url.startswith("https://"),
                   mode=a.mode or cur.get("mode", "shadow"), break_glass=bool(a.break_glass or (cur.get("break_glass") and a.mode is None)),
                   break_glass_ids=cur.get("break_glass_ids", ["IBI-0001"]))
        if a.identity_internal_url:
            new["identity_internal_url"] = a.identity_internal_url
    pub = os.path.join(a.identity_dir, "config", "identity_public.pem")
    sec = os.path.join(a.identity_dir, "credentials", "app_secrets", a.app + ".secret")
    if not a.off:
        for p, what in ((pub, "the identity public key (run tools/provision.py first)"), (sec, f"the {a.app} client secret (run tools/provision.py first)")):
            if not os.path.exists(p):
                print("Missing " + what + ".", file=sys.stderr)
                return 2
    print(("APPLY" if a.apply else "DRY RUN") + f": {a.app} -> " + ("off" if a.off else f"{new['mode']} mode" + (" + break-glass" if new.get("break_glass") else "")))
    print("  writes", target)
    if not a.off:
        print("  copies the public key to", os.path.join(cfg_dir, "identity_public.pem"))
        print("  copies the client secret to", os.path.join(cred_dir, "sso_client.secret"), "(not shown)")
    if not a.apply:
        print("Nothing changed. Add --apply.")
        return 0
    os.makedirs(cfg_dir, exist_ok=True)
    os.makedirs(cred_dir, exist_ok=True)
    if os.path.exists(target):
        bk = os.path.join(a.root, "_to_delete", "sso_json_pre_" + time.strftime("%Y%m%d_%H%M%S"))
        os.makedirs(bk, exist_ok=True)
        shutil.copy2(target, bk)
    if not a.off:
        shutil.copy2(pub, os.path.join(cfg_dir, "identity_public.pem"))
        shutil.copy2(sec, os.path.join(cred_dir, "sso_client.secret"))
        try:
            os.chmod(os.path.join(cred_dir, "sso_client.secret"), 0o600)
        except OSError:
            pass
    json.dump(new, open(target, "w", encoding="utf-8"), indent=1)
    print("Done. Restart the application to apply.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
