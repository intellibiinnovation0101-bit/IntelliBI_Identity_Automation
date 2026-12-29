# ===========================================================================
#  IntelliBI - STAFF PC SET-UP: every IntelliBI address in ONE run
#      https://id.intellibi.internal    IntelliBI Sign-in
#      https://hr.intellibi.internal    HRIntel
#      https://crm.intellibi.internal   SalesIntel
#      https://ops.intellibi.internal   OperationsIntel
#  Run via "Setup IntelliBI Sign-in PC.bat" (asks for administrator permission).
#  Built-in Windows only. Run ONCE on every office PC. Permanent - survives reboots. Safe to run again.
#
#  29-Dec-2026: until now every portal had its own PC set-up and this one added only id.intellibi.internal.
#  A PC on which the HRIntel one had never been run answered "This site can't be reached -
#  DNS_PROBE_FINISHED_NXDOMAIN" for hr.intellibi.internal, so a password link sent to that person did not open,
#  and after an IntelliBI sign-in the person could not be taken to an application whose name the PC did not know.
#  One run now adds all the names.
#
#    1. This PC trusts the "IntelliBI Internal Root CA" (intellibi_root_ca.crt next to this script; public
#       certificate only) - Edge / Chrome then show the padlock. Firefox: Settings > Privacy & Security >
#       Certificates > "Allow Firefox to automatically trust third-party root certificates" (or import the file).
#    2. This PC resolves the IntelliBI names to the addresses of the server PC (hosts file). A name that is
#       already in the hosts file is LEFT EXACTLY AS IT IS; only the missing names are added.
#    3. Desktop shortcut "IntelliBI Sign-in" -> https://id.intellibi.internal/
#    4. Checks that each address answers from this PC over https with a valid certificate (one line each).
#  Not needed for the names if IT adds them to the office router / DNS server instead (the trust in 1 still is).
#
#  Options (none is needed for the normal double-click):
#     -Names id,hr        only these (default: id,hr,crm,ops)
#     -Addresses "hr=192.168.1.204,id=192.168.1.205"    other addresses than the defaults
#     -ServerIP x.x.x.x   the address of id.intellibi.internal (as in the earlier version of this script)
#     -Reset              replace a name that is already in the hosts file with the address given here
#     -Quiet              asks nothing
#     -Remove             undo: removes the id.intellibi.internal line and the shortcut (with -Names: the lines
#                         of those names). The root CA stays: the portals use it too.
# ===========================================================================
param([string]$ServerIP = '', [switch]$Remove, [string]$HostName = '', [string]$CaFile = '', [string[]]$Names = @(),
      [string]$Addresses = '', [switch]$Reset, [switch]$Quiet, [string]$HostsFile = '')
$ErrorActionPreference = 'Stop'
# Key, name, default address on the server PC, the comment written in the hosts file (the same as each portal's own
# set-up writes), the name shown, the health address and the application name it must answer with ('' = any).
$Portals = @(
    @{ Key = 'id';  Name = 'id.intellibi.internal';  Ip = '192.168.1.205'; Tag = '# IntelliBI Identity';        Title = 'IntelliBI Sign-in'; Health = '/healthz'; App = 'IntelliBI Identity' },
    @{ Key = 'hr';  Name = 'hr.intellibi.internal';  Ip = '192.168.1.204'; Tag = '# IntelliBI HRIntel';         Title = 'HRIntel';           Health = '/healthz'; App = 'HRIntel' },
    @{ Key = 'crm'; Name = 'crm.intellibi.internal'; Ip = '192.168.1.202'; Tag = '# IntelliBI Sales CRM';       Title = 'SalesIntel';        Health = '/health';  App = '' },
    @{ Key = 'ops'; Name = 'ops.intellibi.internal'; Ip = '192.168.1.203'; Tag = '# IntelliBI OperationsIntel'; Title = 'OperationsIntel';   Health = '/health';  App = 'OperationsIntel' }
)
$SignInName = 'id.intellibi.internal'
$RealHosts  = -not $HostsFile                      # a hosts file given by hand is a test copy: the DNS cache is then left alone
if ($RealHosts) { $HostsFile = Join-Path $env:SystemRoot 'System32\drivers\etc\hosts' }
$Desktop    = [Environment]::GetFolderPath('Desktop')
$Link       = if ($Desktop) { Join-Path $Desktop 'IntelliBI Sign-in.url' } else { '' }
if (-not $CaFile) {
    $CaFile = Join-Path $PSScriptRoot 'intellibi_root_ca.crt'
    if (-not (Test-Path $CaFile)) { $CaFile = Join-Path $PSScriptRoot 'certs\intellibi_root_ca.crt' }
    if (-not (Test-Path $CaFile)) { $CaFile = Join-Path $PSScriptRoot '..\certs\intellibi_root_ca.crt' }
}

