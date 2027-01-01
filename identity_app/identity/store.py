"""identity.db (SQLite). One person row per employee ID; access is a row per person per application."""
from __future__ import annotations

import os
import sqlite3
import threading
import time
from typing import Any, Iterable, List, Optional

SCHEMA = """
CREATE TABLE IF NOT EXISTS person(
  emp_id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL, hr_status TEXT NOT NULL DEFAULT '',
  password_hash TEXT NOT NULL DEFAULT '', valid_from INTEGER NOT NULL DEFAULT 0,
  setup_hash TEXT NOT NULL DEFAULT '', setup_exp INTEGER NOT NULL DEFAULT 0,
  default_app TEXT NOT NULL DEFAULT '', suspended INTEGER NOT NULL DEFAULT 0, last_login INTEGER NOT NULL DEFAULT 0,
  created_at INTEGER NOT NULL);
CREATE UNIQUE INDEX IF NOT EXISTS person_email ON person(lower(email));
CREATE TABLE IF NOT EXISTS alias(email TEXT PRIMARY KEY, emp_id TEXT NOT NULL, expires INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS chat_access(emp_id TEXT PRIMARY KEY, allowed INTEGER NOT NULL, updated_by TEXT NOT NULL DEFAULT '', updated_at INTEGER NOT NULL DEFAULT 0);   -- 29-Dec-2026: IntelliBI Chat, per person; no row = allowed
CREATE TABLE IF NOT EXISTS app_access(emp_id TEXT NOT NULL, app TEXT NOT NULL, enabled INTEGER NOT NULL,
  updated_by TEXT NOT NULL DEFAULT '', updated_at INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(emp_id, app));
CREATE TABLE IF NOT EXISTS session(
  sid TEXT PRIMARY KEY, token_hash TEXT NOT NULL UNIQUE, emp_id TEXT NOT NULL, created INTEGER NOT NULL,
  last_seen INTEGER NOT NULL, expires INTEGER NOT NULL, revoked_at INTEGER NOT NULL DEFAULT 0,
  revoked_why TEXT NOT NULL DEFAULT '', ip TEXT NOT NULL DEFAULT '', ua TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS session_emp ON session(emp_id);
CREATE TABLE IF NOT EXISTS authcode(code_hash TEXT PRIMARY KEY, sid TEXT NOT NULL, app TEXT NOT NULL,
  state TEXT NOT NULL, exp INTEGER NOT NULL, used INTEGER NOT NULL DEFAULT 0);
CREATE TABLE IF NOT EXISTS revocation(id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, sid TEXT NOT NULL DEFAULT '',
  emp_id TEXT NOT NULL DEFAULT '', why TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS audit(id INTEGER PRIMARY KEY AUTOINCREMENT, ts INTEGER NOT NULL, actor TEXT NOT NULL,
  emp_id TEXT NOT NULL DEFAULT '', action TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '', ip TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS audit_ts ON audit(ts);
CREATE TABLE IF NOT EXISTS day_msg(emp_id TEXT NOT NULL, day TEXT NOT NULL, kind TEXT NOT NULL, body TEXT NOT NULL, PRIMARY KEY(emp_id, day, kind));
CREATE TABLE IF NOT EXISTS weather(branch TEXT NOT NULL, day TEXT NOT NULL, cond TEXT NOT NULL, tmax REAL, fetched INTEGER NOT NULL, PRIMARY KEY(branch, day));
CREATE TABLE IF NOT EXISTS job_run(name TEXT PRIMARY KEY, day TEXT NOT NULL, finished INTEGER NOT NULL, detail TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS wish_log(emp_id TEXT NOT NULL, occ TEXT NOT NULL, year INTEGER NOT NULL, day TEXT NOT NULL, PRIMARY KEY(emp_id, occ, year));
CREATE TABLE IF NOT EXISTS card_setting(k TEXT PRIMARY KEY, v TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS person_pref(emp_id TEXT PRIMARY KEY, hide_bday INTEGER NOT NULL DEFAULT 0, hide_anniv INTEGER NOT NULL DEFAULT 0, nick TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS person_quiet(emp_id TEXT PRIMARY KEY);
CREATE TABLE IF NOT EXISTS person_theme(emp_id TEXT PRIMARY KEY, theme TEXT NOT NULL, updated INTEGER NOT NULL DEFAULT 0);   -- 29-Dec-2026: the person's own appearance; no row = Classic Light
CREATE TABLE IF NOT EXISTS work_alert(emp_id TEXT NOT NULL, day TEXT NOT NULL, stage TEXT NOT NULL, at INTEGER NOT NULL, PRIMARY KEY(emp_id, day, stage));
CREATE TABLE IF NOT EXISTS work_day(emp_id TEXT NOT NULL, day TEXT NOT NULL, first_login INTEGER NOT NULL,
  welcome TEXT NOT NULL DEFAULT '', reminder TEXT NOT NULL DEFAULT '', PRIMARY KEY(emp_id, day));
CREATE TABLE IF NOT EXISTS work_punch(emp_id TEXT NOT NULL, day TEXT NOT NULL, at INTEGER NOT NULL, PRIMARY KEY(emp_id, day));   -- 01-Jan-2027: the punch-in once seen, so a later failed read of HRIntel never takes it away
"""


class Store:
    def __init__(self, path: str):
        if path != ":memory:":
            os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
        self.path = path
        self._lock = threading.RLock()
        self.db = sqlite3.connect(path, check_same_thread=False, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.executescript(SCHEMA)

    def q(self, sql: str, args: Iterable[Any] = ()) -> List[sqlite3.Row]:
        with self._lock:
            return self.db.execute(sql, tuple(args)).fetchall()

    def one(self, sql: str, args: Iterable[Any] = ()) -> Optional[sqlite3.Row]:
        r = self.q(sql, args)
        return r[0] if r else None

    def x(self, sql: str, args: Iterable[Any] = ()) -> int:
        with self._lock:
            return self.db.execute(sql, tuple(args)).rowcount

    def audit(self, actor: str, action: str, emp_id: str = "", detail: str = "", ip: str = "") -> None:
        self.x("INSERT INTO audit(ts,actor,emp_id,action,detail,ip) VALUES(?,?,?,?,?,?)",
               (int(time.time()), actor, emp_id, action, detail[:500], ip))
