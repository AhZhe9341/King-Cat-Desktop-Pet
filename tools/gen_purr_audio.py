"""Synthesize a soft, warm, laptop-audible low-frequency cat purr loop WAV using Python stdlib only.

Usage:
    python tools/gen_purr_audio.py --output assets/audio/purr_loop.wav
"""
from __future__ import annotations

import argparse
import math
import os
import sys
import random
import struct
import wave


def generate_purr_wav(
    output_path: str,
    duration_sec: float = 4.0,
    sample_rate: int = 22050,
    peak_gain: float = 0.65,
) -> str:
    """Generate a seamless 16-bit mono PCM WAV with 26Hz purr pulse over warm 104-234Hz chest resonance."""
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    total_samples = max(1, int(round(duration_sec * sample_rate)))

    breath_cycles = max(1, int(round(duration_sec / 2.0)))
    purr_hz = 26.0
    c1 = max(1, int(round(duration_sec * purr_hz)))         # 26 Hz fundamental
    c2 = max(1, int(round(duration_sec * purr_hz * 2.0)))   # 52 Hz
    c4 = max(1, int(round(duration_sec * purr_hz * 4.0)))   # 104 Hz (warm chest)
    c5 = max(1, int(round(duration_sec * purr_hz * 5.0)))   # 130 Hz (laptop-audible warmth)
    c6 = max(1, int(round(duration_sec * purr_hz * 6.0)))   # 156 Hz
    c8 = max(1, int(round(duration_sec * purr_hz * 8.0)))   # 208 Hz (soft throat rattle)

    rng = random.Random(42)
    lp1 = 0.0
    lp2 = 0.0
    raw = []

    for i in range(total_samples):
        u = i / float(total_samples)
        # Organic inhale / exhale breathing swell
        breath = 0.52 + 0.48 * (0.5 - 0.5 * math.cos(math.tau * breath_cycles * u))

        # 26 Hz feline vocal-fold flutter envelope (amplitude modulation)
        flutter = 0.45 + 0.55 * (0.5 + 0.5 * math.sin(math.tau * c1 * u)) ** 1.4

        # Sub-bass body + warm laptop-audible chest resonance
        sub_body = 0.35 * math.sin(math.tau * c1 * u) + 0.30 * math.sin(math.tau * c2 * u + 0.3)
        chest = (
            0.52 * math.sin(math.tau * c4 * u + 0.2)
            + 0.44 * math.sin(math.tau * c5 * u + 0.8)
            + 0.28 * math.sin(math.tau * c6 * u + 1.4)
            + 0.14 * math.sin(math.tau * c8 * u + 2.1)
        ) * flutter

        # Soft filtered breath air texture gated by the 26 Hz flutter
        white = rng.uniform(-1.0, 1.0)
        lp1 = lp1 * 0.92 + white * 0.08
        lp2 = lp2 * 0.88 + lp1 * 0.12
        air = lp2 * 1.45 * flutter

        sample = (sub_body * 0.35 + chest * 0.55 + air * 0.45) * breath
        raw.append(sample)

    xfade = min(int(sample_rate * 0.04), total_samples // 8)
    for k in range(xfade):
        w = k / float(xfade)
        raw[k] = raw[k] * w + raw[total_samples - xfade + k] * (1.0 - w)

    max_abs = max((abs(s) for s in raw), default=1.0) or 1.0
    scale = (32767.0 * peak_gain) / max_abs

    pcm = bytearray()
    for s in raw:
        v = int(max(-32767, min(32767, round(s * scale))))
        pcm.extend(struct.pack("<h", v))

    with wave.open(output_path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(pcm))

    return output_path


def _ensure_utf8_stdio() -> None:
    """Ensure stdout/stderr never fail with UnicodeEncodeError on English Windows (cp1252) runners."""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            try:
                stream.reconfigure(encoding="utf-8", errors="replace")
            except Exception:
                pass


def main() -> None:
    _ensure_utf8_stdio()
    parser = argparse.ArgumentParser(description="合成低频柔和猫咪呼噜声循环 WAV")
    parser.add_argument("--output", default="assets/audio/purr_loop.wav", help="输出 WAV 文件路径")
    parser.add_argument("--duration", type=float, default=4.0, help="循环时长（秒）")
    args = parser.parse_args()

    out = generate_purr_wav(args.output, duration_sec=args.duration)
    size_kb = os.path.getsize(out) / 1024.0
    print(f"[OK] 已合成低频柔和呼噜声: {out} ({size_kb:.1f} KB, {args.duration:.1f}s seamless loop)")


if __name__ == "__main__":
    main()
