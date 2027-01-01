"""A self-contained demo of the whole sign-in on this computer with FICTIONAL data: the identity service plus three stand-in
portals (SalesIntel, HRIntel, OperationsIntel) that use the real header and the real switcher. Nothing here touches the real
applications or databases.   python tools/demo_stack.py   (then open the printed address; password for everyone: Demo-pass-12)"""
from __future__ import annotations

import json
import os
import socket
import sqlite3
import sys
import tempfile
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import uvicorn  # noqa: E402
from fastapi import FastAPI, Request  # noqa: E402
from fastapi.responses import HTMLResponse, RedirectResponse  # noqa: E402

from identity._logo import LOGO_DATA_URI  # noqa: E402
from identity.config import AppDef, Settings, load_matrix  # noqa: E402
from identity.server import create_app  # noqa: E402
from identity.service import Service, hash_password, sha  # noqa: E402
from identity.sso_client import SSOClient, SSOConfig  # noqa: E402
from identity.store import Store  # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEMO_PW = "Demo-pass-12"
PEOPLE = [("IBI-0001", "IntelliBI Director", "director", "Active"), ("IBI-0002", "Neha Tambole", "neha", "Active"), ("IBI-0003", "Rahul Gawade", "rahul", "Active"),
          ("IBI-0004", "Harish Rathod", "harish", "Active"), ("IBI-0005", "Arshkhan Pathan", "arshkhan", "Probation"), ("IBI-0006", "Anand Satpute", "anand", "Active"),
          ("IBI-0007", "Vaishnavi Birajdar", "vaishnavi", "Probation"), ("IBI-0008", "Rajneesh Pandey", "rajneesh", "Probation"),
          ("IBI-0009", "Saurabh Devikar", "saurabh", "Probation"), ("IBI-0010", "Sneha Borade", "sneha", "Probation")]
BRAND = {"sales": ("Sales", "SalesIntel", "Leads and follow-ups (demo data)"), "hr": ("HR", "HRIntel", "People and leave (demo data)"),
         "ops": ("Operations", "OperationsIntel", "Batches and attendance (demo data)")}


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def portal(key: str, sso: SSOClient, users: dict) -> FastAPI:
    """A stand-in application: its own cookie, its own users keyed by employee ID, the real header + switcher."""
    app = FastAPI()
    a, full, blurb = BRAND[key]
    cookie = key + "_local"

    def issue(request, ident, resp):
        if ident["sub"] not in users:
            return False
        resp.set_cookie(cookie, "L-" + ident["sub"], httponly=True, samesite="lax")
        return True

    def clear(resp):
        resp.delete_cookie(cookie)
    app.include_router(sso.router(issue_local=issue, clear_local=clear))

    @app.get("/")
    def home(request: Request):
        ident = sso.identity(request)
        if not ident or request.cookies.get(cookie) != "L-" + ident["sub"]:
            return RedirectResponse("/sso/login?next=%2F", status_code=302)
        role = users[ident["sub"]]
        return HTMLResponse(f"""<!doctype html><html lang=en><head><meta charset=utf-8><title>{full}</title><style>
body{{margin:0;font-family:Inter,"Segoe UI",system-ui,sans-serif;background:#f3f6fb;color:#07234a}}
.topbar{{height:56px;display:flex;align-items:center;gap:14px;padding:0 20px;background:#fff;border-bottom:1px solid #dfe5ee}}
.brand{{display:flex;align-items:center;gap:14px}}.brand img{{height:26px}}.bsep{{width:1px;height:26px;background:#c5d0e0}}
.bnm{{font-size:22px;font-weight:700;line-height:1}}.si-s{{color:#035fff}}.si-i{{color:#f45e1e}}.grow{{flex:1}}
.chip{{display:flex;align-items:center;gap:9px;font-size:13px;font-weight:600}}.av{{width:30px;height:30px;border-radius:50%;background:#07234a;color:#fff;font-size:12px;display:flex;align-items:center;justify-content:center}}
.lo{{border:1px solid #c5d0e0;border-radius:8px;padding:7px 14px;font-size:13px;font-weight:600;color:#07234a;text-decoration:none;background:#fff}}
main{{padding:32px 40px}}</style></head><body><div class=topbar><div class=brand id=brand><img src="{LOGO_DATA_URI}" alt=IntelliBI><span class=bsep></span>
<span class=bnm><span class=si-s>{a}</span><span class=si-i>Intel</span></span></div><div class=grow></div>
<div class=chip><div class=av>{"".join(w[0] for w in ident["name"].split()[:2])}</div>{ident["name"]}</div><a class=lo href="/sso/logout">Logout</a></div>
<main><h1>{full} home</h1><p>{blurb}. Signed in as {ident["name"]} ({ident["sub"]}); this application's own role for you: <b>{role}</b>.</p></main>
<script src="/sso/switcher.js" defer></script></body></html>""")
    return app


