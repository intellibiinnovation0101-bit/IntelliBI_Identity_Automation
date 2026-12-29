"""29-Dec-2026: one password per person. An application (HRIntel's Users page) asks, for the Director who is signed in there,
where each person stands with the IntelliBI sign-in, and for a setup link. The application proves itself with its client secret
and names the IntelliBI session of the person asking; this service decides whether that person may manage access."""
import json
import sqlite3

from world import H_IBI, PW, SECRETS, central_sign_in, identity_client

HR = {"app": "hr", "secret": SECRETS["hr"]}


def _sid(svc, emp):
    return svc.db.one("SELECT sid FROM session WHERE emp_id=? AND revoked_at=0 ORDER BY created DESC", (emp,))["sid"]


def _stack(env):
    svc, clock, s = env
    idc = identity_client(svc, s)
    central_sign_in(idc, "director@co.test")
    return svc, clock, s, idc, _sid(svc, "IBI-0001")


def _no_password(svc, emp):
    svc.db.x("UPDATE person SET password_hash='', setup_hash='', setup_exp=0 WHERE emp_id=?", (emp,))


def test_only_an_allowed_application_with_its_own_secret_may_ask(env):
    svc, _c, s, idc, sid = _stack(env)
    for path in ("/api/app/people-status", "/api/app/setup-link"):
        assert idc.post(path, json={"app": "hr", "secret": "wrong", "sid": sid, "emp_id": "IBI-0007"}).status_code == 403
        assert idc.post(path, json={"app": "sales", "secret": SECRETS["sales"], "sid": sid, "emp_id": "IBI-0007"}).status_code == 403   # SalesIntel has no Users page
        assert idc.post(path, json=dict(HR, sid=sid, emp_id="IBI-0006")).status_code == 200     # server to server: no browser header needed
    s.setup_link_apps = []                                     # switched off in the settings
    assert idc.post("/api/app/setup-link", json=dict(HR, sid=sid, emp_id="IBI-0007")).status_code == 403
    assert idc.post("/api/app/people-status", json=dict(HR, sid=sid)).status_code == 403


def test_where_everyone_stands_and_nothing_secret_in_the_answer(env):
    svc, clock, _s, idc, sid = _stack(env)
    _no_password(svc, "IBI-0007")
    _no_password(svc, "IBI-0008")
    link = svc.issue_setup("IBI-0001", "IBI-0008")
    svc.set_suspended("IBI-0001", "IBI-0009", True)
    svc.db.x("UPDATE person SET hr_status='Relieved' WHERE emp_id='IBI-0010'")
    r = idc.post("/api/app/people-status", json=dict(HR, sid=sid))
    j = r.json()
    assert j["ok"] and j["url"] == "https://id.intellibi.internal"
    p = j["people"]
    assert len(p) == 10
    assert [p[e]["state"] for e in ("IBI-0002", "IBI-0007", "IBI-0008", "IBI-0009", "IBI-0010")] == ["set", "none", "link", "suspended", "blocked"]
    assert p["IBI-0008"]["link_until"] == int(clock.t) + 48 * 3600 and p["IBI-0007"]["link_until"] == 0
    assert p["IBI-0002"] == {"email": "neha@co.test", "state": "set", "link_until": 0, "apps": ["hr", "ops"], "admin": False}
    assert p["IBI-0001"]["admin"] is True and p["IBI-0003"]["apps"] == []
    assert link not in r.text and "hash" not in r.text and "password" not in r.text
    clock.t += 49 * 3600                                       # the link has run out: back to "no password yet" (a fresh sign-in, the old session has expired)
    idc2 = identity_client(svc, _s)
    central_sign_in(idc2, "director@co.test")
    p = idc2.post("/api/app/people-status", json=dict(HR, sid=_sid(svc, "IBI-0001"))).json()["people"]
    assert p["IBI-0008"]["state"] == "none" and p["IBI-0008"]["link_until"] == 0


def test_someone_who_may_not_manage_access_gets_nothing_and_it_is_recorded(env):
    svc, _c, s, _idc, _sid_dir = _stack(env)
    other = identity_client(svc, s)
    central_sign_in(other, "neha@co.test")                     # HR Head in HRIntel, but not allowed to manage access
    sid = _sid(svc, "IBI-0002")
    _no_password(svc, "IBI-0007")
    assert other.post("/api/app/people-status", json=dict(HR, sid=sid)).json() == {"ok": False, "why": "not-admin"}
    assert other.post("/api/app/setup-link", json=dict(HR, sid=sid, emp_id="IBI-0007")).json() == {"ok": False, "why": "not-admin"}
    assert svc.person("IBI-0007")["setup_hash"] == ""
    a = svc.audit_rows(5, changes_only=True)[0]
    assert (a["actor"], a["action"], a["emp_id"], a["detail"]) == ("IBI-0002", "password.setup_link.refused", "IBI-0007", "from hr")


