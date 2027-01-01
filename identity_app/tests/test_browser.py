"""Real-browser check of the whole flow and of the switcher (headless Chromium, fictional data)."""
import os
import sys
import tempfile

import pytest

pw = pytest.importorskip("playwright.sync_api")
sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "tools"))
import demo_stack  # noqa: E402

OUT = os.environ.get("IBI_SHOTS", "")


@pytest.fixture(scope="module")
def stack():
    tmp = tempfile.mkdtemp(prefix="ibi-demo-")
    urls, servers, svc = demo_stack.build(tmp)
    for s in servers.values():
        s.start()
    yield urls, svc
    for s in servers.values():
        s.stop()


@pytest.fixture
def browser():
    with pw.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except Exception as e:           # no browser on this machine
            pytest.skip(str(e))
        yield b
        b.close()


def shot(page, name):
    if OUT:
        os.makedirs(OUT, exist_ok=True)
        page.screenshot(path=os.path.join(OUT, name + ".png"))


def login(page, urls, who, start="sales"):
    page.goto(urls["id"] + "/login" if start == "id" else urls[start] + "/")
    page.wait_for_url(urls["id"] + "/login*")
    if who == "director" and start == "sales":
        shot(page, "login")
    page.fill("#e", f"{who}@demo.intellibi.test")
    page.fill("#p", demo_stack.DEMO_PW)
    page.click("#go")


def test_director_one_sign_in_four_apps_switch_without_password(browser, stack):
    urls, svc = stack
    svc.s.apps["placement"].enabled = False
    ctx = browser.new_context(viewport={"width": 1280, "height": 700})
    page = ctx.new_page()
    login(page, urls, "director")
    page.wait_for_url(urls["sales"] + "/")
    nav = page.locator("nav.ibi-sw")
    nav.wait_for()
    assert nav.locator("[aria-current=page]").inner_text() == "SalesIntel"
    assert nav.locator("a").all_inner_texts() == ["HRIntel", "OperationsIntel"]
    shot(page, "director-sales")
    nav.locator("a", has_text="HRIntel").click()
    page.wait_for_url(urls["hr"] + "/")                       # no login screen in between
    assert page.locator("nav.ibi-sw [aria-current=page]").inner_text() == "HRIntel"
    assert "IntelliBI Director" in page.inner_text("main")        # 29-Dec-2026: was "Intellibi"; the name from the master keeps the company spelling
    shot(page, "director-hr")
    page.locator("nav.ibi-sw a", has_text="OperationsIntel").click()
    page.wait_for_url(urls["ops"] + "/")
    # one logout ends everything
    page.click("a.lo")
    page.wait_for_url(urls["id"] + "/login*")
    assert "signed out" in page.inner_text("body")
    page.goto(urls["sales"] + "/")
    page.wait_for_url(urls["id"] + "/login*")
    page.goto(urls["hr"] + "/")
    page.wait_for_url(urls["id"] + "/login*")
    ctx.close()


def test_harish_two_apps_and_narrow_window_dropdown(browser, stack):
    urls, _ = stack
    ctx = browser.new_context(viewport={"width": 1280, "height": 600})
    page = ctx.new_page()
    login(page, urls, "harish")
    page.wait_for_url(urls["sales"] + "/")
    page.locator("nav.ibi-sw").wait_for()
    assert page.locator("nav.ibi-sw a").all_inner_texts() == ["HRIntel"]
    page.set_viewport_size({"width": 700, "height": 600})
    page.reload()
    btn = page.locator("button.ibi-dd-btn")
    btn.wait_for()
    btn.click()
    menu = page.locator(".ibi-dd-menu")
    assert menu.is_visible() and menu.locator("a").all_inner_texts() == ["HRIntel"]
    shot(page, "harish-dropdown")
    page.keyboard.press("Escape")
    assert not menu.is_visible()
    btn.click()
    menu.locator("a").click()
    page.wait_for_url(urls["hr"] + "/")
    ctx.close()


