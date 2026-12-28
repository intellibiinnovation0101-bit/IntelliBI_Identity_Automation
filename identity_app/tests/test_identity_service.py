import json
import os

import pytest
from conftest import PEOPLE, PW, SECRETS

from identity import crypto
from identity.config import APP_ORDER


def apps_of(svc, emp):
    return svc.apps_for(emp)


MATRIX = {"IBI-0001": ["sales", "hr", "ops", "placement"], "IBI-0002": ["hr", "ops"], "IBI-0003": [], "IBI-0004": ["sales", "hr"],
          "IBI-0005": ["sales", "hr"], "IBI-0006": ["hr"], "IBI-0007": ["hr"], "IBI-0008": ["sales", "hr"],
          "IBI-0009": ["sales", "hr"], "IBI-0010": ["hr"]}


def test_people_come_from_the_employee_master(env):
    svc, _, _ = env
    assert len(svc.matrix()) == 10
    assert svc.person("IBI-0002")["name"] == "Neha Tambole"
    assert svc.person("IBI-0005")["name"] == "Arshkhan Pathan"
    assert svc.person("IBI-0007")["name"] == "Vaishnavi Birajdar"


def test_access_matrix_is_by_employee_id_and_as_approved(env):
    svc, _, s = env
    got = {emp: svc.apps_for(emp) for emp in MATRIX}
    # PlacementIntel is listed but switched off until it exists, so even the Director does not see it yet
    assert got == {k: [a for a in v if a != "placement"] for k, v in MATRIX.items()}
    s.apps["placement"].enabled = True
    assert svc.apps_for("IBI-0001") == ["sales", "hr", "ops", "placement"]
    assert svc.default_app("IBI-0001") == "sales" and svc.default_app("IBI-0002") == "ops" and svc.default_app("IBI-0006") == "hr"
    assert svc.default_app("IBI-0003") == ""


def test_login_good_bad_and_throttle(env):
    svc, _, _ = env
    p, _ = svc.authenticate("harish@co.test", PW)
    assert p and p["emp_id"] == "IBI-0004"
    p, msg = svc.authenticate("harish@co.test", "wrong")
    assert p is None and "not correct" in msg
    p2, msg2 = svc.authenticate("nobody@co.test", "wrong")
    assert msg2 == msg                                   # no hint whether the e-mail exists
    for _ in range(6):
        svc.authenticate("rahul@co.test", "bad")
    p, msg = svc.authenticate("rahul@co.test", PW)
    assert p is None and msg.startswith("Too many")


def test_no_password_no_login_and_alias(env):
    svc, _, _ = env
    svc.db.x("UPDATE person SET password_hash='' WHERE emp_id='IBI-0006'")
    assert svc.authenticate("anand@co.test", PW)[0] is None
    svc.db.x("INSERT INTO alias(email,emp_id) VALUES('old.gmail@example.test','IBI-0004')")
    p, _ = svc.authenticate("Old.Gmail@example.test", PW)
    assert p and p["emp_id"] == "IBI-0004"


def test_authorize_code_exchange_and_claims(env):
    svc, _, _ = env
    tok, sid = svc.new_session("IBI-0004")
    kind, code = svc.authorize(tok, "sales", "state-12345678")
    assert kind == "code"
    assert svc.exchange("sales", "wrong", code, "state-12345678") is None            # wrong client secret
    assert svc.exchange("hr", SECRETS["hr"], code, "state-12345678") is None         # code is for another application
    assert svc.exchange("sales", SECRETS["sales"], code, "other-state-xx") is None   # state mismatch
    ident = svc.exchange("sales", SECRETS["sales"], code, "state-12345678")
    assert ident
    assert svc.exchange("sales", SECRETS["sales"], code, "state-12345678") is None   # single use
    p = crypto.verify(svc.public_pem, ident, aud="sales", now=svc.now())
    assert p["sub"] == "IBI-0004" and p["name"] == "Harish Rathod" and p["sid"] == sid
    assert [a["key"] for a in p["apps"]] == ["sales", "hr"] and p["default"] == "sales"
    assert "roles" not in p and "admin" not in p                                      # access only, never permissions
    assert crypto.verify(svc.public_pem, ident, aud="hr") is None                     # not valid for another application
    assert crypto.verify(svc.public_pem, ident[:-3] + "AAA", aud="sales") is None     # tampered
    other = crypto.load_or_create_private_key(os.path.join(os.path.dirname(svc.s.key_path), "other.key"))
    forged = crypto.sign(other, {"aud": "sales", "typ": "identity", "sub": "IBI-0001", "exp": 2_000_000_000})
    assert crypto.verify(svc.public_pem, forged, aud="sales") is None                 # signed by someone else


def test_code_expires_in_sixty_seconds(env):
    svc, clock, _ = env
    tok, _ = svc.new_session("IBI-0004")
    _, code = svc.authorize(tok, "sales", "state-12345678")
    clock.t += 61
    assert svc.exchange("sales", SECRETS["sales"], code, "state-12345678") is None


