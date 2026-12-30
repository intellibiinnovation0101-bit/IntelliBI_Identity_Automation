"""29-Dec-2026: the two additive endpoints IntelliBI Chat needs. Dormant unless chat_enabled; a ticket only for a live session of a permitted person."""
import json
import time

from world import PW, SECRETS, central_sign_in, identity_client, sha

HR = {"app": "hr", "secret": SECRETS["hr"]}
CHAT = {"app": "chat", "secret": "s-chat-secret"}


def _stack(env, enabled=True):
    svc, clock, s = env
    cp = svc.s.path(svc.s.clients_path)
    d = json.load(open(cp))
    d["chat"] = sha("s-chat-secret")
    json.dump(d, open(cp, "w"))
    s.chat_enabled = enabled
    idc = identity_client(svc, s)
    central_sign_in(idc, "neha@co.test")
    sid = svc.db.one("SELECT sid FROM session WHERE emp_id='IBI-0002' AND revoked_at=0")["sid"]
    return svc, clock, s, idc, sid


def test_off_by_default(env):
    svc, _c, s, idc, sid = _stack(env, enabled=False)
    assert idc.post("/api/chat/ticket", json=dict(HR, sid=sid)).json() == {"ok": False, "why": "off"}
    assert idc.post("/api/chat/directory", json=CHAT).json()["people"] == []


def test_ticket_is_signed_short_and_for_chat_only(env):
    from identity import crypto
    svc, _c, s, idc, sid = _stack(env)
    j = idc.post("/api/chat/ticket", json=dict(HR, sid=sid)).json()
    assert j["ok"]
    c = crypto.verify(svc.public_pem, j["ticket"], aud="chat")
    assert c and c["typ"] == "chat-ticket" and c["sub"] == "IBI-0002" and c["sid"] == sid and c["exp"] - c["iat"] == 90
    assert crypto.verify(svc.public_pem, j["ticket"], aud="hr") is None          # useless as an HRIntel identity
    assert "password" not in json.dumps(c) and "email" not in c


def test_ticket_refused_for_wrong_caller_dead_session_or_blocked_person(env):
    svc, clock, s, idc, sid = _stack(env)
    assert idc.post("/api/chat/ticket", json={"app": "hr", "secret": "wrong", "sid": sid}).status_code == 403
    s.chat_apps = ["hr"]                                                                                                    # (Phase 1 setting: HRIntel only)
    assert idc.post("/api/chat/ticket", json={"app": "sales", "secret": SECRETS["sales"], "sid": sid}).status_code == 403
    assert idc.post("/api/chat/ticket", json=dict(CHAT, sid=sid)).status_code == 403                                      # the chat service itself cannot ask
    assert idc.post("/api/chat/ticket", json=dict(HR, sid="nope")).json() == {"ok": False, "why": "signed-out"}
    s.chat_exclude = ["IBI-0002"]
    assert idc.post("/api/chat/ticket", json=dict(HR, sid=sid)).json() == {"ok": False, "why": "not-eligible"}
    s.chat_exclude = []
    svc.set_suspended("IBI-0001", "IBI-0002", True)
    assert idc.post("/api/chat/ticket", json=dict(HR, sid=sid)).json()["ok"] is False


def test_directory_lists_only_people_who_can_sign_in(env):
    svc, _c, s, idc, _sid = _stack(env)
    assert idc.post("/api/chat/directory", json=dict(HR)).status_code == 403          # only the chat client reads it
    assert idc.post("/api/chat/directory", json={"app": "chat", "secret": "x"}).status_code == 403
    svc.db.x("UPDATE person SET hr_status='Relieved' WHERE emp_id='IBI-0010'")
    svc.set_suspended("IBI-0001", "IBI-0009", True)
    s.chat_exclude = ["IBI-0008"]
    j = idc.post("/api/chat/directory", json=CHAT).json()
    ids = [p["emp_id"] for p in j["people"]]
    assert j["ok"] and "IBI-0010" not in ids and "IBI-0009" not in ids and "IBI-0008" not in ids
    assert "IBI-0005" in ids and "IBI-0007" in ids                                        # Probation is included
    assert set(j["people"][0]) == {"emp_id", "name", "dept", "desig", "branch", "mgr", "status"}
    assert "email" not in json.dumps(j) and "hash" not in json.dumps(j)


# ---------------------------------------------------------------- Phase 2: every portal, and the per-person chat switch
def test_phase2_default_lets_every_portal_ask_but_only_for_a_person_who_holds_it(env):
    svc, _c, s, idc, sid = _stack(env)
    assert set(s.chat_apps) == {"hr", "sales", "ops", "placement"}
    got = {}
    for app in ("hr", "sales", "ops"):
        j = idc.post("/api/chat/ticket", json={"app": app, "secret": SECRETS[app], "sid": sid}).json()
        got[app] = j.get("ok") or j.get("why")
    assert got["hr"] is True and all(v is True or v == "not-eligible" for v in got.values())      # a portal the person does not hold gives no ticket