def test_hr_only_user_has_no_switcher_and_cannot_open_sales(browser, stack):
    urls, _ = stack
    ctx = browser.new_context(viewport={"width": 1280, "height": 600})
    page = ctx.new_page()
    login(page, urls, "anand", start="hr")
    page.wait_for_url(urls["hr"] + "/")
    page.wait_for_timeout(500)
    assert page.locator("nav.ibi-sw, .ibi-dd").count() == 0
    assert page.locator(".bnm").inner_text() == "HRIntel"
    shot(page, "anand-hr-only")
    page.goto(urls["sales"] + "/")                          # types the address by hand
    page.wait_for_url(urls["id"] + "/authorize*")
    assert "do not have access to SalesIntel" in page.inner_text("body")
    shot(page, "anand-denied")
    ctx.close()


def test_rahul_signs_in_and_sees_no_applications(browser, stack):
    urls, _ = stack
    ctx = browser.new_context(viewport={"width": 1280, "height": 600})
    page = ctx.new_page()
    login(page, urls, "rahul", start="id")
    page.wait_for_url(urls["id"] + "/")
    assert "No applications assigned yet" in page.inner_text("body")
    shot(page, "rahul-none")
    page.goto(urls["sales"] + "/")                          # and by a typed address
    page.wait_for_url(urls["id"] + "/authorize*")
    assert "do not have access to SalesIntel" in page.inner_text("body") and "No applications are assigned" in page.inner_text("body")
    ctx.close()


def test_director_screen_in_browser_toggle_changes_access(browser, stack):
    urls, svc = stack
    ctx = browser.new_context(viewport={"width": 1400, "height": 1000})
    page = ctx.new_page()
    page.goto(urls["id"] + "/login")
    page.fill("#e", "director@demo.intellibi.test")
    page.fill("#p", demo_stack.DEMO_PW)
    page.click("#go")
    page.wait_for_url(urls["sales"] + "/")
    page.goto(urls["id"] + "/admin")
    page.wait_for_selector(".row")
    assert page.locator(".row").count() == 10
    shot(page, "admin")
    sel = 'button.tg[data-e="IBI-0003"][data-a="hr"]'
    page.on("dialog", lambda d: d.accept())
    assert page.locator(sel).get_attribute("aria-checked") == "false"
    page.locator(sel).click()
    page.wait_for_selector(sel + '[aria-checked="true"]')
    assert svc.apps_for("IBI-0003") == ["hr"]
    page.locator(sel).click()
    page.wait_for_selector(sel + '[aria-checked="false"]')
    assert svc.apps_for("IBI-0003") == []
    ctx.close()


def test_header_clock_counts_down_stays_across_portals_and_can_be_switched_off(browser, stack):
    urls, svc = stack
    svc.s.apps["placement"].enabled = False
    svc.s.workday_enabled = True
    ctx = browser.new_context(viewport={"width": 1280, "height": 700})
    page = ctx.new_page()
    login(page, urls, "director")
    page.wait_for_url(urls["sales"] + "/")
    clock = page.locator(".topbar .brand .ibi-clock")
    clock.wait_for()
    shot(page, "header-clock-sales")
    assert page.locator(".topbar .brand").evaluate("e => e.lastElementChild.className").startswith("ibi-clock")      # logo | applications | clock, all at the left
    t1 = clock.inner_text()
    assert "logoff" in t1 and t1.count(":") >= 3
    page.wait_for_timeout(2200)
    assert clock.inner_text() != t1                                      # counts down once a second
    first = page.locator(".ibi-clock").get_attribute("title")
    page.reload()
    page.locator(".ibi-clock").wait_for()
    assert page.locator(".ibi-clock").get_attribute("title") == first    # a refresh does not restart it
    page.locator("nav.ibi-sw a", has_text="HRIntel").click()
    page.wait_for_url(urls["hr"] + "/")
    page.locator(".ibi-clock").wait_for()
    assert page.locator(".ibi-clock").get_attribute("title") == first    # nor does switching portals
    shot(page, "header-clock-hr")
    svc.s.workday_enabled = False
    page.wait_for_timeout(16000)                                         # each portal re-reads the clock at most every 15 s
    page.reload()
    page.wait_for_timeout(1500)
    assert page.locator(".ibi-clock").count() == 0                       # the central switch removes it
    svc.s.workday_enabled = True
    ctx.close()


