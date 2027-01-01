"""Header clock (working day): the daily record, the application route, and that reading it never keeps a session alive."""
from conftest import SECRETS
from fastapi.testclient import TestClient
from world import browser_open, central_sign_in, identity_client, identity_poster, punch

from identity.sso_client import SSOClient, SSOConfig
from fastapi import FastAPI

HOUR = 3600
IST = 330 * 60


def sid_of(svc, emp="IBI-0002"):
    _tok, sid = svc.new_session(emp)
    punch(svc, emp)                                        # the day starts at the biometric punch-in: this person punches in as they sign in
    return sid


def test_first_sign_in_starts_the_day_and_logoff_is_nine_hours_later(env):
    svc, clock, s = env
    sid = sid_of(svc)
    d = svc.day("sales", SECRETS["sales"], sid)
    assert d["enabled"] and d["start"] == int(clock.t) and d["logoff"] == int(clock.t) + 9 * HOUR and d["hours"] == 9 and d["now"] == int(clock.t)


def test_later_sign_ins_and_other_portals_do_not_restart_it(env):
    svc, clock, s = env
    first = int(clock.t)
    sid_of(svc)
    clock.t += 3 * HOUR
    sid2 = sid_of(svc)                                     # signs in again (new browser, new portal)
    for app in ("sales", "hr", "ops"):
        assert svc.day(app, SECRETS[app], sid2)["start"] == first
    assert svc.db.one("SELECT COUNT(*) n FROM work_day WHERE emp_id='IBI-0002'")["n"] == 1


def test_each_person_has_their_own_day(env):
    svc, clock, s = env
    a = sid_of(svc, "IBI-0002")
    clock.t += HOUR
    b = sid_of(svc, "IBI-0003")
    assert svc.day("sales", SECRETS["sales"], b)["start"] == svc.day("sales", SECRETS["sales"], a)["start"] + HOUR


def test_next_morning_is_a_new_day(env):
    svc, clock, s = env
    sid_of(svc)
    clock.t += 24 * HOUR
    sid = sid_of(svc)
    d = svc.day("sales", SECRETS["sales"], sid)
    assert d["start"] == int(clock.t)
    assert svc.db.one("SELECT COUNT(*) n FROM work_day WHERE emp_id='IBI-0002'")["n"] == 2


def test_a_late_evening_past_midnight_stays_one_day(env):
    svc, clock, s = env
    # move the clock to 20:00 India time, then sign in; at 01:00 the next calendar day the same day still applies
    day_start = (int(clock.t) + IST) // 86400 * 86400 - IST
    clock.t = day_start + 20 * HOUR
    sid_of(svc)
    start = int(clock.t)
    clock.t += 5 * HOUR
    sid = sid_of(svc)                                      # a fresh sign-in after midnight (new calendar day), 5 h in
    d = svc.day("sales", SECRETS["sales"], sid)
    assert d["start"] == start and d["logoff"] == start + 9 * HOUR


def test_after_logoff_time_passes_a_new_sign_in_after_midnight_starts_a_new_day(env):
    svc, clock, s = env
    day_start = (int(clock.t) + IST) // 86400 * 86400 - IST
    clock.t = day_start + 20 * HOUR
    sid_of(svc)
    clock.t += 10 * HOUR                                   # 06:00 next day, 10 h later: past the 9 h
    sid = sid_of(svc)
    assert svc.day("sales", SECRETS["sales"], sid)["start"] == int(clock.t)


def test_reading_the_clock_is_not_activity(env):
    svc, clock, s = env
    sid = sid_of(svc)
    seen = svc.db.one("SELECT last_seen FROM session WHERE sid=?", (sid,))["last_seen"]
    clock.t += 20 * 60
    assert svc.day("sales", SECRETS["sales"], sid)["enabled"]
    assert svc.db.one("SELECT last_seen FROM session WHERE sid=?", (sid,))["last_seen"] == seen
    clock.t += s.idle_minutes * 60                         # the idle timeout is still counted from the last real activity
    assert svc.day("sales", SECRETS["sales"], sid) == {"enabled": False, "state": "ended"}


