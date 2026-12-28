"""Logoff alert for a person working in another tab: when it is allowed, that only one tab or portal notifies, and that it never logs anyone off."""
from conftest import SECRETS
from test_working_day import HOUR, advance, claim, morning, sid_of


def day(svc, sid, app="sales"):
    return svc.day(app, SECRETS[app], sid)


def near_logoff(env, seconds_left):
    svc, clock, s = env
    morning(clock)
    sid = sid_of(svc)
    claim(svc, sid, "welcome")
    advance(svc, clock, sid, 9 * HOUR - seconds_left)
    return svc, clock, sid


def test_alert_is_not_due_early_and_is_offered_once_per_stage_to_one_tab_or_portal(env):
    svc, clock, sid = near_logoff(env, 6 * 60)
    assert day(svc, sid)["al"] == 1
    assert claim(svc, sid, "alert1") == {"alert": 0, "owed": 0}              # six minutes left: not yet
    clock.t += 90
    first = claim(svc, sid, "alert1")
    assert first == {"alert": 1, "owed": 1, "m": 5}                          # 4.5 minutes left reads as 5
    assert claim(svc, sid, "alert1", "hr") == {"alert": 0, "owed": 1, "m": 5}    # another portal: no second notification, but its tab may flash
    assert claim(svc, sid, "alert1") == {"alert": 0, "owed": 1, "m": 5}


def test_one_repeat_a_minute_before_logoff_and_nothing_after_logoff(env):
    svc, clock, sid = near_logoff(env, 4 * 60)
    assert claim(svc, sid, "alert1")["alert"] == 1
    assert claim(svc, sid, "alert2") == {"alert": 0, "owed": 0}              # four minutes left: too early for the repeat
    clock.t += 3 * 60 + 5
    got = claim(svc, sid, "alert2")
    assert got["alert"] == 1 and got["m"] == 1
    assert claim(svc, sid, "alert2")["alert"] == 0                           # a single repeat
    clock.t += 120
    assert claim(svc, sid, "alert1") == {"alert": 0, "owed": 0} and claim(svc, sid, "alert2") == {"alert": 0, "owed": 0}      # past logoff: it would be untrue


def test_a_tab_that_wakes_late_still_alerts_while_time_is_left(env):
    svc, clock, sid = near_logoff(env, 4 * 60)
    clock.t += 200                                                           # a sleeping tab wakes with 40 seconds left
    assert claim(svc, sid, "alert1")["alert"] == 1


def test_no_alert_once_the_reminder_card_has_been_shown_or_acknowledged_by_returning(env):
    svc, clock, sid = near_logoff(env, 4 * 60)
    assert claim(svc, sid, "alert1")["alert"] == 1
    assert claim(svc, sid, "reminder")["card"]                               # the person came back: the card is shown
    assert day(svc, sid)["r"] == 0
    clock.t += 200
    assert claim(svc, sid, "alert2") == {"alert": 0, "owed": 0}              # so no repeat
    assert svc.db.one("SELECT COUNT(*) n FROM session WHERE revoked_at=0")["n"] >= 1      # and nobody was logged out


def test_the_directors_switch_and_the_starting_value(env):
    svc, clock, sid = near_logoff(env, 4 * 60)
    assert svc.card_settings()["alert"] is True
    ok, _ = svc.set_card_setting("director", "alert", "off")
    assert ok and svc.card_settings()["alert"] is False
    assert day(svc, sid)["al"] == 0
    assert claim(svc, sid, "alert1") == {"alert": 0, "owed": 0}
    assert svc.set_card_setting("director", "alert", "maybe")[0] is False
    svc.set_card_setting("director", "alert", "on")
    assert claim(svc, sid, "alert1")["alert"] == 1


def test_alerts_need_the_cards_and_the_clock_and_the_right_secret(env):
    svc, clock, sid = near_logoff(env, 4 * 60)
    assert svc.claim_card("sales", "wrong", sid, "alert1") is None
    svc.s.workday_cards_enabled = False
    assert claim(svc, sid, "alert1") == {"alert": 0, "owed": 0}
    svc.s.workday_cards_enabled = True
    svc.s.workday_enabled = False
    assert claim(svc, sid, "alert1") == {"alert": 0, "owed": 0}


def test_a_person_gets_their_own_alert(env):
    svc, clock, sid = near_logoff(env, 4 * 60)
    other = sid_of(svc, "IBI-0003")
    assert claim(svc, other, "alert1") == {"alert": 0, "owed": 0}            # their own day has hours left
    assert claim(svc, sid, "alert1")["alert"] == 1
