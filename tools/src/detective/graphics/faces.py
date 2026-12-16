"""Лист лиц: выбранный дубль иллюстрации с овалами и каждое лицо крупно — до угля и после (ФТ-6).

На плане лицо бывает в пятнадцать точек, и промах овала на нём не виден: в первой серии так прошло полтора десятка
ошибок. Лист рисует вид страницы `faces`: первая клетка — картинка целиком, с номерами овалов и границей, до которой
доходит уголь, — по ней видно и забытое лицо; дальше по клетке на лицо. Имя листа — отпечаток дубля и овалов: сменился
дубль или овал — листа нет, и `accept` плана с этой картинкой не принимает, пока лица не посмотрели заново.
"""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Any

from detective.config import GraphicsConfig
from detective.files import digest, fingerprint
from detective.graphics.gallery import tile
from detective.graphics.jobs import KEY_CHARS, PAGE, parts

VIEW = "faces"  # вид страницы
SHEET = "faces-"  # лист в папке картинки: faces-<отпечаток>.jpg
JOB = ".faces.json"
WHOLE = "картинка"  # подпись первой клетки


class FacesJob:
    """Задание отрисовщику: кадр 0 — вся картинка, кадр N — лицо N."""

    def __init__(self, root: Path, image: Path, faces: list[dict[str, Any]], config: GraphicsConfig) -> None:
        self._root, self._config, self._count = root, config, len(faces)
        self.name = image.parent.name
        self.folder = image.parent
        self.view: dict[str, Any] = {
            "kind": VIEW,
            "image": self._path(image),
            "faces": faces,
            "length": len(faces) + 1,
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
                "sheet": config.pictures.sheet.model_dump(),
                "modules": [[self._path(file), digest(file)] for file in modules],
            }
        )
        self.sheet = self.folder / f"{SHEET}{key[:KEY_CHARS]}.jpg"
        self.file = self.folder / JOB

    def job(self) -> dict[str, Any]:
        stills = [{"frame": number, "file": self._path(file)} for number, file in enumerate(self._stills())]
        shot = {"label": f"лица {self.name}", "view": self.view, "stills": stills, "clip": None}
        return {"frame": self._config.frame.model_dump(), "encode": [], "shots": [shot]}

    def assemble(self) -> None:
        """Сложить нарисованные кадры в лист и убрать их, задание и прежние листы."""
        frame, stills = self._config.frame, self._stills()
        labels = [WHOLE, *(f"лицо {number}" for number in range(1, self._count + 1))]
        cells = dict(zip(labels, stills, strict=True))
        tile(cells, frame.height / frame.width, self.sheet, self._config, below=True)  # вверху кадра — головы
        for old in self.folder.glob(f"{SHEET}*.jpg"):
            if old != self.sheet:
                old.unlink()
        for file in (*stills, self.file):
            file.unlink()

    def _stills(self) -> list[Path]:
        return [self.folder / f".{self.sheet.stem}-{number}.jpg" for number in range(self._count + 1)]

    def _path(self, file: Path) -> str:
        return file.relative_to(self._root).as_posix()


def portraits(view: Any) -> Iterator[tuple[str, list[dict[str, Any]]]]:
    """Картинки с отмеченными лицами, что есть в виде плана, — во весь кадр, на карточках, в описи: путь и овалы."""
    if isinstance(view, dict):
        if view.get("image") and view.get("faces"):
            yield view["image"], view["faces"]
        for value in view.values():
            yield from portraits(value)
    elif isinstance(view, list):
        for value in view:
            yield from portraits(value)
