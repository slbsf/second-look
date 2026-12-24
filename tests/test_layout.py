import numpy as np
from conftest import RATE, scene

from footage import layout, media


def look(path):
    return layout.read_layout(path, media.probe(path))


def with_logo(frames):
    """Lay a checked box with sharp edges over the lower left corner."""
    frames = frames.copy()
    pattern = np.kron(np.indices((4, 12)).sum(axis=0) % 2, np.ones((7, 7))) * 255
    frames[:, 200:228, 20:104] = pattern
    return frames


def test_moving_camera_without_overlay(street):
    seen = look(street)
    assert seen.camera == "moving"
    assert seen.overlays == []


def test_finds_logo(make):
    seen = look(make("logo.mp4", with_logo(scene(1))))
    assert seen.camera != "fixed"
    [box] = seen.overlays
    assert abs(box.left - 20 / 320) < 0.05 and abs(box.top - 200 / 240) < 0.05
    assert abs(box.width - 84 / 320) < 0.07 and abs(box.height - 28 / 240) < 0.07
    assert box.start == 0


def test_box_is_in_the_right_place_next_to_borders(make, edit):
    logo = make("logo2.mp4", with_logo(scene(1)))
    seen = look(edit(logo, "bars.mp4", "-vf", "pad=320:480:0:120:black"))
    [box] = seen.overlays
    assert abs(box.top - (120 + 200) / 480) < 0.05


def test_fixed_camera(make):
    seen = look(make("fixed.mp4", scene(8, fixed=True)))
    assert seen.camera == "fixed"
    assert seen.overlays is None


def test_end_card(make):
    card = np.zeros((2 * RATE, 240, 320), np.uint8)
    card[:, 100:130, 120:200] = 255
    walk = scene(9, 8)
    assert abs(look(make("card.mp4", np.concatenate([walk, card]))).end_card - 8) <= 0.5
    # Going dark without any writing is not a card.
    card[:] = 0
    assert look(make("fade.mp4", np.concatenate([walk, card]))).end_card is None


def test_black_video_says_nothing(make):
    seen = look(make("black.mp4", np.zeros((60, 240, 320), np.uint8)))
    assert (seen.camera, seen.overlays, seen.end_card) == ("unclear", None, None)
