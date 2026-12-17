"""Direct Python wrappers around the 6 open-source youtube-agent-skill tools."""
from __future__ import annotations

import importlib.util
import json
import os
import statistics
import sys
import tempfile
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parent.parent
SKILLS_DIR = ROOT_DIR / "skills"


def _load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, str(path))
    if spec is None or spec.loader is None:
        raise ImportError(f"Cannot load {name} from {path}")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


# Ensure yt-edit is importable for chapters.py and retention.py
_yt_edit_dir = str(SKILLS_DIR / "yt-edit")
if _yt_edit_dir not in sys.path:
    sys.path.insert(0, _yt_edit_dir)

hookscore_mod = _load_module("yt_hookscore", SKILLS_DIR / "yt-script" / "hookscore.py")
title_mod = _load_module("yt_title", SKILLS_DIR / "yt-package" / "title.py")
deadair_mod = _load_module("yt_deadair", SKILLS_DIR / "yt-edit" / "deadair.py")
chapters_mod = _load_module("yt_chapters", SKILLS_DIR / "yt-chapters" / "chapters.py")
retention_mod = _load_module("yt_retention", SKILLS_DIR / "yt-retention" / "retention.py")
swipe_mod = _load_module("yt_swipe", SKILLS_DIR / "yt-viral" / "swipe.py")


def get_hook_formulas() -> list[dict[str, Any]]:
    """Return the 21 hook formulas from skills/yt-script/hooks.json."""
    return list(hookscore_mod.FORMULAS)


def run_hookscore(hooks: list[str]) -> list[dict[str, Any]]:
    """Score one or more hooks using hookscore.py's 5-property panel."""
    results = []
    for raw in hooks:
        t = raw.strip()
        if not t:
            continue
        parts, verdict, name, hits = hookscore_mod.score(t)
        low = min(parts, key=parts.get)
        results.append({
            "hook": t,
            "properties": parts,
            "verdict": verdict,
            "band": hookscore_mod.band(verdict),
            "formula": name,
            "matched": hits,
            "weakest": low,
            "fix": hookscore_mod.FIX[low],
        })
    results.sort(key=lambda r: -r["verdict"])
    return results


def run_title_lint(titles: list[str], thumb: str | None = None) -> list[dict[str, Any]]:
    """Lint one or more title + thumbnail pairings using title.py."""
    rows = []
    for raw in titles:
        t = raw.strip()
        if not t:
            continue
        res = title_mod.check(t, thumb.strip() if thumb else None)
        res["issues"] = [{"kind": k, "message": m} for k, m in res["issues"]]
        rows.append(res)
    rows.sort(key=lambda r: -r["score"])
    return rows


def _write_temp(content: str, suffix: str) -> str:
    fd, path = tempfile.mkstemp(suffix=suffix)
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(content)
    return path


