# Voice Memos MCP - Bridge Architecture

A secure two-component architecture that isolates high-privilege code from your AI assistant.

## Architecture Overview

```
┌─────────────────────────────────────────────────────────────────┐
│  YOUR MAC                                                       │
│                                                                 │
│  ┌─────────────────────┐     ┌──────────────────────────────┐   │
│  │  VOICE MEMOS        │     │  SAFE EXPORT ZONE           │   │
│  │  (Protected)       │     │  ~/.voice-memos-bridge/     │   │
│  │                     │     │                             │   │
│  │  ~/Library/Group    │     │  memos.json ──────┐         │   │
│  │  Containers/...     │     │  (transcripts)    │         │   │
│  │                     │     │                   │         │   │
│  │  CloudRecordings.db │     │  0600 permissions │         │   │
│  │  *.m4a files        │     │  (user only)     │         │   │
│  │                     │     │                   │         │   │
│  └──────────┬──────────┘     └───────────────────┼─────────┘   │
│             │                                      │            │
│  ┌──────────▼──────────┐                        │            │
│  │  BRIDGE SERVICE       │     ┌──────────────────▼─────────┐  │
│  │  (Requires FDA)       │     │  CURSOR / AI ASSISTANT      │  │
│  │                       │     │  (No FDA Required)          │  │
│  │  • Reads Voice Memos  │     │                             │  │
│  │  • Extracts transcripts│    │  • Reads from export only   │  │
│  │  • Writes to safe zone│    │  • No direct DB access      │  │
│  │  • Runs as separate   │     │  • Sandboxed by design      │  │
│  │    process            │     │                             │  │
│  │                       │     │  MCP Server:                │  │
│  │  Process isolation    │     │  voice_memos_mcp_safe.py    │  │
│  │  + audit logging      │     │                             │  │
│  └───────────────────────┘     └─────────────────────────────┘  │
│                                                                 │
└─────────────────────────────────────────────────────────────────┘
```

## Security Model

### The Problem with Direct Access

When you give **Cursor** Full Disk Access:
- Cursor can read your Mail, Messages, browsing history
- Any MCP server running inside Cursor gets FDA automatically
- A malicious or buggy MCP could access more than Voice Memos
- No audit trail of what was accessed

### The Bridge Solution

**Component 1: Bridge Service** (`bridge/voice_memos_bridge.py`)
- ✅ Has Full Disk Access (runs as separate process)
- ✅ Only accesses Voice Memos directory
- ✅ Exports transcripts to safe location
- ✅ Runs continuously or on-demand
- ✅ Can be audited, logged, and monitored

