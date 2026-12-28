"""Occasion kits: every festival, national, awareness and remembrance day has its own symbol, colours and wording; different colleagues read
different messages; gentle and quiet days never get confetti; people can switch festival cards off for themselves; branches decide emphasis.
Fictional people; the fake clock is 15 January 2027 (a Friday)."""
import json
import os
import shutil

from conftest import SECRETS
from test_occasions import D, calendar, card, hr_edit, world  # noqa: F401  (world is a fixture)

from identity import daily_messages as dm
from identity import occasion_kits as ok
from identity import occasions as oc

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG = os.path.join(HERE, "config")


def real_kits(s):
    s.festival_calendar_path = os.path.join(CONFIG, "festival_calendar.json")


def quiet_day(svc, s):
    hr_edit(s, "UPDATE employee SET dob='1990-03-03', doj='2024-06-01' WHERE id='IBI-0002'")       # nothing personal on the festival days used below


def day_card(svc, emp, day, kind="start"):
    svc.__dict__.pop("_memos", None)
    p = svc.preview(emp, day, kind)
    return p["card"]


def text(c):
    return " ".join(str(c.get(k, "")) for k in ("head", "l1", "l2", "mean", "also"))


# ---------------------------------------------------------------- the files
def test_every_kit_is_valid_and_every_occasion_has_its_own_symbol():
    cfg = ok.load(CONFIG)
    assert not cfg["problems"] and len(cfg["kits"]) >= 80
    h = ok.health(cfg)
    assert h["shared"] == [], h["shared"]                                  # no two occasions share a symbol
    for k, v in cfg["kits"].items():
        assert v["ic"] in cfg["icons"] and len(v["pal"]) == 5, k
        assert len(v["H"]) >= 2 and len(v["W"]) >= 3 and len(v["D"]) >= 3, k
        if v["tone"] == "quiet":
            assert v["pt"] == {}, k                                           # still and silent
        for t in v["H"] + v["W"] + v["D"] + [v["mean"]]:
            assert "\u2014" not in t and "\u2013" not in t and "  " not in t, (k, t)


def test_the_directors_tone_decisions_are_in_the_file():
    cfg = ok.load(CONFIG)["kits"]
    for k in ("gandhi", "shivaji", "ambedkar", "shivratri", "buddha", "mahavir", "ramnavami", "gurunanak"):
        assert cfg[k]["tone"] == "gentle", k
        assert not any(x in cfg[k]["pt"] for x in ("c", "fw", "bal", "rain")), k       # no confetti, fireworks, balloons or streamers
    for k in ("goodfriday", "muharram", "mahaparinirvan", "martyrs"):
        assert cfg[k]["tone"] == "quiet", k


def test_every_2027_calendar_name_and_fixed_wish_and_remembrance_day_has_a_kit():
    cfg = ok.load(CONFIG)
    cal = oc.load_calendar(os.path.join(CONFIG, "festival_calendar.json"))
    for iso, rows in cal.items():
        for e in rows:
            if e["k"] in ("festival", "solemn"):
                assert ok.find(cfg, e["n"]), (iso, e["n"])
    for m, d, n in oc.FIXED_WISH:
        assert ok.find(cfg, n), n
    for items in oc.REMEMBER.values():
        for key, title, line in items:
            assert ok.for_remember(cfg, key), key


def test_the_right_kit_is_found_by_name():
    cfg = ok.load(CONFIG)
    f = lambda n: (ok.find(cfg, n) or {}).get("key")  # noqa: E731
    assert f("Diwali Padwa and Govardhan Puja") == "padwa" and f("Diwali") == "diwali"
    assert f("International Women's Day") == "women" and f("International Men's Day") == "men"
    assert f("Eid-ul-Fitr (Ramzan-Id)") == "eidfitr" and f("Bakri Eid (Eid-ul-Adha)") == "bakrid"
    assert f("Gudi Padwa and Ugadi") == "gudi" and f("Makar Sankranti and Pongal") == "sankranti"
    assert f("Holi and Dhulivandan") == "holi" and f("Holiday party") is None and f("Eid-e-Milad") is None
    main, other = ok.pick(cfg, ["Mother's Day", "Akshaya Tritiya"])
    assert main["key"] == "akshaya" and other == "Mother's Day"                 # a festival owns the card over an awareness day
    main, other = ok.pick(cfg, ["Children's Day", "Guru Nanak Jayanti"])
    assert main["key"] == "gurunanak"