def test_welcome_card_once_a_day_across_portals_and_tabs(browser, stack):
    urls, svc = stack
    svc.s.workday_welcome_until_hour = 24
    svc.db.x("UPDATE work_day SET welcome='' WHERE emp_id='IBI-0004'")        # an earlier test in the morning hours may already have shown it
    ctx = browser.new_context(viewport={"width": 1280, "height": 700})
    page = ctx.new_page()
    login(page, urls, "harish")
    page.wait_for_url(urls["sales"] + "/")
    card = page.locator("#ibi-card-welcome")
    card.wait_for(timeout=8000)
    assert "Harish" in card.inner_text() and card.locator(".row button").all_inner_texts() == ["Start my day"]
    assert page.locator(".ibi-clock").count() == 1
    shot(page, "welcome-card")
    card.locator(".ack").click()
    card.wait_for(state="detached", timeout=3000)
    page.reload()
    page.locator(".ibi-clock").wait_for()
    page.wait_for_timeout(1500)
    assert page.locator("#ibi-card-welcome").count() == 0                 # once a day
    page.locator("nav.ibi-sw a", has_text="HRIntel").click()
    page.wait_for_url(urls["hr"] + "/")
    page.locator(".ibi-clock").wait_for()
    page.wait_for_timeout(1500)
    assert page.locator("#ibi-card-welcome").count() == 0                 # nor in the other portal
    ctx.close()


def test_director_sees_no_clock(browser, stack):
    urls, svc = stack
    svc.s.workday_enabled = True
    svc.s.workday_no_clock_for = ["IBI-0001"]
    ctx = browser.new_context(viewport={"width": 1280, "height": 700})
    page = ctx.new_page()
    login(page, urls, "director")
    page.wait_for_url(urls["sales"] + "/")
    page.locator("nav.ibi-sw").wait_for()
    page.wait_for_timeout(2500)
    assert page.locator(".ibi-clock").count() == 0
    assert page.locator("nav.ibi-sw").count() == 1                       # the application names are still there
    ctx.close()
    svc.s.workday_no_clock_for = []                                      # the stack is shared with the other tests


def test_reminder_card_five_minutes_before_logoff_logs_off_only_on_the_button(browser, stack):
    urls, svc = stack
    svc.s.workday_welcome_until_hour = 24
    now = int(svc.now())
    svc.db.x("INSERT OR REPLACE INTO work_day(emp_id,day,first_login,welcome,reminder) VALUES(?,?,?,?,?)",
             ("IBI-0001", svc._day_key(now), now - 9 * 3600 + 240, "1", ""))      # four minutes left, welcome long done
    svc.db.x("INSERT OR REPLACE INTO work_punch(emp_id,day,at) VALUES(?,?,?)", ("IBI-0001", svc._day_key(now), now - 9 * 3600 + 240))      # the day started at this punch-in
    ctx = browser.new_context(viewport={"width": 1280, "height": 700})
    page = ctx.new_page()
    login(page, urls, "director")
    page.wait_for_url(urls["sales"] + "/")
    card = page.locator("#ibi-card-reminder")
    card.wait_for(timeout=8000)
    txt = card.inner_text()
    assert "IntelliBI" in txt and "Intellibi" not in txt and card.locator("button").all_inner_texts() == ["Acknowledge", "Log Off"]
    assert not __import__("re").search(r"\d+\s*min", txt.lower()) and ":" not in txt.split("\n")[0]    # no countdown in the card (a quote may say "ten minutes")
    shot(page, "reminder-card")
    page.wait_for_timeout(3000)
    assert page.locator("#ibi-card-reminder").count() == 1                  # it stays; it does not log anyone off
    assert page.url.startswith(urls["sales"])
    card.locator("button", has_text="Acknowledge").click()
    card.wait_for(state="detached", timeout=3000)
    assert page.url.startswith(urls["sales"])
    page.reload()
    page.locator(".ibi-clock").wait_for()
    page.wait_for_timeout(1500)
    assert page.locator("#ibi-card-reminder").count() == 0                  # once a day
    # a second person: Log Off signs out of the portals
    now = int(svc.now())
    svc.db.x("INSERT OR REPLACE INTO work_day(emp_id,day,first_login,welcome,reminder) VALUES(?,?,?,?,?)",
             ("IBI-0004", svc._day_key(now), now - 9 * 3600 + 200, "1", ""))
    svc.db.x("INSERT OR REPLACE INTO work_punch(emp_id,day,at) VALUES(?,?,?)", ("IBI-0004", svc._day_key(now), now - 9 * 3600 + 200))      # the day started at this punch-in
    ctx2 = browser.new_context(viewport={"width": 1280, "height": 700})
    p2 = ctx2.new_page()
    login(p2, urls, "harish")
    p2.wait_for_url(urls["sales"] + "/")
    c2 = p2.locator("#ibi-card-reminder")
    c2.wait_for(timeout=8000)
    c2.locator("button", has_text="Log Off").click()
    p2.wait_for_url(urls["id"] + "/login*")
    p2.goto(urls["sales"] + "/")
    p2.wait_for_url(urls["id"] + "/login*")
    ctx.close()
    ctx2.close()


