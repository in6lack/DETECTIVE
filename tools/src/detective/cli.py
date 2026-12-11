"""Команды канала: `detective voice|check|estimate|retake|choose`."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from detective.config import Config
from detective.errors import DetectiveError
from detective.lock import exclusive
from detective.voicing.elevenlabs import ElevenLabs, read_key
from detective.voicing.recognition import Whisper
from detective.voicing.studio import Studio

ROOT = Path(__file__).resolve().parents[3]


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="detective", description="Инструменты канала DETECTIVE")
    commands = top.add_subparsers(dest="command", required=True)
    for name, about in (
        ("voice", "озвучить недостающее и собрать сцену или всю серию"),
        ("check", "найти реплики, где сказано не то, что написано; знаков не тратит"),
        ("estimate", "сколько знаков уйдёт на недостающее; ничего не тратит"),
    ):
        command = commands.add_parser(name, help=about)
        command.add_argument("case", help="папка дела в cases/")
        command.add_argument("--scene", type=int, help="номер сцены; без него — вся серия")
    for name, about in (
        ("retake", "записать отрывок ещё раз, прежние дубли остаются"),
        ("choose", "взять в серию другой дубль отрывка"),
    ):
        command = commands.add_parser(name, help=about)
        command.add_argument("case", help="папка дела в cases/")
        command.add_argument("scene", type=int)
        command.add_argument("fragment", type=int)
        if name == "choose":
            command.add_argument("take", type=int)
    return top


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)

    def service(config: Config) -> ElevenLabs:
        settings = config.voicing.service
        return ElevenLabs(settings, read_key(ROOT / settings.key_file, settings.key_var))

    def recognizer(config: Config) -> Whisper:
        return Whisper(config.voicing.recognition)

    def say(text: str) -> None:
        print(text, flush=True)

    try:
        studio = Studio(ROOT, args.case, service, recognizer, say)
        if args.command == "estimate":
            found = studio.estimate(args.scene)
            say(
                f"отрывков {found.fragments}, знаков текста {found.chars}, уйдёт до {found.price} знаков подписки; "
                f"осталось {studio.remaining()}, запас {studio.config.voicing.service.reserve}"
            )
            return 0
        with exclusive(studio.out / ".lock"):
            match args.command:
                case "voice":
                    studio.voice(args.scene)
                case "check":
                    studio.check(args.scene)
                case "retake":
                    studio.retake(args.scene, args.fragment)
                case "choose":
                    studio.choose(args.scene, args.fragment, args.take)
    except DetectiveError as exc:
        print(f"отказ: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
