"""PlacementIntel and IntelliBI sign-in: the two identity-side steps that are not in enable_sso.py (30-Dec-2026).

    python tools/placement_setup.py list-on                                      (dry run) list PlacementIntel as an application in config.yaml
    python tools/placement_setup.py list-on --apply                              ... and do it (then restart the identity service)
    python tools/placement_setup.py map-users --placement-root <folder>          (dry run) which CRM users get which employee ID
    python tools/placement_setup.py map-users --placement-root <folder> --apply  ... and write users.employee_id (only where it is still blank)
    python tools/placement_setup.py map-users --placement-root <folder> --apply --grant   ... and let every active CRM user with an employee ID open PlacementIntel

list-on   sets `enabled: true` on the `placement:` line of config.yaml (its url stays what the file says). A copy of the file is kept
          in _to_delete/placement_cfg_pre_<time>/ first. Nothing else in the file changes.
map-users matches the CRM users (<folder>/data/crm.db, table users) to the people the identity service holds (the HR Employee Master)
          by the company e-mail address, exactly and ignoring upper/lower case; never by name. A user whose e-mail matches nobody, or
          two people, is listed and left alone: an administrator sets that Employee ID under Admin > Users. A user who already has an
          employee ID is never changed. The CRM keeps running; each change is one small write.
          --grant   then gives PlacementIntel access in IntelliBI to exactly the people who hold an ACTIVE CRM user (the same people who can
                    use the CRM today), written to the access list with the audit entry "access.granted" by placement_setup. Nobody
                    else is touched; a person already switched off by the Director on purpose for another reason is not special-cased,
                    so review /admin afterwards. Nothing is revoked.
Both are safe to run twice. Dry run by default; nothing is printed that is secret."""
from __future__ import annotations

import argparse
import os
import re
import shutil
import sqlite3
import sys
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, HERE)


def list_on(config_path: str, apply: bool, backup_root: str = HERE) -> int:
    raw = open(config_path, "rb").read().decode("utf-8")
    pat = re.compile(r"^(?P<a>\s*placement:\s*\{[^}\n]*?)enabled:\s*false(?P<b>[^}\n]*\})", re.M)
    if re.search(r"^\s*placement:\s*\{[^}\n]*enabled:\s*true", raw, re.M):
        print("PlacementIntel is already listed in config.yaml (enabled: true).")
        return 0
    if not pat.search(raw):
        print("config.yaml has no `placement:` line with `enabled: false` in the usual one-line form. Edit it by hand: placement: {..., enabled: true}")
        return 1
    new = pat.sub(lambda m: m.group("a") + "enabled: true" + m.group("b"), raw, count=1)
    print("PlacementIntel would be listed as an application (enabled: true)." if not apply else "PlacementIntel is now listed as an application (enabled: true).")
    if apply:
        bdir = os.path.join(backup_root, "_to_delete", "placement_cfg_pre_" + time.strftime("%Y%m%d_%H%M%S"))
        os.makedirs(bdir, exist_ok=True)
        shutil.copy2(config_path, os.path.join(bdir, os.path.basename(config_path)))
        tmp = config_path + ".tmp"
        open(tmp, "wb").write(new.encode("utf-8"))
        os.replace(tmp, config_path)
        print("Restart the identity service for it to take effect.")
    else:
        print("dry run: nothing written (add --apply)")
    return 0


def people(identity_db: str) -> dict:
    """e-mail (lower case) -> [(emp_id, name)] from the identity service's database (read only)."""
    con = sqlite3.connect("file:" + identity_db.replace("\\", "/") + "?mode=ro", uri=True)
    try:
        out: dict = {}
        for emp, name, mail in con.execute("SELECT emp_id, name, email FROM person"):
            out.setdefault((mail or "").strip().lower(), []).append((emp, name))
        return out
    finally:
        con.close()


