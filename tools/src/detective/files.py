"""Файлы: запись целиком или никак, отпечатки содержимого."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
from typing import Any


def write(path: Path, data: bytes) -> None:
    """Запись целиком или никак: оборванный процесс не оставит половину файла."""
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_bytes(data)
    tmp.replace(path)


def digest(path: Path) -> str:
    """Отпечаток файла."""
    with path.open("rb") as file:
        return hashlib.file_digest(file, "sha256").hexdigest()


def fingerprint(value: Any) -> str:
    """Отпечаток значения: одинаковые значения — одинаковый отпечаток."""
    source = json.dumps(value, ensure_ascii=False, sort_keys=True)
    return hashlib.sha256(source.encode()).hexdigest()
