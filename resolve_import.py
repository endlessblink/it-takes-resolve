#!/usr/bin/env python3
import os
import sys
import argparse
import urllib.request
import subprocess
import shutil

def setup_resolve_env():
    """Configure environment variables for DaVinci Resolve Scripting API if not already set."""
    resolve_script_api = "/opt/resolve/Developer/Scripting"
    resolve_script_lib = "/opt/resolve/libs/Fusion/fusionscript.so"
    
    if "RESOLVE_SCRIPT_API" not in os.environ:
        os.environ["RESOLVE_SCRIPT_API"] = resolve_script_api
    if "RESOLVE_SCRIPT_LIB" not in os.environ:
        os.environ["RESOLVE_SCRIPT_LIB"] = resolve_script_lib
        
    modules_path = os.path.join(resolve_script_api, "Modules")
    if modules_path not in sys.path:
        sys.path.append(modules_path)

# Initialize DaVinci Resolve Scripting environment before imports
setup_resolve_env()

try:
    import DaVinciResolveScript as dvr
except ImportError:
    dvr = None

def download_file(url, dest_path):
    """Download a file from a URL to a local destination using urllib."""
    print(f"Downloading: {url} ...")
    try:
        with urllib.request.urlopen(url) as response, open(dest_path, 'wb') as out_file:
            shutil.copyfileobj(response, out_file)
        print(f"Downloaded to: {dest_path}")
        return True
    except Exception as e:
        print(f"Error downloading URL {url}: {e}", file=sys.stderr)
        return False

def transcode_to_prores(input_path, output_path):
    """Transcode video to Apple ProRes 422 HQ + PCM 16-bit audio in a MOV container."""
    print(f"Transcoding: {input_path} -> {output_path}")
    
    # Check if ffmpeg is available
    if not shutil.which("ffmpeg"):
        print("Error: ffmpeg command not found. Please install ffmpeg.", file=sys.stderr)
        return False

    # FFmpeg command for ProRes 422 HQ and PCM 16-bit audio
    cmd = [
        "ffmpeg", "-y",
        "-i", input_path,
        "-c:v", "prores_ks",
        "-profile:v", "3",      # Profile 3 is ProRes HQ
        "-c:a", "pcm_s16le",    # PCM 16-bit Little Endian (extremely compatible with Resolve Linux)
        output_path
    ]
    
    try:
        process = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        if process.returncode != 0:
            print(f"FFmpeg failed with return code {process.returncode}", file=sys.stderr)
            print(f"FFmpeg Stderr:\n{process.stderr}", file=sys.stderr)
            return False
        print("Transcoding completed successfully.")
        return True
    except Exception as e:
        print(f"Error executing FFmpeg: {e}", file=sys.stderr)
        return False

def get_or_create_bin_path(media_pool, parent_folder, path_str):
    """Retrieve or recursively create a nested bin path in the media pool."""
    parts = [p.strip() for p in path_str.replace("\\", "/").split("/") if p.strip()]
    current_folder = parent_folder
    
    for part in parts:
        next_folder = None
        for folder in current_folder.GetSubFolderList():
            if folder.GetName() == part:
                next_folder = folder
                break
        if not next_folder:
            next_folder = media_pool.AddSubFolder(current_folder, part)
            if not next_folder:
                print(f"Failed to create subfolder: {part}", file=sys.stderr)
                return current_folder
        current_folder = next_folder
        
    return current_folder

def import_into_resolve(file_path, bin_name, open_page=None):
    """Import the given file path into DaVinci Resolve, focusing the folder and selecting the clip."""
    if not dvr:
        print("Warning: Resolve scripting module not loaded. Is Resolve installed correctly?", file=sys.stderr)
        return False

    print("Connecting to DaVinci Resolve...")
    resolve = dvr.scriptapp("Resolve")
    if not resolve:
        print("Warning: Could not connect to DaVinci Resolve. Make sure Resolve Studio is open and running.", file=sys.stderr)
        return False

    project_manager = resolve.GetProjectManager()
    project = project_manager.GetCurrentProject()
    if not project:
        print("Warning: No active project found in DaVinci Resolve. Please open a project first.", file=sys.stderr)
        return False

    # Optional UI page focus
    if open_page:
        resolve.OpenPage(open_page)

    media_pool = project.GetMediaPool()
    root_folder = media_pool.GetRootFolder()
    
    # Get or create target folder structure
    target_folder = get_or_create_bin_path(media_pool, root_folder, bin_name)
    
    # Focus the target folder in the Media Pool UI
    media_pool.SetCurrentFolder(target_folder)
    
    # Import clip (requires absolute path)
    abs_path = os.path.abspath(file_path)
    print(f"Importing {abs_path} to folder '{bin_name}'...")
    imported_clips = media_pool.ImportMedia([abs_path])
    
    if imported_clips and len(imported_clips) > 0:
        print(f"Imported successfully: {imported_clips[0].GetName()}")
        # Highlight and select the newly imported clip in the UI
        media_pool.SetSelectedClip(imported_clips[0])
        return True
    else:
        print("Error: Resolve media import returned empty. File format might be corrupted.", file=sys.stderr)
        return False

def main():
    parser = argparse.ArgumentParser(description="Download, transcode (ProRes + PCM), and import video into DaVinci Resolve Studio.")
    parser.add_argument("source", help="Local file path or URL of the video to import")
    parser.add_argument("--bin", default="AI-Imports", help="Target media pool bin folder path (e.g. 'AI-Generations/Shots')")
    parser.add_argument("--outdir", default="_local/resolve_imported", help="Directory where processed ProRes MOV files will be stored")
    parser.add_argument("--open-page", choices=["media", "cut", "edit", "fusion", "color", "fairlight", "deliver"], 
                        help="DaVinci Resolve page to open and display")
    
    args = parser.parse_args()
    
    os.makedirs(args.outdir, exist_ok=True)
    
    source = args.source
    is_url = source.startswith("http://") or source.startswith("https://")
    
    # 1. Handle Source File
    if is_url:
        filename = source.split("/")[-1].split("?")[0]
        if not filename or not filename.endswith(".mp4"):
            filename = "downloaded_video.mp4"
        raw_local_path = os.path.join(args.outdir, "raw_" + filename)
        if not download_file(source, raw_local_path):
            sys.exit(1)
    else:
        raw_local_path = source
        if not os.path.exists(raw_local_path):
            print(f"Error: Source file does not exist: {raw_local_path}", file=sys.stderr)
            sys.exit(1)
            
    # 2. Define Output ProRes Path
    base_name = os.path.splitext(os.path.basename(raw_local_path))[0]
    # Remove raw_ prefix if it exists
    if base_name.startswith("raw_"):
        base_name = base_name[4:]
    output_mov_path = os.path.join(args.outdir, base_name + ".mov")
    
    # 3. Transcode
    if not transcode_to_prores(raw_local_path, output_mov_path):
        # Clean up temp raw file if we downloaded it
        if is_url and os.path.exists(raw_local_path):
            os.remove(raw_local_path)
        sys.exit(1)
        
    # Clean up temp raw download
    if is_url and os.path.exists(raw_local_path):
        os.remove(raw_local_path)
        
    # 4. Import to Resolve
    success = import_into_resolve(output_mov_path, args.bin, args.open_page)
    if not success:
        print(f"\nSaved transcoded file at: {os.path.abspath(output_mov_path)}")
        print("Note: Resolve import skipped or failed, but video transcode succeeded.", file=sys.stderr)
        
if __name__ == "__main__":
    main()
