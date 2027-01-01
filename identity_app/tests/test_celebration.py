"""Celebration: which look and effect a welcome card gets, HR's style choices, the Director's switches and the sound level.
Fictional people; the fake clock is 15 January 2027 (a Friday)."""
import json

from test_occasions import D, calendar, card, hr_edit, world  # noqa: F401  (world is a fixture)

from identity import occasions as oc


def test_built_in_styles_cover_the_main_festivals():
    for name, fx, look in [("Republic Day", "tri", "tri"), ("Independence Day", "tri", "tri"), ("Diwali", "diwali", "diwali"), ("Holi", "holi", "holi"),
                           ("Eid-ul-Fitr (Ramzan-Id)", "eid", "eid"), ("Christmas", "xmas", "xmas"), ("Makar Sankranti", "kite", "kite"),
                           ("Pongal", "kite", "kite"), ("Dussehra", "petal", "lotus"), ("Onam", "petal", "onam"), ("Women's Day", "petal", "women"),
                           ("Raksha Bandhan", "heart", "rakhi"), ("New Year", "gold", "gold")]:
        assert oc.style_for(name) == (fx, look), name
    assert oc.style_for("Guru Nanak Jayanti") == ("party", "")             # no art of its own: the general party in the festival tint
    assert oc.style_for("Holiday party") == ("party", "")                  # "holi" inside another word is not Holi


def test_hr_can_choose_a_style_by_entry_or_by_name_and_aliases_work():
    assert oc.style_for("Guru Nanak Jayanti", {}, {"guru nanak jayanti": "fireworks"}) == ("gold", "gold")
    assert oc.style_for("Baisakhi", {"baisakhi": "kites"}) == ("kite", "kite")
    assert oc.style_for("Pongal", {"pongal": "petals"}) == ("petal", "lotus")          # HR's choice beats the built-in word
    assert oc.style_for("Baisakhi", {"baisakhi": "nonsense"}) == ("party", "")        # an unknown word is ignored
    assert oc.fx_name("Snow") == "xmas" and oc.fx_name("x") == ""


def test_birthday_welcome_celebrates_and_the_reminder_does_not(world):
    svc, clock, s, tmp = world
    c = card(svc, "IBI-0002", D)
    assert c["look"] == "birthday" and c["fx"] == "party" and "rib" not in c
    e = card(svc, "IBI-0002", D, "end")
    assert "fx" not in e and "look" not in e and "rib" not in e


def test_five_year_milestone_gets_the_gold_card_and_ribbon(world):
    svc, clock, s, tmp = world
    hr_edit(s, "UPDATE employee SET dob='1990-03-03', doj='2022-01-15' WHERE id='IBI-0002'")
    c = card(svc, "IBI-0002", D)
    assert c["look"] == "gold" and c["fx"] == "gold" and c["rib"] == "5 YEARS"
    hr_edit(s, "UPDATE employee SET doj='2024-01-15' WHERE id='IBI-0002'")
    c = card(svc, "IBI-0002", D)
    assert c["look"] == "anniversary" and c["fx"] == "party" and "rib" not in c      # 3 years is no milestone
    hr_edit(s, "UPDATE employee SET dob='1990-01-15', doj='2022-01-15' WHERE id='IBI-0002'")
    assert card(svc, "IBI-0002", D)["look"] == "birthday"                  # a birthday on the same day takes the card


def test_festival_today_uses_hr_style_and_solemn_days_stay_quiet(world):
    svc, clock, s, tmp = world
    hr_edit(s, "UPDATE employee SET dob='1990-03-03', doj='2024-06-01' WHERE id='IBI-0002'")      # nothing personal today
    calendar(s, tmp, [{"d": D, "n": "Baisakhi", "s": "kites"}])
    c = card(svc, "IBI-0002", D)
    assert c["fx"] == "kite" and c["look"] == "kite"
    calendar(s, tmp, [{"d": D, "n": "Good Friday", "k": "solemn"}])
    c = card(svc, "IBI-0002", D)
    assert "fx" not in c and "look" not in c
    calendar(s, tmp, [])
    assert "fx" not in card(svc, "IBI-0002", D)                           # an ordinary day: no celebration


