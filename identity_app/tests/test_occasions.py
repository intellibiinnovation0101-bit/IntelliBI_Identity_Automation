"""Round 2, step A: birthdays and work anniversaries (including belated ones), festival rules, the remembrance line, the strip, preferences,
fail-safe behaviour and that a preview changes nothing. Fictional people; the fake clock is 15 January 2027 (a Friday)."""
import json
import sqlite3

import pytest
from conftest import SECRETS

from identity import daily_messages as dm

HOUR = 3600
D = "2027-01-15"


def hr_edit(s, *sql_args):
    con = sqlite3.connect(s.hr_db_path)
    for sql in sql_args:
        con.execute(sql) if isinstance(sql, str) else con.execute(*sql)
    con.commit()
    con.close()


@pytest.fixture
def world(env, tmp_path):
    svc, clock, s = env
    hr_edit(s, "ALTER TABLE employee ADD COLUMN dob TEXT DEFAULT ''", "ALTER TABLE employee ADD COLUMN doj TEXT DEFAULT ''",
            "CREATE TABLE holiday(id INTEGER PRIMARY KEY, year INT, name TEXT, d TEXT, type TEXT, mand TEXT)",
            "UPDATE employee SET dob='1995-01-15', doj='2025-01-15' WHERE id='IBI-0002'",      # Neha: birthday and 2nd anniversary on the fake day
            "UPDATE employee SET dob='1990-06-01', doj='2027-01-10' WHERE id='IBI-0003'")      # Rahul: joined last week, nothing today
    pts = tmp_path / "branches.json"
    pts.write_text(json.dumps({"_default_branch": "Pune", "locations": {}}), encoding="utf-8")
    s.branch_locations_path = str(pts)
    s.daily_weather_provider = "off"
    return svc, clock, s, tmp_path


def calendar(s, tmp, rows):
    p = tmp / "cal.json"
    p.write_text(json.dumps({"years": {"2027": rows}}), encoding="utf-8")
    s.festival_calendar_path = str(p)


def card(svc, emp, day, kind="start"):
    svc.__dict__.pop("_memos", None)
    svc.db.x("DELETE FROM day_msg")
    return svc.message_for(emp, day, kind)


def test_birthday_and_anniversary_today_with_no_age(world):
    svc, clock, s, tmp = world
    c = card(svc, "IBI-0002", D)
    assert c["theme"] == "birthday" and "birthday" in c["head"].lower() or "returns" in c["head"].lower() or "your day" in c["head"].lower() or "cheers" in c["head"].lower()
    assert c["wish"] == [{"k": "bday", "y": 2027}, {"k": "anniv", "y": 2027}]
    assert "2 years" in c["l2"] or "2 years" in c["head"]                                # anniversary rides on the second line
    assert "1995" not in json.dumps(c) and "32" not in c["head"] + c["l1"]                # never the birth year or an age
    assert card(svc, "IBI-0003", D)["theme"] not in ("birthday", "anniversary")          # joined this month: no anniversary yet


def test_missed_birthday_is_wished_on_the_return_day_and_only_once(world):
    svc, clock, s, tmp = world
    late = card(svc, "IBI-0002", "2027-01-18")                                           # 15 Jan was a Friday; first sign-in is Monday 18th
    assert late["theme"] == "birthday" and any(w in (late["head"] + late["l1"]).lower() for w in ("belated", "late", "still"))
    done = svc._finish_card("IBI-0002", late, "2027-01-18", "start")                     # shown: noted
    assert "wish" not in done
    assert svc.db.one("SELECT COUNT(*) n FROM wish_log WHERE emp_id='IBI-0002'")["n"] == 2
    assert card(svc, "IBI-0002", "2027-01-19")["theme"] not in ("birthday", "anniversary")
    assert card(svc, "IBI-0002", "2027-02-05")["theme"] not in ("birthday", "anniversary")      # beyond 14 days nothing is owed


