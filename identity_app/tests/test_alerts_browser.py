"""Real-browser check of the alert: a notification once, the tab title flashing, nothing when permission is refused or unsupported."""
import pytest
from test_browser import browser, login, stack  # noqa: F401  (fixtures)

HIDDEN = """
(function(){
  window.__hid=true; window.__notes=[];
  Object.defineProperty(document,'hidden',{get:function(){return !!window.__hid;},configurable:true});
  Object.defineProperty(document,'visibilityState',{get:function(){return window.__hid?'hidden':'visible';},configurable:true});
  var mode='%s';
  if(mode==='granted'||mode==='denied'||mode==='default'){
    window.Notification=function(t,o){window.__notes.push([t,(o||{}).body,(o||{}).tag]);this.close=function(){};};
    window.Notification.permission=mode; window.Notification.requestPermission=function(){window.__asked=(window.__asked||0)+1;return Promise.resolve(mode);};
  } else { try{delete window.Notification;}catch(e){window.Notification=undefined;} }
})();
"""


def owe_reminder(svc, seconds_left, emp="IBI-0001"):
    svc.s.workday_welcome_until_hour = 24
    now = int(svc.now())
    svc.db.x("DELETE FROM work_alert WHERE emp_id=?", (emp,))
    svc.db.x("INSERT OR REPLACE INTO work_day(emp_id,day,first_login,welcome,reminder) VALUES(?,?,?,?,?)",
             (emp, svc._day_key(now), now - 9 * 3600 + seconds_left, "1", ""))
    svc.db.x("INSERT OR REPLACE INTO work_punch(emp_id,day,at) VALUES(?,?,?)", (emp, svc._day_key(now), now - 9 * 3600 + seconds_left))     # the day started at this punch-in


def open_hidden(browser, mode):
    ctx = browser.new_context(viewport={"width": 1280, "height": 700})
    ctx.add_init_script(HIDDEN % mode)
    errs = []
    return ctx, errs


def test_background_tab_gets_one_notification_flashes_its_title_and_the_card_waits(browser, stack):
    urls, svc = stack
    owe_reminder(svc, 290)
    ctx, errs = open_hidden(browser, "granted")
    page = ctx.new_page()
    page.on("pageerror", lambda e: errs.append(str(e)))
    login(page, urls, "director")
    page.wait_for_url(urls["sales"] + "/")
    for _ in range(40):
        if page.evaluate("window.__notes.length") >= 1:
            break
        page.wait_for_timeout(250)
    notes = page.evaluate("window.__notes")
    assert len(notes) == 1 and notes[0][0] == "Your workday ends in 5 minutes" and notes[0][1] == "Save your work." and notes[0][2] == "ibi-workday"
    assert page.title().startswith("\u25CF Workday ends in 5 min") or page.evaluate("document.title") .startswith("\u25CF")
    assert page.locator("#ibi-card-reminder").count() == 0                    # nobody is looking: no card yet, and nobody logged out
    assert svc.db.one("SELECT reminder FROM work_day WHERE emp_id='IBI-0001'")["reminder"] == ""
    page.evaluate("window.__hid=false;document.dispatchEvent(new Event('visibilitychange'))")        # the person comes back
    page.locator("#ibi-card-reminder").wait_for(timeout=8000)
    assert not page.evaluate("document.title").startswith("\u25CF")           # the flashing has stopped
    assert page.url.startswith(urls["sales"])
    assert errs == []
    ctx.close()


def test_two_portals_in_the_background_give_one_notification_and_both_titles_flash(browser, stack):
    urls, svc = stack
    owe_reminder(svc, 290)
    ctx, errs = open_hidden(browser, "granted")
    a = ctx.new_page()
    login(a, urls, "director")
    a.wait_for_url(urls["sales"] + "/")
    b = ctx.new_page()
    b.goto(urls["ops"] + "/")
    b.wait_for_url(urls["ops"] + "/*")
    got = [0, 0]
    for _ in range(40):
        got = [a.evaluate("window.__notes.length"), b.evaluate("window.__notes.length")]
        if sum(got) >= 1 and a.evaluate("document.title").startswith("\u25CF") and b.evaluate("document.title").startswith("\u25CF"):
            break
        a.wait_for_timeout(250)
    a.wait_for_timeout(1500)
    assert sum([a.evaluate("window.__notes.length"), b.evaluate("window.__notes.length")]) == 1
    for pg in (a, b):                                                          # the title alternates, so watch it for a few seconds
        seen = False
        for _ in range(20):
            if pg.evaluate("document.title").startswith("\u25CF"):
                seen = True
                break
            pg.wait_for_timeout(250)
        assert seen
    ctx.close()


@pytest.mark.parametrize("mode", ["denied", "unsupported"])
def test_refused_or_unsupported_notifications_still_flash_the_title_without_errors(browser, stack, mode):
    urls, svc = stack
    owe_reminder(svc, 290)
    ctx, errs = open_hidden(browser, mode)
    page = ctx.new_page()
    page.on("pageerror", lambda e: errs.append(str(e)))
    login(page, urls, "director")
    page.wait_for_url(urls["sales"] + "/")
    for _ in range(40):
        if page.evaluate("document.title").startswith("\u25CF"):
            break
        page.wait_for_timeout(250)
    assert page.evaluate("document.title").startswith("\u25CF Workday ends in")
    assert page.evaluate("(window.__notes||[]).length") == 0
    assert errs == []
    ctx.close()


def test_permission_is_asked_only_after_a_card_button_is_pressed(browser, stack):
    urls, svc = stack
    svc.s.workday_welcome_until_hour = 24
    now = int(svc.now())
    svc.db.x("INSERT OR REPLACE INTO work_day(emp_id,day,first_login,welcome,reminder) VALUES(?,?,?,?,?)",
             ("IBI-0001", svc._day_key(now), now - 600, "", "1"))              # a welcome is still owed
    ctx = browser.new_context(viewport={"width": 1280, "height": 700})
    ctx.add_init_script(HIDDEN.replace("window.__hid=true", "window.__hid=false") % "default")
    page = ctx.new_page()
    login(page, urls, "director")
    page.wait_for_url(urls["sales"] + "/")
    card = page.locator("#ibi-card-welcome")
    card.wait_for(timeout=8000)
    assert page.evaluate("window.__asked||0") == 0                            # not asked just by arriving
    card.locator("button").first.click()
    page.wait_for_timeout(500)
    assert page.evaluate("window.__asked||0") == 1
    ctx.close()
