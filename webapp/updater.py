"""Self-update from the official GitHub releases of tuolaji996/spx-vix-bottom-monitor.

Only this one repository is ever contacted. Install kinds:
  git     - fast-forward an official checkout to a release on its tracking branch
  tarball - download the release tarball and copy it over the install (data/ and .venv/ untouched)
  docker  - check only; the image is rebuilt/pulled by the user
"""
from __future__ import annotations

import io
import json
import os
import re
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
OFFICIAL_URL = f"https://github.com/{REPO}"
UPDATE_DEFAULTS = {"auto_check": True, "auto_update": False, "update_time": "03:00"}
RELEASE_TAG = re.compile(r"v?(\d+)\.(\d+)\.(\d+)")
UPDATE_CLOCK = re.compile(r"(?:[01]\d|2[0-3]):[0-5]\d")

_cache: dict = {"at": 0.0, "info": None}
_lock = threading.Lock()
_apply_lock = threading.Lock()
_schedule_lock = threading.Lock()


def current_version() -> str:
    try:
        with open(os.path.join(HERE, "VERSION"), encoding="utf-8") as f:
            return f.read().strip()
    except OSError:
        return "0.0.0"


def vtuple(v: str) -> tuple:
    match = RELEASE_TAG.fullmatch(v or "")
    return tuple(map(int, match.groups())) if match else (0, 0, 0)


def update_settings(current: dict, body: dict) -> dict:
    updated = dict(current)
    for key in ("auto_check", "auto_update"):
        if key in body:
            if type(body[key]) is not bool:
                raise ValueError(f"{key} must be a boolean.")
            updated[key] = body[key]
    if "update_time" in body:
        clock = body["update_time"]
        if not isinstance(clock, str) or not UPDATE_CLOCK.fullmatch(clock):
            raise ValueError("Update time must use HH:MM Eastern Time.")
        updated["update_time"] = clock
    return updated


def install_kind() -> str:
    if os.environ.get("SPX_DOCKER"):
        return "docker"
    if os.path.exists(os.path.join(ROOT, ".git")):
        return "git"
    return "tarball"


def _latest_release() -> dict:
    req = urllib.request.Request(f"https://api.github.com/repos/{REPO}/releases/latest", headers=UA)
    with urllib.request.urlopen(req, timeout=15) as r:
        j = json.load(r)
        tag = j["tag_name"]
        if not isinstance(tag, str) or not RELEASE_TAG.fullmatch(tag):
            raise ValueError("GitHub did not return a stable release tag")
        return {"tag": tag, "name": j.get("name") or tag, "url": f"{OFFICIAL_URL}/releases/tag/{tag}",
            "published_at": j.get("published_at"), "notes": (j.get("body") or "")[:3000]}


def status(auto_check: bool = True, force: bool = False) -> dict:
    """Cached for 6 h (GitHub allows 60 unauthenticated requests/hour per IP)."""
    with _lock:
        fresh = _cache["info"] is not None and time.time() - _cache["at"] < (60 if force else CHECK_EVERY)
        if fresh or not (auto_check or force):
            info = dict(_cache["info"] or {})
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
    can_apply = _tracking_ref() is not None if kind == "git" else kind == "tarball" and os.access(HERE, os.W_OK)
    info.update(current=cur, kind=kind, repo=OFFICIAL_URL,
                available=bool(latest and vtuple(latest["tag"]) > vtuple(cur)),
                can_apply=can_apply, auto_check=auto_check)
    return info


def check(force: bool = False) -> dict:
    return status(force=force)


def _run(cmd: list, **kw) -> str:
    p = subprocess.run(cmd, capture_output=True, text=True, timeout=300, **kw)
    if p.returncode != 0:
        raise RuntimeError(f"{' '.join(cmd[:3])} failed: {(p.stderr or p.stdout).strip()[:400]}")
    return p.stdout


def _git(*args: str) -> str:
    env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
    return _run(["git", "-C", ROOT, *args], env=env).strip()


