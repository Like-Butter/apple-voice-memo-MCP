#!/usr/bin/env python3
"""
Voice Memos MCP Server
A secure, minimal MCP server for accessing Apple Voice Memos on macOS.

This server extracts transcripts that Apple automatically generates
and stores inside .m4a files using a custom 'tsrp' MPEG-4 atom.
"""

import json
import sqlite3
import struct
import sys
from pathlib import Path
from typing import Any

# Voice Memos storage locations (varies by macOS version)
VOICE_MEMOS_PATHS = [
    # macOS Sonoma/Sequoia (current)
    "Library/Group Containers/group.com.apple.VoiceMemos.shared/Recordings",
    # Older macOS versions
    "Library/Application Support/com.apple.voicememos/Recordings",
    # Container-based location
    "Library/Containers/com.apple.VoiceMemos/Data/Library/Application Support/Recordings",
]

DB_FILENAME = "CloudRecordings.db"


def get_voice_memos_dir() -> Path | None:
    """Find the Voice Memos directory."""
    home = Path.home()
    for relative in VOICE_MEMOS_PATHS:
        path = home / relative
        if path.exists():
            return path
    return None


def get_database_path() -> Path | None:
    """Get the path to the Voice Memos SQLite database."""
    recordings_dir = get_voice_memos_dir()
    if not recordings_dir:
        return None
    db_path = recordings_dir / DB_FILENAME
    return db_path if db_path.exists() else None


def get_audio_path(filename: str) -> Path | None:
    """
    Get the full path to an audio file.
    Validates that the filename doesn't contain path traversal attempts.
    """
    recordings_dir = get_voice_memos_dir()
    if not recordings_dir:
        return None
    
    # Security: Validate filename doesn't contain path separators or parent dir refs
    if "/" in filename or "\\" in filename or ".." in filename:
        return None
    
    audio_path = recordings_dir / filename
    
    # Security: Ensure the resolved path is within the Voice Memos directory
    try:
        audio_path.resolve().relative_to(recordings_dir.resolve())
    except ValueError:
        return None
    
    return audio_path if audio_path.exists() else None


# ===================== MP4 Parser for Transcript Extraction =====================


def read_atom(buffer: bytes, offset: int) -> dict | None:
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


def find_atom(buffer: bytes, atom_type: str, offset: int = 0) -> dict | None:
    """Find an atom of a specific type in the buffer."""
    current = offset
    while current < len(buffer):
        atom = read_atom(buffer, current)
        if not atom:
            break
        if atom["type"] == atom_type:
            return atom
        current += atom["size"]
    return None


def find_nested_atom(buffer: bytes, path: list[str]) -> dict | None:
    """Navigate nested atoms (e.g., ['moov', 'trak', 'udta', 'tsrp'])."""
    current = buffer
    for atom_type in path:
        atom = find_atom(current, atom_type)
        if not atom:
            return None
        current = atom["data"]
    return {"type": path[-1], "data": current}


def extract_tsrp_atom(file_path: Path) -> dict | None:
    """
    Extract the 'tsrp' atom from an .m4a file.
    This atom contains the transcript JSON that Apple stores.
    """
    try:
        buffer = file_path.read_bytes()
        
        # Navigate to moov/trak/udta/tsrp
        tsrp = find_nested_atom(buffer, ["moov", "trak", "udta", "tsrp"])
        if not tsrp:
            return None
        
        data_str = tsrp["data"].decode("utf-8", errors="ignore")
        
        # Skip "tsrp" prefix if present, find JSON start
        json_start = 0
        if data_str.startswith("tsrp"):
            json_start = 4
        
        brace_idx = data_str.find("{", json_start)
        if brace_idx == -1:
            return None
        
        return json.loads(data_str[brace_idx:])
    except (OSError, json.JSONDecodeError, UnicodeDecodeError):
        return None


def parse_tsrp_to_text(tsrp_data: dict) -> str:
    """Extract plain text from tsrp JSON structure."""
    attributed_string = tsrp_data.get("attributedString", {})
    runs = attributed_string.get("runs", [])
    
    text_parts = []
    for item in runs:
        if isinstance(item, str):
            text_parts.append(item)
    
    return "".join(text_parts)


def parse_tsrp_to_segments(tsrp_data: dict) -> list[dict]:
    """Extract timestamped segments from tsrp JSON structure."""
    attributed_string = tsrp_data.get("attributedString", {})
    attribute_table = attributed_string.get("attributeTable", [])
    runs = attributed_string.get("runs", [])
    
    segments = []
    current_text = ""
    current_index = -1
    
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
    
    return segments


def has_transcript(file_path: Path) -> bool:
    """Check if an audio file has an embedded transcript."""
    return extract_tsrp_atom(file_path) is not None


# ===================== Database Operations =====================


def coredata_to_iso(timestamp: float) -> str:
    """Convert Core Data timestamp to ISO 8601 string."""
    from datetime import datetime, timezone
    # Core Data timestamps are seconds since Jan 1, 2001
    cocoa_epoch = datetime(2001, 1, 1, tzinfo=timezone.utc)
    dt = cocoa_epoch.timestamp() + timestamp
    return datetime.fromtimestamp(dt, tz=timezone.utc).isoformat()