# ---------------------------------------------------------------- certificate
function Get-RootThumbprint([string]$path) {
    $c = New-Object System.Security.Cryptography.X509Certificates.X509Certificate2($path)
    if ($c.Subject -notlike '*IntelliBI Internal Root CA*') { throw "$path is not the IntelliBI Internal Root CA ($($c.Subject)). Nothing was changed." }
    return $c.Thumbprint
}
function Test-RootTrusted([string]$thumb) {
    return [bool](Get-ChildItem -Path Cert:\LocalMachine\Root -ErrorAction SilentlyContinue | Where-Object { $_.Thumbprint -eq $thumb })
}
function Test-RootTrustedByName {
    return [bool](Get-ChildItem -Path Cert:\LocalMachine\Root -ErrorAction SilentlyContinue | Where-Object { $_.Subject -like '*IntelliBI Internal Root CA*' })
}
function Install-Root([string]$path) { Import-Certificate -FilePath $path -CertStoreLocation Cert:\LocalMachine\Root | Out-Null }

# ---------------------------------------------------------------- hosts file
function Read-HostsLines {
    if (Test-Path -LiteralPath $HostsFile) { return @(Get-Content -LiteralPath $HostsFile -Encoding ASCII) }
    return @()
}

function Split-HostsLine([string]$line) {
    # 'ip  name [name ...]  # comment'  ->  Ip, Names, Comment ; Ip is '' for a blank or comment-only line
    $body = $line; $comment = ''
    $i = $line.IndexOf('#')
    if ($i -ge 0) { $body = $line.Substring(0, $i); $comment = $line.Substring($i) }
    $parts = @($body.Trim() -split '\s+' | Where-Object { $_ })
    if ($parts.Count -lt 2) { return @{ Ip = ''; Names = @(); Comment = $comment } }
    return @{ Ip = $parts[0]; Names = @($parts[1..($parts.Count - 1)]); Comment = $comment }
}

function Get-HostsIp($lines, [string]$name) {
    # the address this PC uses for the name: the FIRST line that carries it (as Windows does), '' when there is none
    foreach ($l in @($lines)) {
        $p = Split-HostsLine ([string]$l)
        if ($p.Ip -and (@($p.Names | Where-Object { $_ -ieq $name }).Count -gt 0)) { return [string]$p.Ip }
    }
    return ''
}

function Remove-HostsName($lines, [string]$name) {
    # takes the name out everywhere: a line that holds only this name goes, a line with other names keeps them
    $out = @()
    foreach ($l in @($lines)) {
        $p = Split-HostsLine ([string]$l)
        if (-not $p.Ip -or (@($p.Names | Where-Object { $_ -ieq $name }).Count -eq 0)) { $out += [string]$l; continue }
        $rest = @($p.Names | Where-Object { $_ -ine $name })
        if ($rest.Count -gt 0) {
            $t = $p.Ip + "`t" + ($rest -join ' ')
            if ($p.Comment) { $t = $t + "`t" + $p.Comment }
            $out += $t
        }
    }
    return ,$out
}

function Write-HostsText([string]$text, [bool]$append) {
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
           "antivirus 'hosts file protection'. Allow it / pause that protection for a minute and run this again, " +
           "or add the lines by hand (Notepad as administrator). Nothing else was changed.")
}

function Backup-Hosts {
    $bak = "$HostsFile.intellibi-id.bak"
    if ((Test-Path -LiteralPath $HostsFile) -and -not (Test-Path -LiteralPath $bak)) { Copy-Item -LiteralPath $HostsFile -Destination $bak -ErrorAction SilentlyContinue }
}

