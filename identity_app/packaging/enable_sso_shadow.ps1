# ===========================================================================
#  IntelliBI Sign-in - SWITCH ON IN SHADOW MODE (Office PC), for HRIntel, SalesIntel and OperationsIntel
#  Shadow mode = every application keeps its own login exactly as today; an "IntelliBI" button appears beside it.
#  Nobody can be locked out. Enforce mode is a separate, later decision (tools\enable_sso.py --mode enforce).
#  Run AFTER: the identity service is installed ("Install IntelliBI Identity.bat") and the three applications have been
#  updated to the release that contains the IntelliBI sign-in.
#  Per application, only if its folder is found (override with -SalesRoot / -OpsRoot / -HrRoot):
#    * adds the employee IDs to the live logins (map_employee_ids; backed up first)
#    * writes config\sso.json + the public key + the client secret into the application (the secret is never shown)
#    * restarts the application (its watchdog starts it again in ~15 s)
#  Roll back one application:  python tools\enable_sso.py --app <sales|ops|hr> --root <folder> --off --apply
# ===========================================================================
param([string]$SalesRoot = '', [string]$OpsRoot = '', [string]$HrRoot = '', [string]$IdentityUrl = 'https://id.intellibi.internal', [switch]$Check)
$ErrorActionPreference = 'Stop'
$Here = $PSScriptRoot
$Root = Split-Path $Here -Parent
$Py   = Join-Path $Root '.venv\Scripts\python.exe'
$Parent = Split-Path (Split-Path $Root -Parent) -Parent
if (-not (Test-Path $Py)) { throw "$Py not found - run 'Install IntelliBI Identity.bat' first." }

function Pick([string]$given, [string[]]$cands, [string]$marker) {
    if ($given) { return $given }
    foreach ($c in $cands) { if (Test-Path (Join-Path $c $marker)) { return $c } }
    return ''
}
$Hr    = Pick $HrRoot @((Join-Path $Parent 'IntelliBI_HR_Automation\hrintel_app')) 'hrintel\server.py'
$Sales = Pick $SalesRoot @((Join-Path $Parent 'IntelliBI_Sales_Automation\counsellor_app\packaging\dist\Server')) 'config.yaml'
$Ops   = Pick $OpsRoot @((Join-Path $Parent 'IntelliBI_Operations_Automation\operations_app\packaging\dist\Server')) 'config.yaml'
Write-Host '=== IntelliBI Sign-in - shadow mode ===' -ForegroundColor Green
Write-Host "    HRIntel: $(if ($Hr) { $Hr } else { '(not found)' })"
Write-Host "    SalesIntel: $(if ($Sales) { $Sales } else { '(not found)' })"
Write-Host "    OperationsIntel: $(if ($Ops) { $Ops } else { '(not found)' })"

if (-not $Check) {
    $mapArgs = @((Join-Path $Here '..\tools\map_employee_ids.py'), '--root', $Parent, '--apply')
    if ($Sales) { $mapArgs += @('--sales-config', (Join-Path $Sales 'config.yaml')) }
    if ($Ops)   { $mapArgs += @('--ops-config', (Join-Path $Ops 'config.yaml')) }
    Write-Host ''; Write-Host '[1] Employee IDs on the live logins ...' -ForegroundColor Cyan
    & $Py @mapArgs
    if ($LASTEXITCODE) { throw 'map_employee_ids failed (see above). Nothing was switched on.' }

    foreach ($x in @(@('hr', $Hr), @('sales', $Sales), @('ops', $Ops))) {
        if (-not $x[1]) { continue }
        Write-Host ''; Write-Host ("[2] Switch on " + $x[0] + " (shadow) ...") -ForegroundColor Cyan
        & $Py (Join-Path $Here '..\tools\enable_sso.py') --app $x[0] --root $x[1] --identity-url $IdentityUrl --apply
        if ($LASTEXITCODE) { throw "enable_sso failed for $($x[0]) (see above)." }
    }

    Write-Host ''; Write-Host '[3] Restarting the applications (their watchdogs start them again) ...' -ForegroundColor Cyan
    if ($Hr)    { Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" | Where-Object { "$($_.CommandLine)" -like '*hrintel_app*run.py*' -and "$($_.CommandLine)" -notlike '*--demo*' } | ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue } }
    if ($Sales) { Get-Process -Name 'IntelliBICounsellorServer' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue }
    if ($Ops)   { Get-Process -Name 'IntelliBIOperationsServer' -ErrorAction SilentlyContinue | Stop-Process -Force -ErrorAction SilentlyContinue }
    Start-Sleep -Seconds 45
}

Write-Host ''; Write-Host '[4] Checking ...' -ForegroundColor Cyan
$ca = @()
if ($Sales) { $ca += @('--app', "sales=$Sales") }
if ($Ops)   { $ca += @('--app', "ops=$Ops") }
if ($Hr)    { $ca += @('--app', "hr=$Hr") }
& $Py (Join-Path $Here '..\tools\check_setup.py') @ca
Write-Host ''
Write-Host 'Shadow mode is on where the lines above say so. WARN lines about "shadow" are expected. Watch the counts: /api/sso/stats (Director) in each application.'
