# ===========================================================================
#  IntelliBI Identity - DELL release  (run via Identity_Deploy_Dell.bat)
#    1. pre-checks (git, branch dev, GitHub not ahead, nothing secret about to be committed),
#    2. tests (the Identity suite, without the real-browser tests),
#    3. summary and your Y/N,
#    4. commit on dev,
#    5. push dev -> main -> prod.
#  Ends with a banner: PUBLISHED / NOT PUBLISHED. It never force-pushes.
# ===========================================================================
param([switch]$Retest, [switch]$Serial)
$ErrorActionPreference = 'Continue'
$env:GIT_TERMINAL_PROMPT = '0'
$Here = $PSScriptRoot
$Repo = Split-Path $Here -Parent
$App  = Join-Path $Repo 'identity_app'
$Url  = 'https://github.com/intellibiinnovation0101-bit/IntelliBI_Identity_Automation.git'
. (Join-Path $PSScriptRoot 'fasttest.ps1')        # 30-Dec-2026: parallel tests, failures re-run alone, skipped when nothing changed
$LogDir = Join-Path $Here 'logs'
New-Item -ItemType Directory -Force -Path $LogDir | Out-Null
$Log = Join-Path $LogDir ("dell_{0}.log" -f (Get-Date -Format 'yyyyMMdd_HHmmss'))
try { Start-Transcript -Path $Log | Out-Null } catch {}
$t0 = Get-Date
$SecretRx = '(?i)(\.key$|\.pfx$|\.p12$|\.secret$|\.db$|/credentials/(?!\.gitkeep)|/certs/|identity_public\.pem$|/config\.yaml$|/sso\.json$)'

function Git([string[]]$GitArgs) {
    $out = & cmd.exe /c "git -c safe.directory=* -C `"$Repo`" $($GitArgs -join ' ') 2>&1"
    return @{ code = $LASTEXITCODE; out = ($out -join "`n") }
}
$script:StepTimes = @(); $script:StepCur = $null
function Close-Step { if ($script:StepCur) { $script:StepTimes += ,@($script:StepCur[0], ((Get-Date) - $script:StepCur[1]).TotalSeconds); $script:StepCur = $null } }
function Step([string]$t) { Close-Step; $script:StepCur = @($t, (Get-Date)); Write-Host ""; Write-Host $t -ForegroundColor Cyan }
function Ok([string]$t)   { Write-Host "      OK  $t" -ForegroundColor Green }
function Warn([string]$t) { Write-Host "      !   $t" -ForegroundColor Yellow }
function Done([bool]$ok, [string]$detail) {
    $secs = [int]((Get-Date) - $t0).TotalSeconds
    Write-Host ""
    Write-Host ("=" * 78)
    if ($ok) { Write-Host "  PUBLISHED" -ForegroundColor Green } else { Write-Host "  NOT PUBLISHED" -ForegroundColor Red }
    Write-Host "  $detail"
    Close-Step
    $slow = @($script:StepTimes | Where-Object { $_[1] -ge 5 } | ForEach-Object { "{0} {1}:{2:00}" -f ((($_[0] -replace '^\[\d+/\d+\] ', '') -split ' \(')[0]), [int][Math]::Floor($_[1] / 60), [int]($_[1] % 60) })
    if ($slow.Count) { Write-Host ("  Time per step: " + ($slow -join ' | ')) -ForegroundColor DarkGray }
    Write-Host "  ($secs s - log: $Log)"
    Write-Host ("=" * 78)
    try { Stop-Transcript | Out-Null } catch {}
    if ($ok) { exit 0 } else { exit 1 }
}

Write-Host ("=" * 78)
Write-Host "  IntelliBI Identity deployment - Dell (release)" -ForegroundColor Cyan
Write-Host ("  {0}   log: {1}" -f (Get-Date -Format 'dd-MMM-yyyy HH:mm:ss'), $Log)
Write-Host ("=" * 78)