def test_ended_or_unknown_session_gets_nothing(env):
    svc, clock, s = env
    sid = sid_of(svc)
    assert svc.day("sales", SECRETS["sales"], "nope") == {"enabled": False, "state": "ended"}
    svc.db.x("UPDATE session SET revoked_at=1 WHERE sid=?", (sid,))
    assert svc.day("sales", SECRETS["sales"], sid)["enabled"] is False


def test_wrong_application_secret_is_refused(env):
    svc, clock, s = env
    sid = sid_of(svc)
    assert svc.day("sales", "wrong", sid) is None
    assert svc.day("nonexistent", "x", sid) is None


def test_central_switch_off_and_hours_setting(env):
    svc, clock, s = env
    sid = sid_of(svc)
    s.workday_hours = 8.5
    d = svc.day("hr", SECRETS["hr"], sid)
    assert d["logoff"] - d["start"] == int(8.5 * HOUR)
    s.workday_enabled = False
    assert svc.day("hr", SECRETS["hr"], sid) == {"enabled": False}
    before = svc.db.one("SELECT COUNT(*) n FROM work_day")["n"]
    sid_of(svc, "IBI-0003")                                # switched off: no records are kept
    assert svc.db.one("SELECT COUNT(*) n FROM work_day")["n"] == before


def test_server_route_requires_app_secret_and_works_without_browser_header(env):
    svc, clock, s = env
    idc = identity_client(svc, s)
    sid = sid_of(svc)
    r = idc.post("/api/day", json={"app": "sales", "secret": SECRETS["sales"], "sid": sid})
    assert r.status_code == 200 and r.json()["enabled"] and r.headers["cache-control"] == "no-store"
    assert idc.post("/api/day", json={"app": "sales", "secret": "bad", "sid": sid}).status_code == 403


def test_application_route_and_cache(env):
    svc, clock, s = env
    idc = identity_client(svc, s)
    calls = []
    base = identity_poster(idc)

    def post(path, body):
        calls.append(path)
        return base(path, body)
    cfg = SSOConfig(enabled=True, app="sales", identity_url="http://id.test", public_key=svc.public_pem, secret=SECRETS["sales"], secure_cookie=False)
    sso = SSOClient(cfg, post=post, now=clock)
    app = FastAPI()
    app.include_router(sso.router(issue_local=lambda r, i, resp: True, clear_local=lambda resp: None))
    c = TestClient(app, base_url="http://sales.test", follow_redirects=False)
    assert c.get("/sso/day").json() == {"enabled": False}  # not signed in through the central service: nothing, and no call to identity
    assert "/api/day" not in calls
    # sign in the way a browser does
    central_sign_in(idc, "director@co.test")
    rr = browser_open(idc, c, "sales")
    assert rr.status_code == 302, rr.text[:300]
    calls.clear()
    d1 = c.get("/sso/day")
    assert d1.status_code == 200 and d1.json()["enabled"] and d1.headers["cache-control"] == "no-store"
    c.get("/sso/day")
    c.get("/sso/day")
    assert calls.count("/api/day") == 1                    # three page views, one call to identity
    clock.t += 16
    c.get("/sso/day")
    assert calls.count("/api/day") == 2


# ------------------------------------------------------------------ Phase 2: the welcome and the logoff reminder
def claim(svc, sid, kind, app="sales"):
    return svc.claim_card(app, SECRETS[app], sid, kind)


def advance(svc, clock, sid, seconds, app="sales"):
    """Move the clock on in half-hour steps, the person working all the time (so the idle timeout does not end the session)."""
    end = clock.t + seconds
    while clock.t < end:
        clock.t = min(clock.t + 1800, end)
        svc.check(app, SECRETS[app], sid)


def morning(clock):
    """Put the clock at 09:30 India time on its current day."""
    day_start = (int(clock.t) + IST) // 86400 * 86400 - IST
    clock.t = day_start + 9 * HOUR + 1800


