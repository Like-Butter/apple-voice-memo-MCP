# Voice Memos MCP - Quick Setup

## Overview

This setup uses a **secure bridge architecture** that isolates high-privilege code from your AI assistant:

1. **Bridge** (runs with Full Disk Access): exports Voice Memos to a safe location
2. **Safe MCP** (no special permissions): reads from the export only

This means **Cursor needs zero special permissions** - the bridge handles all privileged access.

## Files

```
voice-memos-mcp/
├── voice_memos_mcp_safe.py     # MCP server (no FDA needed)
├── voice_memos_mcp.py            # Full MCP (FDA needed - advanced use only)
├── bridge/
│   ├── voice_memos_bridge.py     # Bridge service (requires FDA)
│   ├── setup_service.sh          # Service installer
│   └── com.user.voicememosbridge.plist  # LaunchDaemon template
├── test_mcp.py                   # Test script
├── mcp-safe.json.example         # Example MCP config
└── README.md                     # Full documentation
```

## Setup Steps

### 1. Grant Full Disk Access (Terminal Only, NOT Cursor)

**This is the key security feature.** The bridge needs FDA to read Voice Memos, but Cursor does not.

1. Open **System Settings** → **Privacy & Security** → **Full Disk Access**
2. Click the **+** button
3. Add **Terminal.app** (or iTerm, whatever terminal you use)
4. **Do NOT add Cursor** - that's the whole point of the bridge architecture!

### 2. Run the Bridge

```bash
# Clone or navigate to the project
cd /path/to/voice-memos-mcp

# One-time export
python3 bridge/voice_memos_bridge.py

# Or run in watch mode (auto-updates when Voice Memos change)
python3 bridge/voice_memos_bridge.py --watch
```

The bridge exports all memos with transcripts to `~/.voice-memos-bridge/memos.json`.

### 3. Configure Cursor (Safe MCP)

Add to your global `~/.cursor/mcp.json`:

```json
{
  "mcpServers": {
    "voice-memos": {
      "command": "python3",
      "args": [
        "/path/to/voice-memos-mcp/voice_memos_mcp_safe.py"
      ]
    }
  }
}
```

**Note:** Replace `/path/to/voice-memos-mcp` with the actual path where you cloned this repo.

### 4. Verify Setup

```bash
cd /path/to/voice-memos-mcp
python3 test_mcp.py
```

You should see all tests pass.

### 5. Use in Cursor

Once configured, try:

- "List my recent voice memos"
- "Get the transcript from my last voice memo"
- "Search my voice memos for mentions of 'project planning'"

## Install as Background Service (Optional)

To have the bridge run continuously:

```bash
cd /path/to/voice-memos-mcp/bridge
chmod +x setup_service.sh
./setup_service.sh
```

This installs a launchd service that monitors Voice Memos and auto-exports changes.

## Troubleshooting

### "Cannot access Voice Memos database"

Grant Full Disk Access to your **terminal app** (not Cursor), then restart the terminal.

### "No exported data found"

Run the bridge first: `python3 bridge/voice_memos_bridge.py`

### "No transcript available"

- Transcripts are auto-generated on macOS Sequoia+ with Apple Silicon
- Open the memo in Voice Memos app first to trigger transcription
- Re-run the bridge after opening memos in the app

## Security Model

| Component | Full Disk Access | What It Accesses |
|-----------|------------------|------------------|
| Bridge | ✅ Yes (Terminal) | Voice Memos directory (read-only) + export dir (write) |
| Safe MCP | ❌ No | Export directory only (read-only) |
| Cursor | ❌ No | Standard user files only |

**Result:** Cursor has zero elevated privileges. Even if compromised, it cannot access your protected Voice Memos data.

## What Works

- ✅ List voice memos with metadata
- ✅ Check which memos have transcripts
- ✅ Extract transcripts from .m4a files (Apple's auto-generated transcripts)
- ✅ Get timestamped transcript segments
- ✅ Get audio file info
- ✅ Search memos by title/label

## Advanced: Direct MCP (Not Recommended)

If you want Cursor to access Voice Memos directly (requires giving Cursor FDA):

```json
{
  "mcpServers": {
    "voice-memos": {
      "command": "python3",
      "args": ["/path/to/voice-memos-mcp/voice_memos_mcp.py"]
    }
  }
}
```

**Warning:** This grants Cursor Full Disk Access, which bypasses the security benefits of the bridge architecture.
