"""Synthesize subtle, pleasant pet micro-SFX WAV files using Python stdlib only.

- munch.wav: soft crispy dried-fish nibble (~0.45s, 3 tiny crunches)
- chirp.wav: ultra-soft warm feline greeting trill (~0.28s, gentle rising purr-chirp)

Usage:
    python tools/gen_sfx_audio.py --output-dir assets/audio
"""
from __future__ import annotations

import argparse
import math
import os
import random
import struct
import wave


def _write_mono_wav(output_path: str, samples: list[float], sample_rate: int = 22050, peak_gain: float = 0.55) -> str:
    os.makedirs(os.path.dirname(output_path) or ".", exist_ok=True)
    max_abs = max((abs(s) for s in samples), default=1.0) or 1.0
    scale = (32767.0 * peak_gain) / max_abs
    pcm = bytearray()
    for s in samples:
        v = int(max(-32767, min(32767, round(s * scale))))
        pcm.extend(struct.pack("<h", v))
    with wave.open(output_path, "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sample_rate)
        wf.writeframes(bytes(pcm))
    return output_path


def generate_munch_wav(output_path: str, sample_rate: int = 22050) -> str:
    """Synthesize a soft, cozy 3-bite crispy fish treat crunch (~0.46s)."""
    duration = 0.46
    n = int(round(duration * sample_rate))
    rng = random.Random(101)
    # 3 gentle nibble bursts at t=0.05s, 0.19s, 0.33s
    bites = [(0.05, 0.055, 0.85), (0.19, 0.062, 1.0), (0.33, 0.058, 0.78)]
    lp = 0.0
    hp_prev = 0.0
    raw = []
    for i in range(n):
        t = i / float(sample_rate)
        env = 0.0
        for start, width, amp in bites:
            dt = t - start
            if 0.0 <= dt <= width:
                u = dt / width
                # Crisp attack, soft exponential decay + tiny cracker micro-grains
                grain = 0.65 + 0.35 * math.sin(math.tau * 75.0 * dt) ** 2
                env += amp * (math.sin(math.pi * min(1.0, u * 3.0)) if u < 0.25 else math.exp(-4.2 * (u - 0.25))) * grain
        white = rng.uniform(-1.0, 1.0)
        # Band-pass filtered crunch (warm 550-2400Hz, never harsh)
        lp = lp * 0.68 + white * 0.32
        bp = lp - hp_prev * 0.82
        hp_prev = lp
        # Add subtle low wooden/crunch body thump
        body = 0.22 * math.sin(math.tau * 280.0 * t) * env
        raw.append(bp * env + body)
    return _write_mono_wav(output_path, raw, sample_rate=sample_rate, peak_gain=0.48)


def generate_chirp_wav(output_path: str, sample_rate: int = 22050) -> str:
    """Synthesize a tiny warm feline 'prrt' greeting trill (~0.28s)."""
    duration = 0.28
    n = int(round(duration * sample_rate))
    phase = 0.0
    raw = []
    for i in range(n):
        u = i / float(max(1, n - 1))
        t = i / float(sample_rate)
        # Smooth upward pitch sweep 340Hz -> 580Hz -> 510Hz
        freq = 340.0 + 240.0 * math.sin(math.pi * min(1.0, u * 1.15))
        phase += math.tau * freq / float(sample_rate)
        # Gentle 28Hz feline trill modulation
        trill = 0.62 + 0.38 * math.sin(math.tau * 28.0 * t)
        # Soft bell envelope (zero click)
        env = math.sin(math.pi * u) ** 1.25
        tone = 0.72 * math.sin(phase) + 0.22 * math.sin(phase * 2.0 + 0.4) + 0.08 * math.sin(phase * 3.0)
        raw.append(tone * trill * env)
    return _write_mono_wav(output_path, raw, sample_rate=sample_rate, peak_gain=0.45)


def main() -> None:
    parser = argparse.ArgumentParser(description="合成轻柔猫咪生活微音效 (munch / chirp)")
    parser.add_argument("--output-dir", default="assets/audio")
    args = parser.parse_args()
    m = generate_munch_wav(os.path.join(args.output_dir, "munch.wav"))
    c = generate_chirp_wav(os.path.join(args.output_dir, "chirp.wav"))
    print(f"[OK] {m} ({os.path.getsize(m)/1024:.1f} KB)")
    print(f"[OK] {c} ({os.path.getsize(c)/1024:.1f} KB)")


if __name__ == "__main__":
    main()
