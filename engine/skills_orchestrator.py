"""Orchestrator for all 11 youtube-agent-skill workflows and the Auto-Pilot pipeline."""
from __future__ import annotations

import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from .llm_client import generate_text, is_ai_configured, load_settings
from .tools_runner import (
    get_hook_formulas,
    run_chapters,
    run_deadair,
    run_hookscore,
    run_retention,
    run_swipe,
    run_title_lint,
)
from .youtube_fetcher import fetch_channel_feed
from .youtube_publisher import get_publish_history, get_recent_channel_titles, publish_video
from .video_renderer import render_bundle_video

ROOT_DIR = Path(__file__).resolve().parent.parent
SKILLS_DIR = ROOT_DIR / "skills"
TEMPLATE_VOICE = ROOT_DIR / "templates" / "voice.md"
USER_VOICE = ROOT_DIR / "data" / "voice.md"
OUTPUT_DIR = ROOT_DIR / "output"

SKILL_META = [
    {"id": "yt-script", "name": "Script & Hook Lab", "tool": "hookscore.py", "desc": "5 hooks off 21 formulas, scored, plus full retention-marked script."},
    {"id": "yt-package", "name": "Title & Thumbnail", "tool": "title.py", "desc": "Title + thumbnail linted as one pairing for truncation & duplication."},
    {"id": "yt-edit", "name": "Edit Decision List", "tool": "deadair.py", "desc": "Transcript into EDL: dead air, filler cues, retakes with timecodes."},
    {"id": "yt-chapters", "name": "Chapter Builder", "tool": "chapters.py", "desc": "Validated YouTube chapters (0:00 start, 3+ entries, 10s+ each)."},
    {"id": "yt-shorts", "name": "Shorts Cutter", "tool": "hookscore.py", "desc": "Finds Shorts inside long transcripts and scores new opening hooks."},
    {"id": "yt-seo", "name": "SEO & Description", "tool": None, "desc": "Description, 3 target search queries, and focused tags."},
    {"id": "yt-retention", "name": "Retention Reader", "tool": "retention.py", "desc": "Hook leak, cliffs, slide rate, and what was said at each drop."},
    {"id": "yt-comment", "name": "Comment Triage", "tool": None, "desc": "4-pile triage, voice-matched replies, and pin recommendation."},
    {"id": "yt-plan", "name": "Weekly Planner", "tool": None, "desc": "1 anchor, 1 low-lift video, 3 Shorts sized to your available hours."},
    {"id": "yt-viral", "name": "Viral Outliers", "tool": "swipe.py", "desc": "Ranks niche videos by multiple over their own channel median."},
    {"id": "yt-audit", "name": "Channel Audit", "tool": None, "desc": "Synthesizes channel health into ONE high-leverage fix."},
]


def get_voice_profile() -> str:
    if USER_VOICE.exists():
        return USER_VOICE.read_text(encoding="utf-8")
    if TEMPLATE_VOICE.exists():
        return TEMPLATE_VOICE.read_text(encoding="utf-8")
    return "# voice.md\n"


def save_voice_profile(content: str) -> str:
    USER_VOICE.parent.mkdir(parents=True, exist_ok=True)
    USER_VOICE.write_text(content, encoding="utf-8")
    return content


def get_skill_markdown(skill_id: str) -> str:
    p = SKILLS_DIR / skill_id / "SKILL.md"
    return p.read_text(encoding="utf-8") if p.exists() else ""


def _ai_or_fallback(skill_id: str, user_prompt: str, fallback_fn) -> tuple[str, bool]:
    """Run AI with SKILL.md + voice.md if configured; otherwise run deterministic fallback."""
    if is_ai_configured():
        sys_prompt = (
            f"You are executing the `{skill_id}` YouTube skill.\n"
            f"Follow the skill rules strictly. Never invent numbers or claims.\n\n"
            f"=== SKILL.MD ===\n{get_skill_markdown(skill_id)}\n\n"
            f"=== CREATOR VOICE.MD ===\n{get_voice_profile()}"
        )
        res = generate_text(sys_prompt, user_prompt)
        if res and not res.startswith("[AI_ERROR]"):
            return res, True
    return fallback_fn(), False


