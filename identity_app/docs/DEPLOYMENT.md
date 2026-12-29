# Putting IntelliBI Identity on the Office PC (approved 23 Dec 2026)

## The short way (what the Director runs)
Order matters; every step can be run again.
1. **Dell (done by Claude):** the certificate is made with the IntelliBI Internal Root CA and the package `IntelliBI_Identity_Office_<date>.zip` is put in the private Google Drive folder (never GitHub: it holds the certificate key).
   The three application releases (SalesIntel, OperationsIntel, HRIntel) are published with the normal Dell deploy tools (Y on the Dell).
2. **Office PC, applications:** run the usual Office PC deploy tool for each application (they come back unchanged to use: the IntelliBI sign-in is OFF until step 5).
3. **Office PC, identity:** unzip the package into the folder that holds the other `IntelliBI_*_Automation` folders (so you get `IntelliBI_Identity_Automation\identity_app`),
   double-click `identity_app\packaging\Install IntelliBI Identity.bat`, click Yes. It makes the Python environment, config.yaml, aligns the names, loads the people and the access matrix,
   installs the automatic start-up and sets up https://id.intellibi.internal (own address 192.168.1.205, port 443 forward, firewall for the office network only, hosts line, trust). Undone automatically if a check fails.
4. **Every staff PC:** `Setup IntelliBI Sign-in PC.bat` (with `setup_pc.ps1` and `intellibi_root_ca.crt` beside it; the ready folder is `staff_pc_setup`) once. Since 29-Dec-2026 one run adds every IntelliBI name (id, hr, crm, ops), trusts the root certificate and checks each address; a name already on the PC is left as it is. A PC without it answers `DNS_PROBE_FINISHED_NXDOMAIN` for the names it does not know, so a password link sent to that person does not open. Router: keep 192.168.1.205 out of the DHCP range.
5. **Office PC, shadow mode:** `Switch On IntelliBI Sign-in (shadow).bat`. Each application keeps its own login; an IntelliBI button appears beside it. Nobody can be locked out.
6. After a few working days of clean counts (`/api/sso/stats`), the Director decides about enforce mode (per application, `tools/enable_sso.py --mode enforce --apply`).

Details of each step follow.


1. **Address.** Like the other three portals, identity gets its own office address (suggested 192.168.1.205) and the name
   `id.intellibi.internal` in every PC's hosts file (the same one-click PC set-up that adds crm / ops / hr).
2. **Certificate.** `python tools/make_cert.py --host id.intellibi.internal --ip 192.168.1.205 --ca-dir <folder with intellibi_root_ca.crt/.key> --out certs`
   (same root CA, so PCs that already trust it need nothing new). SalesIntel must already serve HTTPS: its own one-click
   "Switch On HTTPS" step (config.yaml `tls.enabled: true`, then `redirect_http: true` once every PC trusts the root).
