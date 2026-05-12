#!/usr/bin/env python3
"""
Test script for Voice Memos MCP Server.
Run this to verify your setup before configuring Cursor.
"""

import sys
import json
from pathlib import Path

# Add the current directory to path to import the MCP module
sys.path.insert(0, str(Path(__file__).parent))

from voice_memos_mcp import (
    get_voice_memos_dir,
    get_database_path,
    list_memos,
    get_memo,
    get_transcript,
    extract_tsrp_atom,
    has_transcript
)


def test_paths():
    """Test that we can find Voice Memos directories."""
    print("=" * 60)
    print("Testing Path Resolution")
    print("=" * 60)
    
    vms_dir = get_voice_memos_dir()
    if vms_dir:
        print(f"✓ Found Voice Memos directory: {vms_dir}")
    else:
        print("✗ Voice Memos directory not found")
        print("  Checked locations:")
        from voice_memos_mcp import VOICE_MEMOS_PATHS
        home = Path.home()
        for p in VOICE_MEMOS_PATHS:
            print(f"    - {home / p} (exists: {(home / p).exists()})")
        return False
    
    db_path = get_database_path()
    if db_path:
        print(f"✓ Found database: {db_path}")
    else:
        print("✗ Database not found at expected location")
        return False
    
    return True


def test_list_memos():
    """Test listing memos from database."""
    print("\n" + "=" * 60)
    print("Testing List Memos")
    print("=" * 60)
    
    result = list_memos(limit=5)
    
    if "error" in result:
        print(f"✗ Error: {result['error']}")
        return False
    
    memos = result["memos"]
    total = result["total"]
    
    print(f"✓ Found {total} total memos")
    print(f"✓ Retrieved {len(memos)} memos")
    
    if memos:
        print("\nRecent memos:")
        for memo in memos[:3]:
            transcript_indicator = "📝" if memo["hasTranscript"] else "❌"
            print(f"  {transcript_indicator} [{memo['id']}] {memo['title'][:50]}")
            print(f"      Date: {memo['date'][:19] if memo['date'] else 'Unknown'}")
            print(f"      Duration: {memo['duration']:.1f}s")
            print(f"      Has transcript: {memo['hasTranscript']}")
    
    return len(memos) > 0


def test_transcript_extraction():
    """Test extracting a transcript from the most recent memo."""
    print("\n" + "=" * 60)
    print("Testing Transcript Extraction")
    print("=" * 60)
    
    result = list_memos(limit=10)
    memos = result.get("memos", [])
    
    # Find first memo with transcript
    memo_with_transcript = None
    for memo in memos:
        if memo["hasTranscript"]:
            memo_with_transcript = memo
            break
    
    if not memo_with_transcript:
        print("No memos with transcripts found in recent items.")
        print("Testing MP4 parser on first available memo...")
        if memos:
            memo_with_transcript = memos[0]
        else:
            print("No memos available to test.")
            return False
    
    memo_id = memo_with_transcript["id"]
    print(f"Testing with memo {memo_id}: {memo_with_transcript['title'][:50]}")
    
    # Test low-level extraction
    from voice_memos_mcp import get_audio_path
    audio_path = get_audio_path(memo_with_transcript["path"])
    if audio_path:
        print(f"✓ Found audio file: {audio_path.name}")
        
        tsrp = extract_tsrp_atom(audio_path)
        if tsrp:
            print(f"✓ Successfully extracted 'tsrp' atom")
            locale = tsrp.get("locale", {}).get("identifier", "unknown")
            print(f"  Locale: {locale}")
            
            # Extract text
            from voice_memos_mcp import parse_tsrp_to_text
            text = parse_tsrp_to_text(tsrp)
            preview = text[:200] + "..." if len(text) > 200 else text
            print(f"\n  Transcript preview:\n  {preview}")
            return True
        else:
            print("✗ No 'tsrp' atom found in audio file")
            return False
    else:
        print(f"✗ Could not locate audio file for memo")
        return False


def test_mcp_protocol():
    """Test MCP protocol handlers."""
    print("\n" + "=" * 60)
    print("Testing MCP Protocol")
    print("=" * 60)
    
    from voice_memos_mcp import handle_initialize, handle_tools_list
    
    # Test initialize
    init_response = handle_initialize(1)
    if init_response.get("result", {}).get("serverInfo", {}).get("name") == "voice-memos-mcp":
        print("✓ Initialize handler works")
    else:
        print("✗ Initialize handler failed")
        return False
    
    # Test tools list
    tools_response = handle_tools_list(2)
    tools = tools_response.get("result", {}).get("tools", [])
    expected_tools = {"list_voice_memos", "get_voice_memo", "get_transcript", "get_audio"}
    found_tools = {t["name"] for t in tools}
    
    if expected_tools <= found_tools:
        print(f"✓ Tools list handler works ({len(tools)} tools)")
        for tool in tools:
            print(f"  - {tool['name']}")
    else:
        print(f"✗ Missing tools: {expected_tools - found_tools}")
        return False
    
    return True


def main():
    """Run all tests."""
    print("\n" + "=" * 60)
    print("Voice Memos MCP Server - Test Suite")
    print("=" * 60)
    
    tests = [
        ("Path Resolution", test_paths),
        ("List Memos", test_list_memos),
        ("Transcript Extraction", test_transcript_extraction),
        ("MCP Protocol", test_mcp_protocol),
    ]
    
    results = []
    for name, test_func in tests:
        try:
            result = test_func()
            results.append((name, result))
        except Exception as e:
            print(f"\n✗ Test '{name}' crashed: {e}")
            import traceback
            traceback.print_exc()
            results.append((name, False))
    
    # Summary
    print("\n" + "=" * 60)
    print("Test Summary")
    print("=" * 60)
    
    passed = sum(1 for _, r in results if r)
    total = len(results)
    
    for name, result in results:
        status = "✓ PASS" if result else "✗ FAIL"
        print(f"{status}: {name}")
    
    print(f"\n{passed}/{total} tests passed")
    
    if passed == total:
        print("\n🎉 All tests passed! You're ready to configure Cursor.")
        return 0
    else:
        print("\n⚠️  Some tests failed. Check the errors above.")
        print("\nCommon issues:")
        print("  - Full Disk Access not granted")
        print("  - Voice Memos app never opened")
        print("  - No voice memos recorded yet")
        return 1


if __name__ == "__main__":
    sys.exit(main())
