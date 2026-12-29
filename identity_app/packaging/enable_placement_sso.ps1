# ===========================================================================
#  IntelliBI Sign-in - SWITCH ON FOR PLACEMENTINTEL, SHADOW MODE (Office PC)      (30-Dec-2026)
#  Shadow mode = PlacementIntel keeps its own login exactly as today; a "Sign in with IntelliBI" button appears beside it and the
#  IntelliBI header (HRIntel | ... | PlacementIntel, last) appears for people signed in through IntelliBI. Nobody can be locked out.
#  Enforce mode is a separate, later decision:  tools\enable_sso.py --app placement --root <folder> --mode enforce --apply
#  Run AFTER: the identity service is installed, and PlacementIntel has been updated (PlacementIntel_Pull_OfficePC) to the
#  release that contains the IntelliBI sign-in (it installs the three new Python packages by itself).
#  What it does, in order (each step says what it did; nothing secret is ever printed):
#    1. lists PlacementIntel as an application in the identity service (config.yaml, backed up first)
#    2. creates PlacementIntel's client secret (tools\provision.py) and restarts the identity service
#    3. ties each CRM user to an employee ID by company e-mail (users nobody matches are listed for an administrator), and - unless
#       -NoGrant - lets exactly the people who hold an active CRM user open PlacementIntel in IntelliBI
#    4. writes config\sso.json + the public key + the client secret into the PlacementIntel folder (shadow)
#    5. restarts the CRM (its keep-running task starts it again within 5 minutes; this script starts it at once)
#    6. checks the whole set-up (tools\check_setup.py)
#  Roll back:  python tools\enable_sso.py --app placement --root <PlacementIntel folder> --off --apply   (and restart the CRM)
#  Only looks, changes nothing:  -Check
# ===========================================================================
param([string]$PlacementRoot = '', [string]$IdentityUrl = 'https://id.intellibi.internal', [switch]$NoGrant, [switch]$Check)
$ErrorActionPreference = 'Stop'
$Here = $PSScriptRoot
$Root = Split-Path $Here -Parent
$Py   = Join-Path $Root '.venv\Scripts\python.exe'
$Parent = Split-Path (Split-Path $Root -Parent) -Parent
if (-not (Test-Path $Py)) { throw "$Py not found - run 'Install IntelliBI Identity.bat' first." }

$cands = @()
if ($PlacementRoot) { $cands += $PlacementRoot }
$cands += @((Join-Path $Parent 'IntelliBI_Placement_Automation'), (Join-Path $env:USERPROFILE 'PycharmProjects\IntelliBI_Placement_Automation'),
            'C:\Users\pc\PycharmProjects\IntelliBI_Placement_Automation', (Join-Path $env:USERPROFILE 'Documents\IntelliBI Automation\IntelliBI_Placement_Automation'))
$Pl = ''
foreach ($c in $cands) { if ($c -and (Test-Path (Join-Path $c 'placementintel\crm\sso_glue.py'))) { $Pl = $c; break } }
Write-Host '=== IntelliBI Sign-in - PlacementIntel, shadow mode ===' -ForegroundColor Green
if (-not $Pl) {
    Write-Host '    PlacementIntel folder: (not found, or it has not been updated yet to the release with the IntelliBI sign-in)' -ForegroundColor Yellow
    Write-Host '    Update PlacementIntel first (PlacementIntel_Pull_OfficePC), or run this again with  -PlacementRoot "<its folder>".'
    Write-Host '    If PlacementIntel runs on ANOTHER PC than this one: run steps 1-2 here, then copy config\sso.json, config\identity_public.pem and credentials\sso_client.secret (made by'
    Write-Host '    "tools\enable_sso.py --app placement --root <any empty folder> --apply") to that PC''s PlacementIntel config\ and credentials\ folders.'
    throw 'PlacementIntel folder not found. Nothing was changed.'
}
Write-Host "    PlacementIntel: $Pl"
$Task = 'IntelliBI Identity Server'

if (-not $Check) {
    Write-Host ''; Write-Host '[1] Listing PlacementIntel in the identity service ...' -ForegroundColor Cyan
    & $Py (Join-Path $Here '..\tools\placement_setup.py') list-on --apply
    if ($LASTEXITCODE) { throw 'Could not list PlacementIntel in config.yaml (see above). Nothing else was changed.' }

    Write-Host ''; Write-Host '[2] PlacementIntel client secret, then restarting the identity service ...' -ForegroundColor Cyan
    & $Py (Join-Path $Here '..\tools\provision.py')
    if ($LASTEXITCODE) { throw 'provision failed (see above).' }
    Stop-ScheduledTask -TaskName $Task -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 3
    Start-ScheduledTask -TaskName $Task -ErrorAction SilentlyContinue
    Start-Sleep -Seconds 12

    Write-Host ''; Write-Host '[3] Tying the CRM users to employee IDs (by company e-mail) ...' -ForegroundColor Cyan
    $m = @((Join-Path $Here '..\tools\placement_setup.py'), 'map-users', '--placement-root', $Pl, '--apply')
    if (-not $NoGrant) { $m += '--grant' }
    & $Py @m
    if ($LASTEXITCODE) { Write-Host '    (the users were not tied yet: start the updated CRM once, then run this again)' -ForegroundColor Yellow }

    Write-Host ''; Write-Host '[4] Switching PlacementIntel on (shadow) ...' -ForegroundColor Cyan
    & $Py (Join-Path $Here '..\tools\enable_sso.py') --app placement --root $Pl --identity-url $IdentityUrl --apply
    if ($LASTEXITCODE) { throw 'enable_sso failed for placement (see above).' }

    Write-Host ''; Write-Host '[5] Restarting the CRM ...' -ForegroundColor Cyan
    Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" -ErrorAction SilentlyContinue | Where-Object { "$($_.CommandLine)" -match 'serve_entry\.py' -and "$($_.CommandLine)" -match 'crm' } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Seconds 3
    $keep = Join-Path $Pl 'Keep CRM Running.bat'
    if (Test-Path $keep) { Start-Process -FilePath $keep -WorkingDirectory $Pl -WindowStyle Hidden }
    Start-Sleep -Seconds 40
}

Write-Host ''; Write-Host '[6] Checking ...' -ForegroundColor Cyan
& $Py (Join-Path $Here '..\tools\check_setup.py') --app "placement=$Pl"
Write-Host ''
Write-Host 'Shadow mode is on where the lines above say so. WARN lines about "shadow" are expected.'
Write-Host 'Watch the counts in PlacementIntel:  Admin > (Director)  /api/sso/stats   - identity_matches should grow, mismatch should stay 0.'
Write-Host 'People who still have no employee ID: Admin > Users > Edit > IntelliBI employee ID.'
