#!/usr/bin/env bash
# SPX Bottom Monitor — one-line local install (macOS / Linux):
#
#   curl -fsSL https://raw.githubusercontent.com/tuolaji996/spx-vix-bottom-monitor/main/install.sh | bash
#
# Then open http://127.0.0.1:8787
# Re-run the same command to update. Env vars: SPX_DIR (install dir), SPX_PORT (default 8787),
# SPX_REF (branch to install, default main), SPX_SETUP_STORAGE=1 (guided history storage setup).
# SPX_INSTALL_LANG=zh displays the storage wizard in Chinese.
set -euo pipefail

REPO="https://github.com/tuolaji996/spx-vix-bottom-monitor"
DIR="${SPX_DIR:-$HOME/spx-vix-bottom-monitor}"
PORT="${SPX_PORT:-8787}"
REF="${SPX_REF:-main}"
SETUP_STORAGE="${SPX_SETUP_STORAGE:-0}"

say() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
die() { printf '\033[1;31merror:\033[0m %s\n' "$*" >&2; exit 1; }

if [ "${1:-}" = "--setup-storage" ]; then
  SETUP_STORAGE=1
  shift
fi
[ "$#" -eq 0 ] || die "usage: bash install.sh [--setup-storage]"

# A working python3 >= 3.10? (On macOS without Xcode tools, /usr/bin/python3 and git are stubs that fail.)
SYS_PY=""
if python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; then SYS_PY=python3; fi
HAS_GIT=""
if git --version >/dev/null 2>&1; then HAS_GIT=1; fi

# No suitable Python (e.g. stock macOS ships 3.9): use uv, which downloads its own Python 3.12 into ~/.local.
if [ -z "$SYS_PY" ] && ! command -v uv >/dev/null; then
  [ -x "$HOME/.local/bin/uv" ] && export PATH="$HOME/.local/bin:$PATH"
fi
if [ -z "$SYS_PY" ] && ! command -v uv >/dev/null; then
  say "Python 3.10+ not found — installing uv (https://docs.astral.sh/uv/) to get a private Python 3.12"
  curl -LsSf https://astral.sh/uv/install.sh | env UV_NO_MODIFY_PATH=1 sh >/dev/null \
    || die "could not install uv. Install Python 3.10+ (macOS: brew install python) and re-run."
  export PATH="$HOME/.local/bin:$PATH"
  command -v uv >/dev/null || die "uv installed but not found on PATH — open a new terminal and re-run."
fi

if [ -d "$DIR" ] && [ ! -d "$DIR/.git" ] && [ ! -f "$DIR/webapp/server.py" ] && [ -n "$(ls -A "$DIR" 2>/dev/null)" ]; then
  die "$DIR exists and is not an SPX monitor install — remove it or set SPX_DIR to another folder"
fi

if [ -d "$DIR/.git" ] && [ -n "$HAS_GIT" ]; then
  say "Updating $DIR"
  git -C "$DIR" pull --ff-only --quiet
elif [ -n "$HAS_GIT" ] && [ ! -f "$DIR/webapp/server.py" ]; then
  say "Downloading to $DIR"
  git clone --depth 1 --quiet --branch "$REF" "$REPO.git" "$DIR"
else
  say "Downloading to $DIR (using tarball)"
  mkdir -p "$DIR"
  curl -fsSL "$REPO/archive/refs/heads/$REF.tar.gz" | tar -xz -C "$DIR" --strip-components=1
fi
cd "$DIR"

# Python env with the optional Claude and MySQL dependencies.
PY="${SYS_PY:-}"
pip_install() {  # $1 = venv python
  if command -v uv >/dev/null; then uv pip install -q -p "$1" -r webapp/requirements.txt; else "$1" -m pip install -q -r webapp/requirements.txt; fi
}
if [ -x .venv/bin/python ] && ! .venv/bin/python -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' >/dev/null 2>&1; then
  rm -rf .venv  # left over from an older Python
fi
if [ ! -x .venv/bin/python ]; then
  if [ -z "$SYS_PY" ]; then uv venv -q -p 3.12 .venv || die "uv could not set up Python 3.12"
  elif command -v uv >/dev/null; then uv venv -q -p python3 .venv || rm -rf .venv
  else python3 -m venv .venv >/dev/null 2>&1 || rm -rf .venv
  fi
fi
if [ -x .venv/bin/python ]; then
  if pip_install .venv/bin/python; then
    PY=.venv/bin/python
  else
    say "Installing optional dependencies failed (see above). Claude and MySQL may be unavailable."
    PY=.venv/bin/python
  fi
else
  say "Could not create a virtualenv. Claude and MySQL may be unavailable."
  say "Fix: install 'uv' (https://docs.astral.sh/uv/) or 'python3-venv', then re-run this installer."
fi

if [ "$SETUP_STORAGE" = "1" ]; then
  say "Configuring Level history storage"
  if [ -t 0 ]; then
    "$PY" webapp/setup_storage.py
  elif ( : </dev/tty ) 2>/dev/null; then
    "$PY" webapp/setup_storage.py </dev/tty
  else
    die "guided storage setup needs an interactive terminal"
  fi
fi

say "Starting SPX Bottom Monitor → http://127.0.0.1:$PORT   (Ctrl+C to stop)"
say "Next time just run:  cd \"$DIR\" && $PY webapp/server.py"
exec "$PY" webapp/server.py --port "$PORT"