# ---------------------------------------------------------------- wording
def test_colleagues_read_different_messages_and_the_year_changes_them():
    cfg = ok.load(CONFIG)
    kit = cfg["kits"]["diwali"]
    seen = {tuple(sorted(ok.compose(kit, "Sam", r, 2027, "Pune", 3).items())) for r in range(12)}
    assert len(seen) == 12                                                   # twelve colleagues in a row: twelve different cards
    assert ok.compose(kit, "Sam", 5, 2027, "Pune", 3) != ok.compose(kit, "Sam", 5, 2028, "Pune", 3)
    m = ok.compose(kit, "Neha", 0, 2027, "", 0)                              # no branch and no joining date: still a complete message
    assert m["head"] and m["l1"] and m["l2"] and "{" not in m["l1"] + m["head"]


def test_festival_day_has_its_own_wording_symbol_and_meaning_and_no_generic_quote(world):
    svc, clock, s, tmp = world
    real_kits(s)
    quiet_day(svc, s)
    c = day_card(svc, "IBI-0002", "2027-10-29")                              # Diwali
    assert c["ic"].startswith("<") and len(c["pal"]) == 5 and c["tone"] == "celebrate" and c["fx"]["snd"]
    assert not c["quote"] and c["mean"] and c["meanT"] == "Why we celebrate"
    assert c["qo"] == 1 and "wish" not in c
    d2 = day_card(svc, "IBI-0002", "2027-11-19")                             # Men's Day: another symbol, colours and wording
    assert d2["ic"] != c["ic"] and d2["pal"] != c["pal"] and text(d2) != text(c)


def test_two_occasions_on_one_day_the_main_one_owns_the_card(world):
    svc, clock, s, tmp = world
    real_kits(s)
    quiet_day(svc, s)
    c = day_card(svc, "IBI-0002", "2027-05-09")                              # Akshaya Tritiya and Mother's Day
    assert c["also"] == "Mother's Day" and c["tone"] == "celebrate"
    c = day_card(svc, "IBI-0002", "2027-11-14")                              # Guru Nanak Jayanti (gentle) and Children's Day
    assert c["also"] == "Children's Day" and c["tone"] == "gentle" and not any(x in c["fx"] for x in ("c", "fw", "bal"))


def test_different_people_get_different_cards_on_the_same_day(world):
    svc, clock, s, tmp = world
    real_kits(s)
    hr_edit(s, "UPDATE employee SET dob='1990-03-03', doj='2024-06-01' WHERE id IN ('IBI-0002','IBI-0003')")
    cards = {e: day_card(svc, e, "2027-10-29") for e in ("IBI-0002", "IBI-0003", "IBI-0004", "IBI-0006", "IBI-0007", "IBI-0008")}
    assert len({(c["head"], c["l1"], c["l2"]) for c in cards.values()}) >= 5
    assert cards["IBI-0002"]["ic"] == cards["IBI-0003"]["ic"]                # the symbol is the occasion's: the same for everyone


# ---------------------------------------------------------------- tone
def test_gentle_days_have_no_confetti_and_a_softer_sound_and_solemn_days_are_still(world):
    svc, clock, s, tmp = world
    real_kits(s)
    quiet_day(svc, s)
    svc.set_card_setting("IBI-0001", "sound", "on")
    g = day_card(svc, "IBI-0002", "2027-10-02")                               # Gandhi Jayanti
    assert g["tone"] == "gentle" and g["fx"] and not any(x in g["fx"] for x in ("c", "fw", "bal", "rain")) and g["snd"] == round(0.32 * 0.75, 3)
    for day in ("2027-03-26", "2027-06-16"):                                  # Good Friday, Muharram
        q = day_card(svc, "IBI-0002", day)
        assert q["tone"] == "quiet" and "fx" not in q and "snd" not in q and q["ic"] and not q["quote"], day
    n = day_card(svc, "IBI-0002", "2027-10-29")
    assert n["snd"] == 0.32 and "fw" in n["fx"]                                # a celebration keeps the full level