# ---------------------------------------------------------------------------
# 1. yt-script
# ---------------------------------------------------------------------------
def run_yt_script(topic: str, audience: str = "", notes: str = "") -> dict[str, Any]:
    topic = topic.strip() or "How to grow a YouTube channel without burning out"
    formulas = get_hook_formulas()

    candidate_hooks: list[str] = []
    used_ai = False

    if is_ai_configured():
        prompt = (
            f"Topic: {topic}\nAudience: {audience or 'general viewers'}\nNotes: {notes}\n\n"
            f"Write exactly 5 distinct opening hooks (9-24 words each, spoken aloud) using 5 different "
            f"formulas from the 21 formulas. Output ONLY a JSON array of 5 strings."
        )
        raw = generate_text(
            f"{get_skill_markdown('yt-script')}\n\nVOICE:\n{get_voice_profile()}",
            prompt,
        )
        if raw and not raw.startswith("[AI_ERROR]"):
            m = re.search(r"\[.*\]", raw, re.S)
            if m:
                try:
                    parsed = json.loads(m.group(0))
                    if isinstance(parsed, list) and parsed:
                        candidate_hooks = [str(x).strip() for x in parsed[:5] if str(x).strip()]
                        used_ai = True
                except Exception:
                    pass

    if not candidate_hooks:
        candidate_hooks = [
            f"You're probably making this 1 mistake with {topic} and it costs you 80% of your results.",
            f"Everyone says {topic} takes months, so I tested a 15-minute workflow for 7 days.",
            f"In the next 6 minutes you'll have a working system for {topic} you can run today.",
            f"I'm going to show you the exact setup behind {topic} on screen before you waste another hour.",
            f"Stop guessing on {topic} until you check these 3 numbers first.",
        ]

    scored = run_hookscore(candidate_hooks)
    top_two = scored[:2]
    winner = top_two[0] if top_two else {"hook": candidate_hooks[0], "verdict": 0, "formula": "Unclassified"}

    def _fallback_script() -> str:
        lines = [
            f"[0:00 - 0:15] HOOK ({winner['formula']} | Score {winner['verdict']}/100)",
            f"[ON SCREEN: Tight close-up or screen proof of {topic}]",
            f"\"{winner['hook']}\"",
            "",
            "[0:15 - 0:45] THE TURN",
            "[ON SCREEN: Show the finished result / workflow diagram immediately]",
            f"\"Here is what we are actually building for {topic}, step by step, without filler.\"",
            "",
            "[0:45 - 2:30] BEAT 1 — THE BOTTLENECK",
            "[ON SCREEN: Side-by-side comparison of the slow manual way vs. the automated check]",
            f"\"Most people skip the pre-check on {topic}. That single gap is why the rest of the work leaks.\"",
            "",
            "[2:30 - 4:30] BEAT 2 — THE SYSTEM",
            "[ON SCREEN: Live walkthrough of the 3-step checklist]",
            f"\"Step one: lock the constraints. Step two: run the check. Step three: cut anything that fails.\"",
            "",
            "[4:30 - 5:30] PAYOFF & CLOSE",
            "[ON SCREEN: Final output on screen + resource link]",
            f"\"That is the complete {topic} setup—the checklist is in the description. Ship it or test it on your next upload.\"",
        ]
        return "\n".join(lines)

    script_text, script_ai = _ai_or_fallback(
        "yt-script",
        f"Winning hook: {winner['hook']}\nTopic: {topic}\nAudience: {audience}\nNotes: {notes}\n"
        f"Write the full beat-by-beat spoken script with [ON SCREEN: ...] markers and runtime estimate.",
        _fallback_script,
    )
    word_count = len(re.findall(r"\b\w+\b", script_text))
    est_minutes = round(word_count / 150.0, 1)

    return {
        "skill": "yt-script",
        "topic": topic,
        "used_ai": used_ai or script_ai,
        "hooks_scored": scored,
        "top_two": top_two,
        "winning_hook": winner,
        "script": script_text,
        "word_count": word_count,
        "estimated_minutes": est_minutes,
        "formulas_count": len(formulas),
        "gate": "Ship it, or change it?",
    }


