#!/usr/bin/env python3
import os
import sys
import shutil
import argparse

# Resolve Utility Script Paths
PATHS = {
    "linux": {
        "user": "~/.local/share/DaVinciResolve/Developer/Scripting/Utility",
        "system": "/opt/resolve/Developer/Scripting/Utility"
    },
    "darwin": {
        "user": "~/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting/Utility",
        "system": "/Library/Application Support/Blackmagic Design/DaVinci Resolve/Developer/Scripting/Utility"
    },
    "win32": {
        "user": "%APPDATA%\\Blackmagic Design\\DaVinci Resolve\\Developer\\Scripting\\Utility",
        "system": "%PROGRAMDATA%\\Blackmagic Design\\DaVinci Resolve\\Developer\\Scripting\\Utility"
    }
}

def get_platform():
    if sys.platform.startswith("linux"):
        return "linux"
    elif sys.platform == "darwin":
        return "darwin"
    elif sys.platform == "win32":
        return "win32"
    return None

def resolve_path(path_str):
    if not path_str:
        return None
    # Expand environment variables (e.g. %APPDATA%) and user home (~)
    expanded = os.path.expandvars(os.path.expanduser(path_str))
    return os.path.abspath(expanded)

def main():
    parser = argparse.ArgumentParser(
        description="Install the Showrunner Screenplay Companion script into DaVinci Resolve's utility scripts menu."
    )
    parser.add_argument(
        "--dry-run", action="store_true", help="Print the source and destination paths without copying files."
    )
    parser.add_argument(
        "--system", action="store_true", help="Force installation into the system-wide folder (may require admin privileges)."
    )
    parser.add_argument(
        "--dest", type=str, help="Manually override the destination directory path."
    )
    
    args = parser.parse_args()
    
    platform = get_platform()
    if not platform:
        print(f"Error: Unsupported operating system platform: {sys.platform}", file=sys.stderr)
        sys.exit(1)
        
    # Determine source paths
    script_dir = os.path.dirname(os.path.abspath(__file__))
    source_script = os.path.join(script_dir, "Screenplay_Companion.py")
    
    if not os.path.exists(source_script):
        print(f"Error: Source script not found at: {source_script}", file=sys.stderr)
        sys.exit(1)
        
    # Determine destination directory
    dest_dir = None
    if args.dest:
        dest_dir = os.path.abspath(args.dest)
    else:
        path_type = "system" if args.system else "user"
        path_template = PATHS[platform].get(path_type)
        dest_dir = resolve_path(path_template)
        
    if not dest_dir:
        print("Error: Could not determine destination directory.", file=sys.stderr)
        sys.exit(1)
        
    target_script = os.path.join(dest_dir, "Screenplay_Companion.py")
    
    print("=============================================================")
    print("DaVinci Resolve Screenplay Companion Installer")
    print("=============================================================")
    print(f"Platform detected : {platform.upper()}")
    print(f"Source file       : {source_script}")
    print(f"Destination path  : {target_script}")
    print("=============================================================")
    
    if args.dry_run:
        print("[DRY RUN] No directories created or files copied.")
        # Check if parent paths exist
        parent_dir = os.path.dirname(dest_dir)
        if os.path.exists(parent_dir):
            print(f"Target parent directory '{parent_dir}' exists.")
        else:
            print(f"Warning: Target parent directory '{parent_dir}' does NOT exist. Installer would create it.")
        sys.exit(0)
        
    # Perform installation
    try:
        # Create directory hierarchy if it doesn't exist
        if not os.path.exists(dest_dir):
            print(f"Creating directory: {dest_dir}")
            os.makedirs(dest_dir, exist_ok=True)
            
        # Copy file
        print(f"Copying Screenplay_Companion.py -> {dest_dir} ...")
        shutil.copy2(source_script, target_script)
        
        # Set executable permissions on Unix systems
        if platform in ["linux", "darwin"]:
            os.chmod(target_script, 0o755)
            
        print("\nSuccess: Installation completed successfully!")
        print("To run the companion script inside DaVinci Resolve:")
        print("1. Open DaVinci Resolve.")
        print("2. Ensure external scripting is enabled (Preferences -> System -> Control Panels -> External scripting -> Local).")
        print("3. In the top menu, go to: Workspace -> Scripts -> Screenplay_Companion.")
        print("=============================================================")
    except PermissionError:
        print("\nPermission Error: Could not copy the script. You may need to run this command with elevated privileges (sudo/Administrator) if installing to system-wide paths.", file=sys.stderr)
        sys.exit(1)
    except Exception as e:
        print(f"\nInstallation failed with error: {e}", file=sys.stderr)
        sys.exit(1)

if __name__ == "__main__":
    main()