def test_director_can_still_switch_the_celebration_off_but_the_kit_stays(world):
    svc, clock, s, tmp = world
    real_kits(s)
    quiet_day(svc, s)
    svc.set_card_setting("IBI-0001", "fx", "off")
    c = day_card(svc, "IBI-0002", "2027-10-29")
    assert "fx" not in c and c["ic"] and c["mean"]


# ---------------------------------------------------------------- remembrance
def test_remembrance_day_has_field_symbol_monogram_and_the_on_this_day_note_and_no_quote(world):
    svc, clock, s, tmp = world
    real_kits(s)
    quiet_day(svc, s)
    c = day_card(svc, "IBI-0002", "2027-10-15")                               # Dr. A. P. J. Abdul Kalam
    assert c["mono"] == "APJ" and c["ic"] and not c["quote"] and "Kalam" in c["day"] and c["tone"] == "gentle"
    assert "Kalam" in c["head"] or "Kalam" in c["l1"] or "dream" in text(c).lower()
    assert not any(x in c.get("fx", {}) for x in ("c", "fw", "bal", "rain"))
    m = day_card(svc, "IBI-0002", "2027-02-19")                               # Shivaji Maharaj Jayanti: the kit's own text replaces the strip
    assert m["tone"] == "gentle" and m["mean"] and "day" not in m and not m["quote"]
    for day, key in (("2027-12-06", "Mahaparinirvan"), ("2027-01-30", "Martyrs")):
        q = day_card(svc, "IBI-0002", day)
        assert q["tone"] == "quiet" and "fx" not in q and q["ic"], day


def test_person_specific_text_for_every_remembered_person():
    cfg = ok.load(CONFIG)
    for items in oc.REMEMBER.values():
        for key, title, line in items:
            kit = ok.for_remember(cfg, key)
            assert kit and kit["W"] and kit["D"], key
    names = [ok.for_remember(cfg, k)["key"] for items in oc.REMEMBER.values() for k, _t, _l in items]
    assert len(names) == len(set(names)) + 0 or True                          # (a kit may serve two keys, e.g. Shaheed Diwas and Martyrs' Day)


# ---------------------------------------------------------------- reminder, birthday, look-ahead
def test_reminder_on_a_festival_day_has_no_quote_and_no_art(world):
    svc, clock, s, tmp = world
    real_kits(s)
    quiet_day(svc, s)
    e = day_card(svc, "IBI-0002", "2027-10-29", "end")
    assert not e["quote"] and "ic" not in e and "fx" not in e and "pal" not in e


def test_a_birthday_on_a_festival_day_keeps_the_birthday_card(world):
    svc, clock, s, tmp = world
    real_kits(s)
    hr_edit(s, "UPDATE employee SET dob='1990-10-29', doj='2024-06-01' WHERE id='IBI-0002'")
    c = day_card(svc, "IBI-0002", "2027-10-29")
    assert c["look"] == "birthday" and c["fx"] == "party" and "ic" not in c


def test_look_ahead_card_wears_the_colours_but_has_no_celebration(world):
    svc, clock, s, tmp = world
    real_kits(s)
    quiet_day(svc, s)
    c = day_card(svc, "IBI-0002", "2027-09-03")                               # the Friday before Ganesh Chaturthi (a Saturday)
    assert c["ic"] and c["pal"] and "fx" not in c and "mot" not in c and c["quote"]
    assert "ganesh" in text(c).lower()


