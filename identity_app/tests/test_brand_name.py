"""28-Dec-2026: people are shown with the company name spelt IntelliBI."""
from identity.brand import brand_name
from identity.employees import clean_name


def test_names_from_the_master_use_the_brand_spelling():
    assert clean_name("  Intellibi   Director ") == "IntelliBI Director"
    assert clean_name("Neha Tambole") == "Neha Tambole"
    assert brand_name("info@intellibiinnovationstechnologies.in") == "info@intellibiinnovationstechnologies.in"


# ---- 29-Dec-2026: the welcome card greeted the Director with "Intellibi" (the first word of the name was re-capitalised) ----
import json  # noqa: E402

from conftest import SECRETS  # noqa: E402

from identity.daily_messages import first_name  # noqa: E402

IST = 330 * 60


def test_the_greeting_name_keeps_the_brand_spelling_and_a_name_as_it_is_written():
    for typed in ("IntelliBI Director", "Intellibi Director", "intellibi director", "INTELLIBI DIRECTOR", "  IntelliBi  Director"):
        assert first_name(typed) == "IntelliBI", typed
    assert first_name("neha tambole") == "Neha" and first_name("NEHA TAMBOLE") == "Neha" and first_name("Neha Tambole") == "Neha"
    assert first_name("McCarthy Jones") == "McCarthy"           # a name with its own capitals is not flattened
    assert first_name("") == "there" and first_name(None) == "there"


def _morning(svc, clock):
    clock.t = (int(clock.t) + IST) // 86400 * 86400 - IST + 9 * 3600 + 1800      # 09:30 India time
    return svc._day_key(svc.now())


def test_the_directors_card_says_intellibi_everywhere(env):
    svc, clock, _s = env                                        # the test Employee Master spells the name "Intellibi Director"
    day = _morning(svc, clock)
    made = svc.message_for("IBI-0001", day, "start")
    assert made["name"] == "IntelliBI" and "Intellibi" not in json.dumps(made)
    _tok, sid = svc.new_session("IBI-0001")
    c = svc.claim_card("sales", SECRETS["sales"], sid, "welcome")["card"]
    assert c["hi"] == "Good morning, IntelliBI" and "Intellibi" not in json.dumps(c)
    shown = svc.preview("IBI-0001", day, "end")["card"]         # what the Director sees on the Daily cards page
    assert shown["hi"] == "Good evening, IntelliBI" and "Intellibi" not in json.dumps(shown)
    assert svc._people()["IBI-0001"]["name"] == "IntelliBI Director"          # the name in "celebrating today" lines and lists


def test_a_card_kept_from_before_the_rule_and_a_name_typed_by_hand_are_put_right_too(env):
    svc, clock, _s = env
    day = _morning(svc, clock)
    old = dict(svc.message_for("IBI-0001", day, "start"), head="A calm start, Intellibi", name="Intellibi", l1="INTELLIBI wishes you a good day.")
    svc.db.x("UPDATE day_msg SET body=? WHERE emp_id='IBI-0001' AND day=? AND kind='start'", (json.dumps(old), day))     # as the nightly job stored it
    kept = svc.message_for("IBI-0001", day, "start")
    assert (kept["head"], kept["name"], kept["l1"]) == ("A calm start, IntelliBI", "IntelliBI", "IntelliBI wishes you a good day.")
    _tok, sid = svc.new_session("IBI-0001")
    c = svc.claim_card("hr", SECRETS["hr"], sid, "welcome")["card"]
    assert c["head"] == "A calm start, IntelliBI" and c["hi"] == "Good morning, IntelliBI"
    assert svc.set_pref("IBI-0001", "IBI-0003", False, False, "intellibi")[0]      # a preferred name typed in small letters
    assert svc.message_for("IBI-0003", day, "start")["name"] == "IntelliBI"
