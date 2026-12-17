"""Automated Scenic 9:16 Music Video Reel & Thumbnail Renderer using Pillow + imageio-ffmpeg."""
from __future__ import annotations

import hashlib
import math
import struct
import subprocess
import tempfile
import textwrap
import wave
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont, ImageOps
import imageio_ffmpeg

ROOT_DIR = Path(__file__).resolve().parent.parent
BACKGROUNDS_DIR = ROOT_DIR / "assets" / "backgrounds"


def _load_font(size: int, bold: bool = False) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    candidates = [
        "C:/Windows/Fonts/segoeuib.ttf" if bold else "C:/Windows/Fonts/segoeui.ttf",
        "C:/Windows/Fonts/arialbd.ttf" if bold else "C:/Windows/Fonts/arial.ttf",
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    ]
    for p in candidates:
        if Path(p).is_file():
            try:
                return ImageFont.truetype(p, size)
            except Exception:
                pass
    return ImageFont.load_default()


def _gradient_bg(w: int, h: int, top_rgb: tuple[int, int, int], bot_rgb: tuple[int, int, int]) -> Image.Image:
    img = Image.new("RGB", (w, h))
    draw = ImageDraw.Draw(img)
    for y in range(h):
        t = y / max(1, h - 1)
        r = int(top_rgb[0] + (bot_rgb[0] - top_rgb[0]) * t)
        g = int(top_rgb[1] + (bot_rgb[1] - top_rgb[1]) * t)
        b = int(top_rgb[2] + (bot_rgb[2] - top_rgb[2]) * t)
        draw.line([(0, y), (w, y)], fill=(r, g, b))
    return img


def _find_scenic_backgrounds() -> list[Path]:
    if not BACKGROUNDS_DIR.is_dir():
        return []
    return sorted(
        p for p in BACKGROUNDS_DIR.iterdir()
        if p.is_file() and p.suffix.lower() in {".jpg", ".jpeg", ".png", ".webp"}
    )


def _pick_scenes(bgs: list[Path], seed_text: str, count: int = 3) -> list[Path]:
    if not bgs:
        return []
    h = int(hashlib.sha256(seed_text.encode("utf-8")).hexdigest()[:8], 16)
    ordered = [bgs[(h + i) % len(bgs)] for i in range(len(bgs))]
    # Deduplicate while preserving rotated order
    seen: set[Path] = set()
    unique: list[Path] = []
    for p in ordered:
        if p not in seen:
            seen.add(p)
            unique.append(p)
    return unique[:count]


