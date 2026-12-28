# Adding an application to IntelliBI sign-in (PlacementIntel is the first)

PlacementIntel is already listed in the identity service (fourth in the header, switched off, `enabled: false`). Nothing about the
identity service has to change when it is built; the steps below are all that is needed. The same standard held for SalesIntel,
HRIntel and OperationsIntel.

**In the new application** (see `templates/minimal_app.py`, a complete 90-line example that passes the conformance tests)
1. Copy `sso_client.py` and `sso_switcher.py` from `identity/` into the application. Never edit them (a test in each project checks that all copies are identical).
2. Mount `SSOClient.router(issue_local=..., clear_local=...)`. `issue_local` finds the application's own user by the **employee ID** in the identity and sets the application's own cookie; it returns False when the person has no user (the person then sees "No account here").
3. Check every protected request with `sso.identity(request)`: in shadow mode only observe, in enforce mode refuse a request whose identity is missing or belongs to another person. The application keeps its own roles; IntelliBI never sends a role.
4. Own password login: refused in enforce mode except for the `break_glass_ids` people when `break_glass` is on. A user created by an IntelliBI sign-in has no password of their own.
5. `POST /api/logout` returns `sso_logout` (the value of `sso.logout_path(request)`) and the page goes there: one logout ends every application.
6. Page: header contains `.topbar .brand .bnm` (the product name), `<script src="/sso/switcher.js" defer>` is loaded, the login page offers "Sign in with IntelliBI" (shadow) or redirects to `/sso/login` (enforce) using `/sso/status`.
7. A page that sends a CSRF header on POSTs must let `POST /sso/backchannel-logout` through (it is signed by the identity service, no browser is involved).

**In the identity service** (Director's approval, at the time PlacementIntel exists)
1. `config.yaml` › `apps` › `placement`: real `url`, `enabled: true`; restart the identity service.
2. `python tools/provision.py` (creates the placement client secret if missing, never prints it).
3. Access: the Director ticks PlacementIntel on `/admin` for each person (or edits `config/access_matrix.json` and applies it).
4. In the application's folder: `python tools/enable_sso.py --app placement --root <folder> --identity-url https://id.intellibi.internal --apply` (shadow first, then `--mode enforce`).
5. `python tools/check_setup.py --app placement=<folder>` must show no FAIL.

**Test it:** `python -m pytest tests/test_new_app_standard.py` runs the template through: sign in once and open it, only people who hold it get in, enforce mode, break-glass off by default, signed back-channel logout, forged notice refused, fixed header order with PlacementIntel last.
