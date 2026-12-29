# Behaviour check of setup_pc.ps1 against throw-away hosts files (nothing of the machine is touched).
#   pwsh -NoProfile -File test_setup_pc.ps1 -Script <path to setup_pc.ps1> -Work <empty folder>
param([string]$Script, [string]$Work)
$ErrorActionPreference = 'Stop'
$fail = 0; $pass = 0
function Check([string]$what, [bool]$ok) {
    if ($ok) { $script:pass++; Write-Host "  ok    $what" } else { $script:fail++; Write-Host "  FAIL  $what" -ForegroundColor Red }
}
function New-Hosts([string]$name, [string]$text) {
    $p = Join-Path $Work $name
    [System.IO.File]::WriteAllText($p, $text, [System.Text.Encoding]::ASCII)
    return $p
}
function Raw([string]$p) { return [System.IO.File]::ReadAllText($p) }

$head = "# Copyright (c) 1993-2009 Microsoft Corp.`r`n#`r`n# localhost name resolution is handled within DNS itself.`r`n#`t127.0.0.1       localhost"
$all  = @(
    @{ Name = 'id.intellibi.internal';  Ip = '192.168.1.205'; Tag = '# IntelliBI Identity' },
    @{ Name = 'hr.intellibi.internal';  Ip = '192.168.1.204'; Tag = '# IntelliBI HRIntel' },
    @{ Name = 'crm.intellibi.internal'; Ip = '192.168.1.202'; Tag = '# IntelliBI Sales CRM' },
    @{ Name = 'ops.intellibi.internal'; Ip = '192.168.1.203'; Tag = '# IntelliBI OperationsIntel' })

# ---- 1. a PC with nothing (file without a final new line): four lines appended, the rest byte for byte the same
$f = New-Hosts 'h1' $head
. $Script -HostsFile $f -Quiet
$r = Set-HostsEntries $all $false
$t = Raw $f
Check '1 all four reported added' (@($r | Where-Object { $_.State -eq 'added' }).Count -eq 4)
Check '1 the old text is untouched at the start' ($t.StartsWith($head + "`r`n"))
Check '1 four new lines, tab separated, CRLF' ($t.EndsWith("192.168.1.205`tid.intellibi.internal`t# IntelliBI Identity`r`n192.168.1.204`thr.intellibi.internal`t# IntelliBI HRIntel`r`n192.168.1.202`tcrm.intellibi.internal`t# IntelliBI Sales CRM`r`n192.168.1.203`tops.intellibi.internal`t# IntelliBI OperationsIntel`r`n"))
Check '1 no lone line feeds' (($t -replace "`r`n", '').IndexOf("`n") -lt 0)
Check '1 a backup of the first state was kept' ((Raw "$f.intellibi-id.bak") -eq $head)
# ---- 2. the same run again changes nothing
$before = Raw $f
$r = Set-HostsEntries $all $false
Check '2 second run: all kept' (@($r | Where-Object { $_.State -eq 'kept' }).Count -eq 4)
Check '2 second run: file identical' ((Raw $f) -eq $before)
$r = Set-HostsEntries $all $true
Check '2 -Reset with the same addresses: file identical' ((Raw $f) -eq $before)

# ---- 3. the PC of 3-Dec (only the CRM line) plus lines of other software: only the three missing names are added
$own = "127.0.0.1 localhost`r`n10.0.0.5   printer.local   # office printer`r`n192.168.1.202`tcrm.intellibi.internal`t# IntelliBI Sales CRM`r`n"
$f = New-Hosts 'h3' ($head + "`r`n" + $own)
. $Script -HostsFile $f -Quiet
$r = Set-HostsEntries $all $false
$t = Raw $f
Check '3 crm kept, three added' ((@($r | Where-Object { $_.State -eq 'kept' }).Count -eq 1) -and (@($r | Where-Object { $_.State -eq 'added' }).Count -eq 3))
Check '3 everything that was there is untouched' ($t.StartsWith($head + "`r`n" + $own))
Check '3 crm appears once' (([regex]::Matches($t, 'crm\.intellibi\.internal')).Count -eq 1)
Check '3 no blank line was put in between' (-not $t.Contains("`r`n`r`n"))
Check '3 hr now resolves' ((Get-HostsIp (Read-HostsLines) 'hr.intellibi.internal') -eq '192.168.1.204')

