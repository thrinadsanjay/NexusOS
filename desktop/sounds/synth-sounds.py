#!/usr/bin/env python3
"""Play a NexusOS sound theme's notes.json into 16-bit stereo WAV files.

    synth-sounds.py <notes.json> <output dir>

notes.json comes from scripts/build/generate_theme_packages.py. Each sound is a list of notes
(semitones above ``root``, start and length in seconds, loudness); every note is the same
bell-like tone: a few partials with a fast attack and an exponential decay. The package build
encodes the WAV files to Ogg Vorbis (.oga) with oggenc. Standard library only.
"""

# SPDX-License-Identifier: GPL-2.0-or-later
from __future__ import annotations

import json
import math
import struct
import sys
import wave
from pathlib import Path

RATE = 44100
ATTACK = 0.006  # seconds
PEAK = 0.55  # headroom below full scale


def render(spec: dict, notes: list[list[float]]) -> list[float]:
    timbre = spec["timbre"]
    length = max(start + dur for _s, start, dur, _g in notes) + 0.05
    out = [0.0] * int(length * RATE)
    for semitone, start, dur, gain in notes:
        freq = spec["root"] * 2 ** (semitone / 12)
        first = int(start * RATE)
        count = int(dur * RATE)
        for harmonic, level in timbre["partials"]:
            f = freq * harmonic
            if f >= RATE / 2:
                continue
            # a slightly detuned twin gives the warmer looks a gentle chorus
            cents = timbre["detune"]
            twins = [f * 2 ** (c / 1200) for c in (-cents, cents)] if cents else [f]
            for ft in twins:
                step = 2 * math.pi * ft / RATE
                amp = gain * level / len(twins)
                for n in range(count):
                    t = n / RATE
                    env = min(1.0, t / ATTACK) * math.exp(-t / (timbre["decay"] * min(1.0, 1.4 / harmonic)))
                    tail = min(1.0, (count - n) / (0.02 * RATE))  # no click at the end
                    out[first + n] += amp * env * tail * math.sin(step * n)
    peak = max(abs(s) for s in out) or 1.0
    return [s * PEAK / peak for s in out]


def write_wav(path: Path, samples: list[float]) -> None:
    with wave.open(str(path), "wb") as w:
        w.setnchannels(2)
        w.setsampwidth(2)
        w.setframerate(RATE)
        frames = bytearray()
        for s in samples:
            v = int(max(-1.0, min(1.0, s)) * 32767)
            frames += struct.pack("<hh", v, v)
        w.writeframes(bytes(frames))


def main(argv: list[str]) -> int:
    if len(argv) != 3:
        print(__doc__.strip().splitlines()[2].strip(), file=sys.stderr)
        return 2
    spec = json.loads(Path(argv[1]).read_text(encoding="utf-8"))
    out = Path(argv[2])
    out.mkdir(parents=True, exist_ok=True)
    for name, notes in spec["sounds"].items():
        write_wav(out / f"{name}.wav", render(spec, notes))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
