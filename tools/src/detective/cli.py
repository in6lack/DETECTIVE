"""Команды канала: `detective` voice, check, estimate, retake, choose, shots, picture, faces, draft, accept, film,
subtitles, cover."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from detective.config import Config, GraphicsConfig, PictureConfig
from detective.errors import DetectiveError
from detective.graphics.generator import StableDiffusion
from detective.graphics.renderer import Chrome
from detective.graphics.studio import Graphics
from detective.lock import exclusive
from detective.voicing.elevenlabs import ElevenLabs, read_key
from detective.voicing.recognition import Whisper
from detective.voicing.studio import Studio

ROOT = Path(__file__).resolve().parents[3]
WORK = "дело (01-london или cases/01-london) или загадка (shorts/01-broken-window)"


def parser() -> argparse.ArgumentParser:
    top = argparse.ArgumentParser(prog="detective", description="Инструменты канала DETECTIVE")
    commands = top.add_subparsers(dest="command", required=True)
    for name, about in (
        ("voice", "озвучить недостающее и собрать сцену или всю серию"),
        ("check", "найти реплики, где сказано не то, что написано; знаков не тратит"),
        ("estimate", "сколько знаков уйдёт на недостающее; ничего не тратит"),
        ("shots", "проверить раскадровку и показать планы со временем; ничего не рисует"),
        ("draft", "черновик: неподвижные кадры с номерами планов под звук"),
        ("film", "чистовик сцены или серии: только нарисованные и сверенные планы"),
    ):
        command = commands.add_parser(name, help=about)
        command.add_argument("work", help=WORK)
        command.add_argument("--scene", type=int, help="номер сцены; без него — вся серия или загадка")
    for name, about in (
        ("retake", "записать отрывок ещё раз, прежние дубли остаются"),
        ("choose", "взять в серию другой дубль отрывка"),
    ):
        command = commands.add_parser(name, help=about)
        command.add_argument("work", help=WORK)
        command.add_argument("scene", type=int)
        command.add_argument("fragment", type=int)
        if name == "choose":
            command.add_argument("take", type=int)
    command = commands.add_parser("picture", help="нарисовать дубли иллюстрации или внести дубль со стороны")
    command.add_argument("work", help=WORK)
    command.add_argument("names", nargs="+", help="имена иллюстраций в pictures.yaml: пачкой быстрее, чем по одной")
    way = command.add_mutually_exclusive_group()
    way.add_argument("--takes", type=_count, help="сколько дублей; без него — сколько в config.yaml")
    way.add_argument("--from", dest="source", type=Path, help="внести дубль из файла: в папке картинки или полный путь")
    command.add_argument("--note", default="", help="откуда дубль со стороны: чем и по какому образцу нарисован")
    command = commands.add_parser("faces", help="листы лиц: каждый овал выбранного дубля крупно, до угля и после")
    command.add_argument("work", help=WORK)
    command.add_argument("names", nargs="*", help="имена картинок; без них — все, у которых отмечены лица")
    command = commands.add_parser("subtitles", help="английские и русские субтитры серии по её чистовику")
    command.add_argument("work", help=WORK)
    command = commands.add_parser("cover", help="три варианта обложки серии из cover.yaml дела")
    command.add_argument("work", help=WORK)
    command = commands.add_parser("accept", help="отметить план сверенным со сценарием")
    command.add_argument("work", help=WORK)
    command.add_argument("plan", help="сцена и номер или имя плана: 4.3 или 4.hall")
    return top


def _count(text: str) -> int:
    if (number := int(text)) < 1:
        raise argparse.ArgumentTypeError("нужен хотя бы один")
    return number


def main(argv: list[str] | None = None) -> int:
    args = parser().parse_args(argv)

    def service(config: Config) -> ElevenLabs:
        settings = config.voicing.service
        return ElevenLabs(settings, read_key(ROOT / settings.key_file, settings.key_var))

    def recognizer(config: Config) -> Whisper:
        return Whisper(config.voicing.recognition)

    def renderer(config: GraphicsConfig) -> Chrome:
        return Chrome(ROOT, config.chrome, say)

    def generator(config: PictureConfig) -> StableDiffusion:
        return StableDiffusion(ROOT, config)

    def say(text: str) -> None:
        print(text, flush=True)

    try:
        if args.command == "picture" and args.source is not None and len(args.names) > 1:
            raise DetectiveError("со стороны (--from) вносят одну картинку за раз")
        studio = Studio(ROOT, args.work, service, recognizer, say)
        graphics = Graphics(studio, renderer, generator, say)
        if args.command == "shots":
            graphics.shots(args.scene)
            return 0
        if args.command == "estimate":
            found = studio.estimate(args.scene)
            say(
                f"отрывков {found.fragments}, знаков текста {found.chars}, уйдёт до {found.price} знаков подписки; "
                f"осталось {studio.remaining()}, запас {studio.config.voicing.service.reserve}"
            )
            return 0
        with exclusive(studio.out / ".lock", f"с {studio.work.label} уже идёт работа"):
            match args.command:
                case "voice":
                    studio.voice(args.scene)
                case "draft":
                    graphics.draft(args.scene)
                case "film":
                    graphics.film(args.scene)
                case "picture" if args.source is not None:
                    graphics.bring(args.names[0], args.source, args.note)
                case "picture":
                    graphics.picture(args.names, args.takes)
                case "faces":
                    graphics.faces(args.names)
                case "accept":
                    graphics.accept(args.plan)
                case "subtitles":
                    graphics.subtitles()
                case "cover":
                    graphics.cover()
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