def test_director_daily_cards_page_previews_remembrance_and_never_logs_off(browser, stack):
    urls, svc = stack
    ctx = browser.new_context(viewport={"width": 1400, "height": 1000})
    page = ctx.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    page.goto(urls["id"] + "/login")
    page.fill("#e", "director@demo.intellibi.test")
    page.fill("#p", demo_stack.DEMO_PW)
    page.click("#go")
    page.wait_for_url(urls["sales"] + "/")
    page.goto(urls["id"] + "/admin/cards")
    page.wait_for_selector("#who option", state="attached")
    page.fill("#day", "2027-04-14")
    page.click("#go")
    card = page.locator("#ibi-card-welcome")
    card.wait_for(timeout=5000)
    assert "Ambedkar" in card.locator(".cs").first.inner_text() and "ON THIS DAY" in card.locator(".cs b").first.inner_text().upper()
    assert page.locator("#why li").count() >= 1
    shot(page, "daily-cards-preview")
    page.select_option("#kind", "end")
    page.fill("#day", "2027-10-15")
    page.click("#go")
    rem = page.locator("#ibi-card-reminder")
    rem.wait_for(timeout=5000)
    assert "Kalam" in rem.inner_text()
    rem.locator("button.off").click()
    page.wait_for_timeout(800)
    assert page.url.startswith(urls["id"] + "/admin/cards")                      # the preview's Log Off button does nothing
    assert errors == []
    ctx.close()


def _director_cards(browser, urls, **ctx_args):
    ctx = browser.new_context(viewport={"width": 1400, "height": 1000}, **ctx_args)
    page = ctx.new_page()
    page.goto(urls["id"] + "/login")
    page.fill("#e", "director@demo.intellibi.test")
    page.fill("#p", demo_stack.DEMO_PW)
    page.click("#go")
    page.wait_for_url(urls["sales"] + "/")
    page.goto(urls["id"] + "/admin/cards")
    page.wait_for_selector("#who option", state="attached")
    return ctx, page


