# Voice Memos MCP (Secure Bridge Edition)

A **secure-by-design** MCP server for accessing Apple Voice Memos on macOS. Unlike other solutions that require giving Cursor full disk access, this uses a two-component architecture that isolates high-privilege code.

[![Security: Isolated](https://img.shields.io/badge/security-process%20isolated-green)]()
[![License: MIT](https://img.shields.io/badge/license-MIT-blue)]()

## Why This Exists

Other Voice Memos MCP servers require granting **Full Disk Access to Cursor** - giving your AI assistant unrestricted access to Mail, Messages, Safari history, and all your files. This is unnecessary and risky.

This solution uses a **bridge architecture**:
- Bridge runs separately with FDA (auditable, ~350 lines)
- MCP runs inside Cursor with **zero special permissions**
- Cursor literally cannot access your protected Voice Memos data

## Architecture

```
┌────────────────────────────────────────────────────────────────┐
│  YOUR MAC                                                       │
│                                                                 │
│  ┌─────────────────────┐    ┌─────────────────────────────┐   │
│  │  VOICE MEMOS        │    │  SAFE EXPORT ZONE          │   │
│  │  (FDA Protected)    │    │  ~/.voice-memos-bridge/    │   │
│  │                     │    │                            │   │
│  │  ~/Library/Group    │───▶│  memos.json                │   │
│  │  Containers/...     │    │  (transcripts + metadata)  │   │
│  │                     │    │  0600 permissions          │   │
│  └─────────────────────┘    └─────────────────────────────┘   │
│             │                                  │                │
│             │                                  │                │
│  ┌──────────▼──────────┐      ┌───────────────▼────────────┐  │
│  │  BRIDGE SERVICE     │      │  CURSOR / AI ASSISTANT     │  │
│  │  (Requires FDA)     │      │  (NO FDA Required)         │  │
│  │                     │      │                            │  │
│  │  • ~350 lines       │      │  • Reads export only       │  │
│  │  • Single purpose   │      │  • No direct DB access     │  │
│  │  • Auditable        │      │  • Sandboxed by design     │  │
│  │  • Isolated process │      │  • Cannot access protected │  │
│  │                     │      │    Voice Memos directory   │  │
│  └─────────────────────┘       │                            │  │
│                               │  MCP Server:              │  │
│                               │  voice_memos_mcp_safe.py   │  │
│                               └────────────────────────────┘  │
└────────────────────────────────────────────────────────────────┘
```

## Quick Start

### 1. Grant Full Disk Access (Terminal only, NOT Cursor)

**System Settings → Privacy & Security → Full Disk Access**
- Add **Terminal.app** (or iTerm)
- **Do NOT add Cursor** - that's the whole point!

### 2. Run the Bridge

```bash
cd voice-memos-mcp
python3 bridge/voice_memos_bridge.py
```

This exports all your Voice Memos with transcripts to `~/.voice-memos-bridge/`.

### 3. Configure Cursor

Add to `~/.cursor/mcp.json`:

```json
{
  "mcpServers": {
    "voice-memos": {
      "command": "python3",
      "args": ["/path/to/voice_memos_mcp_safe.py"]
    }
  }
}
```

### 4. Use in Cursor

- "List my recent voice memos"
- "Get the transcript from my last voice memo"
- "Search my voice memos for 'meeting notes'"

## Features

- ✅ **List memos** with metadata (date, duration, transcript availability)
- ✅ **Extract transcripts** that Apple auto-generates (on-device, no cloud)
- ✅ **Search** memos by title or transcript content
- ✅ **No re-transcription** - reads Apple's existing transcripts from .m4a files
- ✅ **Secure by design** - Cursor has zero elevated permissions
- ✅ **Works offline** - everything is local

## Files

```
voice-memos-mcp/
├── bridge/
│   ├── voice_memos_bridge.py           # High-privilege bridge service
│   ├── com.user.voicememosbridge.plist # launchd config for auto-start
│   ├── setup_service.sh                # One-command service install
│   ├── debug_transcript.py             # Transcript extraction debugger
│   └── extract_transcript_fixed.py     # Standalone extraction tool
├── voice_memos_mcp_safe.py            # MCP server (NO FDA needed)
├── voice_memos_mcp.py                  # Alternative full MCP (needs FDA)
├── demo_extract.py                     # Demo: extract from single .m4a
├── test_mcp.py                         # Test suite
├── SKILL.md                            # Cursor skill definition
├── README.md                           # This file
└── README_BRIDGE.md                    # Detailed architecture docs
```

## How Transcript Extraction Works

Apple stores transcripts in a custom MPEG-4 atom called `tsrp` inside the `.m4a` files:

```
.m4a file structure:
  moov/
    trak/
      udta/
        tsrp  ← JSON transcript data (text + timestamps)
```

The bridge:
1. Reads the binary .m4a file
2. Parses the MPEG-4 atom tree
3. Finds the `tsrp` atom at `moov/trak/udta/tsrp`
4. Extracts the JSON: `{"attributedString": {"runs": [...], "attributeTable": [...]}}`
5. Reconstructs the transcript text and timestamps
6. Exports to `~/.voice-memos-bridge/memos.json`

## Security Comparison

| Aspect | Other MCPs | This Bridge |
|--------|-----------|-------------|
| **Cursor permissions** | Full Disk Access | None |
| **Privileged code** | Entire MCP (~1000 lines, unaudited) | Bridge only (~350 lines, auditable) |
| **Process isolation** | MCP runs inside Cursor | Bridge is separate process |
| **Database access** | From MCP | Only from bridge |
| **Input validation** | Had vulnerabilities | Strict validation |
| **If MCP compromised** | Can access all protected data | Can only read export file |

## Requirements

- macOS Sonoma (14.0) or later (Sequoia recommended)
- Python 3.8+
- Voice Memos app with some recordings
- Full Disk Access for Terminal (not Cursor)

## Continuous Sync

For automatic updates when you record new memos:

```bash
# Run in watch mode (checks every 5 seconds)
python3 bridge/voice_memos_bridge.py --watch

# Or install as background service
./bridge/setup_service.sh
```

## Troubleshooting

**"Cannot access Voice Memos database"**
- Grant Full Disk Access to Terminal in System Settings
- Restart terminal after granting

**"No transcript available"**
- Open the memo in Voice Memos app first to trigger transcription
- Wait 2-3 seconds, then re-run bridge

**Bridge not finding transcripts**
- Try the debug tool: `python3 bridge/debug_transcript.py`
- Some memos may not have transcripts yet (Apple generates them on-device)

## Credits & Research

This project builds on research by:

- **[Thomas Countz](https://thomascountz.com/2025/06/08/unlocking-apple-voice-memo-transcripts)** - Discovered the `tsrp` atom structure and documented the MPEG-4 parsing approach
- **[Pedram Amini](https://gist.github.com/pedramamini/f4efacfe7080e07e18f54e13d8243dc1)** - Voice Memos to journal pipeline with Python extraction
- **Apple StackExchange community** - Identified that transcripts are embedded in .m4a files per ISO/IEC 14496-17

## License

MIT - Use at your own risk. This is an unofficial tool not affiliated with Apple.

---

**Security Notice**: This tool requires Full Disk Access for the bridge component only. Never grant Full Disk Access to Cursor or any AI assistant unless you fully trust it with all your data.