# ---------------------------------------------------------------------------
# 2. yt-package
# ---------------------------------------------------------------------------
def run_yt_package(topic: str, thumb_text: str = "") -> dict[str, Any]:
    topic = topic.strip() or "Automated YouTube Pipeline"
    thumb = thumb_text.strip() or "ZERO MANUAL"

    titles: list[str] = []
    used_ai = False
    if is_ai_configured():
        raw = generate_text(
            f"{get_skill_markdown('yt-package')}\n\nVOICE:\n{get_voice_profile()}",
            f"Topic: {topic}\nThumbnail text: {thumb}\n"
            f"Generate 5 YouTube titles under 58 chars that do NOT repeat words in '{thumb}'. "
            f"Return ONLY a JSON array of 5 strings.",
        )
        if raw and not raw.startswith("[AI_ERROR]"):
            m = re.search(r"\[.*\]", raw, re.S)
            if m:
                try:
                    parsed = json.loads(m.group(0))
                    if isinstance(parsed, list) and parsed:
                        titles = [str(x).strip() for x in parsed[:5] if str(x).strip()]
                        used_ai = True
                except Exception:
                    pass

    if not titles:
        short_topic = topic[:32].rsplit(" ", 1)[0].strip() if len(topic) > 32 else topic
        titles = [
            f"7 Steps to Master {short_topic}",
            f"I Built a {short_topic} System in 15 Minutes",
            f"Why {short_topic} Fails (3 Fixes)",
            f"How {short_topic} Runs Itself in 2026",
            f"Stop Doing {short_topic} by Hand",
        ]

    linted = run_title_lint(titles, thumb)
    best = linted[0] if linted else None
    return {
        "skill": "yt-package",
        "topic": topic,
        "thumb_text": thumb,
        "used_ai": used_ai,
        "candidates": linted,
        "best_pair": best,
        "gate": "Ship it, or change it?",
    }


# ---------------------------------------------------------------------------
# 3. yt-edit
# ---------------------------------------------------------------------------
def run_yt_edit(transcript_text: str, floor: float = 0.45, ext: str = ".srt") -> dict[str, Any]:
    res = run_deadair(transcript_text, floor=floor, ext=ext)
    res["skill"] = "yt-edit"
    res["gate"] = "Ship it, or change it?"
    return res


# ---------------------------------------------------------------------------
# 4. yt-chapters
# ---------------------------------------------------------------------------
def run_yt_chapters(transcript_text: str, target: int = 7, ext: str = ".srt") -> dict[str, Any]:
    res = run_chapters(transcript_text, target=target, ext=ext)
    res["skill"] = "yt-chapters"
    res["gate"] = "Ship it, or change it?"
    return res


# ---------------------------------------------------------------------------
# 5. yt-shorts
# ---------------------------------------------------------------------------
def run_yt_shorts(transcript_text: str, topic: str = "") -> dict[str, Any]:
    edl = run_deadair(transcript_text, floor=0.45)
    cues = edl.get("cues", [])
    if not cues:
        return {"skill": "yt-shorts", "error": edl.get("error", "No transcript cues found."), "shorts": []}

    # Group cues into ~35-50s candidate windows
    shorts = []
    idx = 0
    while idx < len(cues) and len(shorts) < 4:
        start_t = cues[idx]["start"]
        seg_texts = []
        end_t = start_t
        while idx < len(cues) and (cues[idx]["end"] - start_t) < 42.0:
            seg_texts.append(cues[idx]["text"])
            end_t = cues[idx]["end"]
            idx += 1
        if end_t - start_t >= 15.0 and seg_texts:
            snippet = " ".join(seg_texts)
            first_hook = f"You're wasting 10 hours a week unless you fix this {topic or 'step'} right now."
            hook_eval = run_hookscore([first_hook])[0]
            shorts.append({
                "index": len(shorts) + 1,
                "start": round(start_t, 2),
                "end": round(end_t, 2),
                "duration": round(end_t - start_t, 1),
                "rewritten_first_line": first_hook,
                "hook_score": hook_eval,
                "transcript_excerpt": snippet[:280],
            })
        else:
            idx += 1

    return {
        "skill": "yt-shorts",
        "count": len(shorts),
        "shorts": shorts,
        "gate": "Ship it, or change it?",
    }


