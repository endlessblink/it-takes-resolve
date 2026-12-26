#!/usr/bin/env python3
"""Watch one folder and bring every new video into the open DaVinci Resolve project.

Each new or changed video is converted once to a ProRes .mov in a hidden folder inside the watched folder
(so the result is never picked up again), and then imported. Resolve closed, or no project open, is not a
failure: the converted file waits and is imported once Resolve is available. A file that really fails is
retried a few times with growing pauses, then left alone until it changes.
"""
import argparse
import json
import os
import shutil
import subprocess
import sys
import time

VIDEO_EXTS = (".mp4", ".webm", ".mkv", ".mov")
OUT_DIR = ".resolve"                       # hidden, inside the watched folder
RETRY_AFTER = (60, 300, 1800, 7200)        # seconds between tries; after the last one the file is left alone
WAIT_RETRY = 60                            # Resolve closed / no project / low disk space: look again
PRORES_BITS_PER_PIXEL = 3.6                # ProRes 422 HQ, rounded up
EXIT_UNAVAILABLE = 3                       # resolve_import.py: Resolve closed or no project open
IMPORTER = os.path.join(os.path.dirname(os.path.abspath(__file__)), "resolve_import.py")


def log(msg):
    print(f"[watcher] {msg}", flush=True)


def default_state_file():
    base = os.environ.get("XDG_STATE_HOME") or os.path.expanduser("~/.local/state")
    return os.path.join(base, "resolve-watcher", "state.json")


def load_state(path):
    """Return the saved state, or None on a first run. An unreadable file is set aside, not ignored."""
    try:
        with open(path) as f:
            state = json.load(f)
        if isinstance(state, dict):
            return state
        reason = "not a JSON object"
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as e:
        reason = str(e)
    aside = f"{path}.bad-{int(time.time())}"
    os.replace(path, aside)
    log(f"state file unreadable ({reason}); set aside as {aside}. Files already in the folder will not be imported.")
    return None


def save_state(path, state):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w") as f:
        json.dump(state, f, indent=1)
    os.replace(tmp, path)


def scan(root):
    """{relative path: (size, mtime)} of the videos under root, hidden files and folders left out."""
    found = {}

    def report(e):
        log(f"cannot read {e.filename}: {e.strerror}")

    for folder, dirs, files in os.walk(root, onerror=report):
        dirs[:] = [d for d in dirs if not d.startswith(".")]
        for name in files:
            if name.startswith(".") or not name.lower().endswith(VIDEO_EXTS):
                continue
            path = os.path.join(folder, name)
            try:
                st = os.stat(path)
            except FileNotFoundError:
                continue  # moved between the listing and now
            if st.st_size:
                found[os.path.relpath(path, root)] = (st.st_size, st.st_mtime)
    return found


def prores_size(path):
    """Estimated size in bytes of the ProRes copy, or None when ffprobe cannot tell."""
    try:
        out = subprocess.run(
            ["ffprobe", "-v", "error", "-select_streams", "v:0", "-of", "json",
             "-show_entries", "stream=width,height,avg_frame_rate:format=duration", path],
            capture_output=True, text=True, timeout=60, check=True).stdout
        info = json.loads(out)
        stream = info["streams"][0]
        num, den = stream["avg_frame_rate"].split("/")
        return int(stream["width"] * stream["height"] * float(num) / float(den)
                   * float(info["format"]["duration"]) * PRORES_BITS_PER_PIXEL / 8)
    except (OSError, subprocess.SubprocessError, ValueError, KeyError, IndexError, ZeroDivisionError):
        return None


def last_line(text):
    lines = [line.strip() for line in (text or "").splitlines() if line.strip()]
    return lines[-1] if lines else "no message"