def map_users(placement_root: str, identity_db: str, apply: bool, grant: bool = False) -> int:
    dbp = os.path.join(placement_root, "data", "crm.db")
    if not os.path.exists(dbp):
        print("No CRM database at " + dbp)
        return 1
    ppl = people(identity_db)
    con = sqlite3.connect(dbp, timeout=20)
    con.row_factory = sqlite3.Row
    try:
        cols = [r[1] for r in con.execute("PRAGMA table_info(users)")]
        if "employee_id" not in cols:
            print("The CRM has not been updated yet (users has no employee_id column). Update PlacementIntel, start it once, then run this again.")
            return 1
        used = {r["employee_id"] for r in con.execute("SELECT employee_id FROM users WHERE employee_id IS NOT NULL AND employee_id<>''")}
        todo, left = [], []
        for u in con.execute("SELECT username,name,email,active,employee_id FROM users ORDER BY username"):
            if u["employee_id"]:
                print(f"  {u['username']:<18} already {u['employee_id']}")
                continue
            hit = ppl.get((u["email"] or "").strip().lower(), []) if (u["email"] or "").strip() else []
            if len(hit) == 1 and hit[0][0] not in used:
                todo.append((u["username"], hit[0][0], hit[0][1]))
                used.add(hit[0][0])
                print(f"  {u['username']:<18} -> {hit[0][0]} ({hit[0][1]})")
            else:
                why = "no e-mail on the user" if not (u["email"] or "").strip() else ("no person with that e-mail" if not hit else "that person is already tied to another user" if len(hit) == 1 else "several people share that e-mail")
                left.append(u["username"])
                print(f"  {u['username']:<18} left alone: {why}. Set the Employee ID under Admin > Users.")
        print(f"{len(todo)} to set, {len(left)} left for an administrator.")
        if apply and todo:
            for username, emp, _n in todo:
                con.execute("UPDATE users SET employee_id=? WHERE username=? AND (employee_id IS NULL OR employee_id='')", (emp, username))
            con.commit()
            print("Done.")
        elif not apply:
            print("dry run: nothing written (add --apply)")
        if grant:
            rows = [(r["username"], r["employee_id"]) for r in con.execute("SELECT username, employee_id FROM users WHERE active=1 AND employee_id IS NOT NULL AND employee_id<>''")]
            give_access(identity_db, rows, apply)
    finally:
        con.close()
    return 0


def give_access(identity_db: str, users: list, apply: bool) -> None:
    """PlacementIntel access for these (username, employee ID) pairs, only for people the identity service knows."""
    con = sqlite3.connect(identity_db.replace("\\", "/"), timeout=20)
    try:
        known = {r[0]: r[1] for r in con.execute("SELECT emp_id, name FROM person")}
        have = {r[0] for r in con.execute("SELECT emp_id FROM app_access WHERE app='placement' AND enabled=1")}
        n = 0
        for username, emp in users:
            if emp not in known:
                print(f"  access: {username} ({emp}) is not a person in the identity service: skipped")
            elif emp in have:
                print(f"  access: {known[emp]} already has PlacementIntel")
            else:
                n += 1
                print(f"  access: {known[emp]} ({emp}) {'gets' if apply else 'would get'} PlacementIntel")
                if apply:
                    now = int(time.time())
                    con.execute("INSERT INTO app_access(emp_id,app,enabled,updated_by,updated_at) VALUES(?,?,?,?,?) "
                                "ON CONFLICT(emp_id,app) DO UPDATE SET enabled=excluded.enabled, updated_by=excluded.updated_by, updated_at=excluded.updated_at",
                                (emp, "placement", 1, "placement_setup", now))
                    con.execute("INSERT INTO audit(ts,actor,emp_id,action,detail,ip) VALUES(?,?,?,?,?,?)", (now, "placement_setup", emp, "access.granted", "placement", ""))
        if apply:
            con.commit()
        print(f"{n} person(s) {'given' if apply else 'to be given'} PlacementIntel access.")
    finally:
        con.close()


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    a1 = sub.add_parser("list-on")
    a1.add_argument("--config", default=os.path.join(HERE, "config.yaml"))
    a1.add_argument("--apply", action="store_true")
    a2 = sub.add_parser("map-users")
    a2.add_argument("--placement-root", required=True)
    a2.add_argument("--identity-db", default="")
    a2.add_argument("--apply", action="store_true")
    a2.add_argument("--grant", action="store_true", help="also let every active CRM user who has an employee ID open PlacementIntel in IntelliBI")
    a = ap.parse_args(argv)
    if a.cmd == "list-on":
        return list_on(a.config, a.apply)
    dbp = a.identity_db
    if not dbp:
        from identity.config import load_settings
        s = load_settings()
        dbp = s.path(s.db_path)
    return map_users(a.placement_root, dbp, a.apply, a.grant)


if __name__ == "__main__":
    sys.exit(main())
