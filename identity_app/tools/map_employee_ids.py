"""Adds the employee ID to every existing user store, in place and without reformatting anything else:
  * counsellors.json (Sales and Operations copies):  "employee_id": "IBI-000x" next to each counsellor_id / admin id
  * SalesIntel config.yaml  counsellors:   and   OperationsIntel config.yaml  users:  (matched by name through config/employee_map.json)
Dry run by default; --apply backs the files up to _to_delete/<tag>_pre_<time>/ first. Safe to run twice.
   python tools/map_employee_ids.py --root "<IntelliBI Automation folder>" [--apply]"""
from __future__ import annotations

import argparse
import json
import os
import re
import shutil
import sys
import time

import yaml

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ID_KEYS = r'"(?:counsellor_id|intellibi_admin_id|intellibi_coordinator_id|digital_marketing_specialist_id)"'


def patch_json_text(text: str, ids: dict) -> tuple[str, int]:
    """Insert a new line  "employee_id": "..."  after the id line of each mapped entry (keeps CRLF, indentation, key order)."""
    n = 0

    def rep(m):
        nonlocal n
        emp = ids.get(m.group("id"))
        if not emp:
            return m.group(0)
        n += 1
        nl = m.group("nl")
        return f'{m.group(0)}{m.group("ind")}"employee_id": "{emp}",{nl}'
    pat = re.compile(r'(?P<ind>[ \t]*)' + ID_KEYS + r'\s*:\s*"(?P<id>[^"]+)"\s*,(?P<nl>\r?\n)')
    # skip entries that already carry the key right after the id line
    out, pos = [], 0
    for m in pat.finditer(text):
        nxt = text[m.end():m.end() + 60]
        out.append(text[pos:m.start()])
        out.append(m.group(0) if '"employee_id"' in nxt.split("\n")[0] else rep(m))
        pos = m.end()
    out.append(text[pos:])
    return "".join(out), n


def patch_yaml_text(text: str, key: str, names: dict) -> tuple[str, int]:
    """Under the top-level list `key:` add `employee_id: IBI-000x` after each item's `- email:` line (matched by counselling_by or name)."""
    data = yaml.safe_load(text) or {}
    items = data.get(key) or []
    emps = []
    for it in items:
        if it.get("employee_id"):
            emps.append(None)
            continue
        nm = (it.get("counselling_by") or it.get("name") or "").strip().lower()
        emps.append(names.get(nm) or names.get((it.get("name") or "").strip().lower()))
    lines = text.splitlines(keepends=True)
    out, in_block, idx, n = [], False, -1, 0
    for ln in lines:
        out.append(ln)
        if re.match(r"^[A-Za-z_]+:", ln):
            in_block = ln.startswith(key + ":")
            continue
        if in_block and re.match(r"^- email:", ln):
            idx += 1
            if idx < len(emps) and emps[idx]:
                nl = "\r\n" if ln.endswith("\r\n") else "\n"
                out.append(f"  employee_id: {emps[idx]}{nl}")
                n += 1
    return "".join(out), n


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", required=True)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--sales-config", default="", help="the LIVE SalesIntel config.yaml when it is not in <root> (e.g. the Office PC's Server folder)")
    ap.add_argument("--ops-config", default="", help="the LIVE OperationsIntel config.yaml when it is not in <root>")
    a = ap.parse_args()
    m = json.load(open(os.path.join(HERE, "config", "employee_map.json")))
    plan = [("json", "IntelliBI_Sales_Automation/config/counsellors.json"), ("json", "IntelliBI_Operations_Automation/config/counsellors.json"),
            ("yaml:counsellors", "IntelliBI_Sales_Automation/counsellor_app/config.yaml"), ("yaml:users", "IntelliBI_Operations_Automation/operations_app/config.yaml")]
    tag = time.strftime("%Y%m%d_%H%M%S")
    bdir = os.path.join(a.root, "_to_delete", f"employee_ids_pre_{tag}")
    plan = [(k, r, os.path.join(a.root, r)) for k, r in plan]
    if a.sales_config:
        plan.append(("yaml:counsellors", "live_sales_config.yaml", a.sales_config))
    if a.ops_config:
        plan.append(("yaml:users", "live_ops_config.yaml", a.ops_config))
    for kind, rel, p in plan:
        if not os.path.exists(p):
            print("missing:", p)
            continue
        raw = open(p, "rb").read().decode("utf-8")
        new, n = patch_json_text(raw, m["counsellors_json_ids"]) if kind == "json" else patch_yaml_text(raw, kind.split(":")[1], m["login_names"])
        print(f"{rel}: {n} entr{'y' if n == 1 else 'ies'} to update")
        if n and a.apply:
            os.makedirs(os.path.join(bdir, os.path.dirname(rel)), exist_ok=True)
            shutil.copy2(p, os.path.join(bdir, rel))
            tmp = p + ".tmp"
            open(tmp, "wb").write(new.encode("utf-8"))
            os.replace(tmp, p)
            (json.loads if kind == "json" else yaml.safe_load)(new)        # still parses
    if not a.apply:
        print("dry run: nothing written (add --apply)")


if __name__ == "__main__":
    main()
