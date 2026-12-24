import json

import pytest

from footage.cli import main


@pytest.fixture
def run(tmp_path, capsys):
    def call(*arguments):
        code = main(["-c", str(tmp_path / "c"), *map(str, arguments)])
        return code, capsys.readouterr()

    return call


def test_add_find_verify(run, street, edit):
    assert run("add", street, "--published", "2024-05-31")[0] == 0
    copy = edit(street, "cli-copy.mp4", "-vf", "scale=160:-2", "-an")
    code, output = run("find", copy)
    assert code == 0
    assert "same footage" in output.out and "2024-05-31" in output.out
    code, output = run("--json", "find", copy)
    assert json.loads(output.out)[0]["comparison"]["verdict"] == "same footage"
    assert run("verify")[0] == 0


def test_verify_fails_after_a_change(run, street, tmp_path):
    run("add", street)
    [stored] = (tmp_path / "c" / "originals").rglob("*.mp4")
    stored.chmod(0o644)
    stored.write_bytes(b"changed")
    code, output = run("verify")
    assert code == 1 and "changed" in output.out


def test_describe_rank_places(run, street, edit):
    code, output = run("--json", "describe", street)
    assert code == 0 and json.loads(output.out)["layout"]["camera"] == "moving"
    assert run("describe", street)[0] == 0
    code, output = run("rank", edit(street, "cli-small.mp4", "-vf", "scale=100:-2"), street)
    assert code == 0 and "street.mp4" in output.out.splitlines()[0]
    code, output = run("places", "Ранок", "у", "Львові")
    assert code == 0 and "Lviv" in output.out


def test_compare_needs_no_collection(run, street, park):
    assert run("compare", street, park)[1].out.strip() == "no match"
    assert run("compare", street, street)[1].out.strip() == "same file"


def test_missing_collection_and_bad_files(run, tmp_path):
    assert run("list")[0] == 2
    text = tmp_path / "text.mp4"
    text.write_text("hello")
    code, output = run("compare", text, text)
    assert code == 0  # equal bytes, whatever they are
    other = tmp_path / "other.mp4"
    other.write_text("other")
    code, output = run("compare", text, other)
    assert code == 2 and output.err


def test_control_characters_are_not_printed(run, street, tmp_path):
    path = tmp_path / "a\x1b[31mb.mp4"
    path.write_bytes(street.read_bytes())
    assert "\x1b" not in run("add", path)[1].out