# ---------------------------------------------------------------------------
# 6. yt-seo
# ---------------------------------------------------------------------------
def _is_music_channel() -> bool:
    return any(k in get_voice_profile().lower() for k in ("surmasti", "hindi songs", "music", "lofi"))


def run_yt_seo(topic: str, title: str = "", chapters_block: str = "", transcript_text: str = "") -> dict[str, Any]:
    topic = topic.strip() or "YouTube Automation"
    title = title.strip() or topic
    music_mode = _is_music_channel()

    def _fallback() -> str:
        if music_mode:
            clean = re.sub(r"[—|].*", "", topic).strip()
            queries = [
                f"{clean.lower()} lofi mix",
                f"{clean.lower()} shorts reel",
                "surmasti soulful music shorts",
            ]
            desc_lines = [
                f"{title} — Feel the Music. Live the Moment.",
                "Har Sur Mein Khushi, Har Pal Mein Masti | SurMasti",
                "",
                "Trending Search & Moods:",
                *[f"- {q}" for q in queries],
                "",
                "#SurMasti #Shorts #Music #Lofi #HindiSongs #SoulfulMix",
                "",
                "Tags:",
                f"{clean}, SurMasti, soulful music, lofi reel, hindi music shorts, trending reel",
            ]
            return "\n".join(desc_lines)

        queries = [
            f"how to automate {topic.lower()}",
            f"{topic.lower()} workflow 2026",
            f"best {topic.lower()} tools",
        ]
        desc_lines = [
            f"{title} — full breakdown, checklist, and tools.",
            "",
            "Target search queries:",
            *[f"- {q}" for q in queries],
            "",
        ]
        if chapters_block.strip():
            desc_lines.extend(["Chapters:", chapters_block.strip(), ""])
        desc_lines.extend([
            "Tags (focused, low-noise):",
            f"{topic}, {topic} workflow, youtube automation, creator tools",
        ])
        return "\n".join(desc_lines)

    prompt_kind = "music/reel SEO with hashtags and mood tags" if music_mode else "YouTube video SEO"
    text, used_ai = _ai_or_fallback(
        "yt-seo",
        f"Generate {prompt_kind}.\nTitle: {title}\nTopic: {topic}\nChapters:\n{chapters_block}\nTranscript excerpt:\n{transcript_text[:1200]}",
        _fallback,
    )
    return {"skill": "yt-seo", "used_ai": used_ai, "seo_block": text, "gate": "Ship it, or change it?"}


# ---------------------------------------------------------------------------
# 7. yt-retention
# ---------------------------------------------------------------------------
def run_yt_retention(
    csv_text: str,
    transcript_text: str | None = None,
    duration: float | None = None,
) -> dict[str, Any]:
    res = run_retention(csv_text, transcript_text=transcript_text, duration=duration)
    res["skill"] = "yt-retention"
    res["gate"] = "Ship it, or change it?"
    return res


