#!/bin/bash
#
# Setup script for Voice Memos Bridge launchd service
# This installs the bridge as a background service that auto-starts
#

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"
PLIST_NAME="com.user.voicememosbridge.plist"
PLIST_SOURCE="$SCRIPT_DIR/$PLIST_NAME"
PLIST_DEST="$HOME/Library/LaunchAgents/$PLIST_NAME"

echo "Voice Memos Bridge - Service Setup"
echo "===================================="
echo ""

# Check if the plist exists
if [ ! -f "$PLIST_SOURCE" ]; then
    echo "Error: $PLIST_SOURCE not found"
    exit 1
fi

# Get current username
CURRENT_USER=$(whoami)
echo "Current user: $CURRENT_USER"
echo "Project directory: $PROJECT_DIR"
echo ""

# Create temporary plist with substitutions
TEMP_PLIST=$(mktemp)

# Replace placeholders in plist
cat "$PLIST_SOURCE" | sed \
    -e "s|YOUR_USERNAME|$CURRENT_USER|g" \
    -e "s|/path/to/voice-memos-mcp|$PROJECT_DIR|g" \
    -e "s|~|$HOME|g" \
    > "$TEMP_PLIST"

echo "Installing launchd plist..."
mkdir -p "$HOME/Library/LaunchAgents"
cp "$TEMP_PLIST" "$PLIST_DEST"
rm "$TEMP_PLIST"

echo "  Installed to: $PLIST_DEST"

# Set correct permissions
chmod 644 "$PLIST_DEST"

echo ""
echo "Loading service..."
# Unload first in case it's already loaded (ignore errors)
launchctl unload "$PLIST_DEST" 2>/dev/null || true
# Load the service
launchctl load "$PLIST_DEST"

echo "  Service loaded successfully"

echo ""
echo "===================================="
echo "Service installed!"
echo ""
echo "The bridge will:"
echo "  - Run continuously in the background"
echo "  - Monitor Voice Memos for changes every 5 seconds"
echo "  - Export transcripts to: ~/.voice-memos-bridge/"
echo ""
echo "Logs:"
echo "  - stdout: ~/.voice-memos-bridge/bridge.log"
echo "  - stderr: ~/.voice-memos-bridge/bridge.error.log"
echo ""
echo "Commands:"
echo "  Check status: launchctl list | grep voicememosbridge"
echo "  Stop:       launchctl unload $PLIST_DEST"
echo "  Start:      launchctl load $PLIST_DEST"
echo "  Restart:    launchctl unload $PLIST_DEST && launchctl load $PLIST_DEST"
echo ""
echo "IMPORTANT: The bridge requires Full Disk Access."
echo "If you haven't granted it yet:"
echo "  1. Open System Settings > Privacy & Security > Full Disk Access"
echo "  2. Add your terminal application (Terminal.app, iTerm, etc.)"
echo "  3. Restart the service: launchctl unload $PLIST_DEST && launchctl load $PLIST_DEST"