# ---------------------------------------------------------------- 1. pre-checks
Step "[1/5] Pre-checks"
if (-not (Get-Command git -ErrorAction SilentlyContinue)) { Done $false "git is not installed on this PC." }
Set-Location $Repo
Remove-Item (Join-Path $Repo '.git\index.lock') -Force -ErrorAction SilentlyContinue
if (-not (Test-Path (Join-Path $Repo '.git'))) { $r = Git @('init'); if ($r.code -ne 0) { Done $false "git init failed: $($r.out)" } }
if (-not ((Git @('remote')).out)) { $r = Git @('remote','add','origin',$Url); if ($r.code -ne 0) { Done $false "git remote add failed: $($r.out)" } }
$cur = (Git @('branch','--show-current')).out.Trim()
if ($cur -ne 'dev') {
    $r = Git @('show-ref','--verify','--quiet','refs/heads/dev')
    if ($r.code -eq 0) { $r = Git @('checkout','dev') } else { $r = Git @('checkout','-b','dev') }
    if ($r.code -ne 0) { Done $false "cannot switch to dev: $($r.out)" }
}
$r = Git @('fetch','origin'); if ($r.code -ne 0) { Done $false "cannot reach GitHub: $($r.out)" }
$hasRemoteDev = ((Git @('rev-parse','--verify','--quiet','origin/dev')).code -eq 0)
if ($hasRemoteDev) {
    $behind = [int](Git @('rev-list','--count','HEAD..origin/dev')).out.Trim()
    if ($behind -gt 0) { Done $false "GitHub has $behind newer commit(s) on dev than this PC. Do not publish; ask for help." }
}
Ok "Repo $Repo (dev), up to date with GitHub."
$r = Git @('add','-A'); if ($r.code -ne 0) { Done $false "git add failed: $($r.out)" }
$staged = @((Git @('diff','--cached','--name-only')).out -split "`n" | Where-Object { $_ })
$bad = @($staged | Where-Object { $_ -match $SecretRx })
if ($bad.Count -gt 0) { Git @('reset','-q') | Out-Null; Done $false ("these files must never be committed: " + ($bad -join ', ')) }
if ($hasRemoteDev) { $ahead = [int](Git @('rev-list','--count','origin/dev..HEAD')).out.Trim() } else { $ahead = 1 }
if ($staged.Count -eq 0 -and $ahead -eq 0) { Done $false "Nothing new to release." }
Ok ("{0} changed file(s) will be part of this release." -f $staged.Count)
$staged | Select-Object -First 15 | ForEach-Object { Write-Host "          $_" }
if ($staged.Count -gt 15) { Write-Host "          ... and $($staged.Count - 15) more" }