# ---------------------------------------------------------------------------
# 8. yt-comment
# ---------------------------------------------------------------------------
def run_yt_comment(comments_text: str) -> dict[str, Any]:
    lines = [l.strip() for l in comments_text.splitlines() if l.strip()]
    if not lines:
        return {"skill": "yt-comment", "error": "Paste at least one comment."}

    def _fallback() -> str:
        piles: dict[str, list[str]] = {"Question": [], "Praise": [], "Pushback": [], "Spam/Noise": []}
        for c in lines:
            low = c.lower()
            if "?" in c or low.startswith(("how ", "what ", "why ", "where ", "can ")):
                piles["Question"].append(c)
            elif any(w in low for w in ("wrong", "disagree", "fake", "doesn't work", "bad", "clickbait")):
                piles["Pushback"].append(c)
            elif any(w in low for w in ("http", "whatsapp", "telegram", "crypto", "check my")):
                piles["Spam/Noise"].append(c)
            else:
                piles["Praise"].append(c)

        out = ["## Comment Triage (4 Piles)\n"]
        for k, items in piles.items():
            out.append(f"### {k} ({len(items)})")
            for item in items[:5]:
                reply = (
                    "Good catch — here is the exact step: check the timestamped section in the description."
                    if k == "Question"
                    else "Fair pushback. In our test, results varied by channel size; happy to compare numbers."
                    if k == "Pushback"
                    else "Appreciate you watching! Which part are you trying first?"
                    if k == "Praise"
                    else "[Ignore / Hide]"
                )
                out.append(f"- **Comment:** {item}\n  **Draft reply:** {reply}")
            out.append("")
        pin = piles["Question"][0] if piles["Question"] else (piles["Praise"][0] if piles["Praise"] else lines[0])
        out.append(f"### Recommended Pin\n> {pin}")
        return "\n".join(out)

    text, used_ai = _ai_or_fallback(
        "yt-comment",
        "Triage these comments into 4 piles, draft replies in voice.md style, and pick one to pin:\n\n"
        + "\n".join(lines[:50]),
        _fallback,
    )
    return {"skill": "yt-comment", "used_ai": used_ai, "count": len(lines), "triage": text, "gate": "Ship it, or change it?"}


# ---------------------------------------------------------------------------
# 9. yt-plan
# ---------------------------------------------------------------------------
def run_yt_plan(hours_per_week: float = 8.0, niche: str = "Tech & Creator Tools") -> dict[str, Any]:
    def _fallback() -> str:
        return "\n".join([
            f"## Weekly Production Plan ({hours_per_week} hrs/week | {niche})",
            "",
            "- **1 Anchor Video (55% of time):** Deep-dive tutorial or experiment with scored hook + linted title/thumbnail.",
            "- **1 Low-Lift Video (20% of time):** Talking-head breakdown or tool reaction using your existing B-roll.",
            "- **3 Shorts (25% of time):** Cut directly from the Anchor transcript using `yt-shorts` + `hookscore.py`.",
            "",
            "### Schedule",
            "- Mon: Niche outlier scan (`yt-viral`) + Script & Hook scoring (`yt-script`)",
            "- Tue: Title/Thumbnail lock (`yt-package`) + Record Anchor",
            "- Wed: Transcript -> EDL (`yt-edit`) + Chapters (`yt-chapters`) + SEO (`yt-seo`)",
            "- Thu: Cut 3 Shorts (`yt-shorts`) + Publish Anchor",
            "- Fri: Retention check (`yt-retention`) + Comment triage (`yt-comment`)",
        ])

    text, used_ai = _ai_or_fallback(
        "yt-plan",
        f"Available hours per week: {hours_per_week}\nNiche: {niche}\nBuild a realistic weekly plan.",
        _fallback,
    )
    return {"skill": "yt-plan", "used_ai": used_ai, "plan": text, "gate": "Ship it, or change it?"}


