"""Phase 3: branch weather, festivals from HR's holiday list, two messages per person made overnight, no repeats in 30 days."""
import json
import sqlite3

import pytest
from conftest import SECRETS

from identity import daily_messages as dm, weather

HOUR = 3600
IST = 330 * 60


def hr_edit(s, *sql_args):
    con = sqlite3.connect(s.hr_db_path)
    for sql in sql_args:
        con.execute(sql) if isinstance(sql, str) else con.execute(*sql)
    con.commit()
    con.close()


@pytest.fixture
def world(env, tmp_path):
    svc, clock, s = env
    hr_edit(s, "ALTER TABLE employee ADD COLUMN branch TEXT DEFAULT ''",
            "UPDATE employee SET branch='Pune – Wakad' WHERE id IN ('IBI-0002','IBI-0003','IBI-0004')",
            "UPDATE employee SET branch='Nagpur – Civil Lines' WHERE id='IBI-0005'",     # a branch without a known location
            "CREATE TABLE holiday(id INTEGER PRIMARY KEY, year INT, name TEXT, d TEXT, type TEXT, mand TEXT)")
    pts = tmp_path / "branches.json"
    pts.write_text(json.dumps({"_default_branch": "Pune – Wakad", "locations": {"Pune – Wakad": [18.6, 73.76]}}), encoding="utf-8")
    s.branch_locations_path = str(pts)
    s.daily_weather_provider = "fake"
    calls = []
    weather.PROVIDERS["fake"] = lambda lat, lon, day: calls.append((lat, lon, day)) or {"cond": "rain", "tmax": 24.0}
    yield svc, clock, s, calls
    weather.PROVIDERS.pop("fake", None)


def today(svc):
    return svc._day_key(svc.now())


def test_weather_is_read_once_per_branch_per_day_by_the_nightly_job_only(world):
    svc, clock, s, calls = world
    r = svc.pregenerate()
    assert r["weather"] == 1 and len(calls) == 1 and calls[0][:2] == (18.6, 73.76)       # one branch with a location, one call
    svc.pregenerate()
    assert len(calls) == 1                                                                 # cached for the day
    assert svc.db.one("SELECT cond FROM weather")["cond"] == "rain"


def test_rain_theme_and_weather_line_for_the_branch_and_not_for_another(world):
    svc, clock, s, calls = world
    svc.pregenerate()
    harish = svc.message_for("IBI-0004", today(svc), "end")
    assert harish["theme"] == "rain" and "rain" in (harish["l1"] + harish["head"]).lower()
    blank = svc.message_for("IBI-0001", today(svc), "end")                                  # blank branch -> default branch
    assert blank["theme"] == "rain"
    nagpur = svc.message_for("IBI-0005", today(svc), "end")                                 # no location: no weather line, no rain theme
    assert nagpur["theme"] != "rain" and "rain" not in nagpur["l1"].lower()


def test_provider_off_or_failing_means_no_weather_and_no_error(world):
    svc, clock, s, calls = world
    s.daily_weather_provider = "off"
    assert svc.pregenerate()["weather"] == 0 and calls == []
    s.daily_weather_provider = "fake"
    weather.PROVIDERS["fake"] = lambda *a: None
    svc.db.x("DELETE FROM day_msg")
    assert svc.pregenerate()["weather"] == 0
    assert svc.message_for("IBI-0004", today(svc), "end")["theme"] != "rain"


def test_weather_classification():
    assert weather.classify(30, 80, 0) == "rain" and weather.classify(30, 10, 5) == "rain"
    assert weather.classify(38, 10, 0) == "hot" and weather.classify(22, 10, 0) == "cool" and weather.classify(30, 10, 0) == "sunny"


def test_festival_from_the_hr_holiday_list_today_and_the_evening_before(world):
    svc, clock, s, calls = world
    s.daily_weather_provider = "off"
    d = today(svc)
    tomorrow = svc._day_key(svc.now() + 86400)
    hr_edit(s, ("INSERT INTO holiday(year,name,d,type,mand) VALUES(2027,?,?,?,?)", ("Ganesh Chaturthi", d, "Festival", "Mandatory")),
            ("INSERT INTO holiday(year,name,d,type,mand) VALUES(2027,?,?,?,?)", ("Ramzan-Id (Id-ul-Fitr)", tomorrow, "Festival", "Mandatory")))
    start = svc.message_for("IBI-0004", d, "start")
    assert start["theme"] == "festive" and "Ganesh Chaturthi" in start["head"] + start["l1"] and "Ganesh" in start["l1"]
    end = svc.message_for("IBI-0004", d, "end")                                              # today's festival still wins in the evening
    assert end["theme"] == "festive" and "Ganesh" in end["l1"]
    hr_edit(s, ("DELETE FROM holiday WHERE d=?", (d,)))
    svc.db.x("DELETE FROM day_msg")
    svc.__dict__.pop("_memos", None)                                                         # (the festival lookup is kept for 5 minutes)
    eve = svc.message_for("IBI-0004", d, "end")                                              # the day before Id: the greeting goes out in the evening
    assert eve["theme"] == "festive" and "Ramzan-Id" in eve["l1"] and "tomorrow" in eve["l1"] and "(" not in eve["head"]
    morn = svc.message_for("IBI-0004", d, "start")                                           # the morning too: the last working day before a holiday
    assert morn["theme"] == "festive" and "Ramzan-Id" in morn["l1"] and "tomorrow" in morn["l1"]


