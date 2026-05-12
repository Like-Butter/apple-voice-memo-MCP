#!/usr/bin/env python3
"""
Voice Memos Bridge with Parakeet Transcription Support

This version uses your local parakeet installation to transcribe memos
instead of relying on Apple's transcript storage.
"""

import json
import sqlite3
import hashlib
import subprocess
import sys
import time
from pathlib import Path
from datetime import datetime
from typing import Optional

HOME = Path.home()
VOICE_MEMOS_PATHS = [
    "Library/Group Containers/group.com.apple.VoiceMemos.shared/Recordings",
]
DB_FILENAME = "CloudRecordings.db"

EXPORT_DIR = HOME / ".voice-memos-bridge"
EXPORT_DB = EXPORT_DIR / "memos.json"
POLL_INTERVAL = 5

# Parakeet configuration
PARAKEET_BINARY = "parakeet"  # Assumes it's in PATH
PARAKEET_MODEL = "tdt-ctc-110m"  # or "tdt-600m" for multilingual


def get_voice_memos_dir() -> Optional[Path]:
    for relative in VOICE_MEMOS_PATHS:
        path = HOME / relative
        if path.exists():
            return path
    return None


def get_database_path() -> Optional[Path]:
    recordings_dir = get_voice_memos_dir()
    if not recordings_dir:
        return None
    db_path = recordings_dir / DB_FILENAME
    return db_path if db_path.exists() else None


def get_audio_path(filename: str) -> Optional[Path]:
    recordings_dir = get_voice_memos_dir()
    if not recordings_dir:
        return None
    if "/" in filename or "\\" in filename or ".." in filename:
        return None
    audio_path = recordings_dir / filename
    try:
        audio_path.resolve().relative_to(recordings_dir.resolve())
    except ValueError:
        return None
    return audio_path if audio_path.exists() else None


def compute_file_hash(file_path: Path) -> str:
    try:
        content = file_path.read_bytes()
        return hashlib.sha256(content).hexdigest()[:16]
    except OSError:
        return ""


def transcribe_with_parakeet(audio_path: Path) -> Optional[dict]:
    """Transcribe audio using local parakeet."""
    try:
        # Run parakeet
        result = subprocess.run(
            [PARAKEET_BINARY, str(audio_path), "-m", PARAKEET_MODEL],
            capture_output=True,
            text=True,
            timeout=300  # 5 minutes max for long recordings
        )
        
        if result.returncode != 0:
            print(f"  Parakeet error: {result.stderr}")
            return None
        
        transcript_text = result.stdout.strip()
        
        return {
            "text": transcript_text,
            "segments": [],  # Parakeet may not provide timestamps
            "locale": "en",  # Adjust based on your parakeet model
            "has_transcript": len(transcript_text) > 0,
            "engine": "parakeet",
            "model": PARAKEET_MODEL
        }
    
    except subprocess.TimeoutExpired:
        print(f"  Transcription timed out")
        return None
    except FileNotFoundError:
        print(f"  Parakeet not found in PATH. Is it installed?")
        return None
    except Exception as e:
        print(f"  Transcription error: {e}")
        return None


def coredata_to_timestamp(coredata_timestamp: float) -> datetime:
    from datetime import timezone
    cocoa_epoch = datetime(2001, 1, 1, tzinfo=timezone.utc)
    seconds_since_epoch = cocoa_epoch.timestamp() + coredata_timestamp
    return datetime.fromtimestamp(seconds_since_epoch, tz=timezone.utc)


def export_memo(memo_id: int, row: tuple, existing_data: dict) -> Optional[dict]:
    z_pk, zpath, zcustomlabel, zencryptedtitle, zdate, zduration = row
    
    audio_path = get_audio_path(zpath)
    if not audio_path:
        return None
    
    file_hash = compute_file_hash(audio_path)
    memo_key = str(memo_id)
    
    # Check if we already have this with same hash
    if memo_key in existing_data:
        existing = existing_data[memo_key]
        if existing.get("file_hash") == file_hash and existing.get("transcript", {}).get("has_transcript"):
            return existing
    
    # Transcribe with parakeet
    print(f"  Transcribing: {zpath[:50]}...")
    transcript_data = transcribe_with_parakeet(audio_path)
    
    if not transcript_data:
        transcript_data = {
            "text": "",
            "segments": [],
            "locale": "unknown",
            "has_transcript": False,
            "engine": "parakeet",
            "error": "Transcription failed"
        }
    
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


def scan_and_export():
    db_path = get_database_path()
    if not db_path:
        return {"error": "Voice Memos database not found", "exported": 0}
    
    existing_data = {}
    if EXPORT_DB.exists():
        try:
            with open(EXPORT_DB) as f:
                data = json.load(f)
                existing_data = {str(m["id"]): m for m in data.get("memos", [])}
        except (json.JSONDecodeError, KeyError):
            pass
    
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        cursor = conn.cursor()
        cursor.execute("""
            SELECT Z_PK, ZPATH, ZCUSTOMLABEL, ZENCRYPTEDTITLE, ZDATE, ZDURATION
            FROM ZCLOUDRECORDING
            ORDER BY ZDATE DESC
        """)
        rows = cursor.fetchall()
        conn.close()
    except sqlite3.Error as e:
        return {"error": f"Database error: {e}", "exported": 0}
    
    exported_memos = []
    skipped = 0
    updated = 0
    new_exports = 0
    
    for row in rows:
        memo_id = row[0]
        memo_data = export_memo(memo_id, row, existing_data)
        
        if memo_data:
            exported_memos.append(memo_data)
            
            memo_key = str(memo_id)
            if memo_key not in existing_data:
                new_exports += 1
            elif existing_data[memo_key].get("file_hash") != memo_data.get("file_hash"):
                updated += 1
            else:
                skipped += 1
    
    export_data = {
        "exported_at": datetime.now().isoformat(),
        "source_db": str(db_path),
        "count": len(exported_memos),
        "transcription_engine": "parakeet",
        "memos": exported_memos
    }
    
    EXPORT_DIR.mkdir(parents=True, exist_ok=True)
    EXPORT_DIR.chmod(0o700)
    
    with open(EXPORT_DB, "w") as f:
        json.dump(export_data, f, indent=2)
    
    EXPORT_DB.chmod(0o600)
    
    return {
        "exported": len(exported_memos),
        "new": new_exports,
        "updated": updated,
        "unchanged": skipped
    }


def main():
    print("Voice Memos Bridge - Parakeet Transcription Edition")
    print("=" * 60)
    print(f"Export directory: {EXPORT_DIR}")
    print(f"Transcription: Parakeet ({PARAKEET_MODEL})")
    print()
    
    db_path = get_database_path()
    if not db_path:
        print("Error: Cannot access Voice Memos database.")
        print("Grant Full Disk Access to your terminal application.")
        return 1
    
    result = scan_and_export()
    
    if "error" in result:
        print(f"Error: {result['error']}")
        return 1
    
    print(f"\nExported: {result['exported']} memos")
    print(f"  - New: {result['new']}")
    print(f"  - Updated: {result['updated']}")
    print(f"  - Unchanged: {result['unchanged']}")
    print(f"\nExport location: {EXPORT_DB}")
    
    return 0


if __name__ == "__main__":
    sys.exit(main())