def test_welcome_is_owed_once_at_a_morning_sign_in_and_only_one_portal_gets_it(env):
    svc, clock, s = env
    morning(clock)
    sid = sid_of(svc)
    sid2 = sid_of(svc)                                     # same person, another browser or portal
    assert svc.day("sales", SECRETS["sales"], sid)["w"] == 1
    got = claim(svc, sid, "welcome")
    c = got["card"]
    assert c["kind"] == "start" and c["hi"] == "Good morning, Neha" and c["head"] and c["l1"] and c["l2"] and c["quote"] and c["by"]
    assert claim(svc, sid2, "welcome", "hr") == {"card": None}          # the second portal gets nothing
    assert claim(svc, sid, "welcome") == {"card": None}
    assert svc.day("hr", SECRETS["hr"], sid2)["w"] == 0


def test_afternoon_greeting_and_no_welcome_for_a_sign_in_after_five(env):
    svc, clock, s = env
    morning(clock)
    clock.t += 4 * HOUR + 1800                             # 14:00
    sid = sid_of(svc)
    assert claim(svc, sid, "welcome")["card"]["hi"] == "Good afternoon, Neha"
    svc2, clock2, s2 = env
    day_start = (int(clock.t) + IST) // 86400 * 86400 - IST
    clock.t = day_start + 18 * HOUR                        # 18:00: too late in the day for a start-of-day welcome
    sid3 = sid_of(svc, "IBI-0003")
    assert svc.day("sales", SECRETS["sales"], sid3)["w"] == 0 and claim(svc, sid3, "welcome") == {"card": None}


def test_welcome_not_owed_when_the_page_is_first_opened_much_later_than_sign_in(env):
    svc, clock, s = env
    morning(clock)
    sid = sid_of(svc)
    clock.t += 50 * 60
    assert svc.day("sales", SECRETS["sales"], sid)["w"] == 0


def test_reminder_appears_five_minutes_before_logoff_once(env):
    svc, clock, s = env
    morning(clock)
    sid = sid_of(svc)
    claim(svc, sid, "welcome")
    assert claim(svc, sid, "reminder") == {"card": None}                # far too early
    advance(svc, clock, sid, 9 * HOUR - 6 * 60)
    d = svc.day("sales", SECRETS["sales"], sid)
    assert d["r"] == 1 and d["rm"] == 5 and d["logoff"] - d["now"] == 360
    assert claim(svc, sid, "reminder") == {"card": None}                # six minutes left: not yet
    clock.t += 90
    got = claim(svc, sid, "reminder")["card"]
    assert got["kind"] == "end" and got["hi"] == "Good evening, Neha" and "minute" not in (got["head"] + got["l1"] + got["l2"]).lower()
    assert claim(svc, sid, "reminder") == {"card": None}                # once a day
    clock.t += 60
    assert svc.day("sales", SECRETS["sales"], sid)["r"] == 0
    assert svc.db.one("SELECT COUNT(*) n FROM session WHERE revoked_at=0")["n"] >= 1      # nobody was logged out


def test_reminder_shown_if_the_page_is_opened_after_the_five_minute_mark_but_not_hours_later(env):
    svc, clock, s = env
    morning(clock)
    sid = sid_of(svc)
    advance(svc, clock, sid, 9 * HOUR - 60)
    assert claim(svc, sid, "reminder")["card"]
    sid2 = sid_of(svc, "IBI-0003")                         # signs in with 1 minute left of the common clock: own day starts now
    assert claim(svc, sid2, "reminder") == {"card": None}   # nine hours away for them
    s.workday_hours = 1
    sid3 = sid_of(svc, "IBI-0004")
    advance(svc, clock, sid3, 3 * HOUR, "hr")              # two hours past their logoff and never asked: the reminder is no longer owed
    assert svc.day("hr", SECRETS["hr"], sid3)["r"] == 0


