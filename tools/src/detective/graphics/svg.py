"""Картинка загадки — SVG, нарисованный кодом (`docs/TZ/shorts.md`, ФТ-3, ФТ-5).

Исходник лежит в `shorts/<загадка>/pictures/` и зовёт общие детали `<use href="parts.svg#lazar"/>`. Сборка подставляет
символы деталей со всем, на что они ссылаются, и пишет готовый файл в `out/`: страница берёт файлы только оттуда, а
отпечаток плана и сверки — от собранного файла, поэтому правка детали перерисовывает её картинки и снимает их отметки.

Красное до слов выдаёт разгадку: красный цвет можно только внутри разрешённых символов, пришедших из деталей (галстук
Лазара), и только в них самих: краску галстука нельзя взять снаружи ни `url(#…)`, ни `<use>`.
"""

from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET
from collections.abc import Iterator
from pathlib import Path

from detective.config import RedConfig
from detective.errors import DetectiveError

SVG, XLINK = "http://www.w3.org/2000/svg", "http://www.w3.org/1999/xlink"
HREFS = ("href", f"{{{XLINK}}}href")
COLORED = ("fill", "stroke", "stop-color", "flood-color", "lighting-color", "color")  # атрибуты с цветом
# Элементы, где цвет не проверить или он не наш: стили, чужие картинки, фильтры и анимация меняют цвет без атрибутов.
FORBIDDEN = ("style", "image", "foreignObject", "script", "filter", "animate", "animateColor", "set")
RED = (0xB3, 0x12, 0x1D)  # красный канала
WORDS = ("none", "transparent", "currentcolor", "inherit")  # цвета словом, в которых красного нет
HEX = re.compile(r"#([0-9a-fA-F]{3,4}|[0-9a-fA-F]{6}|[0-9a-fA-F]{8})")
NUMBER = r"\s*(\d+(?:\.\d+)?)\s*"
RGB = re.compile(rf"rgba?\({NUMBER},{NUMBER},{NUMBER}(?:,{NUMBER})?\)")
CHANNEL = 255  # больше канала не бывает: rgb(999, 0, 0) рисуется как rgb(255, 0, 0)
URL = re.compile(r"url\(\s*#([^)\s]+)\s*\)")
LINK = re.compile(r"^#(.+)$")

ET.register_namespace("", SVG)
ET.register_namespace("xlink", XLINK)


def build(source: Path, parts: Path, red: RedConfig) -> bytes:
    """Собранная картинка: детали подставлены, красное проверено. Отказ — с местом."""
    picture = _parse(source)
    root = picture.getroot()
    for size in ("width", "height"):
        if not re.fullmatch(r"\d+(\.\d+)?", root.get(size, "")):
            raise DetectiveError(f"{source.name}: у картинки нет {size} числом: без него страница не знает её размер")
    wanted = _wanted(root, parts.name, source.name)
    brought = _bring(root, wanted, parts, source.name) if wanted else []
    _check_red(root, red, source.name, brought)
    data: bytes = ET.tostring(root, encoding="utf-8", xml_declaration=True)
    return data


def _parse(file: Path) -> ET.ElementTree[ET.Element]:
    try:
        return ET.parse(file)
    except FileNotFoundError as exc:
        raise DetectiveError(f"нет файла {file}") from exc
    except ET.ParseError as exc:
        raise DetectiveError(f"{file} не разобран: {exc}") from exc


def _wanted(root: ET.Element, parts: str, name: str) -> list[str]:
    """Детали, которые зовёт картинка; ссылки на них становятся своими: `parts.svg#lazar` → `#lazar`."""
    wanted: list[str] = []
    for element in root.iter():
        for attribute in HREFS:
            link = element.get(attribute)
            if link is None or link.startswith("#"):
                continue
            file, _, part = link.partition("#")
            if file != parts or not part:
                raise DetectiveError(f"{name}: ссылка {link} — не на деталь {parts}#…")
            element.set(attribute, f"#{part}")
            if part not in wanted:
                wanted.append(part)
    return wanted


