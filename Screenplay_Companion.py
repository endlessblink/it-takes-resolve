#!/usr/bin/env python3
import os
import sys
import json
import subprocess

CONFIG_PATH = os.path.expanduser("~/.showrunner_companion.json")

def load_config():
    if os.path.exists(CONFIG_PATH):
        try:
            with open(CONFIG_PATH, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}

def save_config(config):
    try:
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            json.dump(config, f, indent=4)
    except Exception as e:
        print(f"Error saving config: {e}")

def find_screenplay_dir():
    # 1. Try config first
    config = load_config()
    configured_dir = config.get("screenplay_dir")
    if configured_dir and os.path.exists(configured_dir):
        return configured_dir
        
    # 2. Try auto-discovery from current directory and parents
    curr = os.getcwd()
    for _ in range(6):
        potential = os.path.join(curr, "videos/ai-short-films/finetuned/01_script")
        if os.path.exists(potential) and (os.path.exists(os.path.join(potential, "finetuned.en.md")) or os.path.exists(os.path.join(potential, "finetuned.he.md"))):
            # Save it to config so next time is instant
            save_config({"screenplay_dir": potential})
            return potential
        curr = os.path.dirname(curr)
    
    # 3. Check a relative path from the script itself
    script_dir = os.path.dirname(os.path.abspath(__file__))
    potential = os.path.abspath(os.path.join(script_dir, "../videos/ai-short-films/finetuned/01_script"))
    if os.path.exists(potential) and (os.path.exists(os.path.join(potential, "finetuned.en.md")) or os.path.exists(os.path.join(potential, "finetuned.he.md"))):
        save_config({"screenplay_dir": potential})
        return potential

    return None

def copy_to_clipboard(text):
    try:
        # Linux
        if sys.platform.startswith('linux'):
            process = subprocess.Popen(['xclip', '-selection', 'clipboard'], stdin=subprocess.PIPE, close_fds=True)
            process.communicate(input=text.encode('utf-8'))
            return True
        # macOS
        elif sys.platform == 'darwin':
            process = subprocess.Popen(['pbcopy'], stdin=subprocess.PIPE, close_fds=True)
            process.communicate(input=text.encode('utf-8'))
            return True
        # Windows
        elif sys.platform == 'win32':
            import win32clipboard
            win32clipboard.OpenClipboard()
            win32clipboard.EmptyClipboard()
            win32clipboard.SetClipboardText(text, win32clipboard.CF_UNICODETEXT)
            win32clipboard.CloseClipboard()
            return True
    except Exception as e:
        print(f"Error copying to clipboard: {e}")
    return False

