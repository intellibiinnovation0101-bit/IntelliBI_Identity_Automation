"""config.yaml of the identity service (a copy of config.example.yaml; secrets stay in credentials/)."""
from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from typing import Dict, List

import yaml


def base_dir() -> str:
    return os.environ.get("IDENTITY_HOME") or os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


@dataclass
class AppDef:
    key: str                 # sales | hr | ops | placement
    name: str                # SalesIntel
    url: str                 # https://crm.intellibi.internal  (no trailing slash)
    callback: str = "/sso/callback"
    backchannel: str = "/sso/backchannel-logout"
    enabled: bool = True     # PlacementIntel is listed but off until it exists
    internal_url: str = ""   # optional: address the identity service uses for the back-channel when it differs from `url`


@dataclass
class Settings:
    host: str = "0.0.0.0"
    port: int = 8640
    public_url: str = "https://id.intellibi.internal"
    db_path: str = "data/identity.db"
    hr_db_path: str = ""                 # read-only source of the Employee Master (HRIntel data/hrintel.db)
    key_path: str = "credentials/identity_signing.key"
    clients_path: str = "credentials/clients.json"   # {"sales": "<sha256 of secret>", ...}
    cookie_secure: bool = True
    tls_cert: str = "certs/identity.crt"   # same internal root CA as the other portals; empty = plain HTTP (tests only)
    tls_key: str = "certs/identity.key"
    master_sync_minutes: int = 5
    backup_keep: int = 14                  # nightly copies of identity.db kept (0 = no backups, tests)
    backup_folder: str = ""                # "" = a `backups` folder beside identity.db
    session_hours: int = 12
    idle_minutes: int = 60
    code_seconds: int = 60
    login_limit: int = 5
    login_window: int = 900
    setup_hours: int = 48
    setup_link_apps: List[str] = field(default_factory=lambda: ["hr"])   # 29-Dec-2026: applications that may ask for a setup link on behalf of the Director signed in there (HRIntel's Users page)
    break_glass_note: str = "Per-application Director emergency login; off by default (set in each application)."
    admin_roles: List[str] = field(default_factory=lambda: ["IBI-0001"])   # employee IDs allowed to manage access
    apps: Dict[str, AppDef] = field(default_factory=dict)
    login_statuses: List[str] = field(default_factory=lambda: ["Active", "Probation", "Notice Period"])
    workday_enabled: bool = True           # the header clock; false removes it in every portal at the next page load
    workday_no_clock_for: List[str] = field(default_factory=lambda: ["IBI-0001"])   # employee IDs (the Director) who get no clock, no logoff time and no logoff reminder or alert; the welcome card stays
    workday_hours: float = 9.0             # length of the working day counted from the first sign-in of the day
    workday_amber_after_minutes: int = 330     # the clock is red until this much time has been worked (5 h 30 min), then amber
    workday_green_after_minutes: int = 530     # ... and green from here (8 h 50 min, 10 minutes before the 9 hours are done); after 9 h it counts up as +HH:MM:SS
    workday_punch_grace_minutes: int = 10  # "Punch-In Not Detected" (red) only once HRIntel's attendance data reaches this far past the person's sign-in; before that the punch may just not be loaded yet (amber)
    workday_cards_enabled: bool = True     # the start-of-day welcome and the logoff reminder; false keeps only the clock
    workday_reminder_minutes: int = 5      # how long before the logoff time the reminder appears
    reminder_alerts_enabled: bool = True   # a system notification and a flashing tab title before logoff when the person is in another tab; the Director can switch it off
    workday_welcome_until_hour: int = 17   # a first sign-in later than this (India time) gets no welcome card
    daily_weather_provider: str = "off"    # off | open-meteo (needs a commercial licence for company use); read only by the nightly job
    branch_locations_path: str = "config/branch_locations.json"     # branch name as in the Employee Master -> [latitude, longitude]
    daily_job_hour: int = 2                # the nightly job (weather, two messages per person) runs once after this hour, India time
    workday_utc_offset_minutes: int = 330  # the day changes at midnight India time (no daylight saving, so no time-zone database needed)
    wishes_enabled: bool = True            # birthday and work-anniversary wishes (and the "celebrating today" line); false switches only these off
    festivals_enabled: bool = True         # festival wishes: the day itself and, for holidays, the last working day before
    remembrance_enabled: bool = True       # the short "On this day" line for leaders and scientists
    celebration_enabled: bool = True       # the burst of confetti, balloons or fireworks on birthday, anniversary and festival welcome cards (the Director can change it on the Daily cards page)
    celebration_sound_enabled: bool = False  # the celebration sound; off until the Director switches it on (Daily cards page)
    celebration_sound_level: str = "normal"  # soft | normal | lively
    festival_calendar_path: str = "config/festival_calendar.json"   # HR's yearly list of festivals that are not holidays (see the example file)
    occasion_kits_enabled: bool = True     # each festival and remembrance day has its own symbol, colours, sound and wording (config/occasion_kits.json); false returns to the shared festival look
    festival_weekend_lookahead: bool = True  # a festival that falls on a weekend day is also wished on the last working day before it, even when it is not in HR's holiday list
    festival_weekend_days: List[int] = field(default_factory=lambda: [5, 6])     # Monday = 0; the days that are skipped when looking for "the last working day before"
    wish_belated_days: int = 14            # a birthday or anniversary missed (leave, weekend) is still wished at the next sign-in for up to this many days
    wish_statuses: List[str] = field(default_factory=lambda: ["Active", "Probation"])    # who is wished (and listed); not people on notice
    chat_enabled: bool = False             # 29-Dec-2026: IntelliBI Chat (Phase 1). Off = no chat ticket is issued and no directory is served; nothing else changes
    chat_apps: List[str] = field(default_factory=lambda: ["hr", "sales", "ops", "placement"])     # applications that may ask for a chat ticket for the person signed in there (Phase 2: all four; an application still needs its own chat switch on)
    chat_client: str = "chat"              # the chat service's own client name in credentials/clients.json (reads the directory and the sign-out list)
    chat_exclude: List[str] = field(default_factory=list)            # employee IDs that never appear on chat (test accounts)
    chat_ticket_seconds: int = 90          # a chat ticket opens one connection (or renews one) and is useless after this

    def path(self, p: str) -> str:
        return p if os.path.isabs(p) else os.path.join(base_dir(), p)


