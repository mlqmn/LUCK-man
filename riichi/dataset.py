"""Validate annotated photo splits and build an Ultralytics dataset file."""

import json
from collections import Counter
from dataclasses import dataclass
from math import isfinite
from pathlib import Path
from tempfile import NamedTemporaryFile

from .tiles import CLASS_NAMES

IMAGE_SUFFIXES = frozenset({".jpg", ".jpeg", ".png", ".bmp", ".webp", ".tif", ".tiff"})


@dataclass(frozen=True)
class SplitSummary:
    images: int
    objects: int
    missing_classes: tuple[str, ...]


@dataclass(frozen=True)
class DatasetSummary:
    yaml_path: str
    splits: dict[str, SplitSummary]


def prepare_dataset(root: Path, *, require_test: bool = False) -> DatasetSummary:
    root = root.resolve()
    if not root.is_dir():
        raise ValueError(f"Dataset directory does not exist: {root}")
    split_names = ["train", "val"]
    if require_test or any((root / folder / "test").exists() for folder in ("images", "labels")):
        split_names.append("test")
    splits = {name: _summarize_split(root, name) for name in split_names}
    config = {
        "path": root.as_posix(),
        **{name: f"images/{name}" for name in split_names},
        "names": list(CLASS_NAMES),
    }
    yaml_path = root / "riichi.generated.yaml"
    # JSON is valid YAML and keeps this command independent of vision packages.
    temporary = None
    try:
        with NamedTemporaryFile(mode="w", encoding="utf-8", dir=root, delete=False) as stream:
            temporary = Path(stream.name)
            json.dump(config, stream, indent=2)
            stream.write("\n")
        temporary.replace(yaml_path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)
    return DatasetSummary(str(yaml_path), splits)


def _summarize_split(root: Path, split: str) -> SplitSummary:
    image_dir = root / "images" / split
    label_dir = root / "labels" / split
    if not image_dir.is_dir() or not label_dir.is_dir():
        raise ValueError(f"Create both images/{split} and labels/{split}.")
    images = _files_by_stem(image_dir, IMAGE_SUFFIXES)
    if not images:
        raise ValueError(f"No supported images found in {image_dir}.")
    labels = _files_by_stem(label_dir, frozenset({".txt"}))
    if any(label.suffix != ".txt" for label in labels.values()):
        raise ValueError(f"Use lowercase .txt extensions for annotations in {label_dir}.")
    missing = images.keys() - labels.keys()
    if missing:
        image = images[min(missing)]
        raise ValueError(f"Missing annotation for {image}. Use an empty .txt for a background image.")
    orphaned = labels.keys() - images.keys()
    if orphaned:
        raise ValueError(f"Annotation has no matching image: {labels[min(orphaned)]}")

    classes = Counter()
    for label in labels.values():
        classes.update(_read_classes(label))
    if not classes:
        raise ValueError(f"Add at least one annotated tile to the {split} split.")
    return SplitSummary(
        images=len(images),
        objects=classes.total(),
        missing_classes=tuple(name for index, name in enumerate(CLASS_NAMES) if not classes[index]),
    )


def _files_by_stem(directory: Path, suffixes: frozenset[str]) -> dict[str, Path]:
    files = {}
    for path in sorted(directory.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in suffixes:
            continue
        key = path.relative_to(directory).with_suffix("").as_posix()
        if key in files:
            raise ValueError(f"Duplicate annotation stem: {files[key]} and {path}")
        files[key] = path
    return files


def _read_classes(path: Path) -> list[int]:
    classes = []
    boxes = set()
    for line_number, line in enumerate(path.read_text(encoding="utf-8-sig").splitlines(), start=1):
        if not line.strip():
            continue
        location = f"{path}:{line_number}"
        try:
            label, x, y, width, height = line.split()
            class_id = int(label)
            x, y, width, height = map(float, (x, y, width, height))
        except ValueError as error:
            raise ValueError(f"Expected class x_center y_center width height at {location}.") from error
        if not 0 <= class_id < len(CLASS_NAMES):
            raise ValueError(f"Class ID outside 0..{len(CLASS_NAMES) - 1} at {location}.")
        if not all(isfinite(value) and 0 <= value <= 1 for value in (x, y, width, height)):
            raise ValueError(f"Use normalized finite box coordinates at {location}.")
        tolerance = 1e-6
        if (
            width == 0 or height == 0
            or x - width / 2 < -tolerance or y - height / 2 < -tolerance
            or x + width / 2 > 1 + tolerance or y + height / 2 > 1 + tolerance
        ):
            raise ValueError(f"The bounding box must have area and fit inside the image at {location}.")
        box = (x, y, width, height)
        if box in boxes:
            raise ValueError(f"Duplicate bounding box at {location}.")
        boxes.add(box)
        classes.append(class_id)
    return classes
