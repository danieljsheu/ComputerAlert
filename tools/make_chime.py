"""Generates src/comp_alert/assets/chime.wav: a short, soft, bell-like jingle."""

import math
import struct
import wave
from pathlib import Path

RATE = 44100
SECONDS = 3.6
PEAK = 0.28
# (start time, frequency, loudness): G4 B4 D5 G5, then D5 to settle.
NOTES = [
    (0.00, 392.00, 0.9),
    (0.22, 493.88, 0.8),
    (0.44, 587.33, 0.8),
    (0.72, 783.99, 0.7),
    (1.15, 587.33, 0.5),
]
# (multiple of the note, loudness, how fast it fades). Few highs keeps it warm.
PARTIALS = [(1.0, 1.0, 2.0), (2.0, 0.28, 3.5), (3.01, 0.08, 6.0)]


def sample(t: float) -> float:
    total = 0.0
    for start, frequency, loudness in NOTES:
        age = t - start
        if age < 0:
            continue
        attack = min(1.0, age / 0.015)
        for multiple, level, decay in PARTIALS:
            wave_value = math.sin(2 * math.pi * frequency * multiple * age)
            total += loudness * attack * level * math.exp(-decay * age) * wave_value
    return total * min(1.0, (SECONDS - t) / 0.5)


samples = [sample(i / RATE) for i in range(int(SECONDS * RATE))]
scale = PEAK * 32767 / max(abs(s) for s in samples)
target = Path(__file__).parent.parent / "src/comp_alert/assets/chime.wav"
with wave.open(str(target), "wb") as out:
    out.setnchannels(1)
    out.setsampwidth(2)
    out.setframerate(RATE)
    out.writeframes(b"".join(struct.pack("<h", round(s * scale)) for s in samples))