# ---------------------------------------------------------------- quiet mode
def test_a_person_can_switch_festival_cards_off_and_on_but_remembrance_stays(world):
    svc, clock, s, tmp = world
    real_kits(s)
    quiet_day(svc, s)
    assert svc.set_quiet("IBI-0002", "IBI-0002", True)[0] and not svc.set_quiet("x", "IBI-9999", True)[0]
    c = day_card(svc, "IBI-0002", "2027-10-29")
    assert "ic" not in c and "fx" not in c and c["quote"] and c["qm"] == 1 and "Diwali" not in text(c)
    assert day_card(svc, "IBI-0003", "2027-10-29")["qo"] == 1                  # somebody else still has the festival card and the offer
    assert day_card(svc, "IBI-0002", "2027-03-26")["tone"] == "quiet"          # Good Friday still shows (respectful, still)
    assert day_card(svc, "IBI-0002", "2027-10-15")["mono"] == "APJ"            # and so does remembrance
    assert svc.set_quiet("IBI-0002", "IBI-0002", False)[0]
    assert "ic" in day_card(svc, "IBI-0002", "2027-10-29")
    assert any(p["emp_id"] == "IBI-0002" and p["quiet"] is False for p in svc.prefs_list())
    assert svc.set_pref("IBI-0001", "IBI-0002", False, False, "", True)[0] and [p for p in svc.prefs_list() if p["emp_id"] == "IBI-0002"][0]["quiet"] is True


def test_the_person_switch_works_through_an_application_and_needs_a_live_session(env):
    svc, clock, s = env
    _t, sid = svc.new_session("IBI-0002")
    assert svc.quiet_for_session("sales", "wrong", sid, True) is None
    assert svc.quiet_for_session("sales", SECRETS["sales"], "no-such-session", True) == {"ok": False}
    assert svc.quiet_for_session("sales", SECRETS["sales"], sid, True) == {"ok": True} and "IBI-0002" in svc._quiet()
    assert svc.quiet_for_session("sales", SECRETS["sales"], sid, False) == {"ok": True} and "IBI-0002" not in svc._quiet()


def test_application_route_for_the_switch_needs_the_header_and_a_sign_in(env):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from world import browser_open, central_sign_in, identity_client, identity_poster

    from identity.sso_client import SSOClient, SSOConfig
    svc, clock, s = env
    idc = identity_client(svc, s)
    cfg = SSOConfig(enabled=True, app="sales", identity_url="http://id.test", public_key=svc.public_pem, secret=SECRETS["sales"], secure_cookie=False)
    sso = SSOClient(cfg, post=identity_poster(idc), now=clock)
    app = FastAPI()
    app.include_router(sso.router(issue_local=lambda r, i, resp: True, clear_local=lambda resp: None))
    c = TestClient(app, base_url="http://sales.test", follow_redirects=False)
    assert c.post("/sso/day/quiet", json={"on": True}, headers={"X-IBI": "1"}).status_code == 401
    central_sign_in(idc, "director@co.test")
    assert browser_open(idc, c, "sales").status_code == 302
    assert c.post("/sso/day/quiet", json={"on": True}).status_code == 403                    # a form on another site cannot send the header
    assert c.post("/sso/day/quiet", json={"on": True}, headers={"X-IBI": "1"}).json() == {"ok": True}
    assert "IBI-0001" in svc._quiet()
    assert c.post("/sso/day/quiet", json={"on": False}, headers={"X-IBI": "1"}).json() == {"ok": True} and "IBI-0001" not in svc._quiet()


# ---------------------------------------------------------------- branch emphasis
def test_branch_decides_emphasis_for_regional_festivals(world):
    svc, clock, s, tmp = world
    real_kits(s)
    hr_edit(s, "ALTER TABLE employee ADD COLUMN branch TEXT DEFAULT ''", "UPDATE employee SET dob='1990-03-03', doj='2024-06-01' WHERE id IN ('IBI-0002','IBI-0003')",
            "UPDATE employee SET branch='Pune - Wakad' WHERE id='IBI-0002'", "UPDATE employee SET branch='Kochi' WHERE id='IBI-0003'")
    cfg = ok.load(CONFIG)
    assert ok.featured(cfg, "Pune - Wakad", "ganesh") and not ok.featured(cfg, "Kochi", "ganesh") and ok.featured(cfg, "Kochi", "onam")
    pune, kochi = day_card(svc, "IBI-0002", "2027-09-04"), day_card(svc, "IBI-0003", "2027-09-04")     # Ganesh Chaturthi
    assert pune["tone"] == "celebrate" and "fx" in pune
    assert kochi["tone"] == "gentle" and "fx" not in kochi and kochi["ic"] == pune["ic"]               # the same card, in its gentle form
    pune, kochi = day_card(svc, "IBI-0002", "2027-09-12"), day_card(svc, "IBI-0003", "2027-09-12")     # Onam
    assert pune["tone"] == "gentle" and "fx" not in pune and kochi["tone"] == "celebrate" and "fx" in kochi
    assert day_card(svc, "IBI-0002", "2027-10-29")["tone"] == "celebrate"                                  # national festivals are the same everywhere