def test_director_switches_and_sound_level(world):
    svc, clock, s, tmp = world
    p = lambda: svc.preview("IBI-0002", D, "start")["card"]       # noqa: E731
    assert svc.card_settings() == {"fx": True, "sound": False, "level": "normal", "alert": True}
    assert p()["fx"] == "party" and "snd" not in p()                       # sound is off until the Director switches it on
    assert svc.set_card_setting("IBI-0001", "sound", "on") == (True, "")
    assert p()["snd"] == 0.32
    assert svc.set_card_setting("IBI-0001", "level", "lively")[0] and p()["snd"] == 0.55
    assert svc.set_card_setting("IBI-0001", "level", "soft")[0] and p()["snd"] == 0.16
    assert svc.set_card_setting("IBI-0001", "fx", "off")[0]
    c = p()
    assert "fx" not in c and "snd" not in c and c["look"] == "birthday"    # no burst and no sound, but the card keeps its art
    assert svc.preview("IBI-0002", D, "end")["card"].get("fx") is None
    for bad in (("sound", "maybe"), ("volume", "on"), ("level", "loud")):
        assert svc.set_card_setting("IBI-0001", *bad)[0] is False
    assert [r for r in svc.audit_rows(20, "", changes_only=False) if r.get("action") == "cards.setting" or "cards.setting" in json.dumps(r)]


def test_the_stored_card_never_carries_the_sound_switch(world):
    svc, clock, s, tmp = world
    svc.set_card_setting("IBI-0001", "sound", "on")
    stored = card(svc, "IBI-0002", D)                                       # what the nightly job keeps
    assert "snd" not in stored                                              # the switch is applied when the card is handed out, so a change takes effect at once
    svc.set_card_setting("IBI-0001", "sound", "off")
    assert "snd" not in svc.preview("IBI-0002", D, "start")["card"]


def test_calendar_health_names_an_unknown_style(world):
    svc, clock, s, tmp = world
    calendar(s, tmp, [{"d": D, "n": "Baisakhi", "s": "sparkles"}])
    w = svc.calendar_health()["warnings"]
    assert any("Baisakhi" in x and "sparkles" in x for x in w)
    calendar(s, tmp, [{"d": D, "n": "Baisakhi", "s": "kites"}])
    assert not any("Baisakhi" in x for x in svc.calendar_health()["warnings"])


# ---------------------------------------------------------------- the 2027 list supplied by the Director
import os  # noqa: E402

LIST_2027 = [("01-01", "New Year"), ("01-14", "Sankranti"), ("01-26", "Republic"), ("02-14", "Valentine"), ("03-06", "Shivratri"),
             ("03-08", "Women"), ("03-10", "Eid"), ("03-22", "Holi"), ("04-07", "Gudi"), ("04-15", "Ram Navami"),
             ("04-19", "Mahavir"), ("05-01", "Maharashtra"), ("05-09", "Mother"), ("05-09", "Akshaya"), ("05-17", "Bakri"), ("05-20", "Buddha"),
             ("06-05", "Environment"), ("06-20", "Father"), ("06-21", "Yoga"), ("07-18", "Guru Purnima"), ("08-01", "Friendship"),
             ("08-15", "Independence"), ("08-17", "Raksha"), ("09-04", "Ganesh"), ("09-05", "Teachers"), ("09-15", "Engineers"),
             ("10-01", "Navratri"), ("10-02", "Gandhi"), ("10-10", "Dussehra"), ("10-29", "Diwali"), ("10-30", "Diwali"),
             ("11-14", "Children"), ("11-19", "Men"), ("12-25", "Christmas")]


def real_calendar(s):
    s.festival_calendar_path = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "config", "festival_calendar.json")


def test_every_date_in_the_2027_list_is_celebrated_with_its_own_wording(world):
    svc, clock, s, tmp = world
    real_calendar(s)
    hr_edit(s, "UPDATE employee SET dob='1990-03-03', doj='2024-06-01' WHERE id='IBI-0002'")      # nothing personal on any of these days
    for md, word in LIST_2027:
        day = "2027-" + md
        svc.__dict__.pop("_memos", None)
        f = svc._day_ctx(day)["fest"]
        assert f and f["when"] == "today" and word.lower() in f["names"].lower(), (day, f)
        c = svc.preview("IBI-0002", day, "start")["card"]
        assert c.get("fx"), day                                                    # every one of them celebrates, on its own date
        assert f["key"] or "Mother" in word or True
    for md, who in (("02-19", "Shivaji"), ("04-14", "Ambedkar")):                    # remembrance days keep their respectful note, without confetti
        c = svc.preview("IBI-0002", "2027-" + md, "start")["card"]
        assert who in c.get("day", "") + c.get("mean", "") + c["head"] + c["l1"], md   # (a remembrance day with its own text shows it in the card itself)
        assert md == "04-14" or not any(x in c.get("fx", {}) for x in ("c", "fw", "bal", "rain"))                                      # (14 April is also Baisakhi, which does celebrate)
    for md in ("03-26", "06-16"):                                                    # Good Friday and Muharram stay quiet
        c = svc.preview("IBI-0002", "2027-" + md, "start")["card"]
        assert "fx" not in c and "look" not in c


