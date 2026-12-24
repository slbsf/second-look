"""Compare two fingerprints and say where they show the same footage.

Both comparisons work the same way. First every pair of equal or nearly equal
hashes votes for a time shift between the two files. Then the shifts with the most
votes are checked moment by moment, so that one lucky hit is never enough.

A matching picture alone is not proof. One fixed camera films the same street all
day. So the average picture is taken away from both files and what is left, the
movement, is compared as well. Only a copy also moves in the same way.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace

import numpy as np

from . import picture, sound

# Picture
MAX_BITS = 12  # a frame matches if at most this many of its 63 bits differ
MIN_FRAMES = 8  # two seconds
MIN_SHARE = 0.6  # share of useful frames in a stretch that have to match
MAX_GAP = 8  # frames without a match inside one stretch
MIN_MOVEMENT = 0.4  # how closely the movement in the two pictures has to agree

# Sound
MAX_ERROR = 0.33  # share of bits that may differ, 0.5 is pure chance
MIN_WORDS = int(3 * sound.RATE)  # three seconds
COMMON_WORD = 20  # words heard more often than this in one file do not vote

SHIFTS = 5  # how many time shifts to check


@dataclass
class Fingerprint:
    thumbnails: np.ndarray  # small grey frames
    frames: np.ndarray  # one hash for each of them
    frames_useful: np.ndarray
    words: np.ndarray  # sound
    words_useful: np.ndarray

    def mirrored(self) -> Fingerprint:
        """The same video flipped left to right."""
        flipped = self.thumbnails[:, :, ::-1]
        return replace(self, thumbnails=flipped, frames=picture.hash_frames(flipped)[0])


@dataclass(frozen=True)
class Stretch:
    """A part of file A that matches a part of file B. Times are in seconds."""

    start_a: float
    end_a: float
    start_b: float
    end_b: float
    # Picture: share of useful frames that match. Sound: share of bits that agree.
    agreement: float
    # Picture only: 1 means the same movement, 0 means unrelated or no movement.
    movement: float | None = None
    mirrored: bool = False

    @property
    def shift(self) -> float:
        return self.start_b - self.start_a


@dataclass
class Comparison:
    same_bytes: bool = False
    picture: list[Stretch] = field(default_factory=list)
    sound: list[Stretch] = field(default_factory=list)

    @property
    def verdict(self) -> str:
        if self.same_bytes:
            return "same file"
        if any(s.movement >= MIN_MOVEMENT or self._sound_agrees(s) for s in self.picture):
            return "same footage"
        if self.picture:
            return "possible copy"
        if self.sound:
            return "same sound"
        return "no match"

    def _sound_agrees(self, seen: Stretch) -> bool:
        return any(abs(heard.shift - seen.shift) <= 0.5 for heard in self.sound)

    @property
    def matched_seconds(self) -> float:
        return sum(s.end_a - s.start_a for s in self.picture or self.sound)


VERDICTS = ["same file", "same footage", "possible copy", "same sound", "no match"]


def _top_shifts(shifts: np.ndarray, low: int) -> list[int]:
    """Return the most common shifts, counting direct neighbours as one."""
    if len(shifts) == 0:
        return []
    votes = np.bincount(shifts - low)
    votes = np.convolve(votes, [1, 1, 1], "same")
    best = []
    for _ in range(SHIFTS):
        top = int(votes.argmax())
        if votes[top] == 0:
            break
        best.append(top + low)
        votes[max(0, top - 2):top + 3] = 0
    return best


def _overlap(length_a: int, length_b: int, shift: int) -> tuple[int, int]:
    """Moments i of A for which moment i + shift of B exists."""
    return max(0, -shift), min(length_a, length_b - shift)


def _movement(a: np.ndarray, b: np.ndarray) -> float:
    """Compare what changes in two rows of small frames, leaving out the background."""
    a = a - a.mean(axis=0, dtype=np.float32)
    b = b - b.mean(axis=0, dtype=np.float32)
    if min(a.std(), b.std()) < 1.0:  # a photo, or nothing but compression noise
        return 0.0
    return float((a * b).sum() / np.sqrt((a * a).sum() * (b * b).sum()))


def match_picture(a: Fingerprint, b: Fingerprint, mirrored: bool = False) -> list[Stretch]:
    in_a, in_b = np.flatnonzero(a.frames_useful), np.flatnonzero(b.frames_useful)
    if len(in_a) < MIN_FRAMES or len(in_b) < MIN_FRAMES:
        return []
    shifts = []
    for start in range(0, len(in_a), 512):
        rows = in_a[start:start + 512]
        near = np.bitwise_count(a.frames[rows][:, None] ^ b.frames[in_b][None, :]) <= MAX_BITS
        row, column = np.nonzero(near)
        shifts.append(in_b[column] - rows[row])

    found: list[Stretch] = []
    taken = np.zeros(len(a.frames), bool)
    for shift in _top_shifts(np.concatenate(shifts), -len(a.frames)):
        start, end = _overlap(len(a.frames), len(b.frames), shift)
        moments = np.arange(start, end)
        moments = moments[
            a.frames_useful[moments] & b.frames_useful[moments + shift] & ~taken[moments]
        ]
        hit = moments[np.bitwise_count(a.frames[moments] ^ b.frames[moments + shift]) <= MAX_BITS]
        for part in np.split(hit, np.flatnonzero(np.diff(hit) > MAX_GAP) + 1):
            if len(part) < MIN_FRAMES:
                continue
            first, last = int(part[0]), int(part[-1])
            share = len(part) / np.count_nonzero((moments >= first) & (moments <= last))
            if share < MIN_SHARE:
                continue
            # The vote can be one frame off, so let the movement decide.
            movement, exact = max(
                (_movement(a.thumbnails[first:last + 1], b.thumbnails[first + s:last + 1 + s]), s)
                for s in (shift, shift - 1, shift + 1)
                if first + s >= 0 and last + s < len(b.frames)
            )
            taken[first:last + 1] = True
            found.append(Stretch(
                start_a=first / picture.RATE,
                end_a=(last + 1) / picture.RATE,
                start_b=(first + exact) / picture.RATE,
                end_b=(last + 1 + exact) / picture.RATE,
                agreement=round(float(share), 3),
                movement=round(max(movement, 0.0), 3),
                mirrored=mirrored,
            ))
    return sorted(found, key=lambda s: s.start_a)


def _voting_words(words: np.ndarray, useful: np.ndarray) -> np.ndarray:
    """Positions of words that are rare enough in their own file to point somewhere."""
    _, where, count = np.unique(words, return_inverse=True, return_counts=True)
    return np.flatnonzero(useful & (count[where] <= COMMON_WORD))


def match_sound(first_file: Fingerprint, second_file: Fingerprint) -> list[Stretch]:
    a, a_useful = first_file.words, first_file.words_useful
    b, b_useful = second_file.words, second_file.words_useful
    if len(a) < MIN_WORDS or len(b) < MIN_WORDS:
        return []
    in_a, in_b = _voting_words(a, a_useful), _voting_words(b, b_useful)
    in_b = in_b[np.argsort(b[in_b], kind="stable")]
    left = np.searchsorted(b[in_b], a[in_a], "left")
    right = np.searchsorted(b[in_b], a[in_a], "right")
    shifts = [in_b[lo:hi] - i for i, lo, hi in zip(in_a, left, right) if hi > lo]
    if not shifts:
        return []

    found: list[Stretch] = []
    taken = np.zeros(len(a), bool)
    window = np.ones(MIN_WORDS)
    for shift in _top_shifts(np.concatenate(shifts), -len(a)):
        start, end = _overlap(len(a), len(b), shift)
        if end - start < MIN_WORDS:
            continue
        moments = np.arange(start, end)
        useful = a_useful[moments] & b_useful[moments + shift] & ~taken[moments]
        wrong = np.bitwise_count(a[moments] ^ b[moments + shift]) * useful
        heard = np.convolve(useful, window, "valid")
        error = np.convolve(wrong, window, "valid") / np.maximum(heard * sound.BITS, 1)
        good = np.flatnonzero((error <= MAX_ERROR) & (heard >= 0.8 * MIN_WORDS))
        for part in np.split(good, np.flatnonzero(np.diff(good) > MIN_WORDS) + 1):
            if len(part) == 0:
                continue
            first, last = int(part[0]) + start, int(part[-1]) + start + MIN_WORDS - 1
            inside = (moments >= first) & (moments <= last) & useful
            share = 1 - wrong[inside].sum() / (np.count_nonzero(inside) * sound.BITS)
            taken[first:last + 1] = True
            found.append(Stretch(
                start_a=round(first / sound.RATE, 2),
                end_a=round((last + 1) / sound.RATE, 2),
                start_b=round((first + shift) / sound.RATE, 2),
                end_b=round((last + 1 + shift) / sound.RATE, 2),
                agreement=round(float(share), 3),
            ))
    return sorted(found, key=lambda s: s.start_a)


def compare(a: Fingerprint, b: Fingerprint, mirrored_a: Fingerprint | None = None) -> Comparison:
    """Compare two videos. Pass mirrored_a to reuse the flipped A between calls."""
    pictures = match_picture(a, b)
    if not pictures:
        pictures = match_picture(mirrored_a or a.mirrored(), b, mirrored=True)
    return Comparison(picture=pictures, sound=match_sound(a, b))