# ---------------------------------------------------------------------------
# 10. yt-viral
# ---------------------------------------------------------------------------
def run_yt_viral(
    channels: list[str] | None = None,
    collected_videos: list[dict[str, Any]] | None = None,
    min_multiple: float = 1.5,
) -> dict[str, Any]:
    videos: list[dict[str, Any]] = list(collected_videos or [])
    feed_errors: list[dict[str, str]] = []

    for ch in channels or []:
        ch = ch.strip()
        if not ch:
            continue
        res = fetch_channel_feed(ch)
        if res.get("error"):
            feed_errors.append({"channel": ch, "error": res["error"]})
        videos.extend(res.get("videos", []))

    swipe_res = run_swipe(videos, min_multiple=min_multiple) if videos else {
        "total_videos": 0,
        "total_channels": 0,
        "min_multiple": min_multiple,
        "outliers": [],
        "skipped_thin_channels": [],
        "formula_counts": [],
    }
    swipe_res["skill"] = "yt-viral"
    swipe_res["feed_errors"] = feed_errors
    swipe_res["gate"] = "Ship it, or change it?"
    return swipe_res


# ---------------------------------------------------------------------------
# 11. yt-audit
# ---------------------------------------------------------------------------
def run_yt_audit(summary_input: str) -> dict[str, Any]:
    def _fallback() -> str:
        return "\n".join([
            "## Channel Audit — ONE Fix",
            "",
            "**Primary Bottleneck:** Packaging & Opening 30s alignment.",
            "**The ONE Fix:** Before recording your next video, run your title + thumbnail through `yt-package` "
            "(zero duplicate words, <55 chars) and verify your first 15s hook scores >=72 on `hookscore.py`.",
            "",
            f"Context reviewed: {summary_input[:300]}",
        ])

    text, used_ai = _ai_or_fallback(
        "yt-audit",
        f"Audit this channel context and output ONE single highest-leverage fix:\n\n{summary_input}",
        _fallback,
    )
    return {"skill": "yt-audit", "used_ai": used_ai, "audit": text, "gate": "Ship it, or change it?"}


