"""The HRIntel Employee Master is the only employee record. Phase 1 reads it straight from HRIntel's database
(read-only); the identity service keeps only the employee ID, the credential and the access switches, plus a
read-through copy of name, work e-mail and status so sign-in keeps working while HRIntel restarts."""
from __future__ import annotations

import sqlite3
import time
from typing import Dict, List

from .brand import brand_name
from .store import Store


def read_master(hr_db_path: str) -> List[Dict[str, str]]:
    con = sqlite3.connect(f"file:{hr_db_path}?mode=ro", uri=True, timeout=5)
    try:
        con.row_factory = sqlite3.Row
        return [dict(r) for r in con.execute("SELECT id, name, email, status, desig, dept, mgr FROM employee")]
    finally:
        con.close()


def clean_name(n: str) -> str:
    return brand_name(" ".join((n or "").split()))


def sync(store: Store, rows: List[Dict[str, str]], actor: str = "system") -> Dict[str, object]:
    """Create / update people from the master. A person missing from the master, or whose status is not a login status
    (Relieved...), simply stops being able to sign in (see service.can_sign_in): nothing is deleted."""
    added = changed = 0
    status_changed: List[str] = []
    now = int(time.time())
    for r in rows:
        emp, name, email, status = r["id"], clean_name(r["name"]), (r.get("email") or "").strip().lower(), (r.get("status") or "").strip()
        if not emp or not email:
            continue
        cur = store.one("SELECT name,email,hr_status FROM person WHERE emp_id=?", (emp,))
        if cur is None:
            store.x("INSERT INTO person(emp_id,name,email,hr_status,created_at) VALUES(?,?,?,?,?)", (emp, name, email, status, now))
            store.audit(actor, "person.added", emp, f"{name}")
            added += 1
        elif (cur["name"], cur["email"], cur["hr_status"]) != (name, email, status):
            store.x("UPDATE person SET name=?,email=?,hr_status=? WHERE emp_id=?", (name, email, status, emp))
            store.audit(actor, "person.updated", emp, f"status {cur['hr_status']} -> {status}" if cur["hr_status"] != status else "name or e-mail")
            if cur["hr_status"] != status:
                status_changed.append(emp)
            changed += 1
    return {"added": added, "changed": changed, "status_changed": status_changed}
