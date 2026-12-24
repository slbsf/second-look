"""Build src/footage/data/places.tsv and ordinary_words.txt.

Only needed to change which places are known. It takes the GeoNames data from the
geonamescache package and uses the hunspell spelling dictionaries to find names that
are also ordinary words, such as "суми", which means sums as well as the city of Sumy.

    pip install geonamescache
    apt install hunspell hunspell-uk hunspell-ru hunspell-en-us
    python tools/build_places.py --smallest 5000 UA BY RU KZ MD GE AM AZ KG EE LV LT PL
"""

from __future__ import annotations

import argparse
import re
import subprocess
import sys
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from footage.cases import forms  # noqa: E402
from footage.places import DATA, plain  # noqa: E402

UKRAINIAN = re.compile(r"[абвгґдеєжзиіїйклмнопрстуфхцчшщьюя' -]+")
RUSSIAN = re.compile(r"[абвгдеёжзийклмнопрстуфхцчшщъыьэюя' -]+")
DICTIONARIES = {"uk": "uk_UA", "ru": "ru_RU", "en": "en_US"}

# Official Ukrainian romanisation (2010), without its rules for the start of a word.
LETTERS = dict(zip(
    "абвгґдежзиійклмнопрстуфьє",
    ["a", "b", "v", "h", "g", "d", "e", "zh", "z", "y", "i", "i", "k", "l", "m", "n", "o", "p",
     "r", "s", "t", "u", "f", "", "ie"],
)) | {"ї": "i", "х": "kh", "ц": "ts", "ч": "ch", "ш": "sh", "щ": "shch", "ю": "iu", "я": "ia"}
# The usual way to write Russian names in English: Kharkov, Odessa, Kiev.
RUSSIAN_LETTERS = LETTERS | {
    "г": "g", "и": "i", "й": "y", "ы": "y", "э": "e", "ъ": "", "ё": "e", "ю": "yu", "я": "ya",
}


# At the start of a word: Yalta, Yevpatoriia, Yuzhne.
FIRST_LETTERS = {"я": "ya", "є": "ye", "ї": "yi", "ю": "yu", "й": "y"}


def latin(name: str, letters: dict[str, str]) -> str:
    return " ".join(
        FIRST_LETTERS.get(word[0], letters.get(word[0], word[0]))
        + "".join(letters.get(letter, letter) for letter in word[1:])
        for word in name.split()
    )


def ascii_only(name: str) -> str:
    split = unicodedata.normalize("NFKD", name)
    return "".join(c for c in split if not unicodedata.combining(c)).lower()


def alike(a: str, b: str) -> float:
    return SequenceMatcher(None, a, b).ratio()


def without_forms(names: list[str], language: str) -> list[str]:
    """The data holds some case forms as if they were names. The rules make those anyway."""
    return [
        n for n in names
        if not any(n != other and other in n and n in forms(other, language) for other in names)
    ]


def candidates(place: dict) -> tuple[str, list[str], list[str]]:
    """Return the main name, and what may be its Ukrainian and Russian names."""
    main = plain(ascii_only(place["name"]))
    others = {plain(name) for name in place["alternatenames"]}
    others = {
        n for n in others
        if all(len(w) > 2 or w == "на" for w in n.split()) and not n.startswith("город ")
        and not n.endswith("ъ")
    }
    in_latin = {plain(ascii_only(name)) for name in place["alternatenames"]} | {main}
    ukrainian = [n for n in others if UKRAINIAN.fullmatch(n)]
    if place["countrycode"] == "UA":
        # The list mixes many languages. Prefer the Ukrainian name that gives the main one.
        ukrainian = [n for n in ukrainian if latin(n, LETTERS) == main] or [
            n for n in ukrainian if re.search("[іїєґ]", n) and alike(latin(n, LETTERS), main) >= 0.75
        ]
    else:
        ukrainian = [n for n in ukrainian if re.search("[іїєґ]", n)]
    russian = [
        n for n in others
        if RUSSIAN.fullmatch(n) and n not in ukrainian
        and (latin(n, RUSSIAN_LETTERS) in in_latin or alike(latin(n, RUSSIAN_LETTERS), main) >= 0.6)
    ]
    return main, sorted(ukrainian), sorted(russian)


