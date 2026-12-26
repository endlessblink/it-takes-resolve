# it-takes-resolve

**The DaVinci Resolve Studio Integration Suite for Humans & AI Agents.**

`it-takes-resolve` is a lightweight, cross-platform bridge designed to connect **DaVinci Resolve Studio** directly to screenplays, local asset directories, and autonomous AI coding agents (such as Claude Code, Codex, or custom LLM scripts).

It contains two main workflows:
1. **The Human Editor workflow**: A native screenplay companion GUI panel running inside DaVinci Resolve.
2. **The AI Agent workflow**: A JSON-based CLI bridge allowing agents to query Resolve's project/timeline status, get clip layouts, read/write timeline markers, seek the playhead, and insert media pool assets.

---

## Architecture Overview

```
                          +------------------------+
                          |   Human Video Editor   |
                          +------------------------+
                                       |
                                       | Workspace Scripts Menu
                                       v
                          +------------------------+
                          | Screenplay Companion   |
                          | (Native Resolve GUI)   |
                          +------------------------+
                                       |
+-------------+                  Reads | Writes Screenplay Paths
|  AI Agent   | --- Shell CLI -------> | (via ~/.showrunner_companion.json)
| (Claude/etc)| <--- JSON stdout ----- v
+-------------+               +------------------------+
                              |  resolve_agent_api.py  |
                              +------------------------+
                                       |
                                       | Blackmagic Scripting API
                                       v
                          +------------------------+
                          | DaVinci Resolve Studio |
                          +------------------------+
                                       ^
                                       | Auto-Imports
                          +------------------------+
                          | resolve_watch_daemon   |
                          | (Background Folder)    |
                          +------------------------+
```

---

## The Suite Components

### 1. `install_resolve_companion.py`
A cross-platform installation script that automatically detects your OS (macOS, Windows, Linux) and copies the GUI screenplay companion script to the appropriate Resolve application scripts directory.

### 2. `Screenplay_Companion.py`
A native GUI screenplay viewer panel that loads directly inside Resolve using Blackmagic's built-in `fusion_obj.UIManager`. It lets human editors read screenplay text side-by-side with their cuts, copy scene/shot dialogue to their clipboard (working around Resolve's hotkey interception), and open screenplay markdown files in external editors.

### 3. `resolve_agent_api.py`
The agent-facing API bridge. It accepts subcommands from the terminal and always returns a machine-readable JSON structure on stdout. Agents use it to "see" the timeline clips, tracks, and markers.

### 4. `resolve_import.py`
A utility script that takes local file paths or URLs, automatically transcodes raw video/audio to Apple ProRes 422 HQ with compatible PCM 16-bit audio (essential for Linux compatibility), creates bins in Resolve, and imports the media directly.

### 5. `resolve_watch_daemon.py`
Watches one folder and its subfolders. Every new video (`.mp4`, `.webm`, `.mkv`, `.mov`) is converted once to ProRes in a hidden `.resolve` folder inside it, then imported into the open project. If Resolve is closed, the converted file waits. A broken file is tried 5 times with growing pauses, then left alone until it changes.

---

## Installation & Setup

### Resolve Scripting Preferences
Blackmagic Design limits external scripting to **DaVinci Resolve Studio** (paid version). You must enable external control before using these scripts:
1. Open DaVinci Resolve Studio.
2. Go to **Preferences -> System -> Control Panels -> General -> External scripting using** and select **Local** (or *Network*).

---

### Step 1: Install the Screenplay Companion GUI (For Humans)
Run the cross-platform installer script in your terminal:
```bash
python3 install_resolve_companion.py
```
*This copies `Screenplay_Companion.py` into your Resolve user utility scripts directory.*

To run the panel inside Resolve:
* Go to the top menu: **Workspace -> Scripts -> Screenplay_Companion**.
* Click **Set Script Path** to point the companion to your local screenplays directory. (This settings config is stored in `~/.showrunner_companion.json`).

---

### Step 2: Use the Agent API Bridge (For AI Agents & CLI Automation)
Ensure Resolve is running with a project open. You can execute `resolve_agent_api.py` directly from your command line:

#### Check Connection & Playhead Status
```bash
python3 resolve_agent_api.py status
```
*Output:*
```json
{
  "status": "connected",
  "project": {
    "name": "Finetuned",
    "timeline": {
      "name": "Dinner_Scene_Coverage_Keyframes",
      "timecode": "01:00:05:12",
      "current_frame_absolute": 86532,
      "current_frame_relative": 132,
      "start_frame": 86400,
      "end_frame": 90000,
      "fps": 24.0,
      "resolution": "1920x1080"
    }
  }
}
```

#### Query Active Timeline Clips
Exposes every clip cut on the active timeline across all video and audio tracks, including start/end frames:
```bash
python3 resolve_agent_api.py get-timeline
```

#### Read Timeline Markers
Lists all markers (notes, titles, colors) placed on the timeline:
```bash
python3 resolve_agent_api.py get-markers
```

#### Add Timeline Marker
Places a colored marker on the active timeline:
```bash
python3 resolve_agent_api.py add-marker --name "Shot C" --note "Jane Speaks" --color "Blue" --frame 120
```
- `--frame` accepts absolute frames (e.g. `86520`), relative offsets from timeline start (e.g. `120`), or timecodes (e.g. `01:00:05:00`). Defaults to the current playhead position.

#### Seek the Timeline Playhead
Move the timeline playhead programmatically:
```bash
python3 resolve_agent_api.py set-playhead --frame "01:00:10:00"
```

#### Append Media Pool Clip to Timeline
Finds a media pool clip and cuts it onto the active timeline:
```bash
python3 resolve_agent_api.py add-clip --clip-name "D0_05_ots_C_jane_cu_v4.mov" --frame 86520 --track 1
```

---

### Step 3: Run the Watcher Daemon
To automatically transcode and pull generated clips/renders into Resolve as you work:
```bash
python3 resolve_watch_daemon.py --watch-dir /path/to/renders/ --bin "Imports/Shots"
```
The folder must exist: the watcher never creates it, so an unmounted drive is not mistaken for an empty one. Videos already in the folder on the first run are left alone (`--import-existing` changes that). ProRes files are large, so 30 GB of disk is always kept free (`--min-free-gb`). Add `--open-page edit` to jump to a page on every import.

Tests (stand-in Resolve, real ffmpeg): `python3 -m unittest discover -s tests`

---

## Prerequisites & Compatibility

- **DaVinci Resolve Studio** (v17, v18, or v19+).
- **Python 3.8+** (Must match your OS-installed Python version that Resolve links with).
- **FFmpeg** (Recommended on system path to enable video transcoding for `resolve_import.py` and `resolve_watch_daemon.py`).
- **Operating Systems**: macOS, Windows, Linux.
- **Python Libraries** (depending on command):
  - Linux clipboard: `xclip` tool.
  - Windows clipboard: `pywin32` package.
