#!/usr/bin/env python3
"""
Debug script to check transcript extraction from a specific .m4a file
"""

import struct
import json
from pathlib import Path


def read_atom(buffer: bytes, offset: int):
    """Read an MPEG-4 atom header."""
    if offset + 8 > len(buffer):
        return None
    size = struct.unpack(">I", buffer[offset:offset+4])[0]
    atom_type = buffer[offset+4:offset+8].decode("ascii", errors="ignore")
    if size < 8 or offset + size > len(buffer):
        return None
    return {"type": atom_type, "size": size, "data": buffer[offset+8:offset+size]}


def find_atom_recursive(buffer: bytes, target: str, depth: int = 0, path: str = ""):
    """Recursively find all instances of an atom type."""
    results = []
    offset = 0
    
    while offset < len(buffer):
        atom = read_atom(buffer, offset)
        if not atom:
            break
        
        current_path = f"{path}/{atom['type']}"
        
        if atom["type"] == target:
            results.append({
                "path": current_path,
                "offset": offset,
                "size": atom["size"],
                "data": atom["data"]
            })
        
        # Recurse into container atoms (common containers)
        if atom["type"] in ["moov", "trak", "udta", "mdia", "minf", "stbl", "meta"]:
            if len(atom["data"]) > 8:
                results.extend(find_atom_recursive(atom["data"], target, depth + 1, current_path))
        
        offset += atom["size"]
    
    return results


def main():
    # Get the most recent .m4a file from the Voice Memos directory
    recordings_dir = Path.home() / "Library/Group Containers/group.com.apple.VoiceMemos.shared/Recordings"
    
    if not recordings_dir.exists():
        print(f"Error: Recordings directory not found: {recordings_dir}")
        return
    
    # Find .m4a files, sorted by modification time (most recent first)
    m4a_files = sorted(recordings_dir.glob("*.m4a"), key=lambda p: p.stat().st_mtime, reverse=True)
    
    if not m4a_files:
        print("No .m4a files found")
        return
    
    print(f"Found {len(m4a_files)} .m4a files")
    print(f"Checking most recent: {m4a_files[0].name}")
    print(f"File size: {m4a_files[0].stat().st_size:,} bytes")
    print()
    
    # Read the file
    buffer = m4a_files[0].read_bytes()
    
    # Look for tsrp atom
    print("Searching for 'tsrp' atom...")
    tsrp_results = find_atom_recursive(buffer, "tsrp")
    
    if tsrp_results:
        print(f"\n✓ Found {len(tsrp_results)} 'tsrp' atom(s):")
        for i, result in enumerate(tsrp_results[:3]):  # Show first 3
            print(f"\n  Instance {i+1}:")
            print(f"    Path: {result['path']}")
            print(f"    Offset: {result['offset']}")
            print(f"    Size: {result['size']}")
            
            # Try to decode the data
            data = result['data']
            text_preview = data[:100].decode('utf-8', errors='ignore')
            print(f"    Data preview: {repr(text_preview)}")
            
            # Look for JSON
            json_start = data.find(b'{')
            if json_start != -1:
                try:
                    json_data = json.loads(data[json_start:])
                    print(f"    ✓ Valid JSON found!")
                    if 'attributedString' in json_data:
                        runs = json_data['attributedString'].get('runs', [])
                        text_parts = [item for item in runs if isinstance(item, str)]
                        transcript = ''.join(text_parts)
                        print(f"    Transcript preview: {transcript[:200]}...")
                except json.JSONDecodeError as e:
                    print(f"    ✗ JSON parse error: {e}")
    else:
        print("\n✗ No 'tsrp' atom found in this file")
        print("\nThis means Apple hasn't generated a transcript yet,")
        print("or it's stored in a different format.")
        print("\nTry opening this memo in Voice Memos app and wait a few seconds,")
        print("then run this debug script again.")
    
    # Also show top-level atoms for reference
    print("\n" + "="*60)
    print("Top-level atoms in file:")
    offset = 0
    for i in range(20):
        if offset >= len(buffer):
            break
        atom = read_atom(buffer, offset)
        if not atom:
            break
        print(f"  @{offset:>8}: {atom['type']} ({atom['size']:>10,} bytes)")
        offset += atom['size']


if __name__ == "__main__":
    main()
