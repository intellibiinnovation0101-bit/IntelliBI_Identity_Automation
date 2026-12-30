import re
import urllib.parse

import pytest
from conftest import PW, SECRETS
from fastapi import FastAPI, Request
from fastapi.responses import PlainTextResponse
from fastapi.testclient import TestClient

from identity.server import create_app
from identity.sso_client import COOKIE_ID, SSOClient, SSOConfig, safe_next

H = {"X-IBI": "1"}


@pytest.fixture
def world(env):
    svc, clock, s = env
    idapp = create_app(s, svc)
    idc = TestClient(idapp, base_url="http://id.test", follow_redirects=False)
    return svc, clock, s, idc


def make_app(svc, idc, app_key, clock, local_users):
    """A stand-in application: its own cookie `<app>_local`, its own users keyed by employee ID."""
    cfg = SSOConfig(enabled=True, app=app_key, identity_url="http://id.test", public_key=svc.public_pem, secret=SECRETS[app_key], secure_cookie=False)

    def post(path, body):
        r = idc.post(path, json=body)
        return r.json() if r.status_code == 200 else None
    sso = SSOClient(cfg, post=post, now=clock)
    app = FastAPI()
    cookie = app_key + "_local"

    def issue(request, ident, resp):
        if ident["sub"] not in local_users:
            return False
        resp.set_cookie(cookie, "L-" + ident["sub"], httponly=True)
        return True

    def clear(resp):
        resp.delete_cookie(cookie)
    app.include_router(sso.router(issue_local=issue, clear_local=clear))

    @app.get("/data")
    def data(request: Request):
        ident = sso.identity(request)
        if not ident or request.cookies.get(cookie) != "L-" + ident["sub"]:
            return PlainTextResponse("denied", status_code=403)
        return PlainTextResponse("hello " + ident["name"])
    c = TestClient(app, base_url=f"http://{app_key}.test", follow_redirects=False)
    return sso, c


def sign_in(idc, email, app=None, state=None):
    body = {"email": email, "password": PW}
    if app:
        body.update(app=app, state=state)
    r = idc.post("/api/login", json=body, headers=H)
    assert r.status_code == 200, r.text
    return r.json()["redirect"]


def open_app(idc, appc, key, nxt="/data"):
    """Browser: app /sso/login -> identity /authorize -> app /sso/callback. Returns the final response."""
    r = appc.get("/sso/login?next=" + urllib.parse.quote(nxt))
    assert r.status_code == 302
    loc = urllib.parse.urlparse(r.headers["location"])
    assert loc.netloc == "id.test" and loc.path == "/authorize"
    r2 = idc.get(loc.path + "?" + loc.query)
    if r2.status_code == 302 and r2.headers["location"].startswith("/login"):
        return r2
    if r2.status_code != 302:
        return r2
    cb = urllib.parse.urlparse(r2.headers["location"])
    assert cb.netloc == f"{key}.test" and cb.path == "/sso/callback"
    return appc.get(cb.path + "?" + cb.query)


def test_full_switch_flow_one_sign_in_two_applications(world):
    svc, clock, s, idc = world
    sales, sc = make_app(svc, idc, "sales", clock, {"IBI-0004"})
    hr, hc = make_app(svc, idc, "hr", clock, {"IBI-0004"})
    r = sc.get("/data")
    assert r.status_code == 403                                           # nothing without a sign-in
    r = open_app(idc, sc, "sales")
    assert r.status_code == 302 and r.headers["location"].startswith("/login")   # first visit: identity asks for the password once
    loc = urllib.parse.urlparse(sc.get("/sso/login?next=%2Fdata").headers["location"])
    qs = urllib.parse.parse_qs(loc.query)
    dest = sign_in(idc, "harish@co.test", qs["app"][0], qs["state"][0])
    cb = idc.get(dest)
    assert cb.status_code == 302
    cbu = urllib.parse.urlparse(cb.headers["location"])
    final = sc.get(cbu.path + "?" + cbu.query)
    assert final.status_code == 302 and final.headers["location"] == "/data"
    assert sc.get("/data").text == "hello Harish Rathod"
    # switching to HRIntel: no password screen
    r = open_app(idc, hc, "hr", "/data")
    assert r.status_code == 302 and r.headers["location"] == "/data"
    assert hc.get("/data").text == "hello Harish Rathod"
    # the header's list for Harish: Sales and HR only
    j = sc.get("/sso/apps").json()
    assert [a["key"] for a in j["apps"]] == ["sales", "hr"] and j["active"] == "sales"
    assert "ibi-sw" in sc.get("/sso/switcher.js").text
    # logout from HRIntel ends both (back-channel is simulated by delivering the signed notice)
    notices = []
    svc.notify_apps = lambda emp, sid: notices.append((emp, sid))
    assert hc.get("/sso/logout").headers["location"] == "http://id.test/logout"
    assert idc.get("/logout").status_code == 302
    assert notices
    from identity import crypto
    for key, c, sso in (("sales", sc, sales), ("hr", hc, hr)):
        tok = crypto.sign(svc.key, {"iss": "x", "aud": key, "typ": "logout", "sub": notices[0][0], "sid": notices[0][1], "iat": int(clock()), "exp": int(clock()) + 300})
        assert c.post("/sso/backchannel-logout", json={"token": tok}).status_code == 200
        assert c.get("/data").status_code == 403


