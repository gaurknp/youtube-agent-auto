"""Automated Music Video Reel (9:16 Shorts) & HD Video Renderer using Pillow + imageio-ffmpeg."""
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
    center_w: int | None = None,
) -> int:
    lines = textwrap.wrap(text.strip(), width=max_chars) or [""]
    cur_y = y
    for line in lines[:5]:
        bbox = draw.textbbox((0, 0), line, font=font)
        lw = bbox[2] - bbox[0]
        lh = bbox[3] - bbox[1]
        draw_x = (center_w - lw) // 2 if center_w else x
        draw.text((draw_x, cur_y), line, font=font, fill=fill)
        cur_y += lh + line_gap
    return cur_y


def render_thumbnail(
    out_path: Path,
    title: str,
    thumb_text: str = "SURMASTI",
    channel_name: str = "SurMasti",
) -> Path:
    """Render a 1280x720 high-contrast YouTube thumbnail PNG."""
    w, h = 1280, 720
    img = _gradient_bg(w, h, (24, 10, 46), (110, 22, 78))
    draw = ImageDraw.Draw(img)

    draw.rectangle([(0, 0), (24, h)], fill=(255, 196, 0))
    draw.rounded_rectangle([(70, 64), (560, 140)], radius=18, fill=(255, 196, 0))

    f_badge = _load_font(40, bold=True)
    f_title = _load_font(64, bold=True)
    f_brand = _load_font(34, bold=True)

    badge = (thumb_text or "SURMASTI").upper()[:24]
    draw.text((96, 78), badge, font=f_badge, fill=(18, 12, 38))
    _draw_wrapped(draw, title, 74, 190, max_chars=24, font=f_title, fill=(255, 255, 255), line_gap=18)
    draw.text((74, 630), f"{channel_name}  •  Music & Reels", font=f_brand, fill=(255, 215, 130))

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(out_path), format="PNG")
    return out_path