3. **Provision.** `python tools/provision.py --seed` creates the signing key, one secret per application
   (`credentials/app_secrets/<app>.secret`: copy each into that application's `credentials/sso_client.secret`),
   `config/identity_public.pem` (copy into each application's `config/`), reads the Employee Master and loads the matrix.
4. **Employee IDs and names on the Office PC:** `tools/map_employee_ids.py --root <folder>` then `--apply`;
   `tools/align_hr_names.py --db <hrintel.db>` then `--apply` (both back up first).
5. **Service.** Port 8640, Windows service/auto-start like the others, `data/identity.db` in the nightly backup.
6. **Per application, one at a time** (HRIntel and SalesIntel first, then OperationsIntel): one command each,
   `python tools/enable_sso.py --app hr --root <hrintel_app folder> --identity-url https://id.intellibi.internal --apply` and
   `python tools/enable_sso.py --app sales --root <counsellor_app folder> --identity-url https://id.intellibi.internal --apply`
   (dry run without `--apply`; the client secret is copied, never shown), then restart that application.
   * **Shadow mode (the start):** the application's own login keeps working exactly as today; a "Sign in with IntelliBI" button
     appears beside it and the header switcher shows for people who signed in that way. Every request is only *observed*:
     SalesIntel `GET /api/sso/stats` (Director) and HRIntel `GET /api/sso/stats` (Super Admin) count requests with a
     matching IntelliBI identity, own-login-only requests and mismatches. Nobody can be locked out.
   * **Enforce mode (after the Director is satisfied, a few working days later):** `--mode enforce --apply`, restart. From then
     on only the IntelliBI sign-in opens the application and one Logout ends every application.
   * **Rollback of one application:** `--off --apply`, restart: it is back to its own login in a minute (the previous
     `sso.json` is kept in the application's `_to_delete/`).
   * First sign-in creates the user: SalesIntel from the roster in `config/counsellors.json` (role counsellor, the name the
     reporting hierarchy already uses, no password of its own, kept in `data/sso_users.json`); HRIntel with the plain
     Employee role and no password of its own. Nobody receives an admin role this way.
7. **Director emergency login:** `--break-glass` (with `--mode enforce`) lets the people in `break_glass_ids` (default IBI-0001, the Director)
   use the application's own login in an emergency, e.g. while the identity service is down. Off by default; every use is logged.
8. **People who lose or gain access** (see the proposal, section 4): Harish, Rajneesh and Arshkhan lose their OperationsIntel
   login at the OperationsIntel cut-over; Harish and Saurabh gain SalesIntel; the nine HRIntel users are created with the plain
   Employee role on first sign-in. Each person sets one password from a one-time link given by the Director. Since 29-Dec-2026 the Director can make that link on HRIntel's Users page as well (Create Login, Send IntelliBI Setup Link, Reset IntelliBI Password): HRIntel asks this service with its client secret and the Director's own IntelliBI session (`/api/app/setup-link`, `/api/app/people-status`; setting `setup_link_apps`, default `[hr]`), this service checks that the person may manage access, and HRIntel hands out no password of its own while the IntelliBI sign-in is on. Deploy Identity before HRIntel.

## OperationsIntel (Phase 3)
Same command: `python tools/enable_sso.py --app ops --root <operations_app folder> --identity-url https://id.intellibi.internal --apply`
(shadow first; `--mode enforce` later; `--off` to roll back). OperationsIntel keeps its users and roles (Director / Operations
Coordinator / Counsellor come from `config/counsellors.json` by the login e-mail). The Director's shadow counts: `GET /api/sso/stats`.
At enforce, only people who hold OperationsIntel in the identity matrix get in: Director and Neha Tambole today. Harish, Rajneesh and
Arshkhan lose the OperationsIntel login at that moment (their logins stay in `config.yaml` but are refused). Someone added to the matrix later who has an
active record with an `employee_id` in `counsellors.json` gets an OperationsIntel user automatically at the first sign-in (kept in `data/sso_users.json`).

## Hardening (Phase 4)
* **Backup:** the identity service copies `data/identity.db` once a day (and at start) into `data/backups/`, newest 14 kept (`backup_keep`, `backup_folder` in config.yaml). Include that folder in the nightly backup.
* **Health:** `GET /healthz` shows people, enabled applications, days left on the certificate and the age of the last backup, with `*_warning` flags (nothing secret).
* **HTTPS:** HSTS is sent on HTTPS answers; cookies are Secure when `cookie_secure: true`.
* **Signing-key rotation** (yearly, or after any doubt): `python tools/rotate_keys.py --apply`, copy the new `config/identity_public.pem` to every application with `tools/enable_sso.py ... --apply`, restart them and the identity service, then `python tools/rotate_keys.py --retire-old --apply`. Nobody is signed out; applications accept both keys during the overlap.
* **Client secrets:** `python tools/provision.py --rotate` makes new secrets (then `enable_sso.py --apply` per application and restart).
* **Check the whole set-up in one command:** `python tools/check_setup.py --app sales=<folder> --app hr=<folder> --app ops=<folder>` (read only; OK / WARN / FAIL; a WARN for every application still in shadow mode and for every break-glass switch that is ON).
* **PlacementIntel and later applications:** `docs/NEW_APPLICATION_STANDARD.md`.

## Updating the Identity service (one-click, like the other apps)

The Identity service lives in its own GitHub repository (`IntelliBI_Identity_Automation`, branches dev -> main -> prod).
Both tools are in the `deploy` folder of the repository.

- **Dell:** double-click `deploy\Identity_Deploy_Dell.bat`. It checks the repository, refuses to commit any key / certificate / secret / database,
  runs the Identity tests (not the real-browser ones), shows a summary, asks **Y/N**, then pushes dev, main and prod.
  Ends with PUBLISHED / NOT PUBLISHED.
- **Office PC:** double-click `deploy\Identity_Deploy_OfficePC.bat` and click Yes. It backs up `config.yaml`, `credentials\`, `certs\`, `data\`
  to `C:\IntelliBI_Backups\Identity\<date_time>`, stops the service, pulls `origin/prod`, installs packages only if `requirements.txt` changed,
  starts the service and checks `/healthz`. If the service does not answer, the previous code is put back automatically.
  Ends with DEPLOYED / ROLLED BACK / ALREADY UP TO DATE / NOT DEPLOYED. `--check` shows what would change and changes nothing.
- **First time on a PC installed from the zip:** the folder is not yet a git repository. Stop the service, then
  `git init`, `git remote add origin <repo url>`, `git fetch origin`, `git checkout -f -B prod origin/prod`, start the service.
  After that only the .bat is needed.
- Never touched by an update (not in git): `config.yaml`, `credentials\`, `certs\`, `data\`, `logs\`, `config\sso.json`, `config\identity_public.pem`.

## PlacementIntel (added 30-Dec-2026)

PlacementIntel (https://placement.intellibi.internal) is the fourth application, last in the header after OperationsIntel. It is a Flask
application, so its copy of `sso_client.py` / `sso_switcher.py` / `intellibi_theme.py` (identical to ours, never edited) runs through a small
bridge (`placementintel/crm/sso_glue.py`, a2wsgi) in front of the CRM; the CRM keeps its own users and roles and finds the person by
**employee ID** (`users.employee_id`, set under Admin > Users or by the tool below).

On the Office PC, after PlacementIntel has been updated to the release with the IntelliBI sign-in:
1. Double-click `packaging\Switch On PlacementIntel Sign-in (shadow).bat`. It lists PlacementIntel in `config.yaml` (backed up), makes its client secret,
   restarts the identity service, ties each CRM user to an employee ID by company e-mail, lets the people who hold an active CRM user open
   PlacementIntel (`-NoGrant` skips that), switches PlacementIntel on in shadow mode, restarts the CRM and runs `check_setup.py`.
2. Users it could not match are listed: an administrator sets their Employee ID in PlacementIntel (Admin > Users > Edit).
3. Watch `/api/sso/stats` in PlacementIntel (Super Administrator / Administrator): `identity_matches` grows, `mismatch` stays 0.
4. The Director decides about enforce later: `python tools\enable_sso.py --app placement --root <PlacementIntel folder> --mode enforce --apply`.
Roll back: `python tools\enable_sso.py --app placement --root <PlacementIntel folder> --off --apply`, then restart the CRM.
Tools: `tools\placement_setup.py` (`list-on`, `map-users [--grant]`), both dry-run by default.
