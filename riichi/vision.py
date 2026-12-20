"""Optional YOLO11 tile detection, training and held-out evaluation."""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from math import isfinite
from pathlib import Path

from .dataset import IMAGE_SUFFIXES, prepare_dataset
from .tiles import CLASS_NAMES


@dataclass(frozen=True)
class Detection:
    tile: str
    confidence: float
    box: tuple[float, float, float, float]

    def __post_init__(self) -> None:
        if self.tile not in CLASS_NAMES:
            raise ValueError(f"Unknown detected tile: {self.tile}")
        if not 0 <= self.confidence <= 1:
            raise ValueError("Detection confidence must be between 0 and 1.")
        x1, y1, x2, y2 = self.box
        if not all(isfinite(value) for value in self.box) or not (0 <= x1 < x2 and 0 <= y1 < y2):
            raise ValueError("The detector produced an invalid bounding box.")


def detect_image(
    image: Path, weights: Path, *, confidence: float = 0.5, image_size: int = 1280, device: str = "cpu",
) -> tuple[Detection, ...]:
    source = _local_file(image, IMAGE_SUFFIXES, "photo")
    if not 0 < confidence <= 1:
        raise ValueError("Set the confidence threshold above 0 and at most 1.")
    if image_size <= 0:
        raise ValueError("Image size must be positive.")
    model = _load_detector(weights)
    results = model.predict(
        source=str(source), conf=confidence, imgsz=image_size, device=device,
        agnostic_nms=True, verbose=False, save=False,
    )
    if len(results) != 1 or results[0].boxes is None:
        raise ValueError("Expected one tile-detection result for the photo.")
    boxes = results[0].boxes
    detections = []
    for class_id, probability, corners in zip(boxes.cls.tolist(), boxes.conf.tolist(), boxes.xyxy.tolist(), strict=True):
        if not 0 <= class_id < len(CLASS_NAMES) or int(class_id) != class_id:
            raise ValueError(f"Unknown class ID returned by the detector: {class_id}")
        if probability >= confidence:
            detections.append(Detection(CLASS_NAMES[int(class_id)], probability, tuple(corners)))
    return tuple(sorted(detections, key=lambda detection: (
        detection.box[0] + detection.box[2], detection.box[1] + detection.box[3],
    )))


def train_detector(
    root: Path, *, output: Path, epochs: int = 50, image_size: int = 1280,
    batch_size: int = 8, device: str = "cpu", seed: int = 42, initial_weights: Path | None = None,
) -> dict:
    if min(epochs, image_size, batch_size) <= 0 or seed < 0:
        raise ValueError("Use positive epochs, image size and batch size, and a nonnegative seed.")
    checkpoint = _local_file(initial_weights, {".pt"}, "initial weights") if initial_weights else None
    dataset = prepare_dataset(root)
    model = _yolo()(str(checkpoint) if checkpoint else "yolo11n.yaml", task="detect")
    model.train(
        data=dataset.yaml_path, epochs=epochs, imgsz=image_size, batch=batch_size,
        device=device, seed=seed, workers=0, deterministic=True, pretrained=checkpoint is not None,
        project=str(output.resolve()), name="tiles", exist_ok=False, plots=False, amp=False,
        flipud=0.0, fliplr=0.0,
    )
    return {"best_weights": str(model.trainer.best), "last_weights": str(model.trainer.last)}


def evaluate_detector(
    root: Path, weights: Path, *, split: str = "test", image_size: int = 1280, device: str = "cpu",
) -> dict:
    if split not in ("test", "val") or image_size <= 0:
        raise ValueError("Choose the test or val split and a positive image size.")
    model = _load_detector(weights)
    dataset = prepare_dataset(root, require_test=split == "test")
    metrics = model.val(
        data=dataset.yaml_path, split=split, imgsz=image_size, device=device, workers=0, plots=False, verbose=False,
    ).box
    return {
        "split": split,
        "precision": float(metrics.mp), "recall": float(metrics.mr),
        "map50": float(metrics.map50), "map50_95": float(metrics.map),
    }


def _load_detector(weights: Path):
    checkpoint = _local_file(weights, {".pt"}, "trained weights")
    model = _yolo()(str(checkpoint), task="detect")
    names = model.names
    if isinstance(names, Mapping):
        names = tuple(names.get(index) for index in range(len(names)))
    if tuple(names) != CLASS_NAMES:
        raise ValueError("The checkpoint must use the 37 tile classes in the project dataset order.")
    return model


def _local_file(path: Path, suffixes: set[str] | frozenset[str], label: str) -> Path:
    path = path.resolve()
    if path.suffix.lower() not in suffixes or not path.is_file():
        raise ValueError(f"Select a local {label} file: {path}")
    return path


def _yolo():
    os.environ.setdefault("YOLO_AUTOINSTALL", "false")
    try:
        from ultralytics import YOLO
    except ImportError as error:
        raise RuntimeError('Install the vision extra with python -m pip install -e ".[vision]".') from error
    return YOLO
