#!/usr/bin/env python3
"""
Standalone demo: Extract transcript from a Voice Memo .m4a file

This demonstrates how the transcript extraction works without needing
the full MCP server or database access. Just give it a path to an .m4a file.

Usage:
    python3 demo_extract.py "/path/to/your/recording.m4a"
"""

import json
import struct
import sys
from pathlib import Path


def read_atom(buffer: bytes, offset: int):
    """Read an MPEG-4 atom header."""
    if offset + 8 > len(buffer):
        return None
    
    size = struct.unpack(">I", buffer[offset:offset+4])[0]
    atom_type = buffer[offset+4:offset+8].decode("ascii", errors="ignore")
    
    if size < 8 or offset + size > len(buffer):
        return None
    
    return {
        "type": atom_type,
        "size": size,
        "data": buffer[offset+8:offset+size]
    }


def find_atom(buffer: bytes, atom_type: str, offset: int = 0):
    """Find an atom of a specific type."""
    current = offset
    while current < len(buffer):
        atom = read_atom(buffer, current)
        if not atom:
            break
        if atom["type"] == atom_type:
            return atom
        current += atom["size"]
    return None


def find_nested_atom(buffer: bytes, path: list[str]):
    """Navigate nested atoms (moov → trak → udta → tsrp)."""
    current = buffer
    for atom_type in path:
        atom = find_atom(current, atom_type)
        if not atom:
            return None
        current = atom["data"]
    return {"type": path[-1], "data": current}


def extract_transcript(file_path: Path):
    """Extract transcript from Voice Memo .m4a file."""
    print(f"Reading: {file_path}")
    print(f"File size: {file_path.stat().st_size:,} bytes")
    
    buffer = file_path.read_bytes()
    
    # Navigate to moov/trak/udta/tsrp
    print("\nScanning MPEG-4 atoms...")
    print("  Looking for: moov → trak → udta → tsrp")
    
    tsrp = find_nested_atom(buffer, ["moov", "trak", "udta", "tsrp"])
    
    if not tsrp:
        print("\n❌ No 'tsrp' atom found. This file doesn't contain a transcript.")
        print("   (Apple stores transcripts in a custom 'tsrp' atom on macOS Sequoia+)")
        return None
    
    print("  ✓ Found 'tsrp' atom!")
    
    # Parse the JSON data
    data_str = tsrp["data"].decode("utf-8", errors="ignore")
    
    # Skip "tsrp" prefix if present
    json_start = 0
    if data_str.startswith("tsrp"):
        json_start = 4
    
    brace_idx = data_str.find("{", json_start)
    if brace_idx == -1:
        print("❌ Could not find JSON data in tsrp atom")
        return None
    
    try:
        tsrp_data = json.loads(data_str[brace_idx:])
    except json.JSONDecodeError as e:
        print(f"❌ Failed to parse JSON: {e}")
        return None
    
    # Extract transcript
    attributed_string = tsrp_data.get("attributedString", {})
    runs = attributed_string.get("runs", [])
    
    # Build plain text
    text_parts = []
    for item in runs:
        if isinstance(item, str):
            text_parts.append(item)
    
    transcript = "".join(text_parts)
    locale = tsrp_data.get("locale", {}).get("identifier", "unknown")
    
    # Extract segments with timestamps
    segments = []
    attribute_table = attributed_string.get("attributeTable", [])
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
        "transcript": transcript,
        "locale": locale,
        "segments": segments,
        "raw_tsrp": tsrp_data
    }


def main():
    if len(sys.argv) < 2:
        print("Usage: python3 demo_extract.py <path-to-m4a-file>")
        print("\nExample:")
        print('  python3 demo_extract.py "~/Library/Group Containers/group.com.apple.VoiceMemos.shared/Recordings/recording.m4a"')
        sys.exit(1)
    
    file_path = Path(sys.argv[1]).expanduser().resolve()
    
    if not file_path.exists():
        print(f"❌ File not found: {file_path}")
        sys.exit(1)
    
    if not file_path.suffix.lower() == ".m4a":
        print(f"⚠️  Warning: Expected .m4a file, got {file_path.suffix}")
    
    result = extract_transcript(file_path)
    
    if result:
        print("\n" + "=" * 60)
        print("TRANSCRIPT")
        print("=" * 60)
        print(f"Locale: {result['locale']}")
        print(f"Length: {len(result['transcript'])} characters")
        print(f"Segments: {len(result['segments'])}")
        print("\nText:")
        print("-" * 60)
        print(result['transcript'])
        print("-" * 60)
        
        if result['segments']:
            print("\nTimestamped Segments:")
            for seg in result['segments'][:5]:  # Show first 5
                print(f"  [{seg['start']:.1f}s - {seg['end']:.1f}s] {seg['text'][:60]}")
            if len(result['segments']) > 5:
                print(f"  ... and {len(result['segments']) - 5} more segments")
        
        print("\n" + "=" * 60)
        print("Raw TSRP JSON structure saved to: tsrp_debug.json")
        Path("tsrp_debug.json").write_text(json.dumps(result['raw_tsrp'], indent=2))


if __name__ == "__main__":
    main()