def _write_melody_wav(wav_path: Path, duration_sec: float, sample_rate: int = 22050) -> list[float]:
    """Synthesize an Am-F-C-G lofi/romantic chord progression + soft beat, returning per-frame energy."""
    chords = [
        [220.00, 261.63, 329.63, 440.00],  # Am
        [174.61, 220.00, 261.63, 349.23],  # F
        [130.81, 196.00, 261.63, 329.63],  # C
        [196.00, 246.94, 293.66, 392.00],  # G
    ]
    total_samples = int(duration_sec * sample_rate)
    beat_period = 0.5  # 120 BPM
    energies: list[float] = []
    frame_samples = sample_rate // 15  # 15 fps energy buckets

    with wave.open(str(wav_path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        frames = bytearray()
        acc = 0.0
        for n in range(total_samples):
            t = n / sample_rate
            chord_idx = int(t // 3.0) % len(chords)
            freqs = chords[chord_idx]
            # Warm pad + gentle melody shimmer
            pad = sum(math.sin(2.0 * math.pi * f * t) for f in freqs) / len(freqs)
            mel_f = freqs[int(t * 2) % len(freqs)] * 2.0
            mel = 0.25 * math.sin(2.0 * math.pi * mel_f * t) * math.exp(-((t % 0.5) * 4.5))
            # Soft kick on beat
            bt = t % beat_period
            kick = 0.45 * math.sin(2.0 * math.pi * (95.0 - 50.0 * bt) * bt) * math.exp(-bt * 18.0)

            env = min(1.0, t / 0.6) * min(1.0, (duration_sec - t) / 0.8)
            sig = (pad * 0.55 + mel + kick) * max(0.0, env)
            acc += abs(sig)
            if (n + 1) % frame_samples == 0:
                energies.append(min(1.0, acc / frame_samples * 2.2))
                acc = 0.0
            sample = int(max(-32767, min(32767, sig * 14000)))
            frames.extend(struct.pack("<h", sample))
        wf.writeframes(bytes(frames))
    return energies


def render_music_reel(
    out_dir: Path,
    song_title: str,
    mood_lines: list[str] | None = None,
    thumb_text: str = "NEW REEL",
    channel_name: str = "SurMasti",
    audio_path: str = "",
    duration_sec: int = 12,
) -> dict[str, str]:
    """Render a vertical 9:16 (720x1280) animated Music Video Reel / YouTube Short."""
    out_dir.mkdir(parents=True, exist_ok=True)
    thumb_path = render_thumbnail(out_dir / "thumbnail.png", title=song_title, thumb_text=thumb_text, channel_name=channel_name)
    video_path = out_dir / "video.mp4"

    w, h, fps = 720, 1280, 15
    total_frames = duration_sec * fps
    lines = mood_lines or [
        "Feel the Music. Live the Moment.",
        "Har Sur Mein Khushi, Har Pal Mein Masti",
        f"Now Playing: {song_title[:42]}",
        "Like, Share & Subscribe to SurMasti",
    ]

    f_badge = _load_font(28, bold=True)
    f_title = _load_font(44, bold=True)
    f_lyric = _load_font(34, bold=True)
    f_sub = _load_font(24, bold=False)

    ffmpeg_exe = imageio_ffmpeg.get_ffmpeg_exe()

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp = Path(tmpdir)
        wav_path = tmp / "melody.wav"
        energies = _write_melody_wav(wav_path, float(duration_sec))
        audio_input = audio_path if (audio_path and Path(audio_path).is_file()) else str(wav_path)

        for idx in range(total_frames):
            t = idx / fps
            energy = energies[idx] if idx < len(energies) else 0.5
            # Smoothly shifting music-video palette
            c1 = (int(22 + 18 * math.sin(t * 0.7)), int(10 + 10 * math.cos(t * 0.5)), int(52 + 25 * math.sin(t * 0.4)))
            c2 = (int(120 + 40 * math.cos(t * 0.6)), int(22 + 18 * math.sin(t * 0.8)), int(76 + 30 * math.sin(t * 0.5)))
            img = _gradient_bg(w, h, c1, c2)
            draw = ImageDraw.Draw(img)

            # Top #SHORTS / SURMASTI pill
            draw.rounded_rectangle([(200, 75), (520, 128)], radius=24, fill=(255, 196, 0))
            draw.text((242, 86), f"{channel_name.upper()}  •  REEL", font=f_badge, fill=(20, 12, 38))

            # Pulsing vinyl / music disc centerpiece
            cx, cy = w // 2, 430
            pulse = int(18 * energy + 8 * math.sin(t * 4.0))
            r_outer = 165 + pulse
            draw.ellipse([(cx - r_outer, cy - r_outer), (cx + r_outer, cy + r_outer)], outline=(255, 196, 0), width=5)
            draw.ellipse([(cx - 140, cy - 140), (cx + 140, cy + 140)], fill=(18, 14, 34), outline=(220, 140, 255), width=3)
            # Rotating vinyl groove dot
            ang = t * 2.2
            gx, gy = int(cx + 95 * math.cos(ang)), int(cy + 95 * math.sin(ang))
            draw.ellipse([(gx - 10, gy - 10), (gx + 10, gy + 10)], fill=(255, 196, 0))
            draw.ellipse([(cx - 32, cy - 32), (cx + 32, cy + 32)], fill=(255, 196, 0))
            draw.text((cx - 12, cy - 18), "♪", font=f_title, fill=(18, 12, 38))

            # Song Title
            _draw_wrapped(draw, song_title, 48, 650, max_chars=24, font=f_title, fill=(255, 255, 255), line_gap=10, center_w=w)

            # Rotating Lyric / Mood Line
            lyric = lines[int(t // 3.0) % len(lines)]
            _draw_wrapped(draw, lyric, 56, 860, max_chars=30, font=f_lyric, fill=(255, 215, 130), line_gap=8, center_w=w)

            # 24-bar animated music equalizer
            num_bars = 24
            bar_w = 16
            gap = 8
            start_x = (w - (num_bars * (bar_w + gap) - gap)) // 2
            base_y = 1140
            for b in range(num_bars):
                wave_h = 26 + int((110 * energy + 45) * abs(math.sin(t * 5.5 + b * 0.45)))
                bx = start_x + b * (bar_w + gap)
                color = (255, 196, 0) if b % 2 == 0 else (232, 121, 249)
                draw.rounded_rectangle([(bx, base_y - wave_h), (bx + bar_w, base_y)], radius=6, fill=color)

            # Progress bar
            prog = int(w * ((idx + 1) / total_frames))
            draw.rectangle([(0, h - 10), (w, h)], fill=(40, 28, 60))
            draw.rectangle([(0, h - 10), (prog, h)], fill=(255, 196, 0))
            draw.text((220, 1185), "#Shorts  #SurMasti  #Music", font=f_sub, fill=(210, 200, 235))

            img.save(str(tmp / f"frame_{idx:04d}.png"), format="PNG")

        cmd = [
            ffmpeg_exe, "-y",
            "-framerate", str(fps),
            "-i", str(tmp / "frame_%04d.png"),
            "-i", audio_input,
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-r", "24",
            "-c:a", "aac", "-b:a", "128k",
            "-shortest",
            str(video_path),
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=120)
        if proc.returncode != 0 or not video_path.is_file():
            raise RuntimeError(f"ffmpeg reel render failed: {proc.stderr[-300:]}")

    return {
        "video_path": str(video_path),
        "thumbnail_path": str(thumb_path),
        "duration_sec": str(duration_sec),
        "format": "9:16_reel",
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
    """Render a real 9:16 Music Reel for music channels, or 16:9 HD video."""
    mood_lines = [
        hook_text[:80] if hook_text else "Feel the Music. Live the Moment.",
        "Har Sur Mein Khushi, Har Pal Mein Masti",
        f"Inspired by: {viral_info.get('title', title)[:45]}" if viral_info else f"SurMasti  •  {title[:40]}",
        "Like, Share & Subscribe to SurMasti ♪",
    ]
    return render_music_reel(
        out_dir=out_dir,
        song_title=title,
        mood_lines=mood_lines,
        thumb_text=thumb_text or "NEW REEL",
        channel_name="SurMasti",
    )