def list_memos(limit: int = 50, offset: int = 0, search: str | None = None) -> dict:
    """List voice memos from the database."""
    db_path = get_database_path()
    if not db_path:
        return {"memos": [], "total": 0, "error": "Voice Memos database not found"}
    
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        cursor = conn.cursor()
        
        # Build query
        where_clause = ""
        params = []
        
        if search:
            where_clause = "WHERE ZCUSTOMLABEL LIKE ? OR ZENCRYPTEDTITLE LIKE ?"
            params.extend([f"%{search}%", f"%{search}%"])
        
        # Get total count
        count_stmt = f"SELECT COUNT(*) FROM ZCLOUDRECORDING {where_clause}"
        cursor.execute(count_stmt, params)
        total = cursor.fetchone()[0]
        
        # Get paginated results
        query = f"""
            SELECT Z_PK, ZPATH, ZCUSTOMLABEL, ZENCRYPTEDTITLE, ZDATE, ZDURATION
            FROM ZCLOUDRECORDING
            {where_clause}
            ORDER BY ZDATE DESC
            LIMIT ? OFFSET ?
        """
        cursor.execute(query, params + [limit, offset])
        
        memos = []
        for row in cursor.fetchall():
            memo_id, path, custom_label, encrypted_title, date, duration = row
            
            audio_path = get_audio_path(path)
            has_trans = audio_path and has_transcript(audio_path) if audio_path else False
            
            memos.append({
                "id": memo_id,
                "title": custom_label or encrypted_title or path,
                "customLabel": custom_label,
                "date": coredata_to_iso(date) if date else None,
                "duration": duration,
                "path": path,
                "hasTranscript": has_trans
            })
        
        conn.close()
        return {"memos": memos, "total": total}
    
    except sqlite3.Error as e:
        error_msg = str(e)
        if "unable to open database file" in error_msg:
            return {
                "memos": [],
                "total": 0,
                "error": (
                    "Cannot access Voice Memos database. "
                    "Grant Full Disk Access to your terminal app in: "
                    "System Settings > Privacy & Security > Full Disk Access"
                )
            }
        return {"memos": [], "total": 0, "error": f"Database error: {e}"}


def get_memo(memo_id: int) -> dict | None:
    """Get details for a specific voice memo."""
    db_path = get_database_path()
    if not db_path:
        return None
    
    try:
        conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
        cursor = conn.cursor()
        
        cursor.execute("""
            SELECT Z_PK, ZPATH, ZCUSTOMLABEL, ZENCRYPTEDTITLE, ZDATE, ZDURATION
            FROM ZCLOUDRECORDING
            WHERE Z_PK = ?
        """, (memo_id,))
        
        row = cursor.fetchone()
        conn.close()
        
        if not row:
            return None
        
        memo_id, path, custom_label, encrypted_title, date, duration = row
        audio_path = get_audio_path(path)
        has_trans = audio_path and has_transcript(audio_path) if audio_path else False
        
        return {
            "id": memo_id,
            "title": custom_label or encrypted_title or path,
            "customLabel": custom_label,
            "date": coredata_to_iso(date) if date else None,
            "duration": duration,
            "path": path,
            "fullPath": str(audio_path) if audio_path else None,
            "hasTranscript": has_trans
        }
    
    except sqlite3.Error:
        return None


def get_transcript(memo_id: int, format: str = "text") -> dict | None:
    """Extract transcript from a voice memo."""
    memo = get_memo(memo_id)
    if not memo:
        return None
    
    audio_path = get_audio_path(memo["path"])
    if not audio_path:
        return None
    
    tsrp_data = extract_tsrp_atom(audio_path)
    if not tsrp_data:
        return None
    
    text = parse_tsrp_to_text(tsrp_data)
    locale = tsrp_data.get("locale", {}).get("identifier", "unknown")
    
    result = {"text": text, "locale": locale}
    
    if format in ("json", "timestamped"):
        result["segments"] = parse_tsrp_to_segments(tsrp_data)
    
    return result


def get_audio(memo_id: int, format_type: str = "path") -> dict | None:
    """Get audio file info for a memo."""
    memo = get_memo(memo_id)
    if not memo:
        return None
    
    audio_path = get_audio_path(memo["path"])
    if not audio_path:
        return None
    
    result = {
        "path": str(audio_path),
        "mimeType": "audio/mp4"
    }
    
    if format_type == "base64":
        import base64
        try:
            audio_data = audio_path.read_bytes()
            result["base64"] = base64.b64encode(audio_data).decode("utf-8")
        except OSError:
            return None
    
    return result


# ===================== MCP Protocol Implementation =====================


def handle_initialize(request_id: Any) -> dict:
    """Handle MCP initialize request."""
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "result": {
            "protocolVersion": "2024-11-05",
            "capabilities": {"tools": {}},
            "serverInfo": {
                "name": "voice-memos-mcp",
                "version": "1.0.0"
            }
        }
    }


