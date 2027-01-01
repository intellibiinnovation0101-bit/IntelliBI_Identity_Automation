"""All identity rules: sign-in, the central session, who may open which application, the signed identity handed to an
application, logout / revocation, and the Director's access management. No HTTP in here."""
from __future__ import annotations

import calendar
import hashlib
import hmac
import datetime
import json
import logging
import os
import re
import secrets
import threading
import time
import urllib.request
from typing import Any, Dict, List, Optional, Tuple

import bcrypt

from . import crypto, employees
from .brand import brand_name
from .config import APP_ORDER, Settings
from .intellibi_theme import THEMES
from .store import Store

log = logging.getLogger("identity.cards")
SOUND_LEVELS = {"soft": 0.16, "normal": 0.32, "lively": 0.55}      # loudness of the celebration sound at each Director setting
_DUMMY = bcrypt.hashpw(b"not-a-login", bcrypt.gensalt(rounds=10)).decode()


def sha(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def brand_card(x):
    """29-Dec-2026: the company name is written IntelliBI in everything a card says: greeting, heading, lines, names of colleagues,
    a preferred name typed by hand. Applied where a card leaves this service, so a card that was made and kept before the rule
    (the nightly job stores them) is put right as well."""
    if isinstance(x, str):
        return brand_name(x)
    if isinstance(x, list):
        return [brand_card(v) for v in x]
    if isinstance(x, dict):
        return {k: brand_card(v) for k, v in x.items()}
    return x


def hash_password(plain: str) -> str:
    return bcrypt.hashpw(plain.encode("utf-8"), bcrypt.gensalt()).decode("ascii")


def password_problem(new: str, confirm: str, email: str) -> Tuple[str, str]:
    """('', '') when acceptable (the same rules as HRIntel), else (field, message)."""
    if not new or len(new) < 8:
        return "new", "The password must be at least 8 characters long."
    if new != new.strip():
        return "new", "The password cannot start or end with a space."
    if len(new.encode("utf-8")) > 72:
        return "new", "The password is too long (at most 72 characters)."
    if not re.search(r"[A-Za-z]", new) or not re.search(r"\d", new):
        return "new", "The password must contain at least one letter and one number."
    local = (email or "").lower().split("@")[0]
    if len(local) >= 4 and local in new.lower():
        return "new", "The password must not contain your login e-mail."
    if new != confirm:
        return "confirm", "The two passwords do not match."
    return "", ""


class Throttle:
    def __init__(self, limit: int, window: int):
        self.limit, self.window, self._f, self._l = limit, window, {}, threading.Lock()

    def wait(self, key: str) -> int:
        now = time.time()
        with self._l:
            lst = self._f[key] = [t for t in self._f.get(key, []) if now - t < self.window]
            return int(self.window - (now - lst[0])) + 1 if len(lst) >= self.limit else 0

    def failed(self, key: str) -> None:
        with self._l:
            self._f.setdefault(key, []).append(time.time())

    def reset(self, key: str) -> None:
        with self._l:
            self._f.pop(key, None)


class Service:
    def __init__(self, settings: Settings, store: Store, key=None, now=time.time):
        self.s, self.db, self.now = settings, store, now
        self.key = key or crypto.load_or_create_private_key(settings.path(settings.key_path))
        self.public_pem = crypto.public_pem(self.key)
        self.throttle = Throttle(settings.login_limit, settings.login_window)
        self.notify_log: List[Dict[str, Any]] = []      # last back-channel results (for the admin screen and tests)

    # ---------------------------------------------------------------- people
    def person(self, emp_id: str):
        return self.db.one("SELECT * FROM person WHERE emp_id=?", (emp_id,))

    def find_login(self, email: str):
        e = (email or "").strip().lower()
        p = self.db.one("SELECT * FROM person WHERE lower(email)=?", (e,))
        if p:
            return p
        a = self.db.one("SELECT emp_id FROM alias WHERE lower(email)=? AND (expires=0 OR expires>?)", (e, int(self.now())))
        return self.person(a["emp_id"]) if a else None

    def can_sign_in(self, p) -> bool:
        return bool(p) and not p["suspended"] and p["hr_status"] in self.s.login_statuses and bool(p["password_hash"])

    def apps_for(self, emp_id: str) -> List[str]:
        on = {r["app"] for r in self.db.q("SELECT app FROM app_access WHERE emp_id=? AND enabled=1", (emp_id,))}
        return [a for a in APP_ORDER if a in on and a in self.s.apps and self.s.apps[a].enabled]

    def default_app(self, emp_id: str) -> str:
        p, apps = self.person(emp_id), self.apps_for(emp_id)
        return p["default_app"] if p and p["default_app"] in apps else (apps[0] if apps else "")

    def app_list(self, emp_id: str) -> List[Dict[str, str]]:
        return [{"key": a, "name": self.s.apps[a].name, "url": self.s.apps[a].url} for a in self.apps_for(emp_id)]

    def sync_master(self, actor: str = "system") -> Dict[str, Any]:
        if not self.s.hr_db_path:
            return {"added": 0, "changed": 0, "status_changed": []}
        res = employees.sync(self.db, employees.read_master(self.s.path(self.s.hr_db_path)), actor)
        for emp in res["status_changed"]:
            p = self.person(emp)
            if p and p["hr_status"] not in self.s.login_statuses:
                self.revoke_person(emp, f"HR status {p['hr_status']}", actor)
        return res

    # ---------------------------------------------------------------- sign-in
    def authenticate(self, email: str, password: str, ip: str = "") -> Tuple[Optional[Any], str]:
        key = (email or "").strip().lower()
        wait = max(self.throttle.wait("e:" + key), self.throttle.wait("i:" + ip) if ip else 0)
        if wait:
            return None, f"Too many attempts. Try again in {max(1, wait // 60)} minute(s)."
        p = self.find_login(email)
        ok = False
        try:
            ok = bcrypt.checkpw((password or "").encode()[:72], (p["password_hash"] if p and p["password_hash"] else _DUMMY).encode())
        except Exception:
            ok = False
        if not (p and ok and self.can_sign_in(p)):
            self.throttle.failed("e:" + key)
            if ip:
                self.throttle.failed("i:" + ip)
            self.db.audit("anonymous", "login.failed", p["emp_id"] if p else "", f"{key}", ip)
            return None, "The e-mail or password is not correct."
        self.throttle.reset("e:" + key)
        self.db.x("UPDATE person SET last_login=? WHERE emp_id=?", (int(self.now()), p["emp_id"]))
        return p, ""

    # ---------------------------------------------------------------- working day (header clock; informational only)
    def _day_key(self, t: float) -> str:
        return time.strftime("%Y-%m-%d", time.gmtime(t + self.s.workday_utc_offset_minutes * 60))

    def _work_row(self, emp_id: str, t: float, create: bool):
        """The employee's working-day record in force at time t: today's, or yesterday's while its logoff time has not passed
        (a late evening that runs past midnight stays one day); else None, or a new one when create is set."""
        today = self.db.one("SELECT * FROM work_day WHERE emp_id=? AND day=?", (emp_id, self._day_key(t)))
        if today:
            return today
        prev = self.db.one("SELECT * FROM work_day WHERE emp_id=? AND day=?", (emp_id, self._day_key(t - 86400)))
        if prev and t < prev["first_login"] + self.s.workday_hours * 3600:
            return prev
        if not create:
            return None
        self.db.x("INSERT OR IGNORE INTO work_day(emp_id,day,first_login) VALUES(?,?,?)", (emp_id, self._day_key(t), int(t)))
        return self.db.one("SELECT * FROM work_day WHERE emp_id=? AND day=?", (emp_id, self._day_key(t)))

    def note_login(self, emp_id: str) -> None:
        if self.s.workday_enabled:
            self._work_row(emp_id, self.now(), create=True)

    def _punch(self, emp_id: str, day: str, t: float, signed: float = 0) -> Tuple[int, str]:
        """(punch time as a UTC timestamp, state) for that working day, read from HRIntel (read-only).
        state: 'ok' the first biometric punch is known; 'missing' the person has no valid punch although HRIntel's attendance data already reaches
        past their sign-in (by the grace minutes), so a punch made before signing in would be there; 'sync' it cannot be told yet: HRIntel's data
        cannot be read, or it does not yet reach the sign-in (the biometric loader runs on a schedule, so a punch made a few minutes ago is often
        not loaded yet: that is a wait, never "missing"). A punch once seen is kept, so a later failed read never takes it away."""
        kept = self.db.one("SELECT at FROM work_punch WHERE emp_id=? AND day=?", (emp_id, day))
        kept_ts = int(kept["at"]) if kept else 0
        ts, state = 0, "sync"
        if self.s.hr_db_path:
            try:
                from . import hr_lookup
                path = self.s.path(self.s.hr_db_path)
                at, st = hr_lookup.first_punch_state(path, emp_id, day)
                if st == "ok":
                    ts = calendar.timegm(time.strptime(at, "%Y-%m-%d %H:%M:%S")) - self.s.workday_utc_offset_minutes * 60
                    if t - 86400 < ts <= t + 120:
                        state = "ok"
                    else:
                        ts, state = 0, "missing"
                elif st == "missing":
                    state = "sync"
                    mark = hr_lookup.punch_watermark(path)
                    if mark and mark != "x" and signed:
                        reach = calendar.timegm(time.strptime(mark, "%Y-%m-%d %H:%M:%S")) - self.s.workday_utc_offset_minutes * 60
                        if reach >= signed + self.s.workday_punch_grace_minutes * 60:
                            state = "missing"
            except Exception:
                ts, state = 0, "sync"
        if state == "ok":
            if not kept_ts or ts < kept_ts:
                self.db.x("INSERT OR REPLACE INTO work_punch(emp_id,day,at) VALUES(?,?,?)", (emp_id, day, int(ts)))
            return int(min(ts, kept_ts) if kept_ts else ts), "ok"           # the first punch of the day, even if a later read no longer lists an earlier one
        if kept_ts:
            return kept_ts, "ok"
        return 0, state


    def day(self, app: str, secret: str, sid: str) -> Optional[Dict[str, Any]]:
        """Application call for the header clock: when the person first signed in today and when the day ends.
        Reading this is not activity (it does not extend the idle timeout)."""
        if not self.client_ok(app, secret):
            return None
        if not self.s.workday_enabled:
            return {"enabled": False}
        live = self._live(self.db.one("SELECT * FROM session WHERE sid=?", (sid,)), touch=False)
        if not live:
            return {"enabled": False, "state": "ended"}
        t = self.now()
        row = self._work_row(live["emp_id"], t, create=True)
        signed = int(row["first_login"])
        punch, state = self._punch(row["emp_id"], row["day"], t, signed)
        # the day starts ONLY at the biometric punch-in, never at the portal sign-in: with no valid punch there is no countdown, and the clock says why
        out = {"enabled": True, "hours": self.s.workday_hours, "now": int(t), "state": state,
               "th": [self.s.workday_amber_after_minutes * 60, self.s.workday_green_after_minutes * 60]}
        if state == "ok":
            out.update({"start": punch, "logoff": int(punch + self.s.workday_hours * 3600), "src": "punch"})
        else:
            out.update({"start": None, "logoff": None, "src": "none"})
        logoff = out["logoff"]
        if self.s.workday_cards_enabled:                   # which cards are still owed today (the text is fetched only when one is shown)
            local_hour = int(((signed + self.s.workday_utc_offset_minutes * 60) % 86400) // 3600)
            out["w"] = int(not row["welcome"] and t - signed < 45 * 60 and local_hour < self.s.workday_welcome_until_hour)
            out["r"] = int(state == "ok" and not row["reminder"] and t - logoff < 2 * 3600)   # owed; it is shown when the time left reaches `rm` minutes (never without a punch-in)
            out["rm"] = self.s.workday_reminder_minutes
            out["al"] = int(state == "ok" and self.card_settings()["alert"])           # whether a person in another tab is alerted (notification, flashing title)
        if live["emp_id"] in self.s.workday_no_clock_for:             # the Director: no clock, no logoff reminder, no alert (the welcome card is kept)
            out["clock"], out["r"], out["al"] = 0, 0, 0
        return out

    def claim_card(self, app: str, secret: str, sid: str, kind: str) -> Optional[Dict[str, Any]]:
        """The first portal or tab to ask for today's welcome / reminder gets it; everybody else gets {"card": None}. Once a day, per person."""
        if not self.client_ok(app, secret):
            return None
        if kind in ("alert1", "alert2"):
            return self._claim_alert(app, secret, sid, kind)
        d = self.day(app, secret, sid)
        if not d or not d.get("enabled") or kind not in ("welcome", "reminder") or not d.get("w" if kind == "welcome" else "r"):
            return {"card": None}
        if kind == "reminder" and (d.get("logoff") is None or d["logoff"] - d["now"] > self.s.workday_reminder_minutes * 60 + 10):      # not yet time (10 s of clock tolerance)
            return {"card": None}
        live = self._live(self.db.one("SELECT * FROM session WHERE sid=?", (sid,)), touch=False)
        row = self._work_row(live["emp_id"], self.now(), create=False)
        if not row:
            return {"card": None}
        t = int(self.now())
        n = self.db.x("UPDATE work_day SET %s=? WHERE emp_id=? AND day=? AND %s=''" % (kind, kind), (str(t), row["emp_id"], row["day"]))
        if not n:                                          # another tab got there first
            return {"card": None}
        from .daily_messages import greeting
        local = t + self.s.workday_utc_offset_minutes * 60
        card = dict(self.message_for(row["emp_id"], self._day_key(t), "start" if kind == "welcome" else "end"))
        card["slot"] = "morning" if (local % 86400) // 3600 < 12 else "afternoon"        # the greeting follows the hour it is shown
        try:
            card = self._finish_card(row["emp_id"], card, self._day_key(t), "start" if kind == "welcome" else "end")
        except Exception:                                  # the extras are never allowed to stop the ordinary card
            log.exception("daily card extras failed")
            card = {k: v for k, v in card.items() if k not in ("wish", "day", "cel")}
            card["theme"] = card["theme"] if card.get("theme") not in ("birthday", "anniversary") else "gratitude"
        card["slot"] = "morning" if (local % 86400) // 3600 < 12 else "afternoon"
        card["hi"] = greeting(card)
        return {"card": brand_card(card), "kind": kind}

    def _claim_alert(self, app: str, secret: str, sid: str, kind: str) -> Dict[str, Any]:
        """A tab that is in the background asks whether to alert. `owed` says the reminder card has not been shown yet, so every such tab may flash its title;
        `alert` is 1 for only one tab or portal per stage (the first), which shows the system notification. alert1 is due when the reminder is due, alert2 one minute before logoff."""
        none = {"alert": 0, "owed": 0}
        d = self.day(app, secret, sid)
        if not d or not d.get("enabled") or not d.get("al") or not d.get("r"):
            return none
        if d.get("logoff") is None:
            return none
        left = d["logoff"] - d["now"]
        if left <= 0 or left > (self.s.workday_reminder_minutes * 60 if kind == "alert1" else 60) + 10:
            return none
        live = self._live(self.db.one("SELECT * FROM session WHERE sid=?", (sid,)), touch=False)
        row = self._work_row(live["emp_id"], self.now(), create=False) if live else None
        if not row:
            return none
        n = self.db.x("INSERT OR IGNORE INTO work_alert(emp_id,day,stage,at) VALUES(?,?,?,?)", (row["emp_id"], row["day"], kind, int(self.now())))
        return {"alert": 1 if n else 0, "owed": 1, "m": max(1, -(-left // 60))}

    # ---------------------------------------------------------------- daily messages: weather, festival, two messages per person
    def _branch_points(self) -> Dict[str, Any]:
        try:
            with open(self.s.path(self.s.branch_locations_path), encoding="utf-8") as f:
                return json.load(f)
        except (OSError, ValueError):
            return {}

    def _branch_of(self, emp_id: str, table: Optional[Dict[str, str]] = None) -> str:
        from . import hr_lookup
        b = (table if table is not None else hr_lookup.branches(self.s.path(self.s.hr_db_path)) if self.s.hr_db_path else {}).get(emp_id, "")
        return b or self._branch_points().get("_default_branch", "")

    def _weather_cond(self, branch: str, day: str) -> str:
        r = self.db.one("SELECT cond FROM weather WHERE branch=? AND day=?", (branch, day)) if branch else None
        return r["cond"] if r else ""

    def refresh_weather(self, day: str) -> int:
        """Fetch the day's weather once per branch that has a known location. Returns how many branches were read. Nothing happens when
        the provider is 'off'; a failed call just leaves that branch without weather."""
        from . import weather
        fetch = weather.PROVIDERS.get(self.s.daily_weather_provider)
        if not fetch:
            return 0
        n = 0
        for branch, ll in (self._branch_points().get("locations") or {}).items():
            if self.db.one("SELECT 1 FROM weather WHERE branch=? AND day=?", (branch, day)):
                continue
            got = fetch(float(ll[0]), float(ll[1]), day)
            if got:
                self.db.x("INSERT OR REPLACE INTO weather(branch,day,cond,tmax,fetched) VALUES(?,?,?,?,?)", (branch, day, got["cond"], got.get("tmax"), int(self.now())))
                n += 1
        return n

    # ---------------------------------------------------------------- occasions: festivals, remembrance, birthdays, anniversaries
    def _memo(self, name: str, ttl: int, make):
        box = self.__dict__.setdefault("_memos", {})
        got = box.get(name)
        t = self.now()
        if got and t - got[0] < ttl:
            return got[1]
        val = make()
        box[name] = (t, val)
        return val

    def _people(self) -> Dict[str, Dict[str, Any]]:
        """HR's people as the cards need them: name, status, birth DAY AND MONTH only (never the year), joining date. Read-only, kept 10 minutes."""
        def make():
            from . import hr_lookup, occasions as oc
            raw = hr_lookup.people(self.s.path(self.s.hr_db_path)) if self.s.hr_db_path else {}
            return {e: {"name": brand_name(r["name"]), "status": r["status"], "md": oc.parse_md(r["dob"]), "doj": oc.parse_date(r["doj"])} for e, r in raw.items()}
        return self._memo("people", 600, make)

    def _prefs(self) -> Dict[str, Any]:
        return {r["emp_id"]: r for r in self.db.q("SELECT * FROM person_pref")}

    def _logged(self) -> set:
        return {(r["emp_id"], r["occ"], r["year"]) for r in self.db.q("SELECT emp_id, occ, year FROM wish_log")}

    def _tables(self, branches=None) -> Dict[str, Any]:
        return {"people": self._people(), "prefs": self._prefs(), "logged": self._logged(), "branches": branches, "all_seen": False, "quiet": self._quiet()}

    def _quiet(self) -> set:
        """People who switched festival cards off for themselves."""
        return {r["emp_id"] for r in self.db.q("SELECT emp_id FROM person_quiet")}

    def _kits(self) -> Dict[str, Any]:
        from . import occasion_kits as ok
        if not self.s.occasion_kits_enabled:
            return {"kits": {}, "featured": {}, "icons": {}, "problems": []}
        return ok.load(os.path.dirname(self.s.path(self.s.festival_calendar_path)))

    def _rank(self, key: str, year: int) -> Dict[str, int]:
        """Everyone who is wished, in a fixed but scattered order for that occasion and year: the position hands out the wording combinations in turn."""
        import zlib

        def make():
            ids = [e for e, r in self._people().items() if r["status"] in self.s.wish_statuses]
            ids.sort(key=lambda e: zlib.crc32(("%s|%d|%s" % (key, year, e)).encode("utf-8")))
            return {e: i for i, e in enumerate(ids)}
        return self._memo("rank:%s:%d" % (key, year), 600, make)

    @staticmethod
    def _date(day: str) -> datetime.date:
        return datetime.date.fromisoformat(day)

    def _day_ctx(self, day: str) -> Dict[str, Any]:
        """What is the same for everybody on that India date: the festival wish (today's, or the coming holiday's when this is the last
        working day before it) and the one remembrance line. Kept 5 minutes; any trouble just means no extras."""
        def make():
            from . import hr_lookup, occasions as oc
            out: Dict[str, Any] = {"fest": None, "rem": "", "remk": ""}
            try:
                d = self._date(day)
                path = self.s.path(self.s.hr_db_path) if self.s.hr_db_path else ""
                cal = oc.load_calendar(self.s.path(self.s.festival_calendar_path))
                hol = hr_lookup.holiday_days(path, day, (d + datetime.timedelta(days=6)).isoformat()) if path else {}
                from . import daily_messages as dm

                def pack(rows, when):
                    seen, names, kinds = set(), [], []
                    for nme, kd in rows:
                        key = dm.occasion_key(nme) or nme.lower()
                        if key not in seen:
                            seen.add(key)
                            names.append(nme)
                            kinds.append(kd)
                    if not names:
                        return None
                    names = names[:2]
                    return {"names": " and ".join(names), "list": list(names), "key": dm.occasion_key(names[0]), "when": when,
                            "solemn": all(oc.is_solemn(n, k) for n, k in zip(names, kinds[:2]))}
                if self.s.festivals_enabled:
                    rows = [(n, "festival") for n in hol.get(day, [])]
                    rows += [(e["n"], e["k"]) for e in cal.get(day, []) if e["k"] in ("festival", "solemn")]
                    rows += [(n, "festival") for n in oc.fixed_wish(d.month, d.day)]
                    out["fest"] = pack(rows, "today")
                    if not out["fest"]:
                        for k in range(1, 6):
                            nd = d + datetime.timedelta(days=k)
                            iso = nd.isoformat()
                            up = [(n, "festival") for n in hol.get(iso, [])]
                            if self.s.festival_weekend_lookahead and nd.weekday() in self.s.festival_weekend_days:       # a festival on a Saturday or Sunday is seen by nobody that day
                                up += [(e["n"], e["k"]) for e in cal.get(iso, []) if e["k"] in ("festival", "solemn")]
                                up += [(n, "festival") for n in oc.fixed_wish(nd.month, nd.day)]
                            if up:
                                out["fest"] = pack(up, "tomorrow" if k == 1 else "on " + nd.strftime("%A"))
                                break
                            if nd.weekday() not in self.s.festival_weekend_days:
                                break
                if self.s.remembrance_enabled:
                    extra = [e for e in cal.get(day, []) if e["k"] == "remember"]
                    r = oc.remember_for(d.month, d.day, d.year, extra)
                    if r and not (out["fest"] and out["fest"]["when"] == "today" and r[0] and r[0] in out["fest"]["names"].lower()):
                        out["rem"] = (r[1] + ": " + r[2]) if r[2] else r[1]
                        out["remk"] = r[0]
            except Exception:
                log.exception("festival lookup failed for %s", day)
                out = {"fest": None, "rem": "", "remk": ""}
            return out
        return self._memo("day:" + day, 300, make)

    def _recent(self, md, d: datetime.date) -> Optional[datetime.date]:
        """The latest date on or before d (within the belated window) on which that day and month fell, else None."""
        from . import occasions as oc
        for y in (d.year, d.year - 1):
            b = oc.on_date(md, y)
            if b and 0 <= (d - b).days <= self.s.wish_belated_days:
                return b
        return None

    def _person_wishes(self, emp_id: str, d: datetime.date, tb: Dict[str, Any]) -> Dict[str, Any]:
        """Birthday and work-anniversary wishes owed to this person on date d: today's, or a missed one (leave, weekend, not signed in)
        that has not been shown yet. People on notice, and people who asked to hide a wish, get none."""
        out: Dict[str, Any] = {}
        e = tb["people"].get(emp_id)
        if not self.s.wishes_enabled or not e or e["status"] not in self.s.wish_statuses:
            return out
        pref = tb["prefs"].get(emp_id)

        def due(b, occ):
            if b is None or (emp_id, occ, b.year) in tb["logged"]:
                return False
            return b == d or not tb.get("all_seen")
        if e["md"] and not (pref and pref["hide_bday"]):
            b = self._recent(e["md"], d)
            if due(b, "bday"):
                out["bday"] = {"belated": b != d, "year": b.year}
        if e["doj"] and not (pref and pref["hide_anniv"]):
            b = self._recent((e["doj"].month, e["doj"].day), d)
            if b and b.year > e["doj"].year and due(b, "anniv"):
                out["anniv"] = {"years": b.year - e["doj"].year, "belated": b != d, "year": b.year}
        return out

    def _celebrating(self, day: str, viewer: str, tb: Optional[Dict[str, Any]] = None) -> str:
        """The 'celebrating today' line others see: today's birthdays and anniversaries, and a missed one on the day the person is wished.
        Never shows age or leave. Not shown to the person it is about."""
        if not self.s.wishes_enabled:
            return ""
        tb = tb or self._tables()
        d = self._date(day)
        shown = {(r["emp_id"], r["occ"]) for r in self.db.q("SELECT emp_id, occ FROM wish_log WHERE day=?", (day,))}
        bits = []
        for emp, e in sorted(tb["people"].items(), key=lambda kv: kv[1]["name"]):
            if emp == viewer or e["status"] not in self.s.wish_statuses:
                continue
            pref = tb["prefs"].get(emp)
            if e["md"] and not (pref and pref["hide_bday"]):
                b = self._recent(e["md"], d)
                if b and (b == d or (emp, "bday") in shown):
                    bits.append("%s, %sbirthday" % (e["name"], "" if b == d else "belated "))
            if e["doj"] and not (pref and pref["hide_anniv"]):
                b = self._recent((e["doj"].month, e["doj"].day), d)
                if b and b.year > e["doj"].year and (b == d or (emp, "anniv") in shown):
                    y = b.year - e["doj"].year
                    bits.append("%s, %s%s with us" % (e["name"], "belated " if b != d else "", "1 year" if y == 1 else "%d years" % y))
        if len(bits) > 4:
            bits = bits[:4] + ["and %d more" % (len(bits) - 4)]
        return " \u00B7 ".join(bits)

    def _finish_card(self, emp_id: str, card: Dict[str, Any], day: str, kind: str) -> Dict[str, Any]:
        """At the moment a card is handed out: drop a wish that was already shown (the welcome took it, so the reminder must not repeat it),
        note the wishes that are being shown now, and add the 'celebrating today' line."""
        tb = self._tables()
        if any((emp_id, w["k"], w["y"]) in tb["logged"] for w in card.get("wish", [])):
            card = self._build(emp_id, day, kind, tb)
        for w in card.get("wish", []):
            self.db.x("INSERT OR IGNORE INTO wish_log(emp_id,occ,year,day) VALUES(?,?,?,?)", (emp_id, w["k"], w["y"], day))
        cel = self._celebrating(day, emp_id, tb)
        card = dict(card)
        if cel:
            card["cel"] = cel
        card.pop("wish", None)
        return self._switches(card, kind)

    def _build(self, emp_id: str, day: str, kind: str, tb: Dict[str, Any], why: Optional[List[str]] = None, history: bool = True) -> Dict[str, Any]:
        """Make (not store) the card text for that person and date."""
        from . import daily_messages as dm
        dm.load_extra(os.path.dirname(self.s.path(self.s.branch_locations_path)))
        d = self._date(day)
        n = (d - datetime.date(1970, 1, 1)).days
        avoid = set()
        if history:
            first = (d - datetime.timedelta(days=30)).isoformat()
            avoid = {dm.signature(json.loads(r["body"])) for r in self.db.q("SELECT body FROM day_msg WHERE emp_id=? AND kind=? AND day<? AND day>=? ORDER BY day DESC LIMIT 30", (emp_id, kind, day, first))}
        p = self.person(emp_id)
        pref = tb["prefs"].get(emp_id)
        name = (pref["nick"] if pref and pref["nick"] else "") or (p["name"] if p else "")
        ctx: Dict[str, Any] = {}
        rem, remk = "", ""
        try:
            dc = self._day_ctx(day)
            rem, remk = dc["rem"], dc.get("remk", "")
            if dc["fest"]:
                ctx["fest"] = dc["fest"]
                if why is not None:
                    f = dc["fest"]
                    why.append("Festival: %s (%s)." % (f["names"], "today" if f["when"] == "today" else f["when"]) + (" Solemn wording." if f["solemn"] else ""))
            ctx.update(self._person_wishes(emp_id, d, tb))
            if why is not None:
                if "bday" in ctx:
                    why.append("Birthday wish" + (" (belated: not yet shown)." if ctx["bday"]["belated"] else " today."))
                if "anniv" in ctx:
                    why.append("Work anniversary: %d year(s)%s." % (ctx["anniv"]["years"], " (belated)" if ctx["anniv"]["belated"] else ""))
                if rem:
                    why.append("On this day: " + rem)
        except Exception:
            log.exception("daily card context failed")
            ctx, rem, remk = {}, "", ""
        kit, also, quiet_off, cfg = None, "", False, {"kits": {}}
        try:
            cfg = self._kits()
            f0 = ctx.get("fest")
            if f0:
                from . import occasion_kits as ok
                kit, also = ok.pick(cfg, f0.get("list") or [f0["names"]])
                if emp_id in tb.get("quiet", ()) and not f0.get("solemn") and (kit is None or (kit["cat"] in ok.QUIETABLE and kit["tone"] != "quiet")):
                    ctx.pop("fest")                       # this person switched festival cards off: the ordinary card for them
                    kit, also, quiet_off = None, "", True
                    if why is not None:
                        why.append("This person switched festival cards off, so this is the ordinary card.")
        except Exception:
            log.exception("occasion kit lookup failed")
            kit, also = None, ""
        card = dm.compose(emp_id, name, n, (n + 3) % 7, kind, "morning", self._weather_cond(self._branch_of(emp_id, tb.get("branches")), day), "", avoid, ctx)
        wish = [{"k": k2, "y": ctx[k2]["year"]} for k2 in ("bday", "anniv") if k2 in ctx]
        if wish:
            card["wish"] = wish
        if rem:
            card["day"] = rem
        if kind == "start":
            try:
                card.update(self._look(ctx, day))
            except Exception:
                log.exception("card look failed")
        try:
            if "bday" not in ctx and "anniv" not in ctx and cfg["kits"]:
                self._wear_kit(card, cfg, kit, also, ctx.get("fest"), remk, emp_id, d, kind, tb, why)
        except Exception:                                  # the kit is an extra: the ordinary card is never lost because of it
            log.exception("occasion kit failed")
        if quiet_off and kind == "start":
            card["qm"] = 1
        return card

    def _wear_kit(self, card: Dict[str, Any], cfg: Dict[str, Any], kit: Optional[Dict[str, Any]], also: str, fest: Optional[Dict[str, Any]], remk: str,
                  emp_id: str, d: datetime.date, kind: str, tb: Dict[str, Any], why: Optional[List[str]]) -> None:
        """Dress the card in the occasion's own kit. On the day itself the wording is the kit's (different for each colleague) and the generic quote
        gives way to a short meaning of the day; on a look-ahead day only the symbol and colours change; on a remembrance day the person's card
        gets the field symbol and monogram."""
        from . import occasion_kits as ok
        today = bool(fest) and fest.get("when") == "today"
        rem_day = False
        if kit is None and not fest and remk:
            kit, rem_day = ok.for_remember(cfg, remk), True
        if kit is None:
            return
        branch = self._branch_of(emp_id, tb.get("branches"))
        full = (not kit["regional"]) or ok.featured(cfg, branch, kit["key"])
        tone = kit["tone"] if full else "gentle"
        if rem_day and tone == "celebrate":
            tone, full = "gentle", False                    # a day of remembrance never gets confetti
        if today or rem_day:
            card["quote"], card["by"] = "", ""
        if kind != "start":
            return
        card.pop("look", None)
        card.pop("fx", None)
        card.pop("rib", None)
        if today or rem_day:
            doj = (self._people().get(emp_id) or {}).get("doj")
            yrs = (d.year - doj.year - ((d.month, d.day) < (doj.month, doj.day))) if doj else 0
            m = ok.compose(kit, card.get("name", ""), self._rank(kit["key"], d.year).get(emp_id, 0), d.year, branch, max(yrs, 0))
            card["head"], card["l1"], card["l2"] = m["head"], m["l1"], m["l2"]
            card.update(ok.card_fields(cfg, kit, tone, full=full))
            if kit["mean"]:
                card["mean"], card["meanT"] = kit["mean"], kit["MT"]
                if rem_day:
                    card.pop("day", None)                   # the kit's own text says it; no second strip
            if also and today:
                card["also"] = also
            if today and kit["cat"] in ok.QUIETABLE and tone != "quiet":
                card["qo"] = 1
            if why is not None:
                why.append("Occasion kit: %s (%s tone%s). The wording is one of %d combinations, handed out by the person's place in the order for this occasion." %
                           (kit["name"], tone, ", shown in its gentle form for this branch" if not full else "", len(kit["W"]) * len(kit["D"]) * len(kit["H"]) * 4) +
                           (" The generic quote is replaced by a short meaning of the day." if kit["mean"] else " The generic quote is not shown."))
        elif full or not kit["regional"]:
            card.update(ok.card_fields(cfg, kit, "quiet" if kit["tone"] == "quiet" else "gentle", full=False, art=False))
            if why is not None:
                why.append("Look-ahead card in the colours of %s." % kit["name"])

    def _look(self, ctx: Dict[str, Any], day: str) -> Dict[str, Any]:
        """The art and the celebration for a welcome card: look (icon and colours), fx (which celebration), rib (milestone ribbon).
        Solemn days and ordinary days get none of these."""
        from . import occasions as oc
        f = ctx.get("fest")
        if f and f.get("solemn"):
            return {}
        bd, an = ctx.get("bday"), ctx.get("anniv")
        if bd:
            return {"look": "birthday", "fx": "party"}
        if an:
            y = an["years"]
            if y in (5, 10, 15) and not an.get("belated"):
                return {"look": "gold", "fx": "gold", "rib": "%d YEARS" % y}
            return {"look": "anniversary", "fx": "party"}
        if f:
            path = self.s.path(self.s.festival_calendar_path)
            entry = {e["n"].lower(): e["s"] for e in oc.load_calendar(path).get(day, []) if e.get("s")}
            fx, look = oc.style_for(f["names"], oc.calendar_styles(path), entry)
            return {"look": look, "fx": fx} if f.get("when") == "today" else ({"look": look} if look else {})
        return {}

    # ---- Director's switches for the celebration (stored; config.yaml supplies the starting values)
    def card_settings(self) -> Dict[str, Any]:
        def get(k, d):
            r = self.db.one("SELECT v FROM card_setting WHERE k=?", (k,))
            return r["v"] if r else d
        lvl = get("level", self.s.celebration_sound_level)
        return {"fx": get("fx", "on" if self.s.celebration_enabled else "off") == "on",
                "sound": get("sound", "on" if self.s.celebration_sound_enabled else "off") == "on",
                "level": lvl if lvl in SOUND_LEVELS else "normal",
                "alert": get("alert", "on" if self.s.reminder_alerts_enabled else "off") == "on"}

    def set_card_setting(self, who: str, key: str, value: str) -> Tuple[bool, str]:
        if key in ("fx", "sound", "alert") and value in ("on", "off") or key == "level" and value in SOUND_LEVELS:
            self.db.x("INSERT INTO card_setting(k,v) VALUES(?,?) ON CONFLICT(k) DO UPDATE SET v=excluded.v", (key, value))
            self.db.audit(who, "cards.setting", key, value, "")
            return True, ""
        return False, "Unknown setting."

    def _switches(self, card: Dict[str, Any], kind: str) -> Dict[str, Any]:
        """Apply the Director's switches: no fx on a reminder or when effects are off; the sound level only when sound is on."""
        card = dict(card)
        cs = self.card_settings()
        if card.get("fx") and (kind != "start" or not cs["fx"]):
            card.pop("fx", None)
        if card.get("fx") and cs["sound"]:
            card["snd"] = round(SOUND_LEVELS[cs["level"]] * (0.75 if card.get("tone") == "gentle" else 1), 3)
        if kind != "start":
            card.pop("rib", None)
            card.pop("look", None)
        return card

    def message_for(self, emp_id: str, day: str, kind: str, branches: Optional[Dict[str, str]] = None, tb: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """The person's welcome ('start') or reminder ('end') for that India date: made once (by the nightly job, or on first need) and kept,
        so it is the same in every portal. Avoids anything they had in the last 30 days."""
        r = self.db.one("SELECT body FROM day_msg WHERE emp_id=? AND day=? AND kind=?", (emp_id, day, kind))
        if r:
            return brand_card(json.loads(r["body"]))
        card = brand_card(self._build(emp_id, day, kind, tb or self._tables(branches)))
        self.db.x("INSERT OR IGNORE INTO day_msg(emp_id,day,kind,body) VALUES(?,?,?,?)", (emp_id, day, kind, json.dumps(card)))
        return card

    def preview(self, emp_id: str, day: str, kind: str, seen: bool = False) -> Optional[Dict[str, Any]]:
        """For the Director: the card this person would get on that date, without storing or logging anything. seen=True behaves as if an
        earlier missed wish had already been shown."""
        if not self.person(emp_id):
            return None
        try:
            self._date(day)
        except ValueError:
            return None
        tb = self._tables()
        tb["all_seen"] = bool(seen)
        tb["logged"] = set() if not seen else tb["logged"]
        why: List[str] = []
        card = self._build(emp_id, day, "start" if kind != "end" else "end", tb, why, history=False)
        cel = self._celebrating(day, emp_id, tb)
        if cel:
            card["cel"] = cel
            why.append("Colleagues celebrating are listed in the strip.")
        from .daily_messages import greeting
        card["hi"] = greeting(card)
        card.pop("wish", None)
        card = self._switches(card, "start" if kind != "end" else "end")
        if card.get("fx"):
            why.append("Celebration: %s%s." % (card["fx"] if isinstance(card["fx"], str) else "the occasion's own pieces", ", with sound" if card.get("snd") else ", silent (sound is off)"))
        return {"card": brand_card(card), "why": why or ["A normal day: the usual positive message and quote, nothing extra."]}

    def calendar_health(self) -> Dict[str, Any]:
        """Is next year's festival list ready? Used by the Director's page and recorded by the nightly job."""
        from . import hr_lookup, occasions as oc
        today = self._date(self._day_key(self.now()))
        cal = oc.load_calendar(self.s.path(self.s.festival_calendar_path))
        years = oc.calendar_years(cal)
        path = self.s.path(self.s.hr_db_path) if self.s.hr_db_path else ""
        hol = {y: len(hr_lookup.holiday_days(path, "%d-01-01" % y, "%d-12-31" % y)) for y in (today.year, today.year + 1)} if path else {}
        warn = []
        if not years.get(today.year):
            warn.append("The festival calendar has no entries for %d." % today.year)
        if today.month >= 11:
            if not years.get(today.year + 1):
                warn.append("The festival calendar for %d is not ready." % (today.year + 1))
            if path and not hol.get(today.year + 1):
                warn.append("HRIntel's holiday list for %d is empty." % (today.year + 1))
        for iso, rows in sorted(cal.items()):
            for e in rows:
                if e.get("s") and not oc.fx_name(e["s"]):
                    warn.append("%s (%s) has the style \"%s\", which is not one of: %s." % (e["n"], iso, e["s"], ", ".join(oc.FX_PROFILES)))
        for nm, st in oc.calendar_styles(self.s.path(self.s.festival_calendar_path)).items():
            if not oc.fx_name(st):
                warn.append("The style \"%s\" for %s is not one of: %s." % (st, nm, ", ".join(oc.FX_PROFILES)))
        tent = ["%s on %s" % (e["n"], iso) for iso, rows in sorted(cal.items()) for e in rows if e.get("t") and iso >= today.isoformat()][:6]
        from . import occasion_kits as ok
        kh = ok.health(self._kits()) if self.s.occasion_kits_enabled else {"count": 0, "problems": [], "shared": []}
        if self.s.occasion_kits_enabled and not kh["count"]:
            warn.append("No occasion kits are loaded (config/occasion_kits.json), so festival cards use the shared look.")
        warn += ["Occasion kit problem: " + p for p in kh["problems"]]
        warn += ["These occasions share one symbol: " + ", ".join(names) + "." for names in kh["shared"]]
        return {"kits": kh["count"], "tentative": tent, "calendar_years": {str(k): v for k, v in sorted(years.items())}, "holidays": {str(k): v for k, v in hol.items()}, "warnings": warn}

    def data_gaps(self) -> List[Dict[str, Any]]:
        """People the cards cannot fully serve because the Employee Master is missing something (names only; no dates are shown)."""
        from . import hr_lookup
        raw = hr_lookup.people(self.s.path(self.s.hr_db_path)) if self.s.hr_db_path else {}
        br = hr_lookup.branches(self.s.path(self.s.hr_db_path)) if self.s.hr_db_path else {}
        out = []
        for emp, r in sorted(raw.items()):
            if r["status"] not in self.s.wish_statuses:
                continue
            miss = [k for k, v in (("date of birth", r["dob"]), ("joining date", r["doj"]), ("branch", br.get(emp, ""))) if not v]
            if miss:
                out.append({"emp_id": emp, "name": r["name"], "missing": miss})
        return out

    def set_quiet(self, who: str, emp_id: str, on: bool) -> Tuple[bool, str]:
        """Festival cards off (or on again) for one person. Remembrance and solemn days are not affected. Nothing else is stored about the person."""
        if not self.person(emp_id):
            return False, "Unknown person."
        if on:
            self.db.x("INSERT OR IGNORE INTO person_quiet(emp_id) VALUES(?)", (emp_id,))
        else:
            self.db.x("DELETE FROM person_quiet WHERE emp_id=?", (emp_id,))
        self.db.x("DELETE FROM day_msg WHERE emp_id=? AND day>=?", (emp_id, self._day_key(self.now())))
        self.db.audit(who, "cards.quiet", emp_id, "festival cards off" if on else "festival cards on", "")
        return True, ""

    def quiet_for_session(self, app: str, secret: str, sid: str, on: bool) -> Optional[Dict[str, Any]]:
        """The person's own switch on the card: an application asks on behalf of a live session."""
        if not self.client_ok(app, secret):
            return None
        live = self._live(self.db.one("SELECT * FROM session WHERE sid=?", (sid,)), touch=False)
        if not live:
            return {"ok": False}
        ok, _ = self.set_quiet(live["emp_id"], live["emp_id"], bool(on))
        return {"ok": ok}

    def theme_for_session(self, app: str, secret: str, sid: str, op: str, value: str = "") -> Optional[Dict[str, Any]]:
        """29-Dec-2026: the person's own appearance (Classic / Soft / Vibrant / Dark / System). An application asks on behalf of
        a live session; the employee ID always comes from that session, never from the request. No row = Classic Light."""
        if not self.client_ok(app, secret):
            return None
        live = self._live(self.db.one("SELECT * FROM session WHERE sid=?", (sid,)), touch=False)
        if not live:
            return {"ok": False, "theme": ""}
        emp = live["emp_id"]
        if op == "set":
            value = (value or "").strip().lower()
            if value and value not in THEMES:
                return {"ok": False, "theme": ""}
            if value and value != "classic":
                self.db.x("INSERT OR REPLACE INTO person_theme(emp_id,theme,updated) VALUES(?,?,?)", (emp, value, int(self.now())))
            else:
                self.db.x("DELETE FROM person_theme WHERE emp_id=?", (emp,))
                value = ""
            return {"ok": True, "theme": value}
        row = self.db.one("SELECT theme FROM person_theme WHERE emp_id=?", (emp,))
        return {"ok": True, "theme": row["theme"] if row else ""}

    def prefs_list(self) -> List[Dict[str, Any]]:
        prefs = self._prefs()
        quiet = self._quiet()
        people = self._people()
        return [{"emp_id": e, "name": r["name"], "status": r["status"], "hide_bday": bool(prefs[e]["hide_bday"]) if e in prefs else False,
                 "hide_anniv": bool(prefs[e]["hide_anniv"]) if e in prefs else False, "nick": prefs[e]["nick"] if e in prefs else "", "quiet": e in quiet}
                for e, r in sorted(people.items(), key=lambda kv: kv[1]["name"]) if r["status"] in self.s.wish_statuses]

    def set_pref(self, who: str, emp_id: str, hide_bday: bool, hide_anniv: bool, nick: str, quiet: Optional[bool] = None) -> Tuple[bool, str]:
        if not self.person(emp_id):
            return False, "Unknown person."
        nick = (nick or "").strip()
        if len(nick) > 30 or (nick and not re.match(r"^[^\W\d_][\w .'-]*$", nick)):
            return False, "The preferred name can have letters, spaces, hyphens and apostrophes, up to 30 characters."
        self.db.x("INSERT INTO person_pref(emp_id,hide_bday,hide_anniv,nick) VALUES(?,?,?,?) ON CONFLICT(emp_id) DO UPDATE SET hide_bday=excluded.hide_bday, hide_anniv=excluded.hide_anniv, nick=excluded.nick",
                  (emp_id, int(hide_bday), int(hide_anniv), nick))
        self.db.x("DELETE FROM day_msg WHERE emp_id=? AND day>=?", (emp_id, self._day_key(self.now())))
        self.db.audit(who, "cards.pref", emp_id, "birthday hidden" if hide_bday else "birthday shown", "")
        if quiet is not None:
            return self.set_quiet(who, emp_id, bool(quiet))
        return True, ""

    def pregenerate(self, day: Optional[str] = None) -> Dict[str, int]:
        """The nightly job: the day's weather per branch, then both messages for everyone who can sign in. Safe to run again."""
        from . import hr_lookup
        day = day or self._day_key(self.now())
        got = self.refresh_weather(day)
        table = hr_lookup.branches(self.s.path(self.s.hr_db_path)) if self.s.hr_db_path else {}
        self.__dict__.pop("_memos", None)                  # read HR's data fresh for the night's run
        tb = self._tables(table)
        made = 0
        for p in self.db.q("SELECT emp_id FROM person WHERE suspended=0"):
            if self.person(p["emp_id"])["hr_status"] not in self.s.login_statuses:
                continue
            for kind in ("start", "end"):
                self.message_for(p["emp_id"], day, kind, table, tb)
                made += 1
        cutoff = time.strftime("%Y-%m-%d", time.gmtime(self.now() + self.s.workday_utc_offset_minutes * 60 - 90 * 86400))
        self.db.x("DELETE FROM day_msg WHERE day<?", (cutoff,))
        self.db.x("DELETE FROM weather WHERE day<?", (cutoff,))
        self.db.x("DELETE FROM wish_log WHERE year<?", (self._date(day).year - 2,))
        warn = self.calendar_health()["warnings"]
        if warn:
            self.db.audit("system", "cards.calendar_warning", "", "; ".join(warn), "")
        self.db.x("INSERT OR REPLACE INTO job_run(name,day,finished,detail) VALUES('daily',?,?,?)",
                  (day, int(self.now()), f"weather {got}, messages {made}" + (", warning: " + "; ".join(warn) if warn else "")))
        return {"weather": got, "messages": made}

    def nightly_due(self) -> bool:
        t = self.now()
        hour = int(((t + self.s.workday_utc_offset_minutes * 60) % 86400) // 3600)
        r = self.db.one("SELECT day FROM job_run WHERE name='daily'")
        return hour >= self.s.daily_job_hour and (not r or r["day"] != self._day_key(t))

    def new_session(self, emp_id: str, ip: str = "", ua: str = "") -> Tuple[str, str]:
        tok, sid, t = secrets.token_urlsafe(32), "s_" + secrets.token_hex(8), int(self.now())
        self.db.x("INSERT INTO session(sid,token_hash,emp_id,created,last_seen,expires,ip,ua) VALUES(?,?,?,?,?,?,?,?)",
                  (sid, sha(tok), emp_id, t, t, t + self.s.session_hours * 3600, ip, ua[:200]))
        self.db.audit(emp_id, "login.ok", emp_id, sid, ip)
        self.note_login(emp_id)
        return tok, sid

    def session(self, token: str, touch: bool = True):
        """The live session row for a browser cookie, or None (expired, idle, revoked, person no longer allowed)."""
        if not token:
            return None
        r = self.db.one("SELECT * FROM session WHERE token_hash=?", (sha(token),))
        return self._live(r, touch)

    def _live(self, r, touch: bool):
        if r is None or r["revoked_at"]:
            return None
        t = int(self.now())
        if r["expires"] < t or t - r["last_seen"] > self.s.idle_minutes * 60:
            self.db.x("UPDATE session SET revoked_at=?, revoked_why=? WHERE sid=? AND revoked_at=0", (t, "expired", r["sid"]))
            return None
        p = self.person(r["emp_id"])
        if not p or p["suspended"] or p["hr_status"] not in self.s.login_statuses or p["valid_from"] > r["created"]:
            self.db.x("UPDATE session SET revoked_at=?, revoked_why=? WHERE sid=? AND revoked_at=0", (t, "person not allowed", r["sid"]))
            return None
        if touch:
            self.db.x("UPDATE session SET last_seen=? WHERE sid=?", (t, r["sid"]))
        return r

    # ------------------------------------------------------- code + identity
    def authorize(self, token: str, app: str, state: str) -> Tuple[str, str]:
        """('code', code) | ('login', '') no central session | ('noaccess', '') signed in but not allowed this application
        | ('unknown', '')."""
        if app not in self.s.apps or not self.s.apps[app].enabled:
            return "unknown", ""
        sess = self.session(token)
        if not sess:
            return "login", ""
        if app not in self.apps_for(sess["emp_id"]):
            self.db.audit(sess["emp_id"], "access.denied", sess["emp_id"], app)
            return "noaccess", ""
        code = secrets.token_urlsafe(24)
        self.db.x("INSERT INTO authcode(code_hash,sid,app,state,exp) VALUES(?,?,?,?,?)",
                  (sha(code), sess["sid"], app, state[:200], int(self.now()) + self.s.code_seconds))
        return "code", code

    def client_ok(self, app: str, secret: str) -> bool:
        try:
            with open(self.s.path(self.s.clients_path), "r", encoding="utf-8") as f:
                want = json.load(f).get(app, "")
        except Exception:
            return False
        return bool(want) and hmac.compare_digest(want, sha(secret or ""))

    def exchange(self, app: str, secret: str, code: str, state: str) -> Optional[str]:
        """The signed identity for an application that presents a valid one-time code (server to server)."""
        if not self.client_ok(app, secret):
            return None
        r = self.db.one("SELECT * FROM authcode WHERE code_hash=?", (sha(code or ""),))
        if r is None or r["used"] or r["app"] != app or r["exp"] < int(self.now()) or not hmac.compare_digest(r["state"], (state or "")[:200]):
            return None
        if self.db.x("UPDATE authcode SET used=1 WHERE code_hash=? AND used=0", (r["code_hash"],)) != 1:
            return None
        sess = self.db.one("SELECT * FROM session WHERE sid=?", (r["sid"],))
        sess = self._live(sess, touch=True)
        if not sess or app not in self.apps_for(sess["emp_id"]):
            return None
        p = self.person(sess["emp_id"])
        t = int(self.now())
        claims = {"iss": "intellibi-identity", "aud": app, "typ": "identity", "sub": p["emp_id"], "name": p["name"], "email": p["email"],
                  "sid": sess["sid"], "apps": self.app_list(p["emp_id"]), "default": self.default_app(p["emp_id"]),
                  "iat": t, "exp": min(sess["expires"], t + self.s.session_hours * 3600)}
        self.db.audit(p["emp_id"], "app.open", p["emp_id"], app)
        return crypto.sign(self.key, claims)

    def check(self, app: str, secret: str, sid: str) -> Optional[Dict[str, Any]]:
        """Application heartbeat: is this central session still good, and which applications does the person hold now?
        Also counts as activity for the idle timeout."""
        if not self.client_ok(app, secret):
            return None
        r = self.db.one("SELECT * FROM session WHERE sid=?", (sid,))
        live = self._live(r, touch=True)
        if not live:
            return {"state": "ended"}
        apps = self.apps_for(live["emp_id"])
        return {"state": "ok" if app in apps else "no-access", "apps": self.app_list(live["emp_id"])}

    def revocations(self, app: str, secret: str, since: int) -> Optional[Dict[str, Any]]:
        if not self.client_ok(app, secret):
            return None
        rows = self.db.q("SELECT id,ts,sid,emp_id FROM revocation WHERE id>? ORDER BY id LIMIT 500", (since,))
        return {"items": [dict(r) for r in rows], "last": rows[-1]["id"] if rows else since}

    # ---------------------------------------------------------------- chat (29-Dec-2026)
    def chat_eligible(self, p) -> bool:
        """Phase 1: everyone who can sign in to IntelliBI (Active, Probation, Notice Period), except the listed test accounts."""
        return bool(p) and self.can_sign_in(p) and p["emp_id"] not in self.s.chat_exclude and self.chat_allowed(p["emp_id"])

    def chat_allowed(self, emp_id: str) -> bool:
        """Phase 2: the Director's per-person chat switch. No row = allowed (chat follows who can sign in); a row with 0 = this person is off chat."""
        r = self.db.one("SELECT allowed FROM chat_access WHERE emp_id=?", (emp_id,))
        return True if r is None else bool(r["allowed"])

    def set_chat_access(self, actor: str, emp_id: str, allowed: bool, ip: str = "") -> Tuple[bool, str]:
        if not self.person(emp_id):
            return False, "Unknown person."
        self.db.x("INSERT INTO chat_access(emp_id,allowed,updated_by,updated_at) VALUES(?,?,?,?) "
                  "ON CONFLICT(emp_id) DO UPDATE SET allowed=excluded.allowed, updated_by=excluded.updated_by, updated_at=excluded.updated_at",
                  (emp_id, 1 if allowed else 0, actor, int(self.now())))
        self.db.audit(actor, "chat.allowed" if allowed else "chat.blocked", emp_id, "", ip)
        return True, ""

    def chat_ticket(self, app: str, secret: str, sid: str) -> Optional[Dict[str, Any]]:
        """A 90-second signed ticket that lets the signed-in person open ONE connection to the chat service. Only for an application listed in
        `chat_apps`, for a live central session, and only while the person is allowed on chat. Nothing is stored; the chat service verifies it
        with this service's public key."""
        if not self.client_ok(app, secret) or app not in self.s.chat_apps:
            return None
        if not self.s.chat_enabled:
            return {"ok": False, "why": "off"}
        sess = self._live(self.db.one("SELECT * FROM session WHERE sid=?", (sid or "",)), touch=False)
        if not sess:
            return {"ok": False, "why": "signed-out"}
        p = self.person(sess["emp_id"])
        if app not in self.apps_for(sess["emp_id"]) or not self.chat_eligible(p):
            return {"ok": False, "why": "not-eligible"}
        t = int(self.now())
        claims = {"iss": "intellibi-identity", "aud": "chat", "typ": "chat-ticket", "sub": p["emp_id"], "name": p["name"], "sid": sess["sid"],
                  "iat": t, "exp": t + self.s.chat_ticket_seconds}
        return {"ok": True, "ticket": crypto.sign(self.key, claims), "expires": claims["exp"]}

    def chat_directory(self, app: str, secret: str) -> Optional[Dict[str, Any]]:
        """Who may use chat right now, for the chat service (its own client credential). Name, department, designation, branch, manager, status."""
        if app != self.s.chat_client or not self.client_ok(app, secret):
            return None
        if not self.s.chat_enabled:
            return {"ok": False, "why": "off", "people": []}
        from . import hr_lookup
        extra = hr_lookup.directory(self.s.path(self.s.hr_db_path)) if self.s.hr_db_path else {}
        out = []
        for p in self.db.q("SELECT * FROM person ORDER BY name"):
            if not self.chat_eligible(p):
                continue
            e = extra.get(p["emp_id"], {})
            out.append({"emp_id": p["emp_id"], "name": brand_name(p["name"]), "dept": e.get("dept", ""), "desig": e.get("desig", ""),
                        "branch": e.get("branch", ""), "mgr": e.get("mgr", ""), "status": p["hr_status"]})
        return {"ok": True, "people": out}

    def chat_away(self, app: str, secret: str) -> Optional[Dict[str, Any]]:
        """30-Dec-2026 (chat, out of office): who is on leave today with no punch-in yet, from HRIntel: only the employee ID and the last day of the leave."""
        if app != self.s.chat_client or not self.client_ok(app, secret):
            return None
        if not self.s.chat_enabled:
            return {"ok": False, "why": "off", "people": []}
        if not self.s.hr_db_path:
            return {"ok": False, "why": "no-hr", "people": []}
        from . import hr_lookup
        rows, as_of = hr_lookup.away(self.s.path(self.s.hr_db_path), time.strftime("%Y-%m-%d", time.localtime(self.now())))
        if rows is None:
            return {"ok": False, "why": "no-list", "people": []}
        ok = {p["emp_id"] for p in self.db.q("SELECT * FROM person") if self.chat_eligible(p)}
        return {"ok": True, "as_of": as_of, "people": [{"emp_id": e, "until": u} for e, u in rows if e in ok]}

    # ---------------------------------------------------------------- logout
    def _revoke(self, where: str, args: tuple, why: str, emp_id: str, sid: str = "") -> List[str]:
        t = int(self.now())
        sids = [r["sid"] for r in self.db.q(f"SELECT sid FROM session WHERE revoked_at=0 AND {where}", args)]
        for s in sids:
            self.db.x("UPDATE session SET revoked_at=?, revoked_why=? WHERE sid=?", (t, why, s))
            self.db.x("INSERT INTO revocation(ts,sid,emp_id,why) VALUES(?,?,?,?)", (t, s, emp_id, why))
        if not sids and emp_id and not sid:      # nothing live, still tell the applications (their own cookies may exist)
            self.db.x("INSERT INTO revocation(ts,sid,emp_id,why) VALUES(?,?,?,?)", (t, "", emp_id, why))
        return sids

    def logout(self, token: str, ip: str = "") -> Optional[Tuple[str, str]]:
        r = self.db.one("SELECT sid,emp_id FROM session WHERE token_hash=?", (sha(token or ""),)) if token else None
        if not r:
            return None
        self._revoke("sid=?", (r["sid"],), "logout", r["emp_id"], r["sid"])
        self.db.audit(r["emp_id"], "logout", r["emp_id"], r["sid"], ip)
        self.notify_apps(r["emp_id"], r["sid"])
        return r["emp_id"], r["sid"]

    def revoke_person(self, emp_id: str, why: str, actor: str) -> None:
        self._revoke("emp_id=?", (emp_id,), why, emp_id)
        self.db.audit(actor, "sessions.ended", emp_id, why)
        self.notify_apps(emp_id, "")

    def notify_apps(self, emp_id: str, sid: str) -> None:
        """Back-channel logout: a signed notice POSTed to every application (best effort; the revocation list the
        applications poll every minute is the backstop). Runs in a thread so logout is never slowed by an application."""
        def run():
            for key, a in self.s.apps.items():
                if not a.enabled:
                    continue
                tok = crypto.sign(self.key, {"iss": "intellibi-identity", "aud": key, "typ": "logout", "sub": emp_id, "sid": sid,
                                             "iat": int(self.now()), "exp": int(self.now()) + 300})
                res = {"app": key, "ok": False}
                try:
                    req = urllib.request.Request((a.internal_url or a.url) + a.backchannel, data=json.dumps({"token": tok}).encode(),
                                                 headers={"Content-Type": "application/json"}, method="POST")
                    with urllib.request.urlopen(req, timeout=3) as r:
                        res["ok"] = 200 <= r.status < 300
                except Exception as e:
                    res["error"] = type(e).__name__
                self.notify_log.append(res)
                del self.notify_log[:-50]
        if self.s.apps:
            threading.Thread(target=run, daemon=True).start()

    # ------------------------------------------------------------- passwords
    def issue_setup(self, actor: str, emp_id: str, ip: str = "", detail: str = "") -> Optional[str]:
        """A one-time setup / reset token (48 hours). It is shown once to the Director to hand over; nothing is e-mailed."""
        p = self.person(emp_id)
        if not p:
            return None
        tok = secrets.token_urlsafe(24)
        self.db.x("UPDATE person SET setup_hash=?, setup_exp=? WHERE emp_id=?", (sha(tok), int(self.now()) + self.s.setup_hours * 3600, emp_id))
        self.db.audit(actor, "password.setup_link", emp_id, detail, ip)
        return tok

    def setup_person(self, token: str):
        if not token:
            return None
        p = self.db.one("SELECT * FROM person WHERE setup_hash=? AND setup_exp>?", (sha(token), int(self.now())))
        return p

    def complete_setup(self, token: str, new: str, confirm: str, ip: str = "") -> Tuple[bool, str, str]:
        p = self.setup_person(token)
        if not p:
            return False, "", "This link has expired or was already used. Ask the Director for a new one."
        field, msg = password_problem(new, confirm, p["email"])
        if msg:
            return False, field, msg
        self.db.x("UPDATE person SET password_hash=?, valid_from=?, setup_hash='', setup_exp=0 WHERE emp_id=?",
                  (hash_password(new), int(self.now()), p["emp_id"]))
        self.db.audit(p["emp_id"], "password.set", p["emp_id"], "", ip)
        self.revoke_person(p["emp_id"], "password changed", p["emp_id"])
        return True, "", ""

    def change_password(self, emp_id: str, current: str, new: str, confirm: str, ip: str = "") -> Tuple[bool, str]:
        p = self.person(emp_id)
        if not p or not bcrypt.checkpw(current.encode()[:72], (p["password_hash"] or _DUMMY).encode()):
            return False, "The current password is not correct."
        _, msg = password_problem(new, confirm, p["email"])
        if msg:
            return False, msg
        self.db.x("UPDATE person SET password_hash=?, valid_from=? WHERE emp_id=?", (hash_password(new), int(self.now()) + 1, emp_id))
        self.db.audit(emp_id, "password.changed", emp_id, "", ip)
        return True, ""

    # ------------------------------------------------- an application asks for the Director who is signed in there (29-Dec-2026)
    # One password per person: HRIntel's Users page shows where each person stands and hands out the setup link, so nobody needs a
    # second password of HRIntel's own. The application proves itself with its client secret and names the IntelliBI session of the
    # person asking; THIS service decides whether that person may manage access (admin_roles). No password passes through the application.
    def _asking(self, app: str, secret: str, sid: str) -> Tuple[Optional[bool], str, str]:
        """(None, '', ''): not an application that may ask. (False, employee ID or '', why): the session has ended ('ended') or belongs to
        someone who may not manage access ('not-admin'). (True, employee ID, ''): go ahead."""
        if app not in self.s.setup_link_apps or not self.client_ok(app, secret):
            return None, "", ""
        live = self._live(self.db.one("SELECT * FROM session WHERE sid=?", (sid,)), touch=False)
        if not live:
            return False, "", "ended"
        if not self.is_admin(live["emp_id"]):
            return False, live["emp_id"], "not-admin"
        return True, live["emp_id"], ""

    def signin_state(self, p, t: int) -> str:
        """Where a person stands with the IntelliBI sign-in: suspended, blocked (HR status is not a login status), set (has a password),
        link (no password yet, a setup link is waiting), none (no password, no link)."""
        if p["suspended"]:
            return "suspended"
        if p["hr_status"] not in self.s.login_statuses:
            return "blocked"
        if p["password_hash"]:
            return "set"
        return "link" if p["setup_hash"] and p["setup_exp"] > t else "none"

    def people_status_for(self, app: str, secret: str, sid: str) -> Optional[Dict[str, Any]]:
        """For the application's Users page: every person's sign-in state, sign-in e-mail and applications. Never a password or a link."""
        ok, _who, why = self._asking(app, secret, sid)
        if ok is None:
            return None
        if not ok:
            return {"ok": False, "why": why}
        t = int(self.now())
        people = {}
        for p in self.db.q("SELECT * FROM person ORDER BY emp_id"):
            waiting = bool(p["setup_hash"]) and p["setup_exp"] > t
            people[p["emp_id"]] = {"email": p["email"], "state": self.signin_state(p, t), "link_until": int(p["setup_exp"]) if waiting else 0,
                                   "apps": self.apps_for(p["emp_id"]), "admin": self.is_admin(p["emp_id"])}
        return {"ok": True, "people": people, "url": self.s.public_url.rstrip("/")}

    def setup_link_for(self, app: str, secret: str, sid: str, emp_id: str, reset: bool = False, ip: str = "") -> Optional[Dict[str, Any]]:
        """The same as the Director's "Send setup link" / "Reset password" on /admin, asked from the application. A person who already has
        a password gets no link unless `reset`. The link of someone who manages access is never made this way (only on /admin itself
        or with tools/setup_link.py), so an application can never be used to take over the Director's own sign-in."""
        ok, who, why = self._asking(app, secret, sid)
        if ok is None:
            return None
        emp_id = (emp_id or "").strip()
        if not ok:
            if why == "not-admin":
                self.db.audit(who, "password.setup_link.refused", emp_id, f"from {app}", ip)
            return {"ok": False, "why": why}
        if not self.person(emp_id):                       # added to the Employee Master a moment ago: read it now
            try:
                self.sync_master(who)
            except Exception:
                pass
        p = self.person(emp_id)
        if not p:
            return {"ok": False, "why": "unknown"}
        if self.is_admin(emp_id):
            return {"ok": False, "why": "admin"}
        if p["suspended"]:
            return {"ok": False, "why": "suspended"}
        if p["hr_status"] not in self.s.login_statuses:
            return {"ok": False, "why": "status", "hr_status": p["hr_status"]}
        out = {"ok": True, "name": p["name"], "email": p["email"], "apps": self.apps_for(emp_id)}
        if p["password_hash"] and not reset:
            return dict(out, token="", state="set")
        name = self.s.apps[app].name if app in self.s.apps else app
        tok = self.issue_setup(who, emp_id, ip, f"from {name}")
        if reset:
            self.revoke_person(emp_id, "password reset by the Director", who)
        return dict(out, token=tok, url=f"{self.s.public_url.rstrip('/')}/setup?token={tok}", until=int(self.now()) + self.s.setup_hours * 3600, state="link")

    # ---------------------------------------------------------------- admin
    def is_admin(self, emp_id: str) -> bool:
        return emp_id in self.s.admin_roles

    def matrix(self) -> List[Dict[str, Any]]:
        out = []
        for p in self.db.q("SELECT * FROM person ORDER BY emp_id"):
            apps = set(self.apps_for(p["emp_id"]))
            raw = {r["app"]: bool(r["enabled"]) for r in self.db.q("SELECT app,enabled FROM app_access WHERE emp_id=?", (p["emp_id"],))}
            out.append({"emp_id": p["emp_id"], "name": p["name"], "hr_status": p["hr_status"], "suspended": bool(p["suspended"]),
                        "access": {a: raw.get(a, False) for a in APP_ORDER}, "live_apps": sorted(apps, key=APP_ORDER.index),
                        "default_app": self.default_app(p["emp_id"]), "has_password": bool(p["password_hash"]),
                        "last_login": p["last_login"], "chat": self.chat_allowed(p["emp_id"])})
        return out

    def set_access(self, actor: str, emp_id: str, app: str, enabled: bool, ip: str = "") -> Tuple[bool, str]:
        if app not in APP_ORDER or not self.person(emp_id):
            return False, "Unknown person or application."
        self.db.x("INSERT INTO app_access(emp_id,app,enabled,updated_by,updated_at) VALUES(?,?,?,?,?) "
                  "ON CONFLICT(emp_id,app) DO UPDATE SET enabled=excluded.enabled, updated_by=excluded.updated_by, updated_at=excluded.updated_at",
                  (emp_id, app, 1 if enabled else 0, actor, int(self.now())))
        self.db.audit(actor, "access.granted" if enabled else "access.revoked", emp_id, app, ip)
        return True, ""

    def set_default(self, actor: str, emp_id: str, app: str) -> Tuple[bool, str]:
        if app and app not in self.apps_for(emp_id):
            return False, "The person does not hold that application."
        self.db.x("UPDATE person SET default_app=? WHERE emp_id=?", (app, emp_id))
        self.db.audit(actor, "default.set", emp_id, app)
        return True, ""

    def set_suspended(self, actor: str, emp_id: str, suspended: bool) -> Tuple[bool, str]:
        if emp_id == actor:
            return False, "You cannot suspend yourself."
        if not self.person(emp_id):
            return False, "Unknown person."
        self.db.x("UPDATE person SET suspended=? WHERE emp_id=?", (1 if suspended else 0, emp_id))
        self.db.audit(actor, "person.suspended" if suspended else "person.reinstated", emp_id)
        if suspended:
            self.revoke_person(emp_id, "suspended", actor)
        return True, ""

    def apply_matrix(self, matrix: Dict[str, Dict[str, bool]], actor: str = "system") -> int:
        n = 0
        for emp, row in matrix.items():
            if not self.person(emp):
                continue
            for app in APP_ORDER:
                if app in row:
                    self.set_access(actor, emp, app, row[app])
                    n += 1
        return n

    CHANGE_ACTIONS = ("access.granted", "access.revoked", "chat.allowed", "chat.blocked", "default.set", "person.suspended", "person.reinstated", "person.added",
                      "password.setup_link", "password.setup_link.refused", "password.set", "password.changed", "sessions.ended")

    def audit_rows(self, limit: int = 50, emp_id: str = "", changes_only: bool = False) -> List[Dict[str, Any]]:
        where, args = [], []
        if emp_id:
            where.append("emp_id=?")
            args.append(emp_id)
        if changes_only:
            where.append("action IN (%s)" % ",".join("?" * len(self.CHANGE_ACTIONS)))
            args += list(self.CHANGE_ACTIONS)
        rows = self.db.q("SELECT * FROM audit" + (" WHERE " + " AND ".join(where) if where else "") + " ORDER BY id DESC LIMIT ?", (*args, limit))
        return [dict(r) for r in rows]