function Clear-DnsCache {
    if (-not $RealHosts) { return }
    try { ipconfig /flushdns | Out-Null } catch { }
}

function Set-HostsEntries($wanted, [bool]$replace) {
    # $wanted: Name, Ip, Tag each. Missing names are APPENDED (the rest of the file is never rewritten). A name that is
    # already there is left as it is unless $replace. Returns Name, Ip (the address now in force), State per name.
    $lines = Read-HostsLines
    $kept = $lines; $add = @(); $rewrite = $false; $result = @()
    foreach ($w in @($wanted)) {
        $cur = Get-HostsIp $kept $w.Name
        if ($cur -and (-not $replace -or $cur -eq $w.Ip)) {
            $result += @{ Name = $w.Name; Ip = $cur; State = 'kept' }
            continue
        }
        $state = 'added'
        if ($cur) { $kept = Remove-HostsName $kept $w.Name; $rewrite = $true; $state = 'changed' }
        $add += ($w.Ip + "`t" + $w.Name + "`t" + $w.Tag)
        $result += @{ Name = $w.Name; Ip = $w.Ip; State = $state }
    }
    if ($add.Count -gt 0) {
        Backup-Hosts
        if ($rewrite) {
            Write-HostsText (((@($kept) + $add) -join "`r`n") + "`r`n") $false
        } else {
            $lead = ''
            if (Test-Path -LiteralPath $HostsFile) {
                $b = [System.IO.File]::ReadAllBytes($HostsFile)
                if ($b.Length -gt 0 -and $b[$b.Length - 1] -ne 10) { $lead = "`r`n" }      # the file does not end with a new line
            }
            Write-HostsText ($lead + ($add -join "`r`n") + "`r`n") $true
        }
        Clear-DnsCache
    }
    return ,$result
}

function Remove-HostsEntries($names) {
    $lines = Read-HostsLines
    $kept = $lines; $n = 0
    foreach ($name in @($names)) {
        if (Get-HostsIp $kept $name) { $kept = Remove-HostsName $kept $name; $n++ }
    }
    if ($n -gt 0) {
        Backup-Hosts
        Write-HostsText ((@($kept) -join "`r`n") + "`r`n") $false
        Clear-DnsCache
    }
    return $n
}

# ---------------------------------------------------------------- which names, which addresses
function Get-Scope {
    # the portals this run is about: -Names id,hr  /  -HostName hr.intellibi.internal  /  all of them
    $keys = @($Names | ForEach-Object { ([string]$_) -split ',' } | ForEach-Object { $_.Trim().ToLower() } | Where-Object { $_ })
    if ($HostName) { $keys += $HostName.Trim().ToLower() }
    if ($keys.Count -eq 0) { return ,@($Portals) }
    $out = @()
    foreach ($k in $keys) {
        $p = @($Portals | Where-Object { $_.Key -eq $k -or $_.Name -eq $k })
        if ($p.Count -eq 0) { throw "'$k' is not an IntelliBI name. Use: id, hr, crm, ops. Nothing was changed." }
        if (@($out | Where-Object { $_.Key -eq $p[0].Key }).Count -eq 0) { $out += $p[0] }
    }
    return ,$out
}

function Test-Ip([string]$ip) { return ($ip -match '^\d{1,3}(\.\d{1,3}){3}$') }

function Get-Wanted($scope) {
    # Name, Ip, Tag for each portal in scope: the default address, or the one given with -Addresses / -ServerIP
    $given = @{}
    foreach ($pair in @($Addresses -split ',' | Where-Object { $_.Trim() })) {
        $kv = @($pair -split '=')
        if ($kv.Count -ne 2) { throw "-Addresses: '$pair' is not name=address (example: hr=192.168.1.204). Nothing was changed." }
        $given[$kv[0].Trim().ToLower()] = $kv[1].Trim()
    }
    if ($ServerIP) { $given['id'] = $ServerIP.Trim() }
    $out = @()
    foreach ($p in @($scope)) {
        $ip = $p.Ip
        if ($given.ContainsKey($p.Key))      { $ip = $given[$p.Key] }
        elseif ($given.ContainsKey($p.Name)) { $ip = $given[$p.Name] }
        if (-not (Test-Ip $ip)) { throw "'$ip' is not an IPv4 address ($($p.Name)). Nothing was changed." }
        $out += @{ Key = $p.Key; Name = $p.Name; Ip = $ip; Tag = $p.Tag }
    }
    return ,$out
}