def render_thumbnail(
    out_path: Path,
    title: str,
    thumb_text: str = "SURMASTI",
    channel_name: str = "SurMasti",
) -> Path:
    """Render a 1280x720 scenic YouTube thumbnail PNG."""
    w, h = 1280, 720
    bgs = _pick_scenes(_find_scenic_backgrounds(), title, count=1)
    if bgs:
        base = ImageOps.fit(Image.open(bgs[0]).convert("RGB"), (w, h), method=Image.Resampling.LANCZOS)
        # Subtle dark bottom gradient for readability
        overlay = Image.new("RGBA", (w, h), (0, 0, 0, 0))
        odraw = ImageDraw.Draw(overlay)
        for y in range(h // 2, h):
            alpha = int(175 * ((y - h // 2) / (h // 2)))
            odraw.line([(0, y), (w, y)], fill=(10, 12, 24, alpha))
        img = Image.alpha_composite(base.convert("RGBA"), overlay).convert("RGB")
    else:
        img = _gradient_bg(w, h, (24, 10, 46), (110, 22, 78))

    draw = ImageDraw.Draw(img)
    f_badge = _load_font(34, bold=True)
    f_title = _load_font(54, bold=True)

    badge = (thumb_text or "SURMASTI").upper()[:22]
    draw.rounded_rectangle([(56, 48), (380, 108)], radius=14, fill=(255, 196, 0))
    draw.text((78, 58), badge, font=f_badge, fill=(18, 12, 38))

    lines = textwrap.wrap(title.strip(), width=32)[:2]
    cur_y = 540
    for line in lines:
        draw.text((58, cur_y + 2), line, font=f_title, fill=(0, 0, 0))
        draw.text((56, cur_y), line, font=f_title, fill=(255, 255, 255))
        cur_y += 66

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(out_path), format="PNG")
    return out_path


def _write_melody_wav(wav_path: Path, duration_sec: float, seed_text: str = "", sample_rate: int = 22050) -> None:
    """Synthesize a warm lofi/romantic chord progression + gentle beat in a unique key per title."""
    progressions = [
        [[220.00, 261.63, 329.63, 440.00], [174.61, 220.00, 261.63, 349.23], [130.81, 196.00, 261.63, 329.63], [196.00, 246.94, 293.66, 392.00]],  # Am-F-C-G
        [[293.66, 349.23, 440.00, 523.25], [220.00, 261.63, 329.63, 440.00], [233.08, 293.66, 349.23, 466.16], [261.63, 329.63, 392.00, 523.25]],  # Dm-Am-Bb-C
        [[164.81, 196.00, 246.94, 329.63], [130.81, 164.81, 196.00, 261.63], [196.00, 246.94, 293.66, 392.00], [146.83, 185.00, 220.00, 293.66]],  # Em-C-G-D
    ]
    h = int(hashlib.sha256((seed_text or "default").encode("utf-8")).hexdigest()[:8], 16)
    chords = progressions[h % len(progressions)]
    total_samples = int(duration_sec * sample_rate)
    beat_period = 0.5
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for n in range(total_samples):
            t = n / sample_rate
            freqs = chords[int(t // 3.5) % len(chords)]
            pad = sum(math.sin(2.0 * math.pi * f * t) for f in freqs) / len(freqs)
            mel_f = freqs[int(t * 2) % len(freqs)] * 2.0
            mel = 0.25 * math.sin(2.0 * math.pi * mel_f * t) * math.exp(-((t % 0.5) * 4.5))
            bt = t % beat_period
            kick = 0.42 * math.sin(2.0 * math.pi * (95.0 - 50.0 * bt) * bt) * math.exp(-bt * 18.0)
            env = min(1.0, t / 0.6) * min(1.0, (duration_sec - t) / 0.8)
            sig = (pad * 0.55 + mel + kick) * max(0.0, env)
            sample = int(max(-32767, min(32767, sig * 14000)))
            frames.extend(struct.pack("<h", sample))
        wf.writeframes(bytes(frames))


def render_music_reel(
    out_dir: Path,
    song_title: str,
    mood_lines: list[str] | None = None,
    thumb_text: str = "SURMASTI",
    channel_name: str = "SurMasti",
    audio_path: str = "",
    duration_sec: int = 14,
) -> dict[str, str]:
    """Render a vertical 9:16 (720x1280, 30fps) scenic cinematic Music Reel / YouTube Short."""
    out_dir.mkdir(parents=True, exist_ok=True)
    thumb_path = render_thumbnail(out_dir / "thumbnail.png", title=song_title, thumb_text=thumb_text, channel_name=channel_name)
    video_path = out_dir / "video.mp4"

    w, h, fps = 720, 1280, 30
    bgs = _pick_scenes(_find_scenic_backgrounds(), song_title, count=3)
    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        wav_path = tmp / "melody.wav"
        _write_melody_wav(wav_path, float(duration_sec), seed_text=song_title)
        audio_input = audio_path if (audio_path and Path(audio_path).is_file()) else str(wav_path)

        # Prepare clean 720x1280 scenic clips with smooth Ken Burns zoompan via ffmpeg
        if bgs:
            clip_paths: list[Path] = []
            n_scenes = min(len(bgs), 3)
            sec_per_scene = max(4, math.ceil(duration_sec / n_scenes) + 1)
            frames_per_scene = sec_per_scene * fps
            for i, bg in enumerate(bgs[:n_scenes]):
                # Upscale slightly so zoompan is razor sharp
                prepped = tmp / f"scene_prep_{i}.png"
                fitted = ImageOps.fit(Image.open(bg).convert("RGB"), (1080, 1920), method=Image.Resampling.LANCZOS)
                fitted.save(str(prepped), format="PNG")

                clip_out = tmp / f"clip_{i}.mp4"
                # Alternate gentle zoom-in and gentle zoom-out
                zoom_expr = (
                    "min(zoom+0.0008,1.12)" if i % 2 == 0
                    else "if(lte(zoom,1.0),1.12,max(1.001,zoom-0.0008))"
                )
                vf = (
                    f"zoompan=z='{zoom_expr}':x='iw/2-(iw/zoom/2)':y='ih/2-(ih/zoom/2)'"
                    f":d={frames_per_scene}:s={w}x{h}:fps={fps},format=yuv420p"
                )
                p = subprocess.run(
                    [ffmpeg_exe, "-y", "-loop", "1", "-i", str(prepped), "-vf", vf, "-t", str(sec_per_scene), "-c:v", "libx264", str(clip_out)],
                    capture_output=True, text=True, timeout=120,
                )
                if p.returncode != 0:
                    raise RuntimeError(f"ffmpeg clip render failed: {p.stderr[-300:]}")
                clip_paths.append(clip_out)

            # Crossfade clips together + mix melodic stereo audio
            if len(clip_paths) == 1:
                cmd = [
                    ffmpeg_exe, "-y",
                    "-i", str(clip_paths[0]), "-i", audio_input,
                    "-t", str(duration_sec),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "128k", "-ac", "2",
                    "-shortest", str(video_path),
                ]
            else:
                inputs = []
                for cp in clip_paths:
                    inputs.extend(["-i", str(cp)])
                inputs.extend(["-i", audio_input])
                fade = 0.8
                offset1 = sec_per_scene - fade
                if len(clip_paths) == 2:
                    fc = f"[0:v][1:v]xfade=transition=fade:duration={fade}:offset={offset1},format=yuv420p[v]"
                else:
                    offset2 = (sec_per_scene * 2) - (fade * 2)
                    fc = (
                        f"[0:v][1:v]xfade=transition=fade:duration={fade}:offset={offset1}[v01];"
                        f"[v01][2:v]xfade=transition=fade:duration={fade}:offset={offset2},format=yuv420p[v]"
                    )
                audio_idx = len(clip_paths)
                cmd = [
                    ffmpeg_exe, "-y", *inputs,
                    "-filter_complex", fc,
                    "-map", "[v]", "-map", f"{audio_idx}:a",
                    "-t", str(duration_sec),
                    "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-c:a", "aac", "-b:a", "128k", "-ac", "2",
                    "-shortest", str(video_path),
                ]
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
            if proc.returncode != 0 or not video_path.is_file():
                raise RuntimeError(f"ffmpeg xfade failed: {proc.stderr[-300:]}")
        else:
            # Fallback if no backgrounds exist
            bg_img = _gradient_bg(w, h, (20, 14, 42), (76, 26, 86))
            bg_png = tmp / "fallback.png"
            bg_img.save(str(bg_png), format="PNG")
            proc = subprocess.run(
                [
                    ffmpeg_exe, "-y", "-loop", "1", "-i", str(bg_png), "-i", audio_input,
                    "-t", str(duration_sec), "-c:v", "libx264", "-pix_fmt", "yuv420p",
                    "-r", str(fps), "-c:a", "aac", "-b:a", "128k", "-ac", "2", "-shortest", str(video_path),
                ],
                capture_output=True, text=True, timeout=120,
            )
            if proc.returncode != 0 or not video_path.is_file():
                raise RuntimeError(f"ffmpeg fallback failed: {proc.stderr[-300:]}")

    return {
        "video_path": str(video_path),
        "thumbnail_path": str(thumb_path),
        "duration_sec": str(duration_sec),
        "format": "9:16_scenic_reel",
        "scenes_used": str(len(bgs[:3])),
    }


def render_bundle_video(
    out_dir: Path,
    title: str,
    hook_text: str,
    script_text: str,
    thumb_text: str = "SURMASTI",
    viral_info: dict[str, Any] | None = None,
    sec_per_slide: int = 4,
) -> dict[str, str]:
    """Render a real 9:16 scenic Music Reel + thumbnail for the bundle."""
    return render_music_reel(
        out_dir=out_dir,
        song_title=title,
        thumb_text=thumb_text or "SURMASTI",
        channel_name="SurMasti",
    )
