"""CLI entrypoint for automated pipeline + YouTube publish (for GitHub Actions & cron)."""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from engine.skills_orchestrator import run_autopilot
from engine.youtube_publisher import get_valid_access_token, _LAST_TOKEN_ERROR


def main() -> int:
    parser = argparse.ArgumentParser(description="Run YouTube Agent Auto-Pilot & Publisher")
    parser.add_argument("--topic", default="auto", help="Video topic, or 'auto' to find #1 viral YouTube video first")
    parser.add_argument("--channels", default="", help="Comma-separated YouTube channel IDs/@handles to scan for viral outliers")
    parser.add_argument("--thumb", default="", help="Thumbnail text (1-3 words)")
    parser.add_argument("--video", default="", help="Path to video file (.mp4/.mov/.mkv/.webm)")
    parser.add_argument("--thumbnail", default="", help="Path to thumbnail image (.png/.jpg)")
    parser.add_argument("--transcript", default="", help="Path to .srt/.vtt/Whisper .json transcript")
    parser.add_argument("--privacy", default="private", choices=["private", "unlisted", "public"])
    parser.add_argument("--publish-at", default="", help="Optional UTC ISO schedule (e.g. 2026-12-20T15:00:00Z)")
    parser.add_argument("--publish", action="store_true", help="Run publish step after pipeline")
    parser.add_argument("--live", action="store_true", help="Actually upload to YouTube (omit for safe dry-run)")
    args = parser.parse_args()

    transcript_text = ""
    if args.transcript and Path(args.transcript).is_file():
        transcript_text = Path(args.transcript).read_text(encoding="utf-8", errors="replace")

    channels = [c.strip() for c in args.channels.split(",") if c.strip()] if args.channels else None

    if args.publish and args.live:
        tok = get_valid_access_token()
        if not tok:
            from engine import youtube_publisher as yp
            print(json.dumps({
                "ok": False,
                "preflight_failed": True,
                "error": f"YouTube OAuth preflight failed ({yp._LAST_TOKEN_ERROR}). Publish Google Cloud app to Production and reconnect OAuth2.",
            }, indent=2))
            return 1

    bundle = run_autopilot(
        topic=args.topic,
        thumb_text=args.thumb,
        channels=channels,
        transcript_text=transcript_text,
        video_path=args.video,
        thumbnail_path=args.thumbnail,
        privacy_status=args.privacy,
        publish_at=args.publish_at,
        auto_publish=args.publish,
        dry_run=not args.live,
        save_bundle=True,
    )
    print(json.dumps({
        "topic": bundle["topic"],
        "steps": bundle["steps"],
        "viral_outliers": (bundle.get("viral") or {}).get("outliers", [])[:3],
        "saved_to": bundle.get("saved_to"),
        "publish": bundle.get("publish"),
    }, indent=2))
    if args.publish and not (bundle.get("publish") or {}).get("ok"):
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
