"""YouTube Agent Studio — Full Automation Web Server."""
from __future__ import annotations

import json
import mimetypes
import os
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from engine.llm_client import is_ai_configured, load_settings, save_settings
from engine.skills_orchestrator import (
    OUTPUT_DIR,
    SKILL_META,
    get_voice_profile,
    run_autopilot,
    run_yt_audit,
    run_yt_chapters,
    run_yt_comment,
    run_yt_edit,
    run_yt_package,
    run_yt_plan,
    run_yt_retention,
    run_yt_script,
    run_yt_seo,
    run_yt_shorts,
    run_yt_viral,
    save_voice_profile,
)
from engine.tools_runner import (
    get_hook_formulas,
    run_chapters,
    run_deadair,
    run_hookscore,
    run_retention,
    run_swipe,
    run_title_lint,
)
from engine.watcher import INBOX_DIR, watcher
from engine.youtube_publisher import (
    build_auth_url,
    exchange_code,
    get_publish_history,
    get_youtube_status,
    publish_video,
    save_oauth_client,
)

ROOT_DIR = Path(__file__).resolve().parent
STATIC_DIR = ROOT_DIR / "static"


class StudioHandler(BaseHTTPRequestHandler):
    server_version = "YouTubeAgentStudio/1.0"

    def log_message(self, format: str, *args: Any) -> None:
        return  # keep console clean

    def _send_json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (ConnectionAbortedError, BrokenPipeError):
            pass

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length", "0") or 0)
        if length <= 0:
            return {}
        raw = self.rfile.read(length).decode("utf-8", errors="replace")
        return json.loads(raw) if raw.strip() else {}

    def _serve_static(self, rel_path: str) -> None:
        if rel_path in ("", "/"):
            rel_path = "index.html"
        target = (STATIC_DIR / rel_path.lstrip("/")).resolve()
        if not str(target).startswith(str(STATIC_DIR.resolve())) or not target.is_file():
            self.send_error(HTTPStatus.NOT_FOUND, "File not found")
            return
        mime, _ = mimetypes.guess_type(str(target))
        data = target.read_bytes()
        try:
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", f"{mime or 'application/octet-stream'}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        except (ConnectionAbortedError, BrokenPipeError):
            pass

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/health":
            self._send_json({
                "ok": True,
                "ai_configured": is_ai_configured(),
                "watcher_running": watcher.is_running(),
                "skills_count": len(SKILL_META),
                "formulas_count": len(get_hook_formulas()),
            })
            return
        if path == "/api/meta":
            self._send_json({
                "skills": SKILL_META,
                "formulas": get_hook_formulas(),
                "settings": load_settings(),
                "ai_configured": is_ai_configured(),
                "voice": get_voice_profile(),
                "watcher": {
                    "running": watcher.is_running(),
                    "inbox_dir": str(INBOX_DIR),
                    "output_dir": str(OUTPUT_DIR),
                    "logs": watcher.logs,
                },
            })
            return
        if path == "/api/youtube/status":
            self._send_json({
                "status": get_youtube_status(),
                "history": get_publish_history(),
            })
            return
        if path == "/api/youtube/oauth/callback":
            qs = parse_qs(urlparse(self.path).query)
            err = (qs.get("error") or [""])[0]
            code = (qs.get("code") or [""])[0]
            host = self.headers.get("Host", "127.0.0.1:8765")
            redirect_uri = f"http://{host}/api/youtube/oauth/callback"
            if err:
                res = {"ok": False, "error": f"Google OAuth returned: {err}"}
            elif code:
                res = exchange_code(code, redirect_uri)
            else:
                res = {"ok": False, "error": "Missing OAuth code."}
            msg = "YouTube Channel Connected! You can close this tab and return to YouTube Agent Studio." if res.get("ok") else f"OAuth Error: {res.get('error')}"
            html = f"<html><body style='font-family:sans-serif;padding:40px;background:#0f172a;color:#f8fafc'><h2>{msg}</h2></body></html>".encode("utf-8")
            self.send_response(200 if res.get("ok") else 400)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(html)))
            self.end_headers()
            self.wfile.write(html)
            return
        if path == "/api/outputs":
            OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
            items = []
            for p in sorted(OUTPUT_DIR.iterdir(), reverse=True)[:30]:
                if p.is_dir():
                    files = [f.name for f in sorted(p.iterdir()) if f.is_file()]
                    items.append({"name": p.name, "path": str(p), "files": files})
            self._send_json({"outputs": items})
            return
        if not path.startswith("/api/"):
            self._serve_static(path)
            return
        self._send_json({"error": "Not found"}, status=404)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        try:
            body = self._read_json()
        except Exception as exc:
            self._send_json({"error": f"Invalid JSON: {exc}"}, status=400)
            return

        try:
            # --- Settings & Voice ---
            if path == "/api/settings":
                updated = save_settings(body)
                if updated.get("watcher_enabled"):
                    watcher.start()
                else:
                    watcher.stop()
                self._send_json({"settings": updated, "ai_configured": is_ai_configured(updated), "watcher_running": watcher.is_running()})
                return
            if path == "/api/ai/test":
                from engine.llm_client import generate_text
                s = load_settings()
                if body.get("provider"):
                    s.update(body)
                if not is_ai_configured(s):
                    self._send_json({"ok": False, "message": "Select Gemini, OpenAI, Anthropic (with API key) or Ollama (with model) first."})
                    return
                out = generate_text("Reply with one word: OK", "Ping", settings=s)
                if out and not out.startswith("[AI_ERROR]"):
                    self._send_json({"ok": True, "message": f"Connected ({s['provider']}): {out.strip()[:60]}"})
                else:
                    self._send_json({"ok": False, "message": out or "No response from provider."})
                return
            if path == "/api/voice":
                saved = save_voice_profile(body.get("content", ""))
                self._send_json({"ok": True, "voice": saved})
                return

            # --- Watcher ---
            if path == "/api/watcher/toggle":
                if watcher.is_running():
                    watcher.stop()
                    save_settings({"watcher_enabled": False})
                else:
                    watcher.start()
                    save_settings({"watcher_enabled": True})
                self._send_json({"running": watcher.is_running(), "logs": watcher.logs})
                return
            if path == "/api/watcher/scan":
                processed = watcher.scan_once()
                self._send_json({"processed": processed, "logs": watcher.logs})
                return

            # --- 6 Direct Tools ---
            if path == "/api/tools/hookscore":
                hooks = body.get("hooks") or [body.get("hook", "")]
                self._send_json({"results": run_hookscore(hooks)})
                return
            if path == "/api/tools/title":
                titles = body.get("titles") or [body.get("title", "")]
                self._send_json({"results": run_title_lint(titles, body.get("thumb"))})
                return
            if path == "/api/tools/deadair":
                self._send_json(run_deadair(body.get("transcript", ""), float(body.get("floor", 0.45)), body.get("ext", ".srt")))
                return
            if path == "/api/tools/chapters":
                self._send_json(run_chapters(body.get("transcript", ""), int(body.get("target", 7)), body.get("ext", ".srt")))
                return
            if path == "/api/tools/retention":
                dur = body.get("duration")
                self._send_json(run_retention(body.get("csv", ""), body.get("transcript"), float(dur) if dur else None))
                return
            if path == "/api/tools/swipe":
                self._send_json(run_swipe(body.get("videos", []), float(body.get("min_multiple", 1.5))))
                return

            # --- 11 Skills ---
            if path == "/api/skills/yt-script":
                self._send_json(run_yt_script(body.get("topic", ""), body.get("audience", ""), body.get("notes", "")))
                return
            if path == "/api/skills/yt-package":
                self._send_json(run_yt_package(body.get("topic", ""), body.get("thumb_text", "")))
                return
            if path == "/api/skills/yt-edit":
                self._send_json(run_yt_edit(body.get("transcript", ""), float(body.get("floor", 0.45)), body.get("ext", ".srt")))
                return
            if path == "/api/skills/yt-chapters":
                self._send_json(run_yt_chapters(body.get("transcript", ""), int(body.get("target", 7)), body.get("ext", ".srt")))
                return
            if path == "/api/skills/yt-shorts":
                self._send_json(run_yt_shorts(body.get("transcript", ""), body.get("topic", "")))
                return
            if path == "/api/skills/yt-seo":
                self._send_json(run_yt_seo(body.get("topic", ""), body.get("title", ""), body.get("chapters", ""), body.get("transcript", "")))
                return
            if path == "/api/skills/yt-retention":
                dur = body.get("duration")
                self._send_json(run_yt_retention(body.get("csv", ""), body.get("transcript"), float(dur) if dur else None))
                return
            if path == "/api/skills/yt-comment":
                self._send_json(run_yt_comment(body.get("comments", "")))
                return
            if path == "/api/skills/yt-plan":
                self._send_json(run_yt_plan(float(body.get("hours", 8.0)), body.get("niche", "Tech")))
                return
            if path == "/api/skills/yt-viral":
                ch = body.get("channels") or []
                if isinstance(ch, str):
                    ch = [x.strip() for x in ch.splitlines() if x.strip()]
                self._send_json(run_yt_viral(channels=ch, collected_videos=body.get("videos"), min_multiple=float(body.get("min_multiple", 1.5))))
                return
            if path == "/api/skills/yt-audit":
                self._send_json(run_yt_audit(body.get("summary", "")))
                return

            # --- YouTube OAuth & Publisher ---
            if path == "/api/youtube/oauth/client":
                self._send_json(save_oauth_client(body))
                return
            if path == "/api/youtube/oauth/start":
                host = self.headers.get("Host", "127.0.0.1:8765")
                redirect_uri = body.get("redirect_uri") or f"http://{host}/api/youtube/oauth/callback"
                self._send_json(build_auth_url(redirect_uri))
                return
            if path == "/api/youtube/publish":
                res = publish_video(
                    video_path=body.get("video_path", ""),
                    title=body.get("title", ""),
                    description=body.get("description", ""),
                    tags=body.get("tags") or [],
                    thumbnail_path=body.get("thumbnail_path", ""),
                    privacy_status=body.get("privacy_status", "private"),
                    publish_at=body.get("publish_at", ""),
                    category_id=str(body.get("category_id", "22")),
                    made_for_kids=bool(body.get("made_for_kids", False)),
                    dry_run=bool(body.get("dry_run", True)),
                )
                self._send_json(res)
                return

            # --- Full Auto-Pilot Pipeline ---
            if path == "/api/autopilot":
                ch = body.get("channels") or []
                if isinstance(ch, str):
                    ch = [x.strip() for x in ch.splitlines() if x.strip()]
                res = run_autopilot(
                    topic=body.get("topic", ""),
                    thumb_text=body.get("thumb_text", ""),
                    hours_per_week=float(body.get("hours_per_week", 8.0)),
                    channels=ch,
                    transcript_text=body.get("transcript", ""),
                    retention_csv=body.get("retention_csv", ""),
                    comments_text=body.get("comments", ""),
                    save_bundle=bool(body.get("save_bundle", True)),
                    video_path=body.get("video_path", ""),
                    thumbnail_path=body.get("thumbnail_path", ""),
                    privacy_status=body.get("privacy_status", "private"),
                    publish_at=body.get("publish_at", ""),
                    auto_publish=bool(body.get("auto_publish", False)),
                    dry_run=bool(body.get("dry_run", True)),
                )
                self._send_json(res)
                return

            self._send_json({"error": "Unknown endpoint"}, status=404)
        except Exception as exc:
            self._send_json({"error": str(exc)}, status=500)


def main() -> None:
    port = int(os.environ.get("PORT", "8765"))
    settings = load_settings()
    if settings.get("watcher_enabled"):
        watcher.start()
    server = ThreadingHTTPServer(("127.0.0.1", port), StudioHandler)
    print(f"YouTube Agent Studio running at http://127.0.0.1:{port}", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        watcher.stop()
        server.server_close()


if __name__ == "__main__":
    main()
