import json
import os
import sqlite3
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import align_hr_names  # noqa: F401,E402
import map_employee_ids as M  # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAP = json.load(open(os.path.join(HERE, "config", "employee_map.json")))

JSON_SAMPLE = ('{\r\n  "counsellors": [\r\n    {\r\n      "counsellor_id": "C001",\r\n      "counsellor_name": "Harish Rathod",\r\n      "rank": 1\r\n    },\r\n'
               '    {\r\n      "counsellor_id": "C002",\r\n      "counsellor_name": "Akash Sahu"\r\n    }\r\n  ],\r\n'
               '  "intellibiadmin": [\r\n    {\r\n      "intellibi_admin_id": "IA001",\r\n      "x": 1\r\n    }\r\n  ]\r\n}\r\n')


def test_json_ids_are_inserted_without_reformatting_and_only_once():
    new, n = M.patch_json_text(JSON_SAMPLE, MAP["counsellors_json_ids"])
    assert n == 2                                                   # C001 and IA001; C002 (inactive) has no employee
    d = json.loads(new)
    assert d["counsellors"][0]["employee_id"] == "IBI-0004" and "employee_id" not in d["counsellors"][1]
    assert d["intellibiadmin"][0]["employee_id"] == "IBI-0001"
    assert "\r\n" in new and "\n" not in new.replace("\r\n", "")      # CRLF kept
    assert new.replace('      "employee_id": "IBI-0004",\r\n', "").replace('      "employee_id": "IBI-0001",\r\n', "") == JSON_SAMPLE
    again, n2 = M.patch_json_text(new, MAP["counsellors_json_ids"])
    assert n2 == 0 and again == new


YAML = ("a: 1\ncounsellors:\n- email: x@y.z\n  name: Counsellor One\n  counselling_by: Counsellor One\n  password_hash: H1\n"
        "- email: s@y.z\n  name: Sales IntelliBI\n  counselling_by: Rajneesh Pandey\n  password_hash: H2\n"
        "- email: a@y.z\n  name: Arsh\n  counselling_by: ArshKhan Pathan\n- email: d@y.z\n  name: IntelliBI Director\n  counselling_by: IntelliBI Director\nusers:\n- email: n@y.z\n  name: Neha Tambole\n")


def test_yaml_logins_get_the_employee_id_and_the_test_login_does_not():
    import yaml
    new, n = M.patch_yaml_text(YAML, "counsellors", MAP["login_names"])
    assert n == 3
    d = yaml.safe_load(new)
    assert [c.get("employee_id") for c in d["counsellors"]] == [None, "IBI-0008", "IBI-0005", "IBI-0001"]
    assert d["counsellors"][1]["password_hash"] == "H2" and "employee_id" not in d["users"][0]     # users: untouched by the counsellors pass
    new2, n2 = M.patch_yaml_text(new, "users", MAP["login_names"])
    assert n2 == 1 and yaml.safe_load(new2)["users"][0]["employee_id"] == "IBI-0002"
    assert M.patch_yaml_text(new2, "counsellors", MAP["login_names"])[1] == 0


def test_hr_names_alignment(tmp_path):
    db = str(tmp_path / "h.db")
    c = sqlite3.connect(db)
    c.execute("CREATE TABLE employee(id TEXT, name TEXT)")
    c.executemany("INSERT INTO employee VALUES(?,?)", [("IBI-0002", "Neha Bhavar"), ("IBI-0005", "Arsh Pathan"), ("IBI-0007", "Vaishnavi Birajdar")])
    c.commit()
    c.close()
    import subprocess
    r = subprocess.run([sys.executable, os.path.join(HERE, "tools", "align_hr_names.py"), "--db", db], capture_output=True, text=True)
    assert "Neha Bhavar -> Neha Tambole" in r.stdout and "dry run" in r.stdout
    assert sqlite3.connect(db).execute("select name from employee where id='IBI-0002'").fetchone()[0] == "Neha Bhavar"
    subprocess.run([sys.executable, os.path.join(HERE, "tools", "align_hr_names.py"), "--db", db, "--apply"], check=True, capture_output=True)
    rows = dict(sqlite3.connect(db).execute("select id,name from employee").fetchall())
    assert rows == {"IBI-0002": "Neha Tambole", "IBI-0005": "Arshkhan Pathan", "IBI-0007": "Vaishnavi Birajdar"}
    assert os.listdir(tmp_path / "backups")


def test_identity_certificate_is_signed_by_the_existing_root_ca(tmp_path):
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa
    from cryptography.x509.oid import NameOID
    import datetime as dt
    import make_cert as MC
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, MC.CA_NAME)])
    now = dt.datetime.now(dt.timezone.utc)
    ca = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key()).serial_number(1)
          .not_valid_before(now).not_valid_after(now + dt.timedelta(days=30)).add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True).sign(key, hashes.SHA256()))
    (tmp_path / MC.CA_CERT).write_bytes(ca.public_bytes(serialization.Encoding.PEM))
    (tmp_path / MC.CA_KEY).write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()))
    r = MC.make_cert(["id.intellibi.internal"], ["192.168.1.202"], str(tmp_path), str(tmp_path / "o" / "identity.crt"), str(tmp_path / "o" / "identity.key"))
    c = x509.load_pem_x509_certificate(open(r["cert_file"], "rb").read())
    key.public_key().verify(c.signature, c.tbs_certificate_bytes, padding.PKCS1v15(), c.signature_hash_algorithm)
    assert "id.intellibi.internal" in c.extensions.get_extension_for_class(x509.SubjectAlternativeName).value.get_values_for_type(x509.DNSName)
    import pytest
    with pytest.raises(RuntimeError):
        MC.load_ca(str(tmp_path / "nowhere"))


