import hashlib
import json
import shutil
import subprocess

import pytest

from footage.collection import Collection


@pytest.fixture
def collection(tmp_path):
    return Collection(tmp_path / "collection")


def test_keeps_the_file_untouched(collection, street):
    record, new = collection.add(street, source="https://example.org/1", published="2024-05-31")
    stored = collection.original(record)
    assert new
    assert stored.read_bytes() == street.read_bytes()
    assert stored.stem == record["sha256"] == hashlib.sha256(street.read_bytes()).hexdigest()
    assert stored.stat().st_mode & 0o222 == 0
    assert (record["source"], record["published"]) == ("https://example.org/1", "2024-05-31")


def test_adding_twice_keeps_the_first_record(collection, street, tmp_path):
    first, _ = collection.add(street, note="first")
    again, new = collection.add(shutil.copy(street, tmp_path / "other name.mp4"), note="second")
    assert not new
    assert again == first
    assert len(collection.records()) == 1


def test_finds_copies_best_first(collection, street, park, edit):
    collection.add(park)
    small, _ = collection.add(edit(street, "c-small.mp4", "-vf", "scale=160:-2", "-crf", "34"))
    same, _ = collection.add(street)
    found = collection.find(street)
    assert [m.record["sha256"] for m in found] == [same["sha256"], small["sha256"]]
    assert [m.comparison.verdict for m in found] == ["same file", "same footage"]


def test_makes_a_lost_fingerprint_again(collection, street, edit):
    collection.add(street)
    shutil.rmtree(collection.folder / "fingerprints")
    assert len(collection.find(edit(street, "again.mp4", "-crf", "35"))) == 1


def test_notices_every_change(collection, street, park, edit):
    changed, _ = collection.add(street)
    missing, _ = collection.add(park)
    assert list(collection.verify()) == []

    path = collection.original(changed)
    path.chmod(0o644)
    data = bytearray(path.read_bytes())
    data[len(data) // 2] ^= 1
    path.write_bytes(data)
    collection.original(missing).unlink()
    (collection.folder / "originals" / "extra.mp4").write_bytes(b"x")
    assert sorted(problem for problem, _ in collection.verify()) == ["changed", "missing", "no record"]


def test_keeps_a_file_that_does_not_play(collection, tmp_path):
    broken = tmp_path / "broken.mp4"
    broken.write_bytes(b"not a video")
    record, new = collection.add(broken)
    assert new and record["media"] is None and record["problem"]
    assert collection.original(record).read_bytes() == b"not a video"
    assert str(tmp_path) not in json.dumps(record)


@pytest.mark.parametrize("name", ["-rf.mp4", "Відео з ринку.mp4", "a'b\"c;$(x).mp4", "no suffix", "x.mp4\n"])
def test_odd_file_names(collection, street, tmp_path, name):
    record, _ = collection.add(shutil.copy(street, tmp_path / name))
    assert record["original_name"] == name
    assert record["media"]
    assert collection.original(record).parent.parent == collection.folder / "originals"


@pytest.mark.skipif(not shutil.which("sha256sum"), reason="sha256sum is not on this computer")
def test_can_be_checked_without_this_program(collection, street, park):
    from footage.cli import main

    collection.add(street)
    collection.add(park)
    lines = "".join(f"{r['sha256']}  {r['file']}\n" for r in collection.records())
    done = subprocess.run(["sha256sum", "-c"], input=lines, text=True, cwd=collection.folder)
    assert done.returncode == 0
    assert main(["-c", str(collection.folder), "manifest"]) == 0
