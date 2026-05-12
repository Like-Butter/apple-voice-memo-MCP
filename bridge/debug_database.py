#!/usr/bin/env python3
"""
Debug script to check if transcripts are stored in the SQLite database
or in sidecar files alongside the .m4a files.
"""

import sqlite3
from pathlib import Path


def main():
    # Voice Memos database
    db_path = Path.home() / "Library/Group Containers/group.com.apple.VoiceMemos.shared/Recordings/CloudRecordings.db"
    recordings_dir = Path.home() / "Library/Group Containers/group.com.apple.VoiceMemos.shared/Recordings"
    
    if not db_path.exists():
        print(f"Error: Database not found: {db_path}")
        return
    
    print(f"Database: {db_path}")
    print()
    
    # Connect to database
    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    cursor = conn.cursor()
    
    # Get table schema to see what columns exist
    print("Database schema:")
    cursor.execute("SELECT name FROM sqlite_master WHERE type='table'")
    tables = cursor.fetchall()
    for table in tables:
        print(f"  Table: {table[0]}")
        cursor.execute(f"PRAGMA table_info({table[0]})")
        columns = cursor.fetchall()
        for col in columns:
            print(f"    - {col[1]} ({col[2]})")
    print()
    
    # Check ZCLOUDRECORDING for transcript-related columns
    print("Checking ZCLOUDRECORDING for transcript data...")
    cursor.execute("SELECT * FROM ZCLOUDRECORDING ORDER BY ZDATE DESC LIMIT 3")
    rows = cursor.fetchall()
    
    # Get column names
    cursor.execute("PRAGMA table_info(ZCLOUDRECORDING)")
    columns = [col[1] for col in cursor.fetchall()]
    
    print(f"Columns: {columns}")
    print()
    
    for i, row in enumerate(rows):
        print(f"Row {i+1}:")
        for col, val in zip(columns, row):
            if val is not None:
                # Check if it looks like text/transcript data
                val_str = str(val)
                if len(val_str) > 50 or 'transcript' in col.lower() or 'text' in col.lower():
                    print(f"  {col}: {val_str[:100]}...")
                else:
                    print(f"  {col}: {val}")
        print()
    
    # Check for sidecar files
    print("Checking for sidecar files...")
    cursor.execute("SELECT ZPATH FROM ZCLOUDRECORDING ORDER BY ZDATE DESC LIMIT 5")
    rows = cursor.fetchall()
    
    for row in rows:
        filename = row[0]
        m4a_path = recordings_dir / filename
        base_name = m4a_path.stem
        
        print(f"\n  {filename}:")
        
        # Check for various sidecar file patterns
        patterns = [
            f"{base_name}.txt",
            f"{base_name}.json",
            f"{base_name}.transcript",
            f"{base_name}.srt",
            f"{base_name}.vtt",
            f"{m4a_path.name}.txt",
            f".{base_name}.txt",
        ]
        
        found_any = False
        for pattern in patterns:
            sidecar_path = recordings_dir / pattern
            if sidecar_path.exists():
                print(f"    ✓ Found sidecar: {pattern}")
                # Try to read it
                try:
                    content = sidecar_path.read_text(encoding='utf-8', errors='ignore')
                    print(f"      Content preview: {content[:100]}...")
                except Exception as e:
                    print(f"      Error reading: {e}")
                found_any = True
        
        if not found_any:
            print(f"    ✗ No sidecar files found")
    
    conn.close()
    
    print("\n" + "="*60)
    print("Summary:")
    print("If you see transcript text in the database columns above,")
    print("then we need to update the bridge to read from SQLite.")
    print("\nIf you see sidecar files, we need to read those instead.")


if __name__ == "__main__":
    main()