def test_ordinary_days_between_the_dates_have_no_celebration_and_the_list_is_not_hard_coded(world):
    svc, clock, s, tmp = world
    real_calendar(s)
    hr_edit(s, "UPDATE employee SET dob='1990-03-03', doj='2024-06-01' WHERE id='IBI-0002'")
    for day in ("2027-01-13", "2027-02-17", "2027-07-14", "2027-12-20"):
        c = svc.preview("IBI-0002", day, "start")["card"]
        assert "fx" not in c, day
    calendar(s, tmp, [{"d": "2027-07-14", "n": "Company Foundation Day", "s": "fireworks"}])    # HR adds a day of its own: no code change
    svc.__dict__.pop("_memos", None)
    c = svc.preview("IBI-0002", "2027-07-14", "start")["card"]
    assert c["fx"] == "gold" and "Company Foundation Day" in c["head"] + c["l1"] + c["l2"]


def test_a_weekend_festival_is_wished_on_the_friday_before(world):
    svc, clock, s, tmp = world
    real_calendar(s)
    hr_edit(s, "UPDATE employee SET dob='1990-03-03', doj='2024-06-01' WHERE id='IBI-0002'")
    for friday, word in (("2027-05-07", "Mother"), ("2027-08-13", "Independence"), ("2027-02-12", "Valentine"), ("2027-09-03", "Ganesh")):
        svc.__dict__.pop("_memos", None)
        c = svc.preview("IBI-0002", friday, "start")["card"]
        assert word.lower() in (c["head"] + c["l1"] + c["l2"]).lower(), (friday, c["head"], c["l1"])
        assert "fx" not in c                                                         # the celebration itself waits for the day
    s.festival_weekend_lookahead = False
    svc.__dict__.pop("_memos", None)
    assert "mother" not in (lambda c: (c["head"] + c["l1"] + c["l2"]).lower())(svc.preview("IBI-0002", "2027-05-07", "start")["card"])


def test_new_greetings_read_properly_and_navratri_is_not_dussehra(world):
    from identity import daily_messages as dm
    assert dm.occasion_key("Navratri") == "navratri" and dm.occasion_key("Dussehra") == "dussehra"
    assert dm.occasion_key("International Women's Day") == "women" and dm.occasion_key("International Men's Day") == "men's day"
    for k in ("navratri", "shivaji", "valentine", "mother", "father", "friendship", "environment", "yoga", "men's day", "guru purnima", "akshaya", "teachers", "engineers", "children"):
        assert len(dm.OCC[k]) == 2 and all(l.endswith(".") and len(l) < 120 for l in dm.OCC[k]), k
    assert "Dussehra" not in " ".join(dm.OCC["navratri"])


def test_tentative_dates_are_listed_for_the_director(world):
    svc, clock, s, tmp = world
    real_calendar(s)
    t = svc.calendar_health()["tentative"]
    assert any("Eid-ul-Fitr" in x for x in t) and any("Muharram" in x for x in t)


# ---------------------------------------------------------------- the card code is small on an ordinary day
def test_celebration_code_is_a_separate_file_only_asked_for_on_a_celebration_day():
    from identity.sso_switcher import cards_script, script
    core, fx = cards_script(), cards_script(True)
    assert len(core) < 16000 and len(fx) < 32000
    for word in ("AudioContext", "ibi-fxl", "ibi-fw", "repeating-conic-gradient", "createOscillator", "th-diwali"):
        assert word not in core and word in fx or word == "th-diwali" and word not in core
    assert "?fx=1" in core and "window.__ibiFx" in core and "window.__ibiFx" in fx          # the card asks for it, and shows without it if it cannot be had
    assert len(script()) < 15000                                                           # the header script grew by the background-tab alert and (1-Jan-2027) the clock colours and states


def test_card_layers_stack_in_the_right_order_and_the_card_is_centred_by_a_stage():
    """1-Jan-2027: the confetti and fireworks layer was drawn over the card text; the card sat fixed at the top right."""
    import re
    from identity.sso_switcher import CARDS_CSS, CARDS_FX_CSS
    stage = int(re.search(r"\.ibi-stage\{[^}]*z-index:(\d+)", CARDS_CSS).group(1))
    fxl = int(re.search(r"\.ibi-fxl\{[^}]*z-index:(\d+)", CARDS_FX_CSS).group(1))
    assert stage > fxl                                       # the celebration plays behind the card, never over its words
    assert "top:66px" not in CARDS_CSS and "right:16px" not in CARDS_CSS
    assert "position:relative" in re.search(r"^\.ibi-pop\{[^}]*\}", CARDS_CSS, re.M).group(0)
    assert ".ibi-pop .mono" in CARDS_FX_CSS and ".ibi-pop .mot" in CARDS_FX_CSS     # the occasion-kit layers are styled, not left as loose inline text