def test_celebration_switches_effects_sound_and_clean_up(browser, stack):
    urls, svc = stack
    errors = []
    ctx, page = _director_cards(browser, urls)
    page.on("pageerror", lambda e: errors.append(str(e)))
    assert page.locator("#s_fx").is_checked() and not page.locator("#s_sound").is_checked() and page.locator("#s_level").is_disabled()
    page.check("#s_sound")                                                    # the Director switches the sound on
    page.wait_for_selector("#s_level:not([disabled])")
    assert svc.card_settings()["sound"] is True
    page.select_option("#s_level", "soft")
    page.wait_for_timeout(700)
    assert svc.card_settings()["level"] == "soft"
    page.fill("#day", "2027-01-14")                                           # Makar Sankranti (starter calendar): kites
    page.click("#go")
    card = page.locator("#ibi-card-welcome")
    card.wait_for(timeout=5000)
    assert "cele" in card.get_attribute("class").split() and "tn-celebrate" in card.get_attribute("class") and card.locator("svg.ic").count() == 1      # the occasion kit: its own symbol
    page.wait_for_selector(".ibi-fxl", timeout=3000)
    assert page.locator(".ibi-fxl i").count() >= 8
    assert card.locator(".spk").count() == 1 and card.locator(".cd").count() == 1
    shot(page, "celebration-kites")
    page.wait_for_selector(".ibi-fxl", state="detached", timeout=9000)         # everything is removed by itself
    card.locator(".spk").click()                                              # mute is remembered by the browser
    assert page.evaluate("() => localStorage.getItem('ibi.cards.sound')") == "off"
    page.uncheck("#s_fx")
    page.wait_for_selector("#s_sound[disabled]")
    page.click("#go")
    page.wait_for_timeout(600)
    assert "cele" not in page.locator("#ibi-card-welcome").get_attribute("class").split() and page.locator(".ibi-fxl").count() == 0
    svc.set_card_setting("IBI-X", "fx", "on")
    svc.set_card_setting("IBI-X", "sound", "off")
    assert errors == []
    ctx.close()


def test_reduced_motion_gets_a_still_silent_card(browser, stack):
    urls, svc = stack
    svc.set_card_setting("IBI-X", "fx", "on")
    svc.set_card_setting("IBI-X", "sound", "on")
    ctx, page = _director_cards(browser, urls, reduced_motion="reduce")
    page.fill("#day", "2027-01-14")
    page.click("#go")
    card = page.locator("#ibi-card-welcome")
    card.wait_for(timeout=5000)
    page.wait_for_timeout(800)
    assert "cele" not in card.get_attribute("class").split() and page.locator(".ibi-fxl").count() == 0 and card.locator(".spk").count() == 0
    svc.set_card_setting("IBI-X", "sound", "off")
    ctx.close()


def test_director_sees_no_clock_in_any_portal(browser, stack):
    """28-Dec-2026: the Director's clock is gone in HRIntel and OperationsIntel too, not only in SalesIntel."""
    urls, svc = stack
    svc.s.workday_enabled = True
    svc.s.workday_no_clock_for = ["IBI-0001"]
    svc.s.apps["placement"].enabled = False
    ctx = browser.new_context(viewport={"width": 1280, "height": 700})
    page = ctx.new_page()
    login(page, urls, "director")
    page.wait_for_url(urls["sales"] + "/")
    for name, key in (("HRIntel", "hr"), ("OperationsIntel", "ops")):
        page.locator("nav.ibi-sw a", has_text=name).click()
        page.wait_for_url(urls[key] + "/")
        page.locator("nav.ibi-sw").wait_for()
        page.wait_for_timeout(2500)
        assert page.locator(".ibi-clock").count() == 0, key
    ctx.close()
    svc.s.workday_no_clock_for = []


# ---------------------------------------------------------------- 1-Jan-2027: clock colours, count-up, no punch-in, centred card
def _reset_day(svc, emp):
    svc.db.x("DELETE FROM work_day WHERE emp_id=?", (emp,))
    svc.db.x("DELETE FROM work_punch WHERE emp_id=?", (emp,))


def _set_punch(svc, emp, seconds_ago):
    """One punch for this person `seconds_ago` before now (India time, today's date), replacing any other."""
    import sqlite3
    import time as _t
    con = sqlite3.connect(svc.s.hr_db_path)
    bio = emp[-4:]
    con.execute("DELETE FROM raw_punch WHERE user_id=?", (bio,))
    if seconds_ago is not None:
        ist = _t.time() + 330 * 60
        at = max(ist - seconds_ago, ist - ist % 86400 + 30)
        con.execute("INSERT INTO raw_punch(user_id,at) VALUES(?,?)", (bio, _t.strftime("%Y-%m-%d %H:%M:%S", _t.gmtime(at))))
    con.commit()
    con.close()
    return _t.time() - (ist - at) if seconds_ago is not None else 0


