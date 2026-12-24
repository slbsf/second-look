"""Turn the sound of a video into a row of 32-bit words.

This follows the idea of Haitsma and Kalker, "A Highly Robust Audio
Fingerprinting System" (2002). The range a phone speaker carries is split into 33
bands, and each bit says whether the step between two bands grew or shrank since
the moment before. Loudness and light compression barely change those bits.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from .media import MediaInfo, read_sound

SAMPLE_RATE = 8000
WINDOW = 4096
HOP = 256
RATE = SAMPLE_RATE / HOP  # words per second of sound, 31.25
BITS = 32
MIN_LOUDNESS = 30.0  # quieter moments are treated as silence

# Where each of the 33 bands starts, plus the end of the last one.
_BINS = np.round(np.geomspace(300, 2000, 34) * WINDOW / SAMPLE_RATE).astype(int)
_TAPER = np.hanning(WINDOW).astype(np.float32)
_WEIGHTS = np.left_shift(np.uint32(1), np.arange(BITS, dtype=np.uint32))


def hash_sound(samples: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Return (words, useful). useful is False where there is next to no sound."""
    count = (len(samples) - WINDOW) // HOP + 1
    if count < 2:
        return np.zeros(0, np.uint32), np.zeros(0, bool)
    windows = np.lib.stride_tricks.sliding_window_view(samples, WINDOW)[::HOP]
    energy = np.zeros((count, 33), np.float64)
    loudness = np.zeros(count)
    for start in range(0, count, 1024):
        part = windows[start:start + 1024].astype(np.float32)
        loudness[start:start + 1024] = np.sqrt((part ** 2).mean(axis=1))
        power = np.abs(np.fft.rfft(part * _TAPER, axis=1)) ** 2
        energy[start:start + 1024] = np.add.reduceat(power, _BINS, axis=1)[:, :33]
    steps = energy[:, :-1] - energy[:, 1:]
    bits = (steps[1:] - steps[:-1]) > 0
    words = (bits * _WEIGHTS).sum(axis=1, dtype=np.uint32)
    return words, np.minimum(loudness[1:], loudness[:-1]) >= MIN_LOUDNESS


def read_words(path: Path, info: MediaInfo) -> tuple[np.ndarray, np.ndarray]:
    return hash_sound(read_sound(path, info, SAMPLE_RATE))
