"""Standalone desktop release updater. No input or game integration."""
import hashlib
import json
import logging
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.parse
import urllib.request

REPO = "Mxxchxi/Aimbot"
API = f"https://api.github.com/repos/{REPO}/releases/latest"
MAX_EXE = 256 * 1024 * 1024
TAG = re.compile(r"v(\d+)\.(\d+)\.(\d+)-build\.(\d+)\.(\d+)")
try:
    from utils.build_version import BUILD_TAG
except ImportError:
    BUILD_TAG = "v0.1.6-build.0.0"


def version(tag):
    m = TAG.fullmatch(tag)
    if not m:
        raise ValueError("Unsupported release tag")
    return tuple(map(int, m.groups()))


def safe_url(url):
    u = urllib.parse.urlsplit(url)
    host = u.hostname or ""
    if u.scheme != "https" or u.username or u.password or u.port not in (None, 443):
        raise ValueError("Invalid update URL")
    if host not in ("github.com", "api.github.com") and not host.endswith(".githubusercontent.com"):
        raise ValueError("Untrusted update host")
    return url


class Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        safe_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def request(url):
    req = urllib.request.Request(safe_url(url), headers={"User-Agent": "Aimbot-Desktop-Updater/1", "Accept": "application/json" if url == API else "application/octet-stream"})
    response = urllib.request.build_opener(Redirect()).open(req, timeout=10)
    try:
        safe_url(response.geturl())
    except Exception:
        response.close()
        raise
    return response


def read_small(url, limit):
    with request(url) as response:
        value = response.read(limit + 1)
    if len(value) > limit:
        raise ValueError("Update metadata too large")
    return value


def select_release(data, current=BUILD_TAG):
    if data.get("draft") or data.get("prerelease"):
        return None
    tag = data["tag_name"]
    if version(tag) <= version(current):
        return None
    prefix = f"https://github.com/{REPO}/releases/download/{tag}/"
    assets = {}
    for asset in data.get("assets", []):
        name = asset.get("name")
        if name not in ("Aimbot.exe", "SHA256SUMS.txt"):
            continue
        if name in assets or asset.get("browser_download_url") != prefix + name:
            raise ValueError("Unexpected release asset")
        assets[name] = asset
    exe = assets["Aimbot.exe"]
    if not 0 < int(exe["size"]) <= MAX_EXE:
        raise ValueError("Invalid executable size")
    return tag, exe, assets["SHA256SUMS.txt"]


def parse_hash(raw):
    text = raw.decode("ascii").strip()
    m = re.fullmatch(r"([0-9a-fA-F]{64})[ \t]+\*?Aimbot\.exe", text)
    if not m:
        raise ValueError("Invalid checksum manifest")
    return m.group(1).lower()


def file_hash(path):
    with Path(path).open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def verify(path, digest):
    if not re.fullmatch(r"[0-9a-f]{64}", digest) or file_hash(path) != digest:
        raise ValueError("SHA-256 mismatch")


def stage_release(base, cancel, progress):
    data = json.loads(read_small(API, 1024 * 1024))
    selected = select_release(data)
    if selected is None or cancel.is_set():
        return None
    tag, asset, manifest = selected
    digest = parse_hash(read_small(manifest["browser_download_url"], 4096))
    updates = Path(base) / ".updates"
    updates.mkdir(exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix="release-", dir=updates))
    try:
        dest = stage / "Aimbot.exe"
        expected = int(asset["size"])
        count = 0
        with request(asset["browser_download_url"]) as response, dest.open("xb") as out:
            while True:
                if cancel.is_set():
                    raise InterruptedError("Update skipped")
                chunk = response.read(256 * 1024)
                if not chunk:
                    break
                count += len(chunk)
                if count > expected or count > MAX_EXE:
                    raise ValueError("Executable exceeds advertised size")
                out.write(chunk)
                progress(f"Downloading {tag}: {count * 100 // expected}%")
        if count != expected:
            raise ValueError("Incomplete executable")
        verify(dest, digest)
        if cancel.is_set():
            raise InterruptedError("Update skipped")
        return stage, digest
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise


def child_env():
    env = os.environ.copy()
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    return env


def launch(args, **kwargs):
    return subprocess.Popen([str(a) for a in args], env=child_env(), **kwargs)


