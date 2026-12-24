"""Say roughly what can be heard, and where it suddenly gets loud.

Nothing here understands words. Three simple measures decide:

* Notes hold their pitch. If the same narrow tones are still there an eighth of a
  second later, it is probably music, or another steady tone such as an engine.
* Voices come and go. If the loudness goes up and down a lot without steady tones,
  it is probably somebody speaking or shouting.
* Wind, rain and traffic do neither.

The result is a hint for a person who has many files to look through. It is not a
finding about what happened.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

from .media import MediaInfo, read_sound

SAMPLE_RATE = 8000
WINDOW = 512
HOP = 128
PER_SECOND = SAMPLE_RATE / HOP
PIECE = int(4 * PER_SECOND)  # moments judged together, four seconds
MIN_PIECE = int(2 * PER_SECOND)

SILENCE = -50.0  # decibels, 0 is the loudest a file can hold
STEADY_TONES = 0.1  # from here on it counts as music
UNEVEN = 0.45  # spread of the loudness from which on it counts as voices

BURST = 10.0  # decibels above the loud moments of the three seconds before
BURST_LEVEL = -30.0  # quieter jumps are left out
BURST_BEFORE = int(3 * PER_SECOND)
BURST_GAP = int(1 * PER_SECOND)  # jumps closer together count as one

_LOW, _HIGH = round(200 * WINDOW / SAMPLE_RATE), round(3200 * WINDOW / SAMPLE_RATE)
_TAPER = np.hanning(WINDOW).astype(np.float32)
_LAG = round(0.125 * PER_SECOND)

KINDS = ["voices", "music", "noise", "silence"]


@dataclass(frozen=True)
class Part:
    start: float
    end: float
    kind: str  # one of KINDS


@dataclass(frozen=True)
class Hearing:
    shares: dict[str, float]  # share of the length for each kind
    parts: list[Part]
    bursts: list[float]  # seconds at which it suddenly gets loud

    def as_dict(self) -> dict:
        return asdict(self)


def _decibels(level: np.ndarray) -> np.ndarray:
    return 20 * np.log10(np.maximum(level, 1e-3) / 32768)


def _steady_tones(power: np.ndarray, level: np.ndarray) -> float:
    """1 means that the same tones go on and on, 0 that none does."""
    logs = np.log(power + 1)
    # Take away the broad shape of the sound, so that only narrow tones are left.
    width = 9
    padded = np.pad(logs, ((0, 0), (width // 2 + 1, width // 2)), "edge")
    total = np.cumsum(padded, axis=1, dtype=np.float64)
    narrow = logs - (total[:, width:] - total[:, :-width]) / width
    now, before = narrow[_LAG:], narrow[:-_LAG]
    alike = (now * before).sum(axis=1) / np.sqrt(
        (now ** 2).sum(axis=1) * (before ** 2).sum(axis=1) + 1e-9
    )
    loud = level[_LAG:] > 0.3 * level.mean()
    return float(alike[loud].mean()) if loud.any() else 0.0


def _kind(power: np.ndarray, level: np.ndarray, loudness: np.ndarray) -> str:
    if np.mean(loudness < SILENCE) >= 0.9:
        return "silence"
    if _steady_tones(power, level) >= STEADY_TONES:
        return "music"
    return "voices" if level.std() / level.mean() >= UNEVEN else "noise"


def _find_bursts(loudness: np.ndarray) -> list[float]:
    found: list[int] = []
    for moment in np.flatnonzero(loudness >= BURST_LEVEL):
        before = loudness[max(moment - BURST_BEFORE, 0):max(moment - 2, 0)]
        if len(before) < PER_SECOND:  # the file has only just begun
            continue
        jumped = loudness[moment] >= np.percentile(before, 95) + BURST
        if jumped and (not found or moment - found[-1] > BURST_GAP):
            found.append(int(moment))
    return [round(moment / PER_SECOND, 1) for moment in found]


def listen(samples: np.ndarray) -> Hearing:
    count = (len(samples) - WINDOW) // HOP + 1
    if count < MIN_PIECE:
        return Hearing({}, [], [])
    windows = np.lib.stride_tricks.sliding_window_view(samples, WINDOW)[::HOP]
    overall = np.zeros(count)
    parts: list[Part] = []
    starts = list(range(0, count, PIECE))
    if len(starts) > 1 and count - starts[-1] < MIN_PIECE:
        starts.pop()
    for start, end in zip(starts, starts[1:] + [count]):
        piece = windows[start:end].astype(np.float32)
        overall[start:end] = np.sqrt((piece ** 2).mean(axis=1))
        power = np.abs(np.fft.rfft(piece * _TAPER, axis=1))[:, _LOW:_HIGH] ** 2
        level = np.sqrt(power.sum(axis=1)) + 1
        kind = _kind(power, level, _decibels(overall[start:end]))
        if parts and parts[-1].kind == kind:
            start_second = parts.pop().start
        else:
            start_second = round(start / PER_SECOND, 1)
        parts.append(Part(start_second, round(end / PER_SECOND, 1), kind))
    length = parts[-1].end
    shares = {
        kind: round(sum(p.end - p.start for p in parts if p.kind == kind) / length, 3)
        for kind in KINDS
    }
    return Hearing(shares, parts, _find_bursts(_decibels(overall)))


def read_hearing(path: Path, info: MediaInfo) -> Hearing:
    return listen(read_sound(path, info, SAMPLE_RATE))