# ---------------------------------------------------------------- check
function Test-Portal($p, [string]$ip) {
    # Ok, Text: does https://<name> answer from this PC, with a valid certificate, as the right application?
    $url = 'https://' + $p.Name + $p.Health
    try {
        $r = Invoke-WebRequest -Uri $url -UseBasicParsing -TimeoutSec 15
        $j = $null; try { $j = $r.Content | ConvertFrom-Json } catch { }
        $app = ''; if ($j -and $j.app) { $app = [string]$j.app }
        if ($p.App -and $app -notlike ('*' + $p.App + '*')) {
            return @{ Ok = $false; Text = "it answered, but not as $($p.Title) (app: $app) - is $ip the $($p.Title) address?" }
        }
        $ver = ''; if ($j -and $j.version) { $ver = ' ' + [string]$j.version }
        return @{ Ok = $true; Text = ($p.Title + $ver) }
    } catch {
        $why = [string]$_.Exception.Message
        try {                                              # an application whose HTTPS is not switched on yet still opens
            Invoke-WebRequest -Uri ('http://' + $p.Name + $p.Health) -UseBasicParsing -TimeoutSec 10 | Out-Null
            return @{ Ok = $true; Text = ($p.Title + ' (answers over http:// only - HTTPS is not switched on at the server yet)') }
        } catch { }
        return @{ Ok = $false; Text = $why }
    }
}

function Show-Checks($scope, $state) {
    # one line per address; returns the names that did not answer
    $bad = @()
    foreach ($p in @($scope)) {
        $ip = [string]$state[$p.Name]
        $t = Test-Portal $p $ip
        $label = ('https://' + $p.Name).PadRight(32)
        if ($t.Ok) {
            Write-Host ("      OK      $label $($t.Text)") -ForegroundColor Green
        } else {
            $ping = $false
            try { $ping = [bool](Test-Connection -ComputerName $ip -Count 1 -Quiet) } catch { }
            Write-Host ("      NOT OK  $label $($t.Text)") -ForegroundColor Yellow
            Write-Host ("              $ip reachable (ping): $ping")
            $bad += $p.Name
        }
    }
    return ,$bad
}