def _hms(s):
    s = abs(int(s))
    return "%02d:%02d:%02d" % (s // 3600, s % 3600 // 60, s % 60)


def _clock_expect(worked):
    """The clock text and colour for that much time worked (seconds): countdown to 9 h, then +HH:MM:SS; red < 5:30, amber < 8:50, green after."""
    r = 9 * 3600 - worked
    return ("+" if r < 0 else "") + _hms(r), ("g" if worked >= 530 * 60 else "a" if worked >= 330 * 60 else "r")


def _sign_in(browser, urls, who, **ctx_args):
    ctx = browser.new_context(viewport={"width": 1280, "height": 700}, **ctx_args)
    page = ctx.new_page()
    page.clock.install()
    login(page, urls, who)
    page.wait_for_url(urls["sales"] + "/")
    return ctx, page


def _scripted_header(browser, day):
    """The real header script on a bare page whose central answers are scripted (`day` is a dict the test changes), with a paused browser clock,
    so every second of the working day can be checked exactly. Returns (context, page, move) where move(server_seconds) sets the
    central time and lets the page read it again."""
    import json
    from identity.sso_switcher import script
    html = '<!doctype html><title>t</title><div class="topbar"><div class="brand"></div></div><script src="/switcher.js"></script>'

    def handler(route):
        path = route.request.url.split("t.test", 1)[1]
        if path.startswith("/sso/day"):
            route.fulfill(status=200, content_type="application/json", body=json.dumps(day))
        elif path.startswith("/switcher.js"):
            route.fulfill(status=200, content_type="application/javascript", body=script())
        elif path.startswith("/sso/apps"):
            route.fulfill(status=401, content_type="application/json", body="{}")
        else:
            route.fulfill(status=200, content_type="text/html", body=html)
    ctx = browser.new_context(viewport={"width": 1280, "height": 700})
    page = ctx.new_page()
    page.clock.install(time=1_800_000_000_000)
    page.route("http://t.test/**", handler)
    page.goto("http://t.test/")
    page.locator(".ibi-clock").wait_for()
    page.clock.pause_at(1_800_000_002_000)

    def move(server_seconds):
        day["now"] = int(server_seconds)
        page.clock.fast_forward(70000)                     # the page reads the central time again (once a minute) and repaints
        page.wait_for_timeout(250)
    return ctx, page, move


def test_clock_colour_bands_and_countdown_to_count_up(browser):
    START = 1_800_000_000 - 3600
    day = {"enabled": True, "state": "ok", "start": START, "logoff": START + 9 * 3600, "hours": 9, "now": 1_800_000_000, "src": "punch",
           "th": [330 * 60, 530 * 60], "r": 0, "w": 0, "al": 0, "rm": 5}
    ctx, page, move = _scripted_header(browser, day)
    clock = page.locator(".ibi-clock")
    cases = [(0, "09:00:00", "r"), (2 * 3600, "07:00:00", "r"), (5 * 3600 + 29 * 60 + 59, "03:30:01", "r"),
             (5 * 3600 + 30 * 60, "03:30:00", "a"), (8 * 3600, "01:00:00", "a"), (8 * 3600 + 49 * 60 + 59, "00:10:01", "a"),
             (8 * 3600 + 50 * 60, "00:10:00", "g"), (8 * 3600 + 59 * 60 + 59, "00:00:01", "g"), (9 * 3600, "00:00:00", "g"),
             (9 * 3600 + 1, "+00:00:01", "g"), (9 * 3600 + 15 * 60, "+00:15:00", "g"), (10 * 3600, "+01:00:00", "g"), (11 * 3600 + 30 * 60, "+02:30:00", "g")]
    for worked, text, colour in cases:
        move(START + worked)
        got = clock.locator("span").nth(0).inner_text()
        cls = clock.get_attribute("class")
        assert (got, cls) == (text, "ibi-clock ibi-ck-" + colour), (worked, got, cls)
    assert "logoff" in clock.inner_text()                  # the logoff time stays shown while counting up
    ctx.close()


def test_scripted_missing_punch_in_is_red_then_starts_without_a_refresh(browser):
    START = 1_800_000_000 - 7200
    day = {"enabled": True, "state": "missing", "start": None, "logoff": None, "hours": 9, "now": 1_800_000_000, "src": "none",
           "th": [330 * 60, 530 * 60], "r": 0, "w": 0, "al": 0, "rm": 5}
    ctx, page, move = _scripted_header(browser, day)
    clock = page.locator(".ibi-clock")
    assert clock.locator("span").nth(0).inner_text() == "Punch-In Not Detected" and clock.get_attribute("class") == "ibi-clock ibi-ck-r"
    assert clock.locator(".ibi-ck-l").inner_text() == "" and "not" in clock.get_attribute("title").lower() or "No valid" in clock.get_attribute("title")
    page.evaluate("window.__same = 1")
    day["state"] = "sync"                                  # an attendance-load delay is told apart from a missing punch
    move(1_800_000_030)
    assert clock.locator("span").nth(0).inner_text() == "Attendance sync pending" and clock.get_attribute("class") == "ibi-clock ibi-ck-a"
    day.update({"state": "ok", "start": START, "logoff": START + 9 * 3600, "src": "punch"})      # the punch arrives in the next attendance sync
    move(1_800_000_060)
    assert clock.locator("span").nth(0).inner_text() == "06:59:00" or clock.locator("span").nth(0).inner_text() == "06:59:01"
    assert clock.get_attribute("class") == "ibi-clock ibi-ck-r" and "logoff" in clock.inner_text()      # 2 h 1 min worked: red, counting down from the actual punch
    assert page.evaluate("window.__same") == 1             # no refresh, no sign-out
    ctx.close()


def test_missing_punch_in_is_red_and_the_timer_starts_by_itself_when_the_punch_arrives(browser, stack):
    import time as _t
    urls, svc = stack
    svc.s.workday_welcome_until_hour = 0
    _reset_day(svc, "IBI-0004")
    _set_punch(svc, "IBI-0004", None)                      # Harish has no punch; the others (the demo staff) punched about 2.5 hours ago
    now = int(svc.now())
    svc.db.x("INSERT INTO work_day(emp_id,day,first_login,welcome,reminder) VALUES(?,?,?,?,?)", ("IBI-0004", svc._day_key(now), now - 3600, "1", ""))   # he signed in an hour ago
    _set_punch(svc, "IBI-0002", 300)                       # Neha punched 5 minutes ago: HRIntel's data reaches past his sign-in, his punch is not in it
    ctx, page = _sign_in(browser, urls, "harish")
    clock = page.locator(".ibi-clock")
    clock.wait_for()
    assert clock.locator("span").nth(0).inner_text() == "Punch-In Not Detected" and clock.get_attribute("class").endswith("ibi-ck-r")
    assert "logoff" not in clock.inner_text()              # no countdown and no logoff time
    page.evaluate("window.__same = 1")
    _t.sleep(16)                                           # the portal keeps the central answer for 15 s
    punched = _set_punch(svc, "IBI-0004", 2 * 3600)        # the attendance load brings the punch in
    page.clock.fast_forward(26000)
    page.wait_for_function("document.querySelector('.ibi-clock span').innerText !== 'Punch-In Not Detected'", timeout=5000)
    text = clock.locator("span").nth(0).inner_text()
    worked = _t.time() - punched
    assert page.evaluate("window.__same") == 1             # no refresh, no sign-out
    assert (text, clock.get_attribute("class").rsplit("-", 1)[1]) in {_clock_expect(worked + d) for d in range(-4, 5)} and "logoff" in clock.inner_text()
    ctx.close()


def test_no_punches_at_all_today_reads_as_a_sync_delay_not_a_missing_punch(browser, stack):
    urls, svc = stack
    svc.s.workday_welcome_until_hour = 0
    import sqlite3
    con = sqlite3.connect(svc.s.hr_db_path)
    rows = con.execute("SELECT user_id, at FROM raw_punch").fetchall()
    con.execute("DELETE FROM raw_punch")
    con.commit()
    try:
        _reset_day(svc, "IBI-0004")
        ctx, page = _sign_in(browser, urls, "harish")
        clock = page.locator(".ibi-clock")
        clock.wait_for()
        assert clock.locator("span").nth(0).inner_text() == "Attendance sync pending" and clock.get_attribute("class").endswith("ibi-ck-a")
        assert "not" in (clock.get_attribute("title") or "").lower()
        ctx.close()
    finally:
        con.executemany("INSERT INTO raw_punch(user_id,at) VALUES(?,?)", rows)
        con.commit()
        con.close()


def test_the_timer_is_the_same_in_every_portal_and_survives_refresh_and_a_new_browser(browser, stack):
    urls, svc = stack
    svc.s.workday_welcome_until_hour = 0
    _reset_day(svc, "IBI-0004")
    _set_punch(svc, "IBI-0004", 4 * 3600)
    ctx, page = _sign_in(browser, urls, "harish")
    page.locator(".ibi-clock").wait_for()
    seen = []
    for url in (urls["sales"] + "/", urls["hr"] + "/"):
        page.goto(url)
        page.locator(".ibi-clock").wait_for()
        seen.append((page.locator(".ibi-clock span").nth(0).inner_text(), page.locator(".ibi-clock").get_attribute("title")))
    page.reload()
    page.locator(".ibi-clock").wait_for()
    seen.append((page.locator(".ibi-clock span").nth(0).inner_text(), page.locator(".ibi-clock").get_attribute("title")))
    assert len({t for _x, t in seen}) == 1 and seen[0][1].startswith("Punched in at ")          # the same punch-in time everywhere
    sec = [int(x.split(":")[2]) + 60 * int(x.split(":")[1]) + 3600 * int(x.split(":")[0]) for x, _t in seen]
    assert max(sec) - min(sec) <= 6                        # and the same countdown (a few seconds for the page loads)
    ctx.close()
    ctx2 = browser.new_context(viewport={"width": 1280, "height": 700})    # reopening the browser: a new sign-in, the same day, the same start
    p2 = ctx2.new_page()
    login(p2, urls, "harish")
    p2.wait_for_url(urls["sales"] + "/")
    p2.locator(".ibi-clock").wait_for()
    assert p2.locator(".ibi-clock").get_attribute("title") == seen[0][1]
    ctx2.close()


def test_welcome_card_is_centred_and_inside_the_window_at_every_size(browser, stack):
    urls, svc = stack
    svc.s.workday_welcome_until_hour = 24
    for w, h in ((1440, 800), (1024, 600), (390, 800), (1024, 380)):
        svc.db.x("UPDATE work_day SET welcome='' WHERE emp_id='IBI-0004'")
        ctx = browser.new_context(viewport={"width": w, "height": h})
        page = ctx.new_page()
        login(page, urls, "harish")
        page.wait_for_url(urls["sales"] + "/")
        card = page.locator("#ibi-card-welcome")
        card.wait_for(timeout=8000)
        page.wait_for_timeout(1500)                        # the entrance animation is over
        b = card.bounding_box()
        assert abs((b["x"] + b["width"] / 2) - w / 2) <= 2, (w, h, b)
        assert b["x"] >= 0 and b["x"] + b["width"] <= w and b["y"] >= 0 and b["y"] + b["height"] <= h + 1, (w, h, b)
        if h >= 600:
            assert abs((b["y"] + b["height"] / 2) - h / 2) <= 2, (w, h, b)
        assert page.locator("#ibi-stage").count() == 1
        mk = page.locator("#ibi-card-welcome .mk")
        assert "IntelliBI" in mk.inner_text() and mk.evaluate("e => getComputedStyle(e).backgroundColor") != "rgba(0, 0, 0, 0)"      # readable mark on the art
        page.locator("#ibi-card-welcome .ack").click()
        card.wait_for(state="detached", timeout=3000)
        assert page.locator("#ibi-stage").count() == 0     # nothing is left behind
        ctx.close()
