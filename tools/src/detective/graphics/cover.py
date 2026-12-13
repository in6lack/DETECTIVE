"""Обложка серии (`docs/ARCHIVE/TZ-release.md`, US-2): выбранный дубль иллюстрации, вопрос и пометка — что на ней, пишет
`cases/<дело>/cover.yaml`, рисует вид страницы `cover`."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import Field

from detective.config import GraphicsConfig, Strict, load
from detective.errors import DetectiveError
from detective.files import digest, fingerprint
from detective.graphics.gallery import Gallery
from detective.graphics.jobs import KEY_CHARS, PAGE, parts
from detective.graphics.storyboard import PictureEntry

COVER = "cover.yaml"  # в папке дела
VIEW = "cover"  # вид страницы
LABEL = "обложка"  # так отрисовщик называет её в отчёте и в отказе


class Cover(Strict):
    picture: str  # имя картинки из pictures.yaml, с выбранным дублем
    question: str = Field(min_length=1)  # вопрос внизу; последний знак вопроса — красный
    tag: str = Field(min_length=1)  # пометка на красной плашке


def read_cover(case: Path, pictures: dict[str, PictureEntry]) -> Cover:
    """Что на обложке. Картинки нет, у неё нет дубля или не отмечены лица — отказ с причиной."""
    cover = load(case / COVER, Cover)
    entry = pictures.get(cover.picture)
    if entry is None:
        known = ", ".join(sorted(pictures)) or "ни одной"
        raise DetectiveError(f"{COVER}: нет картинки {cover.picture}, есть: {known}")
    if entry.take is None:
        raise DetectiveError(f"{COVER}: у картинки {cover.picture} не выбран дубль — впишите take в pictures.yaml")
    if entry.faces is None:
        raise DetectiveError(f"{COVER}: у картинки {cover.picture} не отмечены лица — faces в pictures.yaml")
    return cover


class CoverJob:
    """Задание отрисовщику: один кадр обложки. Кадр лежит под отпечатком всего, от чего зависит, — картинки, слов,
    модулей страницы, кадра, — поэтому повторная сборка без перемен не рисует ничего."""

    def __init__(
        self, root: Path, out: Path, cover: Cover, entry: PictureEntry, config: GraphicsConfig, min_px: float
    ) -> None:
        assert entry.take is not None and entry.faces is not None  # иначе read_cover отказал бы
        image = Gallery(out, cover.picture, config).file(entry.take)
        if not image.is_file():
            raise DetectiveError(f"нет дубля {entry.take} картинки {cover.picture}: {image.relative_to(root)}")
        self._root = root
        faces = [] if entry.faces == "none" else [face.model_dump(mode="json") for face in entry.faces]
        self.view: dict[str, Any] = {
            "kind": VIEW,
            "image": self._path(image),
            "faces": faces,
            "question": cover.question,
            "tag": cover.tag,
            "smallest": min_px,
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
        self.folder = out / "film" / "cover"
        self.still = self.folder / f"{key[:KEY_CHARS]}.jpg"
        self._frame = config.frame.model_dump()

    def job(self) -> dict[str, Any]:
        still = {"frame": 0, "file": self._path(self.still)}
        shot = {"label": LABEL, "view": self.view, "stills": [still], "clip": None}
        return {"frame": self._frame, "encode": [], "shots": [shot]}

    def _path(self, file: Path) -> str:
        return file.relative_to(self._root).as_posix()
