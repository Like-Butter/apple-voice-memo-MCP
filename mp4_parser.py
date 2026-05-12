"""
MP4/MPEG-4 Atom Parser for Voice Memos
Extracts transcripts from the custom 'tsrp' atom that Apple uses in .m4a files.

The transcript is stored at: moov/trak/udta/tsrp
"""

import struct
import json
from pathlib import Path
from typing import Optional
from dataclasses import dataclass


@dataclass
class Atom:
    """Represents an MPEG-4 atom/box."""
    type: str
    size: int
    data: bytes


class MP4Parser:
    """Parser for MPEG-4 file format atoms."""
    
    @staticmethod
    def read_atom(data: bytes, offset: int) -> Optional[Atom]:
        """
        Read a single atom from the buffer.
        
        MPEG-4 atom structure:
        - 4 bytes: size (big-endian uint32)
        - 4 bytes: type (4 ASCII characters)
        - remaining: data
        """
        if offset + 8 > len(data):
            return None
        
        # Read size (big-endian 32-bit unsigned)
        size = struct.unpack(">I", data[offset:offset+4])[0]
        
        # Extended size (64-bit) - skip for now as Voice Memos don't use it
        if size == 1:
            # Extended size at offset+8 (not expected in Voice Memos)
            return None
        
        if size == 0:
            # Atom extends to end of file
            size = len(data) - offset
        
        if size < 8 or offset + size > len(data):
            return None
        
        # Read type
        atom_type = data[offset+4:offset+8].decode("ascii", errors="ignore")
        
        # Read data (excluding header)
        atom_data = data[offset+8:offset+size]
        
        return Atom(type=atom_type, size=size, data=atom_data)
    
    @classmethod
    def find_atom(cls, data: bytes, target_type: str, offset: int = 0) -> Optional[Atom]:
        """Find a specific atom type in the data."""
        current_offset = offset
        
        while current_offset < len(data):
            atom = cls.read_atom(data, current_offset)
            if atom is None:
                break
            
            if atom.type == target_type:
                return atom
            
            current_offset += atom.size
        
        return None
    
    @classmethod
    def find_nested_atom(cls, data: bytes, path: list[str]) -> Optional[Atom]:
        """
        Navigate to a nested atom following the given path.
        
        Example: ['moov', 'trak', 'udta', 'tsrp']
        """
        current_data = data
        
        for atom_type in path:
            atom = cls.find_atom(current_data, atom_type)
            if atom is None:
                return None
            current_data = atom.data
        
        return Atom(type=path[-1], size=len(current_data), data=current_data)


def extract_tsrp_atom(file_path: str) -> Optional[dict]:
    """
    Extract the tsrp atom data from a .m4a file.
    
    The tsrp atom contains JSON transcript data in this format:
    {
        "attributedString": {
            "attributeTable": [{"timeRange": [start, end]}, ...],
            "runs": ["text", index, "more text", index, ...]
        },
        "locale": {"identifier": "en-US", ...}
    }
    """
    try:
        path = Path(file_path)
        if not path.exists():
            return None
        
        # Read file in binary mode
        data = path.read_bytes()
        
        # Navigate to moov/trak/udta/tsrp
        tsrp_atom = MP4Parser.find_nested_atom(data, ["moov", "trak", "udta", "tsrp"])
        
        if tsrp_atom is None:
            return None
        
        # The tsrp data starts with "tsrp" prefix before the JSON
        tsrp_data = tsrp_atom.data
        
        # Convert to string, handling potential null bytes
        try:
            data_str = tsrp_data.decode("utf-8", errors="ignore")
        except UnicodeDecodeError:
            return None
        
        # Skip "tsrp" prefix if present
        json_start = 0
        if data_str.startswith("tsrp"):
            json_start = 4
        
        # Find the JSON content (look for opening brace)
        brace_idx = data_str.find("{", json_start)
        if brace_idx == -1:
            return None
        
        json_str = data_str[brace_idx:]
        
        # Parse JSON
        return json.loads(json_str)
        
    except (IOError, OSError, json.JSONDecodeError) as e:
        return None
    except Exception:
        return None


def parse_tsrp_to_text(tsrp_data: dict) -> str:
    """Extract plain text from tsrp atom data."""
    try:
        attributed_string = tsrp_data.get("attributedString", {})
        runs = attributed_string.get("runs", [])
        
        text_parts = []
        for item in runs:
            if isinstance(item, str):
                text_parts.append(item)
        
        return "".join(text_parts)
    except Exception:
        return ""


