#!/usr/bin/env python3
"""
Voice Memos Bridge Service

A secure bridge that extracts transcripts from Voice Memos and exports them
to a safe location. This runs with Full Disk Access, while the MCP server
does not need FDA - it only reads from the export directory.

This isolates the high-privilege code to a single, auditable component.
"""

import json
import sqlite3
import struct
import time
import hashlib
import sys
from pathlib import Path
from datetime import datetime
from typing import Optional

# Configuration
HOME = Path.home()
VOICE_MEMOS_PATHS = [
    "Library/Group Containers/group.com.apple.VoiceMemos.shared/Recordings",
    "Library/Application Support/com.apple.voicememos/Recordings",
    "Library/Containers/com.apple.VoiceMemos/Data/Library/Application Support/Recordings",
]
DB_FILENAME = "CloudRecordings.db"

# Export directory - this is where the MCP reads from
# Using a hidden directory in home, readable by the user only
EXPORT_DIR = HOME / ".voice-memos-bridge"
EXPORT_DB = EXPORT_DIR / "memos.json"
STATE_FILE = EXPORT_DIR / ".bridge_state.json"

# How often to check for changes (seconds)
POLL_INTERVAL = 5


def get_voice_memos_dir() -> Optional[Path]:
    """Find the Voice Memos directory."""
    for relative in VOICE_MEMOS_PATHS:
        path = HOME / relative
        if path.exists():
            return path
    return None


def get_database_path() -> Optional[Path]:
    """Get the path to the Voice Memos SQLite database."""
    recordings_dir = get_voice_memos_dir()
    if not recordings_dir:
        return None
    db_path = recordings_dir / DB_FILENAME
    return db_path if db_path.exists() else None


def get_audio_path(filename: str) -> Optional[Path]:
    """Get the full path to an audio file with security validation."""
    recordings_dir = get_voice_memos_dir()
    if not recordings_dir:
        return None
    
    # Security: Reject path traversal attempts
    if "/" in filename or "\\" in filename or ".." in filename:
        return None
    
    audio_path = recordings_dir / filename
    
    # Security: Ensure resolved path is within recordings directory
    try:
        audio_path.resolve().relative_to(recordings_dir.resolve())
    except ValueError:
        return None
    
    return audio_path if audio_path.exists() else None


# ===================== MP4 Transcript Extraction =====================


def read_atom(buffer: bytes, offset: int) -> Optional[dict]:
    """Read an MPEG-4 atom header."""
    if offset + 8 > len(buffer):
        return None
    
    size = struct.unpack(">I", buffer[offset:offset+4])[0]
    atom_type = buffer[offset+4:offset+8].decode("ascii", errors="ignore")
    
    if size == 0:
        size = len(buffer) - offset
        data_start = offset + 8
    elif size == 1:
        if offset + 16 > len(buffer):
            return None
        size = struct.unpack(">Q", buffer[offset+8:offset+16])[0]
        data_start = offset + 16
    else:
        data_start = offset + 8
    
    if size < 8 or offset + size > len(buffer):
        return None
    
    return {
        "type": atom_type,
        "size": size,
        "data_start": data_start,
        "data_end": offset + size,
        "data": buffer[data_start:offset + size]
    }


def find_all_atoms(buffer: bytes, offset: int = 0, end: int = None) -> list:
    """Find all atoms recursively."""
    if end is None:
        end = len(buffer)
    
    atoms = []
    current = offset
    
    while current < end:
        atom = read_atom(buffer, current)
        if not atom:
            break
        
        atom["offset"] = current
        atoms.append(atom)
        
        # Container atoms that might have children
        if atom["type"] in ["moov", "trak", "udta", "mdia", "minf", "stbl"]:
            if len(atom["data"]) > 8:
                children = find_all_atoms(buffer, atom["data_start"], atom["data_end"])
                atom["children"] = children
        
        current += atom["size"]
    
    return atoms


def find_tsrp_atom(atoms: list) -> Optional[dict]:
    """Recursively search for tsrp atom."""
    for atom in atoms:
        if atom["type"] == "tsrp":
            return atom
        if "children" in atom:
            found = find_tsrp_atom(atom["children"])
            if found:
                return found
    return None


