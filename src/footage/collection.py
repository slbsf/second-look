"""A collection is an ordinary folder that can be read without this program.

    originals/4f/4f1c...e0.mp4   the file exactly as it came in, read-only
    records/4f1c...e0.json       where it came from and what is inside
    fingerprints/4f1c...e0.npz   used to find copies, can always be made again

The name of a file is the SHA-256 of its content, so a changed file no longer
fits its own name.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import stat
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from . import __version__, fingerprint, match, media

_BLOCK = 1024 * 1024
_SUFFIX = re.compile(r"\.[A-Za-z0-9]{1,5}")


class CollectionError(Exception):
    pass


def sha256_of(path: Path) -> str:
    with open(path, "rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    unfinished = path.with_name(path.name + ".part")
    unfinished.write_text(text, encoding="utf-8")
    os.replace(unfinished, path)


@dataclass(frozen=True)
class Match:
    record: dict
    comparison: match.Comparison


class Collection:
    def __init__(self, folder: Path):
        self.folder = Path(folder)

    # Reading

    def records(self) -> list[dict]:
        """All records, the oldest addition first."""
        found = []
        for path in (self.folder / "records").glob("*.json"):
            try:
                found.append(json.loads(path.read_text(encoding="utf-8")))
            except (OSError, ValueError) as problem:
                raise CollectionError(f"{path} cannot be read: {problem}") from None
        return sorted(found, key=lambda r: (r["added_at"], r["sha256"]))

    def original(self, record: dict) -> Path:
        return self.folder / record["file"]

    def _fingerprint(self, record: dict) -> match.Fingerprint | None:
        """Load the fingerprint, or make it again if it is missing or old."""
        if record["media"] is None:
            return None
        path = self.folder / "fingerprints" / f"{record['sha256']}.npz"
        saved = fingerprint.load(path)
        if saved is None:
            saved = fingerprint.make(self.original(record), media.MediaInfo(**record["media"]))
            fingerprint.save(saved, path)
        return saved

    # Adding

    def add(
        self,
        path: Path,
        source: str | None = None,
        published: str | None = None,
        note: str | None = None,
    ) -> tuple[dict, bool]:
        """Store a file. Returns its record and whether it is new here."""
        stored, digest = self._store(Path(path))
        record_path = self.folder / "records" / f"{digest}.json"
        if record_path.exists():
            return json.loads(record_path.read_text(encoding="utf-8")), False

        info, problem = None, None
        try:
            info = media.probe(stored)
            fingerprint.save(
                fingerprint.make(stored, info), self.folder / "fingerprints" / f"{digest}.npz"
            )
        except media.MediaError as error:
            # Still keep the file: it may be evidence even if it does not play.
            info, problem = None, str(error).replace(str(stored.resolve()), stored.name)
        record = {
            "sha256": digest,
            "size": stored.stat().st_size,
            "file": stored.relative_to(self.folder).as_posix(),
            "original_name": Path(path).name,
            "added_at": datetime.now(UTC).isoformat(timespec="seconds"),
            "source": source,
            "published": published,
            "note": note,
            "media": info.as_dict() if info else None,
            "problem": problem,
            "added_with": __version__,
        }
        _write(record_path, json.dumps(record, ensure_ascii=False, indent=2) + "\n")
        return record, True

    def _store(self, path: Path) -> tuple[Path, str]:
        """Copy the file into the collection and check the copy byte for byte."""
        originals = self.folder / "originals"
        originals.mkdir(parents=True, exist_ok=True)
        unfinished = originals / f"{os.getpid()}.part"
        try:
            hasher = hashlib.sha256()
            with open(path, "rb") as source, open(unfinished, "wb") as target:
                while block := source.read(_BLOCK):
                    hasher.update(block)
                    target.write(block)
                target.flush()
                os.fsync(target.fileno())
            digest = hasher.hexdigest()

            known = self.folder / "records" / f"{digest}.json"
            if known.exists():
                return self.original(json.loads(known.read_text(encoding="utf-8"))), digest
            if sha256_of(unfinished) != digest:
                raise CollectionError(f"{path.name} was not copied correctly, check the disk")

            suffix = path.suffix.lower() if _SUFFIX.fullmatch(path.suffix) else ""
            stored = originals / digest[:2] / f"{digest}{suffix}"
            stored.parent.mkdir(exist_ok=True)
            os.replace(unfinished, stored)
            stored.chmod(stat.S_IRUSR | stat.S_IRGRP | stat.S_IROTH)
            return stored, digest
        finally:
            unfinished.unlink(missing_ok=True)

    # Searching

    def find(self, path: Path) -> list[Match]:
        """Compare a file with everything here, the best matches first."""
        info = media.probe(path)
        digest = sha256_of(path)
        wanted = fingerprint.make(path, info)
        mirrored = wanted.mirrored()
        found = []
        for record in self.records():
            if record["sha256"] == digest:
                found.append(Match(record, match.Comparison(same_bytes=True)))
                continue
            known = self._fingerprint(record)
            if known is None:
                continue
            comparison = match.compare(wanted, known, mirrored)
            if comparison.verdict != "no match":
                found.append(Match(record, comparison))
        return sorted(found, key=lambda m: (
            match.VERDICTS.index(m.comparison.verdict), -m.comparison.matched_seconds
        ))

    # Checking

    def verify(self) -> Iterator[tuple[str, str]]:
        """Read every original again. Yields (problem, file) for each one that is not as it was."""
        expected = set()
        for record in self.records():
            path = self.original(record)
            expected.add(path)
            if not path.is_file():
                yield "missing", record["file"]
            elif sha256_of(path) != record["sha256"]:
                yield "changed", record["file"]
        for path in sorted((self.folder / "originals").rglob("*")):
            if path.is_file() and path not in expected:
                yield "no record", path.relative_to(self.folder).as_posix()
