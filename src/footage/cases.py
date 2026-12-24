"""Ukrainian and Russian case endings for place names.

Captions say "in Kharkiv" as "у Харкові" and "from Sumy" as "із Сум", so the name in
the dictionary is not enough. These rules make the forms a name can take. They are
generous on purpose: a form that nobody uses does no harm, a missing one does.
"""

from __future__ import annotations

from itertools import product

# Forms are kept by case, so that both words of "Біла Церква" change together.
Cases = list[list[str]]  # nominative, genitive, dative, accusative, instrumental, locative

_SOFTENED = {"г": "з", "к": "ц", "х": "с"}
_HUSHING = "жчшщ"


def _with(stem: str, *endings: str) -> Cases:
    """Each argument lists the endings of one case, separated by spaces, "-" for none."""
    return [[stem + e.replace("-", "") for e in case.split()] for case in endings]


def _merge(*options: Cases) -> Cases:
    return [sorted({form for option in options for form in option[case]}) for case in range(6)]


def _soften(stem: str) -> str:
    return stem[:-1] + _SOFTENED.get(stem[-1:], stem[-1:])


def _open_syllables(word: str) -> set[str]:
    """The stem may change once an ending follows: Львів, Львова. Рогачів, Рогачева."""
    stems = {word}
    if word.endswith("їв"):
        stems |= {word[:-2] + "єв"}
    elif word.endswith("ів"):
        stems |= {word[:-2] + "ов", word[:-2] + "ев"}
    elif word.endswith(("ір", "іг", "ід")):
        stems |= {word[:-2] + "о" + word[-1]}
    elif word.endswith("єць"):
        stems = {word[:-3] + "йц"}
    elif word.endswith(("ець", "ец")):
        stems = {word[: -3 if word.endswith("ь") else -2] + "ц"}
    elif word.endswith(("ок", "ек", "ел")) and len(word) > 3:
        stems |= {word[:-2] + word[-1]}
    return stems


def _ukrainian(word: str) -> Cases:
    stem, last = word[:-1], word[-1]
    if last == "а":
        soft = _soften(stem)
        noun = _with(stem, "а", "и і", "-", "у", "ою ею", "-")
        noun[2] = noun[5] = [soft + "і"]
        return _merge(noun, _with(stem, "а", "ої", "ій", "у", "ою", "ій"))
    if last == "я":
        noun = _with(stem, "я", "і ї", "і ї", "ю", "ею єю", "і ї")
        adjective = _with(stem, "я", "ьої", "ій", "ю", "ьою", "ій")
        neuter = _with(stem, "я", "я", "ю", "я", "ям", "і ю")  # Запоріжжя
        return _merge(noun, adjective, neuter)
    if last == "о":
        noun = _with(stem, "о", "а", "у", "о", "ом", "і у")
        noun[5].append(_soften(stem) + "і")
        return noun
    if last in "еє":
        soft = "є" if last == "є" else "е"
        noun = _with(stem, soft, "я а", "ю у", soft, "ем ям", "і")
        return _merge(noun, _with(stem, soft, "ого ього", "ому ьому", soft, "им ім", "ому ьому"))
    if last in "иії":
        noun = _with(stem, last, "ів їв ей", "ам ям", last, "ами ями", "ах ях")
        noun[1] += [stem, stem + "ь"]
        if len(stem) > 2 and stem[-2] not in "аеиіоуєїюя":
            noun[1] += [stem[:-1] + vowel + stem[-1] for vowel in "ое"]  # Лубни, Лубен
        return _merge(noun, _with(stem, last, "их іх", "им ім", last, "ими іми", "их іх"))
    if word.endswith(("ий", "ій")):
        vowel = word[-2]
        adjective = _with(
            word[:-2], vowel + "й", "ого ього", "ому ьому", vowel + "й", "им ім", "ому ьому ім"
        )
        noun = _with(stem, "й", "я", "ю", "й", "єм", "ю ї")  # Стрий, у Стрию
        return _merge(adjective, noun)
    if last == "й":
        return _with(stem, "й", "я", "ю", "й", "єм", "ї ю")
    if last == "ь":
        stems = _open_syllables(word) if word.endswith("ць") else {stem}
        if stem.endswith("піл"):
            stems.add(stem[:-2] + "ол")  # Тернопіль, Тернополя
        masculine = [_with(s, "-", "я", "ю еві", "-", "ем", "і ю") for s in stems]
        feminine = _with(stem, "ь", "і", "і", "ь", "ю", "і")
        feminine[4] = [stem + "ю", stem + stem[-1] + "ю"]  # Умань, Уманню
        return _merge(_with(word, "-", "-", "-", "-", "-", "-"), *masculine, feminine)
    found = [_with(word, "-", "-", "-", "-", "-", "-")]
    for s in _open_syllables(word):
        noun = _with(s, "-", "а у", "у ові", "-", "ом ем", "і у ові")
        noun[5].append(_soften(s) + "і")
        found.append(noun)
    if last in _HUSHING:
        found.append(_with(word, "-", "і", "і", "-", "ю", "і"))  # Керч
    return _merge(*found)