def parse_tsrp_to_segments(tsrp_data: dict) -> list[dict]:
    """
    Extract text segments with timestamps from tsrp data.
    
    Returns list of: {"text": "...", "start": 0.0, "end": 2.5}
    """
    try:
        attributed_string = tsrp_data.get("attributedString", {})
        attribute_table = attributed_string.get("attributeTable", [])
        runs = attributed_string.get("runs", [])
        
        segments = []
        current_text = ""
        current_index = -1
        
        for item in runs:
            if isinstance(item, str):
                current_text = item
            elif isinstance(item, (int, float)):
                current_index = int(item)
                if current_text and 0 <= current_index < len(attribute_table):
                    time_range = attribute_table[current_index].get("timeRange", [0, 0])
                    segments.append({
                        "text": current_text,
                        "start": time_range[0],
                        "end": time_range[1]
                    })
                current_text = ""
        
        return segments
    except Exception:
        return []


def has_transcript(file_path: str) -> bool:
    """Check if a .m4a file contains a transcript."""
    return extract_tsrp_atom(file_path) is not None


def extract_transcript(file_path: str, include_segments: bool = False) -> Optional[dict]:
    """
    Extract transcript from a Voice Memo .m4a file.
    
    Args:
        file_path: Path to the .m4a file
        include_segments: If True, include timestamped segments
    
    Returns:
        Dict with 'text', 'locale', and optionally 'segments'
        or None if no transcript exists
    """
    tsrp_data = extract_tsrp_atom(file_path)
    
    if tsrp_data is None:
        return None
    
    text = parse_tsrp_to_text(tsrp_data)
    
    if not text:
        return None
    
    result = {
        "text": text,
        "locale": tsrp_data.get("locale", {}).get("identifier", "unknown")
    }
    
    if include_segments:
        result["segments"] = parse_tsrp_to_segments(tsrp_data)
    
    return result


# Debug/test function
def inspect_m4a(file_path: str) -> None:
    """Debug function to inspect the structure of an .m4a file."""
    path = Path(file_path)
    if not path.exists():
        print(f"File not found: {file_path}")
        return
    
    data = path.read_bytes()
    print(f"File size: {len(data)} bytes")
    print(f"\nTop-level atoms:")
    
    offset = 0
    while offset < len(data):
        atom = MP4Parser.read_atom(data, offset)
        if atom is None:
            break
        
        print(f"  {atom.type}: {atom.size} bytes")
        
        # Inspect moov children
        if atom.type == "moov":
            print(f"\n  moov children:")
            moov_offset = 0
            while moov_offset < len(atom.data):
                child = MP4Parser.read_atom(atom.data, moov_offset)
                if child is None:
                    break
                print(f"    {child.type}: {child.size} bytes")
                
                # Inspect trak children
                if child.type == "trak":
                    print(f"\n    trak children:")
                    trak_offset = 0
                    while trak_offset < len(child.data):
                        grandchild = MP4Parser.read_atom(child.data, trak_offset)
                        if grandchild is None:
                            break
                        print(f"      {grandchild.type}: {grandchild.size} bytes")
                        
                        # Look for udta
                        if grandchild.type == "udta":
                            print(f"\n      udta children:")
                            udta_offset = 0
                            while udta_offset < len(grandchild.data):
                                udta_child = MP4Parser.read_atom(grandchild.data, udta_offset)
                                if udta_child is None:
                                    break
                                print(f"        {udta_child.type}: {udta_child.size} bytes")
                                udta_offset += udta_child.size
                        
                        trak_offset += grandchild.size
                
                moov_offset += child.size
        
        offset += atom.size


if __name__ == "__main__":
    import sys
    
    if len(sys.argv) > 1:
        inspect_m4a(sys.argv[1])
        
        # Also try to extract transcript
        transcript = extract_transcript(sys.argv[1], include_segments=True)
        if transcript:
            print("\n\nTranscript found:")
            print(f"Locale: {transcript['locale']}")
            print(f"Text: {transcript['text'][:200]}...")
            if transcript.get('segments'):
                print(f"Segments: {len(transcript['segments'])}")
        else:
            print("\n\nNo transcript found")