def test_application_not_held_is_refused_at_identity_and_at_the_backend(world):
    svc, clock, s, idc = world
    ops, oc = make_app(svc, idc, "ops", clock, {"IBI-0002"})
    sales, sc = make_app(svc, idc, "sales", clock, {"IBI-0002", "IBI-0004"})
    dest = sign_in(idc, "neha@co.test")
    assert dest.startswith("http://ops.test/sso/login")                   # her default application
    assert open_app(idc, oc, "ops").headers["location"] == "/data"
    assert oc.get("/data").text == "hello Neha Tambole"
    r = open_app(idc, sc, "sales")                                       # types the SalesIntel address
    assert r.status_code == 403 and "do not have access to SalesIntel" in r.text and "Open OperationsIntel" in r.text
    # even if SalesIntel had a local user for her and she presented OperationsIntel's identity, the backend says no
    ident_cookie = oc.cookies.get(COOKIE_ID)
    sc.cookies.set(COOKIE_ID, ident_cookie, domain="sales.test")
    sc.cookies.set("sales_local", "L-IBI-0002", domain="sales.test")
    assert sc.get("/data").status_code == 403


def test_rahul_signs_in_but_holds_nothing(world):
    svc, clock, s, idc = world
    sales, sc = make_app(svc, idc, "sales", clock, {"IBI-0003"})
    assert sign_in(idc, "rahul@co.test") == "/"
    page = idc.get("/")
    assert page.status_code == 200 and "No applications assigned yet" in page.text
    assert open_app(idc, sc, "sales").status_code == 403


def test_user_unknown_to_the_application_is_refused_with_a_friendly_page(world):
    svc, clock, s, idc = world
    hr, hc = make_app(svc, idc, "hr", clock, {"IBI-0001"})                # HRIntel has no user for Anand yet
    sign_in(idc, "anand@co.test")
    r = open_app(idc, hc, "hr")
    assert r.status_code == 403 and "no user in this application" in r.text
    assert hc.get("/data").status_code == 403


def test_callback_checks_state_and_next_cannot_leave_the_application(world):
    svc, clock, s, idc = world
    sales, sc = make_app(svc, idc, "sales", clock, {"IBI-0004"})
    sign_in(idc, "harish@co.test")
    assert safe_next("//evil.example/x") == "/" and safe_next("https://evil.example") == "/" and safe_next("/sso/callback") == "/" and safe_next("/a?b=1") == "/a?b=1"
    r = sc.get("/sso/login?next=//evil.example")
    loc = urllib.parse.urlparse(r.headers["location"])
    cb = urllib.parse.urlparse(idc.get(loc.path + "?" + loc.query).headers["location"])
    q = urllib.parse.parse_qs(cb.query)
    bad = sc.get(f"/sso/callback?code={q['code'][0]}&state=wrong-state-value")           # state does not match the cookie
    assert bad.status_code == 302 and bad.headers["location"] == "/sso/login"
    ok = sc.get(cb.path + "?" + cb.query)
    assert ok.headers["location"] == "/"                                                  # the open redirect became "/"
    replay = sc.get(cb.path + "?" + cb.query)
    assert replay.status_code in (302, 403) and replay.headers.get("location") != "/"      # a used code does not work again


def test_central_revocation_reaches_the_application_via_heartbeat(world):
    svc, clock, s, idc = world
    sales, sc = make_app(svc, idc, "sales", clock, {"IBI-0009"})
    sign_in(idc, "saurabh@co.test")
    assert open_app(idc, sc, "sales").headers["location"] == "/data"
    assert sc.get("/data").status_code == 200
    svc.set_suspended("IBI-0001", "IBI-0009", True)
    assert sc.get("/data").status_code == 200                              # inside the minute the application still trusts its cookie
    clock.t += 61
    assert sc.get("/data").status_code == 403                              # the next heartbeat finds the session ended
    svc.set_suspended("IBI-0001", "IBI-0009", False)


def test_identity_down_existing_sessions_continue(world):
    svc, clock, s, idc = world
    sales, sc = make_app(svc, idc, "sales", clock, {"IBI-0004"})
    sign_in(idc, "harish@co.test")
    open_app(idc, sc, "sales")
    sales._post = lambda path, body: None                                    # the identity service does not answer
    clock.t += 300
    assert sc.get("/data").status_code == 200


