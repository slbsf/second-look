"""The command line."""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import asdict
from datetime import date
from pathlib import Path

from . import __version__, fingerprint, hearing, layout, match, media, places, quality, writing
from .collection import Collection, CollectionError, sha256_of


def _clock(seconds: float) -> str:
    minutes, rest = divmod(max(seconds, 0), 60)
    return f"{int(minutes)}:{rest:04.1f}"


def _printable(text: str) -> str:
    """File names come from strangers and may hold control characters."""
    return "".join(c if c.isprintable() else "?" for c in text)


def _stretch_lines(comparison: match.Comparison, there: str) -> list[str]:
    lines = []
    for s in comparison.picture:
        text = (
            f"picture  {_clock(s.start_a)}-{_clock(s.end_a)} = "
            f"{_clock(s.start_b)}-{_clock(s.end_b)} {there}, {s.agreement:.0%} of frames match"
        )
        if s.mirrored:
            text += ", mirrored"
        if s.movement < match.MIN_MOVEMENT:
            text += ", but the movement does not: maybe the same place at another time"
        lines.append(text)
    for s in comparison.sound:
        lines.append(
            f"sound    {_clock(s.start_a)}-{_clock(s.end_a)} = "
            f"{_clock(s.start_b)}-{_clock(s.end_b)} {there}, {s.agreement:.0%} alike"
        )
    return lines


def _comparison_dict(comparison: match.Comparison) -> dict:
    return {
        "verdict": comparison.verdict,
        "picture": [asdict(s) for s in comparison.picture],
        "sound": [asdict(s) for s in comparison.sound],
    }


def _print_json(data: object) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def _add(args: argparse.Namespace) -> int:
    results = []
    for path in args.files:
        record, new = args.collection.add(path, args.source, args.published, args.note)
        results.append(record | {"new": new})
        if not args.json:
            state = "added" if new else "already here"
            print(f"{state}  {record['sha256'][:12]}  {_printable(path.name)}")
            if new and record["problem"]:
                print(f"       kept, but it cannot be read as a video: {_printable(record['problem'])}")
    if args.json:
        _print_json(results)
    return 0


def _find(args: argparse.Namespace) -> int:
    matches = args.collection.find(args.file)
    dates = [m.record["published"] for m in matches if m.record["published"]]
    earliest = min(dates, default=None)
    if args.json:
        _print_json([
            {"record": m.record, "comparison": _comparison_dict(m.comparison)} for m in matches
        ])
        return 0
    if not matches:
        print("No copies found in this collection.")
        return 0
    for m in matches:
        record = m.record
        print(f"{m.comparison.verdict}  {record['sha256'][:12]}  {_printable(record['original_name'])}")
        if record["published"]:
            mark = "  (earliest date among these)" if record["published"] == earliest else ""
            print(f"    published {record['published']}{mark}")
        if record["source"]:
            print(f"    source   {_printable(record['source'])}")
        for line in _stretch_lines(m.comparison, "there"):
            print(f"    {line}")
    return 0


def _compare(args: argparse.Namespace) -> int:
    if sha256_of(args.first) == sha256_of(args.second):
        comparison = match.Comparison(same_bytes=True)
    else:
        comparison = match.compare(*(
            fingerprint.make(path, media.probe(path)) for path in (args.first, args.second)
        ))
    if args.json:
        _print_json(_comparison_dict(comparison))
        return 0
    print(comparison.verdict)
    for line in _stretch_lines(comparison, "in the second file"):
        print(f"    {line}")
    return 0


def _place_lines(mentions: list[places.Mention]) -> list[str]:
    lines = []
    for m in mentions:
        text = f"{_printable(m.text)} = {m.place.name}, {m.place.country}"
        text += f" ({m.place.latitude:.3f}, {m.place.longitude:.3f})"
        if m.others:
            text += ", or a smaller place of that name"
        if not m.sure:
            text += ", unless the word means something else here"
        lines.append(text)
    return lines


