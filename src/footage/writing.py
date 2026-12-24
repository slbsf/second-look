"""Read the writing on the screen with Tesseract, a free program that works offline.

Reading single frames gives a lot of rubbish: leaves and fences look like letters.
Real writing stays on the screen for a while. So several frames are read, and a line
is only kept if a similar one was read in another frame too, or if it was very clear.
For pale logos the frames are also laid over each other: the scene blurs, the logo stays.
"""

from __future__ import annotations

import re
import subprocess
from collections import Counter
from collections.abc import Iterable
from dataclasses import asdict, dataclass
from difflib import SequenceMatcher
from pathlib import Path

import numpy as np

from .media import MediaInfo, read_stills

LANGUAGES = "eng"
FRAMES = 30  # at most this many frames are read per file
LONGEST = 1600  # larger frames are shrunk to this
SMALLEST = 720  # smaller ones are enlarged about this much, small letters are hard to read

MIN_LAYERS = 5  # frames needed to lay them over each other

MIN_CONFIDENCE = 55  # of 100, for a single word
SURE = 85  # a line read only once has to be this clear
SIMILAR = 0.75  # how alike two readings of the same line are

ACCOUNT = re.compile(r"(?<![\w@.])@[A-Za-z0-9_](?:[A-Za-z0-9_.]{1,38}[A-Za-z0-9_])")
ADDRESS = re.compile(
    r"(?<![\w@.])(?:https?://)?(?:[a-z0-9-]+\.)+[a-z]{2,10}(?:/[\w./?=&%#-]*)?(?![\w@])", re.IGNORECASE
)


class ReaderError(Exception):
    """Tesseract is missing, or has no data for a language."""


@dataclass(frozen=True)
class Line:
    text: str
    confidence: int  # of 100
    start: float  # first and last second at which it was read
    end: float
    frames: int  # in how many frames


@dataclass(frozen=True)
class Writing:
    lines: list[Line]
    accounts: list[str]  # names like @someone
    addresses: list[str]  # web addresses

    def as_dict(self) -> dict:
        return asdict(self)


def languages() -> list[str]:
    """Return the languages Tesseract can read on this computer."""
    try:
        done = subprocess.run(
            ["tesseract", "--list-langs"], capture_output=True, text=True, timeout=30
        )
    except FileNotFoundError:
        raise ReaderError("tesseract is not installed or not on the PATH") from None
    return sorted(set(done.stdout.split("\n")[1:]) - {"", "osd"})


def _enlarge(picture: np.ndarray) -> np.ndarray:
    times = max(1, round(SMALLEST / min(picture.shape)))
    return np.kron(picture, np.ones((min(times, 4),) * 2, np.uint8)) if times > 1 else picture


def _read_picture(picture: np.ndarray, languages: str) -> list[tuple[str, int]]:
    """Return (line, confidence) for one frame."""
    picture = _enlarge(picture)
    height, width = picture.shape
    done = subprocess.run(
        ["tesseract", "stdin", "stdout", "-l", languages, "--psm", "11", "tsv"],
        input=b"P5\n%d %d\n255\n" % (width, height) + picture.tobytes(),
        capture_output=True, timeout=300,
    )
    if done.returncode != 0:
        message = done.stderr.decode("utf-8", "replace").strip().splitlines()
        raise ReaderError(message[0] if message else "tesseract failed")
    words: dict[tuple, list[tuple[str, float]]] = {}
    for row in done.stdout.decode("utf-8", "replace").splitlines()[1:]:
        cells = row.split("\t")
        if len(cells) < 12 or cells[0] != "5":
            continue
        word, confidence = cells[11].strip(), float(cells[10])
        if word and confidence >= MIN_CONFIDENCE:
            words.setdefault(tuple(cells[1:5]), []).append((word, confidence))
    return [
        (" ".join(word for word, _ in line), round(sum(c for _, c in line) / len(line)))
        for line in words.values()
    ]


def _is_writing(text: str) -> bool:
    """Drop lines without a proper word in them."""
    letters = sum(c.isalnum() for c in text)
    return bool(re.search(r"\w{3,}", text)) and letters >= 0.6 * len(text.replace(" ", ""))


def _plain(text: str) -> str:
    return re.sub(r"[^\w]+", " ", text).casefold().strip()


def _same_line(a: str, b: str) -> bool:
    """Two readings of one line, or one of them holds only a part of it."""
    short, long = sorted((_plain(a), _plain(b)), key=len)
    return short in long or SequenceMatcher(None, short, long).ratio() >= SIMILAR


def join_readings(readings: list[tuple[float, list[tuple[str, int]]]]) -> list[Line]:
    """Put the readings of the same line in several frames together."""
    groups: list[list[tuple[float, str, int]]] = []
    for second, lines in readings:
        for text, confidence in lines:
            if not _is_writing(text):
                continue
            for group in groups:
                if _same_line(max((t for _, t, _ in group), key=len), text):
                    group.append((second, text, confidence))
                    break
            else:
                groups.append([(second, text, confidence)])
    kept = []
    for group in groups:
        seconds = {second for second, _, _ in group}
        clearest = max(confidence for _, _, confidence in group)
        if len(seconds) < 2 and clearest < SURE:
            continue
        # Of the readings that are nearly as long as the longest, the most common one wins.
        longest = max(len(text) for _, text, _ in group)
        full = [(t, c) for _, t, c in group if len(t) >= 0.8 * longest]
        votes = Counter(text for text, _ in full)
        text, confidence = max(full, key=lambda option: (votes[option[0]], option[1]))
        kept.append(Line(text, confidence, round(min(seconds), 1), round(max(seconds), 1), len(seconds)))
    return sorted(kept, key=lambda line: (line.start, -line.frames))


def _unique(found: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(found))


def read_writing(path: Path, info: MediaInfo, language: str = LANGUAGES) -> Writing:
    every = max(1.0, round(info.duration / FRAMES, 1))
    stills = read_stills(path, info, every, LONGEST)
    readings = [(second, _read_picture(still, language)) for second, still in stills]
    if len(stills) >= MIN_LAYERS:
        layered = np.median(np.stack([still for _, still in stills]), axis=0).astype(np.uint8)
        # What shows up here was there most of the time.
        steady = _read_picture(layered, language)
        readings += [(stills[0][0], steady), (stills[-1][0], steady)]
    lines = join_readings(readings)
    return Writing(
        lines=lines,
        accounts=_unique(m[0] for line in lines for m in ACCOUNT.finditer(line.text)),
        addresses=_unique(m[0] for line in lines for m in ADDRESS.finditer(line.text)),
    )
