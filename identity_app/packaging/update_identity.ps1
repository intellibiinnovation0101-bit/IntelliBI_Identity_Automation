# ===========================================================================
#  IntelliBI Identity Server - UPDATE on the Office PC  (run via "Update Identity.bat")
#  Same routine as SalesIntel's Update Server:
#    1. stop the Identity service completely,
#    2. git fetch + reset the repository to the latest origin/prod
#       (the very first time it also turns the unzipped folder into the git repository),
#    3. install new Python packages only if requirements.txt changed,
#    4. start the service again and check that it answers.
#  Never touched (untracked / ignored): config.yaml, credentials\, certs\, data\, logs\, config\sso.json,
#  config\identity_public.pem - the people, passwords, certificate and SSO settings stay as they are.
#  If anything fails after the stop, the service is started again. Must run as Administrator.
# ===========================================================================
param(
    [string]$Branch  = 'prod',
    [string]$RepoUrl = 'https://github.com/intellibiinnovation0101-bit/IntelliBI_Identity_Automation.git'
)
$ErrorActionPreference = 'Continue'
$env:GIT_ASK_YESNO = 'false'
$env:GIT_TERMINAL_PROMPT = '0'
$Here     = $PSScriptRoot
$App      = Split-Path $Here -Parent                      # ...\identity_app
$Repo     = Split-Path $App -Parent                       # ...\IntelliBI_Identity_Automation (the git repository)
$Py       = Join-Path $App '.venv\Scripts\python.exe'
$Req      = Join-Path $App 'requirements.txt'
$TaskName = 'IntelliBI Identity Server'

function Is-Admin {
    $id = [Security.Principal.WindowsIdentity]::GetCurrent()
    (New-Object Security.Principal.WindowsPrincipal $id).IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}
function Git-Run([string[]]$GitArgs) {
    $out = & cmd.exe /c "git -c safe.directory=* -C `"$Repo`" $($GitArgs -join ' ') 2>&1"
    return @{ code = $LASTEXITCODE; out = ($out -join "`n") }
}
function Get-Port {
    $port = 8640
    $cfg = Join-Path $App 'config.yaml'
    if (Test-Path $cfg) {
        $m = Select-String -Path $cfg -Pattern '^\s*port\s*:\s*(\d+)' | Select-Object -First 1
        if ($m) { $port = [int]$m.Matches[0].Groups[1].Value }
    }
    return $port
}
function Get-LocalBody([string]$url) {
    $curl = Join-Path $env:SystemRoot 'System32\curl.exe'
    if (Test-Path $curl) { try { return ((& $curl -k -s -m 10 $url 2>$null) -join '') } catch { return '' } }
    try { return (Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 10).Content } catch { return '' }
}
function Stop-Identity {
    Stop-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    Get-CimInstance Win32_Process -ErrorAction SilentlyContinue |
        Where-Object { $_.CommandLine -and $_.CommandLine -like "*$App*" -and ($_.Name -like 'python*' -or $_.CommandLine -like '*server_watchdog*') } |
        ForEach-Object { Stop-Process -Id $_.ProcessId -Force -ErrorAction SilentlyContinue }
    $port = Get-Port
    for ($i = 0; $i -lt 20; $i++) {
        if (-not (Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)) { return $true }
        Start-Sleep -Seconds 1
    }
    return $false
}
function Start-Identity {
    Start-ScheduledTask -TaskName $TaskName -ErrorAction SilentlyContinue
    $url = "https://127.0.0.1:$(Get-Port)/healthz"
    for ($i = 0; $i -lt 45; $i++) {
        Start-Sleep -Seconds 2
        $b = Get-LocalBody $url
        if ($b -match 'IntelliBI Identity') { return $b }
    }
    return ''
}
function Fail([string]$msg, [bool]$restart) {
    Write-Host ""
    Write-Host "NOT UPDATED: $msg" -ForegroundColor Red
    if ($restart) { Write-Host "Starting the service again ..."; $b = Start-Identity; if ($b) { Write-Host "Service is running again (old code)." -ForegroundColor Yellow } else { Write-Host "Service did NOT answer - check logs\identity_watchdog.log" -ForegroundColor Red } }
    exit 1
}

Write-Host "=== IntelliBI Identity - update ===" -ForegroundColor Cyan
if (-not (Is-Admin)) { Fail "Run as Administrator (right-click the .bat > Run as administrator)." $false }
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { Fail "git is not installed on this PC." $false }
if (-not (Test-Path $Py)) { Fail "Identity is not installed here ($Py is missing). Run 'Install IntelliBI Identity.bat' first." $false }

Write-Host "[1/4] Stopping the Identity service ..."
if (-not (Stop-Identity)) { Fail "the service did not stop (port still in use)." $true }

Write-Host "[2/4] Getting the latest code ($Branch) ..."
$reqBefore = if (Test-Path $Req) { (Get-FileHash $Req -Algorithm SHA256).Hash } else { '' }
if (-not (Test-Path (Join-Path $Repo '.git'))) {
    Write-Host "      first time: turning this folder into the git repository"
    $r = Git-Run @('init');                                   if ($r.code -ne 0) { Fail "git init failed: $($r.out)" $true }
    $r = Git-Run @('remote','add','origin',"`"$RepoUrl`"");  if ($r.code -ne 0) { Fail "git remote add failed: $($r.out)" $true }
}
$r = Git-Run @('fetch','origin');                             if ($r.code -ne 0) { Fail "git fetch failed (is the Office PC signed in to GitHub?): $($r.out)" $true }
$r = Git-Run @('rev-parse','--verify',"origin/$Branch");      if ($r.code -ne 0) { Fail "origin/$Branch does not exist yet - run push_all.ps1 on the Dell first." $true }
$r = Git-Run @('checkout','-f','-B',$Branch,"origin/$Branch"); if ($r.code -ne 0) { Fail "git checkout failed: $($r.out)" $true }
$r = Git-Run @('reset','--hard',"origin/$Branch");            if ($r.code -ne 0) { Fail "git reset failed: $($r.out)" $true }
$head = (Git-Run @('log','-1','--oneline')).out
Write-Host "      now at: $head"

Write-Host "[3/4] Python packages ..."
$reqAfter = if (Test-Path $Req) { (Get-FileHash $Req -Algorithm SHA256).Hash } else { '' }
if ($reqAfter -ne $reqBefore) {
    & $Py -m pip install -r $Req
    if ($LASTEXITCODE -ne 0) { Fail "pip install failed." $true }
} else { Write-Host "      unchanged" }

Write-Host "[4/4] Starting the Identity service ..."
$b = Start-Identity
if (-not $b) { Fail "the service did not answer after the update - check logs\identity_watchdog.log and logs\identity_server.err.log" $false }
Write-Host ""
Write-Host "UPDATED and running. $head" -ForegroundColor Green
Write-Host "Health: $b"
exit 0
