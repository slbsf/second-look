"""Find towns and cities named in a caption, in Ukrainian, Russian or English.

A name is only a claim by whoever wrote the caption. The video may have been filmed
somewhere else, so a person has to check it.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Collection as Names
from dataclasses import asdict, dataclass
from functools import lru_cache
from pathlib import Path

from .cases import forms

DATA = Path(__file__).with_name("data")

_WORD = re.compile(r"[^\W\d_]+(?:['’ʼ`´][^\W\d_]+)*")
_APOSTROPHES = re.compile("['’ʼ`´\"]")
_BEFORE = re.compile(  # "the city of", "town", "village" just before a name
    r"(?:\b(?:місто|міста|місті|містом|город|города|городе|селище|селища|селищі|село|села|селі"
    r"|селе|посёлок|поселок|city of|town of|village of)|\b(?:м|г|с|смт|пгт)\.?)\s*$",
    re.IGNORECASE,
)
_IN = re.compile(
    r"\b(?:у|в|во|із|з|зі|из|с|до|під|под|біля|возле|через|in|from|near|to)\s+$", re.IGNORECASE
)
_ENDS = re.compile(r"\s*(?:$|[,.:!–—|\n-]|(?:та|і|й|и|and)\s)", re.IGNORECASE)
_SENTENCE_START = re.compile(r"(?:^|[.!?…:\n\"«“„(—-])\s*$")

# People's names that a spelling dictionary knows only with a capital letter.
_PEOPLE = set(
    "володимир володимира володимиру володимиром володимирі владимир владимира владимиру "
    "владимиром владимире кірова кірову кіровим киров кирова кирову кировым пушкин пушкина "
    "пушкіна чехов чехова королев королева жуков жукова калинин калинина гагарин гагарина "
    "ярослав ярослава ярославу ярославом ярославі ярославе роман романа роману романом романі "
    "маркс маркса энгельс энгельса victoria alexandria pushkin chekhov kirov".split()
)


@dataclass(frozen=True)
class Place:
    name: str
    country: str
    latitude: float
    longitude: float
    population: int


@dataclass(frozen=True)
class Mention:
    text: str  # as written
    start: int  # position in the text
    place: Place  # the largest place of that name
    others: list[Place]  # smaller places that share the name
    sure: bool  # False if the word could also mean something else

    def as_dict(self) -> dict:
        return asdict(self)


def plain(name: str) -> str:
    """Lower case, without stress marks, apostrophes and hyphens."""
    name = unicodedata.normalize("NFC", unicodedata.normalize("NFD", name).replace("\u0301", ""))
    return " ".join(_APOSTROPHES.sub("", name.lower().replace("ё", "е")).replace("-", " ").split())


@lru_cache(maxsize=4)
def _known(countries: frozenset[str] | None) -> dict[str, list[Place]]:
    """Every form of every name, with the places it can mean, the largest first."""
    known: dict[str, list[Place]] = {}
    for row in (DATA / "places.tsv").read_text(encoding="utf-8").splitlines():
        name, country, latitude, longitude, population, *names = row.split("\t")
        if countries and country not in countries:
            continue
        place = Place(name, country, float(latitude), float(longitude), int(population))
        ukrainian, russian, english = (cell.split("|") if cell else [] for cell in names)
        written = set(english)
        for one in ukrainian:
            written |= forms(one, "uk")
        for one in russian:
            written |= forms(one, "ru")
        for form in written:
            known.setdefault(form, []).append(place)
            if " " in form:  # as in a hashtag
                known.setdefault(form.replace(" ", ""), []).append(place)
    return known


@lru_cache(maxsize=1)
def _ordinary() -> frozenset[str]:
    return frozenset((DATA / "ordinary_words.txt").read_text(encoding="utf-8").split()) | _PEOPLE


def countries() -> list[str]:
    rows = (DATA / "places.tsv").read_text(encoding="utf-8").splitlines()
    return sorted({row.split("\t")[1] for row in rows})


def find_places(text: str, only: Names[str] | None = None) -> list[Mention]:
    """Return the places named in a text. only limits them to some countries, as in ["UA"]."""
    known = _known(frozenset(only) if only else None)
    words = list(_WORD.finditer(text))
    shouting = sum(c.isupper() for c in text) > sum(c.islower() for c in text)
    found: list[Mention] = []
    position = 0
    while position < len(words):
        for length in (3, 2, 1):
            group = words[position:position + length]
            if len(group) < length:
                continue
            start, end = group[0].start(), group[-1].end()
            written = text[start:end]
            # The words of one name are split by a space or a hyphen and nothing else.
            if length > 1 and not re.fullmatch(r"[^\W\d_]+(?:[ '’ʼ`´-][^\W\d_]+)*", written):
                continue
            form = plain(written)
            if form not in known:
                continue
            sure = len(form) > 3 and form not in _ordinary()
            if not sure:
                before = text[:start]
                capital = written[0].isupper() and not shouting
                if _BEFORE.search(before) or (
                    capital and _IN.search(before) and form not in _PEOPLE
                ):
                    sure = True
                elif not capital:
                    continue  # nothing suggests that a place is meant
                elif _SENTENCE_START.search(before) and not _ENDS.match(text[end:]):
                    continue  # any word would have a capital letter here
            places = known[form]
            found.append(Mention(written, start, places[0], places[1:], sure))
            position += length - 1
            break
        position += 1
    return found