def handle_tools_list(request_id: Any) -> dict:
    """Handle MCP tools/list request."""
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "result": {
            "tools": [
                {
                    "name": "list_voice_memos",
                    "description": "List recent voice memos with metadata and transcript availability",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "limit": {"type": "integer", "minimum": 1, "maximum": 100, "default": 50},
                            "offset": {"type": "integer", "minimum": 0, "default": 0},
                            "search": {"type": "string", "description": "Search term to filter by title"}
                        }
                    }
                },
                {
                    "name": "get_voice_memo",
                    "description": "Get detailed metadata for a specific voice memo",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "integer", "description": "Memo ID"}
                        },
                        "required": ["id"]
                    }
                },
                {
                    "name": "get_transcript",
                    "description": "Extract transcript from a voice memo (reads Apple's generated transcript from the .m4a file)",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "integer", "description": "Memo ID"},
                            "format": {
                                "type": "string",
                                "enum": ["text", "json", "timestamped"],
                                "default": "text",
                                "description": "Output format: text (plain text), json (with segments), or timestamped (text with timestamps)"
                            }
                        },
                        "required": ["id"]
                    }
                },
                {
                    "name": "get_audio",
                    "description": "Get the audio file for a voice memo",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "id": {"type": "integer", "description": "Memo ID"},
                            "format": {
                                "type": "string",
                                "enum": ["path", "base64"],
                                "default": "path",
                                "description": "Return file path or base64-encoded audio data"
                            }
                        },
                        "required": ["id"]
                    }
                }
            ]
        }
    }


def handle_tools_call(request_id: Any, params: dict) -> dict:
    """Handle MCP tools/call request."""
    tool_name = params.get("name")
    args = params.get("arguments", {})
    
    try:
        if tool_name == "list_voice_memos":
            limit = min(int(args.get("limit", 50)), 100)
            offset = max(int(args.get("offset", 0)), 0)
            search = args.get("search")
            
            result = list_memos(limit=limit, offset=offset, search=search)
            
            if "error" in result:
                return {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": -32000, "message": result["error"]}
                }
            
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(result, indent=2)}]
                }
            }
        
        elif tool_name == "get_voice_memo":
            memo_id = int(args.get("id"))
            memo = get_memo(memo_id)
            
            if not memo:
                return {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": -32000, "message": f"Memo {memo_id} not found"}
                }
            
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(memo, indent=2)}]
                }
            }
        
        elif tool_name == "get_transcript":
            memo_id = int(args.get("id"))
            format_type = args.get("format", "text")
            
            # Security: Validate format
            if format_type not in ("text", "json", "timestamped"):
                return {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": -32602, "message": f"Invalid format: {format_type}"}
                }
            
            transcript = get_transcript(memo_id, format_type)
            
            if not transcript:
                return {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": -32000, "message": f"No transcript available for memo {memo_id}"}
                }
            
            if format_type == "text":
                text_output = f"[{transcript['locale']}]\n\n{transcript['text']}"
            else:
                text_output = json.dumps(transcript, indent=2)
            
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "content": [{"type": "text", "text": text_output}]
                }
            }
        
        elif tool_name == "get_audio":
            memo_id = int(args.get("id"))
            format_type = args.get("format", "path")
            
            # Security: Validate format
            if format_type not in ("path", "base64"):
                return {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": -32602, "message": f"Invalid format: {format_type}"}
                }
            
            audio = get_audio(memo_id, format_type)
            
            if not audio:
                return {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": -32000, "message": f"Audio not found for memo {memo_id}"}
                }
            
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(audio, indent=2)}]
                }
            }
        
        else:
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": -32601, "message": f"Unknown tool: {tool_name}"}
            }
    
    except ValueError as e:
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": -32602, "message": f"Invalid parameter: {e}"}
        }
    except Exception as e:
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": -32603, "message": f"Internal error: {e}"}
        }


def handle_request(request: dict) -> dict | None:
    """Route MCP requests to appropriate handlers."""
    method = request.get("method")
    request_id = request.get("id")
    
    if method == "initialize":
        return handle_initialize(request_id)
    
    elif method == "tools/list":
        return handle_tools_list(request_id)
    
    elif method == "tools/call":
        return handle_tools_call(request_id, request.get("params", {}))
    
    elif method == "notifications/initialized":
        # No response needed for notifications
        return None
    
    else:
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"}
        }


def main():
    """Main entry point - MCP stdio server."""
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        
        try:
            request = json.loads(line)
            response = handle_request(request)
            if response:
                print(json.dumps(response), flush=True)
        except json.JSONDecodeError as e:
            print(json.dumps({
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": f"Parse error: {e}"}
            }), flush=True)
        except Exception as e:
            print(json.dumps({
                "jsonrpc": "2.0",
                "id": request.get("id") if isinstance(request, dict) else None,
                "error": {"code": -32603, "message": f"Internal error: {e}"}
            }), flush=True)


if __name__ == "__main__":
    main()