def _tracking_ref() -> str | None:
    if not shutil.which("git") or not os.access(HERE, os.W_OK):
        return None
    try:
        branch = _git("symbolic-ref", "--quiet", "--short", "HEAD")
        remote = _git("config", "--get", f"branch.{branch}.remote")
        ref = _git("config", "--get", f"branch.{branch}.merge")
        url = _git("remote", "get-url", "--", remote).removesuffix(".git").lower()
        official = (OFFICIAL_URL.lower(), f"git@github.com:{REPO.lower()}", f"ssh://git@github.com/{REPO.lower()}")
        if url not in official or not ref.startswith("refs/heads/"):
            return None
        _git("check-ref-format", ref)
        return ref
    except (OSError, RuntimeError, subprocess.SubprocessError):
        return None


def _protected_path(path: str) -> bool:
    parts = path.split("/")
    return (parts[0] in KEEP or path == "webapp/config.php"
            or parts[:2] in (["webapp", "data"], ["webapp", "vendor"]))


def _apply_git(tag: str, ref: str) -> bool:
    if _git("status", "--porcelain", "--untracked-files=no"):
        raise RuntimeError("The installation has local tracked changes. Save them before updating.")
    before = _git("rev-parse", "HEAD")
    _git("fetch", "--quiet", "--no-tags", "--no-recurse-submodules", "--", OFFICIAL_URL + ".git", ref)
    branch_head = _git("rev-parse", "FETCH_HEAD^{commit}")
    _git("fetch", "--quiet", "--no-tags", "--no-recurse-submodules", "--", OFFICIAL_URL + ".git", f"refs/tags/{tag}")
    release = _git("rev-parse", "FETCH_HEAD^{commit}")
    _git("merge-base", "--is-ancestor", release, branch_head)
    if before == release:
        return False
    if vtuple(_git("show", f"{release}:webapp/VERSION")) != vtuple(tag):
        raise RuntimeError("The released checkout has an unexpected version.")
    changed = _git("diff", "--name-only", "-z", before, release, "--").split("\0")
    if any(_protected_path(path) for path in changed if path):
        raise RuntimeError("The update would overwrite local data or configuration.")
    _git("merge", "--quiet", "--ff-only", "--", release)
    return _git("rev-parse", "HEAD") != before


def _safe_members(tar: tarfile.TarFile, dest: str):
    root = os.path.realpath(dest)
    for m in tar.getmembers():
        if not (m.isfile() or m.isdir()):
            continue
        target = os.path.realpath(os.path.join(dest, m.name))
        if target != root and not target.startswith(root + os.sep):
            continue
        yield m


def _apply_tarball(tag: str) -> None:
    url = f"{OFFICIAL_URL}/archive/refs/tags/{tag}.tar.gz"
    req = urllib.request.Request(url, headers={"User-Agent": UA["User-Agent"]})
    with urllib.request.urlopen(req, timeout=120) as r:
        blob = r.read(64 * 1024 * 1024 + 1)
        if len(blob) > 64 * 1024 * 1024:
            raise RuntimeError("The release archive exceeds the installer's size limit.")
    with tempfile.TemporaryDirectory() as tmp:
        with tarfile.open(fileobj=io.BytesIO(blob), mode="r:gz") as tar:
            tar.extractall(tmp, members=list(_safe_members(tar, tmp)))
        tops = [d for d in os.listdir(tmp) if os.path.isdir(os.path.join(tmp, d))]
        if len(tops) != 1 or not os.path.isfile(os.path.join(tmp, tops[0], "webapp", "server.py")):
            raise RuntimeError("unexpected release archive layout")
        src = os.path.join(tmp, tops[0])
        if vtuple(_read_file(os.path.join(src, "webapp", "VERSION")).strip()) != vtuple(tag):
            raise RuntimeError("The release archive has an unexpected version.")
        _overlay_release(src)


