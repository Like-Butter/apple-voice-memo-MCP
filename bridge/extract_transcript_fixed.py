#!/usr/bin/env python3
"""
Fixed transcript extraction based on research from:
- https://thomascountz.com/2025/06/08/unlocking-apple-voice-memo-transcripts
- https://gist.github.com/pedramamini/f4efacfe7080e07e18f54e13d8243dc1

The tsrp atom is at: moov/trak/udta/tsrp
"""

import json
import struct
from pathlib import Path


def read_atom(buffer: bytes, offset: int):
    """Read an MPEG-4 atom header."""
    if offset + 8 > len(buffer):
        return None
    
    size = struct.unpack(">I", buffer[offset:offset+4])[0]
    atom_type = buffer[offset+4:offset+8].decode("ascii", errors="ignore")
    
    if size == 0:
        # Atom extends to end of file
        size = len(buffer) - offset
    elif size == 1:
        # Extended size (64-bit)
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


def find_all_atoms(buffer: bytes, offset: int = 0, end: int = None, depth: int = 0):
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
                children = find_all_atoms(buffer, atom["data_start"], atom["data_end"], depth + 1)
                atom["children"] = children
        
        current += atom["size"]
    
    return atoms


def find_tsrp_atom(atoms: list):
    """Recursively search for tsrp atom."""
    for atom in atoms:
        if atom["type"] == "tsrp":
            return atom
        if "children" in atom:
            found = find_tsrp_atom(atom["children"])
            if found:
                return found
    return None


def extract_transcript(audio_path: Path) -> dict:
    """Extract transcript from .m4a file."""
    buffer = audio_path.read_bytes()
    
    # Find all atoms
    atoms = find_all_atoms(buffer)
    
    # Find tsrp atom
    tsrp = find_tsrp_atom(atoms)
    
    if not tsrp:
        return None
    
    # Extract data - skip the "tsrp" prefix if present
    data = buffer[tsrp["data_start"]:tsrp["data_end"]]
    
    # Try to find JSON start
    json_start = 0
    if data[:4] == b'tsrp':
        json_start = 4
    
    # Find opening brace
    brace_idx = data.find(b'{', json_start)
    if brace_idx == -1:
        return None
    
    try:
        transcript_json = json.loads(data[brace_idx:])
        
        # Extract text from runs
        attributed_string = transcript_json.get("attributedString", {})
        runs = attributed_string.get("runs", [])
        
        text_parts = []
        for item in runs:
            if isinstance(item, str):
                text_parts.append(item)
        
        transcript_text = "".join(text_parts)
        
        # Extract segments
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
            "locale": transcript_json.get("locale", {}).get("identifier", "unknown"),
            "has_transcript": len(transcript_text) > 0,
            "atom_size": tsrp["size"],
            "atom_offset": tsrp["offset"]
        }
    
    except (json.JSONDecodeError, UnicodeDecodeError) as e:
        return {"error": str(e), "has_transcript": False}


def main():
    import sys
    
    if len(sys.argv) < 2:
        # Find most recent .m4a in Voice Memos
        recordings_dir = Path.home() / "Library/Group Containers/group.com.apple.VoiceMemos.shared/Recordings"
        m4a_files = sorted(recordings_dir.glob("*.m4a"), key=lambda p: p.stat().st_mtime, reverse=True)
        
        if not m4a_files:
            print("No .m4a files found")
            return
        
        audio_path = m4a_files[0]
        print(f"Testing most recent: {audio_path.name}")
    else:
        audio_path = Path(sys.argv[1])
    
    print(f"File: {audio_path}")
    print(f"Size: {audio_path.stat().st_size:,} bytes")
    print()
    
    result = extract_transcript(audio_path)
    
    if result:
        if "error" in result:
            print(f"Error: {result['error']}")
        elif result.get("has_transcript"):
            print(f"✓ Found transcript!")
            print(f"  Atom offset: {result['atom_offset']}")
            print(f"  Atom size: {result['atom_size']:,} bytes")
            print(f"  Locale: {result['locale']}")
            print(f"  Text length: {len(result['text'])} characters")
            print(f"  Segments: {len(result['segments'])}")
            print()
            print("Transcript:")
            print("=" * 60)
            print(result['text'])
        else:
            print("✗ No transcript found in tsrp atom")
    else:
        print("✗ No tsrp atom found")
        print("\nThis file may not have a transcript yet.")
        print("Try opening it in Voice Memos app first to trigger transcription.")


if __name__ == "__main__":
    main()