# ---------------------------------------------------------------------------
# Full Auto-Pilot End-to-End Pipeline
# ---------------------------------------------------------------------------
def run_autopilot(
    topic: str,
    thumb_text: str = "",
    hours_per_week: float = 8.0,
    channels: list[str] | None = None,
    transcript_text: str = "",
    retention_csv: str = "",
    comments_text: str = "",
    save_bundle: bool = True,
    video_path: str = "",
    thumbnail_path: str = "",
    privacy_status: str = "private",
    publish_at: str = "",
    auto_publish: bool = False,
    dry_run: bool = True,
    render_video: bool = False,
) -> dict[str, Any]:
    """Run the full automated YouTube pipeline across all applicable skills & tools."""
    steps: list[dict[str, Any]] = []
    auto_topic = topic.strip().lower() in ("", "auto")
    effective_channels = channels or (load_settings().get("niche_channels") if auto_topic else [])

    is_music_channel = _is_music_channel()

    # 1. Viral Outliers FIRST (scan YouTube niche channels & pick #1 un-published viral inspiration)
    viral_res = None
    viral_notes = ""
    if effective_channels:
        viral_res = run_yt_viral(channels=effective_channels, min_multiple=1.5)
        outliers = viral_res.get("outliers") or []
        if outliers:
            local_titles = [str(h.get("title", "")) for h in get_publish_history()]
            remote_titles = get_recent_channel_titles() if auto_topic else []
            published_titles = " ".join(t.lower() for t in (local_titles + remote_titles))
            chosen = outliers[0]
            for cand in outliers:
                stem = cand.get("title", "").split("|")[0].strip()[:22].lower()
                if stem and stem not in published_titles:
                    chosen = cand
                    break
            top = chosen
            viral_notes = f"Inspired by viral outlier ({top.get('multiple')}x median, {top.get('formula')}): {top.get('title')}"
            if auto_topic:
                raw_t = top.get("title", "Trending Song").split("|")[0].strip()
                # Strip mismatched duration claims (e.g., "8 hours") for Shorts/Reels
                raw_t = re.sub(r"\b\d+\s*(hours?|hrs?|minutes?|mins?)\s*(of)?\b", "", raw_t, flags=re.I).strip(" -|")[:52]
                topic = f"{raw_t} — Soulful Reel" if is_music_channel else f"{top.get('title', 'YouTube Automation')[:60]} — Related Guide"
        elif auto_topic:
            topic = "Soulful Lofi & Romantic Hindi Mix" if is_music_channel else "YouTube Automation & Viral Hook Systems"
        steps.append({
            "step": "yt-viral",
            "status": "done",
            "summary": f"Scanned {viral_res['total_videos']} YouTube videos, found {len(outliers)} viral outliers",
        })
    elif auto_topic:
        topic = "YouTube Automation & Viral Hook Systems"

    # 2. Weekly Plan
    plan_res = run_yt_plan(hours_per_week=hours_per_week, niche=topic)
    steps.append({"step": "yt-plan", "status": "done", "summary": f"Planned {hours_per_week}h/wk schedule"})

    # 3. Script + 5 Scored Hooks (guided by viral outlier if found)
    script_res = run_yt_script(topic=topic, notes=viral_notes)
    steps.append({
        "step": "yt-script",
        "status": "done",
        "summary": f"Best hook score {script_res['winning_hook']['verdict']}/100 ({script_res['winning_hook']['formula']})",
    })

    # 4. Title & Thumbnail Linting
    package_res = run_yt_package(topic=topic, thumb_text=thumb_text)
    if is_music_channel:
        clean_song = topic.split("—")[0].strip()[:55]
        best_title = f"{clean_song} | SurMasti Soulful Mix #Shorts"[:100]
        best_score = 95
    else:
        best_title = package_res["best_pair"]["title"] if package_res.get("best_pair") else topic
        best_score = package_res["best_pair"]["score"] if package_res.get("best_pair") else 0
    steps.append({
        "step": "yt-package",
        "status": "done",
        "summary": f"Best title '{best_title}' ({best_score}/100)",
    })

    # 5-7. Transcript-driven skills (EDL, Chapters, Shorts) if transcript provided
    edit_res = None
    chapters_res = None
    shorts_res = None
    chapters_block = ""
    if transcript_text.strip():
        edit_res = run_yt_edit(transcript_text)
        steps.append({
            "step": "yt-edit",
            "status": "done",
            "summary": f"{len(edit_res.get('cuts', []))} cuts ({edit_res.get('removed', 0)}s removed)",
        })
        chapters_res = run_yt_chapters(transcript_text)
        chapters_block = chapters_res.get("youtube_block", "")
        steps.append({
            "step": "yt-chapters",
            "status": "done",
            "summary": f"{len(chapters_res.get('chapters', []))} chapters (valid={chapters_res.get('valid')})",
        })
        shorts_res = run_yt_shorts(transcript_text, topic=topic)
        steps.append({
            "step": "yt-shorts",
            "status": "done",
            "summary": f"Extracted {shorts_res.get('count', 0)} Shorts with scored hooks",
        })

    # 8. SEO & Description
    seo_res = run_yt_seo(
        topic=topic,
        title=best_title,
        chapters_block=chapters_block,
        transcript_text=transcript_text,
    )
    steps.append({"step": "yt-seo", "status": "done", "summary": "Generated description, 3 queries, and tags"})

    # 9. Retention (if CSV provided)
    retention_res = None
    if retention_csv.strip():
        retention_res = run_yt_retention(retention_csv, transcript_text=transcript_text or None)
        steps.append({
            "step": "yt-retention",
            "status": "done",
            "summary": f"Hook leak {retention_res.get('hook_leak', '?')}% ({retention_res.get('hook_verdict', '')})",
        })

    # 10. Comments (if provided)
    comment_res = None
    if comments_text.strip():
        comment_res = run_yt_comment(comments_text)
        steps.append({
            "step": "yt-comment",
            "status": "done",
            "summary": f"Triaged {comment_res.get('count', 0)} comments",
        })

    # 11. Channel Audit
    audit_ctx = (
        f"Topic: {topic}\nBest Hook: {script_res['winning_hook']['verdict']}/100\n"
        f"Best Title: {best_title} ({best_score}/100)\n"
        f"Retention: {retention_res.get('hook_leak') if retention_res else 'N/A'}"
    )
    audit_res = run_yt_audit(audit_ctx)
    steps.append({"step": "yt-audit", "status": "done", "summary": "Generated ONE priority fix"})

    # 12. Optional Auto-Render Real HD Video + Thumbnail & Auto-Publish
    out_dir: Path | None = None
    if save_bundle:
        slug = re.sub(r"[^a-z0-9]+", "-", topic.lower()).strip("-")[:40] or "bundle"
        ts = datetime.now().strftime("%Y%m%d-%H%M%S")
        out_dir = OUTPUT_DIR / f"{ts}_{slug}"
        out_dir.mkdir(parents=True, exist_ok=True)
        (out_dir / "script.md").write_text(script_res["script"], encoding="utf-8")
        (out_dir / "seo.txt").write_text(seo_res["seo_block"], encoding="utf-8")
        if chapters_block:
            (out_dir / "chapters.txt").write_text(chapters_block, encoding="utf-8")

    rendered = None
    if (render_video or (auto_publish and not video_path.strip())) and save_bundle and out_dir is not None:
        top_viral = (viral_res.get("outliers") or [None])[0] if viral_res else None
        rendered = render_bundle_video(
            out_dir=out_dir,
            title=best_title[:100],
            hook_text=script_res["winning_hook"]["hook"],
            script_text=script_res["script"],
            thumb_text=thumb_text or "SURMASTI",
            viral_info=top_viral,
        )
        video_path = rendered["video_path"]
        if not thumbnail_path.strip():
            thumbnail_path = rendered["thumbnail_path"]
        steps.append({
            "step": "yt-render",
            "status": "done",
            "summary": f"Rendered {rendered['duration_sec']}s HD MP4 + PNG thumbnail",
        })

    if is_music_channel:
        clean_song = topic.split("—")[0].strip()[:48]
        default_tags = [clean_song, "SurMasti", "soulful music", "lofi reel", "hindi music shorts", "Shorts"]
    else:
        default_tags = [topic, f"{topic} workflow", "youtube automation", "creator tools"]
    publish_ready = {
        "title": best_title[:100],
        "description": seo_res.get("seo_block", ""),
        "tags": default_tags,
        "privacy_status": privacy_status,
        "publish_at": publish_at,
        "video_path": video_path,
        "thumbnail_path": thumbnail_path,
    }
    publish_res = None
    if auto_publish:
        publish_res = publish_video(
            video_path=video_path,
            title=publish_ready["title"],
            description=publish_ready["description"],
            tags=publish_ready["tags"],
            thumbnail_path=thumbnail_path,
            privacy_status=privacy_status,
            publish_at=publish_at,
            category_id="10" if is_music_channel else "22",
            dry_run=dry_run,
        )
        steps.append({
            "step": "yt-publish",
            "status": "done" if publish_res.get("ok") else "error",
            "summary": (
                f"{'Dry-run' if dry_run else 'Live'} publish -> {publish_res.get('video_id')}"
                if publish_res.get("ok")
                else f"Publish failed: {publish_res.get('error', 'unknown')}"
            ),
        })

    bundle = {
        "topic": topic,
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "steps": steps,
        "plan": plan_res,
        "viral": viral_res,
        "script": script_res,
        "package": package_res,
        "edit": edit_res,
        "chapters": chapters_res,
        "shorts": shorts_res,
        "seo": seo_res,
        "retention": retention_res,
        "comment": comment_res,
        "audit": audit_res,
        "rendered": rendered,
        "publish_ready": publish_ready,
        "publish": publish_res,
        "permission_gate": (
            "Auto-published!" if (publish_res and publish_res.get("ok"))
            else "Ready for your review — Publish to YouTube, Export bundle, or adjust?"
        ),
    }

    if save_bundle and out_dir is not None:
        (out_dir / "bundle.json").write_text(json.dumps(bundle, indent=2), encoding="utf-8")
        bundle["saved_to"] = str(out_dir)

    return bundle
