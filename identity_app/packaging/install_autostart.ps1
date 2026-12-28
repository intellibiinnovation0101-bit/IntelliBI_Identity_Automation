# ===========================================================================
#  IntelliBI Identity Server - AUTOMATIC START-UP INSTALLER
#  The same method as SalesIntel, OperationsIntel and HRIntel (scheduled task running as SYSTEM, watchdog).
#  Run via "Install Auto-Start.bat" (asks for administrator permission) or by "Install IntelliBI Identity.bat".
#  Built-in Windows only. After it runs ONCE the identity service starts by itself at every boot (nobody has to
#  sign in), is restarted if it crashes or hangs, and is reachable from this PC at https://127.0.0.1:<port>/.
#  The office network reaches it only through the forward set up by "Setup Internal URL (Server).bat".
# ===========================================================================
$ErrorActionPreference = 'Stop'
[System.Net.ServicePointManager]::SecurityProtocol = [System.Net.SecurityProtocolType]::Tls12
$Here     = $PSScriptRoot
$Root     = Split-Path $Here -Parent
$Py       = Join-Path $Root '.venv\Scripts\python.exe'
$Watchdog = Join-Path $Here 'server_watchdog.ps1'
$TaskName = 'IntelliBI Identity Server'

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

Write-Host ''
Write-Host '=== IntelliBI Identity Server - automatic start-up setup ==='
Write-Host "    Folder: $Root"
if (-not (Test-Path $Py))       { throw "$Py was not found. Run 'Install IntelliBI Identity.bat' (it makes the Python environment)." }
if (-not (Test-Path $Watchdog)) { throw 'server_watchdog.ps1 was not found in this folder.' }
$Port   = Get-Port
$Scheme = if ((Test-Path (Join-Path $Root 'certs\identity.crt')) -and (Test-Path (Join-Path $Root 'certs\identity.key'))) { 'https' } else { 'http' }
if ($Scheme -eq 'http') { Write-Warning 'certs\identity.crt / identity.key are missing: the service would run WITHOUT HTTPS. Put the certificate files in place first.' }

Write-Host "[1/3] Checking nothing else is using port $Port ..."
foreach ($c in (Get-NetTCPConnection -LocalPort $Port -State Listen -ErrorAction SilentlyContinue)) {
    $pr = Get-CimInstance Win32_Process -Filter "ProcessId = $($c.OwningProcess)" -ErrorAction SilentlyContinue
    if ($pr -and "$($pr.CommandLine)" -notmatch 'identity_app') {
        throw "Port $Port is already used by '$($pr.Name)' (PID $($pr.ProcessId)). Change 'port:' in config.yaml (and the forward) or stop that program. Nothing was changed."
    }
}
Write-Host '      OK.'

Write-Host "[2/3] Registering start-up task '$TaskName' ..."
$action    = New-ScheduledTaskAction -Execute 'powershell.exe' `
                -Argument "-NoProfile -ExecutionPolicy Bypass -WindowStyle Hidden -File `"$Watchdog`"" -WorkingDirectory $Here
$tBoot  = New-ScheduledTaskTrigger -AtStartup
$tBoot.Delay = 'PT30S'
$tLogon = New-ScheduledTaskTrigger -AtLogOn
$tWatch = New-ScheduledTaskTrigger -Once -At ((Get-Date).AddMinutes(2)) -RepetitionInterval (New-TimeSpan -Minutes 5) -RepetitionDuration (New-TimeSpan -Days 3650)
$principal = New-ScheduledTaskPrincipal -UserId 'SYSTEM' -LogonType ServiceAccount -RunLevel Highest
$settings  = New-ScheduledTaskSettingsSet -ExecutionTimeLimit ([TimeSpan]::Zero) -RestartCount 999 -RestartInterval (New-TimeSpan -Minutes 1) `
                -MultipleInstances IgnoreNew -StartWhenAvailable -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries -Hidden -Priority 4
Unregister-ScheduledTask -TaskName $TaskName -Confirm:$false -ErrorAction SilentlyContinue
Register-ScheduledTask -TaskName $TaskName -Action $action -Trigger @($tBoot, $tLogon, $tWatch) -Principal $principal -Settings $settings `
    -Description 'Keeps the IntelliBI Identity (single sign-in) service running: starts at boot without login and restarts it if it crashes or hangs.' | Out-Null
$t = Get-ScheduledTask -TaskName $TaskName
Write-Host "      registered. Runs as: $($t.Principal.UserId)   Triggers: at boot (+30 s), at logon, every 5 min   Time limit: $($t.Settings.ExecutionTimeLimit)"

Write-Host '[3/3] Starting the service now ...'
[System.Net.ServicePointManager]::ServerCertificateValidationCallback = { $true }
Start-ScheduledTask -TaskName $TaskName
$up = $false; $body = ''
for ($i = 0; $i -lt 24; $i++) {
    Start-Sleep -Seconds 5
    try {
        $hb = Get-LocalBody "$Scheme`://127.0.0.1:$Port/healthz"
        if ($hb -match 'IntelliBI Identity') { $up = $true; $body = $hb; break }
    } catch {}
}
[System.Net.ServicePointManager]::ServerCertificateValidationCallback = $null
if ($up) { Write-Host "      OK - the identity service is UP: $body" }
else     { throw "The identity service is not answering after 2 minutes. Look at logs\identity_watchdog.log and logs\identity_server.log in $Root" }
Write-Host ''
Write-Host 'DONE. The identity service now starts by itself at every boot and is restarted if it stops.'