# ---- 4. a name already there with ANOTHER address: left alone unless -Reset
$f = New-Hosts 'h4' ("127.0.0.1 localhost`r`n192.168.1.50  hr.intellibi.internal`r`n10.0.0.5 printer.local`r`n")
. $Script -HostsFile $f -Quiet
$r = Set-HostsEntries $all $false
$hr = @($r | Where-Object { $_.Name -eq 'hr.intellibi.internal' })[0]
Check '4 old hr address kept and reported' (($hr.State -eq 'kept') -and ($hr.Ip -eq '192.168.1.50'))
Check '4 the old line is still there' ((Raw $f).Contains("192.168.1.50  hr.intellibi.internal`r`n"))
$r = Set-HostsEntries @($all[1]) $true
$t = Raw $f
Check '4 -Reset: reported changed' ($r[0].State -eq 'changed' -and $r[0].Ip -eq '192.168.1.204')
Check '4 -Reset: old address gone, new one there' ((-not $t.Contains('192.168.1.50')) -and $t.Contains("192.168.1.204`thr.intellibi.internal`t# IntelliBI HRIntel"))
Check '4 -Reset: the other lines survive' ($t.Contains('127.0.0.1 localhost') -and $t.Contains('10.0.0.5 printer.local') -and $t.Contains("192.168.1.205`tid.intellibi.internal"))
Check '4 hr appears once' (([regex]::Matches($t, '(?m)\shr\.intellibi\.internal')).Count -eq 1)

# ---- 5. several names on one line, a commented-out line, capital letters, look-alike names
$f = New-Hosts 'h5' ("192.168.1.50 HR.IntelliBI.Internal other.local # by hand`r`n# 192.168.1.204 ops.intellibi.internal`r`n192.168.1.9 xhr.intellibi.internal hr.intellibi.internal.old`r`n")
. $Script -HostsFile $f -Quiet
$l = Read-HostsLines
Check '5 capital letters are the same name' ((Get-HostsIp $l 'hr.intellibi.internal') -eq '192.168.1.50')
Check '5 a commented-out line does not count' ((Get-HostsIp $l 'ops.intellibi.internal') -eq '')
Check '5 look-alike names do not count' ((Get-HostsIp $l 'id.intellibi.internal') -eq '' -and (Get-HostsIp @('192.168.1.9 xhr.intellibi.internal hr.intellibi.internal.old') 'hr.intellibi.internal') -eq '')
$r = Set-HostsEntries @($all[1], $all[3]) $true
$t = Raw $f
Check '5 the other name on the shared line stays, with its comment' ($t.Contains("192.168.1.50`tother.local`t# by hand`r`n"))
Check '5 the commented-out line is untouched' ($t.Contains("# 192.168.1.204 ops.intellibi.internal`r`n"))
Check '5 look-alike line untouched' ($t.Contains("192.168.1.9 xhr.intellibi.internal hr.intellibi.internal.old`r`n"))
Check '5 hr and ops now point at the server' ((Get-HostsIp (Read-HostsLines) 'hr.intellibi.internal') -eq '192.168.1.204' -and (Get-HostsIp (Read-HostsLines) 'ops.intellibi.internal') -eq '192.168.1.203')

# ---- 6. undo
$f = New-Hosts 'h6' ("127.0.0.1 localhost`r`n")
. $Script -HostsFile $f -Quiet
[void](Set-HostsEntries $all $false)
$n = Remove-HostsEntries @('id.intellibi.internal')
$t = Raw $f
Check '6 remove: only the sign-in line goes' ($n -eq 1 -and -not $t.Contains('id.intellibi.internal') -and $t.Contains('hr.intellibi.internal') -and $t.Contains('crm.intellibi.internal') -and $t.Contains('127.0.0.1 localhost'))
$n = Remove-HostsEntries @('id.intellibi.internal')
Check '6 remove again: nothing to do, file the same' ($n -eq 0 -and (Raw $f) -eq $t)

