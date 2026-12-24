import pytest

from footage.cases import forms
from footage.places import find_places


@pytest.mark.parametrize("text, names", [
    ("Сьогодні у Львові біля ринку", ["Lviv"]),
    ("із Сум надіслали відео", ["Sumy"]),
    ("у Кривому Розі зупинили авто", ["Kryvyy Rih"]),
    ("#ІваноФранківськ #новини", ["Ivano-Frankivsk"]),
    ("Кам’янець-Подільський, ранок", ["Kamyanets-Podilskyi"]),
    ("з Тернополя до Ужгорода", ["Ternopil", "Uzhhorod"]),
    ("ХАРКІВ. ОПЕРАТИВНО", ["Kharkiv"]),
    ("в Одессе на рынке", ["Odesa"]),
    ("в городе Ровно", ["Rivne"]),
    ("Минск, площадь", ["Minsk"]),
    ("в Ростове-на-Дону", ["Rostov-on-Don"]),
    ("Kharkov, morning", ["Kharkiv"]),
])
def test_finds_places(text, names):
    assert [m.place.name for m in find_places(text) if m.sure] == names


@pytest.mark.parametrize("text", [
    "суми виплат зросли", "Сума боргу 500 грн", "рівне поле", "ровно в пять часов", "орел летит",
    "Володимир прийшов додому", "Мужчина бежит по улице, народ кричит", "the bar is open", "",
])
def test_ordinary_words_are_not_places(text):
    assert find_places(text) == []


def test_says_when_it_is_not_sure():
    [mention] = find_places("Рівне, сьогодні")
    assert mention.place.name == "Rivne" and not mention.sure


def test_only_some_countries():
    assert find_places("Минск, площадь", ["UA"]) == []


def test_position_and_words_as_written():
    text = "Ранок у Білій Церкві"
    [mention] = find_places(text)
    assert text[mention.start:] == mention.text == "Білій Церкві"


@pytest.mark.parametrize("name, language, expected", [
    ("львів", "uk", "львова львову львовом львові"),
    ("київ", "uk", "києва києву києвом києві"),
    ("лубни", "uk", "лубен лубнам лубнах"),
    ("умань", "uk", "умані уманню"),
    ("трускавець", "uk", "трускавця трускавці"),
    ("запоріжжя", "uk", "запоріжжі запоріжжям"),
    ("винница", "ru", "винницы виннице винницу винницей"),
    ("черновцы", "ru", "черновцов черновцах"),
])
def test_case_forms(name, language, expected):
    assert set(expected.split()) <= forms(name, language)
