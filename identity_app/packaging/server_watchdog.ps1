# ===========================================================================
#  IntelliBI Identity Server - WATCHDOG (supervisor)
#  The same supervisor as HRIntel's server_watchdog.ps1. Started at boot by the
#  "IntelliBI Identity Server" scheduled task (Install Auto-Start.bat). Runs
#  invisibly as SYSTEM. Starts identity (.venv\Scripts\python.exe run.py), restarts
#  it if it exits or stops answering (~2 min), writes logs\identity_watchdog.log
#  and logs\identity_server.log (rotated at 5 MB). It never changes the URL,
#  port, people or data of the identity service.
# ===========================================================================
$ErrorActionPreference = 'Continue'
[System.Net.ServicePointManager]::SecurityProtocol = [System.Net.SecurityProtocolType]::Tls12
# the local health check goes to 127.0.0.1 (the certificate is for id.intellibi.internal): accept it there only
[System.Net.ServicePointManager]::ServerCertificateValidationCallback = { $true }
$Here    = Split-Path -Parent $MyInvocation.MyCommand.Path
$Root    = Split-Path $Here -Parent                       # the identity_app folder
Set-Location $Root
$Py      = Join-Path $Root '.venv\Scripts\python.exe'
$Run     = Join-Path $Root 'run.py'
$LogDir  = Join-Path $Root 'logs'
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$WLog    = Join-Path $LogDir 'identity_watchdog.log'
$Hist    = Join-Path $LogDir 'identity_server.log'
$Out     = Join-Path $LogDir 'identity_server.out.log'
$Err     = Join-Path $LogDir 'identity_server.err.log'
$EmptyIn = Join-Path $LogDir 'stdin.empty'
if (-not (Test-Path $EmptyIn)) { New-Item -ItemType File -Path $EmptyIn -Force | Out-Null }

function Log([string]$m) { "$(Get-Date -Format 'yyyy-MM-dd HH:mm:ss') $m" | Add-Content -Path $WLog }
function Rotate([string]$p) {
    if ((Test-Path $p) -and ((Get-Item $p).Length -gt 5MB)) { Move-Item -Force $p ($p -replace '\.log$', '.prev.log') }
}
function Get-LocalBody([string]$url) {
    # Health check of the service on 127.0.0.1 (its certificate is for id.intellibi.internal, not for this address).
    # Windows' own curl.exe -k does this reliably; a PowerShell script-block certificate callback fails on a worker thread
    # ("no Runspace available") and made a healthy service look dead. Returns the answer text, or '' when nothing answered.
    $curl = Join-Path $env:SystemRoot 'System32\curl.exe'
    if (Test-Path $curl) {
        try { return ((& $curl -k -s -m 10 $url 2>$null) -join '') } catch { return '' }
    }
    try { return (Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 10).Content } catch { return '' }
}
function Get-Port {
    $port = 8640
    try {
        $cfg = Join-Path $Root 'config.yaml'
        if (Test-Path $cfg) {
            $v = & $Py -c "import yaml,sys; print((yaml.safe_load(open(r'$cfg')) or {}).get('port', 8640))" 2>$null
            if ($LASTEXITCODE -eq 0 -and "$v".Trim() -match '^\d+$') { $port = [int]"$v".Trim() }
        }
    } catch {}
    return $port
}
function Get-Scheme {
    if ((Test-Path (Join-Path $Root 'certs\identity.crt')) -and (Test-Path (Join-Path $Root 'certs\identity.key'))) { return 'https' }
    return 'http'
}
# identity server processes of this folder (not other Python programs)
function Server-Procs {
    @(Get-CimInstance Win32_Process -Filter "Name = 'python.exe'" -ErrorAction SilentlyContinue |
      Where-Object { "$($_.CommandLine)" -like '*identity_app*run.py*' })
}
function Port-Listening([int]$port) { [bool](Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue) }
function Stop-ServerTree {
    foreach ($pr in (Server-Procs)) { try { Stop-Process -Id $pr.ProcessId -Force -ErrorAction SilentlyContinue } catch {} }
    Start-Sleep -Seconds 2
}

$Port   = Get-Port
$Health = (Get-Scheme) + "://127.0.0.1:$Port/healthz"
Log "watchdog started (pid $PID) folder=$Root port=$Port"

while ($true) {
    Rotate $WLog; Rotate $Hist
    foreach ($f in @($Out, $Err)) {
        if (Test-Path $f) {
            try { Get-Content $f | Add-Content -Path $Hist } catch {}
            Remove-Item $f -Force -ErrorAction SilentlyContinue
        }
    }
    $p = $null
    $existing = Server-Procs
    if ($existing.Count -gt 0 -and (Port-Listening $Port)) {
        Log "found a running identity service listening on $Port (pid $($existing[0].ProcessId)); supervising it"
    } else {
        if ($existing.Count -gt 0) {
            Log "found $($existing.Count) stale identity process(es) NOT listening on $Port - stopping them"
            Stop-ServerTree
        }
        if (-not (Test-Path $Py) -or -not (Test-Path $Run)) {
            Log "ERROR: $Py or $Run not found - retrying in 60 s"
            Start-Sleep -Seconds 60
            continue
        }
        Log 'starting the identity service'
        try {
            $p = Start-Process -FilePath $Py -ArgumentList "`"$Run`"" -WorkingDirectory $Root -WindowStyle Hidden -PassThru `
                    -RedirectStandardInput $EmptyIn -RedirectStandardOutput $Out -RedirectStandardError $Err
            Log "identity service started (pid $($p.Id))"
        } catch {
            Log "ERROR: could not start the identity service: $($_.Exception.Message) - retrying in 30 s"
            Start-Sleep -Seconds 30
            continue
        }
    }
    $started = Get-Date
    $fails   = 0
    $reason  = ''
    while ($true) {
        Start-Sleep -Seconds 15
        if ((Server-Procs).Count -eq 0) { $reason = 'process exited'; break }
        if (((Get-Date) - $started).TotalSeconds -lt 90) { continue }
        try {
            $hb = Get-LocalBody $Health
            if ($hb -match 'IntelliBI Identity') { $fails = 0 } else { $fails++ }
        } catch { $fails++ }
        if ($fails -ge 8) { $reason = 'unresponsive for ~2 min'; break }
    }
    $code = 'n/a'
    try { if ($p -and $p.HasExited) { $code = $p.ExitCode } } catch {}
    $ran = [int]((Get-Date) - $started).TotalSeconds
    Log "identity service stopped ($reason, exit code $code, ran ${ran}s) - restarting in 10 s"
    Stop-ServerTree
    Start-Sleep -Seconds 10
}
