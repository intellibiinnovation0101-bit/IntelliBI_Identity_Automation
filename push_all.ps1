# ===========================================================================
#  push_all.ps1  -  commit the latest code and push dev -> main -> prod
#  (IntelliBI_Identity_Automation)    Run on the Dell from this repo folder:
#      powershell -ExecutionPolicy Bypass -File .\push_all.ps1 -Message "Identity: what changed"
#
#  1. checks that no key / certificate / secret / database is about to be committed (STOPS if so),
#  2. commits everything else on dev (skips the commit if nothing changed),
#  3. pushes dev, merges into main and pushes, merges into prod and pushes, returns to dev.
#  The first run also creates main and prod. It never force-pushes and stops at the first problem.
#  The Office PC then runs  identity_app\packaging\Update Identity.bat  (see README).
# ===========================================================================
param([string]$Message = "Identity: update")

$ErrorActionPreference = 'Stop'
$Repo = "C:\Users\vaibh\Documents\IntelliBI Automation\IntelliBI_Identity_Automation"
$Url  = "https://github.com/intellibiinnovation0101-bit/IntelliBI_Identity_Automation.git"

function Step([string]$text) { Write-Host ""; Write-Host "==> $text" -ForegroundColor Cyan }
function Must([string]$what) {
    if ($LASTEXITCODE -ne 0) { throw "FAILED: $what  (see the git output above). Nothing further was done." }
}

Set-Location $Repo
Remove-Item .git\index.lock -Force -ErrorAction SilentlyContinue

Step "Making sure the repository is set up"
if (-not (Test-Path .git)) { git init | Out-Null; Must "git init" }
$remote = (git remote 2>$null)
if (-not $remote) { git remote add origin $Url; Must "git remote add" }
$cur = (git branch --show-current)
if ($cur -ne 'dev') {
    git rev-parse --verify dev 2>$null | Out-Null
    if ($LASTEXITCODE -eq 0) { git checkout dev | Out-Null } else { git checkout -b dev | Out-Null }
    Must "git checkout dev"
}

Step "Committing your latest changes on dev"
git add -A; Must "git add -A"
# never let a key, certificate, secret or database in (the .gitignore should already keep them out)
$bad = @(git diff --cached --name-only | Where-Object { $_ -match '(?i)(\.key$|\.pfx$|\.p12$|\.secret$|\.db$|/credentials/(?!\.gitkeep)|/certs/|identity_public\.pem$|/config\.yaml$|/sso\.json$)' })
if ($bad.Count -gt 0) {
    git reset -q
    throw ("STOPPED - these files must never be committed: " + ($bad -join ', ') + ". Nothing was committed.")
}
git diff --cached --quiet
if ($LASTEXITCODE -ne 0) {
    git commit -q -m $Message; Must "git commit"
    Write-Host "    committed: $Message"
} else {
    Write-Host "    nothing new to commit"
}

Step "Checking history for key / certificate / secret files"
$hist = @(git log --all --name-only --format= | Where-Object { $_ -match '(?i)(\.key$|\.pfx$|\.p12$|\.secret$|\.db$|/credentials/(?!\.gitkeep)|/certs/|identity_public\.pem$)' } | Select-Object -Unique)
if ($hist.Count -gt 0) { throw ("STOPPED - found in history: " + ($hist -join ', ') + ". Do not push; ask for help.") }
Write-Host "    clean."

Step "Pushing dev"
git push -u origin dev; Must "git push origin dev"

foreach ($pair in @(@('main','dev'), @('prod','main'))) {
    $to = $pair[0]; $from = $pair[1]
    Step "Merging $from into $to and pushing"
    git rev-parse --verify $to 2>$null | Out-Null
    if ($LASTEXITCODE -ne 0) { git branch $to $from; Must "git branch $to" }
    git checkout $to | Out-Null; Must "git checkout $to"
    git merge $from --no-edit; Must "git merge $from (resolve the conflict, then run this script again)"
    git push -u origin $to; Must "git push origin $to"
}

git checkout dev | Out-Null
Write-Host ""
Write-Host "ALL PUSHED OK  (dev, main, prod are up to date on GitHub). You are back on dev." -ForegroundColor Green
