"""Nightly copy of identity.db (SQLite online backup: safe while the service runs). Keeps the newest `keep` copies."""
from __future__ import annotations

import os
import sqlite3
import time
from typing import List, Optional


def backup(db_path: str, folder: str, keep: int = 14, now: Optional[float] = None) -> str:
    os.makedirs(folder, exist_ok=True)
    day = time.strftime("%Y-%m-%d", time.localtime(now or time.time()))
    dest = os.path.join(folder, f"identity-{day}.db")
    src, dst = sqlite3.connect(db_path), sqlite3.connect(dest)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()
    copies = sorted(f for f in os.listdir(folder) if f.startswith("identity-") and f.endswith(".db"))
    for old in copies[:-max(1, keep)]:
        try:
            os.remove(os.path.join(folder, old))
        except OSError:
            pass
    return dest


def latest(folder: str) -> Optional[float]:
    """Modification time of the newest copy, or None."""
    try:
        files: List[str] = [os.path.join(folder, f) for f in os.listdir(folder) if f.startswith("identity-") and f.endswith(".db")]
    except OSError:
        return None
    return max((os.path.getmtime(f) for f in files), default=None)
