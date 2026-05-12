# Security Policy

## Overview

Voice Memos MCP is designed with a **secure-by-default** architecture that isolates high-privilege operations from your AI assistant.

## Security Model

### Threat Model

**Assumptions:**
- The user wants to access Voice Memos data via an AI assistant (Cursor)
- The AI assistant should have minimal permissions
- Full Disk Access (FDA) is a powerful permission that should be carefully controlled

**Security Goals:**
1. Cursor (the AI assistant) should NOT have Full Disk Access
2. Only the bridge component (auditable, ~350 lines) should have FDA
3. If the MCP server is compromised, damage is limited to the export directory only

### Architecture

```
┌─────────────────────────────────────────────────────────────┐
│  BRIDGE (FDA Required)                                      │
│  • ~350 lines of auditable Python code                      │
│  • Reads only from Voice Memos directory                    │
│  • Writes only to ~/.voice-memos-bridge/                    │
│  • No network calls                                         │
│  • No subprocess execution beyond Python stdlib             │
└─────────────────────┬───────────────────────────────────────┘
                      │
                      ▼
┌─────────────────────────────────────────────────────────────┐
│  SAFE EXPORT ZONE                                           │
│  ~/.voice-memos-bridge/                                     │
│  • 0600 permissions (user read/write only)                  │
│  • Contains transcripts and metadata                        │
└─────────────────────┬───────────────────────────────────────┘
                      │
                      ▼
┌─────────────────────────────────────────────────────────────┐
│  MCP SERVER (No FDA Required)                               │
│  • ~380 lines, no elevated permissions                      │
│  • Reads only from export zone                              │
│  • Cannot access Voice Memos database directly              │
│  • Runs inside Cursor with standard user permissions        │
└─────────────────────────────────────────────────────────────┘
```

## Permissions Required

| Component | Full Disk Access | File Access |
|-----------|------------------|-------------|
| Bridge | ✅ Yes (Terminal) | Read: Voice Memos directory<br>Write: Export directory |
| Safe MCP | ❌ No | Read: Export directory only |
| Cursor IDE | ❌ No | Standard user files |

## Data Handling

### What the Bridge Accesses

- **Voice Memos SQLite database** (`CloudRecordings.db`) - metadata only
- **Voice Memos audio files** (`.m4a`) - to extract transcripts from embedded `tsrp` atoms
- **Export directory** (`~/.voice-memos-bridge/`) - writes `memos.json`

### What the Bridge Does NOT Access

- Mail, Messages, or other protected application data
- System files outside the Voice Memos directory
- Network (no cloud transmission)

### Exported Data

The export file (`~/.voice-memos-bridge/memos.json`) contains:
- Voice memo metadata (title, date, duration)
- Transcript text
- File references (not actual audio data)

**Permissions:** File is created with `0600` (user read/write only).

## Reporting Security Issues

If you discover a security vulnerability, please:

1. **Do not** open a public issue
2. Email security concerns to: [TBD - maintainer email]
3. Include:
   - Description of the vulnerability
   - Steps to reproduce
   - Potential impact
   - Suggested fix (if any)

## Security Checklist for Admins

When deploying this tool:

- [ ] Grant Full Disk Access only to the terminal application running the bridge
- [ ] Do NOT grant Full Disk Access to Cursor
- [ ] Verify the export directory has `0600` permissions
- [ ] Review the bridge code (`bridge/voice_memos_bridge.py`) - it's ~350 lines
- [ ] Consider running the bridge as a separate user for additional isolation
- [ ] Monitor the bridge logs for unexpected access patterns

## Known Limitations

1. **Transcript availability**: Transcripts are only available for memos that Apple has processed (macOS Sequoia+, Apple Silicon)
2. **iCloud sync**: Memos not yet synced to the local Mac won't have transcripts available
3. **Bridge logs**: Log files may contain voice memo titles (not transcript content) - stored at `~/.voice-memos-bridge/bridge.log`

## Dependencies

This project uses **Python standard library only** - no external pip dependencies. This reduces the supply chain attack surface.

## Audit Trail

The bridge writes to:
- `~/.voice-memos-bridge/bridge.log` (stdout)
- `~/.voice-memos-bridge/bridge.error.log` (stderr)

These logs include:
- Export timestamps
- Number of memos processed
- Any errors encountered

They do NOT include:
- Full transcript text
- Full file paths (beyond the Voice Memos directory)
- Personal identifiers

## Comparison with Alternative Approaches

### Direct MCP (Other Solutions)
- ❌ Cursor has Full Disk Access
- ❌ Entire MCP code (~1000+ lines) runs with elevated privileges
- ❌ MCP can access Mail, Messages, Safari history, etc.
- ❌ No process isolation

### Bridge Architecture (This Solution)
- ✅ Cursor has zero elevated permissions
- ✅ Only ~350 lines of audited code has FDA
- ✅ Bridge is isolated in separate process
- ✅ Limited blast radius if compromised

## Version History

| Version | Security Notes |
|---------|----------------|
| 0.1.0 | Initial release with bridge architecture |

## Credits

Security architecture by Like Butter.

Transcript extraction based on research by:
- [Thomas Countz](https://thomascountz.com/2025/06/08/unlocking-apple-voice-memo-transcripts)
- [Pedram Amini](https://gist.github.com/pedramamini/f4efacfe7080e07e18f54e13d8243dc1)
