"""Automated HD Video (.mp4) & Thumbnail (.png) renderer using Pillow + imageio-ffmpeg."""
from __future__ import annotations

import math
import re
import struct
import subprocess
import tempfile
import textwrap
import wave
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont
import imageio_ffmpeg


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


def _draw_wrapped(
    draw: ImageDraw.ImageDraw,
    text: str,
    x: int,
    y: int,
    max_chars: int,
    font: Any,
    fill: tuple[int, int, int],
    line_gap: int = 12,
) -> int:
    lines = textwrap.wrap(text.strip(), width=max_chars) or [""]
    cur_y = y
    for line in lines[:6]:
        draw.text((x, cur_y), line, font=font, fill=fill)
        bbox = draw.textbbox((x, cur_y), line, font=font)
        cur_y += (bbox[3] - bbox[1]) + line_gap
    return cur_y


def render_thumbnail(
    out_path: Path,
    title: str,
    thumb_text: str = "TRENDING NOW",
    channel_name: str = "SurMasti",
) -> Path:
    """Render a 1280x720 high-contrast YouTube thumbnail PNG."""
    w, h = 1280, 720
    img = _gradient_bg(w, h, (18, 12, 38), (62, 18, 84))
    draw = ImageDraw.Draw(img)

    # Accent glow bar
    draw.rectangle([(0, 0), (24, h)], fill=(255, 196, 0))
    draw.rounded_rectangle([(70, 64), (560, 140)], radius=18, fill=(255, 196, 0))

    f_badge = _load_font(40, bold=True)
    f_title = _load_font(68, bold=True)
    f_brand = _load_font(34, bold=True)

    badge = (thumb_text or "TRENDING NOW").upper()[:24]
    draw.text((96, 78), badge, font=f_badge, fill=(18, 12, 38))
    _draw_wrapped(draw, title, 74, 190, max_chars=24, font=f_title, fill=(255, 255, 255), line_gap=18)
    draw.text((74, 630), f"{channel_name}  •  Automated Studio", font=f_brand, fill=(220, 200, 255))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(out_path), format="PNG")
    return out_path


def _write_ambient_wav(wav_path: Path, duration_sec: float, sample_rate: int = 22050) -> None:
    """Generate a warm ambient harmonic chord WAV track (pure stdlib)."""
    total_samples = int(duration_sec * sample_rate)
    freqs = [220.0, 277.18, 329.63, 440.0]  # A major warm pad
    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        for n in range(total_samples):
            t = n / sample_rate
            env = min(1.0, t / 0.8) * min(1.0, (duration_sec - t) / 0.8)
            val = sum(math.sin(2.0 * math.pi * f * t) for f in freqs) / len(freqs)
            sample = int(max(-32767, min(32767, val * 7000 * max(0.0, env))))
            frames.extend(struct.pack("<h", sample))
        wf.writeframes(bytes(frames))


def _extract_slides(
    title: str,
    hook_text: str,
    script_text: str,
    viral_info: dict[str, Any] | None,
) -> list[tuple[str, str]]:
    slides: list[tuple[str, str]] = [
        ("VIRAL HOOK", hook_text or title),
    ]
    if viral_info:
        slides.append((
            f"TRENDING ON {viral_info.get('channel', 'YOUTUBE').upper()}",
            f"{viral_info.get('title', '')} ({viral_info.get('multiple', '')}x views)",
        ))
    # Parse [0:15 - 0:45] BEAT blocks from script
    blocks = re.split(r"\n(?=\[\d+:\d+)", script_text.strip())
    for blk in blocks[1:4]:
        lines = [l.strip() for l in blk.splitlines() if l.strip() and not l.strip().startswith("[ON SCREEN")]
        if lines:
            header = lines[0].strip("[]")[:48]
            body = " ".join(lines[1:]).strip('"')[:180] or header
            slides.append((header, body))
    slides.append(("SUBSCRIBE TO SURMASTI", f"{title} — Full breakdown & links in description!"))
    return slides


def render_bundle_video(
    out_dir: Path,
    title: str,
    hook_text: str,
    script_text: str,
    thumb_text: str = "SURMASTI",
    viral_info: dict[str, Any] | None = None,
    sec_per_slide: int = 4,
) -> dict[str, str]:
    """Render a real 1280x720 MP4 video + thumbnail PNG for the bundle."""
    out_dir.mkdir(parents=True, exist_ok=True)
    thumb_path = render_thumbnail(out_dir / "thumbnail.png", title=title, thumb_text=thumb_text)
    video_path = out_dir / "video.mp4"

    slides = _extract_slides(title, hook_text, script_text, viral_info)
    total_sec = len(slides) * sec_per_slide
    w, h = 1280, 720

    f_tag = _load_font(30, bold=True)
    f_main = _load_font(52, bold=True)
    f_sub = _load_font(28, bold=False)

    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        wav_path = tmp / "audio.wav"
        _write_ambient_wav(wav_path, float(total_sec))

        concat_lines = []
        for idx, (tag, body) in enumerate(slides):
            img = _gradient_bg(w, h, (14, 18, 36), (44, 22, 72))
            draw = ImageDraw.Draw(img)
            # Progress bar at bottom
            prog_w = int(w * ((idx + 1) / len(slides)))
            draw.rectangle([(0, h - 14), (w, h)], fill=(40, 40, 60))
            draw.rectangle([(0, h - 14), (prog_w, h)], fill=(255, 196, 0))

            # Tag pill
            draw.rounded_rectangle([(80, 90), (620, 150)], radius=14, fill=(255, 196, 0))
            draw.text((104, 104), tag[:34], font=f_tag, fill=(18, 12, 38))

            # Main slide text
            _draw_wrapped(draw, body, 80, 210, max_chars=34, font=f_main, fill=(248, 250, 252), line_gap=16)

            # Footer
            draw.text((80, 625), f"SurMasti  •  Slide {idx + 1}/{len(slides)}  •  {title[:48]}", font=f_sub, fill=(180, 190, 220))

            slide_png = tmp / f"slide_{idx:02d}.png"
            img.save(str(slide_png), format="PNG")
            concat_lines.append(f"file '{slide_png.as_posix()}'")
            concat_lines.append(f"duration {sec_per_slide}")

        concat_lines.append(f"file '{(tmp / f'slide_{len(slides)-1:02d}.png').as_posix()}'")
        concat_file = tmp / "slides.txt"
        concat_file.write_text("\n".join(concat_lines), encoding="utf-8")

        cmd = [
            ffmpeg_exe, "-y",
            "-f", "concat", "-safe", "0", "-i", str(concat_file),
            "-i", str(wav_path),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "24",
            "-c:a", "aac", "-b:a", "128k",
            "-shortest",
            str(video_path),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if proc.returncode != 0 or not video_path.is_file():
            raise RuntimeError(f"ffmpeg render failed: {proc.stderr[-300:]}")

    return {
        "video_path": str(video_path),
        "thumbnail_path": str(thumb_path),
        "duration_sec": str(total_sec),
    }