def _read_file(path: str) -> str:
    try:
        with open(path, encoding="utf-8") as handle:
            return handle.read()
    except FileNotFoundError:
        return ""


def _overlay_release(source: str) -> None:
    files = []
    for folder, dirs, names in os.walk(source):
        dirs[:] = [name for name in dirs if not _protected_path(os.path.relpath(os.path.join(folder, name), source).replace(os.sep, "/"))]
        for name in names:
            relative = os.path.relpath(os.path.join(folder, name), source)
            if _protected_path(relative.replace(os.sep, "/")):
                continue
            target = os.path.join(ROOT, relative)
            path = target
            while path != ROOT:
                if os.path.islink(path):
                    raise RuntimeError("The installation contains a symbolic link at a release path.")
                path = os.path.dirname(path)
            files.append((relative, target))
    files.sort(key=lambda entry: entry[0] == os.path.join("webapp", "VERSION"))
    with tempfile.TemporaryDirectory(dir=ROOT) as staging:
        applied = []
        try:
            for index, (relative, target) in enumerate(files):
                os.makedirs(os.path.dirname(target), exist_ok=True)
                replacement = os.path.join(staging, f"new-{index}")
                previous = os.path.join(staging, f"old-{index}") if os.path.exists(target) else None
                shutil.copy2(os.path.join(source, relative), replacement)
                if previous:
                    shutil.copy2(target, previous)
                os.replace(replacement, target)
                applied.append((target, previous))
        except OSError:
            for target, previous in reversed(applied):
                if previous:
                    os.replace(previous, target)
                else:
                    os.unlink(target)
            raise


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
    with _apply_lock:
        info = check(force=True)
        if info.get("error") or not info.get("latest"):
            raise RuntimeError(info.get("error") or "no release found")
        if not info["available"]:
            return {"updated": False, "current": info["current"], "message": "already up to date"}
        if not info["can_apply"]:
            raise RuntimeError("This installation cannot apply the release automatically.")
        old = current_version()
        req_file = os.path.join(HERE, "requirements.txt")
        req_before = _read_file(req_file)
        tag = info["latest"]["tag"]
        if info["kind"] == "git":
            ref = _tracking_ref()
            if ref is None:
                raise RuntimeError("This checkout must track a branch of the official GitHub repository.")
            if not _apply_git(tag, ref):
                return {"updated": False, "current": old, "message": "the released commit is already present"}
        else:
            _apply_tarball(tag)
        warning = _install_requirements() if _read_file(req_file) != req_before else ""
        with _lock:
            _cache["at"] = 0.0
        return {"updated": True, "from": old, "to": current_version(), "warning": warning}


def update_due(now, settings: dict, last_day: str | None) -> bool:
    clock = settings.get("update_time", UPDATE_DEFAULTS["update_time"])
    return (settings.get("auto_update", False) and isinstance(clock, str) and bool(UPDATE_CLOCK.fullmatch(clock))
            and now.strftime("%H:%M") >= clock and last_day != now.date().isoformat())


def run_scheduled(now, settings: dict, load, save) -> dict | None:
    """Check periodically and claim at most one automatic installation attempt per Eastern date."""
    if settings.get("auto_check", True):
        status()
    if not settings.get("auto_update", False):
        return None
    with _schedule_lock:
        filename = "update_schedule.json"
        state = load(filename, {})
        previous = state.get("day") if isinstance(state, dict) else None
        if not update_due(now, settings, previous):
            return None
        if not status(auto_check=False)["can_apply"]:
            return None
        save(filename, {"day": now.date().isoformat()})
        info = status(auto_check=False, force=True)
        if info.get("available") and not info.get("error"):
            return apply()
    return None


def restart_soon(delay: float = 1.0) -> None:
    """Re-exec this server so the new code is loaded (same PID, same arguments)."""
    def go():
        sys.stdout.flush()
        sys.stderr.flush()
        os.execv(sys.executable, [sys.executable] + sys.argv)
    threading.Timer(delay, go).start()