**Component 2: MCP Server** (`voice_memos_mcp_safe.py`)
- ❌ Does NOT have Full Disk Access
- ✅ Reads only from `~/.voice-memos-bridge/` (user's home directory)
- ✅ Cannot access Voice Memos database directly
- ✅ Runs inside Cursor with no special privileges

**Result**: Cursor has zero elevated privileges. The bridge is the only high-privilege component, and it's isolated, auditable, and does one thing only.

## Files

```
Local Voice MCP/
├── bridge/
│   ├── voice_memos_bridge.py           # Bridge service (requires FDA)
│   ├── com.user.voicememosbridge.plist # launchd configuration
│   └── setup_service.sh                # Service installation script
├── voice_memos_mcp_safe.py            # Safe MCP (no FDA needed)
├── voice_memos_mcp.py                  # Full MCP (needs FDA - optional)
└── README_BRIDGE.md                     # This file
```

## Quick Start

### Step 1: Grant Full Disk Access (Bridge Only)

The bridge needs FDA to read Voice Memos. You have two options:

**Option A: Grant to Terminal Only (Recommended)**

1. Open **System Settings** → **Privacy & Security** → **Full Disk Access**
2. Click **+**, add **Terminal.app** (or iTerm)
3. Run the bridge from terminal

**Option B: Grant to Python**
1. Same as above, but add `/usr/bin/python3`
2. This allows any Python script to have FDA (less secure)

**Do NOT grant FDA to Cursor.app** - that's what we're avoiding!

### Step 2: Run the Bridge

**One-shot export** (run manually when needed):
```bash
cd /path/to/voice-memos-mcp
python3 bridge/voice_memos_bridge.py
```

**Continuous watch mode** (auto-updates when Voice Memos change):
```bash
python3 bridge/voice_memos_bridge.py --watch
```

**Install as background service** (always running):
```bash
cd bridge
chmod +x setup_service.sh
./setup_service.sh
```

### Step 3: Configure Cursor (Safe MCP)

Add to `~/.cursor/mcp.json`:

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

**Important**: Use `voice_memos_mcp_safe.py`, NOT the full version.

### Step 4: Test

In Cursor, try:
- "Check bridge status" (verifies the export exists)
- "List my voice memos"
- "Get the transcript from my most recent memo"

## How It Works

### Transcript Extraction

Apple stores transcripts in a custom MPEG-4 atom called `tsrp` inside `.m4a` files:

```
.m4a file structure:
  moov/
    trak/
      udta/
        tsrp  ← JSON transcript data
```

The bridge:
1. Reads the `.m4a` file as binary
2. Navigates to `moov/trak/udta/tsrp`
3. Parses the JSON transcript
4. Exports to `~/.voice-memos-bridge/memos.json`

### Export Format

```json
{
  "exported_at": "2026-05-12T14:30:00",
  "source_db": "/Users/.../CloudRecordings.db",
  "count": 42,
  "memos": [
    {
      "id": 123,
      "title": "Meeting notes",
      "date": "2026-05-11T09:00:00",
      "duration": 120.5,
      "transcript": {
        "text": "Let's discuss the project timeline...",
        "locale": "en-US",
        "segments": [
          {"text": "Let's discuss", "start": 0.0, "end": 2.5}
        ],
        "has_transcript": true
      },
      "exported_at": "2026-05-12T14:30:00"
    }
  ]
}
```

### Permission Model

| Component | Full Disk Access | File Access |
|-----------|------------------|-------------|
| Bridge | ✅ Yes (terminal/python) | Voice Memos directory (read-only) + export directory (write) |
| Safe MCP | ❌ No | Export directory only (read-only) |
| Cursor IDE | ❌ No | Standard user files only |

## Advanced Usage

### Manual Bridge Control

```bash
# One export
python3 bridge/voice_memos_bridge.py

# Watch mode with custom interval
python3 bridge/voice_memos_bridge.py --watch --interval 10

# Custom export location
python3 bridge/voice_memos_bridge.py --export-dir ~/Documents/voice-memos

# Background the watch process
nohup python3 bridge/voice_memos_bridge.py --watch > bridge.log 2>&1 &
```

### Service Management

```bash
# Check if service is running
launchctl list | grep voicememosbridge

# Stop service
launchctl unload ~/Library/LaunchAgents/com.user.voicememosbridge.plist

# Start service
launchctl load ~/Library/LaunchAgents/com.user.voicememosbridge.plist

# View logs
tail -f ~/.voice-memos-bridge/bridge.log
tail -f ~/.voice-memos-bridge/bridge.error.log
```

### Security Hardening

1. **Restrict export directory permissions**:
   ```bash
   chmod 700 ~/.voice-memos-bridge
   chmod 600 ~/.voice-memos-bridge/memos.json
   ```

2. **Monitor bridge access** (audit log):
   ```bash
   # Add to bridge startup to log all access
   export BRIDGE_AUDIT_LOG=~/.voice-memos-bridge/access.log
   ```

3. **Use a dedicated user for bridge** (paranoid mode):
   - Create a separate macOS user
   - Grant FDA to that user only
   - Run bridge as that user
   - Share export directory via group permissions

## Troubleshooting

### Bridge says "Cannot access Voice Memos database"

Full Disk Access isn't granted. Check:
1. System Settings → Privacy & Security → Full Disk Access
2. Your terminal app (or python3) should be in the list
3. Restart the terminal after granting

### MCP says "No exported data found"

1. Run the bridge first: `python3 bridge/voice_memos_bridge.py`
2. Check if export file exists: `ls -la ~/.voice-memos-bridge/memos.json`
3. Verify permissions: the file should be readable by you

### Transcripts not showing

1. Transcripts are auto-generated on macOS Sequoia+ with Apple Silicon
2. Open the memo in Voice Memos app first to trigger transcription
3. Re-run the bridge after recording new memos

### Service won't start

1. Check the plist is loaded: `launchctl list | grep voicememosbridge`
2. Check error logs: `cat ~/.voice-memos-bridge/bridge.error.log`
3. Verify Python path in plist matches your system
4. Try running manually first to see errors: `python3 bridge/voice_memos_bridge.py --watch`

## Comparison: Bridge vs Direct

| Feature | Bridge Architecture | Direct Access (original) |
|---------|--------------------|--------------------------|
| Cursor needs FDA | ❌ No | ✅ Yes |
| Audit trail | ✅ Export logs | ❌ None |
| Process isolation | ✅ Bridge separate | ❌ Same process |
| Code size with privileges | ~350 lines (bridge only) | ~520 lines (everything) |
| Can work offline | ✅ Yes | ✅ Yes |
| Latency | 5-second poll | Real-time |
| Complexity | Higher (2 components) | Lower (1 component) |

## Security Audit

You can audit every line of high-privilege code:

```bash
# Bridge service (the only code with FDA)
wc -l bridge/voice_memos_bridge.py
# Output: ~350 lines

# What it does:
grep -n "read_file\|write_file\|sqlite\|subprocess" bridge/voice_memos_bridge.py

# It only reads from:
#   - ~/Library/Group Containers/group.com.apple.VoiceMemos.shared/
# And only writes to:
#   - ~/.voice-memos-bridge/
```

The safe MCP has zero elevated privileges and literally cannot access protected directories even if compromised.

## License

MIT - Use at your own risk. This is an unofficial tool not affiliated with Apple.
