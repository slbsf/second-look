import shutil

import pytest

from footage import media, writing


def test_keeps_what_stays_and_drops_what_flashes():
    lines = writing.join_readings([
        (0, [("Market street", 90), ("~|l wx", 60)]),
        (2, [("Market streel", 70), ("gfl aab", 58)]),
        (4, [("Market street", 88)]),
    ])
    assert [(line.text, line.start, line.end, line.frames) for line in lines] == [
        ("Market street", 0, 4, 3)
    ]


def test_a_part_of_a_line_is_not_another_line():
    lines = writing.join_readings([(0, [("street", 95)]), (2, [("Market street", 95)])])
    assert [line.text for line in lines] == ["Market street"]


@pytest.mark.parametrize("text, accounts, addresses", [
    ("follow @some_channel now", ["@some_channel"], []),
    ("mail me@example.org", [], []),
    ("https://example.org/a?b=1 and example.com", [], ["https://example.org/a?b=1", "example.com"]),
    ("at 9.30 on 12.05", [], []),
])
def test_accounts_and_addresses(text, accounts, addresses):
    assert writing.ACCOUNT.findall(text) == accounts
    assert [m[0] for m in writing.ADDRESS.finditer(text)] == addresses


@pytest.mark.skipif(not shutil.which("tesseract"), reason="Tesseract is not installed")
def test_reads_a_caption(street, edit):
    caption = (
        "scale=960:-2,drawtext=text='MARKET STREET 1845':fontsize=48:fontcolor=white"
        ":box=1:boxcolor=black:boxborderw=12:x=40:y=40"
    )
    try:
        path = edit(street, "caption.mp4", "-vf", caption)
    except Exception:
        pytest.skip("this ffmpeg cannot draw text")
    read = writing.read_writing(path, media.probe(path))
    assert "MARKET STREET 1845" in [line.text for line in read.lines]


def test_unknown_language_is_explained(street):
    with pytest.raises(writing.ReaderError):
        writing.read_writing(street, media.probe(street), "nosuchlanguage")