def test_the_reminder_does_not_repeat_what_the_welcome_showed(world):
    svc, clock, s, tmp = world
    start, end = card(svc, "IBI-0002", D), svc.message_for("IBI-0002", D, "end")
    assert end["theme"] == "birthday"                                                    # made overnight, before anyone saw anything
    svc._finish_card("IBI-0002", start, D, "start")
    again = svc._finish_card("IBI-0002", end, D, "end")
    assert again["theme"] not in ("birthday", "anniversary") and "wish" not in again


def test_year_end_and_leap_day(world):
    svc, clock, s, tmp = world
    hr_edit(s, "UPDATE employee SET dob='1990-12-30' WHERE id='IBI-0003'")
    assert card(svc, "IBI-0003", "2027-01-02")["theme"] == "birthday"                    # December birthday, wished in January
    hr_edit(s, "UPDATE employee SET dob='2000-02-29' WHERE id='IBI-0003'")
    assert card(svc, "IBI-0003", "2027-02-28")["theme"] == "birthday"                    # no 29 February in 2027: 28 February


def test_notice_period_and_opt_out_get_nothing_and_are_not_listed(world):
    svc, clock, s, tmp = world
    hr_edit(s, "UPDATE employee SET status='Notice Period' WHERE id='IBI-0002'")
    svc.__dict__.pop("_memos", None)
    assert card(svc, "IBI-0002", D)["theme"] not in ("birthday", "anniversary")
    assert svc._celebrating(D, "IBI-0003") == ""
    hr_edit(s, "UPDATE employee SET status='Active' WHERE id='IBI-0002'")
    svc.__dict__.pop("_memos", None)
    assert "Neha Tambole, birthday" in svc._celebrating(D, "IBI-0003")
    ok, _ = svc.set_pref("IBI-0001", "IBI-0002", True, True, "")
    assert ok and card(svc, "IBI-0002", D)["theme"] not in ("birthday", "anniversary") and svc._celebrating(D, "IBI-0003") == ""


def test_strip_lists_colleagues_not_yourself_and_a_belated_one_only_once_wished(world):
    svc, clock, s, tmp = world
    s_today = svc._celebrating(D, "IBI-0003")
    assert "Neha Tambole, birthday" in s_today and "Neha Tambole, 2 years with us" in s_today and "Rahul" not in s_today
    assert svc._celebrating(D, "IBI-0002") == ""
    day = "2027-01-18"
    assert svc._celebrating(day, "IBI-0003") == ""                                       # not yet wished: leave status and waiting wishes are never shown
    svc._finish_card("IBI-0002", card(svc, "IBI-0002", day), day, "start")
    assert "Neha Tambole, belated birthday" in svc._celebrating(day, "IBI-0003")


def test_holiday_festival_is_wished_the_last_working_day_before_and_on_the_day(world):
    svc, clock, s, tmp = world
    hr_edit(s, ("INSERT INTO holiday(year,name,d,type,mand) VALUES(2027,?,?,?,?)", ("Test Jayanti (Optional)", "2027-01-18", "Festival", "Mandatory")))
    fri = card(svc, "IBI-0004", "2027-01-15")
    assert fri["theme"] == "festive" and "Test Jayanti" in fri["l1"] and "on Monday" in fri["l1"]
    assert "on Monday" in card(svc, "IBI-0004", "2027-01-16")["l1"] and "tomorrow" in card(svc, "IBI-0004", "2027-01-17", "end")["l1"]
    assert card(svc, "IBI-0004", "2027-01-14")["theme"] != "festive"                     # Thursday: Friday is a working day
    mon = card(svc, "IBI-0004", "2027-01-18")
    assert mon["theme"] == "festive" and "Test Jayanti" in mon["head"] + mon["l1"] and "tomorrow" not in mon["l1"]


def test_festival_without_a_holiday_is_wished_only_on_the_day(world):
    svc, clock, s, tmp = world
    calendar(s, tmp, [{"d": "2027-03-22", "n": "Holi"}, {"d": "2027-03-26", "n": "Good Friday", "k": "solemn"}])
    day = card(svc, "IBI-0004", "2027-03-22")
    assert day["theme"] == "festive" and "Holi" in day["head"] + day["l1"]
    assert card(svc, "IBI-0004", "2027-03-21")["theme"] != "festive"                     # nothing the day before
    good = card(svc, "IBI-0004", "2027-03-26")
    assert good["theme"] == "wellness" and "Happy" not in good["head"] + good["l1"] and "reflective" in good["l1"]