def extract_transcript_from_file(audio_path: Path) -> Optional[dict]:
    """Extract transcript from the tsrp atom in an .m4a file."""
    try:
        buffer = audio_path.read_bytes()
        
        # Find all atoms recursively
        atoms = find_all_atoms(buffer)
        
        # Find tsrp atom
        tsrp = find_tsrp_atom(atoms)
        if not tsrp:
            return None
        
        # Extract data
        data = buffer[tsrp["data_start"]:tsrp["data_end"]]
        
        # Try to find JSON start
        json_start = 0
        if data[:4] == b'tsrp':
            json_start = 4
        
        brace_idx = data.find(b'{', json_start)
        if brace_idx == -1:
            return None
        
        transcript_json = json.loads(data[brace_idx:])
        
        # Extract plain text - handle different formats
        attributed_string = transcript_json.get("attributedString", {})
        locale = transcript_json.get("locale", {}).get("identifier", "unknown")
        
        # Handle various attributedString formats
        if isinstance(attributed_string, str):
            # Rare: direct string
            return {
                "text": attributed_string,
                "segments": [],
                "locale": locale,
                "has_transcript": len(attributed_string) > 0
            }
        elif isinstance(attributed_string, list):
            # Rare: list format - just join all strings
            text_parts = [item for item in attributed_string if isinstance(item, str)]
            text = "".join(text_parts)
            return {
                "text": text,
                "segments": [],
                "locale": locale,
                "has_transcript": len(text) > 0
            }
        elif isinstance(attributed_string, dict):
            # Standard format with runs and attributeTable
            runs = attributed_string.get("runs", [])
            
            text_parts = []
            for item in runs:
                if isinstance(item, str):
                    text_parts.append(item)
            
            transcript_text = "".join(text_parts)
            
            # Extract segments with timestamps
            attribute_table = attributed_string.get("attributeTable", [])
            segments = []
            current_text = ""
            
            for item in runs:
                if isinstance(item, str):
                    current_text = item
                elif isinstance(item, int) and 0 <= item < len(attribute_table):
                    time_range = attribute_table[item].get("timeRange", [0, 0])
                    segments.append({
                        "text": current_text,
                        "start": time_range[0],
                        "end": time_range[1]
                    })
                    current_text = ""
            
            return {
                "text": transcript_text,
                "segments": segments,
                "locale": locale,
                "has_transcript": len(transcript_text) > 0
            }
        else:
            # Unknown format
            return {
                "text": str(attributed_string),
                "segments": [],
                "locale": locale,
                "has_transcript": False
            }
    
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None


# ===================== Core Data Timestamp Conversion =====================


def coredata_to_timestamp(coredata_timestamp: float) -> datetime:
    """Convert Core Data timestamp to Python datetime."""
    # Core Data timestamps are seconds since Jan 1, 2001
    from datetime import timezone
    cocoa_epoch = datetime(2001, 1, 1, tzinfo=timezone.utc)
    seconds_since_epoch = cocoa_epoch.timestamp() + coredata_timestamp
    return datetime.fromtimestamp(seconds_since_epoch, tz=timezone.utc)


# ===================== Export Functions =====================


def compute_file_hash(file_path: Path) -> str:
    """Compute a hash of file content to detect changes."""
    try:
        content = file_path.read_bytes()
        return hashlib.sha256(content).hexdigest()[:16]
    except OSError:
        return ""


def export_memo(memo_id: int, row: tuple, recordings_dir: Path, existing_data: dict) -> Optional[dict]:
    """Export a single memo's data."""
    z_pk, zpath, zcustomlabel, zencryptedtitle, zdate, zduration = row
    
    audio_path = get_audio_path(zpath)
    if not audio_path:
        return None
    
    # Check if we need to re-extract
    file_hash = compute_file_hash(audio_path)
    memo_key = str(memo_id)
    
    if memo_key in existing_data:
        existing = existing_data[memo_key]
        if existing.get("file_hash") == file_hash:
            # File hasn't changed, keep existing data
            return existing
    
    # Extract or re-extract transcript
    transcript_data = extract_transcript_from_file(audio_path)
    
    if not transcript_data:
        transcript_data = {"text": "", "segments": [], "locale": "unknown", "has_transcript": False}
    
    return {
        "id": memo_id,
        "title": zcustomlabel or zencryptedtitle or zpath,
        "customLabel": zcustomlabel,
        "date": coredata_to_timestamp(zdate).isoformat() if zdate else None,
        "duration": zduration,
        "path": zpath,
        "file_hash": file_hash,
        "exported_at": datetime.now().isoformat(),
        "transcript": transcript_data
    }


