"""One-time set-up of the identity service on a machine:  python tools/provision.py [--seed]

* creates the signing key (credentials/identity_signing.key) and the public key (config/identity_public.pem);
* creates one client secret per application: credentials/clients.json holds only their hashes, and each application's
  secret is written to credentials/app_secrets/<app>.secret to be copied into that application's credentials folder.
  Secrets are never printed;
* --seed: reads the Employee Master, loads config/access_matrix.json and config/default_apps.json.
Nothing here touches an application; it is safe to run again (existing secrets are kept unless --rotate)."""
from __future__ import annotations

import argparse
import json
import os
import secrets
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from identity import crypto  # noqa: E402
from identity.config import APP_ORDER, load_matrix, load_settings  # noqa: E402
from identity.service import Service, sha  # noqa: E402
from identity.store import Store  # noqa: E402


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", action="store_true")
    ap.add_argument("--rotate", action="store_true", help="make new client secrets")
    ap.add_argument("--config", default=None)
    a = ap.parse_args()
    s = load_settings(a.config)
    key = crypto.load_or_create_private_key(s.path(s.key_path))
    pem_path = s.path("config/identity_public.pem")
    os.makedirs(os.path.dirname(pem_path), exist_ok=True)
    pem = crypto.public_pem(key)
    old_key = s.path(s.key_path) + ".old"                     # a key rotation in progress: both public keys stay published
    if os.path.exists(old_key):
        pem += crypto.public_pem(crypto.load_or_create_private_key(old_key))
    open(pem_path, "w").write(pem)
    cp = s.path(s.clients_path)
    clients = json.load(open(cp)) if os.path.exists(cp) else {}
    sec_dir = s.path("credentials/app_secrets")
    os.makedirs(sec_dir, exist_ok=True)
    made = []
    for app in APP_ORDER:
        if app in clients and not a.rotate:
            continue
        sec = secrets.token_urlsafe(32)
        clients[app] = sha(sec)
        fd = os.open(os.path.join(sec_dir, app + ".secret"), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "w") as f:
            f.write(sec)
        made.append(app)
    json.dump(clients, open(cp, "w"), indent=1)
    print("public key written; client secrets created for:", ", ".join(made) or "none (kept)")
    if a.seed:
        svc = Service(s, Store(s.path(s.db_path)), key)
        r = svc.sync_master("provision")
        n = svc.apply_matrix(load_matrix(s.path("config/access_matrix.json")), "provision")
        d = json.load(open(s.path("config/default_apps.json")))
        for emp, app in d.items():
            if not emp.startswith("_"):
                svc.set_default("provision", emp, app)
        print(f"people: {r['added']} added, {r['changed']} changed; access rows applied: {n}; defaults set")


if __name__ == "__main__":
    main()