def read_file_safe(path):
    if path and os.path.exists(path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                return f.read()
        except Exception as e:
            return f"Error reading screenplay file:\n{e}"
    return f"Screenplay file not found:\n{path}"

def main():
    global resolve, fusion, bmd
    
    # Attempt to locate resolve object
    if 'resolve' not in globals():
        try:
            import DaVinciResolveScript as dvr
            resolve = dvr.scriptapp("Resolve")
        except Exception:
            pass

    if 'resolve' not in globals() or not resolve:
        print("Error: Could not connect to DaVinci Resolve scripting interface.", file=sys.stderr)
        return

    # Retrieve Fusion object
    fusion_obj = globals().get('fusion')
    if not fusion_obj:
        fusion_obj = resolve.Fusion() if hasattr(resolve, "Fusion") else None

    if not fusion_obj:
        print("Error: Could not access Fusion scripting engine.", file=sys.stderr)
        return

    # Retrieve BMD module
    bmd_obj = globals().get('bmd')
    if not bmd_obj:
        try:
            import fusionscript as bmd_mod
            bmd_obj = bmd_mod
        except ImportError:
            pass

    if not bmd_obj:
        print("Error: Could not access bmd module.", file=sys.stderr)
        return

    ui = fusion_obj.UIManager
    dispatcher = bmd_obj.UIDispatcher(ui)

    screenplay_dir = find_screenplay_dir()
    en_path = os.path.join(screenplay_dir, "finetuned.en.md") if screenplay_dir else ""
    he_path = os.path.join(screenplay_dir, "finetuned.he.md") if screenplay_dir else ""

    # Build the Native UI Layout
    win = dispatcher.AddWindow({
        'ID': 'ScreenplayWindow',
        'WindowTitle': 'Finetuned Screenplay Companion',
        'Geometry': [300, 150, 800, 650],
    }, [
        ui.VGroup([
            ui.Label({'Text': 'Finetuned Movie Screenplay Viewer', 'Weight': 0, 'Alignment': {'AlignHCenter': True}}),
            
            # Action controls row
            ui.HGroup({'Weight': 0}, [
                ui.VGroup([
                    ui.Label({'Text': 'Load Natively inside Resolve:', 'Weight': 0}),
                    ui.HGroup([
                        ui.Button({'ID': 'LoadEnBtn', 'Text': 'Show English (en)', 'Enabled': bool(en_path)}),
                        ui.Button({'ID': 'LoadHeBtn', 'Text': 'Show Hebrew (he)', 'Enabled': bool(he_path)}),
                    ])
                ]),
                ui.VGroup([
                    ui.Label({'Text': 'Copy to Clipboard:', 'Weight': 0}),
                    ui.HGroup([
                        ui.Button({'ID': 'CopyEnBtn', 'Text': 'Copy English', 'Enabled': bool(en_path)}),
                        ui.Button({'ID': 'CopyHeBtn', 'Text': 'Copy Hebrew', 'Enabled': bool(he_path)}),
                    ])
                ]),
                ui.VGroup([
                    ui.Label({'Text': 'External Editor / Setup:', 'Weight': 0}),
                    ui.HGroup([
                        ui.Button({'ID': 'OpenEnExtBtn', 'Text': 'Open English', 'Enabled': bool(en_path)}),
                        ui.Button({'ID': 'OpenHeExtBtn', 'Text': 'Open Hebrew', 'Enabled': bool(he_path)}),
                        ui.Button({'ID': 'SetupBtn', 'Text': 'Set Script Path'}),
                    ])
                ])
            ]),
            
            # Large Text area for native reading
            ui.TextEdit({
                'ID': 'ScreenplayText', 
                'PlainText': 'Click "Show English" or "Show Hebrew" above to load and read the screenplay directly inside Resolve.\n\n' +
                             (f"Current screenplay path: {screenplay_dir}" if screenplay_dir else "Status: Screenplay files not found. Please click 'Set Script Path' to browse and configure your screenplay directory."),
                'PlaceholderText': 'Screenplay content will appear here...',
                'ReadOnly': True
            }),
            
            ui.Button({'ID': 'CloseBtn', 'Text': 'Close Window', 'Weight': 0})
        ])
    ])

    # Event handlers
    def OnClose(ev):
        dispatcher.ExitLoop()

    def OnLoadEn(ev):
        nonlocal en_path
        content = read_file_safe(en_path)
        win.Find('ScreenplayText').PlainText = content

    def OnLoadHe(ev):
        nonlocal he_path
        content = read_file_safe(he_path)
        win.Find('ScreenplayText').PlainText = content

    def OnCopyEn(ev):
        nonlocal en_path
        content = read_file_safe(en_path)
        if copy_to_clipboard(content):
            win.Find('ScreenplayText').PlainText = "English screenplay successfully copied to system clipboard!"

    def OnCopyHe(ev):
        nonlocal he_path
        content = read_file_safe(he_path)
        if copy_to_clipboard(content):
            win.Find('ScreenplayText').PlainText = "Hebrew screenplay successfully copied to system clipboard!"

    def OnOpenEnExt(ev):
        nonlocal en_path
        if os.path.exists(en_path):
            if sys.platform.startswith('linux'):
                subprocess.Popen(["xdg-open", en_path])
            elif sys.platform == 'darwin':
                subprocess.Popen(["open", en_path])
            elif sys.platform == 'win32':
                os.startfile(en_path)

    def OnOpenHeExt(ev):
        nonlocal he_path
        if os.path.exists(he_path):
            if sys.platform.startswith('linux'):
                subprocess.Popen(["xdg-open", he_path])
            elif sys.platform == 'darwin':
                subprocess.Popen(["open", he_path])
            elif sys.platform == 'win32':
                os.startfile(he_path)

    def OnSetup(ev):
        nonlocal screenplay_dir, en_path, he_path
        # Use Resolve/Fusion's native OS file browser dialog to select a markdown file
        selected = fusion_obj.RequestFile("", "", {
            "Title": "Select screenplay markdown file (e.g. finetuned.en.md)",
            "Filter": "Markdown Files (*.md)"
        })
        if selected:
            # Get directory of selected file
            folder = os.path.dirname(selected)
            if folder:
                screenplay_dir = folder
                en_path = os.path.join(screenplay_dir, "finetuned.en.md")
                he_path = os.path.join(screenplay_dir, "finetuned.he.md")
                
                # Save to config file
                save_config({"screenplay_dir": screenplay_dir})
                
                # Update UI state
                win.Find('ScreenplayText').PlainText = f"Path updated! Configured screenplay path:\n{screenplay_dir}\n\nClick 'Show English' or 'Show Hebrew' to read."
                
                # Enable buttons
                win.Find('LoadEnBtn').Enabled = os.path.exists(en_path)
                win.Find('LoadHeBtn').Enabled = os.path.exists(he_path)
                win.Find('CopyEnBtn').Enabled = os.path.exists(en_path)
                win.Find('CopyHeBtn').Enabled = os.path.exists(he_path)
                win.Find('OpenEnExtBtn').Enabled = os.path.exists(en_path)
                win.Find('OpenHeExtBtn').Enabled = os.path.exists(he_path)

    # Register events
    win.On.ScreenplayWindow.Close = OnClose
    win.On.CloseBtn.Clicked = OnClose
    win.On.LoadEnBtn.Clicked = OnLoadEn
    win.On.LoadHeBtn.Clicked = OnLoadHe
    win.On.CopyEnBtn.Clicked = OnCopyEn
    win.On.CopyHeBtn.Clicked = OnCopyHe
    win.On.OpenEnExtBtn.Clicked = OnOpenEnExt
    win.On.OpenHeExtBtn.Clicked = OnOpenHeExt
    win.On.SetupBtn.Clicked = OnSetup

    # Display window and start Event loop
    win.Show()
    dispatcher.RunLoop()

if __name__ == "__main__":
    main()