def test_cards_switch_off_separately_from_the_clock(env):
    svc, clock, s = env
    morning(clock)
    sid = sid_of(svc)
    s.workday_cards_enabled = False
    d = svc.day("sales", SECRETS["sales"], sid)
    assert d["enabled"] and "w" not in d and "r" not in d
    assert claim(svc, sid, "welcome") == {"card": None}
    s.workday_reminder_minutes = 10
    s.workday_cards_enabled = True
    advance(svc, clock, sid, 9 * HOUR - 9 * 60)
    assert claim(svc, sid, "reminder")["card"]             # the lead time is a setting


def test_messages_differ_day_to_day_and_person_to_person_and_contain_only_general_lines():
    from identity import daily_messages as m
    days = range(20800, 20830)
    for emp, kind in (("IBI-0002", "end"), ("IBI-0002", "start"), ("IBI-0003", "end")):
        msgs = [m.compose(emp, "Neha Tambole", n, (n + 3) % 7, kind, "morning") for n in days]
        for a, b in zip(msgs, msgs[1:]):
            assert (a["head"], a["l1"], a["l2"], a["quote"]) != (b["head"], b["l1"], b["l2"], b["quote"])
        assert len({x["l2"] for x in msgs}) >= 8                       # variety across a month
    one = [m.compose(e, "Sam", 20800, 0, "end", "morning")["l2"] for e in ("IBI-%04d" % i for i in range(1, 11))]
    assert len(set(one)) >= 4                                          # ten people on one day do not all get the same line
    assert m.first_name("  rahul  GAWADE ") == "Rahul" and m.first_name("") == "there"
    assert all(q[1] and q[0] for q in m.QUOTES)


def test_application_claim_route_needs_the_browser_header_and_a_sign_in(env):
    svc, clock, s = env
    morning(clock)
    idc = identity_client(svc, s)
    cfg = SSOConfig(enabled=True, app="sales", identity_url="http://id.test", public_key=svc.public_pem, secret=SECRETS["sales"], secure_cookie=False)
    sso = SSOClient(cfg, post=identity_poster(idc), now=clock)
    app = FastAPI()
    app.include_router(sso.router(issue_local=lambda r, i, resp: True, clear_local=lambda resp: None))
    c = TestClient(app, base_url="http://sales.test", follow_redirects=False)
    assert c.post("/sso/day/claim", json={"kind": "welcome"}, headers={"X-IBI": "1"}).status_code == 401
    central_sign_in(idc, "director@co.test")
    assert browser_open(idc, c, "sales").status_code == 302
    assert c.post("/sso/day/claim", json={"kind": "welcome"}).status_code == 403          # a form on another site cannot send the header
    got = c.post("/sso/day/claim", json={"kind": "welcome"}, headers={"X-IBI": "1"}).json()
    assert got["card"]["hi"] == "Good morning, IntelliBI" and got["kind"] == "welcome"      # 29-Dec-2026: was "Intellibi"; the company name keeps its spelling
    assert c.post("/sso/day/claim", json={"kind": "welcome"}, headers={"X-IBI": "1"}).json() == {"card": None}
    assert c.post("/sso/day/claim", json={"kind": "bogus"}, headers={"X-IBI": "1"}).json() == {"card": None}
    js = c.get("/sso/cards.js")
    assert js.status_code == 200 and "__ibiCards" in js.text and "/sso/logout" in js.text


# ---------------------------------------------------------------- the day starts at the biometric punch-in (HRIntel), not at the sign-in
def _punches(svc, rows, emp="IBI-0002", bio="23", in_m=None):
    import sqlite3
    con = sqlite3.connect(svc.s.hr_db_path)
    try:
        con.execute("ALTER TABLE employee ADD COLUMN bio TEXT")
    except sqlite3.OperationalError:
        pass
    con.execute("UPDATE employee SET bio=? WHERE id=?", (bio, emp))
    con.execute("CREATE TABLE IF NOT EXISTS raw_punch(id INTEGER PRIMARY KEY, user_id TEXT, at TEXT)")
    con.executemany("INSERT INTO raw_punch(user_id,at) VALUES(?,?)", [(bio, a) for a in rows])
    con.execute("CREATE TABLE IF NOT EXISTS attendance_day(emp_id TEXT, d TEXT, in_m INTEGER)")
    if in_m is not None:
        con.execute("INSERT INTO attendance_day VALUES(?,?,?)", (emp, "2027-01-15", in_m))
    con.commit()
    con.close()


