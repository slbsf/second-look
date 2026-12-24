"""Makes the videos for the tests, so that no footage of real people is needed."""

import subprocess

import numpy as np
import pytest

RATE = 12
WIDTH, HEIGHT = 320, 240


def smooth(rng, height, width, grain):
    """A random picture with shapes of about this many pixels."""
    small = rng.uniform(0, 255, (height // grain + 2, width // grain + 2))
    rows = np.linspace(0, small.shape[0] - 1.001, height)
    columns = np.linspace(0, small.shape[1] - 1.001, width)
    r, c = rows.astype(int), columns.astype(int)
    fr, fc = (rows - r)[:, None], (columns - c)[None, :]
    top = small[r][:, c] * (1 - fc) + small[r][:, c + 1] * fc
    bottom = small[r + 1][:, c] * (1 - fc) + small[r + 1][:, c + 1] * fc
    return top * (1 - fr) + bottom * fr


def scene(seed, seconds=12, fixed=False, place=None):
    """Frames of a walk through a random world, or of people passing a fixed camera.

    Two scenes with the same place show the same street, but different passers-by.
    """
    rng = np.random.default_rng(seed)
    ground = np.random.default_rng(seed if place is None else place)
    world = 0.5 * smooth(ground, 900, 1200, 60)
    for _ in range(700):  # doors, windows, signs
        top, left = ground.integers(0, 880), ground.integers(0, 1180)
        height, width = ground.integers(8, 60, 2)
        world[top:top + height, left:left + width] = ground.uniform(0, 255)
    count = seconds * RATE
    if fixed:
        path = np.zeros((count, 2), int)
    else:
        steps = np.cumsum(rng.normal(0, 1.2, (count, 2)), axis=0) + np.linspace([0, 0], [260, 420], count)
        path = np.clip(steps, 0, [900 - HEIGHT, 1200 - WIDTH]).astype(int)
    walkers = [
        (rng.uniform(0, HEIGHT - 80), rng.uniform(-60, WIDTH), rng.uniform(-6, 6), rng.uniform(0, 255))
        for _ in range(6)
    ]
    frames = np.empty((count, HEIGHT, WIDTH), np.uint8)
    for i, (y, x) in enumerate(path):
        frame = world[y:y + HEIGHT, x:x + WIDTH].copy()
        for top, left, speed, shade in walkers:
            at = int(left + speed * i) % (WIDTH + 60) - 30
            frame[int(top):int(top) + 70, max(at, 0):max(at + 30, 0)] = shade
        frames[i] = frame
    return frames


def melody(seed, seconds=12, rate=16000):
    """Sound that changes all the time and differs for every seed."""
    rng = np.random.default_rng(seed)
    time = np.arange(rate // 4) / rate
    notes = []
    for _ in range(seconds * 4):
        tones = rng.uniform(250, 2500, 4)
        notes.append(sum(np.sin(2 * np.pi * tone * time) for tone in tones) * np.exp(-4 * time))
    return (np.concatenate(notes) * 5000).astype(np.int16)


def ffmpeg(*arguments, data=None):
    subprocess.run(
        ["ffmpeg", "-v", "error", "-y", *map(str, arguments)], input=data, check=True
    )


@pytest.fixture(scope="session")
def make(tmp_path_factory):
    """make(name, frames, sound) writes a video and returns its path."""
    folder = tmp_path_factory.mktemp("videos")

    def build(name, frames, sound=None):
        path = folder / name
        silent = folder / f"silent-{name}"
        _, height, width = frames.shape
        ffmpeg(
            "-f", "rawvideo", "-pix_fmt", "gray", "-s", f"{width}x{height}", "-r", RATE, "-i", "-",
            "-c:v", "libx264", "-crf", 20, "-pix_fmt", "yuv420p", silent, data=frames.tobytes(),
        )
        if sound is None:
            silent.rename(path)
        else:
            ffmpeg(
                "-i", silent, "-f", "s16le", "-ar", 16000, "-ac", 1, "-i", "-",
                "-c:v", "copy", "-c:a", "aac", "-shortest", path, data=sound.tobytes(),
            )
        return path

    return build


@pytest.fixture(scope="session")
def edit(tmp_path_factory):
    """edit(path, name, *options) runs ffmpeg on a video and returns the new path."""
    folder = tmp_path_factory.mktemp("edited")

    def run(path, name, *options, before=()):
        ffmpeg(*before, "-i", path, *options, folder / name)
        return folder / name

    return run


@pytest.fixture(scope="session")
def street(make):
    return make("street.mp4", scene(1), melody(1))


@pytest.fixture(scope="session")
def park(make):
    return make("park.mp4", scene(2), melody(2))
