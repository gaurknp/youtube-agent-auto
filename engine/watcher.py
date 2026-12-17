"""Background folder watcher for automatic transcript & retention processing."""
from __future__ import annotations

import json
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

from .llm_client import load_settings
from .skills_orchestrator import run_autopilot, run_yt_chapters, run_yt_edit, run_yt_retention, run_yt_seo, run_yt_shorts
from .youtube_publisher import VALID_VIDEO_EXTS

ROOT_DIR = Path(__file__).resolve().parent.parent
INBOX_DIR = ROOT_DIR / "inbox"
OUTPUT_DIR = ROOT_DIR / "output"
PROCESSED_DIR = INBOX_DIR / "processed"


class InboxWatcher:
    def __init__(self) -> None:
        self._thread: threading.Thread | None = None
        self._stop_event = threading.Event()
        self.logs: list[dict[str, Any]] = []

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self) -> None:
        if self.is_running():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._loop, daemon=True)
        self._thread.start()

    def stop(self) -> None:
        self._stop_event.set()

    def scan_once(self) -> list[dict[str, Any]]:
        INBOX_DIR.mkdir(parents=True, exist_ok=True)
        PROCESSED_DIR.mkdir(parents=True, exist_ok=True)
        OUTPUT_DIR.mkdir(parents=True, exist_ok=True)

        results: list[dict[str, Any]] = []
        settings = load_settings()
        for path in sorted(INBOX_DIR.iterdir()):
            if not path.is_file():
                continue
            ext = path.suffix.lower()
            if ext not in ({".srt", ".vtt", ".json", ".csv"} | VALID_VIDEO_EXTS):
                continue

            ts = datetime.now().strftime("%Y%m%d-%H%M%S")
            stem = path.stem

            if ext in VALID_VIDEO_EXTS:
                dest = PROCESSED_DIR / f"{ts}_{path.name}"
                path.rename(dest)
                # Look for optional sidecar transcript & thumbnail with same stem
                transcript_text = ""
                for t_ext in (".srt", ".vtt", ".json"):
                    side_t = INBOX_DIR / f"{stem}{t_ext}"
                    if side_t.is_file():
                        transcript_text = side_t.read_text(encoding="utf-8", errors="replace")
                        side_t.rename(PROCESSED_DIR / f"{ts}_{side_t.name}")
                        break
                thumb_path = ""
                for img_ext in (".png", ".jpg", ".jpeg", ".webp"):
                    side_img = INBOX_DIR / f"{stem}{img_ext}"
                    if side_img.is_file():
                        dest_img = PROCESSED_DIR / f"{ts}_{side_img.name}"
                        side_img.rename(dest_img)
                        thumb_path = str(dest_img)
                        break

                bundle = run_autopilot(
                    topic=stem.replace("-", " ").replace("_", " "),
                    transcript_text=transcript_text,
                    video_path=str(dest),
                    thumbnail_path=thumb_path,
                    privacy_status=settings.get("default_privacy", "private"),
                    auto_publish=bool(settings.get("auto_publish_inbox", False)),
                    dry_run=bool(settings.get("auto_publish_dry_run", True)),
                    save_bundle=True,
                )
                entry = {
                    "file": path.name,
                    "kind": "video",
                    "output": bundle.get("saved_to", str(out_dir)),
                    "published": bundle.get("publish"),
                    "time": ts,
                }
                results.append(entry)
                self.logs.insert(0, entry)
                self.logs = self.logs[:50]
                continue

            content = path.read_text(encoding="utf-8", errors="replace")
            out_dir = OUTPUT_DIR / f"auto_{ts}_{stem}"
            out_dir.mkdir(parents=True, exist_ok=True)

            if ext == ".csv":
                ret = run_yt_retention(content)
                (out_dir / "retention.json").write_text(json.dumps(ret, indent=2), encoding="utf-8")
                entry = {"file": path.name, "kind": "retention", "output": str(out_dir), "time": ts}
            else:
                edl = run_yt_edit(content, ext=ext)
                ch = run_yt_chapters(content, ext=ext)
                sh = run_yt_shorts(content, topic=stem.replace("-", " "))
                seo = run_yt_seo(topic=stem.replace("-", " "), chapters_block=ch.get("youtube_block", ""), transcript_text=content)
                (out_dir / "edl.json").write_text(json.dumps(edl, indent=2), encoding="utf-8")
                (out_dir / "chapters.txt").write_text(ch.get("youtube_block", ""), encoding="utf-8")
                (out_dir / "shorts.json").write_text(json.dumps(sh, indent=2), encoding="utf-8")
                (out_dir / "seo.txt").write_text(seo.get("seo_block", ""), encoding="utf-8")
                entry = {"file": path.name, "kind": "transcript", "output": str(out_dir), "time": ts}

            dest = PROCESSED_DIR / f"{ts}_{path.name}"
            path.rename(dest)
            results.append(entry)
            self.logs.insert(0, entry)
            self.logs = self.logs[:50]

        return results

    def _loop(self) -> None:
        while not self._stop_event.is_set():
            try:
                self.scan_once()
            except Exception as exc:
                self.logs.insert(0, {"file": "watcher", "kind": "error", "error": str(exc), "time": datetime.now().isoformat()})
            interval = max(3, int(load_settings().get("watcher_interval_sec", 10)))
            self._stop_event.wait(interval)


watcher = InboxWatcher()