def signin_only(svc, emp="IBI-0002"):
    _tok, sid = svc.new_session(emp)                       # signs in without punching
    return sid


def test_day_starts_at_the_first_punch_of_the_day(env):
    svc, clock, s = env
    _punches(svc, ["2027-01-15 09:05:30", "2027-01-15 13:00:00", "2027-01-14 18:30:00"])
    sid = signin_only(svc)                                 # signs in at 13:30 India time
    d = svc.day("sales", SECRETS["sales"], sid)
    assert d["state"] == "ok" and d["src"] == "punch" and d["start"] == int(clock.t) - (4 * HOUR + 24 * 60 + 30)
    assert d["logoff"] == d["start"] + 9 * HOUR and d["th"] == [330 * 60, 530 * 60]


def test_not_yet_loaded_is_a_wait_never_a_missing_punch(env):
    """1-Jan-2027: a person punched in, signed in, and the portal said "Punch-In Not Detected", because somebody else's punch was already in
    HRIntel. The loader runs on a schedule: a punch newer than HRIntel's data is not loaded yet, which is a wait."""
    svc, clock, s = env
    _punches(svc, ["2027-01-15 09:00:00"], emp="IBI-0003", bio="24")          # others' punches from the 9:20 load are in; this person punched after that load
    d = svc.day("sales", SECRETS["sales"], signin_only(svc))                   # signs in at 13:30, data reaches only 09:00
    assert d["state"] == "sync" and d["start"] is None
    _punches(svc, ["2027-01-15 13:35:00"], emp="IBI-0003", bio="24")          # the data reaches past the sign-in but by less than the grace minutes
    assert svc.day("sales", SECRETS["sales"], signin_only(svc))["state"] == "sync"


def test_no_punch_means_no_countdown_and_the_portal_sign_in_never_starts_it(env):
    svc, clock, s = env
    sid = signin_only(svc)                                 # signs in at 13:30 India time
    clock.t += 20 * 60
    _punches(svc, ["2027-01-15 13:50:00"], emp="IBI-0003", bio="24")          # HRIntel's data now reaches well past the sign-in, and this person is not in it
    d = svc.day("sales", SECRETS["sales"], sid)
    assert d["enabled"] and d["state"] == "missing" and d["start"] is None and d["logoff"] is None and d["src"] == "none"
    assert d["r"] == 0 and d["al"] == 0 and d["w"] == 1                       # no reminder or alert without a logoff time; the welcome is not affected
    assert svc.claim_card("sales", SECRETS["sales"], sid, "reminder") == {"card": None}
    assert svc.claim_card("sales", SECRETS["sales"], sid, "alert1") == {"alert": 0, "owed": 0}
    clock.t += 3 * HOUR
    assert svc.day("sales", SECRETS["sales"], signin_only(svc))["state"] == "missing"       # a later sign-in does not start it either
    clock.t -= 3 * HOUR + 20 * 60


def test_nobody_has_punched_yet_is_a_sync_delay_not_a_missing_punch(env):
    svc, clock, s = env
    d = svc.day("sales", SECRETS["sales"], signin_only(svc))
    assert d["state"] == "sync" and d["start"] is None and d["logoff"] is None
    svc.s.hr_db_path = svc.s.hr_db_path + ".missing"                           # HRIntel's data cannot be read at all
    d2 = svc.day("sales", SECRETS["sales"], signin_only(svc, "IBI-0003"))
    assert d2["state"] == "sync" and d2["start"] is None