def _describe(args: argparse.Namespace) -> int:
    info = media.probe(args.file)
    seen = layout.read_layout(args.file, info)
    heard = hearing.read_hearing(args.file, info)
    read = writing.read_writing(args.file, info, args.read) if args.read else None
    lines = "\n".join(line.text for line in read.lines) if read else ""
    named = places.find_places(lines, args.country)
    if args.json:
        _print_json({
            "sha256": sha256_of(args.file), "media": info.as_dict(), "layout": seen.as_dict(),
            "hearing": heard.as_dict(), "writing": read.as_dict() if read else None,
            "places": [m.as_dict() for m in named],
        })
        return 0

    sound = info.audio_codec or "no sound"
    print(f"file      {sha256_of(args.file)}")
    print(
        f"video     {_clock(info.duration)}, {info.width} x {info.height}, "
        f"{info.frame_rate:g} frames a second, {info.video_codec}, {sound}"
    )
    print(f"camera    {seen.camera}")
    for box in seen.overlays or []:
        print(
            f"overlay   {_clock(box.start)}-{_clock(box.end)}, {box.left:.0%} from the left, "
            f"{box.top:.0%} from the top, {box.width:.0%} x {box.height:.0%}"
        )
    if seen.end_card is not None:
        print(f"end card  from {_clock(seen.end_card)}")
    for part in heard.parts:
        print(f"sound     {_clock(part.start)}-{_clock(part.end)} {_KIND_NAMES[part.kind]}")
    for second in heard.bursts:
        print(f"loud      sudden loud moment at {_clock(second)}")
    for line in read.lines if read else []:
        print(f"writing   {_clock(line.start)}-{_clock(line.end)} {_printable(line.text)}")
    for name in read.accounts if read else []:
        print(f"account   {_printable(name)}")
    for line in _place_lines(named):
        print(f"place     {line}")
    return 0


_KIND_NAMES = {
    "voices": "voices, or other uneven sound",
    "music": "music, or another steady tone",
    "noise": "even noise",
    "silence": "silence",
}


def _rank(args: argparse.Namespace) -> int:
    ranked = quality.rank([quality.measure(path) for path in args.files])
    if args.json:
        _print_json([{"score": score} | q.as_dict() for score, q in ranked])
        return 0
    for score, q in ranked:
        facts = [f"{q.useful_lines} useful of {min(q.media.width, q.media.height)} lines"]
        facts.append(_clock(q.media.duration))
        if q.layout.overlays is None:
            facts.append("fixed camera, so overlays cannot be told")
        elif q.layout.overlays:
            count = len(q.layout.overlays)
            facts.append(f"{count} overlay" + "s" * (count > 1))
        if not q.media.audio_codec:
            facts.append("no sound")
        print(f"{score:7.1f}  {_printable(q.path.name)}  ({', '.join(facts)})")
    return 0


def _places(args: argparse.Namespace) -> int:
    text = " ".join(args.text) if args.text else sys.stdin.read()
    found = places.find_places(text, args.country)
    if args.json:
        _print_json([m.as_dict() for m in found])
        return 0
    for line in _place_lines(found):
        print(line)
    if not found:
        print("No known place is named in this text.")
    return 0


def _list(args: argparse.Namespace) -> int:
    records = args.collection.records()
    if args.json:
        _print_json(records)
        return 0
    for record in records:
        length = _clock(record["media"]["duration"]) if record["media"] else "not a video"
        print(f"{record['sha256'][:12]}  {length:>11}  {_printable(record['original_name'])}")
    print(f"{len(records)} files")
    return 0


def _verify(args: argparse.Namespace) -> int:
    problems = list(args.collection.verify())
    count = len(args.collection.records())
    if args.json:
        _print_json({"files": count, "problems": [{"problem": p, "file": f} for p, f in problems]})
    else:
        for problem, file in problems:
            print(f"{problem}  {_printable(file)}")
        print(f"{count} files checked, {len(problems)} problems")
    return 1 if problems else 0


