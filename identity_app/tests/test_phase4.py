"""Phase 4 hardening: nightly backup, /healthz, HSTS only on HTTPS, signing-key rotation without signing anyone out, the set-up check."""
import importlib.util
import json
import os
import sqlite3
import sys
import time

import pytest
import yaml
from fastapi.testclient import TestClient

from identity import backup, crypto
from identity.server import create_app
from identity.sso_client import verify_token

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def tool(name):
    spec = importlib.util.spec_from_file_location(name, os.path.join(HERE, "tools", name + ".py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def test_backup_is_a_consistent_copy_and_keeps_only_the_newest(tmp_path):
    db = tmp_path / "x.db"
    con = sqlite3.connect(db)
    con.execute("create table t(a)")
    con.execute("insert into t values (1)")
    con.commit()
    con.close()
    for i in range(5):
        backup.backup(str(db), str(tmp_path / "bk"), keep=3, now=1_800_000_000 + i * 86400)
    names = sorted(os.listdir(tmp_path / "bk"))
    assert len(names) == 3 and names == sorted(names)
    assert sqlite3.connect(tmp_path / "bk" / names[-1]).execute("select a from t").fetchall() == [(1,)]
    assert backup.latest(str(tmp_path / "bk")) is not None and backup.latest(str(tmp_path / "none")) is None


def test_healthz_reports_backup_and_certificate_without_secrets(env):
    svc, clock, s = env
    s.backup_keep = 3
    s.tls_cert = ""
    with TestClient(create_app(s, svc), base_url="http://id.test") as c:            # start-up makes today's backup
        h = c.get("/healthz").json()
    assert h["people"] == 10 and h["apps"] == ["sales", "hr", "ops"] and h["certificate_days_left"] is None
    assert h["backup_warning"] is False and h["backup_hours_ago"] is not None and h["backup_hours_ago"] < 1
    assert "secret" not in json.dumps(h).lower() and "key" not in json.dumps(h).lower().replace("backup", "")
    assert any(f.startswith("identity-") for f in os.listdir(os.path.join(os.path.dirname(s.db_path), "backups")))


def test_hsts_only_over_https(env):
    svc, clock, s = env
    s.backup_keep = 0
    app = create_app(s, svc)
    assert "strict-transport-security" not in TestClient(app, base_url="http://id.test").get("/healthz").headers
    assert TestClient(app, base_url="https://id.test").get("/healthz").headers["strict-transport-security"].startswith("max-age=")


def test_a_token_signed_by_either_key_is_accepted_while_both_are_published():
    old, new = crypto.load_or_create_private_key.__globals__["Ed25519PrivateKey"].generate(), crypto.load_or_create_private_key.__globals__["Ed25519PrivateKey"].generate()
    stranger = crypto.load_or_create_private_key.__globals__["Ed25519PrivateKey"].generate()
    pay = lambda k: crypto.sign(k, {"aud": "hr", "typ": "identity", "sub": "IBI-0001", "exp": 2_000_000_000})
    both = crypto.public_pem(new) + crypto.public_pem(old)
    assert verify_token(both, pay(old), "hr", "identity", 1_800_000_000) and verify_token(both, pay(new), "hr", "identity", 1_800_000_000)
    assert verify_token(crypto.public_pem(new), pay(old), "hr", "identity", 1_800_000_000) is None        # after the old key is retired
    assert verify_token(both, pay(stranger), "hr", "identity", 1_800_000_000) is None
    assert verify_token(crypto.public_pem(old), pay(old), "hr", "identity", 1_800_000_000)               # a single key still works as before


def _provisioned(tmp_path):
    cfg = {"db_path": str(tmp_path / "data" / "identity.db"), "key_path": str(tmp_path / "credentials" / "identity_signing.key"),
           "clients_path": str(tmp_path / "credentials" / "clients.json"), "tls_cert": "", "cookie_secure": False, "hr_db_path": "",
           "backup_folder": str(tmp_path / "bk")}
    (tmp_path / "config").mkdir()
    p = tmp_path / "config.yaml"
    p.write_text(yaml.safe_dump(cfg))
    return str(p)


def test_key_rotation_two_steps_and_nobody_is_signed_out(tmp_path, monkeypatch):
    from identity import config as C
    monkeypatch.setattr(C, "base_dir", lambda: str(tmp_path))
    rot = tool("rotate_keys")
    cfgp = _provisioned(tmp_path)
    s = C.load_settings(cfgp)
    old = crypto.load_or_create_private_key(s.path(s.key_path))
    pub = tmp_path / "config" / "identity_public.pem"
    pub.write_text(crypto.public_pem(old))
    token_old = crypto.sign(old, {"aud": "sales", "typ": "identity", "sub": "IBI-0004", "exp": 2_000_000_000})
    assert rot.main(["--config", cfgp]) == 0 and not os.path.exists(s.path(s.key_path) + ".old")                  # dry run
    assert rot.main(["--config", cfgp, "--apply"]) == 0
    assert os.path.exists(s.path(s.key_path) + ".old")
    both = pub.read_text()
    assert both.count("BEGIN PUBLIC KEY") == 2
    new = crypto.load_or_create_private_key(s.path(s.key_path))
    assert crypto.public_pem(new) != crypto.public_pem(old)
    token_new = crypto.sign(new, {"aud": "sales", "typ": "identity", "sub": "IBI-0004", "exp": 2_000_000_000})
    assert verify_token(both, token_old, "sales", "identity", 1_800_000_000) and verify_token(both, token_new, "sales", "identity", 1_800_000_000)
    assert rot.main(["--config", cfgp, "--apply"]) == 2                                                          # not twice in a row
    assert rot.main(["--config", cfgp, "--retire-old", "--apply"]) == 0
    assert pub.read_text().count("BEGIN PUBLIC KEY") == 1 and not os.path.exists(s.path(s.key_path) + ".old")
    assert verify_token(pub.read_text(), token_new, "sales", "identity", 1_800_000_000) and verify_token(pub.read_text(), token_old, "sales", "identity", 1_800_000_000) is None
    assert any("retired" in f for f in os.listdir(tmp_path / "credentials" / "_to_delete"))


def test_check_setup_reads_only_and_finds_the_problems(tmp_path, monkeypatch, capsys):
    from identity import config as C
    monkeypatch.setattr(C, "base_dir", lambda: str(tmp_path))
    chk = tool("check_setup")
    cfgp = _provisioned(tmp_path)
    s = C.load_settings(cfgp)
    s.apps = C.default_apps()
    key = crypto.load_or_create_private_key(s.path(s.key_path))
    (tmp_path / "config" / "identity_public.pem").write_text(crypto.public_pem(key))
    from identity.service import sha
    json.dump({"sales": sha("S3CR3T-SALES"), "hr": "x", "ops": "x"}, open(s.path(s.clients_path), "w"))
    app = tmp_path / "sales_app"
    (app / "config").mkdir(parents=True)
    (app / "credentials").mkdir()
    (app / "config" / "sso.json").write_text(json.dumps({"enabled": True, "app": "sales", "mode": "enforce", "break_glass": True, "identity_url": "https://id.intellibi.internal",
                                                          "public_key": "identity_public.pem"}))
    (app / "config" / "identity_public.pem").write_text(crypto.public_pem(key))
    (app / "credentials" / "sso_client.secret").write_text("S3CR3T-SALES")
    chk.worst = 0
    rc = chk.main(["--config", cfgp, "--app", f"sales={app}"])
    out = capsys.readouterr().out
    assert "S3CR3T-SALES" not in out and "sha" not in out.lower().replace("shadow", "")
    assert "sales: mode enforce" in out and "break-glass is ON" in out and "client secret matches" in out and "public key file is the identity service's current one" in out
    assert rc == 1                                                                                              # warnings (break-glass, certificate, backup), no failures
    (app / "credentials" / "sso_client.secret").write_text("another")
    chk.worst = 0
    assert chk.main(["--config", cfgp, "--app", f"sales={app}"]) == 2
    assert "missing or different" in capsys.readouterr().out
