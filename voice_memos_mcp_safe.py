#!/usr/bin/env python3
"""
Voice Memos MCP Server (Safe - No Full Disk Access Required)

This MCP server reads from the bridge export directory only.
It does NOT need Full Disk Access - only file system permissions
for reading ~/.voice-memos-bridge/

The bridge service (voice_memos_bridge.py) runs separately with FDA
and exports transcripts to the safe location.
"""

import json
import sys
from pathlib import Path
from typing import Any, Optional

# This is where the bridge exports to - no FDA needed to read this
EXPORT_DIR = Path.home() / ".voice-memos-bridge"
EXPORT_DB = EXPORT_DIR / "memos.json"


def load_exported_data() -> Optional[dict]:
    """Load the exported memo data from the bridge."""
    if not EXPORT_DB.exists():
        return None
    
    try:
        with open(EXPORT_DB) as f:
            return json.load(f)
    except (json.JSONDecodeError, IOError):
        return None


def list_memos(limit: int = 50, offset: int = 0, search: Optional[str] = None) -> dict:
    """List voice memos from the exported data."""
    data = load_exported_data()
    
    if data is None:
        return {
            "memos": [],
            "total": 0,
            "error": (
                "No exported data found. Run the bridge service first:\n"
                "  python3 bridge/voice_memos_bridge.py\n\n"
                "Or ensure the bridge is running in watch mode."
            )
        }
    
    memos = data.get("memos", [])
    
    # Apply search filter
    if search:
        search_lower = search.lower()
        memos = [
            m for m in memos
            if search_lower in (m.get("title") or "").lower()
            or search_lower in (m.get("customLabel") or "").lower()
        ]
    
    total = len(memos)
    
    # Apply pagination
    paginated = memos[offset:offset + limit]
    
    # Strip transcript content from list view (just keep has_transcript flag)
    for memo in paginated:
        transcript = memo.get("transcript", {})
        memo["hasTranscript"] = transcript.get("has_transcript", False)
        # Remove full transcript text from list view to reduce payload size
        if "transcript" in memo:
            del memo["transcript"]
    
    return {"memos": paginated, "total": total}


def get_memo(memo_id: int) -> Optional[dict]:
    """Get details for a specific memo."""
    data = load_exported_data()
    if not data:
        return None
    
    for memo in data.get("memos", []):
        if memo["id"] == memo_id:
            return memo
    
    return None


def get_transcript(memo_id: int, format_type: str = "text") -> Optional[dict]:
    """Get transcript for a specific memo."""
    memo = get_memo(memo_id)
    if not memo:
        return None
    
    transcript = memo.get("transcript")
    if not transcript or not transcript.get("has_transcript"):
        return None
    
    if format_type == "text":
        return {
            "text": transcript.get("text", ""),
            "locale": transcript.get("locale", "unknown")
        }
    elif format_type in ("json", "timestamped"):
        return {
            "text": transcript.get("text", ""),
            "locale": transcript.get("locale", "unknown"),
            "segments": transcript.get("segments", [])
        }
    
    return None


def get_audio_info(memo_id: int) -> Optional[dict]:
    """Get audio file info. Returns path info only - audio stays in protected location."""
    memo = get_memo(memo_id)
    if not memo:
        return None
    
    # Note: We can't access the actual audio file path from here
    # The audio file is in the protected Voice Memos directory
    # This returns metadata only - use the bridge's exported path reference
    return {
        "id": memo_id,
        "title": memo.get("title"),
        "path": memo.get("path"),  # This is the relative path from Voice Memos DB
        "duration": memo.get("duration"),
        "note": "Audio files remain in the protected Voice Memos directory. "
                "Use the full MCP server (with FDA) if you need direct audio access."
    }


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
                "name": "voice-memos-mcp-safe",
                "version": "1.0.0",
                "description": "Reads from bridge export - no Full Disk Access required"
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
                    "description": "List voice memos from exported data (reads from safe bridge export)",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "limit": {
                                "type": "integer",
                                "minimum": 1,
                                "maximum": 100,
                                "default": 50
                            },
                            "offset": {
                                "type": "integer",
                                "minimum": 0,
                                "default": 0
                            },
                            "search": {
                                "type": "string",
                                "description": "Search term to filter by title/label"
                            }
                        }
                    }
                },
                {
                    "name": "get_voice_memo",
                    "description": "Get detailed metadata for a specific voice memo",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "id": {
                                "type": "integer",
                                "description": "Memo ID"
                            }
                        },
                        "required": ["id"]
                    }
                },
                {
                    "name": "get_transcript",
                    "description": "Get transcript from a voice memo (exported by bridge)",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "id": {
                                "type": "integer",
                                "description": "Memo ID"
                            },
                            "format": {
                                "type": "string",
                                "enum": ["text", "json", "timestamped"],
                                "default": "text",
                                "description": "Output format"
                            }
                        },
                        "required": ["id"]
                    }
                },
                {
                    "name": "get_audio_info",
                    "description": "Get audio file metadata (note: audio remains in protected location)",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "id": {
                                "type": "integer",
                                "description": "Memo ID"
                            }
                        },
                        "required": ["id"]
                    }
                },
                {
                    "name": "check_bridge_status",
                    "description": "Check the bridge service status and last export time",
                    "inputSchema": {
                        "type": "object",
                        "properties": {}
                    }
                }
            ]
        }
    }


def handle_check_bridge_status(request_id: Any) -> dict:
    """Check if bridge data exists and when it was last updated."""
    data = load_exported_data()
    
    if not data:
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "result": {
                "content": [{
                    "type": "text",
                    "text": json.dumps({
                        "status": "not_found",
                        "message": "No bridge export found. Run: python3 bridge/voice_memos_bridge.py",
                        "export_path": str(EXPORT_DB)
                    }, indent=2)
                }]
            }
        }
    
    exported_at = data.get("exported_at", "unknown")
    count = data.get("count", 0)
    source_db = data.get("source_db", "unknown")
    
    # Check if export file exists and get its mtime
    try:
        mtime = EXPORT_DB.stat().st_mtime
        from datetime import datetime
        last_updated = datetime.fromtimestamp(mtime).isoformat()
    except OSError:
        last_updated = "unknown"
    
    return {
        "jsonrpc": "2.0",
        "id": request_id,
        "result": {
            "content": [{
                "type": "text",
                "text": json.dumps({
                    "status": "ok",
                    "exported_at": exported_at,
                    "last_updated": last_updated,
                    "memo_count": count,
                    "source_db": source_db,
                    "export_path": str(EXPORT_DB)
                }, indent=2)
            }]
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
        
        elif tool_name == "get_audio_info":
            memo_id = int(args.get("id"))
            info = get_audio_info(memo_id)
            
            if not info:
                return {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": -32000, "message": f"Memo {memo_id} not found"}
                }
            
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "result": {
                    "content": [{"type": "text", "text": json.dumps(info, indent=2)}]
                }
            }
        
        elif tool_name == "check_bridge_status":
            return handle_check_bridge_status(request_id)
        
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


def handle_request(request: dict) -> Optional[dict]:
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