def test_enable_sso_is_a_dry_run_by_default_hides_the_secret_and_rolls_back(tmp_path, capsys):
    import importlib.util
    spec = importlib.util.spec_from_file_location("enable_sso", os.path.join(HERE, "tools", "enable_sso.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    idd, root = tmp_path / "id", tmp_path / "app"
    (idd / "config").mkdir(parents=True)
    (idd / "credentials" / "app_secrets").mkdir(parents=True)
    (idd / "config" / "identity_public.pem").write_text("-----BEGIN PUBLIC KEY-----\nXYZ\n-----END PUBLIC KEY-----\n")
    (idd / "credentials" / "app_secrets" / "sales.secret").write_text("TOP-SECRET-VALUE")
    base = ["--app", "sales", "--root", str(root), "--identity-url", "https://id.intellibi.internal", "--identity-dir", str(idd)]
    assert m.main(base) == 0 and not (root / "config").exists()                             # dry run: nothing written
    assert m.main(base + ["--apply"]) == 0
    out = capsys.readouterr().out
    assert "TOP-SECRET-VALUE" not in out
    cfg = json.load(open(root / "config" / "sso.json"))
    assert cfg["enabled"] and cfg["mode"] == "shadow" and cfg["secure_cookie"] is True and cfg["break_glass"] is False and cfg["break_glass_ids"] == ["IBI-0001"]
    assert (root / "credentials" / "sso_client.secret").read_text() == "TOP-SECRET-VALUE"
    from identity.sso_client import SSOConfig
    live = SSOConfig.load(str(root / "config" / "sso.json"), str(root / "credentials" / "sso_client.secret"))
    assert live.enabled and live.app == "sales" and "BEGIN PUBLIC KEY" in live.public_key and not live.enforcing
    assert m.main(["--app", "sales", "--root", str(root), "--mode", "enforce", "--break-glass", "--apply", "--identity-dir", str(idd)]) == 0
    live = SSOConfig.load(str(root / "config" / "sso.json"), str(root / "credentials" / "sso_client.secret"))
    assert live.enforcing and live.break_glass
    assert m.main(["--app", "sales", "--root", str(root), "--off", "--apply", "--identity-dir", str(idd)]) == 0
    assert not SSOConfig.load(str(root / "config" / "sso.json"), str(root / "credentials" / "sso_client.secret")).enabled
    assert any((root / "_to_delete").iterdir())                                              # the earlier sso.json was backed up
    assert m.main(["--app", "sales", "--root", str(root), "--status"]) == 0


def test_enable_sso_for_hrintel_writes_into_the_project_folder_not_hrintel_app(tmp_path, capsys):
    import importlib.util
    spec = importlib.util.spec_from_file_location("enable_sso", os.path.join(HERE, "tools", "enable_sso.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    idd, proj = tmp_path / "id", tmp_path / "proj"
    (idd / "config").mkdir(parents=True)
    (idd / "credentials" / "app_secrets").mkdir(parents=True)
    (idd / "config" / "identity_public.pem").write_text("-----BEGIN PUBLIC KEY-----\nXYZ\n-----END PUBLIC KEY-----\n")
    (idd / "credentials" / "app_secrets" / "hr.secret").write_text("S")
    (proj / "hrintel_app" / "hrintel").mkdir(parents=True)
    (proj / "hrintel_app" / "run.py").write_text("")
    assert m.main(["--app", "hr", "--root", str(proj / "hrintel_app"), "--identity-url", "https://id.x", "--identity-dir", str(idd), "--apply"]) == 0
    assert (proj / "config" / "sso.json").exists() and (proj / "credentials" / "sso_client.secret").exists()
    assert not (proj / "hrintel_app" / "config").exists()


def test_setup_link_tool_makes_a_one_time_link_before_anyone_has_a_password(tmp_path, capsys):
    import setup_link as SL
    import yaml
    cfgp = tmp_path / "c.yaml"
    cfgp.write_text(yaml.safe_dump({"db_path": str(tmp_path / "id.db"), "key_path": str(tmp_path / "k.key"), "public_url": "https://id.example"}))
    from identity.config import load_settings
    from identity.service import Service
    from identity.store import Store
    from identity import crypto
    s = load_settings(str(cfgp))
    svc = Service(s, Store(s.path(s.db_path)), crypto.load_or_create_private_key(s.path(s.key_path)))
    svc.db.x("INSERT INTO person(emp_id,name,email,hr_status,created_at) VALUES('IBI-0001','Test Director','d@x.test','Active',1)")
    assert SL.main(["--emp", "IBI-9999", "--config", str(cfgp)]) == 2
    assert SL.main(["--emp", "IBI-0001", "--config", str(cfgp)]) == 0
    out = capsys.readouterr().out
    tok = out.split("token=")[1].split()[0]
    assert "https://id.example/setup?token=" in out and svc.setup_person(tok)["emp_id"] == "IBI-0001"
    ok, _field, _msg = svc.complete_setup(tok, "Correct-Horse-9-Battery", "Correct-Horse-9-Battery")
    assert ok and not svc.setup_person(tok)
