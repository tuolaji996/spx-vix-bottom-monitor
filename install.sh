#!/usr/bin/env bash
# SPX Bottom Monitor — one-line local install (macOS / Linux):
#
#   curl -fsSL https://raw.githubusercontent.com/tuolaji996/spx-vix-bottom-monitor/main/install.sh | bash
#
# Then open http://127.0.0.1:8787
# Re-run the same command to update. Env vars: SPX_DIR (install dir), SPX_PORT (default 8787).
set -euo pipefail

REPO="https://github.com/tuolaji996/spx-vix-bottom-monitor"
DIR="${SPX_DIR:-$HOME/spx-vix-bottom-monitor}"
PORT="${SPX_PORT:-8787}"

say() { printf '\033[1;34m==>\033[0m %s\n' "$*"; }
die() { printf '\033[1;31merror:\033[0m %s\n' "$*" >&2; exit 1; }

command -v python3 >/dev/null || die "python3 3.10+ is required. macOS: brew install python · Ubuntu: sudo apt install python3"
python3 -c 'import sys; sys.exit(0 if sys.version_info >= (3, 10) else 1)' \
  || die "python3 3.10+ is required (found $(python3 -V 2>&1)). macOS: brew install python · or install uv: https://docs.astral.sh/uv/"

if [ -d "$DIR" ] && [ ! -d "$DIR/.git" ] && [ ! -f "$DIR/webapp/server.py" ] && [ -n "$(ls -A "$DIR" 2>/dev/null)" ]; then
  die "$DIR exists and is not an SPX monitor install — remove it or set SPX_DIR to another folder"
fi

if [ -d "$DIR/.git" ]; then
  say "Updating $DIR"
  git -C "$DIR" pull --ff-only --quiet
elif command -v git >/dev/null && [ ! -f "$DIR/webapp/server.py" ]; then
  say "Downloading to $DIR"
  git clone --depth 1 --quiet "$REPO.git" "$DIR"
else
  say "Downloading to $DIR (no git found, using tarball)"
  mkdir -p "$DIR"
  curl -fsSL "$REPO/archive/refs/heads/main.tar.gz" | tar -xz -C "$DIR" --strip-components=1
fi
cd "$DIR"

# Optional: Python env with the official Anthropic SDK (needed only for the Claude provider).
PY=python3
pip_install() {  # $1 = venv python
  if command -v uv >/dev/null; then uv pip install -q -p "$1" -r webapp/requirements.txt; else "$1" -m pip install -q -r webapp/requirements.txt; fi
}
if [ ! -x .venv/bin/python ]; then
  if command -v uv >/dev/null; then uv venv -q -p python3 .venv || rm -rf .venv
  else python3 -m venv .venv >/dev/null 2>&1 || rm -rf .venv
  fi
fi
if [ -x .venv/bin/python ]; then
  if pip_install .venv/bin/python; then
    PY=.venv/bin/python
  else
    say "Installing the Anthropic SDK failed (see the error above) — Claude provider disabled; OpenAI / Gemini / Ollama still work."
    PY=.venv/bin/python
  fi
else
  say "Could not create a virtualenv — Claude provider disabled (OpenAI / Gemini / Ollama still work)."
  say "Fix: install 'uv' (https://docs.astral.sh/uv/) or 'python3-venv', then re-run this installer."
fi

say "Starting SPX Bottom Monitor → http://127.0.0.1:$PORT   (Ctrl+C to stop)"
say "Next time just run:  cd \"$DIR\" && $PY webapp/server.py"
exec "$PY" webapp/server.py --port "$PORT"
