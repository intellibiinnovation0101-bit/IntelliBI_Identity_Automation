# ===========================================================================
#  IntelliBI Identity - INTERNAL URL  https://id.intellibi.internal  (SERVER PC)
#  The same method as HRIntel's setup_internal_url.ps1 (which is the same as OperationsIntel's), for the identity
#  (single sign-in) service. Run via "Setup Internal URL (Server).bat" (asks for administrator permission).
#  Built-in Windows only. Identity gets its OWN office IP address on this PC (default 192.168.1.205) and only port
#  443 of THAT address is forwarded to the identity service (HTTPS on 127.0.0.1:8640). Nothing else is touched.
#
#  Before running: the identity service is running with HTTPS (certs\identity.crt + identity.key, made on the Dell
#  with the IntelliBI Internal Root CA) and certs\intellibi_root_ca.crt is present.
#
#  What it sets up (permanent - survives restarts and reboots):
#    1. A second fixed IP address on this PC's office network adapter (SkipAsSource: this PC keeps using its own
#       address for everything it sends - SalesIntel, OperationsIntel, HRIntel, Google, e-mail are unaffected).
#    2. Port 443 of that address -> 127.0.0.1:8640.
#    3. Firewall: TCP 443 on that address, ONLY from the office network (local subnet).
#    4. This PC trusts the IntelliBI Internal Root CA and resolves id.intellibi.internal to that address.
#    5. Checks: https://id.intellibi.internal/ is the identity service with a valid certificate, SalesIntel,
#       OperationsIntel and HRIntel still answer, and all of it again after the IP Helper service restarts.
#       If any check fails, everything this script added is removed again automatically.
#  The other applications' settings (forwards, firewall rules, hosts lines) are never changed or removed.
#  Undo:  powershell -ExecutionPolicy Bypass -File setup_internal_url.ps1 -Remove
# ===========================================================================
param([switch]$Remove, [string]$HostName = 'id.intellibi.internal', [string]$Ip = '',
      [string]$SalesHost = 'crm.intellibi.internal', [string]$OpsHost = 'ops.intellibi.internal', [string]$HrHost = 'hr.intellibi.internal',
      [switch]$NoRestartTest)
$ErrorActionPreference = 'Stop'
[System.Net.ServicePointManager]::SecurityProtocol = [System.Net.SecurityProtocolType]::Tls12
$Here      = $PSScriptRoot
$Root      = Split-Path $Here -Parent                              # the identity_app folder
$Py        = Join-Path $Root '.venv\Scripts\python.exe'
$RuleName  = 'IntelliBI Identity (HTTPS 443, office network only)'
$Tag       = '# IntelliBI Identity'
$HostsFile = Join-Path $env:SystemRoot 'System32\drivers\etc\hosts'
New-Item -ItemType Directory -Force (Join-Path $Root 'logs') | Out-Null
$StateFile = Join-Path $Root 'logs\internal_url_state.json'
$LogFile   = Join-Path $Root 'logs\setup_internal_url.log'
$RootCa    = Join-Path $Root 'certs\intellibi_root_ca.crt'

