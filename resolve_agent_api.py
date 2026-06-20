#!/usr/bin/env python3
import os
import sys
import json
import argparse

# Setup Resolve Environment
def setup_resolve_env():
    resolve_script_api = "/opt/resolve/Developer/Scripting"
    resolve_script_lib = "/opt/resolve/libs/Fusion/fusionscript.so"
    
    if "RESOLVE_SCRIPT_API" not in os.environ:
        os.environ["RESOLVE_SCRIPT_API"] = resolve_script_api
    if "RESOLVE_SCRIPT_LIB" not in os.environ:
        os.environ["RESOLVE_SCRIPT_LIB"] = resolve_script_lib
        
    modules_path = os.path.join(resolve_script_api, "Modules")
    if modules_path not in sys.path:
        sys.path.append(modules_path)

setup_resolve_env()

try:
    import DaVinciResolveScript as dvr
except ImportError:
    dvr = None

# Timecode Conversion Helpers
def timecode_to_frames(tc_str, fps):
    parts = tc_str.replace(";", ":").split(":")
    if len(parts) != 4:
        return 0
    hh, mm, ss, ff = map(int, parts)
    # round FPS to float and do math
    fps_float = float(fps)
    return int(round(((hh * 3600 + mm * 60 + ss) * fps_float) + ff))

