import http.server
import threading

import pytest

from footage import media


def test_reads_what_is_inside(street):
    info = media.probe(street)
    assert (info.width, info.height, info.audio_codec) == (320, 240, "aac")
    assert info.duration == pytest.approx(12, abs=0.2)


def test_upright_phone_video(street, edit):
    turned = edit(street, "phone.mp4", "-c", "copy", before=["-display_rotation", "90"])
    info = media.probe(turned)
    assert (info.width, info.height) == (240, 320)
    _, still = media.read_stills(turned, info, every=5)[0]
    assert still.shape == (320, 240)


def test_stills_come_at_the_right_time(street):
    stills = media.read_stills(street, media.probe(street), every=5, longest=160)
    assert [second for second, _ in stills] == [0, 5, 10]
    assert stills[0][1].shape == (120, 160)


def test_disguised_playlist_opens_nothing(tmp_path, street):
    """A text file named .mp4 must not make ffmpeg open web addresses or other files."""
    asked = []

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            asked.append(self.path)
            self.send_error(404)

        def log_message(self, *args):
            pass

    server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        for number, target in enumerate(
            [f"http://127.0.0.1:{server.server_port}/video.ts", street.as_uri(), str(street)]
        ):
            trap = tmp_path / f"trap{number}.mp4"
            trap.write_text(f"#EXTM3U\n#EXT-X-TARGETDURATION:10\n#EXTINF:10,\n{target}\n#EXT-X-ENDLIST\n")
            with pytest.raises(media.MediaError):
                media.probe(trap)
            concat = tmp_path / f"concat{number}.mp4"
            concat.write_text(f"ffconcat version 1.0\nfile '{target}'\n")
            with pytest.raises(media.MediaError):
                media.probe(concat)
    finally:
        server.shutdown()
    assert asked == []


def test_sound_file_is_not_a_video(street, edit):
    with pytest.raises(media.MediaError, match="no video"):
        media.probe(edit(street, "sound.m4a", "-vn"))


def test_missing_program_is_explained(street, monkeypatch):
    monkeypatch.setenv("PATH", "")
    with pytest.raises(media.MediaError, match="not installed"):
        media.probe(street)
