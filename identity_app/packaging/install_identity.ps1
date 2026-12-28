# ===========================================================================
#  IntelliBI Identity - FIRST INSTALLATION on the Office PC (one double-click: "Install IntelliBI Identity.bat")
#  Steps, in order; each one is safe to run again:
#    1. Python environment (.venv) and packages           4. start-up task (starts at boot, restarted if it stops)
#    2. config.yaml (from config.example.yaml)            5. the internal address https://id.intellibi.internal
#    3. certificate files present                            (own IP, port 443 forward, firewall, hosts, trust) - undone
#       (certs\identity.crt/.key + intellibi_root_ca.crt)    automatically if any check fails
#  It does NOT touch SalesIntel, OperationsIntel or HRIntel, and it does not switch the sign-in on in any of them
#  (that is the next, separate step: "Switch On IntelliBI Sign-in (shadow).bat").
# ===========================================================================
param([string]$Ip = '192.168.1.205')
$ErrorActionPreference = 'Stop'
$Here = $PSScriptRoot
$Root = Split-Path $Here -Parent
Set-Location $Root
$Venv = Join-Path $Root '.venv'
$Py   = Join-Path $Venv 'Scripts\python.exe'

function Step([string]$m) { Write-Host ''; Write-Host $m -ForegroundColor Cyan }
function Find-Python {
    $cands = @()
    foreach ($n in @('py', 'python')) { $c = Get-Command $n -ErrorAction SilentlyContinue; if ($c) { $cands += , @($c.Source, $(if ($n -eq 'py') { '-3' } else { '' })) } }
    $parent = Split-Path (Split-Path $Root -Parent) -Parent
    foreach ($r in @('IntelliBI_HR_Automation', 'IntelliBI_Sales_Automation', 'IntelliBI_Operations_Automation')) {
        $v = Join-Path (Join-Path $parent $r) '.venv\Scripts\python.exe'
        if (Test-Path $v) { $cands += , @($v, '') }
    }
    foreach ($c in $cands) {
        try {
            $args2 = @(); if ($c[1]) { $args2 += $c[1] }; $args2 += @('-c', 'import sys; print(1 if sys.version_info[:2] >= (3, 9) else 0)')
            $o = & $c[0] @args2 2>$null
            if ("$o".Trim() -eq '1') { return $c }
        } catch {}
    }
    return $null
}

Write-Host '=== IntelliBI Identity - installation on this PC ===' -ForegroundColor Green
Write-Host "    Folder: $Root"

Step '[1/5] Python environment ...'
if (-not (Test-Path $Py)) {
    $c = Find-Python
    if (-not $c) { throw 'No Python 3.9+ found on this PC (py / python / the HRIntel environment). Install Python from python.org (tick "Add to PATH") and run this again. Nothing was changed.' }
    $a = @(); if ($c[1]) { $a += $c[1] }; $a += @('-m', 'venv', $Venv)
    & $c[0] @a
    if ($LASTEXITCODE -or -not (Test-Path $Py)) { throw 'Could not create the Python environment (.venv). Nothing else was changed.' }
}
& $Py -m pip install --disable-pip-version-check -q -r (Join-Path $Root 'requirements.txt')
if ($LASTEXITCODE) { throw 'pip could not install the packages (is the PC online?). Run this again when it is.' }
Write-Host '      OK.'

Step '[2/5] config.yaml ...'
$cfg = Join-Path $Root 'config.yaml'
if (-not (Test-Path $cfg)) { Copy-Item (Join-Path $Root 'config.example.yaml') $cfg; Write-Host '      created from config.example.yaml.' }
else { Write-Host '      already there - kept.' }
$hrdb = & $Py -c "import yaml,os; c=yaml.safe_load(open(r'$cfg')) or {}; print(os.path.abspath(os.path.join(r'$Root', c.get('hr_db_path',''))))"
if (Test-Path $hrdb) { Write-Host "      Employee Master: $hrdb" }
else { Write-Warning "The HRIntel database was not found at $hrdb. Set hr_db_path in config.yaml to HRIntel's data\hrintel.db before the people can be loaded." }

Step '[3/5] Certificate files ...'
foreach ($f in @('identity.crt', 'identity.key', 'intellibi_root_ca.crt')) {
    if (-not (Test-Path (Join-Path $Root "certs\$f"))) { throw "certs\$f is missing. It comes in the identity package made on the Dell. Nothing else was changed." }
}
Write-Host '      OK.'

Step '[3b] Employee IDs, names and the access matrix ...'
if (Test-Path $hrdb) {
    & $Py (Join-Path $Root 'tools\align_hr_names.py') --db $hrdb --apply
    if ($LASTEXITCODE) { throw 'align_hr_names failed (see above).' }
}
& $Py (Join-Path $Root 'tools\provision.py') --seed
if ($LASTEXITCODE) { throw 'provision failed (see above).' }

Step '[4/5] Automatic start-up ...'
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Here 'install_autostart.ps1')
if ($LASTEXITCODE) { throw 'The start-up task could not be installed (see above).' }

Step '[5/5] Internal address https://id.intellibi.internal ...'
& powershell -NoProfile -ExecutionPolicy Bypass -File (Join-Path $Here 'setup_internal_url.ps1') -Ip $Ip
if ($LASTEXITCODE) { throw 'The internal address was not set up (it undid itself; see logs\setup_internal_url.log).' }

Write-Host ''
Write-Host 'DONE. IntelliBI Identity is installed, starts by itself and answers at https://id.intellibi.internal/' -ForegroundColor Green
Write-Host 'Next: "Switch On IntelliBI Sign-in (shadow).bat" (the applications keep their own login; an IntelliBI button appears beside it).'