def test_the_directors_per_person_chat_switch(env):
    svc, _c, s, idc, sid = _stack(env)
    assert svc.chat_allowed("IBI-0002") is True                                               # no row = allowed
    ok, _ = svc.set_chat_access("IBI-0001", "IBI-0002", False, "10.0.0.5")
    assert ok and svc.chat_allowed("IBI-0002") is False
    assert idc.post("/api/chat/ticket", json=dict(HR, sid=sid)).json() == {"ok": False, "why": "not-eligible"}
    names = [p["emp_id"] for p in idc.post("/api/chat/directory", json=CHAT).json()["people"]]
    assert "IBI-0002" not in names and names                                                   # gone from the directory, everyone else stays
    assert [r["chat"] for r in svc.matrix() if r["emp_id"] == "IBI-0002"] == [False]
    svc.set_chat_access("IBI-0001", "IBI-0002", True)
    assert idc.post("/api/chat/ticket", json=dict(HR, sid=sid)).json()["ok"] is True
    actions = [r["action"] for r in svc.audit_rows(10, "IBI-0002", changes_only=True)]
    assert "chat.blocked" in actions and "chat.allowed" in actions                             # both changes are in the history
    assert svc.set_chat_access("IBI-0001", "NOBODY", False)[0] is False


def test_the_chat_switch_does_not_touch_sign_in_or_applications(env):
    svc, _c, s, idc, sid = _stack(env)
    before = svc.apps_for("IBI-0002")
    svc.set_chat_access("IBI-0001", "IBI-0002", False)
    assert svc.apps_for("IBI-0002") == before and svc.can_sign_in(svc.person("IBI-0002"))


# ---------------------------------------------------------------- 30-Dec-2026: out of office (from HRIntel; employee ID and last day only)
def _hr_away(s, rows, mark="auto"):
    import sqlite3
    con = sqlite3.connect(s.hr_db_path)
    con.execute("CREATE TABLE IF NOT EXISTS chat_away (emp_id TEXT PRIMARY KEY, d TEXT, until TEXT, at TEXT)")
    con.execute("CREATE TABLE IF NOT EXISTS setting (k TEXT PRIMARY KEY, v TEXT)")
    con.execute("DELETE FROM chat_away")
    con.execute("DELETE FROM setting WHERE k='chat_away_at'")
    for e, d, u in rows:
        con.execute("INSERT INTO chat_away VALUES (?,?,?,?)", (e, d, u, "x"))
    if mark:
        con.execute("INSERT INTO setting VALUES ('chat_away_at', ?)", (time.strftime("%Y-%m-%d %H:%M:%S") if mark == "auto" else mark,))
    con.commit()
    con.close()


def test_away_gives_only_id_and_last_day_for_today_and_for_people_who_may_chat(env):
    svc, _c, s, idc, _sid = _stack(env)
    today = time.strftime("%Y-%m-%d", time.localtime(svc.now()))
    assert idc.post("/api/chat/away", json=dict(HR)).status_code == 403                          # only the chat client asks
    assert idc.post("/api/chat/away", json={"app": "chat", "secret": "x"}).status_code == 403
    assert idc.post("/api/chat/away", json=CHAT).json() == {"ok": False, "why": "no-list", "people": []}   # HRIntel has not written a list yet
    svc.db.x("UPDATE person SET hr_status='Relieved' WHERE emp_id='IBI-0010'")
    _hr_away(s, [("IBI-0005", today, "2027-01-03"), ("IBI-0010", today, "2027-01-03"), ("IBI-0007", "2020-01-01", "2020-01-02")])
    j = idc.post("/api/chat/away", json=CHAT).json()
    assert j["ok"] and j["people"] == [{"emp_id": "IBI-0005", "until": "2027-01-03"}]            # not the relieved person, not an old day
    assert set(j) == {"ok", "as_of", "people"} and abs(j["as_of"] - time.time()) < 120
    assert "reason" not in json.dumps(j) and "type" not in json.dumps(j)
    _hr_away(s, [], mark="")
    assert idc.post("/api/chat/away", json=CHAT).json()["why"] == "no-list"                      # no time mark: "HR cannot say", never "nobody is away"
    _hr_away(s, [])
    assert idc.post("/api/chat/away", json=CHAT).json()["people"] == []


def test_away_is_off_with_chat_off(env):
    svc, _c, s, idc, _sid = _stack(env, enabled=False)
    assert idc.post("/api/chat/away", json=CHAT).json() == {"ok": False, "why": "off", "people": []}