def _russian(word: str) -> Cases:
    stem, last = word[:-1], word[-1]
    if word.endswith(("ый", "ий", "ой")):
        return _with(word[:-2], word[-2:], "ого его", "ому ему", word[-2:], "ым им", "ом ем")
    if word.endswith(("ая", "яя")):
        return _with(word[:-2], word[-2:], "ой ей", "ой ей", "ую юю", "ой ей", "ой ей")
    if word.endswith(("ое", "ее")):
        return _with(word[:-2], word[-2:], "ого его", "ому ему", word[-2:], "ым им", "ом ем")
    if word.endswith(("ые", "ие")):
        return _with(word[:-2], word[-2:], "ых их", "ым им", word[-2:], "ыми ими", "ых их")
    if last == "а":
        return _with(stem, "а", "ы и", "е", "у", "ой ою ей", "е")
    if last == "я":
        return _with(stem, "я", "и", "е и", "ю", "ей ею", "е и")
    if last == "о":
        return _with(stem, "о", "а о", "у о", "о", "ом о", "е о")
    if last == "е":
        return _with(stem, "е", "я а", "ю у", "е", "ем", "е и")
    if last in "ыи":
        noun = _with(stem, last, "ов ев ей", "ам ям", last, "ами ями", "ах ях")
        noun[1] += [stem, stem + "ь"]
        if len(stem) > 2 and stem[-2] not in "аеиоуыэюя":
            noun[1] += [stem[:-1] + vowel + stem[-1] for vowel in "ое"]
        return noun
    if last == "й":
        return _with(stem, "й", "я", "ю", "й", "ем", "е и")
    if last == "ь":
        masculine = _with(stem, "ь", "я", "ю", "ь", "ем", "е")
        short = stem[:-2] + "в" if word.endswith("ковь") else stem  # Церковь, Церкви
        feminine = _with(short, "-", "и", "и", "-", "-", "и")
        feminine[0] = feminine[3] = [word]
        feminine[4] = [word + "ю"]
        return _merge(masculine, feminine)
    return _merge(
        _with(word, "-", "-", "-", "-", "-", "-"),
        *(_with(s, "-", "а", "у", "-", "ом ем", "е у") for s in _open_syllables(word)),
    )


_RULES = {"uk": _ukrainian, "ru": _russian}


def forms(name: str, language: str) -> set[str]:
    """Return the name and its case forms. name is lower case, words split by spaces."""
    words = name.split(" ")
    tables = []
    for position, word in enumerate(words):
        if len(word) < 3:  # Ростов на Дону: from here on nothing changes
            tables += [[[rest]] * 6 for rest in words[position:]]
            break
        table = _RULES[language](word)
        if word.endswith("о") and position < len(words) - 1:  # Івано Франківськ
            table = [[*case, word] for case in table]
        tables.append(table)
    found = {name}
    for case in range(6):
        found |= {" ".join(parts) for parts in product(*(table[case] for table in tables))}
    return found