def test_an_ended_or_unknown_session_gets_nothing(env):
    svc, _c, _s, idc, sid = _stack(env)
    assert idc.post("/api/app/setup-link", json=dict(HR, sid="no-such-session", emp_id="IBI-0007")).json() == {"ok": False, "why": "ended"}
    svc.revoke_person("IBI-0001", "test", "test")
    assert idc.post("/api/app/setup-link", json=dict(HR, sid=sid, emp_id="IBI-0007")).json() == {"ok": False, "why": "ended"}
    assert idc.post("/api/app/people-status", json=dict(HR, sid=sid)).json() == {"ok": False, "why": "ended"}


def test_link_for_a_person_without_a_password_works_once_and_then_signs_in(env):
    svc, clock, s, idc, sid = _stack(env)
    _no_password(svc, "IBI-0007")
    j = idc.post("/api/app/setup-link", json=dict(HR, sid=sid, emp_id="IBI-0007")).json()
    assert j["ok"] and j["state"] == "link" and j["name"] == "Vaishnavi Birajdar" and j["email"] == "vaishnavi@co.test" and j["apps"] == ["hr"]
    assert j["url"] == "https://id.intellibi.internal/setup?token=" + j["token"] and len(j["token"]) >= 24
    assert j["until"] == int(clock.t) + 48 * 3600
    a = svc.audit_rows(1, changes_only=True)[0]
    assert (a["actor"], a["action"], a["emp_id"], a["detail"]) == ("IBI-0001", "password.setup_link", "IBI-0007", "from HRIntel")
    person = identity_client(svc, s)                           # the person, on her own PC
    assert person.get("/setup?token=" + j["token"]).status_code == 200
    assert person.post("/api/setup", json={"token": j["token"], "new": "Fresh-start9", "confirm": "Fresh-start9"}, headers=H_IBI).status_code == 200
    assert person.get("/setup?token=" + j["token"]).status_code == 410            # once only
    assert person.post("/api/login", json={"email": "vaishnavi@co.test", "password": "Fresh-start9"}, headers=H_IBI).status_code == 200
    assert svc.signin_state(svc.person("IBI-0007"), int(clock.t)) == "set"


def test_a_person_with_a_password_gets_no_link_unless_it_is_a_reset(env):
    svc, _c, s, idc, sid = _stack(env)
    anand = identity_client(svc, s)
    central_sign_in(anand, "anand@co.test")
    j = idc.post("/api/app/setup-link", json=dict(HR, sid=sid, emp_id="IBI-0006")).json()
    assert j == {"ok": True, "name": "Anand Satpute", "email": "anand@co.test", "apps": ["hr"], "token": "", "state": "set"}
    assert svc.person("IBI-0006")["setup_hash"] == "" and anand.get("/api/me").status_code == 200       # nothing happened to him
    j = idc.post("/api/app/setup-link", json=dict(HR, sid=sid, emp_id="IBI-0006", reset=True)).json()
    assert j["ok"] and j["token"] and j["state"] == "link"
    assert anand.get("/api/me").status_code == 401             # a reset signs the person out everywhere, as on /admin
    acts = [(a["action"], a["emp_id"]) for a in svc.audit_rows(3, changes_only=True)]
    assert ("password.setup_link", "IBI-0006") in acts and ("sessions.ended", "IBI-0006") in acts


def test_never_for_the_director_and_never_for_people_who_cannot_sign_in(env):
    svc, _c, s, idc, sid = _stack(env)
    svc.set_suspended("IBI-0001", "IBI-0009", True)
    con = sqlite3.connect(s.hr_db_path)                         # relieved in the Employee Master
    con.execute("UPDATE employee SET status='Relieved' WHERE id='IBI-0010'")
    con.commit()
    con.close()
    svc.sync_master("test")

    def why(emp, **kw):
        return idc.post("/api/app/setup-link", json=dict(HR, sid=sid, emp_id=emp, **kw)).json()
    assert why("IBI-0001", reset=True) == {"ok": False, "why": "admin"}      # an application can never be used to take over the Director's sign-in
    assert svc.person("IBI-0001")["setup_hash"] == "" and idc.get("/api/me").status_code == 200
    assert why("IBI-9999") == {"ok": False, "why": "unknown"}
    assert why("IBI-0009", reset=True) == {"ok": False, "why": "suspended"}
    assert why("IBI-0010", reset=True) == {"ok": False, "why": "status", "hr_status": "Relieved"}
    assert why("") == {"ok": False, "why": "unknown"}


def test_a_person_added_to_the_employee_master_a_moment_ago_is_found(env):
    svc, _c, s, idc, sid = _stack(env)
    con = sqlite3.connect(s.hr_db_path)
    con.execute("INSERT INTO employee VALUES('IBI-0011','Nina New','nina@co.test','Probation','','','')")
    con.commit()
    con.close()
    assert svc.person("IBI-0011") is None                      # the regular read of the Employee Master has not run yet
    j = idc.post("/api/app/setup-link", json=dict(HR, sid=sid, emp_id="IBI-0011")).json()
    assert j["ok"] and j["token"] and j["name"] == "Nina New" and j["apps"] == []      # no application switched on yet: the caller can say so
    assert json.dumps(j).count(j["token"]) == 2                # the token and the link, nothing else