def load_settings(path: str | None = None) -> Settings:
    path = path or os.environ.get("IDENTITY_CONFIG") or os.path.join(base_dir(), "config.yaml")
    raw = {}
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            raw = yaml.safe_load(f) or {}
    s = Settings()
    for k, v in raw.items():
        if k != "apps" and hasattr(s, k):
            setattr(s, k, v)
    for key, a in (raw.get("apps") or {}).items():
        s.apps[key] = AppDef(key=key, **a)
    if not s.apps:
        s.apps = default_apps()
    return s


def default_apps() -> Dict[str, AppDef]:
    return {
        "sales": AppDef("sales", "SalesIntel", "https://crm.intellibi.internal"),
        "hr": AppDef("hr", "HRIntel", "https://hr.intellibi.internal"),
        "ops": AppDef("ops", "OperationsIntel", "https://ops.intellibi.internal"),
        "placement": AppDef("placement", "PlacementIntel", "https://placement.intellibi.internal", enabled=False),
    }


APP_ORDER = ["sales", "hr", "ops", "placement"]      # the fixed header order (proposal section 5)


def load_matrix(path: str) -> Dict[str, Dict[str, bool]]:
    """config/access_matrix.json: {"IBI-0001": {"sales": true, ...}, ...} keyed by employee ID, never by name."""
    with open(path, "r", encoding="utf-8") as f:
        d = json.load(f)
    return {k: {a: bool(v) for a, v in row.items()} for k, row in d.items() if not k.startswith("_")}
