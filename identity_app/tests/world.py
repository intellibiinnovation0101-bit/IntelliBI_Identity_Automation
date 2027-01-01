"""A complete identity service for tests of the applications that sign in through it (SalesIntel, HRIntel, OperationsIntel load
this file by path). Fictional people, fast password hashes, a fake clock."""
import json
import os
import sqlite3
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from identity.config import Settings, default_apps, load_matrix  # noqa: E402
from identity.service import Service, sha  # noqa: E402
from identity.store import Store  # noqa: E402

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PEOPLE = [("IBI-0001", "Intellibi Director", "director@co.test", "Active"), ("IBI-0002", "Neha Tambole", "neha@co.test", "Active"),
          ("IBI-0003", "Rahul Gawade", "rahul@co.test", "Active"), ("IBI-0004", "Harish Rathod", "harish@co.test", "Active"),
          ("IBI-0005", "Arshkhan Pathan", "arsh@co.test", "Probation"), ("IBI-0006", "Anand Satpute", "anand@co.test", "Active"),
          ("IBI-0007", "Vaishnavi Birajdar", "vaishnavi@co.test", "Probation"), ("IBI-0008", "Rajneesh Pandey", "rajneesh@co.test", "Probation"),
          ("IBI-0009", "Saurabh Devikar", "saurabh@co.test", "Probation"), ("IBI-0010", "Sneha Borade", "sneha@co.test", "Probation")]
SECRETS = {"sales": "s-sales-secret", "hr": "s-hr-secret", "ops": "s-ops-secret", "placement": "s-pl-secret"}
PW = "Passw0rd-test"


def fast_hash(p):
    import bcrypt
    return bcrypt.hashpw(p.encode(), bcrypt.gensalt(rounds=4)).decode()


class Clock:
    def __init__(self):
        self.t = 1_800_000_000.0

    def __call__(self):
        return self.t


def make_hr_db(path):
    con = sqlite3.connect(path)
    con.execute("CREATE TABLE employee(id TEXT PRIMARY KEY,name TEXT,email TEXT,status TEXT,desig TEXT,dept TEXT,mgr TEXT)")
    con.executemany("INSERT INTO employee VALUES(?,?,?,?,?,?,?)", [(i, n, e, s, "", "", "") for i, n, e, s in PEOPLE])
    con.commit()
    con.close()


def punch(svc, emp_id, at=None):
    """A biometric punch for this person at epoch `at` (default: now), stored the way HRIntel keeps it (India time, device user id = the Employee Master's `bio`).
    Since 1-Jan-2027 the working-day clock starts only from a punch-in, so a test that needs a running clock punches in first."""
    t = svc.now() if at is None else at
    con = sqlite3.connect(svc.s.hr_db_path)
    try:
        con.execute("ALTER TABLE employee ADD COLUMN bio TEXT")
    except sqlite3.OperationalError:
        pass
    bio = emp_id[-4:]
    con.execute("UPDATE employee SET bio=? WHERE id=?", (bio, emp_id))
    con.execute("CREATE TABLE IF NOT EXISTS raw_punch(id INTEGER PRIMARY KEY, user_id TEXT, at TEXT)")
    con.execute("INSERT INTO raw_punch(user_id,at) VALUES(?,?)", (bio, time.strftime("%Y-%m-%d %H:%M:%S", time.gmtime(t + 330 * 60))))
    con.commit()
    con.close()


def build(tmp_path, real_time=False):
    tmp_path = __import__("pathlib").Path(tmp_path)
    tmp_path.mkdir(parents=True, exist_ok=True)
    hr = str(tmp_path / "hr.db")
    make_hr_db(hr)
    (tmp_path / "credentials").mkdir()
    (tmp_path / "credentials" / "clients.json").write_text(json.dumps({k: sha(v) for k, v in SECRETS.items()}))
    s = Settings(festival_calendar_path=str(tmp_path / "no_calendar.json"), db_path=str(tmp_path / "id.db"), hr_db_path=hr, key_path=str(tmp_path / "credentials" / "k.key"),
                 clients_path=str(tmp_path / "credentials" / "clients.json"), cookie_secure=False, master_sync_minutes=0)
    s.apps = default_apps()
    s.workday_no_clock_for = []                      # the clock tests use the Director's login; the Director exception has its own tests
    s.apps["sales"].url, s.apps["hr"].url, s.apps["ops"].url = "http://sales.test", "http://hr.test", "http://ops.test"
    clock = __import__("time").time if real_time else Clock()
    svc = Service(s, Store(s.db_path), now=clock)
    svc.sync_master("test")
    svc.apply_matrix(load_matrix(os.path.join(HERE, "config", "access_matrix.json")), "test")
    for emp, app in json.load(open(os.path.join(HERE, "config", "default_apps.json"))).items():
        if not emp.startswith("_"):
            svc.set_default("test", emp, app)
    for emp, _n, _e, _s in PEOPLE:
        svc.db.x("UPDATE person SET password_hash=? WHERE emp_id=?", (fast_hash(PW), emp))
    return svc, clock, s


# ---- helpers for tests of an application against this identity service (no network: the identity is a TestClient)
H_IBI = {"X-IBI": "1"}


def identity_client(svc, s):
    from fastapi.testclient import TestClient
    from identity.server import create_app
    return TestClient(create_app(s, svc), base_url="http://id.test", follow_redirects=False)


def identity_poster(idc):
    """What an application's SSOClient uses for its server-to-server calls, answered by the TestClient."""
    def post(path, body):
        r = idc.post(path, json=body)
        return r.json() if r.status_code == 200 else None
    return post


def central_sign_in(idc, email):
    r = idc.post("/api/login", json={"email": email, "password": PW}, headers=H_IBI)
    assert r.status_code == 200, r.text
    return r


def browser_open(idc, appc, key, nxt="/"):
    """The browser: application /sso/login -> identity /authorize -> application /sso/callback. Returns the last response.
    (The identity session cookie is whatever `idc` holds; the application's cookies are whatever `appc` holds.)"""
    import urllib.parse
    r = appc.get("/sso/login?next=" + urllib.parse.quote(nxt))
    assert r.status_code == 302, r.text
    loc = urllib.parse.urlparse(r.headers["location"])
    assert loc.path == "/authorize"
    r2 = idc.get(loc.path + "?" + loc.query)
    if r2.status_code != 302 or not r2.headers["location"].startswith("http"):
        return r2                                  # to the login page, or the "no access" page
    cb = urllib.parse.urlparse(r2.headers["location"])
    assert cb.path == "/sso/callback", cb
    return appc.get(cb.path + "?" + cb.query)


def logout_token(svc, app_key, emp_id, sid, now=None):
    from identity import crypto
    t = int(now or svc.now())
    return crypto.sign(svc.key, {"iss": "intellibi-identity", "aud": app_key, "typ": "logout", "sub": emp_id, "sid": sid, "iat": t, "exp": t + 300})