class Watcher:
    def __init__(self, watch_dir, state_file, bin_name, settle=20, min_free_gb=30, open_page=None,
                 import_existing=False):
        self.root = os.path.abspath(watch_dir)
        self.state_file = os.path.abspath(state_file)
        self.bin = bin_name
        self.settle = settle
        self.min_free = min_free_gb * 1024 ** 3
        self.open_page = open_page
        self.import_existing = import_existing
        self.state = load_state(self.state_file)
        self.seen = {}        # rel -> (size, mtime, first time seen like this)
        self.missing = False

    def tick(self, now=None):
        now = time.time() if now is None else now
        # Never create the folder: if its drive is not mounted, that would write to the system disk.
        if not os.path.isdir(self.root):
            if not self.missing:
                log(f"folder not found: {self.root}. Waiting for it (is the drive mounted?)")
            self.missing = True
            return
        if self.missing:
            log("folder is back")
            self.missing = False

        files = scan(self.root)
        if self.state is None:
            self.state = {}
            if not self.import_existing:
                for rel, (size, mtime) in files.items():
                    self.state[rel] = {"size": size, "mtime": mtime, "status": "ignored"}
            save_state(self.state_file, self.state)
            log(f"first run: {len(self.state)} videos already in the folder are left alone")

        for rel, (size, mtime) in sorted(files.items()):
            entry = self.state.get(rel)
            if entry and (entry["size"], entry["mtime"]) == (size, mtime):
                if entry["status"] in ("done", "ignored", "gave_up") or now < entry.get("next_try", 0):
                    continue
            else:
                entry = None
                # A recording keeps growing: take the file only after it has stood still for a while.
                before = self.seen.get(rel)
                if not before or before[:2] != (size, mtime):
                    self.seen[rel] = (size, mtime, now)
                    continue
                if now - before[2] < self.settle:
                    continue
            self.seen.pop(rel, None)
            self.state[rel] = self.process(rel, size, mtime, entry or {}, now)
            save_state(self.state_file, self.state)
        self.seen = {rel: v for rel, v in self.seen.items() if rel in files}

    def process(self, rel, size, mtime, entry, now):
        src = os.path.join(self.root, rel)
        stem, ext = os.path.splitext(os.path.basename(rel))
        # One folder per type, so clip.mp4 and clip.mkv do not overwrite each other and keep a clean clip name.
        out_dir = os.path.join(self.root, OUT_DIR, os.path.dirname(rel), ext[1:].lower())
        out = os.path.join(out_dir, stem + ".mov")
        new = {"size": size, "mtime": mtime, "attempts": entry.get("attempts", 0)}

        if not (entry.get("converted") and os.path.exists(out)):
            need = prores_size(src)
            free = shutil.disk_usage(self.root).free
            if need is not None and free - need < self.min_free:
                return self.wait(rel, new, entry, now, "low disk space: needs about "
                                 f"{need / 1024 ** 3:.1f} GB, {free / 1024 ** 3:.1f} GB free")
            log(f"converting: {rel}")
            code, message = self.run([src, "--outdir", out_dir, "--convert-only"])
            if code != 0:
                return self.failed(rel, new, now, f"conversion failed: {message}")
        new["converted"] = True

        rel_dir = os.path.dirname(rel)
        cmd = [out, "--import-only", "--bin", f"{self.bin}/{rel_dir}" if rel_dir else self.bin]
        if self.open_page:
            cmd += ["--open-page", self.open_page]
        code, message = self.run(cmd)
        if code == EXIT_UNAVAILABLE:
            return self.wait(rel, new, entry, now, message)
        if code != 0:
            return self.failed(rel, new, now, f"import failed: {message}")
        log(f"imported: {rel}")
        return {"size": size, "mtime": mtime, "status": "done"}

    def run(self, args):
        r = subprocess.run([sys.executable, IMPORTER, *args], capture_output=True, text=True)
        return r.returncode, last_line(r.stderr)

    def wait(self, rel, new, entry, now, reason):
        if entry.get("reason") != reason.split(":")[0]:   # say it once, not every minute
            log(f"waiting: {rel}: {reason}")
        return {**new, "status": "waiting", "reason": reason.split(":")[0], "next_try": now + WAIT_RETRY}

    def failed(self, rel, new, now, reason):
        tries = new["attempts"] + 1
        if tries > len(RETRY_AFTER):
            log(f"gave up on {rel} after {tries} tries: {reason}. It is tried again only if the file changes.")
            return {**new, "attempts": tries, "status": "gave_up"}
        pause = RETRY_AFTER[tries - 1]
        log(f"failed: {rel}: {reason}. Trying again in {pause // 60} min")
        return {**new, "attempts": tries, "status": "failed", "next_try": now + pause}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--watch-dir", required=True, help="Folder to watch, with its subfolders. It must exist.")
    p.add_argument("--bin", default="Video intake", help="Media pool bin; subfolders become bins inside it")
    p.add_argument("--state-file", default=default_state_file())
    p.add_argument("--interval", type=float, default=15, help="Seconds between looks at the folder")
    p.add_argument("--settle", type=float, default=20, help="Seconds a file must stand still before it is taken")
    p.add_argument("--min-free-gb", type=float, default=30, help="Free disk space to always leave")
    p.add_argument("--open-page", choices=["media", "cut", "edit", "fusion", "color", "fairlight", "deliver"],
                   help="Switch Resolve to this page on every import (off by default)")
    p.add_argument("--import-existing", action="store_true",
                   help="On the first run, also import what is already in the folder")
    a = p.parse_args()

    watcher = Watcher(a.watch_dir, a.state_file, a.bin, a.settle, a.min_free_gb, a.open_page, a.import_existing)
    log(f"watching {watcher.root} -> bin '{a.bin}', state in {watcher.state_file}")
    try:
        while True:
            watcher.tick()
            time.sleep(a.interval)
    except KeyboardInterrupt:
        log("stopped")


if __name__ == "__main__":
    main()
