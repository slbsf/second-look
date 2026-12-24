import numpy as np
import pytest

from footage import hearing
from footage.hearing import SAMPLE_RATE

RNG = np.random.default_rng(0)


def noise(seconds, loudness=2000):
    return RNG.normal(0, loudness, int(seconds * SAMPLE_RATE))


def chord(seconds):
    time = np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE
    return sum(2500 * np.sin(2 * np.pi * tone * time) for tone in (262, 330, 392, 523))


def syllables(seconds):
    """Noise that comes and goes four times a second, as loudness does in speech."""
    time = np.arange(int(seconds * SAMPLE_RATE)) / SAMPLE_RATE
    return noise(seconds, 4000) * np.clip(np.sin(2 * np.pi * 4 * time), 0.02, 1)


def listen(sound):
    return hearing.listen(np.clip(sound, -32768, 32767).astype(np.int16))


@pytest.mark.parametrize("sound, kind", [
    (chord(12), "music"), (syllables(12), "voices"), (noise(12), "noise"), (np.zeros(96000), "silence"),
])
def test_kinds(sound, kind):
    assert listen(sound).shares[kind] == 1


def test_parts_follow_each_other(street):
    heard = listen(np.concatenate([chord(12), np.zeros(8 * SAMPLE_RATE), noise(12)]))
    assert [part.kind for part in heard.parts] == ["music", "silence", "noise"]
    assert heard.parts[1].start == pytest.approx(12, abs=0.5)


def test_sudden_loud_moments():
    sound = noise(30, 300)
    for second in (8, 20):
        sound[second * SAMPLE_RATE:second * SAMPLE_RATE + 1500] += noise(1500 / SAMPLE_RATE, 9000)
    assert listen(sound).bursts == [pytest.approx(8, abs=0.2), pytest.approx(20, abs=0.2)]


def test_even_sound_has_no_loud_moments():
    assert listen(noise(30)).bursts == []


def test_no_sound():
    assert listen(np.zeros(100)) == hearing.Hearing({}, [], [])