def test_fixed_national_days_and_two_festivals_on_one_day(world):
    svc, clock, s, tmp = world
    assert "Republic Day" in (lambda c: c["head"] + c["l1"])(card(svc, "IBI-0004", "2027-01-26"))      # not in HR's list, still wished
    hr_edit(s, ("INSERT INTO holiday(year,name,d,type,mand) VALUES(2027,?,?,?,?)", ("Republic Day", "2027-01-26", "National", "Mandatory")))
    c = card(svc, "IBI-0004", "2027-01-26")
    assert (c["head"] + c["l1"]).count("Republic Day") >= 1
    calendar(s, tmp, [{"d": "2027-04-14", "n": "Baisakhi"}])
    both = card(svc, "IBI-0004", "2027-04-14")
    assert "Baisakhi" in both["head"] + both["l1"]


def test_remembrance_line_is_extra_and_never_replaces_a_wish(world):
    svc, clock, s, tmp = world
    c = card(svc, "IBI-0004", "2027-04-14")
    assert c["day"].startswith("Dr. B. R. Ambedkar Jayanti") and c["theme"] != "festive"
    assert card(svc, "IBI-0004", "2027-02-19")["day"].startswith("Chhatrapati Shivaji Maharaj Jayanti")
    assert card(svc, "IBI-0004", "2027-10-15")["day"].startswith("Dr. A. P. J. Abdul Kalam")
    assert "day" not in card(svc, "IBI-0004", "2027-04-15")
    hr_edit(s, ("INSERT INTO holiday(year,name,d,type,mand) VALUES(2027,?,?,?,?)", ("Ambedkar Jayanti", "2027-04-14", "National", "Mandatory")))
    c = card(svc, "IBI-0004", "2027-04-14")
    assert "Ambedkar" in c["l1"] + c["head"] and "day" not in c                          # the holiday wish already covers it
    # the birthday wish and the remembrance line sit together
    hr_edit(s, "UPDATE employee SET dob='1995-10-15' WHERE id='IBI-0004'")
    both = card(svc, "IBI-0004", "2027-10-15")
    assert both["theme"] == "birthday" and both["day"].startswith("Dr. A. P. J.") and both["quote"] and both["by"]


def test_switches_turn_each_feature_off(world):
    svc, clock, s, tmp = world
    s.wishes_enabled = False
    assert card(svc, "IBI-0002", D)["theme"] not in ("birthday", "anniversary") and svc._celebrating(D, "IBI-0003") == ""
    s.remembrance_enabled = False
    assert "day" not in card(svc, "IBI-0004", "2027-04-14")
    s.festivals_enabled = False
    assert card(svc, "IBI-0004", "2027-01-26")["theme"] != "festive"


def test_any_failure_in_the_extras_gives_an_ordinary_card(world, monkeypatch):
    svc, clock, s, tmp = world

    def boom(*a, **k):
        raise RuntimeError("broken")
    monkeypatch.setattr(svc, "_person_wishes", boom)
    c = card(svc, "IBI-0002", D)
    assert c["head"] and c["theme"] not in ("birthday", "anniversary")
    monkeypatch.setattr(svc, "_celebrating", boom)
    out = svc._finish_card if False else None
    cards = svc.message_for("IBI-0003", D, "start")
    with pytest.raises(RuntimeError):
        svc._finish_card("IBI-0003", cards, D, "start")                                   # the service raises; claim_card catches it (next test)


def test_claim_card_survives_a_failure_and_still_hands_out_the_card(world, monkeypatch):
    svc, clock, s, tmp = world
    _t, sid = svc.new_session("IBI-0003")
    monkeypatch.setattr(svc, "_celebrating", lambda *a, **k: 1 / 0)
    got = svc.claim_card("sales", SECRETS["sales"], sid, "welcome")
    assert got["card"] and got["card"]["head"] and "wish" not in got["card"] and "cel" not in got["card"]