def test_tampered_or_foreign_identity_cookie_is_refused(world):
    svc, clock, s, idc = world
    sales, sc = make_app(svc, idc, "sales", clock, {"IBI-0004"})
    sign_in(idc, "harish@co.test")
    open_app(idc, sc, "sales")
    good = sc.cookies.get(COOKIE_ID)

    def put(v):
        sc.cookies.delete(COOKIE_ID)
        sc.cookies.set(COOKIE_ID, v, domain="sales.test")
    put(good[:-4] + "AAAA")
    assert sc.get("/data").status_code == 403
    put("ibi1.e30.e30")
    assert sc.get("/data").status_code == 403
    put(good)
    assert sc.get("/data").status_code == 200


def test_security_headers_csrf_and_pages(world):
    svc, clock, s, idc = world
    r = idc.get("/login")
    assert r.status_code == 200 and "Sign in" in r.text and r.headers["x-frame-options"] == "DENY" and "frame-ancestors 'none'" in r.headers["content-security-policy"]
    assert idc.post("/api/login", json={"email": "harish@co.test", "password": PW}).status_code == 400     # no X-IBI header: refused
    bad = idc.post("/api/login", json={"email": "harish@co.test", "password": "nope"}, headers=H)
    assert bad.status_code == 401 and "not correct" in bad.json()["error"]
    assert idc.get("/authorize?app=sales&state=short").status_code == 400
    assert idc.get("/authorize?app=sales&state=abcdefgh12").headers["location"].startswith("/login?app=sales")
    assert idc.get("/admin").status_code == 302
    assert idc.get("/healthz").json()["people"] == 10


def test_director_screen_and_api(world):
    svc, clock, s, idc = world
    sign_in(idc, "harish@co.test")
    assert idc.get("/admin").status_code == 403 and idc.get("/api/admin/matrix").status_code == 403
    assert idc.post("/api/admin/access", json={"emp_id": "IBI-0003", "app": "hr", "enabled": True}, headers=H).status_code == 403
    idc.get("/logout")
    sign_in(idc, "director@co.test")
    page = idc.get("/admin")
    assert page.status_code == 200 and "Application access" in page.text
    m = idc.get("/api/admin/matrix").json()
    assert len(m["people"]) == 10
    r = idc.post("/api/admin/access", json={"emp_id": "IBI-0003", "app": "hr", "enabled": True}, headers=H)
    assert r.status_code == 200 and svc.apps_for("IBI-0003") == ["hr"]
    assert idc.post("/api/admin/default", json={"emp_id": "IBI-0003", "app": "hr"}, headers=H).status_code == 200
    assert idc.post("/api/admin/default", json={"emp_id": "IBI-0003", "app": "sales"}, headers=H).status_code == 400
    assert idc.post("/api/admin/suspend", json={"emp_id": "IBI-0001", "suspended": True}, headers=H).status_code == 400
    link = idc.post("/api/admin/setup-link", json={"emp_id": "IBI-0003"}, headers=H).json()["token"]
    assert "Set your password" in idc.get("/setup?token=" + link).text
    assert idc.get("/setup?token=nope").status_code == 410
    assert idc.post("/api/setup", json={"token": link, "new": "Quarter-pass-91", "confirm": "Quarter-pass-91"}, headers=H).status_code == 200
    audit = idc.get("/api/admin/audit").json()["rows"]
    assert {"access.granted", "default.set", "password.setup_link"} <= {r["action"] for r in audit}
    r = idc.post("/api/admin/access", json={"emp_id": "IBI-0003", "app": "hr", "enabled": False}, headers=H)
    assert svc.apps_for("IBI-0003") == []


def test_director_chat_switch_screen_and_api(world):
    """29-Dec-2026 (chat Phase 2): the Chat column on the access screen; only the Director can change it; the change is in the history."""
    svc, clock, s, idc = world
    sign_in(idc, "harish@co.test")
    assert idc.post("/api/admin/chat-access", json={"emp_id": "IBI-0003", "allowed": False}, headers=H).status_code == 403
    idc.get("/logout")
    sign_in(idc, "director@co.test")
    page = idc.get("/admin").text
    assert ">Chat<" in page and "data-chat" in page and "/api/admin/chat-access" in page
    assert all(p["chat"] is True for p in idc.get("/api/admin/matrix").json()["people"])
    assert idc.post("/api/admin/chat-access", json={"emp_id": "IBI-0003", "allowed": False}, headers=H).status_code == 200
    assert svc.chat_allowed("IBI-0003") is False and [p["chat"] for p in idc.get("/api/admin/matrix").json()["people"] if p["emp_id"] == "IBI-0003"] == [False]
    assert idc.post("/api/admin/chat-access", json={"emp_id": "NOBODY", "allowed": False}, headers=H).status_code == 400
    assert "chat.blocked" in {r["action"] for r in idc.get("/api/admin/audit").json()["rows"]}

