"""Make the fingerprint of a video and keep it in a file."""

from __future__ import annotations

import os
import zipfile
import zlib
from pathlib import Path

import numpy as np

from . import picture, sound
from .match import Fingerprint
from .media import MediaInfo

VERSION = 1  # raise this when any step that makes a fingerprint changes


def make(path: Path, info: MediaInfo) -> Fingerprint:
    thumbnails = picture.read_picture(path, info)
    frames, frames_useful = picture.hash_frames(thumbnails)
    words, words_useful = sound.read_words(path, info)
    return Fingerprint(thumbnails, frames, frames_useful, words, words_useful)


def save(fingerprint: Fingerprint, path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    unfinished = path.with_name(path.name + ".part")
    with open(unfinished, "wb") as out:
        np.savez_compressed(out, version=VERSION, **vars(fingerprint))
    os.replace(unfinished, path)


def load(path: Path) -> Fingerprint | None:
    """Return the saved fingerprint, or None if it is missing, old or damaged."""
    try:
        with np.load(path, allow_pickle=False) as data:
            if int(data["version"]) != VERSION:
                return None
            return Fingerprint(**{name: data[name] for name in data.files if name != "version"})
    except (OSError, ValueError, KeyError, TypeError, EOFError, zipfile.BadZipFile, zlib.error):
        return None
