---
name: voice-memos
description: Access Apple Voice Memos transcripts and metadata exported by the Voice Memos Bridge. Use when user asks about voice memos, recordings, audio notes, or wants to retrieve transcripts from Apple Voice Memos on macOS.
---

# Voice Memos Skill

Access transcripts and metadata from Apple Voice Memos via the bridge export.

## Quick Start

```json
// MCP config (~/.cursor/mcp.json)
{
  "mcpServers": {
    "voice-memos": {
      "command": "python3",
      "args": ["/path/to/voice_memos_mcp_safe.py"]
    }
  }
}
```

**Prerequisites:**
1. Voice Memos Bridge running (exports transcripts to `~/.voice-memos-bridge/`)
2. Bridge requires Full Disk Access (Terminal.app), Cursor needs none

## Workflows

### List Voice Memos

```
User: "Show my recent voice memos"
→ list_voice_memos(limit: 10)
→ Display: title, date, duration, transcript availability
```

### Get Transcript

```
User: "Get transcript from my last voice memo"
→ list_voice_memos(limit: 1) → get id
→ get_transcript(id, format: "text")
→ Display full transcript with locale
```

### Search by Content

```
User: "Find voice memos about [topic]"
→ list_voice_memos(limit: 50)
→ get_transcript for each with hasTranscript
→ Filter by keyword match in transcript text
```

### Check Bridge Status

If user reports "no data found":
```
→ check_bridge_status()
→ If not running: instruct user to start bridge
→ If stale: suggest re-running bridge export
```

## Available Tools

| Tool | Purpose |
|------|---------|
| `list_voice_memos` | List memos with metadata |
| `get_voice_memo` | Get specific memo details |
| `get_transcript` | Extract transcript (text/json/timestamped) |
| `get_audio_info` | Get audio file metadata |
| `check_bridge_status` | Verify bridge is exporting data |

## Error Handling

**"No exported data found"**
- Bridge isn't running or hasn't exported
- Solution: `python3 bridge/voice_memos_bridge.py`

**"No transcript available"**
- Memo exists but no transcript extracted
- Solution: Open memo in Voice Memos app to trigger transcription, then re-export

## Architecture

| Component | Permissions | Role |
|-----------|-------------|------|
| Bridge | Full Disk Access | Reads Voice Memos, extracts transcripts, exports to safe dir |
| MCP | None | Reads from `~/.voice-memos-bridge/` only |
| Cursor | None | No special access required |

Security: Cursor isolated from protected directories; bridge handles privileged access.

## See Also

- [README_BRIDGE.md](README_BRIDGE.md) - Full setup and architecture guide
- [voice_memos_mcp_safe.py](voice_memos_mcp_safe.py) - MCP server source
- [bridge/voice_memos_bridge.py](bridge/voice_memos_bridge.py) - Bridge service source