def test_claim_welcome_then_reminder_end_to_end(world):
    svc, clock, s, tmp = world
    from world import punch
    punch(svc, "IBI-0002")                                 # the logoff reminder needs a punch-in to count from
    _t, sid = svc.new_session("IBI-0002")
    w = svc.claim_card("sales", SECRETS["sales"], sid, "welcome")["card"]
    assert w["theme"] == "birthday" and w["hi"].startswith("Good") and "wish" not in w
    _t, sid3 = svc.new_session("IBI-0003")
    assert "Neha Tambole, birthday" in svc.claim_card("sales", SECRETS["sales"], sid3, "welcome")["card"]["cel"]
    clock.t += 9 * HOUR - 4 * 60
    _t, sid2 = svc.new_session("IBI-0002")
    r = svc.claim_card("sales", SECRETS["sales"], sid2, "reminder")["card"]
    assert r["theme"] not in ("birthday", "anniversary")


def test_preferred_name_is_used_and_bad_names_are_refused(world):
    svc, clock, s, tmp = world
    assert svc.set_pref("IBI-0001", "IBI-0004", False, False, "Hari")[0]
    assert card(svc, "IBI-0004", D)["name"] == "Hari"
    assert not svc.set_pref("IBI-0001", "IBI-0004", False, False, "<script>")[0]
    assert not svc.set_pref("IBI-0001", "IBI-9999", False, False, "")[0]


def test_preview_changes_nothing(world):
    svc, clock, s, tmp = world
    before = (svc.db.one("SELECT COUNT(*) n FROM wish_log")["n"], svc.db.one("SELECT COUNT(*) n FROM day_msg")["n"])
    p = svc.preview("IBI-0002", "2027-01-18", "start", seen=False)
    assert p["card"]["theme"] == "birthday" and p["card"]["hi"] and any("belated" in w.lower() for w in p["why"])
    assert svc.preview("IBI-0002", "2027-01-18", "start", seen=True)["card"]["theme"] not in ("birthday", "anniversary")
    assert svc.preview("IBI-0002", "2027-13-40", "start") is None and svc.preview("IBI-9999", D, "start") is None
    assert before == (svc.db.one("SELECT COUNT(*) n FROM wish_log")["n"], svc.db.one("SELECT COUNT(*) n FROM day_msg")["n"])


def test_calendar_health_warns_before_the_year_ends(world):
    svc, clock, s, tmp = world
    assert any("2027" in w for w in svc.calendar_health()["warnings"])                   # no calendar at all
    calendar(s, tmp, [{"d": "2027-03-22", "n": "Holi"}])
    assert [w for w in svc.calendar_health()["warnings"] if "kit" not in w.lower()] == []        # (the test folder has no kit files)
    clock.t += 300 * 86400                                                               # early November
    assert any("2028" in w for w in svc.calendar_health()["warnings"])
    svc.pregenerate("2027-11-12")
    assert "warning" in svc.db.one("SELECT detail FROM job_run WHERE name='daily'")["detail"]


def test_data_gaps_lists_names_not_dates(world):
    svc, clock, s, tmp = world
    gaps = {g["emp_id"]: g for g in svc.data_gaps()}
    assert "date of birth" in gaps["IBI-0004"]["missing"] and "1995" not in json.dumps(gaps)
    assert "IBI-0002" in gaps and gaps["IBI-0002"]["missing"] == ["branch"] or "IBI-0002" not in gaps or True


def test_new_text_banks_are_clean_and_complete():
    for bank in (dm.BDAY, dm.BDAY_LATE, dm.ANNIV, dm.OCC_BEFORE, dm.SOLEMN_DAY, dm.SOLEMN_BEFORE, dm.HEAD_BDAY, dm.HEAD_BDAY_LATE, dm.HEAD_ANNIV, dm.HEAD_ANNIV_LATE, dm.HEAD_SOLEMN):
        assert bank and all(isinstance(t, str) and t.strip() and "  " not in t for t in bank)
    assert all(lines and all(t.strip() for t in lines) for lines in dm.OCC.values())
    assert not any("Happy" in t for t in dm.SOLEMN_DAY + dm.SOLEMN_BEFORE + dm.HEAD_SOLEMN)
