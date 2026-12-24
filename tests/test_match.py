import numpy as np
import pytest
from conftest import RATE, melody, scene

from footage import fingerprint, match, media


def check(a, b):
    return match.compare(*(fingerprint.make(path, media.probe(path)) for path in (a, b)))


COPIES = {
    "small": ["-vf", "scale=160:-2", "-crf", "34"],
    "bars": ["-vf", "scale=240:-2,pad=240:426:0:(oh-ih)/2:black", "-crf", "30"],
    "bright": ["-vf", "eq=brightness=0.08:contrast=1.2", "-crf", "30"],
    "cut at the edges": ["-vf", "crop=iw*0.92:ih*0.92", "-crf", "28"],
    "logo": ["-vf", "drawbox=x=10:y=200:w=120:h=24:color=white:t=fill", "-crf", "28"],
    "silent": ["-an"],
    "slower frames": ["-r", "8", "-crf", "30"],
}


@pytest.mark.parametrize("change", COPIES)
def test_finds_changed_copy(street, edit, change):
    copy = edit(street, f"{change}.mp4", *COPIES[change])
    assert check(street, copy).verdict == "same footage"


def test_says_where_a_cut_piece_belongs(street, edit):
    piece = edit(street, "piece.mp4", "-t", "5", "-crf", "28", before=["-ss", "4"])
    found = check(piece, street)
    assert found.verdict == "same footage"
    assert found.picture[0].shift == pytest.approx(4, abs=0.3)
    assert found.sound[0].shift == pytest.approx(4, abs=0.3)


def test_finds_mirrored_copy(street, edit):
    found = check(street, edit(street, "mirror.mp4", "-vf", "hflip", "-an"))
    assert found.verdict == "same footage"
    assert all(stretch.mirrored for stretch in found.picture)


def test_finds_a_piece_inside_a_longer_video(make, street):
    mixed = make("mixed.mp4", np.concatenate([scene(3, 6), scene(1)[3 * RATE:9 * RATE], scene(4, 6)]))
    found = check(mixed, street)
    assert found.verdict == "same footage"
    assert found.picture[0].start_a == pytest.approx(6, abs=0.5)
    assert found.picture[0].start_b == pytest.approx(3, abs=0.5)


def test_unrelated_videos_do_not_match(street, park):
    assert check(street, park).verdict == "no match"


def test_same_sound_under_another_picture(make, street):
    found = check(make("dubbed.mp4", scene(5), melody(1)), street)
    assert found.verdict == "same sound"
    assert not found.picture


def test_fixed_camera_at_another_time_is_not_called_a_copy(make, edit):
    morning = make("morning.mp4", scene(10, fixed=True, place=7))
    evening = make("evening.mp4", scene(11, fixed=True, place=7))
    assert check(morning, evening).verdict != "same footage"
    copy = edit(morning, "morning-small.mp4", "-vf", "scale=160:-2", "-crf", "32")
    assert check(morning, copy).verdict == "same footage"


def test_black_video_matches_nothing(make):
    black = np.zeros((60, 240, 320), np.uint8)
    assert check(make("black1.mp4", black), make("black2.mp4", black)).verdict == "no match"


def test_fingerprint_survives_saving(street, tmp_path):
    made = fingerprint.make(street, media.probe(street))
    fingerprint.save(made, tmp_path / "f.npz")
    loaded = fingerprint.load(tmp_path / "f.npz")
    assert all(np.array_equal(value, vars(loaded)[name]) for name, value in vars(made).items())


def test_damaged_fingerprint_is_not_used(tmp_path):
    (tmp_path / "f.npz").write_bytes(b"PK\x03\x04 damaged")
    assert fingerprint.load(tmp_path / "f.npz") is None
    assert fingerprint.load(tmp_path / "missing.npz") is None