def run_deadair(transcript_text: str, floor: float = 0.45, ext: str = ".srt") -> dict[str, Any]:
    """Run deadair.py logic on an SRT/VTT/Whisper-JSON string."""
    tmp = _write_temp(transcript_text, ext if ext.startswith(".") else f".{ext}")
    try:
        cues = deadair_mod.load(tmp)
        if not cues:
            return {"error": "No cues found. Provide valid .srt, .vtt, or Whisper .json."}
        dur = cues[-1][1]
        cuts = []
        for i, (s, e, t) in enumerate(cues):
            if deadair_mod.FILLER_ONLY.match(t):
                cuts.append({"kind": "FILLER", "start": round(s, 3), "end": round(e, 3), "why": t.strip()[:48]})
            if i:
                gap = s - cues[i - 1][1]
                if gap > floor:
                    keep = floor / 2
                    cuts.append({
                        "kind": "DEAD",
                        "start": round(cues[i - 1][1] + keep, 3),
                        "end": round(s - keep, 3),
                        "why": f"{gap:.2f}s gap",
                    })
            if t.strip() and not deadair_mod.FILLER_ONLY.match(t):
                j = i - 1
                while j >= 0 and (deadair_mod.FILLER_ONLY.match(cues[j][2]) or not cues[j][2].strip()):
                    j -= 1
                if j >= 0:
                    a1 = deadair_mod.norm(cues[j][2])[:5]
                    b1 = deadair_mod.norm(t)[:5]
                    if len(a1) >= 3 and a1 == b1:
                        cuts.append({
                            "kind": "REPEAT",
                            "start": round(cues[j][0], 3),
                            "end": round(cues[j][1], 3),
                            "why": f'restart of "{" ".join(a1)}"',
                        })
        cuts = [c for c in cuts if c["end"] > c["start"]]
        cuts.sort(key=lambda c: c["start"])
        removed = sum(c["end"] - c["start"] for c in cuts)
        return {
            "duration": round(dur, 2),
            "cue_count": len(cues),
            "floor": floor,
            "cuts": cuts,
            "removed": round(removed, 2),
            "out_duration": round(dur - removed, 2),
            "pct_shorter": round((removed / dur * 100) if dur else 0.0, 1),
            "cues": [{"start": round(s, 2), "end": round(e, 2), "text": t} for s, e, t in cues],
        }
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def run_chapters(transcript_text: str, target: int = 7, ext: str = ".srt") -> dict[str, Any]:
    """Run chapters.py logic on an SRT/VTT/Whisper-JSON string."""
    tmp = _write_temp(transcript_text, ext if ext.startswith(".") else f".{ext}")
    try:
        cues = deadair_mod.load(tmp)
        if len(cues) < 6:
            return {"error": "Too few cues to generate chapters (need at least 6 cues)."}
        dur = cues[-1][1]
        cand = []
        for i in range(1, len(cues)):
            gap = cues[i][0] - cues[i - 1][1]
            before = " ".join(c[2] for c in cues[max(0, i - 12):i])
            after = " ".join(c[2] for c in cues[i:i + 12])
            kb, ka = chapters_mod.keywords(before), chapters_mod.keywords(after)
            shift = 1 - (len(kb & ka) / len(kb | ka)) if (kb | ka) else 0
            cand.append((gap * 1.6 + shift * 3.2, cues[i][0], i))
        cand.sort(reverse=True)
        picked, MIN = [0.0], 10.0
        for _, t, _ in cand:
            if len(picked) >= target:
                break
            if all(abs(t - p) >= MIN for p in picked) and dur - t >= MIN:
                picked.append(t)
        picked.sort()
        chapters = []
        for n, t in enumerate(picked):
            end = picked[n + 1] if n + 1 < len(picked) else dur
            text = " ".join(c[2] for c in cues if c[0] >= t and c[1] <= end)
            kw = list(chapters_mod.keywords(text))
            kw.sort(key=lambda w: -text.lower().count(w))
            title = " ".join(w.capitalize() for w in kw[:3]) or "Section"
            chapters.append({
                "start": round(t, 2),
                "label": chapters_mod.mmss(t),
                "draft_title": title,
                "seconds": round(end - t, 2),
                "excerpt": text[:180],
            })
        ok = len(chapters) >= 3 and chapters[0]["start"] == 0 and all(c["seconds"] >= MIN for c in chapters)
        return {
            "valid": ok,
            "chapters": chapters,
            "youtube_block": "\n".join(f"{c['label']} {c['draft_title']}" for c in chapters),
        }
    finally:
        if os.path.exists(tmp):
            os.remove(tmp)


