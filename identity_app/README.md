# IntelliBI Identity (Phase 1, built 23-Dec-2026, not deployed)

One sign-in for SalesIntel, HRIntel, OperationsIntel and PlacementIntel. It decides **who may open which application**;
each application keeps deciding **what the person may do** inside it. Proposal and decisions: project doc
"IntelliBI Unified Login (SSO)...", section 9.

| Piece | Where |
|---|---|
| Service (FastAPI, port 8640, `id.intellibi.internal`, HTTPS) | `identity/server.py`, `identity/service.py`, `run.py` |
| People = HRIntel Employee Master (read-only) | `identity/employees.py` (`hr_db_path` in config.yaml) |
| Access matrix by employee ID, default application | `config/access_matrix.json`, `config/default_apps.json`, Director screen `/admin` |
| Signed identity (Ed25519), one-time code, back-channel logout, revocation | `identity/crypto.py`, `service.py` |
| Application side (identical copy in each app, mounted behind a switch, off by default) | `identity/sso_client.py`, `identity/sso_switcher.py` |
| Shared header switcher (horizontal, drop-down below 900 px, nothing for one application) | `identity/sso_switcher.py` -> `/sso/switcher.js` |
| One-time set-up | `tools/provision.py [--seed]` (keys, client secrets, matrix) |
| Employee ID into existing logins / counsellors.json | `tools/map_employee_ids.py` (dry run by default) |
| Names aligned in the Employee Master | `tools/align_hr_names.py` (dry run by default) |
| Demo with fictional data (identity + 3 stand-in portals) | `tools/demo_stack.py` |

Run the tests: `python -m pytest` (the browser tests need Playwright with Chromium and skip themselves without it).

Nothing in SalesIntel, HRIntel or OperationsIntel calls this yet: sign-in stays exactly as it is until each application's
`config/sso.json` says `"enabled": true` (Phase 2). Per-application rollback = set it back to `false`.
Secrets (signing key, client secrets, certificates) live in `credentials/` and `certs/` and are never committed.
