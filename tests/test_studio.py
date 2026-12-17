"""Automated tests for all 6 tools, 11 skills, Auto-Pilot pipeline, and HTTP API."""
import io
import json
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from app import StudioHandler
from engine.watcher import InboxWatcher
from engine.skills_orchestrator import (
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
)
from engine.tools_runner import (
    run_chapters,
    run_deadair,
    run_hookscore,
    run_retention,
    run_swipe,
    run_title_lint,
)

SAMPLE_SRT = """1
00:00:00,000 --> 00:00:04,500
You're probably making this one mistake with YouTube hooks and losing 80% of viewers.

2
00:00:04,600 --> 00:00:06,000
um

3
00:00:08,200 --> 00:00:13,000
Let's look at the first 15 seconds of your last three uploads.

4
00:00:13,200 --> 00:00:18,000
Let's look at the first 15 seconds of your last three uploads and see where people left.

5
00:00:21,500 --> 00:00:34,000
Step one is scoring five hooks against twenty one formulas before you record a single frame.

6
00:00:36,000 --> 00:00:52,000
Step two is pairing your title and thumbnail so they never repeat the exact same words.

7
00:00:55,000 --> 00:01:12,000
Step three is reading your retention export to find the exact cliff timestamp and fix it.
"""

SAMPLE_CSV = "0,100\n5,88\n10,74\n15,72\n20,69\n30,52\n40,50\n50,47\n60,44\n70,41\n80,39\n90,36\n100,34\n"


