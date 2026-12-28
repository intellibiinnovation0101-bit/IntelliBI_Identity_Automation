"""Aligns names in the HRIntel Employee Master with config/name_alignment.json (one spelling everywhere).
Dry run by default; --apply copies hrintel.db to <db folder>/backups/ first.   python tools/align_hr_names.py --db <hrintel.db> [--apply]"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import sqlite3
import time

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", required=True)
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    want = {k: v for k, v in json.load(open(os.path.join(HERE, "config", "name_alignment.json"))).items() if not k.startswith("_")}
    con = sqlite3.connect(a.db, timeout=10)
    todo = []
    for emp, name in want.items():
        r = con.execute("SELECT name FROM employee WHERE id=?", (emp,)).fetchone()
        if r and r[0] != name:
            todo.append((emp, r[0], name))
    for emp, old, new in todo:
        print(f"{emp}: {old} -> {new}")
    if not todo:
        print("names already aligned")
    if todo and a.apply:
        bdir = os.path.join(os.path.dirname(a.db), "backups")
        os.makedirs(bdir, exist_ok=True)
        shutil.copy2(a.db, os.path.join(bdir, f"hrintel_pre_names_{time.strftime('%Y%m%d_%H%M%S')}.db"))
        with con:
            for emp, _o, new in todo:
                con.execute("UPDATE employee SET name=? WHERE id=?", (new, emp))
        print("applied")
    elif todo:
        print("dry run: nothing written (add --apply)")


if __name__ == "__main__":
    main()
