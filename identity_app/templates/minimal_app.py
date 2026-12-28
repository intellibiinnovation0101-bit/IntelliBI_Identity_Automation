"""The smallest application that follows the IntelliBI sign-in standard. PlacementIntel (and any later application) starts from this:
copy sso_client.py + sso_switcher.py next to it (identical copies, never edited), keep its own users and roles, and write only
the four small functions marked  # <- yours.  tests/test_new_app_standard.py runs this file against the real identity service and
is the conformance test for any application: the same behaviours must hold in yours.

What the standard asks of an application
  1. Mount the router from SSOClient (routes /sso/login, /sso/callback, /sso/logout, /sso/backchannel-logout, /sso/status, /sso/apps, /sso/switcher.js).
  2. issue_local(): find YOUR user by the employee ID in the identity (never by name or e-mail), set YOUR cookie, return False when there is none.
  3. On every protected request call sso.identity(request): shadow mode only observes, enforce mode refuses a request whose identity is missing or is another person.
  4. Own password login: refused in enforce mode (except break-glass people, when "break_glass" is on). New users get no password of their own.
  5. Logout returns sso_logout (= "/sso/logout") when the person signed in through IntelliBI.
  6. The header has `.topbar .brand .bnm` (the product name); load <script src="/sso/switcher.js" defer> on the page.
  7. The page offers "Sign in with IntelliBI" next to the own login (shadow) or goes straight to /sso/login (enforce); /sso/status says which."""
from __future__ import annotations

import secrets
from typing import Dict, Optional

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse, JSONResponse

from sso_client import SSOClient, SSOConfig

COOKIE = "placement_session"


def create(cfg: SSOConfig, users: Dict[str, dict]) -> FastAPI:
    """users: {employee_id: {"name":..., "email":..., "password": <own login, optional>}}  <- yours: your own user store."""
    app = FastAPI()
    sso = SSOClient(cfg)
    sessions: Dict[str, str] = {}                                    # <- yours: your own session store (cookie value -> employee id)

    def issue_local(request, ident, resp) -> bool:
        u = users.get(ident["sub"])                                  # <- yours: find your user by employee ID
        if not u:
            return False
        tok = secrets.token_urlsafe(24)
        sessions[tok] = ident["sub"]
        resp.set_cookie(COOKIE, tok, httponly=True, samesite="lax", secure=cfg.secure_cookie)
        return True

    app.include_router(sso.router(issue_local=issue_local, clear_local=lambda resp: resp.delete_cookie(COOKIE)))

    def current(request: Request) -> Optional[dict]:
        emp = sessions.get(request.cookies.get(COOKIE, ""))          # <- yours: your own session check
        if not emp or emp not in users:
            return None
        if cfg.enabled:
            p = sso.identity(request)
            if cfg.enforcing and not ((p and p["sub"] == emp) or (cfg.break_glass and emp in cfg.break_glass_ids)):
                return None
        return dict(users[emp], emp=emp)

    @app.get("/", response_class=HTMLResponse)
    def home():
        return ('<!doctype html><html><body><header class="topbar"><span class="brand"><span class="bnm">PlacementIntel</span></span></header>'
                '<main id="m">Placement</main><script src="/sso/switcher.js" defer></script></body></html>')

    @app.post("/api/login")
    async def login(request: Request):
        b = await request.json()
        u = next(((e, x) for e, x in users.items() if x.get("email") == b.get("email") and x.get("password") and x["password"] == b.get("password")), None)
        if not u or (cfg.enforcing and not (cfg.break_glass and u[0] in cfg.break_glass_ids)):
            return JSONResponse({"error": "Please sign in with IntelliBI." if cfg.enforcing else "Wrong e-mail or password."}, status_code=403 if cfg.enforcing else 401)
        tok = secrets.token_urlsafe(24)
        sessions[tok] = u[0]
        r = JSONResponse({"ok": True})
        r.set_cookie(COOKIE, tok, httponly=True, samesite="lax")
        return r

    @app.get("/api/me")
    def me(request: Request):
        u = current(request)
        return u if u else JSONResponse({"error": "login"}, status_code=401)

    @app.post("/api/logout")
    def logout(request: Request):
        sessions.pop(request.cookies.get(COOKIE, ""), None)
        r = JSONResponse({"ok": True, "sso_logout": sso.logout_path(request)})
        r.delete_cookie(COOKIE)
        return r

    app.state.sso = sso
    return app