def _bring(root: ET.Element, wanted: list[str], parts: Path, name: str) -> list[ET.Element]:
    """Положить в defs картинки символы деталей и всё, на что они ссылаются, в порядке файла деталей; вернуть
    положенное."""
    found = {element.get("id"): element for element in _parse(parts).getroot().iter() if element.get("id")}
    needed: set[str] = set()
    ahead = list(wanted)
    while ahead:
        part = ahead.pop()
        if part in needed:
            continue
        if part not in found:
            raise DetectiveError(f"{name}: нет детали {part} в {parts.name}")
        needed.add(part)
        ahead += [link for element in found[part].iter() for link in _links(element)]
    chosen = [found[part] for part in found if part in needed]
    nested = {child for element in chosen for child in element.iter() if child is not element}
    brought = [element for element in chosen if element not in nested]  # вложенная деталь приедет со своим символом
    own = {element.get("id", "") for element in root.iter()} - {""}
    theirs = {child.get("id", "") for element in brought for child in element.iter()} - {""}
    if clash := sorted(own & theirs):
        raise DetectiveError(f"{name}: id {', '.join(clash)} уже заняты деталями {parts.name}")
    defs = root.find(f"{{{SVG}}}defs")
    if defs is None:
        defs = ET.Element(f"{{{SVG}}}defs")
        root.insert(0, defs)
    defs.extend(brought)
    return brought


def _links(element: ET.Element) -> Iterator[str]:
    """Id, на которые ссылается элемент: `href="#x"` и `url(#x)`."""
    for attribute in HREFS:
        if (link := LINK.match(element.get(attribute, ""))) is not None:
            yield link[1]
    for value in element.attrib.values():
        yield from URL.findall(value)


def _check_red(root: ET.Element, red: RedConfig, name: str, brought: list[ET.Element]) -> None:
    """Красное — только в разрешённых символах, пришедших из деталей; снаружи в них не заглядывают."""
    symbols = [child for element in brought for child in element.iter() if child.tag == f"{{{SVG}}}symbol"]
    roots = [symbol for symbol in symbols if symbol.get("id") in red.allowed]
    allowed = {child for element in roots for child in element.iter()}
    inside = {child.get("id", ""): child for child in allowed if child not in roots and child.get("id")}
    for element in root.iter():
        tag = element.tag.rpartition("}")[2]
        where = f"{name}: <{tag}{' id=' + repr(element.get('id')) if element.get('id') else ''}>"
        if tag in FORBIDDEN:
            raise DetectiveError(f"{where}: в картинке загадки нет {', '.join(FORBIDDEN)} — цвет должен быть виден")
        if "style" in element.attrib:
            raise DetectiveError(f"{where}: атрибут style — цвета пишутся атрибутами fill, stroke, stop-color")
        if element in allowed:
            continue
        if taken := sorted({link for link in _links(element) if link in inside}):
            within = ", ".join(red.allowed)
            raise DetectiveError(f"{where}: берёт {', '.join(taken)} изнутри {within} — красное можно только там")
        for attribute in COLORED:
            value = element.get(attribute)
            if value is not None and is_red(value, red.delta_e, f"{where} {attribute}"):
                raise DetectiveError(f"{where}: {attribute}={value} — красное до слов выдаёт разгадку")


def is_red(value: str, delta_e: float, where: str) -> bool:
    """Красный ли цвет. Цвет словом, кроме тех, где красного нет, — отказ: его не проверить."""
    text = URL.sub("", value).strip()
    if not text or text.lower() in WORDS:
        return False
    if (found := HEX.fullmatch(text)) is not None:
        digits = found[1]
        if len(digits) <= 4:
            digits = "".join(char * 2 for char in digits)
        rgb = (int(digits[0:2], 16), int(digits[2:4], 16), int(digits[4:6], 16))
    elif (found := RGB.fullmatch(text)) is not None:
        r, g, b = (min(CHANNEL, round(float(found[channel]))) for channel in (1, 2, 3))
        rgb = (r, g, b)
    else:
        raise DetectiveError(f"{where}: цвет «{value}» — пишите числом, #rrggbb или rgb(): словом его не проверить")
    return distance(rgb, RED) < delta_e


def distance(a: tuple[int, int, int], b: tuple[int, int, int]) -> float:
    """Разница цветов ΔE76: расстояние в пространстве Lab, где оно близко к тому, как цвет видит глаз."""
    return math.dist(_lab(a), _lab(b))


def _lab(rgb: tuple[int, int, int]) -> tuple[float, float, float]:
    def linear(channel: int) -> float:
        c = channel / 255
        return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4

    r, g, b = (linear(c) for c in rgb)
    x = (0.4124 * r + 0.3576 * g + 0.1805 * b) / 0.95047
    y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    z = (0.0193 * r + 0.1192 * g + 0.9505 * b) / 1.08883

    def f(t: float) -> float:
        return t ** (1 / 3) if t > (6 / 29) ** 3 else t / (3 * (6 / 29) ** 2) + 4 / 29

    fx, fy, fz = f(x), f(y), f(z)
    return 116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)
