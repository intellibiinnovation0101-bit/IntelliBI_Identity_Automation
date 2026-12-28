# ===========================================================================
#  IntelliBI Identity Server - Office PC deployment  (run via deploy\Identity_Deploy_OfficePC.bat)
#    1. pre-checks,
#    2. back up the private files (config.yaml, credentials, certs, data) to C:\IntelliBI_Backups\Identity\<date_time>,
#    3. stop the Identity service,
#    4. git fetch + reset to the latest origin/prod (the very first time this also turns the unzipped folder into the repository),
#    5. install Python packages only if requirements.txt changed,
#    6. start the service and check that it answers; if it does not, the previous code is put back and started.
#  Never touched (not in git): config.yaml, credentials\, certs\, data\, logs\, config\sso.json, config\identity_public.pem.
#  -CheckOnly shows what would change and changes nothing.   Must run as Administrator.
# ===========================================================================
param(
    [string]$Branch  = 'prod',
    [string]$RepoUrl = 'https://github.com/intellibiinnovation0101-bit/IntelliBI_Identity_Automation.git',
    [switch]$CheckOnly,
    [switch]$check
)
if ($check) { $CheckOnly = $true }
$ErrorActionPreference = 'Continue'
$env:GIT_ASK_YESNO = 'false'
$env:GIT_TERMINAL_PROMPT = '0'
$Here     = $PSScriptRoot
$App      = Split-Path $Here -Parent                      # ...\identity_app
$Repo     = Split-Path $App -Parent                       # ...\IntelliBI_Identity_Automation (the git repository)
$Py       = Join-Path $App '.venv\Scripts\python.exe'
$Req      = Join-Path $App 'requirements.txt'
$TaskName = 'IntelliBI Identity Server'
$BackRoot = 'C:\IntelliBI_Backups\Identity'
$stampNow = Get-Date -Format 'yyyyMMdd_HHmmss'
$LogDir   = Join-Path $BackRoot 'logs'
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$Log      = Join-Path $LogDir "office_$stampNow.log"
try { Start-Transcript -Path $Log | Out-Null } catch {}
$t0 = Get-Date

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
function Finish([string]$state, [string]$detail) {
    # state: DEPLOYED / ROLLED BACK / ALREADY UP TO DATE / NOT DEPLOYED / CHECK ONLY
    $secs = [int]((Get-Date) - $t0).TotalSeconds
    $col = switch ($state) { 'DEPLOYED' { 'Green' } 'ALREADY UP TO DATE' { 'Green' } 'CHECK ONLY' { 'Cyan' } default { 'Red' } }
    Write-Host ""
    Write-Host ("=" * 78)
    Write-Host "  $state" -ForegroundColor $col
    Write-Host "  $detail"
    Write-Host "  ($secs s - log: $Log)"
    Write-Host ("=" * 78)
    try { Stop-Transcript | Out-Null } catch {}
    if ($state -in @('DEPLOYED','ALREADY UP TO DATE','CHECK ONLY')) { exit 0 } else { exit 1 }
}

Write-Host ("=" * 78)
Write-Host "  IntelliBI Identity deployment - Office PC" -ForegroundColor Cyan
Write-Host ("  {0}" -f (Get-Date -Format 'dd-MMM-yyyy HH:mm:ss'))
Write-Host ("=" * 78)