class TestYouTubeAgentStudio(unittest.TestCase):
    def test_six_tools(self):
        hs = run_hookscore(["Why are you losing 80% of your viewers before 15 seconds?"])
        self.assertEqual(len(hs), 1)
        self.assertGreater(hs[0]["verdict"], 60)

        tl = run_title_lint(["7 Tools That Automate Your Workflow"], thumb="ZERO MANUAL")
        self.assertEqual(len(tl), 1)
        self.assertGreater(tl[0]["score"], 60)

        edl = run_deadair(SAMPLE_SRT)
        self.assertGreaterEqual(len(edl["cuts"]), 2)

        ch = run_chapters(SAMPLE_SRT, target=4)
        self.assertTrue(ch["valid"])
        self.assertGreaterEqual(len(ch["chapters"]), 3)

        ret = run_retention(SAMPLE_CSV, transcript_text=SAMPLE_SRT, duration=72.0)
        self.assertGreater(ret["hook_leak"], 0)

        sw = run_swipe([
            {"channel": "TestCh", "title": "Normal video", "views": 1000},
            {"channel": "TestCh", "title": "Normal video 2", "views": 1100},
            {"channel": "TestCh", "title": "Normal video 3", "views": 900},
            {"channel": "TestCh", "title": "97% of channels quit before video 30", "views": 4500},
        ], min_multiple=2.0)
        self.assertEqual(len(sw["outliers"]), 1)
        self.assertEqual(sw["outliers"][0]["formula"], "The Statistic")

    def test_eleven_skills_and_autopilot(self):
        self.assertIn("script", run_yt_script("YouTube Automation"))
        self.assertIn("best_pair", run_yt_package("YouTube Automation", "ZERO MANUAL"))
        self.assertIn("cuts", run_yt_edit(SAMPLE_SRT))
        self.assertTrue(run_yt_chapters(SAMPLE_SRT)["valid"])
        self.assertGreaterEqual(run_yt_shorts(SAMPLE_SRT, "hooks")["count"], 1)
        self.assertIn("seo_block", run_yt_seo("YouTube Automation"))
        self.assertIn("hook_leak", run_yt_retention(SAMPLE_CSV))
        self.assertIn("triage", run_yt_comment("How do I do this?\nGreat video!"))
        self.assertIn("plan", run_yt_plan(6.0, "Tech"))
        self.assertIn("outliers", run_yt_viral(collected_videos=[]))
        self.assertIn("audit", run_yt_audit("Low CTR"))

        bundle = run_autopilot(
            topic="YouTube Automation Test",
            thumb_text="ZERO MANUAL",
            transcript_text=SAMPLE_SRT,
            retention_csv=SAMPLE_CSV,
            comments_text="How does this work?\nAwesome!",
            save_bundle=False,
        )
        self.assertGreaterEqual(len(bundle["steps"]), 8)
        self.assertIn("permission_gate", bundle)

    def test_http_handler_and_watcher(self):
        def call_handler(method, path, payload=None):
            raw_body = json.dumps(payload).encode("utf-8") if payload is not None else b""
            h = StudioHandler.__new__(StudioHandler)
            h.path = path
            h.headers = {"Content-Length": str(len(raw_body))}
            h.rfile = io.BytesIO(raw_body)
            h.wfile = io.BytesIO()
            h.send_response = lambda code, msg=None: None
            h.send_header = lambda k, v: None
            h.end_headers = lambda: None
            if method == "GET":
                h.do_GET()
            else:
                h.do_POST()
            return json.loads(h.wfile.getvalue().decode("utf-8"))

        health = call_handler("GET", "/api/health")
        self.assertTrue(health["ok"])
        self.assertEqual(health["skills_count"], 11)
        self.assertEqual(health["formulas_count"], 21)

        ap = call_handler("POST", "/api/autopilot", {"topic": "HTTP Test", "save_bundle": False})
        self.assertEqual(ap["topic"], "HTTP Test")
        self.assertGreaterEqual(len(ap["steps"]), 5)

        w = InboxWatcher()
        self.assertFalse(w.is_running())
        self.assertIsInstance(w.scan_once(), list)

    def test_youtube_publisher_dry_run_and_mock_live(self):
        import tempfile
        from unittest.mock import MagicMock, patch
        from engine.youtube_publisher import build_video_metadata, publish_video

        meta = build_video_metadata(
            title="A" * 150,
            description="Test description",
            tags=["tag1", "tag2"],
            privacy_status="public",
            publish_at="2026-12-20T15:00:00Z",
        )
        self.assertEqual(len(meta["snippet"]["title"]), 100)
        self.assertEqual(meta["status"]["privacyStatus"], "private")
        self.assertEqual(meta["status"]["publishAt"], "2026-12-20T15:00:00Z")

        dry = publish_video(
            video_path="",
            title="Dry Run Test",
            description="Desc",
            tags=["ai", "youtube"],
            dry_run=True,
        )
        self.assertTrue(dry["ok"])
        self.assertTrue(dry["dry_run"])
        self.assertTrue(dry["video_id"].startswith("DRYRUN_"))

        # Test mocked live resumable upload + thumbnail upload
        with tempfile.NamedTemporaryFile(suffix=".mp4", delete=False) as vf:
            vf.write(b"fake-mp4-bytes")
            vpath = vf.name
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tf:
            tf.write(b"fake-png-bytes")
            tpath = tf.name

        try:
            init_resp = MagicMock(ok=True, status_code=200, headers={"Location": "https://upload.example/session1"})
            thumb_resp = MagicMock(ok=True, status_code=200)
            put_resp = MagicMock(status_code=200)
            put_resp.json.return_value = {"id": "LIVE_YT_123"}

            with patch("engine.youtube_publisher.get_valid_access_token", return_value="tok_123"), \
                 patch("engine.youtube_publisher.requests.post", side_effect=[init_resp, thumb_resp]), \
                 patch("engine.youtube_publisher.requests.put", return_value=put_resp):
                live = publish_video(
                    video_path=vpath,
                    thumbnail_path=tpath,
                    title="Mock Live Upload",
                    description="Chapters...",
                    tags=["youtube"],
                    privacy_status="private",
                    dry_run=False,
                )
            self.assertTrue(live["ok"])
            self.assertFalse(live["dry_run"])
            self.assertEqual(live["video_id"], "LIVE_YT_123")
            self.assertTrue(live["thumbnail_uploaded"])
        finally:
            Path(vpath).unlink(missing_ok=True)
            Path(tpath).unlink(missing_ok=True)

    def test_youtube_http_endpoints_and_autopilot_publish(self):
        def call_handler(method, path, payload=None):
            raw_body = json.dumps(payload).encode("utf-8") if payload is not None else b""
            h = StudioHandler.__new__(StudioHandler)
            h.path = path
            h.headers = {"Content-Length": str(len(raw_body)), "Host": "127.0.0.1:8765"}
            h.rfile = io.BytesIO(raw_body)
            h.wfile = io.BytesIO()
            h.send_response = lambda code, msg=None: None
            h.send_header = lambda k, v: None
            h.end_headers = lambda: None
            if method == "GET":
                h.do_GET()
            else:
                h.do_POST()
            return json.loads(h.wfile.getvalue().decode("utf-8"))

        st = call_handler("GET", "/api/youtube/status")
        self.assertIn("status", st)
        self.assertIn("history", st)

        pub = call_handler("POST", "/api/youtube/publish", {
            "title": "API Dry Run",
            "description": "Testing /api/youtube/publish",
            "dry_run": True,
        })
        self.assertTrue(pub["ok"])
        self.assertTrue(pub["dry_run"])

        ap = call_handler("POST", "/api/autopilot", {
            "topic": "Auto Publish Pipeline Test",
            "auto_publish": True,
            "dry_run": True,
            "save_bundle": False,
        })
        self.assertTrue(ap["publish"]["ok"])
        self.assertTrue(any(s["step"] == "yt-publish" for s in ap["steps"]))

        # Verify viral-first 'auto' topic discovery (mocked YouTube RSS feed)
        from unittest.mock import patch
        fake_feed = {
            "channel": "TechTest",
            "channel_id": "UC_TEST",
            "videos": [
                {"channel": "TechTest", "title": "Normal video 1", "views": 1000},
                {"channel": "TechTest", "title": "Normal video 2", "views": 1100},
                {"channel": "TechTest", "title": "Normal video 3", "views": 950},
                {"channel": "TechTest", "title": "Why 95% of AI Tools Fail in 2026", "views": 9500},
            ],
        }
        with patch("engine.skills_orchestrator.fetch_channel_feed", return_value=fake_feed):
            auto_ap = run_autopilot(
                topic="auto",
                channels=["UC_TEST"],
                auto_publish=True,
                dry_run=True,
                save_bundle=False,
            )
        self.assertEqual(auto_ap["steps"][0]["step"], "yt-viral")
        self.assertIn("Why 95% of AI Tools Fail in 2026", auto_ap["topic"])
        self.assertTrue(auto_ap["publish"]["ok"])

    def test_video_renderer(self):
        import tempfile
        from engine.video_renderer import render_bundle_video

        with tempfile.TemporaryDirectory() as td:
            res = render_bundle_video(
                out_dir=Path(td),
                title="Test Real Video Render",
                hook_text="You're missing this one music production trick.",
                script_text="[0:00 - 0:15] HOOK\n\"Hook line\"\n\n[0:15 - 0:45] THE TURN\n\"Turn line\"",
                thumb_text="SURMASTI",
                sec_per_slide=1,
            )
            self.assertTrue(Path(res["video_path"]).is_file())
            self.assertGreater(Path(res["video_path"]).stat().st_size, 5000)
            self.assertTrue(Path(res["thumbnail_path"]).is_file())



if __name__ == "__main__":
    unittest.main()
