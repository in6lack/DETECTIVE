"""Обложки серии (`docs/ARCHIVE/TZ-release.md`, US-2): три варианта для A/B-теста YouTube, каждый со своим заголовком
(`cases/README.md`, принцип 18). Что на них, пишет `cases/<дело>/cover.yaml`: выбранный дубль иллюстрации и, если нужны,
слова на полосе и пометка; рисует вид страницы `cover`."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from pydantic import Field

from detective.config import CoverConfig, GraphicsConfig, Strict, load
from detective.errors import DetectiveError
from detective.files import digest, fingerprint
from detective.graphics.gallery import Gallery
from detective.graphics.jobs import KEY_CHARS, PAGE, parts
from detective.graphics.storyboard import PictureEntry, Share, Zoom

COVER = "cover.yaml"  # в папке дела
VIEW = "cover"  # вид страницы
LABEL = "обложка"  # так отрисовщик называет её в отчёте и в отказе, за ней — вариант
TITLE_MAX = 100  # знаков в названии ролика: предел YouTube

type Words = Annotated[str, Field(min_length=1)]


class Cover(Strict):
    title: str = Field(min_length=1, max_length=TITLE_MAX)  # заголовок ролика, с которым обложка идёт парой
    picture: str  # имя картинки из pictures.yaml, с выбранным дублем
    words: Words | None = None  # на полосе бумаги внизу; последний знак вопроса — красный; нет слов — нет полосы
    tag: Words | None = None  # пометка на красной плашке
    zoom: Zoom = 1.0  # крупность картинки
    focus: tuple[Share, Share] = (0.5, 0.5)  # к какой точке картинка увеличена


class Covers(Strict):
    """Три обещания зрителю; порядок — порядок загрузки: при ничьей YouTube оставляет первый."""

    challenge: Cover  # вызов: «я угадаю»
    genre: Cover  # жанр: «люблю такое», заголовок из слов, которые ищут
    story: Cover  # история: «что там случилось?»

    def variants(self) -> dict[str, Cover]:
        return {"challenge": self.challenge, "genre": self.genre, "story": self.story}


def read_covers(case: Path, pictures: dict[str, PictureEntry]) -> dict[str, Cover]:
    """Что на обложках, по вариантам. Картинки нет, у неё нет дубля или не отмечены лица — отказ с причиной."""
    covers = load(case / COVER, Covers).variants()
    for cover in covers.values():
        _check(cover, pictures)
    return covers


def _check(cover: Cover, pictures: dict[str, PictureEntry]) -> None:
    entry = pictures.get(cover.picture)
    if entry is None:
        known = ", ".join(sorted(pictures)) or "ни одной"
        raise DetectiveError(f"{COVER}: нет картинки {cover.picture}, есть: {known}")
    if entry.take is None:
        raise DetectiveError(f"{COVER}: у картинки {cover.picture} не выбран дубль — впишите take в pictures.yaml")
    if entry.faces is None:
        raise DetectiveError(f"{COVER}: у картинки {cover.picture} не отмечены лица — faces в pictures.yaml")


class CoverJob:
    """Задание отрисовщику: кадр одного варианта обложки. Кадр лежит под отпечатком всего, от чего зависит, —
    картинки, слов, модулей страницы, кадра, — поэтому повторная сборка без перемен не рисует ничего."""

    def __init__(
        self,
        root: Path,
        out: Path,
        variant: str,
        cover: Cover,
        entry: PictureEntry,
        config: GraphicsConfig,
        limits: CoverConfig,
    ) -> None:
        assert entry.take is not None and entry.faces is not None  # иначе read_covers отказал бы
        image = Gallery(out, cover.picture, config).file(entry.take)
        if not image.is_file():
            raise DetectiveError(f"нет дубля {entry.take} картинки {cover.picture}: {image.relative_to(root)}")
        self._root, self._variant = root, variant
        faces = [] if entry.faces == "none" else [face.model_dump(mode="json") for face in entry.faces]
        self.view: dict[str, Any] = {
            "kind": VIEW,
            "image": self._path(image),
            "faces": faces,
            "words": cover.words,
            "tag": cover.tag,
            "zoom": cover.zoom,
            "focus": list(cover.focus),
            "smallest": limits.min_px,
            "badge": limits.badge,
            "length": 1,
            "reveal": 0,
            "events": [],
        }
        page = root / PAGE
        modules = sorted(parts(page / "page.js") | parts(page / "views" / f"{VIEW}.js"))
        key = fingerprint(
            {
                "view": self.view,
                "image": digest(image),
                "frame": config.frame.model_dump(),
                "modules": [[self._path(file), digest(file)] for file in modules],
            }
        )
        self.still = out / "film" / "cover" / f"{key[:KEY_CHARS]}.jpg"

    def shot(self) -> dict[str, Any]:
        still = {"frame": 0, "file": self._path(self.still)}
        return {"label": f"{LABEL} {self._variant}", "view": self.view, "stills": [still], "clip": None}

    def _path(self, file: Path) -> str:
        return file.relative_to(self._root).as_posix()