def in_dictionary(names: set[str], language: str) -> set[str]:
    """Which names does the spelling dictionary know, if written with a capital letter?"""
    words = {word.capitalize() for name in names for word in name.split()}
    known = {word.lower() for word in ordinary(words, language)}
    return {name for name in names if all(w in known or w == "на" for w in name.split())}


def choose(names: list[str], known: set[str], main: str, language: str) -> list[str]:
    """Of the many spellings keep the ones in the dictionary, or else the closest one."""
    letters = LETTERS if language == "uk" else RUSSIAN_LETTERS
    kept = [n for n in names if n in known or (language == "uk" and latin(n, letters) == main)]
    if names and not kept:
        kept = [max(names, key=lambda name: alike(latin(name, letters), main))]
    return without_forms(kept, language)


def ordinary(words: set[str], language: str) -> set[str]:
    """Which of these words does the spelling dictionary accept exactly as they are?"""
    done = subprocess.run(
        ["hunspell", "-i", "utf-8", "-d", DICTIONARIES[language], "-l"],
        input="\n".join(words), capture_output=True, text=True, check=True,
    )
    return words - set(done.stdout.split("\n"))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("countries", nargs="+", metavar="COUNTRY", help="two letters, as in UA")
    parser.add_argument("--smallest", type=int, default=5000, choices=[500, 1000, 5000, 15000])
    args = parser.parse_args()

    from geonamescache import GeonamesCache

    places = [
        p for p in GeonamesCache(min_city_population=args.smallest).get_cities().values()
        if p["countrycode"] in args.countries and p["population"] >= args.smallest
    ]
    found = [(p, *candidates(p)) for p in places]
    known = {
        "uk": in_dictionary({n for _, _, names, _ in found for n in names}, "uk"),
        "ru": in_dictionary({n for _, _, _, names in found for n in names}, "ru"),
    }
    rows, by_language = [], {"uk": set(), "ru": set(), "en": set()}
    for p, main, ukrainian, russian in sorted(
        found, key=lambda row: (-row[0]["population"], row[0]["geonameid"])
    ):
        ukrainian = choose(ukrainian, known["uk"], main, "uk")
        russian = choose(russian, known["ru"], main, "ru")
        if not (ukrainian or russian) or any("район" in name for name in ukrainian + russian):
            continue  # mostly city districts
        in_latin = {plain(ascii_only(name)) for name in p["alternatenames"]}
        english = sorted({main} | {latin(n, RUSSIAN_LETTERS) for n in russian} & in_latin)
        if not ukrainian:  # the same spelling often serves in both languages: Ялта
            ukrainian = [n for n in russian if UKRAINIAN.fullmatch(n)]
        for language, names in (("uk", ukrainian), ("ru", russian)):
            for name in names:
                by_language[language] |= forms(name, language)
        by_language["en"] |= set(english)
        rows.append("\t".join([
            p["name"], p["countrycode"], f"{p['latitude']:.4f}", f"{p['longitude']:.4f}",
            str(p["population"]), "|".join(ukrainian), "|".join(russian), "|".join(english),
        ]))
    single = {language: {w for w in group if " " not in w} for language, group in by_language.items()}
    # A caption can be in either language, so check the Cyrillic forms in both.
    cyrillic = single["uk"] | single["ru"]
    common = ordinary(cyrillic, "uk") | ordinary(cyrillic, "ru") | ordinary(single["en"], "en")

    DATA.mkdir(exist_ok=True)
    (DATA / "places.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    (DATA / "ordinary_words.txt").write_text("\n".join(sorted(common)) + "\n", encoding="utf-8")
    print(f"{len(rows)} places, {len(common)} forms that are also ordinary words")


if __name__ == "__main__":
    main()
