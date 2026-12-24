"""Everything that talks to ffmpeg lives here.

Files that people send in cannot be trusted. A text file renamed to .mp4 can be
a playlist that makes ffmpeg open web addresses or other files on the computer.
So every call allows only the "file" protocol and a short list of real video
containers, and the path is always passed as a plain local file.
"""

from __future__ import annotations

import json
import re
import subprocess
from dataclasses import asdict, dataclass
from pathlib import Path

import numpy as np

_PGM = re.compile(rb"P5\s(\d+) (\d+)\s255\s")

CONTAINERS = "mov,matroska,avi,mpegts,mpeg,flv,asf,ogg"


class MediaError(Exception):
    """The file could not be read as a video."""


@dataclass(frozen=True)
class MediaInfo:
    container: str
    duration: float
    width: int
    height: int
    frame_rate: float
    video_codec: str
    audio_codec: str | None

    def as_dict(self) -> dict:
        return asdict(self)


def _input(path: Path) -> list[str]:
    return [
        "-protocol_whitelist", "file",
        "-format_whitelist", CONTAINERS,
        "-i", f"file:{Path(path).resolve()}",
    ]


def _run(command: list[str], timeout: float) -> bytes:
    try:
        done = subprocess.run(
            command,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=timeout,
        )
    except FileNotFoundError:
        raise MediaError(f"{command[0]} is not installed or not on the PATH") from None
    except subprocess.TimeoutExpired:
        raise MediaError(f"{command[0]} took longer than {timeout:.0f} seconds") from None
    if done.returncode != 0 and not done.stdout:
        message = done.stderr.decode("utf-8", "replace").strip().splitlines()
        raise MediaError(message[-1] if message else f"{command[0]} failed")
    return done.stdout


def _number(value: object) -> float:
    """Read "25", "30000/1001" or a missing value as a number."""
    try:
        top, _, bottom = str(value).partition("/")
        return float(top) / float(bottom or 1)
    except (ValueError, ZeroDivisionError):
        return 0.0


def probe(path: Path) -> MediaInfo:
    output = _run(
        [
            "ffprobe", "-v", "error", *_input(path),
            "-show_entries",
            "format=format_name,duration"
            ":stream=codec_type,codec_name,width,height,avg_frame_rate,duration"
            ":stream_disposition=attached_pic"
            ":stream_side_data=rotation",
            "-of", "json",
        ],
        timeout=60,
    )
    try:
        data = json.loads(output)
    except json.JSONDecodeError:
        raise MediaError("ffprobe gave no usable answer") from None

    streams = data.get("streams", [])
    pictures = [
        s for s in streams
        if s.get("codec_type") == "video" and not s.get("disposition", {}).get("attached_pic")
    ]
    if not pictures:
        raise MediaError("no video stream in this file")
    video = pictures[0]
    sound = next((s for s in streams if s.get("codec_type") == "audio"), None)
    container = data.get("format", {})
    width, height = int(video.get("width") or 0), int(video.get("height") or 0)
    # Phones store upright videos lying on their side, with a note to turn them.
    turned = sum(_number(s.get("rotation")) for s in video.get("side_data_list", []))
    if turned % 180 == 90:
        width, height = height, width
    return MediaInfo(
        container=container.get("format_name", ""),
        duration=_number(container.get("duration")) or _number(video.get("duration")),
        width=width,
        height=height,
        frame_rate=round(_number(video.get("avg_frame_rate")), 3),
        video_codec=video.get("codec_name", ""),
        audio_codec=sound.get("codec_name", "") if sound else None,
    )


def _time_limit(info: MediaInfo) -> float:
    return 120 + 10 * info.duration


def read_frames(
    path: Path,
    info: MediaInfo,
    rate: int,
    size: int,
    crop: tuple[float, float, float, float] | None = None,
) -> np.ndarray:
    """Return grey frames as an array of shape (count, size, size).

    crop is (left, top, width, height) as shares of the picture.
    """
    steps = [f"fps={rate}"]
    if crop:
        left, top, width, height = crop
        steps.append(f"crop=iw*{width:.5f}:ih*{height:.5f}:iw*{left:.5f}:ih*{top:.5f}")
    steps += [f"scale={size}:{size}:flags=area", "format=gray"]
    raw = _run(
        [
            "ffmpeg", "-v", "error", "-nostdin", *_input(path),
            "-map", "0:V:0", "-vf", ",".join(steps), "-f", "rawvideo", "-",
        ],
        timeout=_time_limit(info),
    )
    count = len(raw) // (size * size)
    if count == 0:
        raise MediaError("no frames could be read")
    return np.frombuffer(raw, np.uint8, count * size * size).reshape(count, size, size)


def read_stills(
    path: Path, info: MediaInfo, every: float, longest: int | None = None
) -> list[tuple[float, np.ndarray]]:
    """Return a full grey frame every so many seconds, as (second, picture).

    longest limits the longer side. Smaller pictures are not enlarged.
    """
    steps = [f"select='isnan(prev_selected_t)+gte(t-prev_selected_t,{every:.3f})'"]
    if longest:
        steps.append(
            f"scale='min(iw,{longest})':'min(ih,{longest})':force_original_aspect_ratio=decrease"
        )
    raw = _run(
        [
            "ffmpeg", "-v", "error", "-nostdin", *_input(path),
            "-map", "0:V:0", "-vf", ",".join([*steps, "format=gray"]),
            "-fps_mode", "passthrough", "-f", "image2pipe", "-c:v", "pgm", "-",
        ],
        timeout=_time_limit(info),
    )
    stills, position = [], 0
    while position < len(raw):
        header = _PGM.match(raw, position)
        if header is None:
            break
        width, height = int(header[1]), int(header[2])
        position = header.end() + width * height
        pixels = np.frombuffer(raw, np.uint8, width * height, header.end())
        stills.append((len(stills) * every, pixels.reshape(height, width)))
    if not stills:
        raise MediaError("no frames could be read")
    return stills


def read_sound(path: Path, info: MediaInfo, rate: int) -> np.ndarray:
    """Return the first sound track as one channel of 16-bit samples."""
    if info.audio_codec is None:
        return np.zeros(0, np.int16)
    raw = _run(
        [
            "ffmpeg", "-v", "error", "-nostdin", *_input(path),
            "-map", "0:a:0", "-ac", "1", "-ar", str(rate), "-f", "s16le", "-",
        ],
        timeout=_time_limit(info),
    )
    return np.frombuffer(raw, "<i2", len(raw) // 2).astype(np.int16)
