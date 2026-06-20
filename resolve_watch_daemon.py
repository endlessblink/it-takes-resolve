#!/usr/bin/env python3
import os
import sys
import time
import subprocess
import argparse
import json

WATCH_DIR = "videos"
BASE_BIN = "Showrunner"
STATE_FILE = "_local/resolve_watcher_state.json"
POLL_INTERVAL = 1.0  # seconds

def load_state():
    """Load the processed files state from JSON."""
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, 'r') as f:
                return json.load(f)
        except Exception:
            pass
    return {}

def save_state(state):
    """Save the processed files state to JSON."""
    try:
        os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
        with open(STATE_FILE, 'w') as f:
            json.dump(state, f, indent=2)
    except Exception as e:
        print(f"[DAEMON] Warning: Could not save state file: {e}", file=sys.stderr)

def get_stable_files(directory, state):
    """Scan directory recursively and return files that are new/modified and not changing in size."""
    initial_files = {}
    for root, _, filenames in os.walk(directory):
        # Skip hidden/system directories
        if any(part.startswith(".") for part in root.split(os.sep)):
            continue
        for filename in filenames:
            if filename.startswith("."):
                continue
            # Monitor raw video formats, ignore transcoded MOV files
            if not any(filename.endswith(ext) for ext in [".mp4", ".webm", ".mkv"]):
                continue
                
            file_path = os.path.join(root, filename)
            try:
                mtime = os.stat(file_path).st_mtime
                # Process if file is unknown or has been modified since last check
                if file_path not in state or state[file_path] < mtime:
                    initial_files[file_path] = (os.stat(file_path).st_size, mtime)
            except OSError:
                pass
                
    if not initial_files:
        return []
        
    # Wait briefly to confirm files are fully written
    time.sleep(0.5)
    
    stable_files = []
    for path, (size, mtime) in initial_files.items():
        try:
            if os.path.exists(path) and os.stat(path).st_size == size:
                stable_files.append((path, mtime))
        except OSError:
            pass
            
    return stable_files

def main():
    parser = argparse.ArgumentParser(description="Live background daemon to watch the workspace, transcode new videos, and import them into DaVinci Resolve Studio.")
    parser.add_argument("--watch-dir", default=WATCH_DIR, help="Directory to monitor recursively for raw videos")
    parser.add_argument("--bin", default=BASE_BIN, help="Base DaVinci Resolve media pool bin folder")
    parser.add_argument("--open-page", choices=["media", "cut", "edit", "fusion", "color", "fairlight", "deliver"], 
                        help="DaVinci Resolve page to open when importing")
    parser.add_argument("--transcode-existing", action="store_true", 
                        help="Transcode and import all existing videos in the directory on first launch")
    
    args = parser.parse_args()
    
    # Ensure folders exist
    os.makedirs(args.watch_dir, exist_ok=True)
    os.makedirs(os.path.dirname(STATE_FILE), exist_ok=True)
    
    # Load state
    state = load_state()
    
    # First-run safety: pre-populate state with existing files to avoid massive CPU/disk burn
    if not os.path.exists(STATE_FILE) and not args.transcode_existing:
        print("[DAEMON] First run detected. Pre-populating state with existing files to prevent massive batch transcode...")
        count = 0
        for root, _, filenames in os.walk(args.watch_dir):
            if any(part.startswith(".") for part in root.split(os.sep)):
                continue
            for filename in filenames:
                if filename.startswith("."):
                    continue
                if any(filename.endswith(ext) for ext in [".mp4", ".webm", ".mkv"]):
                    file_path = os.path.join(root, filename)
                    try:
                        state[file_path] = os.stat(file_path).st_mtime
                        count += 1
                    except OSError:
                        pass
        save_state(state)
        print(f"[DAEMON] Ignored {count} existing historical files. Watching only for new or modified videos.")
    
    print(f"============================================================")
    print(f"[DAEMON] Resolve Studio Workspace Watcher Daemon Active")
    print(f"[DAEMON] Watching directory: {os.path.abspath(args.watch_dir)}")
    print(f"[DAEMON] Base Resolve Bin: {args.bin}")
    print(f"[DAEMON] State File: {os.path.abspath(STATE_FILE)}")
    print(f"[DAEMON] Press Ctrl+C to stop.")
    print(f"============================================================")
    
    try:
        while True:
            state = load_state()
            files = get_stable_files(args.watch_dir, state)
            state_changed = False
            
            for file_path, mtime in files:
                # Transcode and save right next to the original raw video
                outdir = os.path.dirname(file_path)
                
                # Determine target bin path relative to the watch directory root
                rel_path = os.path.relpath(file_path, args.watch_dir)
                rel_dir = os.path.dirname(rel_path)
                
                # Map relative directory to Resolve bin hierarchy
                if rel_dir:
                    target_bin = f"{args.bin}/{rel_dir}" if args.bin else rel_dir
                else:
                    target_bin = args.bin if args.bin else "Root"
                    
                script_path = os.path.join("scripts", "resolve_import.py")
                cmd = [
                    sys.executable, script_path,
                    file_path,
                    "--bin", target_bin,
                    "--outdir", outdir
                ]
                if args.open_page:
                    cmd.extend(["--open-page", args.open_page])
                    
                print(f"\n[DAEMON] Processing: {rel_path}")
                print(f"[DAEMON] Co-locating MOV in: {outdir}")
                print(f"[DAEMON] Importing into Resolve Bin: {target_bin}")
                
                try:
                    result = subprocess.run(cmd, capture_output=True, text=True)
                    if result.returncode == 0:
                        print(f"[DAEMON] Successfully imported: {rel_path}")
                        state[file_path] = mtime
                        state_changed = True
                    else:
                        print(f"[DAEMON] Error importing {rel_path}", file=sys.stderr)
                        print(f"Importer Stderr:\n{result.stderr}", file=sys.stderr)
                        # Mark as processed to prevent infinite looping on corrupted files,
                        # but set time to 0 so it retries if modified later
                        state[file_path] = 0
                        state_changed = True
                except Exception as e:
                    print(f"[DAEMON] Failed to execute importer: {e}", file=sys.stderr)
                    
            if state_changed:
                save_state(state)
                
            time.sleep(POLL_INTERVAL)
            
    except KeyboardInterrupt:
        print("\n[DAEMON] Daemon stopped by user.")
        sys.exit(0)

if __name__ == "__main__":
    main()