Write-Host "`n[1/6] Pre-checks"
if (-not (Is-Admin)) { Finish 'NOT DEPLOYED' "Run as Administrator (the .bat asks for it)." }
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { Finish 'NOT DEPLOYED' "git is not installed on this PC." }
if (-not (Test-Path $Py)) { Finish 'NOT DEPLOYED' "Identity is not installed here ($Py is missing). Run 'Install IntelliBI Identity.bat' first." }
$isRepo = Test-Path (Join-Path $Repo '.git')
$r = if ($isRepo) { Git-Run @('rev-parse','HEAD') } else { @{ code = 1; out = '' } }
$prev = if ($r.code -eq 0) { $r.out.Trim() } else { '' }
if (-not $isRepo) {
    Write-Host "      first time: this folder is not a git repository yet (it will become one)"
    $null = Git-Run @('init'); $null = Git-Run @('remote','add','origin',"`"$RepoUrl`"")
}
$r = Git-Run @('fetch','origin');                        if ($r.code -ne 0) { Finish 'NOT DEPLOYED' "git fetch failed (is this PC signed in to GitHub?): $($r.out)" }
$r = Git-Run @('rev-parse','--verify',"origin/$Branch"); if ($r.code -ne 0) { Finish 'NOT DEPLOYED' "origin/$Branch does not exist yet - run Identity_Deploy_Dell.bat on the Dell first." }
$new = $r.out.Trim()
$newLine = (Git-Run @('log','-1','--oneline',"origin/$Branch")).out
Write-Host "      latest release : $newLine"
if ($prev) { Write-Host "      installed now  : $((Git-Run @('log','-1','--oneline')).out)" } else { Write-Host "      installed now  : (not under git yet)" }
if ($prev -and $prev -eq $new) {
    $dirty = (Git-Run @('status','--porcelain','--untracked-files=no')).out
    if (-not $dirty) { Finish 'ALREADY UP TO DATE' "This PC already has: $newLine" }
}
if ($CheckOnly) {
    if ($prev) { Write-Host "`n      changes coming:"; (Git-Run @('diff','--stat',"$prev","origin/$Branch")).out -split "`n" | ForEach-Object { Write-Host "        $_" } }
    Finish 'CHECK ONLY' "Nothing was changed. Would install: $newLine"
}

Write-Host "`n[2/6] Backing up the private files"
$bk = Join-Path $BackRoot $stampNow
New-Item -ItemType Directory -Force -Path $bk | Out-Null
foreach ($n in @('config.yaml','credentials','certs','data','config\sso.json','config\identity_public.pem')) {
    $src = Join-Path $App $n
    if (Test-Path $src) {
        $dst = Join-Path $bk $n
        New-Item -ItemType Directory -Force -Path (Split-Path $dst -Parent) | Out-Null
        Copy-Item $src $dst -Recurse -Force -ErrorAction SilentlyContinue
    }
}
Write-Host "      saved to $bk"
# keep the newest 10 backups
Get-ChildItem $BackRoot -Directory | Where-Object { $_.Name -match '^\d{8}_\d{6}$' } | Sort-Object Name -Descending | Select-Object -Skip 10 | ForEach-Object { Remove-Item $_.FullName -Recurse -Force -ErrorAction SilentlyContinue }

Write-Host "`n[3/6] Stopping the Identity service"
if (-not (Stop-Identity)) { $null = Start-Identity; Finish 'NOT DEPLOYED' "the service did not stop (port still in use); it was started again unchanged." }

Write-Host "`n[4/6] Getting the latest code ($Branch)"
$reqBefore = if (Test-Path $Req) { (Get-FileHash $Req -Algorithm SHA256).Hash } else { '' }
$r = Git-Run @('checkout','-f','-B',$Branch,"origin/$Branch"); $okGit = ($r.code -eq 0)
if ($okGit) { $r = Git-Run @('reset','--hard',"origin/$Branch"); $okGit = ($r.code -eq 0) }
if (-not $okGit) {
    $b = Start-Identity
    Finish 'NOT DEPLOYED' "git could not update the files: $($r.out). The service was started again ($(if ($b) {'it answers'} else {'it does NOT answer - see logs'}))."
}
Write-Host "      now at: $newLine"

Write-Host "`n[5/6] Python packages"
$reqAfter = if (Test-Path $Req) { (Get-FileHash $Req -Algorithm SHA256).Hash } else { '' }
$pipOk = $true
if ($reqAfter -ne $reqBefore) { & $Py -m pip install -r $Req; $pipOk = ($LASTEXITCODE -eq 0) } else { Write-Host "      unchanged" }

Write-Host "`n[6/6] Starting the Identity service and checking it"
$b = ''
if ($pipOk) { $b = Start-Identity }
if ($b) {
    Write-Host "      health: $b"
    Finish 'DEPLOYED' "Identity is running: $newLine"
}
# it did not come up: put the previous code back
if ($prev) {
    Write-Host "      the service did not answer - putting the previous version back ..." -ForegroundColor Yellow
    $null = Stop-Identity
    $null = Git-Run @('reset','--hard',$prev)
    $b2 = Start-Identity
    if ($b2) { Finish 'ROLLED BACK' "The new version did not start$(if (-not $pipOk) {' (package install failed)'}), the previous one is running again ($prev). Send me the log." }
    Finish 'NOT DEPLOYED' "The new version did not start and the previous one did not answer either. Check $App\logs\identity_server.err.log. Backup of your private files: $bk"
}
Finish 'NOT DEPLOYED' "The service did not answer after the first-time switch to git. Check $App\logs\identity_server.err.log. Backup of your private files: $bk"