def _manifest(args: argparse.Namespace) -> int:
    for record in args.collection.records():
        print(f"{record['sha256']}  {record['file']}")
    return 0


def _existing_file(value: str) -> Path:
    path = Path(value)
    if not path.is_file():
        raise argparse.ArgumentTypeError(f"no such file: {value}")
    return path


def _day(value: str) -> str:
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise argparse.ArgumentTypeError("write the date as 2024-05-31") from None


def _countries(value: str) -> list[str]:
    wanted = [part.strip().upper() for part in value.split(",") if part.strip()]
    unknown = sorted(set(wanted) - set(places.countries()))
    if unknown:
        raise argparse.ArgumentTypeError(
            f"no places known in {', '.join(unknown)}, only in {', '.join(places.countries())}"
        )
    return wanted


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="footage",
        description="Check video files and find copies of the same footage, offline.",
    )
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument(
        "-c", "--collection", type=Path, default=Path("collection"), metavar="FOLDER",
        help="the folder to keep files in (default: ./collection)",
    )
    parser.add_argument("--json", action="store_true", help="print JSON instead of text")
    commands = parser.add_subparsers(title="commands", required=True, metavar="COMMAND")

    add = commands.add_parser("add", help="store files untouched, with their SHA-256")
    add.add_argument("files", nargs="+", type=_existing_file, metavar="FILE")
    add.add_argument("--source", help="where the file came from, for example a web address")
    add.add_argument("--published", type=_day, metavar="DATE", help="day it was published")
    add.add_argument("--note", help="anything else worth keeping")
    add.set_defaults(run=_add)

    find = commands.add_parser("find", help="look for copies of a video in the collection")
    find.add_argument("file", type=_existing_file, metavar="FILE")
    find.set_defaults(run=_find)

    compare = commands.add_parser("compare", help="compare two videos directly")
    compare.add_argument("first", type=_existing_file, metavar="FILE")
    compare.add_argument("second", type=_existing_file, metavar="FILE")
    compare.set_defaults(run=_compare)

    describe = commands.add_parser(
        "describe", help="say what kind of footage a video is: camera, overlays, sound, writing"
    )
    describe.add_argument("file", type=_existing_file, metavar="FILE")
    describe.add_argument(
        "--read", metavar="LANGUAGES",
        help="also read the writing on the screen with Tesseract, for example ukr+rus+eng",
    )
    describe.add_argument("--country", type=_countries, metavar="UA,PL", help="only look for places here")
    describe.set_defaults(run=_describe)

    rank = commands.add_parser("rank", help="sort copies of the same footage, the best first")
    rank.add_argument("files", nargs="+", type=_existing_file, metavar="FILE")
    rank.set_defaults(run=_rank)

    place = commands.add_parser("places", help="find towns named in a caption")
    place.add_argument(
        "text", nargs="*", metavar="TEXT", help="the caption, or nothing to read it from input"
    )
    place.add_argument("--country", type=_countries, metavar="UA,PL", help="only look here")
    place.set_defaults(run=_places)

    commands.add_parser("list", help="show what is in the collection").set_defaults(run=_list)
    commands.add_parser(
        "verify", help="check that no stored file has changed"
    ).set_defaults(run=_verify)
    commands.add_parser(
        "manifest", help="print checksums that sha256sum can check without this program"
    ).set_defaults(run=_manifest)
    return parser


def main(arguments: list[str] | None = None) -> int:
    args = _parser().parse_args(arguments)
    folder = args.collection
    if args.run in (_find, _list, _verify, _manifest) and not (folder / "records").is_dir():
        print(f"footage: there is no collection in {folder}", file=sys.stderr)
        return 2
    args.collection = Collection(folder)
    try:
        return args.run(args)
    except (media.MediaError, writing.ReaderError, CollectionError, OSError) as problem:
        print(f"footage: {_printable(str(problem))}", file=sys.stderr)
        return 2