function Log([string]$m, [string]$color = '') {
    $line = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss') + '  ' + $m
    try { Add-Content -Path $LogFile -Value $line -Encoding ASCII } catch {}
    if ($color) { Write-Host $m -ForegroundColor $color } else { Write-Host $m }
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

function Get-Health([string]$url, [bool]$AnyCert = $false) {
    # -> @{ok; app; version; json; error}. An https URL is checked with full certificate validation (Windows store)
    # unless $AnyCert (only for 127.0.0.1, whose name is not in the certificate).
    try {
        if ($AnyCert) { $content = Get-LocalBody $url; if (-not $content) { throw "no answer from $url" } }
        else          { $content = (Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 10).Content }
        $j = $null
        try { $j = $content | ConvertFrom-Json } catch {}
        $app = ''; $ver = ''
        if ($j) { $app = [string]$j.app; $ver = [string]$j.version }
        return @{ ok = $true; app = $app; version = $ver; json = $j; error = '' }
    } catch {
        return @{ ok = $false; app = ''; version = ''; json = $null; error = $_.Exception.Message }
    } finally {
        if ($AnyCert) { [System.Net.ServicePointManager]::ServerCertificateValidationCallback = $null }
    }
}
function Test-IsId($h)    { return ($h.ok -and $h.app -eq 'IntelliBI Identity') }
function Test-IsHR($h)    { return ($h.ok -and $h.app -eq 'HRIntel') }
function Test-IsOps($h)   { return ($h.ok -and $h.app -like '*OperationsIntel*') }
function Test-IsSales($h) { return ($h.ok -and -not ($h.app -like '*OperationsIntel*') -and $h.app -ne 'HRIntel' -and $h.app -ne 'IntelliBI Identity') }

function Write-HostsText([string]$text, [bool]$append) {
    # written with .NET and retried (SalesIntel 25-Nov-2026: an antivirus hosts-file guard can hold the file open)
    $fi = Get-Item -LiteralPath $HostsFile -Force -ErrorAction SilentlyContinue
    if ($fi -and $fi.IsReadOnly) { $fi.IsReadOnly = $false }
    $last = ''
    for ($i = 1; $i -le 6; $i++) {
        try {
            if ($append) { [System.IO.File]::AppendAllText($HostsFile, $text, [System.Text.Encoding]::ASCII) }
            else         { [System.IO.File]::WriteAllText($HostsFile, $text, [System.Text.Encoding]::ASCII) }
            return
        } catch { $last = $_.Exception.Message; Start-Sleep -Seconds 2 }
    }
    throw ("Could not write $HostsFile ($last). Another program is blocking the hosts file - usually the " +
           "antivirus 'hosts file protection'. Allow it / pause that protection for a minute and run this again.")
}

function Set-HostsEntry([string]$ip) {
    # removes any earlier line for $HostName ONLY, then (unless $ip is empty) adds "$ip  $HostName"; every other line
    # (SalesIntel's and OperationsIntel's lines included) is kept exactly as it is
    $lines = @()
    if (Test-Path $HostsFile) { $lines = @(Get-Content -Path $HostsFile -Encoding ASCII) }
    $bak = "$HostsFile.intellibi-id.bak"
    if (-not (Test-Path $bak)) { Copy-Item $HostsFile $bak -ErrorAction SilentlyContinue }
    $pattern = '^\s*[0-9a-fA-F:.]+\s+' + [regex]::Escape($HostName) + '(\s|$)'
    $kept = @($lines | Where-Object { $_ -notmatch $pattern })
    $entry = "$ip`t$HostName`t$Tag"
    if ($ip -and $kept.Count -eq $lines.Count) {
        Write-HostsText ("`r`n" + $entry + "`r`n") $true          # no earlier line: only APPEND
    } elseif ($kept.Count -ne $lines.Count -or $ip) {
        if ($ip) { $kept += $entry }
        Write-HostsText ((($kept) -join "`r`n") + "`r`n") $false
    }
    ipconfig /flushdns | Out-Null
}

function Get-RedirectTarget([string]$url) {
    # the Location of a 3xx answer (redirects not followed), '' when there is none
    try {
        $rq = [System.Net.HttpWebRequest]::Create($url)
        $rq.AllowAutoRedirect = $false; $rq.Timeout = 10000; $rq.Method = 'GET'
        $rs = $rq.GetResponse()
        $loc = [string]$rs.Headers['Location']; $code = [int]$rs.StatusCode; $rs.Close()
        if ($code -ge 300 -and $code -lt 400) { return $loc }
        return ''
    } catch [System.Net.WebException] {
        if ($_.Exception.Response) {
            $rs = $_.Exception.Response; $code = [int]$rs.StatusCode; $loc = [string]$rs.Headers['Location']; $rs.Close()
            if ($code -ge 300 -and $code -lt 400) { return $loc }
        }
        return ''
    }
}

function Get-ProxyLines { return @(netsh interface portproxy show v4tov4) }

function Test-ProxyEntry([string]$address, [int]$port) {
    $rx = '^\s*' + [regex]::Escape($address) + '\s+' + $port + '\s'
    return [bool](@(Get-ProxyLines) -match $rx)
}

function Get-RootThumbprint([string]$path) {
    $c = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2($path)
    return $c.Thumbprint
}

function Test-RootTrusted([string]$thumb) {
    return [bool](Get-ChildItem -Path Cert:\LocalMachine\Root -ErrorAction SilentlyContinue | Where-Object { $_.Thumbprint -eq $thumb })
}

function Install-Root([string]$path) {
    Import-Certificate -FilePath $path -CertStoreLocation Cert:\LocalMachine\Root | Out-Null
}

function Get-OfficeAdapter {
    # the adapter with the default route (the office network), its primary IPv4 address and prefix length
    $route = Get-NetRoute -AddressFamily IPv4 -DestinationPrefix '0.0.0.0/0' -ErrorAction SilentlyContinue |
             Sort-Object -Property RouteMetric, InterfaceMetric | Select-Object -First 1
    if (-not $route) { throw 'No office network found (no default route). Connect this PC to the office network. Nothing was changed.' }
    $addr = Get-NetIPAddress -InterfaceIndex $route.InterfaceIndex -AddressFamily IPv4 -ErrorAction SilentlyContinue |
            Where-Object { $_.IPAddress -notlike '169.254.*' -and -not $_.SkipAsSource } | Select-Object -First 1
    if (-not $addr) { throw 'The office network adapter has no IPv4 address. Nothing was changed.' }
    $ifc = Get-NetIPInterface -InterfaceIndex $route.InterfaceIndex -AddressFamily IPv4
    return @{ Index = [int]$route.InterfaceIndex; Alias = [string]$addr.InterfaceAlias; Ip = [string]$addr.IPAddress;
              Prefix = [int]$addr.PrefixLength; Dhcp = [string]$ifc.Dhcp }
}

function ConvertTo-UInt32([string]$ip) {
    $b = ([System.Net.IPAddress]::Parse($ip)).GetAddressBytes()
    return ([uint32]$b[0] -shl 24) + ([uint32]$b[1] -shl 16) + ([uint32]$b[2] -shl 8) + [uint32]$b[3]
}

function Test-SameSubnet([string]$a, [string]$b, [int]$prefix) {
    $mask = if ($prefix -le 0) { [uint32]0 } else { [uint32]([uint64]4294967295 -shl (32 - $prefix) -band 4294967295) }
    return (((ConvertTo-UInt32 $a) -band $mask) -eq ((ConvertTo-UInt32 $b) -band $mask))
}

function Get-Listeners([int]$port) {
    return @(Get-NetTCPConnection -LocalPort $port -State Listen -ErrorAction SilentlyContinue)
}

function Save-State($s) { $s | ConvertTo-Json | Set-Content -Path $StateFile -Encoding ASCII }

function Read-State {
    if (Test-Path $StateFile) { try { return (Get-Content $StateFile -Raw | ConvertFrom-Json) } catch {} }
    return $null
}

function Undo-Id([string]$ip, [int]$ifIndex, [bool]$ipAdded) {
    # removes ONLY what this script adds; the other applications' forwards / rules / hosts lines are never touched.
    # The IntelliBI Internal Root CA stays trusted (all of them use the same root).
    if ($ip -and $ip -ne '0.0.0.0') {
        netsh interface portproxy delete v4tov4 listenport=443 listenaddress=$ip | Out-Null
    }
    netsh advfirewall firewall delete rule name="$RuleName" | Out-Null
    Set-HostsEntry ''
    if ($ipAdded -and $ip) {
        Remove-NetIPAddress -IPAddress $ip -InterfaceIndex $ifIndex -Confirm:$false -ErrorAction SilentlyContinue
    }
}

function Test-All([bool]$salesWasUp, [bool]$salesProxy0, [bool]$opsWasUp, [bool]$hrWasUp) {
    $p = @()
    $o = Get-Health "https://$HostName/healthz"
    if (-not (Test-IsId $o)) {
        $what = if ($o.ok) { "answered by '" + $o.app + "' (not the identity service)" } else { $o.error }
        $p += "https://$HostName/ -> $what"
    }
    if ($salesWasUp) {
        $s = Get-Health "http://$SalesHost/health"
        if (-not (Test-IsSales $s)) { $p += "http://$SalesHost/ (SalesIntel) -> $(if ($s.ok) { $s.app } else { $s.error })" }
    }
    if ($salesProxy0 -and -not (Test-ProxyEntry '0.0.0.0' 80)) { $p += "SalesIntel's 0.0.0.0:80 forward is missing" }
    if ($opsWasUp) {
        $q = Get-Health "https://$OpsHost/health"
        if (-not (Test-IsOps $q)) { $p += "https://$OpsHost/ (OperationsIntel) -> $(if ($q.ok) { $q.app } else { $q.error })" }
    }
    if ($hrWasUp) {
        $h = Get-Health "https://$HrHost/healthz"
        if (-not (Test-IsHR $h)) { $p += "https://$HrHost/ (HRIntel) -> $(if ($h.ok) { $h.app } else { $h.error })" }
    }
    return $p
}

function Invoke-Setup {
    $Port = Get-Port
    Log ''
    Log "=== IntelliBI Identity - internal URL https://$HostName (server PC) ==="

    if ($Remove) {
        $st = Read-State
        if (-not $st) { Log 'Nothing to remove (no logs\internal_url_state.json).'; return 0 }
        Undo-Id ([string]$st.ip) ([int]$st.ifIndex) ([bool]$st.ipAdded)
        Remove-Item $StateFile -ErrorAction SilentlyContinue
        Log ("Removed: the 443 forward on $($st.ip), the firewall rule, the hosts line" +
             $(if ($st.ipAdded) { " and the address $($st.ip)" } else { '' }) + ". The other applications and port $Port are unchanged.")
        return 0
    }

    # --- 1) identity answers with HTTPS; the other three applications today ----------------------------------------
    Log "[1/7] Checking the identity service (127.0.0.1:$Port) and the other applications ..."
    $id0 = Get-Health "https://127.0.0.1:$Port/healthz" $true
    if (-not (Test-IsId $id0)) {
        throw "The identity service does not answer on https://127.0.0.1:$Port/healthz ($($id0.error)$($id0.app)). Run 'Install Auto-Start.bat' first. Nothing was changed."
    }
    if (-not (Test-Path $RootCa)) { throw "certs\intellibi_root_ca.crt is needed in $Root. Nothing was changed." }
    $days = $id0.json.certificate_days_left
    if ($null -eq $days -or $id0.json.certificate_warning) { throw "The identity certificate is missing or expires soon (days left: $days). Make a new one on the Dell. Nothing was changed." }
    $sales0 = Get-Health "http://$SalesHost/health";   $salesWasUp = Test-IsSales $sales0
    $salesProxy0 = Test-ProxyEntry '0.0.0.0' 80
    $ops0 = Get-Health "https://$OpsHost/health";      $opsWasUp = Test-IsOps $ops0
    $hr0  = Get-Health "https://$HrHost/healthz";      $hrWasUp = Test-IsHR $hr0
    Log ("      Identity " + $id0.version + " OK (certificate has $days days left).  SalesIntel: " + $(if ($salesWasUp) { 'OK ' + $sales0.version } else { 'not answering' }) +
         ".  OperationsIntel: " + $(if ($opsWasUp) { 'OK ' + $ops0.version } else { 'not answering' }) +
         ".  HRIntel: " + $(if ($hrWasUp) { 'OK ' + $hr0.version } else { 'not answering' }) + ".")
    $l443 = @(Get-Listeners 443 | Where-Object { $_.LocalAddress -in @('0.0.0.0', '::') })
    if ($l443.Count -gt 0) {
        throw ("Port 443 is already used on every address of this PC (process id " + (($l443 | ForEach-Object { $_.OwningProcess }) -join ', ') +
               "; 4 = IIS / Windows web service). Nothing was changed - send this message to the IT contact.")
    }

    # --- 2) the office adapter --------------------------------------------------------------------------------------
    Log '[2/7] Office network adapter ...'
    $ad = Get-OfficeAdapter
    Log "      $($ad.Alias): $($ad.Ip)/$($ad.Prefix), DHCP $($ad.Dhcp)"
    if ($ad.Dhcp -ne 'Disabled') {
        throw ("The adapter '$($ad.Alias)' gets its address from DHCP. A second fixed address needs a fixed (static) address on the adapter. " +
               "Set $($ad.Ip) as a static address first, then run this again. Nothing was changed.")
    }

    # --- 3) the identity address ------------------------------------------------------------------------------------
    if (-not $Ip) {
        $p = $ad.Ip.Split('.'); $def = "$($p[0]).$($p[1]).$($p[2]).205"
        $in = Read-Host "  Identity office IP address (a free fixed address, outside the router's DHCP range) [$def]"
        $Ip = if ($in.Trim()) { $in.Trim() } else { $def }
    }
    if ($Ip -notmatch '^\d{1,3}(\.\d{1,3}){3}$') { throw "'$Ip' is not an IPv4 address. Nothing was changed." }
    if ($Ip -eq $ad.Ip) { throw "$Ip is this PC's own SalesIntel address. Choose another free address. Nothing was changed." }
    if (-not (Test-SameSubnet $Ip $ad.Ip $ad.Prefix)) { throw "$Ip is not in the office network $($ad.Ip)/$($ad.Prefix). Nothing was changed." }
    $theirs = @(Get-ProxyLines | Where-Object { $_ -match ('^\s*' + [regex]::Escape($Ip) + '\s+(443|80)\s+127\.0\.0\.1\s+(\d+)') -and [int]$Matches[2] -ne $Port })
    if ($theirs.Count) { throw "$Ip already forwards to another app ($($theirs -join '; ')). Choose another. Nothing was changed." }
    $certIps = ''
    try { $certIps = (New-Object System.Security.Cryptography.X509Certificates.X509Certificate2((Join-Path $Root 'certs\identity.crt'))).Extensions | Where-Object { $_.Oid.FriendlyName -like '*Alternative*' } | ForEach-Object { $_.Format($false) } } catch {}
    if ($certIps -and ($certIps -notlike "*$HostName*")) { throw "certs\identity.crt is not for $HostName ($certIps). Make the certificate again on the Dell. Nothing was changed." }
    Log "[3/7] Address $Ip ..."
    $have = Get-NetIPAddress -IPAddress $Ip -ErrorAction SilentlyContinue
    $ipAdded = $false
    if ($have) {
        Log "      $Ip is already on this PC - kept."
    } else {
        if (Test-Connection -ComputerName $Ip -Count 2 -Quiet) { throw "$Ip answers on the network - another device uses it. Choose a free address. Nothing was changed." }
        New-NetIPAddress -InterfaceIndex $ad.Index -IPAddress $Ip -PrefixLength $ad.Prefix -SkipAsSource $true | Out-Null
        $ipAdded = $true
        $ok = $false
        for ($i = 0; $i -lt 15; $i++) {
            $st = (Get-NetIPAddress -IPAddress $Ip -ErrorAction SilentlyContinue).AddressState
            if ($st -eq 'Preferred') { $ok = $true; break }
            if ($st -eq 'Duplicate') { break }
            Start-Sleep -Seconds 1
        }
        if (-not $ok) {
            Remove-NetIPAddress -IPAddress $Ip -InterfaceIndex $ad.Index -Confirm:$false -ErrorAction SilentlyContinue
            throw "Windows could not use $Ip (state: $st - another device has it?). Removed again. Nothing else was changed."
        }
        Log "      added to $($ad.Alias) (this PC keeps sending from $($ad.Ip))."
    }
    Save-State @{ ip = $Ip; ifIndex = $ad.Index; ipAdded = $ipAdded; port = $Port; host = $HostName; at = (Get-Date -Format 'yyyy-MM-dd HH:mm:ss') }

    try {
        # --- 4) IP Helper + forward -------------------------------------------------------------------------------
        Log "[4/7] Forward $Ip`:443 -> 127.0.0.1:$Port ..."
        Set-Service -Name iphlpsvc -StartupType Automatic
        if ((Get-Service iphlpsvc).Status -ne 'Running') { Start-Service iphlpsvc }
        netsh interface portproxy delete v4tov4 listenport=443 listenaddress=$Ip | Out-Null
        netsh interface portproxy add v4tov4 listenport=443 listenaddress=$Ip connectport=$Port connectaddress=127.0.0.1 | Out-Null

        # --- 5) firewall ------------------------------------------------------------------------------------------
        Log "[5/7] Firewall: TCP 443 on $Ip from the office network (local subnet) only ..."
        netsh advfirewall firewall delete rule name="$RuleName" | Out-Null
        netsh advfirewall firewall add rule name="$RuleName" dir=in action=allow protocol=TCP localip=$Ip localport=443 remoteip=localsubnet profile=any | Out-Null

        # --- 6) trust the root + hosts ----------------------------------------------------------------------------
        Log '[6/7] This PC trusts the IntelliBI Internal Root CA; hosts line ...'
        $thumb = Get-RootThumbprint $RootCa
        if (Test-RootTrusted $thumb) { Log '      root already trusted.' } else { Install-Root $RootCa; Log "      root installed ($thumb)." }
        Set-HostsEntry $Ip
        Log "      $HostName -> $Ip"

        # --- 7) checks (and the restart test) -----------------------------------------------------------------------
        Log '[7/7] Checking https://, SalesIntel, OperationsIntel and HRIntel ...'
        $problems = @(Test-All $salesWasUp $salesProxy0 $opsWasUp $hrWasUp)
        if (-not $problems.Count -and -not $NoRestartTest) {
            Log '      Restarting the IP Helper service once (as after a reboot; the portals pause for ~3 seconds) ...'
            Restart-Service iphlpsvc -Force
            Start-Sleep -Seconds 3
            $problems = @(Test-All $salesWasUp $salesProxy0 $opsWasUp $hrWasUp)
        }
        if ($problems.Count) { throw ('CHECK FAILED: ' + ($problems -join ' | ')) }
    } catch {
        $why = $_.Exception.Message
        Log "  $why" 'Yellow'
        Log '  Undoing everything this script added ...' 'Yellow'
        Undo-Id $Ip $ad.Index $ipAdded
        Remove-Item $StateFile -ErrorAction SilentlyContinue
        if ((Get-Service iphlpsvc).Status -eq 'Running') { Restart-Service iphlpsvc -Force } else { Start-Service iphlpsvc }
        Start-Sleep -Seconds 3
        if ($salesWasUp) { $s1 = Get-Health "http://$SalesHost/health"; Log ("  SalesIntel after the undo: " + $(if (Test-IsSales $s1) { 'OK ' + $s1.version } else { 'NOT answering - ' + $s1.error })) $(if (Test-IsSales $s1) { 'Green' } else { 'Red' }) }
        if ($opsWasUp)   { $o1 = Get-Health "https://$OpsHost/health"; Log ("  OperationsIntel after the undo: " + $(if (Test-IsOps $o1) { 'OK ' + $o1.version } else { 'NOT answering - ' + $o1.error })) $(if (Test-IsOps $o1) { 'Green' } else { 'Red' }) }
        if ($hrWasUp)    { $h1 = Get-Health "https://$HrHost/healthz"; Log ("  HRIntel after the undo: " + $(if (Test-IsHR $h1) { 'OK ' + $h1.version } else { 'NOT answering - ' + $h1.error })) $(if (Test-IsHR $h1) { 'Green' } else { 'Red' }) }
        Log '  Nothing of the identity internal URL is left. Send logs\setup_internal_url.log to Claude.' 'Yellow'
        return 1
    }

    $id = Get-Health "https://$HostName/healthz"
    Log ''
    Log "  OK  https://$HostName/  -> IntelliBI Identity $($id.version) (valid certificate)" 'Green'
    if ($salesWasUp) { Log "  OK  http://$SalesHost/  -> SalesIntel (unchanged)" 'Green' }
    if ($opsWasUp)   { Log "  OK  https://$OpsHost/  -> OperationsIntel (unchanged)" 'Green' }
    if ($hrWasUp)    { Log "  OK  https://$HrHost/  -> HRIntel (unchanged)" 'Green' }
    Log "  On every office PC that should sign in with IntelliBI run once:  'Setup IntelliBI Sign-in PC.bat' (with setup_pc.ps1 and certs\intellibi_root_ca.crt; address $Ip)."
    Log '  Router: keep this address out of the DHCP range (or reserve it), like the other portals'' addresses.'
    return 0
}

if ($MyInvocation.InvocationName -ne '.') {
    try { exit (Invoke-Setup) }
    catch { Log ("  " + $_.Exception.Message) 'Yellow'; exit 1 }
}
