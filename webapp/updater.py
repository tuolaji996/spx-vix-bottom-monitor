"""Self-update from the official GitHub releases of tuolaji996/spx-vix-bottom-monitor.

Only this one repository is ever contacted. Install kinds:
  git     - `git pull --ff-only` on the cloned branch (what install.sh / install.ps1 set up)
  tarball - download the release tarball and copy it over the install (data/ and .venv/ untouched)
  docker  - check only; the image is rebuilt/pulled by the user
"""
from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import urllib.request

REPO = "tuolaji996/spx-vix-bottom-monitor"
HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
CHECK_EVERY = 6 * 3600
UA = {"User-Agent": "spx-bottom-monitor-updater", "Accept": "application/vnd.github+json"}
KEEP = {"data", ".venv", ".git"}            # never overwritten by a tarball update

_cache: dict = {"at": 0.0, "info": None}
_lock = threading.Lock()


def current_version() -> str:
    try:
        with open(os.path.join(HERE, "VERSION"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return "0.0.0"


def vtuple(v: str) -> tuple:
    out = []
    for part in (v or "").strip().lstrip("vV").split("."):
        digits = "".join(ch for ch in part if ch.isdigit())
        out.append(int(digits) if digits else 0)
    return tuple((out + [0, 0, 0])[:3])


def install_kind() -> str:
    if os.environ.get("SPX_DOCKER"):
        return "docker"
    if os.path.isdir(os.path.join(ROOT, ".git")) and shutil.which("git"):
        return "git"
    return "tarball"


def _latest_release() -> dict:
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases/latest", headers=UA)
    with urllib.request.urlopen(req, timeout=15) as r:
        j = json.load(r)
    return {"tag": j["tag_name"], "name": j.get("name") or j["tag_name"], "url": j.get("html_url"),
            "published_at": j.get("published_at"), "notes": (j.get("body") or "")[:3000]}


def check(force: bool = False) -> dict:
    """Cached for 6 h (GitHub allows 60 unauthenticated requests/hour per IP)."""
    with _lock:
        fresh = _cache["info"] is not None and time.time() - _cache["at"] < (60 if force else CHECK_EVERY)
        if fresh:
            info = dict(_cache["info"])
        else:
            info = {"error": None}
            try:
                info["latest"] = _latest_release()
            except Exception as e:  # offline, rate-limited, ...
                info["error"] = f"update check failed: {e}"
                info["latest"] = (_cache["info"] or {}).get("latest")
            info["checked_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            _cache.update(at=time.time(), info=dict(info))
    cur, kind = current_version(), install_kind()
    latest = info.get("latest")
    info.update(current=cur, kind=kind, repo=f"https://github.com/{REPO}",
                available=bool(latest and vtuple(latest["tag"]) > vtuple(cur)),
                can_apply=kind in ("git", "tarball"))
    return info


def _run(cmd: list, **kw) -> str:
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=300, **kw)
    if p.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd[:3])} failed: {(p.stderr or p.stdout).strip()[:400]}")
    return p.stdout


def _safe_members(tar: tarfile.TarFile, dest: str):
    root = os.path.realpath(dest)
    for m in tar.getmembers():
        if m.issym() or m.islnk() or m.isdev():
            continue
        target = os.path.realpath(os.path.join(dest, m.name))
        if target != root and not target.startswith(root + os.sep):
            continue
        yield m


def _apply_tarball(tag: str) -> None:
    url = f"https://github.com/{REPO}/archive/refs/tags/{tag}.tar.gz"
    req = urllib.request.Request(url, headers={"User-Agent": UA["User-Agent"]})
    with urllib.request.urlopen(req, timeout=120) as r:
        blob = r.read()
    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tar:
            tar.extractall(tmp, members=list(_safe_members(tar, tmp)))
        tops = [d for d in os.listdir(tmp) if os.path.isdir(os.path.join(tmp, d))]
        if len(tops) != 1 or not os.path.isfile(os.path.join(tmp, tops[0], "webapp", "server.py")):
            raise RuntimeError("unexpected release archive layout")
        src = os.path.join(tmp, tops[0])
        for name in os.listdir(src):
            if name in KEEP:
                continue
            s, d = os.path.join(src, name), os.path.join(ROOT, name)
            if os.path.isdir(s):
                shutil.copytree(s, d, dirs_exist_ok=True)
            else:
                shutil.copy2(s, d)


def _install_requirements() -> str:
    req = os.path.join(HERE, "requirements.txt")
    if shutil.which("uv"):
        cmd = ["uv", "pip", "install", "-q", "-p", sys.executable, "-r", req]
    else:
        cmd = [sys.executable, "-m", "pip", "install", "-q", "-r", req]
    try:
        _run(cmd)
        return ""
    except Exception as e:
        return f"dependencies not updated ({e}); the Claude provider may need: pip install -r webapp/requirements.txt"


def apply() -> dict:
    """Update to the latest release. Caller restarts the process afterwards."""
    info = check(force=True)
    if not info.get("latest"):
        raise RuntimeError(info.get("error") or "no release found")
    if not info["available"]:
        return {"updated": False, "current": info["current"], "message": "already up to date"}
    if not info["can_apply"]:
        raise RuntimeError("this install cannot update itself (Docker: rebuild the image)")
    old = current_version()
    req_file = os.path.join(HERE, "requirements.txt")
    req_before = open(req_file, encoding="utf-8").read() if os.path.exists(req_file) else ""
    if info["kind"] == "git":
        _run(["git", "-C", ROOT, "pull", "--ff-only", "--quiet"])   # the branch the installer cloned (main by default)
    else:
        _apply_tarball(info["latest"]["tag"])
    warning = ""
    req_after = open(req_file, encoding="utf-8").read() if os.path.exists(req_file) else ""
    if req_after != req_before:
        warning = _install_requirements()
    with _lock:
        _cache["at"] = 0.0
    return {"updated": True, "from": old, "to": current_version(), "warning": warning}


def restart_soon(delay: float = 1.0) -> None:
    """Re-exec this server so the new code is loaded (same PID, same arguments)."""
    def go():
        sys.stdout.flush()
        sys.stderr.flush()
        os.execv(sys.executable, [sys.executable] + sys.argv)
    threading.Timer(delay, go).start()
