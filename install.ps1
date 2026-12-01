# SPX Bottom Monitor - one-line install for Windows (PowerShell):
#
#   irm https://raw.githubusercontent.com/tuolaji996/spx-vix-bottom-monitor/main/install.ps1 | iex
#
# Then open http://127.0.0.1:8787
# Re-run the same command to update (the dashboard also updates itself from GitHub releases).
# Env vars: SPX_DIR (install dir), SPX_PORT (default 8787), SPX_REF (branch, default main),
# SPX_SETUP_STORAGE=1 (guided history storage setup), SPX_INSTALL_LANG=zh (Chinese storage wizard).
param([switch]$SetupStorage)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'

$Repo = 'https://github.com/tuolaji996/spx-vix-bottom-monitor'
$Dir  = if ($env:SPX_DIR)  { $env:SPX_DIR }  else { Join-Path $HOME 'spx-vix-bottom-monitor' }
$Port = if ($env:SPX_PORT) { $env:SPX_PORT } else { '8787' }
$Ref  = if ($env:SPX_REF)  { $env:SPX_REF }  else { 'main' }

function Say($m) { Write-Host "==> $m" -ForegroundColor Cyan }

# uv gives us a private Python 3.12 without touching the system (and avoids the Microsoft Store python stub).
$uvDir = Join-Path $HOME '.local\bin'
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
  if (Test-Path (Join-Path $uvDir 'uv.exe')) { $env:Path = "$uvDir;$env:Path" }
}
if (-not (Get-Command uv -ErrorAction SilentlyContinue)) {
  Say 'Installing uv (https://docs.astral.sh/uv/) to get a private Python 3.12'
  $env:UV_NO_MODIFY_PATH = '1'
  Invoke-RestMethod https://astral.sh/uv/install.ps1 | Invoke-Expression
  $env:Path = "$uvDir;$env:Path"
  if (-not (Get-Command uv -ErrorAction SilentlyContinue)) { throw 'uv was installed but not found - open a new PowerShell window and re-run.' }
}

$hasGit = [bool](Get-Command git -ErrorAction SilentlyContinue)
if ((Test-Path $Dir) -and -not (Test-Path "$Dir\.git") -and -not (Test-Path "$Dir\webapp\server.py") -and (Get-ChildItem $Dir -Force | Select-Object -First 1)) {
  throw "$Dir exists and is not an SPX monitor install - remove it or set SPX_DIR to another folder"
}
if ((Test-Path "$Dir\.git") -and $hasGit) {
  Say "Updating $Dir"
  git -C $Dir pull --ff-only --quiet
  if ($LASTEXITCODE -ne 0) { throw 'git pull failed' }
} elseif ($hasGit -and -not (Test-Path "$Dir\webapp\server.py")) {
  Say "Downloading to $Dir"
  git clone --depth 1 --quiet --branch $Ref "$Repo.git" $Dir
  if ($LASTEXITCODE -ne 0) { throw 'git clone failed' }
} else {
  Say "Downloading to $Dir (zip)"
  $zip = Join-Path $env:TEMP "spx-monitor-$([guid]::NewGuid()).zip"
  $tmp = Join-Path $env:TEMP "spx-monitor-$([guid]::NewGuid())"
  Invoke-WebRequest "$Repo/archive/refs/heads/$Ref.zip" -OutFile $zip -UseBasicParsing
  Expand-Archive $zip -DestinationPath $tmp -Force
  $src = Get-ChildItem $tmp -Directory | Select-Object -First 1
  New-Item -ItemType Directory -Force -Path $Dir | Out-Null
  Copy-Item -Path "$($src.FullName)\*" -Destination $Dir -Recurse -Force
  Remove-Item $zip, $tmp -Recurse -Force
}
Set-Location $Dir

$py = Join-Path $Dir '.venv\Scripts\python.exe'
if (-not (Test-Path $py)) {
  uv venv -q -p 3.12 .venv
  if ($LASTEXITCODE -ne 0) { throw 'uv could not set up Python 3.12' }
}
uv pip install -q -p $py -r webapp\requirements.txt
if ($LASTEXITCODE -ne 0) { throw 'installing requirements failed (see the error above)' }

$env:PYTHONUTF8 = '1'
if ($SetupStorage -or $env:SPX_SETUP_STORAGE -eq '1') {
  Say 'Configuring Level history storage'
  & $py webapp\setup_storage.py
  if ($LASTEXITCODE -ne 0) { throw 'Level history storage setup did not complete' }
}

Say "Starting SPX Bottom Monitor -> http://127.0.0.1:$Port   (Ctrl+C to stop)"
Say "Next time just run:  cd `"$Dir`"; .venv\Scripts\python.exe webapp\server.py"
& $py webapp\server.py --port $Port
