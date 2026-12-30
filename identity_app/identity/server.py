"""The IntelliBI Identity web service (FastAPI). Browser routes: /, /login, /authorize, /logout, /setup, /account, /admin.
Server-to-server routes (authenticated by each application's client secret): /api/token, /api/session/check,
/api/revocations."""
from __future__ import annotations

import logging
import os
from contextlib import asynccontextmanager
import re
import threading
import time
from typing import Any, Dict, Optional

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from . import APP_VERSION, backup as backup_mod, pages
from .config import APP_ORDER, Settings, load_settings
from .service import Service
from .sso_switcher import cards_script, script as switcher_js
from .store import Store

COOKIE = "ibi_idp"
STATE_RE = re.compile(r"^[A-Za-z0-9_\-]{8,200}$")
S2S = ("/api/token", "/api/session/check", "/api/revocations", "/api/day", "/api/day/claim", "/api/day/quiet", "/api/theme",
       "/api/app/people-status", "/api/app/setup-link", "/api/chat/ticket", "/api/chat/directory", "/api/chat/away")      # 29-Dec-2026: HRIntel's Users page, on behalf of the Director signed in there
log = logging.getLogger("identity")


def cert_days_left(path: str):
    """Days until the TLS certificate expires, or None when there is no readable certificate."""
    try:
        from cryptography import x509
        c = x509.load_pem_x509_certificate(open(path, "rb").read())
        exp = getattr(c, "not_valid_after_utc", None) or c.not_valid_after.replace(tzinfo=__import__("datetime").timezone.utc)
        return int((exp - __import__("datetime").datetime.now(__import__("datetime").timezone.utc)).total_seconds() // 86400)
    except Exception:
        return None


def create_app(settings: Optional[Settings] = None, service: Optional[Service] = None) -> FastAPI:
    s = settings or load_settings()
    svc = service or Service(s, Store(s.path(s.db_path)))
    @asynccontextmanager
    async def lifespan(_app):
        _startup()
        yield

    app = FastAPI(title="IntelliBI Identity", version=APP_VERSION, docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.svc = svc

    def backup_folder() -> str:
        return s.path(s.backup_folder) if s.backup_folder else os.path.join(os.path.dirname(os.path.abspath(s.path(s.db_path))), "backups")

    def _backup_today():
        try:
            day = time.strftime("%Y-%m-%d")
            dest = os.path.join(backup_folder(), f"identity-{day}.db")
            if s.backup_keep > 0 and not os.path.exists(dest):
                backup_mod.backup(s.path(s.db_path), backup_folder(), s.backup_keep)
                log.info("Backup of identity.db written: %s", dest)
        except Exception as e:                    # a failed backup is reported by /healthz, it never stops sign-in
            log.warning("Backup failed: %s", e)

    def _startup():
        if s.backup_keep > 0:
            _backup_today()

            def nightly():
                while True:
                    time.sleep(3600)
                    _backup_today()
            threading.Thread(target=nightly, daemon=True).start()
        if s.workday_enabled and s.workday_cards_enabled:
            def daily():                          # weather per branch and two messages per person, once a day after the set hour
                while True:
                    try:
                        if svc.nightly_due():
                            log.info("Daily messages made: %s", svc.pregenerate())
                    except Exception as e:        # never stops sign-in; a message is then made on first need
                        log.warning("Daily messages job failed: %s", e)
                    time.sleep(600)
            threading.Thread(target=daily, daemon=True).start()
        try:
            svc.sync_master("system")
        except Exception as e:                    # HRIntel offline: sign-in keeps working from the last copy
            log.warning("Employee Master not read: %s", e)
        if s.master_sync_minutes and s.hr_db_path:
            def loop():
                while True:
                    time.sleep(s.master_sync_minutes * 60)
                    try:
                        svc.sync_master("system")
                    except Exception as e:
                        log.warning("Employee Master not read: %s", e)
            threading.Thread(target=loop, daemon=True).start()

    # ------------------------------------------------------------ helpers
    def ip(request: Request) -> str:
        return request.client.host if request.client else ""

    def me(request: Request):
        return svc.session(request.cookies.get(COOKIE, ""))

    def html(body: str, status: int = 200) -> HTMLResponse:
        return HTMLResponse(body, status_code=status, headers={"Cache-Control": "no-store"})

    def set_cookie(resp: Response, token: str) -> None:
        resp.set_cookie(COOKIE, token, max_age=s.session_hours * 3600, httponly=True, samesite="lax", secure=s.cookie_secure, path="/")

    def err(msg: str, status: int = 400) -> JSONResponse:
        return JSONResponse({"error": msg}, status_code=status)

    @app.middleware("http")
    async def guard(request: Request, call_next):
        if request.method == "POST" and request.url.path.startswith("/api/") and request.url.path not in S2S:
            if request.headers.get("x-ibi") != "1":             # a cross-site form cannot set this header
                return err("Bad request.", 400)
        resp = await call_next(request)
        if request.url.scheme == "https":                      # browsers keep to HTTPS for this address once they have seen it
            resp.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("Referrer-Policy", "same-origin")
        resp.headers.setdefault("Content-Security-Policy", "default-src 'self'; script-src 'self' 'unsafe-inline'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'none'; form-action 'self'")
        return resp

    # ------------------------------------------------------------ browser pages
    @app.get("/healthz")
    def healthz():
        """Nothing secret: counts, version, how many days the certificate has left, when the last backup was made."""
        out = {"app": "IntelliBI Identity", "version": APP_VERSION, "people": len(svc.db.q("SELECT 1 FROM person")),
               "apps": [k for k, a in s.apps.items() if a.enabled]}
        cert = cert_days_left(s.path(s.tls_cert)) if s.tls_cert else None
        out["certificate_days_left"] = cert
        out["certificate_warning"] = bool(cert is not None and cert < 30)
        last = backup_mod.latest(backup_folder()) if s.backup_keep > 0 else None
        out["backup_hours_ago"] = None if last is None else round((time.time() - last) / 3600, 1)
        out["backup_warning"] = bool(s.backup_keep > 0 and (last is None or time.time() - last > 36 * 3600))
        return out

    @app.get("/")
    def home(request: Request):
        sess = me(request)
        if not sess:
            return RedirectResponse("/login", status_code=302)
        p = svc.person(sess["emp_id"])
        apps = svc.app_list(p["emp_id"])
        if not apps:
            return html(pages.message_page("No applications assigned yet", "Your account is active, but you have not been given access to any IntelliBI application. Please contact the Director.",
                                           '<a class="btn" href="/logout">Sign out</a>', p["name"], logout=False), 200)
        return html(pages.home_page(p["name"], apps, svc.default_app(p["emp_id"]), svc.is_admin(p["emp_id"])))

    @app.get("/login")
    def login(request: Request, app: str = "", state: str = "", done: str = "", loggedout: str = ""):
        notice = "Your password is saved. Please sign in." if done else ("You have been signed out of all IntelliBI applications." if loggedout else "")
        sess = me(request)
        if sess and app:
            return RedirectResponse(f"/authorize?app={app}&state={state}", status_code=302)
        return html(pages.login_page(s.apps, app if app in s.apps else "", state if STATE_RE.match(state or "") else "", notice))

    @app.get("/authorize")
    def authorize(request: Request, app: str = "", state: str = ""):
        if app not in s.apps or not STATE_RE.match(state or ""):
            return html(pages.message_page("This link is not valid", "Please open the application from its own address or from the header."), 400)
        kind, code = svc.authorize(request.cookies.get(COOKIE, ""), app, state)
        if kind == "login":
            return RedirectResponse(f"/login?app={app}&state={state}", status_code=302)
        if kind == "noaccess":
            sess = me(request)
            p = svc.person(sess["emp_id"])
            own = "".join(f'<a class="btn{" pri" if i == 0 else ""}" href="{a["url"]}/sso/login?next=%2F">Open {a["name"]}</a>' for i, a in enumerate(svc.app_list(p["emp_id"])))
            return html(pages.message_page(f"You do not have access to {s.apps[app].name}",
                                           "Your account can open the applications below. For anything else, please contact the Director." if own else
                                           "No applications are assigned to your account yet. Please contact the Director.", own or '<a class="btn" href="/logout">Sign out</a>', p["name"]), 403)
        if kind == "unknown":
            return html(pages.message_page("This link is not valid", "That application is not available."), 400)
        a = s.apps[app]
        return RedirectResponse(f"{a.url}{a.callback}?code={code}&state={state}", status_code=302)

    @app.get("/logout")
    def logout(request: Request):
        svc.logout(request.cookies.get(COOKIE, ""), ip(request))
        resp = RedirectResponse("/login?loggedout=1", status_code=302)
        resp.delete_cookie(COOKIE, path="/")
        return resp

    @app.get("/setup")
    def setup(token: str = ""):
        p = svc.setup_person(token)
        if not p:
            return html(pages.message_page("This link has expired", "The setup link was already used or is older than 48 hours. Ask the Director for a new one."), 410)
        return html(pages.setup_page(p["name"], token, p["email"].split("@")[0]))

    @app.get("/account")
    def account(request: Request):
        sess = me(request)
        if not sess:
            return RedirectResponse("/login", status_code=302)
        return html(pages.account_page(svc.person(sess["emp_id"])["name"]))

    @app.get("/admin")
    def admin_page(request: Request):
        sess = me(request)
        if not sess:
            return RedirectResponse("/login", status_code=302)
        if not svc.is_admin(sess["emp_id"]):
            return html(pages.message_page("Not available", "Only the Director can manage application access."), 403)
        return html(pages.admin_page(svc.person(sess["emp_id"])["name"], sess["emp_id"], s.apps))

    @app.get("/admin/cards")
    def admin_cards_page(request: Request):
        sess = me(request)
        if not sess:
            return RedirectResponse("/login", status_code=302)
        if not svc.is_admin(sess["emp_id"]):
            return html(pages.message_page("Not available", "Only the Director can manage the daily cards."), 403)
        return html(pages.cards_admin_page(svc.person(sess["emp_id"])["name"]))

    @app.get("/static/ibi-cards.js")
    def cards_js(fx: int = 0):
        return Response(cards_script(bool(fx)), media_type="application/javascript")

    @app.get("/static/ibi-switcher.js")
    def sw():
        return Response(switcher_js(), media_type="application/javascript")

    # ------------------------------------------------------------ browser API
    @app.post("/api/login")
    async def api_login(request: Request):
        try:
            b = await request.json()
        except Exception:
            return err("Bad request.")
        p, msg = svc.authenticate(str(b.get("email", "")), str(b.get("password", "")), ip(request))
        if not p:
            return err(msg, 429 if msg.startswith("Too many") else 401)
        tok, _ = svc.new_session(p["emp_id"], ip(request), request.headers.get("user-agent", ""))
        app_key, state = str(b.get("app", "")), str(b.get("state", ""))
        if app_key in s.apps and STATE_RE.match(state):
            dest = f"/authorize?app={app_key}&state={state}"
        else:
            d = svc.default_app(p["emp_id"])
            dest = f"{s.apps[d].url}/sso/login?next=%2F" if d else "/"
        resp = JSONResponse({"redirect": dest})
        set_cookie(resp, tok)
        return resp

    @app.post("/api/setup")
    async def api_setup(request: Request):
        b = await request.json()
        ok, _f, msg = svc.complete_setup(str(b.get("token", "")), str(b.get("new", "")), str(b.get("confirm", "")), ip(request))
        return JSONResponse({"ok": True}) if ok else err(msg)

    @app.post("/api/account/password")
    async def api_pw(request: Request):
        sess = me(request)
        if not sess:
            return err("Please sign in again.", 401)
        b = await request.json()
        ok, msg = svc.change_password(sess["emp_id"], str(b.get("current", "")), str(b.get("new", "")), str(b.get("confirm", "")), ip(request))
        return JSONResponse({"ok": True}) if ok else err(msg)

    @app.get("/api/me")
    def api_me(request: Request):
        sess = me(request)
        if not sess:
            return err("Not signed in.", 401)
        p = svc.person(sess["emp_id"])
        return {"emp_id": p["emp_id"], "name": p["name"], "apps": svc.app_list(p["emp_id"]), "default": svc.default_app(p["emp_id"])}

    # ------------------------------------------------------------ server to server
    @app.post("/api/token")
    async def api_token(request: Request):
        b = await request.json()
        tok = svc.exchange(str(b.get("app", "")), str(b.get("secret", "")), str(b.get("code", "")), str(b.get("state", "")))
        return JSONResponse({"identity": tok}) if tok else err("Code not accepted.", 400)

    @app.post("/api/session/check")
    async def api_check(request: Request):
        b = await request.json()
        r = svc.check(str(b.get("app", "")), str(b.get("secret", "")), str(b.get("sid", "")))
        return JSONResponse(r) if r is not None else err("Not allowed.", 403)

    @app.post("/api/day")
    async def api_day(request: Request):
        b = await request.json()
        r = svc.day(str(b.get("app", "")), str(b.get("secret", "")), str(b.get("sid", "")))
        return JSONResponse(r, headers={"Cache-Control": "no-store"}) if r is not None else err("Not allowed.", 403)

    @app.post("/api/day/claim")
    async def api_day_claim(request: Request):
        b = await request.json()
        r = svc.claim_card(str(b.get("app", "")), str(b.get("secret", "")), str(b.get("sid", "")), str(b.get("kind", "")))
        return JSONResponse(r, headers={"Cache-Control": "no-store"}) if r is not None else err("Not allowed.", 403)

    @app.post("/api/day/quiet")
    async def api_day_quiet(request: Request):
        b = await request.json()
        r = svc.quiet_for_session(str(b.get("app", "")), str(b.get("secret", "")), str(b.get("sid", "")), bool(b.get("on")))
        return JSONResponse(r, headers={"Cache-Control": "no-store"}) if r is not None else err("Not allowed.", 403)

    @app.post("/api/theme")
    async def api_theme(request: Request):
        b = await request.json()
        r = svc.theme_for_session(str(b.get("app", "")), str(b.get("secret", "")), str(b.get("sid", "")), str(b.get("op", "get")), str(b.get("theme", "")))
        return JSONResponse(r, headers={"Cache-Control": "no-store"}) if r is not None else err("Not allowed.", 403)

    @app.post("/api/revocations")
    async def api_rev(request: Request):
        b = await request.json()
        r = svc.revocations(str(b.get("app", "")), str(b.get("secret", "")), int(b.get("since", 0) or 0))
        return JSONResponse(r) if r is not None else err("Not allowed.", 403)

    @app.post("/api/chat/ticket")
    async def api_chat_ticket(request: Request):          # 29-Dec-2026: IntelliBI Chat (dormant unless chat_enabled)
        b = await request.json()
        r = svc.chat_ticket(str(b.get("app", "")), str(b.get("secret", "")), str(b.get("sid", "")))
        return JSONResponse(r, headers={"Cache-Control": "no-store"}) if r is not None else err("Not allowed.", 403)

    @app.post("/api/chat/directory")
    async def api_chat_directory(request: Request):
        b = await request.json()
        r = svc.chat_directory(str(b.get("app", "")), str(b.get("secret", "")))
        return JSONResponse(r, headers={"Cache-Control": "no-store"}) if r is not None else err("Not allowed.", 403)

    @app.post("/api/chat/away")                           # 30-Dec-2026: out of office, from HRIntel (employee ID and last day only)
    async def api_chat_away(request: Request):
        b = await request.json()
        r = svc.chat_away(str(b.get("app", "")), str(b.get("secret", "")))
        return JSONResponse(r, headers={"Cache-Control": "no-store"}) if r is not None else err("Not allowed.", 403)

    @app.post("/api/app/people-status")
    async def api_app_people(request: Request):
        b = await request.json()
        r = svc.people_status_for(str(b.get("app", "")), str(b.get("secret", "")), str(b.get("sid", "")))
        return JSONResponse(r, headers={"Cache-Control": "no-store"}) if r is not None else err("Not allowed.", 403)

    @app.post("/api/app/setup-link")
    async def api_app_setup_link(request: Request):
        b = await request.json()
        r = svc.setup_link_for(str(b.get("app", "")), str(b.get("secret", "")), str(b.get("sid", "")), str(b.get("emp_id", "")), bool(b.get("reset")), ip(request))
        return JSONResponse(r, headers={"Cache-Control": "no-store"}) if r is not None else err("Not allowed.", 403)

    # ------------------------------------------------------------ Director
    def admin(request: Request):
        sess = me(request)
        return sess if sess and svc.is_admin(sess["emp_id"]) else None

    @app.get("/api/admin/matrix")
    def a_matrix(request: Request):
        if not admin(request):
            return err("Not allowed.", 403)
        return {"people": svc.matrix(), "apps": {k: a.name for k, a in s.apps.items()}, "order": APP_ORDER}

    @app.get("/api/admin/audit")
    def a_audit(request: Request, emp_id: str = ""):
        if not admin(request):
            return err("Not allowed.", 403)
        return {"rows": svc.audit_rows(40, emp_id, changes_only=True)}

    @app.get("/api/admin/cards/info")
    def a_cards_info(request: Request):
        if not admin(request):
            return err("Not allowed.", 403)
        return {"health": svc.calendar_health(), "gaps": svc.data_gaps(), "prefs": svc.prefs_list(), "settings": svc.card_settings()}

    @app.get("/api/admin/cards/preview")
    def a_cards_preview(request: Request, emp_id: str = "", day: str = "", kind: str = "start", seen: str = "0"):
        if not admin(request):
            return err("Not allowed.", 403)
        r = svc.preview(emp_id, day, kind, seen == "1")
        return r if r else err("Choose a person and a valid date.")

    @app.post("/api/admin/cards/pref")
    async def a_cards_pref(request: Request):
        return await act(request, lambda who, b: svc.set_pref(who, str(b.get("emp_id", "")), bool(b.get("hide_bday")), bool(b.get("hide_anniv")), str(b.get("nick", "")), bool(b["quiet"]) if "quiet" in b else None))

    @app.post("/api/admin/cards/setting")
    async def a_cards_setting(request: Request):
        return await act(request, lambda who, b: svc.set_card_setting(who, str(b.get("key", "")), str(b.get("value", ""))))

    async def act(request: Request, fn):
        sess = admin(request)
        if not sess:
            return err("Not allowed.", 403)
        b = await request.json()
        ok, msg = fn(sess["emp_id"], b)
        return JSONResponse({"ok": True}) if ok else err(msg)

    @app.post("/api/admin/access")
    async def a_access(request: Request):
        return await act(request, lambda who, b: svc.set_access(who, str(b.get("emp_id", "")), str(b.get("app", "")), bool(b.get("enabled")), ip(request)))

    @app.post("/api/admin/chat-access")
    async def a_chat_access(request: Request):
        return await act(request, lambda who, b: svc.set_chat_access(who, str(b.get("emp_id", "")), bool(b.get("allowed")), ip(request)))

    @app.post("/api/admin/default")
    async def a_default(request: Request):
        return await act(request, lambda who, b: svc.set_default(who, str(b.get("emp_id", "")), str(b.get("app", ""))))

    @app.post("/api/admin/suspend")
    async def a_suspend(request: Request):
        return await act(request, lambda who, b: svc.set_suspended(who, str(b.get("emp_id", "")), bool(b.get("suspended"))))

    @app.post("/api/admin/signout")
    async def a_signout(request: Request):
        return await act(request, lambda who, b: (svc.revoke_person(str(b.get("emp_id", "")), "signed out by the Director", who) or True, ""))

    @app.post("/api/admin/setup-link")
    async def a_setup(request: Request):
        sess = admin(request)
        if not sess:
            return err("Not allowed.", 403)
        b = await request.json()
        emp = str(b.get("emp_id", ""))
        tok = svc.issue_setup(sess["emp_id"], emp, ip(request))
        if not tok:
            return err("Unknown person.")
        if b.get("reset"):
            svc.revoke_person(emp, "password reset by the Director", sess["emp_id"])
        return {"token": tok}

    @app.post("/api/admin/sync")
    async def a_sync(request: Request):
        sess = admin(request)
        if not sess:
            return err("Not allowed.", 403)
        try:
            r = svc.sync_master(sess["emp_id"])
        except Exception as e:
            return err(f"The Employee Master could not be read ({type(e).__name__}).", 502)
        return {"added": r["added"], "changed": r["changed"]}

    return app