def clean_old(base):
    folder = Path(base) / ".updates"
    if not folder.is_dir():
        return
    for path in folder.glob("release-*"):
        try:
            if path.is_dir() and not path.is_symlink() and time.time() - path.stat().st_mtime > 86400:
                shutil.rmtree(path)
        except OSError:
            pass


def install_files(target, staged, digest, *, retry_seconds=30):
    """Replace only the executable; keep a backup and restore on failure."""
    target, staged = Path(target), Path(staged)
    verify(staged, digest)
    backup = target.with_name(target.name + ".previous")
    until = time.monotonic() + retry_seconds
    while True:
        try:
            os.replace(target, backup)
            break
        except PermissionError:
            if time.monotonic() >= until:
                raise
            time.sleep(.25)
    try:
        os.replace(staged, target)
        verify(target, digest)
    except Exception:
        os.replace(backup, target)
        raise
    return backup


def apply_update(target, digest):
    """Called by a separate copy of the old executable, after normal exit."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return 2
    stage = Path(sys.executable).resolve().parent
    target = Path(target).resolve()
    base = target.parent
    if stage.parent != base / ".updates" or not stage.name.startswith("release-") or target.suffix.lower() != ".exe" or target == stage / "Aimbot.exe":
        return 2
    log = logging.getLogger("updater")
    logging.basicConfig(filename=str(base / "logs" / "updater.log"), level=logging.INFO, format="%(asctime)s %(message)s")
    staged = stage / "Aimbot.exe"
    backup = None
    try:
        verify(staged, digest)
        test = launch([staged, "--self-test"], cwd=stage)
        try:
            if test.wait(timeout=90) != 0:
                raise RuntimeError("New executable self-test failed")
        except subprocess.TimeoutExpired:
            test.kill()
            test.wait()
            raise
        backup = install_files(target, staged, digest)
        launch([target, "--skip-update"], cwd=base)
        log.info("Update installed; backup: %s", backup.name)
        return 0
    except Exception:
        log.exception("Update failed")
        if backup is not None:
            try:
                os.replace(backup, target)
            except OSError:
                log.exception("Rollback failed; previous EXE retained as backup")
                return 1
        try:
            launch([target, "--skip-update"], cwd=base)
        except OSError:
            log.exception("Could not restart previous executable")
        return 1


def startup_update(root, base):
    """Automatically check on launch; user may skip. No changes while running."""
    if sys.platform != "win32" or not getattr(sys, "frozen", False):
        return False
    import queue
    import tkinter as tk
    from tkinter import ttk
    clean_old(base)
    cancel = threading.Event()
    messages = queue.Queue()
    result = {"exit": False}
    root.withdraw()
    win = tk.Toplevel(root)
    win.title("Checking for updates")
    win.geometry("420x150")
    status = tk.StringVar(value="Checking GitHub Releases...")
    ttk.Label(win, textvariable=status, wraplength=390).pack(padx=15, pady=15)
    bar = ttk.Progressbar(win, mode="indeterminate")
    bar.pack(fill="x", padx=15)
    bar.start(15)
    def skip():
        cancel.set()
        win.destroy()
    ttk.Button(win, text="Skip for now", command=skip).pack(pady=12)
    win.protocol("WM_DELETE_WINDOW", skip)

    def worker():
        try:
            value = stage_release(base, cancel, lambda s: messages.put(("progress", s)))
            messages.put(("done", value))
        except Exception as exc:
            messages.put(("error", str(exc)))

    def poll():
        if cancel.is_set() or not win.winfo_exists():
            return
        try:
            while True:
                kind, value = messages.get_nowait()
                if kind == "progress":
                    status.set(value)
                    continue
                if kind == "error":
                    try:
                        with (Path(base) / "logs" / "updater.log").open("a", encoding="utf-8") as f:
                            f.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {value}\n")
                    except OSError:
                        pass
                elif value is not None:
                    stage, digest = value
                    try:
                        helper = stage / "updater.exe"
                        shutil.copy2(sys.executable, helper)
                        launch([helper, "--apply-update", sys.executable, digest], cwd=stage)
                        result["exit"] = True
                    except Exception as exc:
                        status.set(f"Update could not start: {exc}")
                        root.after(1500, skip)
                        return
                win.destroy()
                return
        except queue.Empty:
            root.after(100, poll)

    threading.Thread(target=worker, daemon=True).start()
    root.after(100, poll)
    root.wait_window(win)
    if not result["exit"]:
        root.deiconify()
    return result["exit"]
