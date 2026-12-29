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
    assert page.locator(".topbar .brand").evaluate("e => e.lastElementChild.className") == "ibi-clock"      # logo | applications | clock, all at the left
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
    assert "Harish" in card.inner_text() and card.locator("button").all_inner_texts() == ["Start my day"]
    assert page.locator(".ibi-clock").count() == 1
    shot(page, "welcome-card")
    card.locator("button").click()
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
