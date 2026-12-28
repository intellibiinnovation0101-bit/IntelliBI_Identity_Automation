"""Makes a one-time sign-in (setup / reset) link for one person, from this PC:  python tools/setup_link.py --emp IBI-0001 [--reset]

The first person (the Director) cannot be given a link from the /admin page, because that page needs a sign-in. This tool
does the same thing as the Director's "Setup link" button and works before anyone has a password.
* the link is valid for 48 hours (setup_hours) and can be used once; it is printed here and never written to a file or a log;
* --reset also signs the person out everywhere, so the old password stops working;
* the action is recorded in the audit log as 'password.setup_link' by 'setup_link_tool'."""
from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from identity import crypto  # noqa: E402
from identity.config import load_settings  # noqa: E402
from identity.service import Service  # noqa: E402
from identity.store import Store  # noqa: E402


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--emp", required=True, help="employee ID, for example IBI-0001")
    ap.add_argument("--reset", action="store_true", help="also sign the person out everywhere (a forgotten password)")
    ap.add_argument("--config", default=None)
    a = ap.parse_args(argv)
    s = load_settings(a.config)
    key = crypto.load_or_create_private_key(s.path(s.key_path))
    svc = Service(s, Store(s.path(s.db_path)), key)
    emp = a.emp.strip()
    p = svc.person(emp)
    if not p:
        print(f"No person with employee ID '{emp}'. Check the ID (the list is in the Employee Master).")
        return 2
    tok = svc.issue_setup("setup_link_tool", emp)
    if a.reset:
        svc.revoke_person(emp, "password reset from this PC", "setup_link_tool")
    print(f"One-time link for {p['name']} ({emp}), valid {s.setup_hours} hours, usable once:")
    print()
    print(f"    {s.public_url.rstrip('/')}/setup?token={tok}")
    print()
    print("Give it only to that person. Do not paste it in a group chat. Ask for a new one if it expires.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