def test_a_punch_that_arrives_later_starts_the_timer_from_the_actual_punch_time(env):
    svc, clock, s = env
    _punches(svc, ["2027-01-15 09:30:00"], emp="IBI-0003", bio="24")
    sid = signin_only(svc)
    assert svc.day("sales", SECRETS["sales"], sid)["state"] == "sync"             # punched a moment ago: not loaded yet
    clock.t += 20                                                              # the attendance load brings this person's punch in; same session, no new sign-in
    _punches(svc, ["2027-01-15 09:00:00"])
    d = svc.day("sales", SECRETS["sales"], sid)
    assert d["state"] == "ok" and d["start"] == int(1800000000) - (4 * HOUR + 30 * 60) and d["r"] == 1
    assert svc.day("hr", SECRETS["hr"], sid)["start"] == d["start"] and svc.day("ops", SECRETS["ops"], sid)["start"] == d["start"]   # the same start in every portal


def test_a_punch_once_seen_is_kept_when_hrintel_cannot_be_read_later(env):
    svc, clock, s = env
    _punches(svc, ["2027-01-15 09:00:00"])
    sid = signin_only(svc)
    first = svc.day("sales", SECRETS["sales"], sid)
    assert first["state"] == "ok"
    svc.s.hr_db_path = svc.s.hr_db_path + ".missing"
    again = svc.day("sales", SECRETS["sales"], sid)
    assert again["state"] == "ok" and again["start"] == first["start"]         # a failed attendance read never resets or hides the timer


def test_in_time_of_the_attendance_day_is_used_when_there_is_no_raw_punch(env):
    svc, clock, s = env
    _punches(svc, [], in_m=9 * 60 + 10)
    d = svc.day("sales", SECRETS["sales"], signin_only(svc))
    assert d["state"] == "ok" and d["src"] == "punch" and d["start"] == int(clock.t) - (4 * HOUR + 20 * 60)


def test_person_without_a_device_id_or_a_future_punch_is_missing_not_signed_in(env):
    svc, clock, s = env
    sid = signin_only(svc)
    sid3 = signin_only(svc, "IBI-0003")
    clock.t += 20 * 60
    _punches(svc, ["2027-01-15 13:50:00"], emp="IBI-0004", bio="25")           # HRIntel's data reaches past both sign-ins
    _punches(svc, ["2027-01-15 09:00:00"], bio="")
    assert svc.day("sales", SECRETS["sales"], sid)["state"] == "missing"
    _punches(svc, ["2027-01-15 23:00:00"], emp="IBI-0003", bio="24")           # later than now: not plausible
    d = svc.day("sales", SECRETS["sales"], sid3)
    assert d["state"] == "missing" and d["start"] is None and d["w"] == 1


def test_a_late_punch_on_a_person_with_a_sign_in_keeps_the_welcome_following_the_sign_in(env):
    svc, clock, s = env
    _punches(svc, ["2027-01-15 08:00:00"], emp="IBI-0003", bio="24")
    d = svc.day("sales", SECRETS["sales"], signin_only(svc, "IBI-0003"))       # punched at 08:00, signs in at 13:30 -> day started long ago
    assert d["state"] == "ok" and d["w"] == 1                                    # the welcome is owed for a first sign-in, whatever the punch time


# ---------------------------------------------------------------- the Director gets no clock, no logoff reminder and no alert
def test_director_gets_no_clock_reminder_or_alert_but_keeps_the_welcome(env):
    svc, clock, s = env
    s.workday_no_clock_for = ["IBI-0001"]
    d = svc.day("sales", SECRETS["sales"], sid_of(svc, "IBI-0001"))
    assert d["enabled"] and d["clock"] == 0 and d["r"] == 0 and d["al"] == 0 and d["w"] == 1
    other = svc.day("sales", SECRETS["sales"], sid_of(svc, "IBI-0002"))
    assert "clock" not in other and other["r"] == 1                      # everybody else is unchanged
    sid = sid_of(svc, "IBI-0001")
    assert svc.claim_card("sales", SECRETS["sales"], sid, "welcome")["card"]          # the welcome is still given
    clock.t += 9 * HOUR - 60
    assert svc.claim_card("sales", SECRETS["sales"], sid, "reminder") == {"card": None}   # no reminder even at logoff time
    assert svc.claim_card("sales", SECRETS["sales"], sid, "alert1")["alert"] == 0
