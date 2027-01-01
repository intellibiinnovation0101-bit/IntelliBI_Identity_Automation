"""What the daily messages need from HRIntel's database, read-only and tolerant: a missing table or column simply means no branch / no festival."""
import re
import sqlite3
from typing import Dict, List


def _con(path: str):
    return sqlite3.connect(f"file:{path}?mode=ro", uri=True, timeout=5)


def branches(path: str) -> Dict[str, str]:
    """employee ID -> branch as written in the Employee Master ('' when none)."""
    try:
        con = _con(path)
        try:
            return {r[0]: (r[1] or "").strip() for r in con.execute("SELECT id, branch FROM employee")}
        finally:
            con.close()
    except sqlite3.Error:
        return {}


def festival_names(path: str, iso_date: str) -> List[str]:
    """Names of the holidays on that date (YYYY-MM-DD) in HR's holiday list, cleaned for use in a greeting."""
    try:
        con = _con(path)
        try:
            rows = [r[0] for r in con.execute("SELECT name FROM holiday WHERE d=?", (iso_date,))]
        finally:
            con.close()
    except sqlite3.Error:
        return []
    return [n for n in (re.sub(r"\s*\(.*?\)", "", r or "").strip() for r in rows) if n]


def people(path: str) -> Dict[str, Dict[str, str]]:
    """employee ID -> name, status, dob and doj exactly as written in the Employee Master ('' when a column or value is missing).
    The caller keeps only day and month of the birth date; the year of birth is never used."""
    try:
        con = _con(path)
        try:
            have = {r[1] for r in con.execute("PRAGMA table_info(employee)")}
            cols = [c for c in ("id", "name", "status", "dob", "doj") if c in have]
            out = {}
            for r in con.execute("SELECT %s FROM employee" % ",".join(cols)):
                row = dict(zip(cols, r))
                out[row["id"]] = {k: (row.get(k) or "").strip() for k in ("name", "status", "dob", "doj")}
            return out
        finally:
            con.close()
    except sqlite3.Error:
        return {}


def directory(path: str) -> Dict[str, Dict[str, str]]:
    """29-Dec-2026 (chat): employee ID -> department, designation, branch and reporting manager as written in the Employee Master
    ('' when a column is missing). Read-only. Nothing personal (no birth date, pay or contact detail)."""
    want = ("dept", "desig", "branch", "mgr")
    try:
        con = _con(path)
        try:
            have = {r[1] for r in con.execute("PRAGMA table_info(employee)")}
            cols = [c for c in want if c in have]
            if not cols:
                return {}
            out = {}
            for r in con.execute("SELECT id,%s FROM employee" % ",".join(cols)):
                out[r[0]] = {c: (v or "").strip() for c, v in zip(cols, r[1:])}
            return out
        finally:
            con.close()
    except sqlite3.Error:
        return {}


def holiday_days(path: str, first: str, last: str) -> Dict[str, List[str]]:
    """Holiday names from HR's list, by date, for first <= date <= last (YYYY-MM-DD), cleaned for use in a greeting."""
    try:
        con = _con(path)
        try:
            rows = list(con.execute("SELECT d, name FROM holiday WHERE d>=? AND d<=? ORDER BY d", (first, last)))
        finally:
            con.close()
    except sqlite3.Error:
        return {}
    out: Dict[str, List[str]] = {}
    for d, n in rows:
        n = re.sub(r"\s*\(.*?\)", "", n or "").strip()
        if n:
            out.setdefault(d, []).append(n)
    return out