def test_message_is_made_once_and_is_the_same_everywhere(world):
    svc, clock, s, calls = world
    a = svc.message_for("IBI-0002", today(svc), "start")
    b = svc.message_for("IBI-0002", today(svc), "start")
    assert a == b and svc.db.one("SELECT COUNT(*) n FROM day_msg")["n"] == 1


def test_nothing_repeats_within_thirty_days(world):
    svc, clock, s, calls = world
    s.daily_weather_provider = "off"
    sigs = []
    for i in range(70):
        day = svc._day_key(svc.now() + i * 86400)
        for kind in ("start", "end"):
            c = svc.message_for("IBI-0003", day, kind)
            sigs.append((kind, dm.signature(c)))
    for kind in ("start", "end"):
        seq = [x[1] for x in sigs if x[0] == kind]
        for i in range(len(seq)):
            assert seq[i] not in seq[max(0, i - 30):i]


def test_pregenerate_makes_two_for_each_person_who_can_sign_in_and_is_repeatable(world):
    svc, clock, s, calls = world
    svc.db.x("UPDATE person SET suspended=1 WHERE emp_id='IBI-0010'")
    svc.db.x("UPDATE person SET hr_status='Relieved' WHERE emp_id='IBI-0009'")
    r = svc.pregenerate()
    assert r["messages"] == 16 and svc.db.one("SELECT COUNT(*) n FROM day_msg")["n"] == 16
    assert svc.pregenerate()["messages"] == 16 and svc.db.one("SELECT COUNT(*) n FROM day_msg")["n"] == 16
    assert svc.db.one("SELECT detail FROM job_run WHERE name='daily'")["detail"]


def test_old_rows_are_cleared_and_the_job_runs_once_a_day_after_two(world):
    svc, clock, s, calls = world
    day_start = (int(clock.t) + IST) // 86400 * 86400 - IST
    clock.t = day_start + 1 * HOUR                                   # 01:00: not yet
    assert not svc.nightly_due()
    clock.t = day_start + 2 * HOUR + 60
    assert svc.nightly_due()
    svc.db.x("INSERT INTO day_msg VALUES('IBI-0002','2020-01-01','end','{}')")
    svc.pregenerate()
    assert not svc.nightly_due()
    assert svc.db.one("SELECT COUNT(*) n FROM day_msg WHERE day='2020-01-01'")["n"] == 0
    clock.t += 24 * HOUR
    assert svc.nightly_due()


def test_cards_use_the_stored_message_and_the_greeting_follows_the_hour(world):
    svc, clock, s, calls = world
    day_start = (int(clock.t) + IST) // 86400 * 86400 - IST
    clock.t = day_start + 9 * HOUR + 1800
    svc.pregenerate()
    _tok, sid = svc.new_session("IBI-0004")
    c = svc.claim_card("sales", SECRETS["sales"], sid, "welcome")["card"]
    stored = svc.message_for("IBI-0004", today(svc), "start")
    assert (c["head"], c["l1"], c["l2"], c["quote"]) == (stored["head"], stored["l1"], stored["l2"], stored["quote"])
    assert c["hi"] == "Good morning, Harish" and c["theme"] == "rain"


def test_hr_database_without_branch_or_holiday_is_fine(env):
    svc, clock, s = env                                              # the plain test HR database has neither column nor table
    c = svc.message_for("IBI-0002", svc._day_key(svc.now()), "end")
    assert c["head"] and c["theme"] != "festive"


def test_hr_can_add_quotes_lines_and_festival_greetings(tmp_path):
    (tmp_path / dm.EXTRA_FILE).write_text(json.dumps({
        "quotes": [{"t": "A test quote.", "a": "A. Person", "g": ["growth"]}, {"t": "", "a": "x"}, "bad"],
        "end": {"appreciation": ["Extra thanks line."], "nonsense": ["ignored"]},
        "occasions": {"Founders Day": ["Happy Founders Day to everyone at IntelliBI."]}}), encoding="utf-8")
    before = (len(dm.QUOTES), len(dm.CAT["appreciation"]))
    dm._extra_loaded[0] = None
    dm.load_extra(str(tmp_path))
    assert (len(dm.QUOTES), len(dm.CAT["appreciation"])) == (before[0] + 1, before[1] + 1)
    assert dm.compose("E", "Sam", 20800, 1, "start", "morning", occ="Founders Day")["l1"] == "Happy Founders Day to everyone at IntelliBI."
    dm.QUOTES.pop()
    dm.CAT["appreciation"].pop()
    dm.OCC.pop("founders day")
    dm._extra_loaded[0] = None