# ---- 7. scope and addresses from the options
. $Script -HostsFile $f -Quiet
$s0 = Get-Scope
Check '7 default scope: four names, sign-in first' ((@($s0).Count -eq 4) -and ($s0[0].Key -eq 'id'))
. $Script -HostsFile $f -Quiet -Names 'hr, id'
Check '7 -Names "hr, id" (one string, as powershell -File passes it)' ((@(Get-Scope) | ForEach-Object { $_.Key }) -join ',' -eq 'hr,id')
. $Script -HostsFile $f -Quiet -HostName 'hr.intellibi.internal'
Check '7 -HostName hr.intellibi.internal' ((@(Get-Scope) | ForEach-Object { $_.Key }) -join ',' -eq 'hr')
. $Script -HostsFile $f -Quiet -ServerIP '192.168.1.77' -Addresses 'hr=192.168.1.88, ops.intellibi.internal=192.168.1.99'
$w = Get-Wanted (Get-Scope)
Check '7 -ServerIP and -Addresses' ((($w | ForEach-Object { $_.Key + '=' + $_.Ip }) -join ' ') -eq 'id=192.168.1.77 hr=192.168.1.88 crm=192.168.1.202 ops=192.168.1.99')
. $Script -HostsFile $f -Quiet -Names 'payroll'
$threw = $false; try { [void](Get-Scope) } catch { $threw = $true }
Check '7 an unknown name is refused' $threw
. $Script -HostsFile $f -Quiet -Addresses 'hr=192.168.1'
$threw = $false; try { [void](Get-Wanted (Get-Scope)) } catch { $threw = $true }
Check '7 a broken address is refused' $threw

# ---- 8. the whole run, with the certificate store and the network replaced by stand-ins
$ca = Join-Path $Work 'intellibi_root_ca.crt'
$f = New-Hosts 'h8' ("127.0.0.1 localhost`r`n192.168.1.202`tcrm.intellibi.internal`t# IntelliBI Sales CRM`r`n")
. $Script -HostsFile $f -Quiet -CaFile $ca
$Link = Join-Path $Work 'IntelliBI Sign-in.url'
$script:installed = 0; $script:down = @()
function Test-RootTrusted([string]$thumb) { return $false }
function Install-Root([string]$path) { $script:installed++ }
function Test-Connection { return $true }
function Invoke-WebRequest {
    param([string]$Uri, [switch]$UseBasicParsing, [int]$TimeoutSec)
    $h = ([uri]$Uri).Host
    if ($script:down -contains $h) { throw "The remote name could not be resolved: '$h'" }
    $app = @{ 'id.intellibi.internal' = 'IntelliBI Identity'; 'hr.intellibi.internal' = 'HRIntel'; 'ops.intellibi.internal' = 'IntelliBI OperationsIntel'; 'crm.intellibi.internal' = '' }[$h]
    if ($Uri -notlike 'https://*') { throw 'http is not served' }
    return @{ Content = ('{"app":"' + $app + '","version":"2026.12.29"}') }
}
$out = (& { Invoke-PcSetup } 6>&1 | ForEach-Object { [string]$_ })
$code = $out[-1]; $text = ($out -join "`n")
Check '8 run ends with 0' ($code -eq '0')
Check '8 the root certificate was installed once' ($script:installed -eq 1)
Check '8 crm left as it is, three added' ($text -match 'crm\.intellibi\.internal\s+-> 192\.168\.1\.202\s+already there, left as it is' -and ([regex]::Matches($text, '\sadded')).Count -eq 3)
Check '8 four OK lines and the closing line' (([regex]::Matches($text, '(?m)^\s+OK\s+https://')).Count -eq 4 -and $text.Contains('All 4 IntelliBI address(es) open from this PC'))
Check '8 the shortcut points at the sign-in' ((Get-Content $Link) -contains 'URL=https://id.intellibi.internal/')
# the server does not answer for HRIntel: said plainly, the rest still OK, still ends with 0
$script:down = @('hr.intellibi.internal')
$out = (& { Invoke-PcSetup } 6>&1 | ForEach-Object { [string]$_ })
$text = ($out -join "`n")
Check '8 one NOT OK line names hr, three stay OK' ($text -match 'NOT OK\s+https://hr\.intellibi\.internal' -and ([regex]::Matches($text, '(?m)^\s+OK\s+https://')).Count -eq 3 -and $text.Contains('1 of 4 did not answer correctly: hr.intellibi.internal') -and $out[-1] -eq '0')
# a wrong application behind the address is noticed
$script:down = @()
function Invoke-WebRequest { param([string]$Uri, [switch]$UseBasicParsing, [int]$TimeoutSec) return @{ Content = '{"app":"HRIntel","version":"1"}' } }
$text = ((& { Invoke-PcSetup } 6>&1 | ForEach-Object { [string]$_ }) -join "`n")
Check '8 an address that answers as another application is not accepted' ($text -match 'NOT OK\s+https://id\.intellibi\.internal\s+it answered, but not as IntelliBI Sign-in' -and $text -match 'OK\s+https://hr\.intellibi\.internal')
# undo through the run itself: only the sign-in line and the shortcut
. $Script -HostsFile $f -Quiet -CaFile $ca -Remove
$Link = Join-Path $Work 'IntelliBI Sign-in.url'
[void](& { Invoke-PcSetup } 6>&1)
Check '8 -Remove: sign-in line and shortcut gone, the rest stays' ((-not (Raw $f).Contains('id.intellibi.internal')) -and (Raw $f).Contains('hr.intellibi.internal') -and -not (Test-Path $Link))
# no certificate file and the root not trusted: stops before anything is changed
$f = New-Hosts 'h9' ("127.0.0.1 localhost`r`n")
. $Script -HostsFile $f -Quiet -CaFile (Join-Path $Work 'missing.crt')
function Test-RootTrustedByName { return $false }
$threw = $false; try { [void](& { Invoke-PcSetup } 6>&1) } catch { $threw = $true }
Check '9 no certificate: stops, hosts file untouched' ($threw -and (Raw $f) -eq "127.0.0.1 localhost`r`n")

