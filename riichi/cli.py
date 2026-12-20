"""Command-line entry points for scoring, the desktop app, and the vision pipeline."""

import argparse
import json
import sys
from contextlib import redirect_stdout
from dataclasses import asdict
from pathlib import Path

from .dataset import prepare_dataset
from .hand import EVENT_METHOD, Hand, Rules, WinContext
from .scoring import analyze
from .tiles import CLASS_NAMES, Wind
from .vision import detect_image, evaluate_detector, train_detector


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="riichi", description="Riichi Mahjong hand analysis and tile detection")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("gui", help="open the desktop app")

    manual = commands.add_parser("analyze", help="analyze a hand written as mpsz tile notation")
    manual.add_argument("tiles", help="tiles outside declared melds, including the win tile when present")
    manual.add_argument("--win", default="", help="winning tile, for example 8s")
    _hand_options(manual)

    recognize = commands.add_parser("recognize", help="list detected tiles from a single-row hand photo")
    _image_options(recognize)
    photo = commands.add_parser("analyze-image", help="analyze the detected tiles in a photo")
    _image_options(photo)
    _hand_options(photo)
    winning = photo.add_mutually_exclusive_group()
    winning.add_argument("--win", default="", help="winning tile code")
    winning.add_argument("--win-index", type=int, help="winning tile position from the left, starting at 1")
    commands.add_parser("classes", help="print the numbered YOLO tile labels")

    prepare = commands.add_parser("prepare-data", help="validate YOLO annotations and generate dataset YAML")
    prepare.add_argument("dataset", type=Path)
    train = commands.add_parser("train", help="train a YOLO11 detector explicitly")
    train.add_argument("dataset", type=Path)
    train.add_argument("--output", type=Path, default=Path("runs"))
    train.add_argument("--initial-weights", type=Path)
    train.add_argument("--epochs", type=int, default=50)
    train.add_argument("--batch-size", type=int, default=8)
    train.add_argument("--seed", type=int, default=42)
    _runtime_options(train)

    evaluate = commands.add_parser("evaluate", help="evaluate a trained checkpoint on labeled images")
    evaluate.add_argument("dataset", type=Path)
    evaluate.add_argument("--weights", type=Path, required=True)
    evaluate.add_argument("--split", choices=("test", "val"), default="test")
    _runtime_options(evaluate)

    args = parser.parse_args(argv)
    try:
        if args.command == "gui":
            try:
                from .gui import launch
            except ImportError as error:
                raise RuntimeError('Install the desktop GUI with python -m pip install -e ".[gui]".') from error
            return launch()
        with redirect_stdout(sys.stderr):
            result = _run_command(args)
    except (ValueError, OSError, RuntimeError) as error:
        parser.exit(2, f"riichi: {error}\n")

    encoding = sys.stdout.encoding or "utf-8"
    print(json.dumps(result, indent=2, ensure_ascii=not encoding.lower().startswith("utf")))
    return 0


def _run_command(args: argparse.Namespace):
    if args.command == "classes":
        return dict(enumerate(CLASS_NAMES))
    if args.command == "prepare-data":
        return asdict(prepare_dataset(args.dataset))
    if args.command == "train":
        return train_detector(
            args.dataset, output=args.output, initial_weights=args.initial_weights,
            epochs=args.epochs, batch_size=args.batch_size, seed=args.seed,
            image_size=args.image_size, device=args.device,
        )
    if args.command == "evaluate":
        return evaluate_detector(args.dataset, args.weights, split=args.split, image_size=args.image_size, device=args.device)
    if args.command == "analyze":
        return _analyze(args.tiles, args.win, args)

    detections = detect_image(
        args.photo, args.weights, confidence=args.confidence, image_size=args.image_size, device=args.device,
    )
    tiles = " ".join(detection.tile for detection in detections)
    output = {"tiles": tiles, "detections": [asdict(detection) for detection in detections]}
    if args.command == "analyze-image":
        win = args.win
        if args.win_index is not None:
            if not 1 <= args.win_index <= len(detections):
                raise ValueError(f"Winning position must be within the {len(detections)} detections.")
            win = detections[args.win_index - 1].tile
        output["analysis"] = _analyze(tiles, win, args)
    return output


def _analyze(tiles: str, winning: str, args: argparse.Namespace) -> dict:
    hand = Hand.from_text(
        tiles, winning=winning, melds=tuple(args.meld), dora=args.dora, ura_dora=args.ura,
        dora_input=args.dora_input, nuki=args.nuki,
    )
    context = WinContext(
        method=args.method, seat_wind=Wind[args.seat], round_wind=Wind[args.round],
        riichi=args.riichi, ippatsu=args.ippatsu, event=args.event,
        honba=args.honba, riichi_sticks=args.riichi_sticks,
        discarder=Wind[args.discarder] if args.discarder else None,
        pao_seat=Wind[args.pao_seat] if args.pao_seat else None,
    )
    rules = Rules(
        players=3 if args.game == "sanma" else 4,
        open_tanyao=args.open_tanyao, red_dora=args.red_dora, ura_dora=args.ura_dora,
        kiriage=args.kiriage, kazoe_yakuman=args.kazoe_yakuman, double_yakuman=args.double_yakuman,
        pao=args.pao, renhou=args.renhou, daisharin=args.daisharin,
        daisharin_other_suits=args.daisharin_other_suits, daichisei=args.daichisei,
    )
    return asdict(analyze(hand, context, rules))


def _hand_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--game", choices=("yonma", "sanma"), default="yonma")
    parser.add_argument("--method", choices=("ron", "tsumo"), default="ron")
    parser.add_argument("--seat", type=str.upper, choices=tuple(Wind.__members__), default="S")
    parser.add_argument("--round", type=str.upper, choices=tuple(Wind.__members__), default="E")
    parser.add_argument("--discarder", type=str.upper, choices=tuple(Wind.__members__))
    parser.add_argument("--pao-seat", type=str.upper, choices=tuple(Wind.__members__))
    parser.add_argument("--meld", action="append", default=[], help="repeat for each declared chi, pon, kan or ankan")
    parser.add_argument("--dora", default="", help="dora indicators or tile types, in mpsz notation")
    parser.add_argument("--ura", default="", help="ura-dora indicators or tile types, in mpsz notation")
    parser.add_argument("--dora-input", choices=("indicators", "tiles"), default="indicators")
    parser.add_argument("--nuki", default=0, type=int, help="number of North tiles extracted in Sanma")
    parser.add_argument("--riichi", default=0, type=int, choices=(0, 1, 2))
    parser.add_argument("--ippatsu", action="store_true")
    parser.add_argument("--event", default="normal", choices=("normal", *EVENT_METHOD))
    parser.add_argument("--honba", default=0, type=int)
    parser.add_argument("--riichi-sticks", default=0, type=int)
    parser.add_argument("--renhou", choices=("off", "five_han", "yakuman"), default="off")
    defaults = Rules()
    for field in (
        "open_tanyao", "red_dora", "ura_dora", "kiriage", "kazoe_yakuman", "double_yakuman",
        "pao", "daisharin", "daisharin_other_suits", "daichisei",
    ):
        parser.add_argument(
            "--" + field.replace("_", "-"), action=argparse.BooleanOptionalAction, default=getattr(defaults, field),
        )


def _runtime_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--device", default="cpu", help="Ultralytics device, such as cpu or 0")
    parser.add_argument("--image-size", type=int, default=1280)


def _image_options(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("photo", type=Path)
    parser.add_argument("--weights", type=Path, required=True)
    parser.add_argument("--confidence", type=float, default=0.5)
    _runtime_options(parser)