# ---------------------------------------------------------------- 2. tests
Step "[2/5] Tests (blocking: the Identity suite; the real-browser tests are skipped here)"
$havePy = [bool](Get-Command py -ErrorAction SilentlyContinue)
$havePython = [bool](Get-Command python -ErrorAction SilentlyContinue)
if (-not ($havePy -or $havePython)) { Git @('reset','-q') | Out-Null; Done $false "Python 3 is not installed on this PC." }
$venv = Join-Path $Here '.venv'
$vpy  = Join-Path $venv 'Scripts\python.exe'
if (-not (Test-Path $vpy)) {
    Write-Host "      creating the test environment (first time only, about a minute) ..."
    if ($havePy) { & py -3 -m venv $venv } else { & python -m venv $venv }
}
if (-not (Test-Path $vpy)) { Git @('reset','-q') | Out-Null; Done $false "could not create the test environment ($venv)." }
$req = Join-Path $App 'requirements.txt'
$stamp = Join-Path $venv 'req.sha256'
$h = (Get-FileHash $req -Algorithm SHA256).Hash
if (-not (Test-Path $stamp) -or ((Get-Content $stamp -ErrorAction SilentlyContinue) -ne $h)) {
    Write-Host "      installing packages ..."
    & $vpy -m pip install -q --disable-pip-version-check -r $req
    if ($LASTEXITCODE -ne 0) { Git @('reset','-q') | Out-Null; Done $false "pip install failed." }
    Set-Content -Path $stamp -Value $h
}
Push-Location $App
$ft = Invoke-FastPytest -Py $vpy -BaseArgs @('-m','pytest','-o','addopts=','-q','-p','no:cacheprovider','--ignore=tests\test_browser.py','--ignore=tests\test_alerts_browser.py') `
    -Repo $Repo -WorkDir $App -StateFile (Join-Path $LogDir 'tests_ok.json') -Retest:$Retest -Serial:$Serial -Extra ($h)
$code = $ft.Rc
$lines = $ft.Output
Pop-Location
$summary = $ft.Summary
if ($code -ne 0) {
    $lines | Select-Object -Last 25 | ForEach-Object { Write-Host "      $_" }
    Git @('reset','-q') | Out-Null
    Done $false "Identity tests FAILED: $summary - nothing was committed or published."
}
Ok "Identity tests: $summary"

# ---------------------------------------------------------------- 3. approval
Step "[3/5] Approval"
Write-Host "      Release: $($staged.Count) changed file(s); tests: $summary"
$a = Read-Host "      Publish this release to GitHub (dev, main, prod)? (Y/N)"
if ($a -notmatch '^(y|yes)$') { Git @('reset','-q') | Out-Null; Done $false "You answered N - nothing was committed or published." }
$msg = "Identity release " + (Get-Date -Format 'yyyy.MM.dd HH:mm')

# ---------------------------------------------------------------- 4. commit
Step "[4/5] Committing on dev"
if ($staged.Count -gt 0) {
    $r = Git @('commit','-q','-m',"`"$msg`""); if ($r.code -ne 0) { Done $false "git commit failed: $($r.out)" }
    Ok "committed: $msg"
} else { Ok "nothing new to commit (earlier commits are pushed)" }

# ---------------------------------------------------------------- 5. push
Step "[5/5] Pushing dev, main, prod"
$r = Git @('push','-u','origin','dev'); Write-Host $r.out
if ($r.code -ne 0) { Done $false "git push dev failed (see above). Nothing further was done." }
foreach ($pair in @(@('main','dev'), @('prod','main'))) {
    $to = $pair[0]; $from = $pair[1]
    $r = Git @('show-ref','--verify','--quiet',"refs/heads/$to")
    if ($r.code -ne 0) {
        $r = Git @('branch',$to,$from); if ($r.code -ne 0) { Done $false "cannot create $to : $($r.out)" }
    }
    $r = Git @('checkout',$to); if ($r.code -ne 0) { Git @('checkout','dev') | Out-Null; Done $false "cannot switch to $to : $($r.out)" }
    if ((Git @('rev-parse','--verify','--quiet',"origin/$to")).code -eq 0) {
        $r = Git @('merge',"origin/$to",'--no-edit','--allow-unrelated-histories')
        if ($r.code -ne 0) { Git @('merge','--abort') | Out-Null; Git @('checkout','dev') | Out-Null; Done $false "merge of origin/$to failed (a conflict): ask for help. $($r.out)" }
    }
    $r = Git @('merge',$from,'--no-edit')
    if ($r.code -ne 0) { Git @('merge','--abort') | Out-Null; Git @('checkout','dev') | Out-Null; Done $false "merge of $from into $to failed (a conflict): ask for help. $($r.out)" }
    $r = Git @('push','-u','origin',$to); Write-Host $r.out
    if ($r.code -ne 0) { Git @('checkout','dev') | Out-Null; Done $false "git push $to failed (see above)." }
}
Git @('checkout','dev') | Out-Null
$head = (Git @('log','-1','--oneline')).out.Trim()
Done $true "dev, main and prod are on GitHub: $head. Now run Identity_Deploy_OfficePC.bat on the Office PC."