def first_punch_state(path: str, emp_id: str, iso_date: str):
    """(time, state): the person's first biometric punch on that local date as 'YYYY-MM-DD HH:MM:SS', and whether it could be read.
    state is 'ok' (a punch was found), 'missing' (HRIntel was read and the person has no punch that date, or has no device id) or
    'unreadable' (HRIntel's data could not be read just now: a failed or locked attendance load, not the person's fault).
    The device user id is the Employee Master's `bio`; if no raw punch is there, the processed in-time of attendance_day is used."""
    try:
        con = _con(path)
        try:
            row = con.execute("SELECT bio FROM employee WHERE id=?", (emp_id,)).fetchone()
            bio = (row[0] or "").strip() if row else ""
            if not bio:
                return "", "missing"
            r = con.execute("SELECT MIN(at) FROM raw_punch WHERE user_id=? AND substr(at,1,10)=?", (bio, iso_date)).fetchone()
            if r and r[0]:
                return str(r[0])[:19], "ok"
            try:
                r = con.execute("SELECT in_m FROM attendance_day WHERE emp_id=? AND d=? AND in_m IS NOT NULL", (emp_id, iso_date)).fetchone()
            except sqlite3.OperationalError:                   # no processed-attendance table (yet): the raw punches above are what counts
                r = None
            if r and r[0] is not None:
                m = int(r[0])
                return "%s %02d:%02d:00" % (iso_date, m // 60, m % 60), "ok"
            return "", "missing"
        finally:
            con.close()
    except (sqlite3.Error, ValueError, TypeError):
        return "", "unreadable"


def first_punch(path: str, emp_id: str, iso_date: str) -> str:
    """The person's first biometric punch on that local date ('' when there is none or HRIntel's data cannot be read)."""
    return first_punch_state(path, emp_id, iso_date)[0]


def punch_watermark(path: str) -> str:
    """How far HRIntel's attendance data reaches, as 'YYYY-MM-DD HH:MM:SS' on the punch clock: the later of the newest punch it holds and the
    time of the loader's newest load ('' when it holds nothing, 'x' when it cannot be read). Every punch made before this moment is in HRIntel
    already; a punch after it may simply not have been loaded yet (the loader runs on a schedule, and HRIntel reads it every few minutes)."""
    try:
        con = _con(path)
        try:
            best = ""
            r = con.execute("SELECT MAX(at) FROM raw_punch").fetchone()
            if r and r[0]:
                best = str(r[0])[:19]
            try:
                r = con.execute("SELECT MAX(coverage) FROM sync_run WHERE status='Completed'").fetchone()
                if r and r[0]:
                    best = max(best, str(r[0])[:19])
            except sqlite3.OperationalError:
                pass
            return best
        finally:
            con.close()
    except (sqlite3.Error, ValueError, TypeError):
        return "x"


def punch_feed(path: str, iso_date: str) -> int:
    """How many people have a punch on that date in HRIntel: 0 means the attendance load has not brought any in yet (so a missing punch
    is a delay, not the person's absence); -1 when the data cannot be read."""
    try:
        con = _con(path)
        try:
            r = con.execute("SELECT COUNT(DISTINCT user_id) FROM raw_punch WHERE substr(at,1,10)=?", (iso_date,)).fetchone()
            n = int(r[0] or 0) if r else 0
            if n == 0:
                try:
                    r = con.execute("SELECT COUNT(*) FROM attendance_day WHERE d=? AND in_m IS NOT NULL", (iso_date,)).fetchone()
                    n = int(r[0] or 0) if r else 0
                except sqlite3.OperationalError:
                    n = 0
            return n
        finally:
            con.close()
    except (sqlite3.Error, ValueError, TypeError):
        return -1


def away(path: str, today: str):
    """30-Dec-2026 (chat, out of office): (list of (employee ID, last day of leave) for today, when HRIntel last rebuilt the list as epoch seconds).
    HRIntel works this out itself (approved leave today and no punch-in 30 minutes after the person's own shift start); only the employee ID and the
    last day come through here: never the type of leave or the reason. Read-only. (None, 0.0) when the table or the time mark is missing, which
    chat reads as "HR cannot say right now" (a status someone set by hand still works)."""
    import time
    try:
        con = _con(path)
        try:
            mark = con.execute("SELECT v FROM setting WHERE k='chat_away_at'").fetchone()
            rows = con.execute("SELECT emp_id, until FROM chat_away WHERE d=?", (today,)).fetchall()
        finally:
            con.close()
        if not mark or not mark[0]:
            return None, 0.0
        as_of = time.mktime(time.strptime(mark[0], "%Y-%m-%d %H:%M:%S"))
        return [(r[0], (r[1] or "").strip()) for r in rows], as_of
    except (sqlite3.Error, ValueError, OverflowError):
        return None, 0.0