def frames_to_timecode(frames, fps):
    fps_float = float(fps)
    ff = int(round(frames % fps_float))
    total_seconds = int(frames // fps_float)
    ss = total_seconds % 60
    total_minutes = total_seconds // 60
    mm = total_minutes % 60
    hh = total_minutes // 60
    return f"{hh:02d}:{mm:02d}:{ss:02d}:{ff:02d}"

def parse_target_frame(frame_arg, start_frame, fps):
    if not frame_arg:
        return None
    # If timecode format "HH:MM:SS:FF"
    if ":" in str(frame_arg) or ";" in str(frame_arg):
        return timecode_to_frames(str(frame_arg), fps)
    
    # If raw frame integer
    try:
        val = int(frame_arg)
        # If less than start_frame, treat as relative to timeline start
        if val < start_frame:
            return start_frame + val
        return val
    except ValueError:
        return None

# Resolve Connection Helpers
def get_resolve():
    if not dvr:
        return None, "DaVinci Resolve scripting API module not found."
    resolve = dvr.scriptapp("Resolve")
    if not resolve:
        return None, "Could not connect to DaVinci Resolve. Ensure Resolve Studio is open."
    return resolve, None

def get_project_and_timeline(resolve):
    pm = resolve.GetProjectManager()
    project = pm.GetCurrentProject()
    if not project:
        return None, None, "No active project found. Please open a project in Resolve."
    timeline = project.GetCurrentTimeline()
    return project, timeline, None

def recursive_find_clip(folder, name_or_path):
    # Check current folder clips
    for clip in folder.GetClipList():
        if clip.GetName() == name_or_path:
            return clip
        file_path = clip.GetClipProperty("File Path")
        if file_path and os.path.basename(file_path) == name_or_path:
            return clip
            
    # Recurse subfolders
    for subfolder in folder.GetSubFolderList():
        found = recursive_find_clip(subfolder, name_or_path)
        if found:
            return found
    return None

# Subcommand Implementations
def cmd_status(args):
    resolve, err = get_resolve()
    if err:
        return {"status": "error", "message": err}
        
    project, timeline, err = get_project_and_timeline(resolve)
    if err:
        return {"status": "connected", "project": None, "message": err}
        
    fps = project.GetSetting("timelineFrameRate")
    if not fps:
        fps = 24.0 # Fallback
    else:
        fps = float(fps)
        
    width = project.GetSetting("timelineResolutionWidth")
    height = project.GetSetting("timelineResolutionHeight")
    resolution = f"{width}x{height}" if width and height else None
    
    result = {
        "status": "connected",
        "project": {
            "name": project.GetName(),
            "timeline": None
        }
    }
    
    if timeline:
        start_frame = timeline.GetStartFrame()
        end_frame = timeline.GetEndFrame()
        tc = timeline.GetCurrentTimecode()
        
        abs_frame = timecode_to_frames(tc, fps) if tc else None
        rel_frame = (abs_frame - start_frame) if (abs_frame is not None and start_frame is not None) else None
        
        result["project"]["timeline"] = {
            "name": timeline.GetName(),
            "timecode": tc,
            "current_frame_absolute": abs_frame,
            "current_frame_relative": rel_frame,
            "start_frame": start_frame,
            "end_frame": end_frame,
            "fps": fps,
            "resolution": resolution
        }
        
    return result

def cmd_list_projects(args):
    resolve, err = get_resolve()
    if err:
        return {"status": "error", "message": err}
        
    pm = resolve.GetProjectManager()
    projects = pm.GetProjectListInCurrentFolder()
    
    # In some API environments, it could be a dict/list
    proj_names = []
    if isinstance(projects, list):
        proj_names = projects
    elif isinstance(projects, dict):
        proj_names = list(projects.values())
        
    return {"status": "success", "projects": proj_names}

def cmd_get_timeline(args):
    resolve, err = get_resolve()
    if err:
        return {"status": "error", "message": err}
        
    project, timeline, err = get_project_and_timeline(resolve)
    if err:
        return {"status": "error", "message": err}
        
    if not timeline:
        return {"status": "error", "message": "No active timeline found in project."}
        
    fps = float(project.GetSetting("timelineFrameRate") or 24.0)
    start_frame = timeline.GetStartFrame()
    
    result = {
        "status": "success",
        "timeline": {
            "name": timeline.GetName(),
            "fps": fps,
            "tracks": {
                "video": [],
                "audio": []
            }
        }
    }
    
    # Fetch tracks
    for track_type in ["video", "audio"]:
        track_count = timeline.GetTrackCount(track_type)
        for i in range(1, int(track_count) + 1):
            clips = timeline.GetItemListInTrack(track_type, i)
            clip_list = []
            if clips:
                for clip in clips:
                    mp_item = clip.GetMediaPoolItem()
                    mp_name = mp_item.GetName() if mp_item else None
                    clip_list.append({
                        "name": clip.GetName(),
                        "start_frame_absolute": clip.GetStart(),
                        "start_frame_relative": clip.GetStart() - start_frame,
                        "end_frame_absolute": clip.GetEnd(),
                        "end_frame_relative": clip.GetEnd() - start_frame,
                        "duration_frames": clip.GetDuration(),
                        "media_pool_name": mp_name
                    })
            result["timeline"]["tracks"][track_type].append({
                "track_index": i,
                "clips": clip_list
            })
            
    return result

def cmd_get_markers(args):
    resolve, err = get_resolve()
    if err:
        return {"status": "error", "message": err}
        
    project, timeline, err = get_project_and_timeline(resolve)
    if err:
        return {"status": "error", "message": err}
        
    if not timeline:
        return {"status": "error", "message": "No active timeline found in project."}
        
    fps = float(project.GetSetting("timelineFrameRate") or 24.0)
    start_frame = timeline.GetStartFrame()
    
    markers = timeline.GetMarkers()
    marker_list = []
    
    if markers:
        for frame_id, info in markers.items():
            abs_frame = int(float(frame_id))
            marker_list.append({
                "frame_absolute": abs_frame,
                "frame_relative": abs_frame - start_frame,
                "timecode": frames_to_timecode(abs_frame, fps),
                "color": info.get("color"),
                "name": info.get("name"),
                "note": info.get("note"),
                "duration": info.get("duration", 1)
            })
            
    # Sort chronologically
    marker_list.sort(key=lambda x: x["frame_absolute"])
    
    return {"status": "success", "markers": marker_list}

def cmd_add_marker(args):
    resolve, err = get_resolve()
    if err:
        return {"status": "error", "message": err}
        
    project, timeline, err = get_project_and_timeline(resolve)
    if err:
        return {"status": "error", "message": err}
        
    if not timeline:
        return {"status": "error", "message": "No active timeline found."}
        
    fps = float(project.GetSetting("timelineFrameRate") or 24.0)
    start_frame = timeline.GetStartFrame()
    
    # Default target frame to playhead if not specified
    if args.frame is None:
        tc = timeline.GetCurrentTimecode()
        target_frame = timecode_to_frames(tc, fps)
    else:
        target_frame = parse_target_frame(args.frame, start_frame, fps)
        
    if target_frame is None:
        return {"status": "error", "message": f"Invalid frame or timecode format: {args.frame}"}
        
    success = timeline.AddMarker(
        target_frame,
        args.color or "Blue",
        args.name,
        args.note or "",
        args.duration or 1
    )
    
    if success:
        tc_str = frames_to_timecode(target_frame, fps)
        return {
            "status": "success", 
            "message": f"Marker '{args.name}' successfully added.",
            "details": {
                "frame_absolute": target_frame,
                "frame_relative": target_frame - start_frame,
                "timecode": tc_str,
                "color": args.color or "Blue"
            }
        }
    return {"status": "error", "message": "Resolve API timeline.AddMarker failed."}

def cmd_delete_marker(args):
    resolve, err = get_resolve()
    if err:
        return {"status": "error", "message": err}
        
    project, timeline, err = get_project_and_timeline(resolve)
    if err:
        return {"status": "error", "message": err}
        
    if not timeline:
        return {"status": "error", "message": "No active timeline found."}
        
    fps = float(project.GetSetting("timelineFrameRate") or 24.0)
    start_frame = timeline.GetStartFrame()
    
    target_frame = parse_target_frame(args.frame, start_frame, fps)
    if target_frame is None:
        return {"status": "error", "message": f"Invalid frame or timecode format: {args.frame}"}
        
    success = timeline.DeleteMarkerAtFrame(target_frame)
    if success:
        return {"status": "success", "message": f"Marker at frame {target_frame} deleted."}
    return {"status": "error", "message": f"No marker found or deletion failed at frame {target_frame}."}

def cmd_set_playhead(args):
    resolve, err = get_resolve()
    if err:
        return {"status": "error", "message": err}
        
    project, timeline, err = get_project_and_timeline(resolve)
    if err:
        return {"status": "error", "message": err}
        
    if not timeline:
        return {"status": "error", "message": "No active timeline found."}
        
    fps = float(project.GetSetting("timelineFrameRate") or 24.0)
    start_frame = timeline.GetStartFrame()
    
    # Resolve SetCurrentTimecode accepts timecode string
    tc_str = None
    if ":" in str(args.frame) or ";" in str(args.frame):
        tc_str = str(args.frame)
    else:
        try:
            target_frame = int(args.frame)
            if target_frame < start_frame:
                target_frame += start_frame
            tc_str = frames_to_timecode(target_frame, fps)
        except ValueError:
            return {"status": "error", "message": f"Invalid frame specification: {args.frame}"}
            
    success = timeline.SetCurrentTimecode(tc_str)
    if success:
        return {"status": "success", "message": f"Playhead seeked to timecode {tc_str}."}
    return {"status": "error", "message": f"Failed to seek playhead to {tc_str}."}

def cmd_add_clip(args):
    resolve, err = get_resolve()
    if err:
        return {"status": "error", "message": err}
        
    project, timeline, err = get_project_and_timeline(resolve)
    if err:
        return {"status": "error", "message": err}
        
    if not timeline:
        return {"status": "error", "message": "No active timeline found."}
        
    media_pool = project.GetMediaPool()
    root_folder = media_pool.GetRootFolder()
    
    # 1. Recursive search for target clip in media pool
    clip_item = recursive_find_clip(root_folder, args.clip_name)
    if not clip_item:
        return {
            "status": "error", 
            "message": f"Clip '{args.clip_name}' not found in the Media Pool bins. Please import it first."
        }
        
    fps = float(project.GetSetting("timelineFrameRate") or 24.0)
    start_frame = timeline.GetStartFrame()
    
    # 2. Determine target position
    target_frame = None
    if args.frame is not None:
        target_frame = parse_target_frame(args.frame, start_frame, fps)
    else:
        # Default to playhead
        tc = timeline.GetCurrentTimecode()
        target_frame = timecode_to_frames(tc, fps)
        
    track_index = args.track or 1
    
    # 3. Construct timeline item specification
    item_spec = {
        "mediaPoolItem": clip_item,
        "trackIndex": int(track_index)
    }
    if target_frame is not None:
        item_spec["recordFrame"] = int(target_frame)
        
    # AppendToTimeline requires a list of dicts
    result_timeline_items = media_pool.AppendToTimeline([item_spec])
    
    if result_timeline_items and len(result_timeline_items) > 0:
        actual_item = result_timeline_items[0]
        return {
            "status": "success",
            "message": f"Clip '{args.clip_name}' added to timeline.",
            "details": {
                "clip_name": actual_item.GetName(),
                "track": track_index,
                "start_frame_absolute": actual_item.GetStart(),
                "start_frame_relative": actual_item.GetStart() - start_frame,
                "duration_frames": actual_item.GetDuration()
            }
        }
        
    return {"status": "error", "message": "Resolve API mediaPool.AppendToTimeline returned empty results."}

def cmd_create_timeline(args):
    resolve, err = get_resolve()
    if err:
        return {"status": "error", "message": err}
        
    project, _, err = get_project_and_timeline(resolve)
    if err:
        return {"status": "error", "message": err}
        
    media_pool = project.GetMediaPool()
    timeline = media_pool.CreateEmptyTimeline(args.name)
    if timeline:
        return {
            "status": "success",
            "message": f"Timeline '{args.name}' successfully created.",
            "timeline": {
                "name": timeline.GetName(),
                "start_frame": timeline.GetStartFrame()
            }
        }
    return {"status": "error", "message": f"Failed to create empty timeline '{args.name}'."}

def main():
    parser = argparse.ArgumentParser(
        description="CLI bridge for AI agents to query and control DaVinci Resolve Studio."
    )
    subparsers = parser.add_subparsers(dest="command", required=True)
    
    # status command
    subparsers.add_parser("status", help="Get Resolve connection, active project, and active timeline status.")
    
    # list-projects command
    subparsers.add_parser("list-projects", help="List all projects in the current database.")
    
    # get-timeline command
    subparsers.add_parser("get-timeline", help="Get tracks and clips from the active timeline.")
    
    # get-markers command
    subparsers.add_parser("get-markers", help="Get all markers on the active timeline.")
    
    # add-marker command
    p_add_marker = subparsers.add_parser("add-marker", help="Add a marker to the active timeline.")
    p_add_marker.add_argument("--name", required=True, help="Name/Title of the marker.")
    p_add_marker.add_argument("--frame", help="Frame number (relative or absolute) or timecode (HH:MM:SS:FF). Defaults to playhead.")
    p_add_marker.add_argument("--note", help="Description note for the marker.")
    p_add_marker.add_argument("--color", help="Color of the marker (e.g. Blue, Green, Red, Cyan).")
    p_add_marker.add_argument("--duration", type=int, help="Duration in frames.")
    
    # delete-marker command
    p_del_marker = subparsers.add_parser("delete-marker", help="Delete a marker by frame.")
    p_del_marker.add_argument("--frame", required=True, help="Frame number or timecode to delete.")
    
    # set-playhead command
    p_playhead = subparsers.add_parser("set-playhead", help="Seek the timeline playhead to a specific frame or timecode.")
    p_playhead.add_argument("--frame", required=True, help="Frame number or timecode to seek to.")
    
    # add-clip command
    p_add_clip = subparsers.add_parser("add-clip", help="Add a clip from the media pool to the active timeline.")
    p_add_clip.add_argument("--clip-name", required=True, help="Name of the clip in the media pool.")
    p_add_clip.add_argument("--frame", help="Frame number or timecode. Defaults to playhead.")
    p_add_clip.add_argument("--track", type=int, help="Target video track number. Defaults to 1.")
    
    # create-timeline command
    p_create_tl = subparsers.add_parser("create-timeline", help="Create a new empty timeline in the current project.")
    p_create_tl.add_argument("--name", required=True, help="Name of the new timeline.")
    
    args = parser.parse_args()
    
    # Execute commands
    commands = {
        "status": cmd_status,
        "list-projects": cmd_list_projects,
        "get-timeline": cmd_get_timeline,
        "get-markers": cmd_get_markers,
        "add-marker": cmd_add_marker,
        "delete-marker": cmd_delete_marker,
        "set-playhead": cmd_set_playhead,
        "add-clip": cmd_add_clip,
        "create-timeline": cmd_create_timeline
    }
    
    result = commands[args.command](args)
    
    # Print formatted JSON stdout
    print(json.dumps(result, indent=2))
    
    # Exit code matches status
    if result.get("status") == "error":
        sys.exit(1)
    sys.exit(0)

if __name__ == "__main__":
    main()