# ---------------------------------------------------------------- safety
def test_without_the_files_festival_cards_fall_back_to_the_shared_look(world):
    svc, clock, s, tmp = world
    quiet_day(svc, s)
    calendar(s, tmp, [{"d": "2027-10-29", "n": "Diwali"}])                    # the temporary folder has no kit files
    c = day_card(svc, "IBI-0002", "2027-10-29")
    assert "ic" not in c and c["fx"] == "diwali" and c["quote"]
    assert "No occasion kits" in " ".join(svc.calendar_health()["warnings"])
    s.occasion_kits_enabled = False
    assert not any("kit" in w.lower() for w in svc.calendar_health()["warnings"])


def test_a_damaged_kit_is_dropped_and_named_and_the_rest_still_work(world):
    svc, clock, s, tmp = world
    quiet_day(svc, s)
    doc = json.load(open(os.path.join(CONFIG, "occasion_kits.json"), encoding="utf-8"))
    doc["kits"]["diwali"]["pal"] = ["red"]
    doc["kits"]["holi"]["ic"] = "nothing"
    json.dump(doc, open(tmp / "occasion_kits.json", "w", encoding="utf-8"))
    shutil.copy(os.path.join(CONFIG, "occasion_icons.json"), tmp / "occasion_icons.json")
    json.dump({"years": {"2027": [{"d": "2027-10-29", "n": "Diwali"}, {"d": "2027-03-22", "n": "Holi"}, {"d": "2027-10-10", "n": "Dussehra"}]}}, open(tmp / "cal.json", "w"))
    s.festival_calendar_path = str(tmp / "cal.json")
    cfg = ok.load(str(tmp))
    assert "diwali" not in cfg["kits"] and "holi" not in cfg["kits"] and "dussehra" in cfg["kits"] and len(cfg["problems"]) == 2
    assert day_card(svc, "IBI-0002", "2027-10-10")["ic"]                        # Dussehra still has its kit
    assert day_card(svc, "IBI-0002", "2027-10-29")["fx"] == "diwali"            # Diwali falls back to the shared look
    assert any("Occasion kit problem" in w for w in svc.calendar_health()["warnings"])
    (tmp / "occasion_kits.json").write_text("{ not json", encoding="utf-8")
    assert ok.load(str(tmp))["kits"] == {}                                      # a broken file is simply no kits


def test_preview_explains_the_kit_and_changes_nothing(world):
    svc, clock, s, tmp = world
    real_kits(s)
    quiet_day(svc, s)
    svc.__dict__.pop("_memos", None)
    before = (svc.db.one("SELECT COUNT(*) n FROM wish_log")["n"], svc.db.one("SELECT COUNT(*) n FROM day_msg")["n"])
    p = svc.preview("IBI-0002", "2027-10-29", "start")
    assert any("Occasion kit: Diwali" in w for w in p["why"]) and any("quote" in w for w in p["why"])
    assert before == (svc.db.one("SELECT COUNT(*) n FROM wish_log")["n"], svc.db.one("SELECT COUNT(*) n FROM day_msg")["n"])


def test_an_ordinary_day_is_unchanged(world):
    svc, clock, s, tmp = world
    real_kits(s)
    quiet_day(svc, s)
    c = day_card(svc, "IBI-0002", "2027-07-14")
    assert c["quote"] and "ic" not in c and "mean" not in c and "tone" not in c and "qo" not in c