class Server:
    def __init__(self, app, port):
        self.server = uvicorn.Server(uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning"))
        self.thread = threading.Thread(target=self.server.run, daemon=True)

    def start(self):
        self.thread.start()
        for _ in range(100):
            if self.server.started:
                return
            time.sleep(0.05)

    def stop(self):
        self.server.should_exit = True
        self.thread.join(timeout=5)


def build(tmp: str):
    """Returns (urls, servers, service). Host names are *.localhost so every service has its own cookies."""
    ports = {k: free_port() for k in ("id", "sales", "hr", "ops")}
    urls = {k: f"http://{k}.localhost:{p}" for k, p in ports.items()}
    inner = {k: f"http://127.0.0.1:{p}" for k, p in ports.items()}     # server-to-server (this computer cannot resolve *.localhost)
    hr = os.path.join(tmp, "hr.db")
    con = sqlite3.connect(hr)
    con.execute("CREATE TABLE employee(id TEXT PRIMARY KEY,name TEXT,email TEXT,status TEXT,desig TEXT,dept TEXT,mgr TEXT)")
    con.executemany("INSERT INTO employee VALUES(?,?,?,?,?,?,?)", [(i, n, f"{e}@demo.intellibi.test", st, "", "", "") for i, n, e, st in PEOPLE])
    # everybody has punched in a little while ago (India time), so the demo clocks run; the working-day clock starts only from a biometric punch-in
    con.execute("ALTER TABLE employee ADD COLUMN bio TEXT")
    con.execute("CREATE TABLE raw_punch(id INTEGER PRIMARY KEY, user_id TEXT, at TEXT)")
    ist = time.time() + 330 * 60
    at = max(ist - 9000, ist - ist % 86400 + 60)
    for i, *_ in PEOPLE:
        con.execute("UPDATE employee SET bio=? WHERE id=?", (i[-4:], i))
        con.execute("INSERT INTO raw_punch(user_id,at) VALUES(?,?)", (i[-4:], time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(at))))
    con.commit()
    con.close()
    os.makedirs(os.path.join(tmp, "credentials"), exist_ok=True)
    secrets_ = {k: f"demo-secret-{k}" for k in ("sales", "hr", "ops", "placement")}
    json.dump({k: sha(v) for k, v in secrets_.items()}, open(os.path.join(tmp, "credentials", "clients.json"), "w"))
    s = Settings(db_path=os.path.join(tmp, "id.db"), hr_db_path=hr, key_path=os.path.join(tmp, "credentials", "k.key"),
                 clients_path=os.path.join(tmp, "credentials", "clients.json"), cookie_secure=False, master_sync_minutes=0, public_url=urls["id"])
    s.apps = {"sales": AppDef("sales", "SalesIntel", urls["sales"], internal_url=inner["sales"]), "hr": AppDef("hr", "HRIntel", urls["hr"], internal_url=inner["hr"]), "ops": AppDef("ops", "OperationsIntel", urls["ops"], internal_url=inner["ops"]),
              "placement": AppDef("placement", "PlacementIntel", "http://placement.localhost:1", enabled=False)}
    s.workday_no_clock_for = []                       # the demo and its tests show the clock for the demo Director too
    svc = Service(s, Store(s.db_path))
    svc.sync_master("demo")
    svc.apply_matrix(load_matrix(os.path.join(HERE, "config", "access_matrix.json")), "demo")
    for emp, app in json.load(open(os.path.join(HERE, "config", "default_apps.json"))).items():
        if not emp.startswith("_"):
            svc.set_default("demo", emp, app)
    h = hash_password(DEMO_PW)
    for emp, *_ in PEOPLE:
        svc.db.x("UPDATE person SET password_hash=? WHERE emp_id=?", (h, emp))
    # each stand-in application has its own users: only some people (the real apps map by employee ID the same way)
    local = {"sales": {"IBI-0001": "Director", "IBI-0004": "Manager", "IBI-0005": "Counsellor", "IBI-0008": "Counsellor", "IBI-0009": "Counsellor"},
             "hr": {p[0]: ("Director" if p[0] == "IBI-0001" else "Employee") for p in PEOPLE if p[0] != "IBI-0003"},
             "ops": {"IBI-0001": "Director", "IBI-0002": "Coordinator"}}
    servers = {"id": Server(create_app(s, svc), ports["id"])}
    for k in ("sales", "hr", "ops"):
        cfg = SSOConfig(enabled=True, app=k, identity_url=urls["id"], identity_internal_url=inner["id"], public_key=svc.public_pem, secret=secrets_[k], secure_cookie=False)
        servers[k] = Server(portal(k, SSOClient(cfg), local[k]), ports[k])
    return urls, servers, svc


if __name__ == "__main__":
    tmp = tempfile.mkdtemp(prefix="ibi-demo-")
    urls, servers, svc = build(tmp)
    for sv in servers.values():
        sv.start()
    print("=" * 78)
    print(" IntelliBI sign-in demo - FICTIONAL people and data, nothing real is touched")
    print("=" * 78)
    print(" Start page :", urls["id"])
    print(" Password for everybody:", DEMO_PW)
    print(" Sign in with  <name>@demo.intellibi.test :")
    for emp, name, mail, _st in PEOPLE:
        print("    %-42s %-20s %s" % (mail + "@demo.intellibi.test", name, emp))
    print(" Things to try:")
    print("   1. director@...  -> one sign-in, the header shows SalesIntel | HRIntel | OperationsIntel; click each: no 2nd password.")
    print("   2. Logout in any one application -> the others ask you to sign in again (one logout ends all).")
    print("   3. neha@...      -> only HRIntel and OperationsIntel appear.   4. sneha@... -> HRIntel only.")
    print("   5. rahul@...     -> 'no applications assigned yet' (Rahul has no access).")
    print("   6. harish@...    -> SalesIntel and HRIntel (not OperationsIntel).   7. a wrong password -> refused.")
    print(" Stop: close this window (or Ctrl+C).")
    if "--no-open" not in sys.argv:
        try:
            import webbrowser
            webbrowser.open(urls["id"])
        except Exception:
            pass
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