def scan_and_export() -> dict:
    """Scan Voice Memos database and export all data."""
    db_path = get_database_path()
    if not db_path:
        return {"error": "Voice Memos database not found", "exported": 0}
    
    recordings_dir = get_voice_memos_dir()
    
    # Load existing export data
    existing_data = {}
    if EXPORT_DB.exists():
        try:
            with open(EXPORT_DB) as f:
                data = json.load(f)
                existing_data = {str(m["id"]): m for m in data.get("memos", [])}
        except (json.JSONDecodeError, KeyError):
            pass
    
    # Connect to Voice Memos database (read-only)
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        cursor = conn.cursor()
        
        # Get all recordings
        cursor.execute("""
            SELECT Z_PK, ZPATH, ZCUSTOMLABEL, ZENCRYPTEDTITLE, ZDATE, ZDURATION
            FROM ZCLOUDRECORDING
            ORDER BY ZDATE DESC
        """)
        
        rows = cursor.fetchall()
        conn.close()
    
    except sqlite3.Error as e:
        return {"error": f"Database error: {e}", "exported": 0}
    
    # Export each memo
    exported_memos = []
    skipped = 0
    updated = 0
    new_exports = 0
    
    for row in rows:
        memo_id = row[0]
        memo_data = export_memo(memo_id, row, recordings_dir, existing_data)
        
        if memo_data:
            exported_memos.append(memo_data)
            
            memo_key = str(memo_id)
            if memo_key not in existing_data:
                new_exports += 1
            elif existing_data[memo_key].get("file_hash") != memo_data.get("file_hash"):
                updated += 1
            else:
                skipped += 1
    
    # Write export file
    export_data = {
        "exported_at": datetime.now().isoformat(),
        "source_db": str(db_path),
        "count": len(exported_memos),
        "memos": exported_memos
    }
    
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    
    # Set restrictive permissions (user read/write only)
    EXPORT_DIR.chmod(0o700)
    
    with open(EXPORT_DB, "w") as f:
        json.dump(export_data, f, indent=2)
    
    EXPORT_DB.chmod(0o600)  # User read/write only
    
    return {
        "exported": len(exported_memos),
        "new": new_exports,
        "updated": updated,
        "unchanged": skipped
    }


# ===================== Watch Mode =====================


def get_db_mtime() -> float:
    """Get modification time of Voice Memos database."""
    db_path = get_database_path()
    if not db_path:
        return 0
    try:
        return db_path.stat().st_mtime
    except OSError:
        return 0


def run_watch_mode():
    """Run continuous watching for changes."""
    print("Voice Memos Bridge - Watch Mode")
    print("=" * 50)
    print(f"Export directory: {EXPORT_DIR}")
    print(f"Poll interval: {POLL_INTERVAL}s")
    print("Press Ctrl+C to stop\n")
    
    last_mtime = 0
    last_export_count = 0
    
    while True:
        current_mtime = get_db_mtime()
        
        if current_mtime != last_mtime:
            print(f"[{datetime.now().strftime('%H:%M:%S')}] Database changed, exporting...")
            result = scan_and_export()
            
            if "error" in result:
                print(f"  Error: {result['error']}")
            else:
                print(f"  Exported: {result['exported']} memos")
                print(f"    - New: {result['new']}")
                print(f"    - Updated: {result['updated']}")
                print(f"    - Unchanged: {result['unchanged']}")
                last_export_count = result['exported']
            
            last_mtime = current_mtime
        
        time.sleep(POLL_INTERVAL)


# ===================== One-Shot Mode =====================


def run_once():
    """Run a single export and exit."""
    print("Voice Memos Bridge - One Shot Export")
    print("=" * 50)
    
    result = scan_and_export()
    
    if "error" in result:
        print(f"Error: {result['error']}")
        return 1
    
    print(f"Exported: {result['exported']} memos")
    print(f"  - New: {result['new']}")
    print(f"  - Updated: {result['updated']}")
    print(f"  - Unchanged: {result['unchanged']}")
    print(f"\nExport location: {EXPORT_DB}")
    
    return 0


# ===================== CLI =====================


def main():
    import argparse
    
    # Declare global at the very start of the function
    global EXPORT_DIR, EXPORT_DB, POLL_INTERVAL
    
    parser = argparse.ArgumentParser(
        description="Voice Memos Bridge - Export transcripts to a safe location"
    )
    parser.add_argument(
        "--watch", "-w",
        action="store_true",
        help="Watch for changes continuously (default: one-shot)"
    )
    parser.add_argument(
        "--export-dir", "-d",
        type=Path,
        default=None,
        help=f"Export directory (default: {EXPORT_DIR})"
    )
    parser.add_argument(
        "--interval", "-i",
        type=int,
        default=None,
        help=f"Poll interval in seconds for watch mode (default: {POLL_INTERVAL})"
    )
    
    args = parser.parse_args()
    
    # Update global config from arguments
    if args.export_dir:
        EXPORT_DIR = args.export_dir
        EXPORT_DB = EXPORT_DIR / "memos.json"
    if args.interval:
        POLL_INTERVAL = args.interval
    
    # Check for Full Disk Access
    db_path = get_database_path()
    if not db_path:
        print("Error: Cannot access Voice Memos database.")
        print("This bridge requires Full Disk Access.")
        print("\nTo grant access:")
        print("1. Open System Settings > Privacy & Security > Full Disk Access")
        print("2. Add your terminal application")
        print("3. Restart the terminal")
        return 1
    
    try:
        if args.watch:
            run_watch_mode()
        else:
            return run_once()
    except KeyboardInterrupt:
        print("\nStopping...")
        return 0


if __name__ == "__main__":
    sys.exit(main())