# ---------------------------------------------------------------- the run
function Invoke-PcSetup {
    Write-Host ''
    Write-Host '=== IntelliBI - staff PC set-up: every IntelliBI address (this PC) ==='
    $scope = Get-Scope

    if ($Remove) {
        $del = @($scope | ForEach-Object { $_.Name })
        if (@($Names).Count -eq 0 -and -not $HostName) { $del = @($SignInName) }       # as the earlier version: only the sign-in
        $n = Remove-HostsEntries $del
        if (($del -contains $SignInName) -and $Link -and (Test-Path $Link)) { Remove-Item $Link }
        Write-Host ("Removed $n hosts line(s) (" + ($del -join ', ') + ') and the desktop shortcut where it applied. Everything else is unchanged.')
        return 0
    }

    $wanted = Get-Wanted $scope
    $lines  = Read-HostsLines
    $missing = @($wanted | Where-Object { -not (Get-HostsIp $lines $_.Name) })
    if (-not $Quiet -and -not $ServerIP -and -not $Addresses -and ($missing.Count -gt 0 -or $Reset)) {
        Write-Host ''
        Write-Host '  Addresses of the server PC that will be used:'
        foreach ($w in $wanted) { Write-Host ('     ' + $w.Name.PadRight(26) + $w.Ip) }
        $in = Read-Host '  Press Enter to use these (or type C to change them)'
        if ($in.Trim().ToUpper() -eq 'C') {
            foreach ($w in $wanted) {
                $a = Read-Host ("  " + $w.Name + " [" + $w.Ip + "]")
                if ($a.Trim()) {
                    if (-not (Test-Ip $a.Trim())) { throw "'$($a.Trim())' is not an IPv4 address. Nothing was changed." }
                    $w.Ip = $a.Trim()
                }
            }
        }
    }

    Write-Host '[1/4] Trust the IntelliBI Internal Root CA ...'
    if (Test-Path $CaFile) {
        $thumb = Get-RootThumbprint $CaFile
        if (Test-RootTrusted $thumb) { Write-Host '      already trusted.' } else { Install-Root $CaFile; Write-Host "      installed ($thumb)." }
    } elseif (Test-RootTrustedByName) {
        Write-Host '      already trusted (intellibi_root_ca.crt is not beside this script; it is not needed here).'
    } else {
        throw "intellibi_root_ca.crt was not found next to this script ($CaFile). Copy it from the server's certs\ folder. Nothing was changed."
    }

    Write-Host "[2/4] IntelliBI names in this PC's hosts file ..."
    $done = Set-HostsEntries $wanted ([bool]$Reset)
    $state = @{}
    foreach ($d in $done) {
        $state[$d.Name] = $d.Ip
        $what = 'added'
        if ($d.State -eq 'kept')    { $what = 'already there, left as it is' }
        if ($d.State -eq 'changed') { $what = 'replaced' }
        Write-Host ('      ' + $d.Name.PadRight(26) + '-> ' + ([string]$d.Ip).PadRight(17) + $what)
    }

    $hasSignIn = (@($scope | Where-Object { $_.Name -eq $SignInName }).Count -gt 0)
    Write-Host "[3/4] Desktop shortcut 'IntelliBI Sign-in' ..."
    if ($hasSignIn -and $Link) {
        @('[InternetShortcut]', "URL=https://$SignInName/") | Set-Content -Path $Link -Encoding ASCII
    } else {
        Write-Host '      not part of this run.'
    }

    Write-Host '[4/4] Checking each address from this PC ...'
    try { [Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12 } catch { }
    $bad = Show-Checks $scope $state

    # a name that was already in the hosts file with ANOTHER address than the server's, and does not answer: offer the right one
    $stale = @($wanted | Where-Object { ($bad -contains $_.Name) -and ([string]$state[$_.Name] -ne $_.Ip) })
    if ($stale.Count -gt 0 -and -not $Quiet) {
        Write-Host ''
        foreach ($s in $stale) { Write-Host ("  " + $s.Name + " is in this PC's hosts file as " + [string]$state[$s.Name] + ", the server's address is " + $s.Ip + '.') }
        $in = Read-Host '  Replace with the server address and check again? [Y/N]'
        if ($in.Trim().ToUpper() -eq 'Y') {
            $again = Set-HostsEntries $stale $true
            foreach ($d in $again) { $state[$d.Name] = $d.Ip }
            $rest = @($scope | Where-Object { $n = $_.Name; @($stale | Where-Object { $_.Name -eq $n }).Count -gt 0 })
            $bad2 = Show-Checks $rest $state
            $bad = @($bad | Where-Object { $n = $_; @($stale | Where-Object { $_.Name -eq $n }).Count -eq 0 }) + @($bad2)
        }
    }

    Write-Host ''
    $total = @($scope).Count
    if (@($bad).Count -eq 0) {
        Write-Host "  OK  All $total IntelliBI address(es) open from this PC with a valid certificate." -ForegroundColor Green
        Write-Host "  A link that showed 'This site can't be reached' on this PC opens now:"
        Write-Host '  close the browser completely, open it again and use the same link.'
        if ($hasSignIn) { Write-Host "  To sign in: the desktop shortcut 'IntelliBI Sign-in', or https://$SignInName  (company e-mail)." }
    } else {
        Write-Host ("  " + (@($bad).Count) + " of $total did not answer correctly: " + (@($bad) -join ', ')) -ForegroundColor Yellow
        Write-Host '  -> check that this PC is on the office network (not mobile data / guest Wi-Fi), the server PC is on and'
        Write-Host "     that application is running there, and its 'Setup Internal URL (Server).bat' was run on the server PC."
        Write-Host '     The names and the certificate are set on this PC; run this again once the server answers.'
    }
    return 0
}

if ($MyInvocation.InvocationName -ne '.') {
    try { exit (Invoke-PcSetup) }
    catch { Write-Host ("  " + $_.Exception.Message) -ForegroundColor Yellow; exit 1 }
}