def run_retention(
    csv_text: str,
    transcript_text: str | None = None,
    duration: float | None = None,
    ext: str = ".srt",
) -> dict[str, Any]:
    """Run retention.py logic on a YouTube Studio audience-retention CSV string."""
    tmp_csv = _write_temp(csv_text, ".csv")
    tmp_tr = _write_temp(transcript_text, ext) if transcript_text and transcript_text.strip() else None
    try:
        rows = retention_mod.load_csv(tmp_csv)
        if len(rows) < 8:
            return {"error": "Could not read at least 8 numeric data points from that CSV."}
        xs = [r[0] for r in rows]
        ys = [r[1] for r in rows]
        pct_axis = max(xs) <= 100.5
        dur = duration

        def at(x):
            return (x / 100.0 * dur) if (pct_axis and dur) else x

        start = ys[0] or 100.0
        cutoff = 30.0 if not pct_axis else (30.0 / dur * 100 if dur else 10.0)
        hook_end = min((y for x, y in rows if x <= cutoff), default=start)
        hook_leak = start - hook_end

        drops = []
        for i in range(1, len(rows)):
            d = ys[i - 1] - ys[i]
            span = xs[i] - xs[i - 1] or 1
            drops.append((d / span, xs[i - 1], xs[i], d))
        drops.sort(reverse=True)
        cliffs = [
            {
                "from": round(a1, 2),
                "to": round(b1, 2),
                "lost": round(d, 2),
                "at_seconds": round(at(a1), 1) if (not pct_axis or dur) else None,
            }
            for _, a1, b1, d in drops[:5]
            if d > 0.8
        ]
        mid = [d for d, x0, _, _ in drops if x0 > cutoff]
        slide = sum(mid) / len(mid) if mid else 0.0

        said = {}
        if tmp_tr:
            cues = deadair_mod.load(tmp_tr)
            for c in cliffs:
                if c["at_seconds"] is None:
                    continue
                t = c["at_seconds"]
                near = [q[2] for q in cues if q[0] <= t + 4 and q[1] >= t - 4]
                said[str(c["from"])] = " ".join(near)[:140]

        verdict = "healthy" if hook_leak < 25 else "leaking" if hook_leak < 40 else "severe"
        return {
            "points": len(rows),
            "start": round(start, 2),
            "end": round(ys[-1], 2),
            "hook_leak": round(hook_leak, 2),
            "hook_verdict": verdict,
            "cliffs": cliffs,
            "slide_per_unit": round(slide, 3),
            "said": said,
        }
    finally:
        if os.path.exists(tmp_csv):
            os.remove(tmp_csv)
        if tmp_tr and os.path.exists(tmp_tr):
            os.remove(tmp_tr)


def run_swipe(videos: list[dict[str, Any]], min_multiple: float = 1.5) -> dict[str, Any]:
    """Run swipe.py logic on a list of collected video dicts."""
    by: dict[str, list[dict[str, Any]]] = {}
    for r in videos:
        by.setdefault(r.get("channel", "?"), []).append(r)

    out, thin = [], []
    for ch, vids in by.items():
        views = [float(v.get("views", 0) or 0) for v in vids]
        med = statistics.median(views) if views else 0
        if len(vids) < 4:
            thin.append({"channel": ch, "count": len(vids)})
            continue
        for v in vids:
            vw = float(v.get("views", 0) or 0)
            m = (vw / med) if med else 0.0
            out.append({
                "channel": ch,
                "title": v.get("title", ""),
                "views": int(vw),
                "median": int(med),
                "multiple": round(m, 2),
                "formula": swipe_mod.classify(v.get("title", "")),
                "url": v.get("url", ""),
                "published": v.get("published", ""),
            })

    outliers = [r for r in out if r["multiple"] >= min_multiple]
    outliers.sort(key=lambda r: -r["multiple"])
    formula_counts: dict[str, int] = {}
    for r in outliers:
        formula_counts[r["formula"]] = formula_counts.get(r["formula"], 0) + 1

    return {
        "total_videos": len(videos),
        "total_channels": len(by),
        "min_multiple": min_multiple,
        "outliers": outliers,
        "skipped_thin_channels": thin,
        "formula_counts": sorted(
            [{"formula": k, "count": v} for k, v in formula_counts.items()],
            key=lambda x: -x["count"],
        ),
    }