def test_no_access_for_an_application_not_held(env):
    svc, _, _ = env
    tok, _ = svc.new_session("IBI-0002")                      # Neha: HR and Operations only
    assert svc.authorize(tok, "sales", "state-12345678")[0] == "noaccess"
    assert svc.authorize(tok, "ops", "state-12345678")[0] == "code"
    tok3, _ = svc.new_session("IBI-0003")                     # Rahul: nothing
    for a in ("sales", "hr", "ops"):
        assert svc.authorize(tok3, a, "state-12345678")[0] == "noaccess"
    assert svc.authorize(tok3, "nonsense", "state-12345678")[0] == "unknown"
    assert svc.authorize("", "sales", "state-12345678")[0] == "login"


def test_session_expiry_and_idle(env):
    svc, clock, _ = env
    tok, _ = svc.new_session("IBI-0004")
    clock.t += 59 * 60
    assert svc.session(tok)                                   # activity resets the idle timer
    clock.t += 59 * 60
    assert svc.session(tok)
    clock.t += 61 * 60
    assert svc.session(tok) is None                           # idle for more than 60 minutes
    tok2, _ = svc.new_session("IBI-0004")
    for _ in range(14):
        clock.t += 55 * 60
        svc.session(tok2)
    assert svc.session(tok2) is None                          # 12 hours absolute


def test_suspend_relieve_and_revocation_feed(env):
    svc, clock, _ = env
    tok, sid = svc.new_session("IBI-0009")
    assert svc.set_suspended("IBI-0001", "IBI-0001", True)[0] is False       # not yourself
    assert svc.set_suspended("IBI-0001", "IBI-0009", True)[0]
    assert svc.session(tok) is None
    rev = svc.revocations("sales", SECRETS["sales"], 0)
    assert any(i["sid"] == sid for i in rev["items"])
    assert svc.authenticate("saurabh@co.test", PW)[0] is None
    svc.set_suspended("IBI-0001", "IBI-0009", False)
    assert svc.authenticate("saurabh@co.test", PW)[0]
    # HR marks a person Relieved: the next master read ends the sessions
    tok2, _ = svc.new_session("IBI-0010")
    import sqlite3
    c = sqlite3.connect(svc.s.hr_db_path)
    c.execute("UPDATE employee SET status='Relieved' WHERE id='IBI-0010'")
    c.commit()
    svc.sync_master("test")
    assert svc.session(tok2) is None and svc.authenticate("sneha@co.test", PW)[0] is None
    assert svc.revocations("sales", "bad", 0) is None


def test_logout_ends_session_and_notifies_every_application(env, monkeypatch):
    svc, _, _ = env
    sent = []

    class R:
        status = 200

        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

    def fake(req, timeout=0):
        sent.append((req.full_url, json.loads(req.data)["token"]))
        return R()

    monkeypatch.setattr("urllib.request.urlopen", fake)
    tok, sid = svc.new_session("IBI-0004")
    assert svc.logout(tok)
    import time
    for _ in range(50):
        if len(sent) >= 3:
            break
        time.sleep(0.05)
    assert svc.session(tok) is None
    urls = sorted(u for u, _ in sent)
    assert urls == ["http://hr.test/sso/backchannel-logout", "http://ops.test/sso/backchannel-logout", "http://sales.test/sso/backchannel-logout"]
    for u, t in sent:
        app = u.split("//")[1].split(".")[0]
        p = crypto.verify(svc.public_pem, t, aud={"sales": "sales", "hr": "hr", "ops": "ops"}[app])
        assert p["typ"] == "logout" and p["sid"] == sid


def test_heartbeat_reflects_access_changes(env):
    svc, _, _ = env
    _, sid = svc.new_session("IBI-0004")
    assert svc.check("sales", SECRETS["sales"], sid)["state"] == "ok"
    svc.set_access("IBI-0001", "IBI-0004", "sales", False)
    assert svc.check("sales", SECRETS["sales"], sid)["state"] == "no-access"
    assert svc.check("hr", SECRETS["hr"], sid)["state"] == "ok"
    assert svc.check("sales", "bad-secret", sid) is None
    assert svc.check("sales", SECRETS["sales"], "s_missing")["state"] == "ended"


def test_setup_link_password_rules_and_reset_ends_sessions(env):
    svc, _, _ = env
    tok, _ = svc.new_session("IBI-0006")
    link = svc.issue_setup("IBI-0001", "IBI-0006")
    assert svc.setup_person(link)["emp_id"] == "IBI-0006"
    assert svc.complete_setup(link, "short", "short")[0] is False
    assert svc.complete_setup(link, "alphaonly", "alphaonly")[0] is False
    assert svc.complete_setup(link, "anand-12345", "anand-12345")[0] is False         # contains the e-mail name
    ok, _, msg = svc.complete_setup(link, "Brand-new-77", "Brand-new-77")
    assert ok and svc.session(tok) is None                                              # password change ends sessions
    assert svc.setup_person(link) is None                                               # one use
    assert svc.authenticate("anand@co.test", "Brand-new-77")[0]
    assert svc.authenticate("anand@co.test", PW)[0] is None


def test_audit_trail_records_changes(env):
    svc, _, _ = env
    svc.set_access("IBI-0001", "IBI-0003", "hr", True)
    svc.authenticate("harish@co.test", "bad")
    acts = [r["action"] for r in svc.audit_rows(50)]
    assert "access.granted" in acts and "login.failed" in acts