# ---- 10. a name that is there with an old address and does not answer: the person is asked, says Y, it is put right
$f = New-Hosts 'h10' ("127.0.0.1 localhost`r`n192.168.1.50 hr.intellibi.internal # old`r`n")
. $Script -HostsFile $f -CaFile $ca
$Link = Join-Path $Work 'IntelliBI Sign-in.url'
$script:asked = @()
function Read-Host { param([string]$Prompt) $script:asked += $Prompt; return 'Y' }
function Test-RootTrusted([string]$thumb) { return $true }
function Invoke-WebRequest {
    param([string]$Uri, [switch]$UseBasicParsing, [int]$TimeoutSec)
    $h = ([uri]$Uri).Host
    if ($h -eq 'hr.intellibi.internal' -and (Get-HostsIp (Read-HostsLines) $h) -ne '192.168.1.204') { throw 'Unable to connect to the remote server' }
    if ($Uri -notlike 'https://*') { throw 'http is not served' }
    $app = @{ 'id.intellibi.internal' = 'IntelliBI Identity'; 'hr.intellibi.internal' = 'HRIntel'; 'ops.intellibi.internal' = 'IntelliBI OperationsIntel'; 'crm.intellibi.internal' = '' }[$h]
    return @{ Content = ('{"app":"' + $app + '","version":"1"}') }
}
$out = (& { Invoke-PcSetup } 6>&1 | ForEach-Object { [string]$_ })
$text = ($out -join "`n")
Check '10 asked twice: the addresses, then the replacement' ($script:asked.Count -eq 2 -and $script:asked[1] -like '*Replace with the server address*')
Check '10 the old address was first left alone and reported' ($text -match 'hr\.intellibi\.internal\s+-> 192\.168\.1\.50\s+already there, left as it is' -and $text.Contains("hr.intellibi.internal is in this PC's hosts file as 192.168.1.50, the server's address is 192.168.1.204."))
Check '10 after Y: hr points at the server and everything is OK' ((Get-HostsIp (Read-HostsLines) 'hr.intellibi.internal') -eq '192.168.1.204' -and $text.Contains('All 4 IntelliBI address(es) open from this PC') -and -not (Raw $f).Contains('192.168.1.50') -and $out[-1] -eq '0')

Write-Host ''
Write-Host "RESULT: $pass passed, $fail failed"
if ($fail) { exit 1 } else { exit 0 }
