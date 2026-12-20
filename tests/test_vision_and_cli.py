import io
import json
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from riichi.cli import main
from riichi.dataset import prepare_dataset
from riichi.tiles import CLASS_NAMES, parse_tiles
from riichi.vision import Detection, detect_image, evaluate_detector


class DatasetTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        for split in ("train", "val"):
            self.annotate(split, "tile", "0 0.5 0.5 0.2 0.4\n")

    def annotate(self, split, name, labels):
        picture = self.root / "images" / split / f"{name}.png"
        label = self.root / "labels" / split / f"{name}.txt"
        for path in (picture, label):
            path.parent.mkdir(parents=True, exist_ok=True)
        picture.touch()
        label.write_text(labels, encoding="utf-8")

    def test_generates_yolo_config_in_the_fixed_order(self):
        self.annotate("train", "subfolder/red", "35 0.4 0.4 0.2 0.2\n")
        self.annotate("val", "background", "")
        self.annotate("test", "tiles", "36 0.4 0.4 0.2 0.2\n")
        dataset = prepare_dataset(self.root, require_test=True)
        config = json.loads(Path(dataset.yaml_path).read_text(encoding="utf-8"))
        self.assertEqual(config["names"], list(CLASS_NAMES))
        self.assertEqual(config["test"], "images/test")
        self.assertEqual(dataset.splits["train"].images, 2)
        self.assertEqual(dataset.splits["val"].objects, 1)
        self.assertNotIn("0p", dataset.splits["train"].missing_classes)

    def test_missing_and_orphaned_annotations(self):
        image = self.root / "images/val/tile.png"
        image.unlink()
        (self.root / "images/val/other.png").touch()
        with self.assertRaisesRegex(ValueError, "Missing annotation"):
            prepare_dataset(self.root)
        self.annotate("val", "other", "0 0.5 0.5 0.2 0.4\n")
        with self.assertRaisesRegex(ValueError, "no matching image"):
            prepare_dataset(self.root)

    def test_invalid_labels_report_file_and_line(self):
        for label in (
            "37 0.4 0.4 0.2 0.2", "2 0.95 0.4 0.2 0.2", "2 nan 0.4 0.2 0.2",
            "2 0.5 0.5 0.0 0.2", "0.5 0.4 0.4 0.2 0.2", "2 0.5 0.5 0.2",
        ):
            with self.subTest(label=label):
                self.annotate("train", "tile", label)
                with self.assertRaisesRegex(ValueError, r"tile\.txt:1"):
                    prepare_dataset(self.root)

    def test_duplicate_boxes_are_rejected(self):
        self.annotate("train", "tile", "0 0.4 0.4 0.2 0.2\n1 0.4 0.4 0.2 0.2\n")
        with self.assertRaisesRegex(ValueError, "Duplicate bounding box"):
            prepare_dataset(self.root)

    def test_requires_held_out_split_when_requested(self):
        with self.assertRaisesRegex(ValueError, "images/test and labels/test"):
            prepare_dataset(self.root, require_test=True)


class DetectorTests(TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.photo = self.root / "hand.png"
        self.weights = self.root / "best.pt"
        self.photo.touch()
        self.weights.touch()
        self.model = Mock()
        self.model.names = dict(enumerate(CLASS_NAMES))
        boxes = SimpleNamespace(
            cls=Mock(tolist=Mock(return_value=[8.0, 0.0, 35.0])),
            conf=Mock(tolist=Mock(return_value=[0.95, 0.80, 0.30])),
            xyxy=Mock(tolist=Mock(return_value=[(50, 10, 70, 50), (1, 10, 20, 50), (25, 10, 45, 50)])),
        )
        self.model.predict.return_value = [SimpleNamespace(boxes=boxes)]

    def test_predict_sorts_and_filters_tile_detections(self):
        with patch("riichi.vision._yolo", return_value=Mock(return_value=self.model)):
            detections = detect_image(self.photo, self.weights, confidence=0.5)
        self.assertEqual([item.tile for item in detections], ["1m", "9m"])
        self.assertFalse(self.model.predict.call_args.kwargs["save"])
        self.model.train.assert_not_called()

    def test_rejects_wrong_checkpoint_class_order(self):
        self.model.names = {0: "person"}
        with patch("riichi.vision._yolo", return_value=Mock(return_value=self.model)):
            with self.assertRaisesRegex(ValueError, "37 tile classes"):
                detect_image(self.photo, self.weights)
        self.model.predict.assert_not_called()

    def test_requires_an_existing_local_checkpoint(self):
        with patch("riichi.vision._yolo") as backend:
            with self.assertRaisesRegex(ValueError, "trained weights"):
                detect_image(self.photo, self.root / "missing.pt")
        backend.assert_not_called()

    def test_evaluation_calls_validation_on_the_selected_split(self):
        self.model.val.return_value = SimpleNamespace(box=SimpleNamespace(mp=0.86, mr=0.74, map50=0.90, map=0.57))
        dataset = SimpleNamespace(yaml_path=str(self.root / "data.yaml"))
        with patch("riichi.vision._yolo", return_value=Mock(return_value=self.model)):
            with patch("riichi.vision.prepare_dataset", return_value=dataset) as prepare:
                metrics = evaluate_detector(self.root, self.weights)
        prepare.assert_called_once_with(self.root, require_test=True)
        self.assertEqual(self.model.val.call_args.kwargs["split"], "test")
        self.assertEqual(metrics, {"split": "test", "precision": 0.86, "recall": 0.74, "map50": 0.9, "map50_95": 0.57})
        self.model.train.assert_not_called()


class CliTests(TestCase):
    def cli(self, arguments):
        output = io.StringIO()
        with redirect_stdout(output):
            self.assertEqual(main(arguments), 0)
        return json.loads(output.getvalue())

    def test_text_to_english_and_japanese_score_json(self):
        result = self.cli(["analyze", "123m34555p456678s", "--win", "8s", "--method", "tsumo"])
        self.assertEqual(result["status"], "agari")
        self.assertEqual(result["score"]["total_points"], 1500)
        self.assertIn("平和", {item["japanese"] for item in result["score"]["yaku"]})

    def test_image_tile_index_scores_the_detected_hand(self):
        detections = tuple(
            Detection(tile.code, 0.9, (i * 10, 0, i * 10 + 9, 20))
            for i, tile in enumerate(parse_tiles("123m34555p456678s"))
        )
        with patch("riichi.cli.detect_image", return_value=detections), patch("riichi.cli.train_detector") as train:
            result = self.cli(["analyze-image", "hand.png", "--weights", "best.pt", "--win-index", "14"])
        self.assertEqual(len(result["detections"]), 14)
        self.assertEqual(result["analysis"]["score"]["total_points"], 1000)
        train.assert_not_called()

    def test_invalid_input_has_a_readable_error_and_nonzero_exit(self):
        error = io.StringIO()
        with redirect_stderr(error), self.assertRaises(SystemExit) as exit_status:
            main(["analyze", "123m"])
        self.assertEqual(exit_status.exception.code, 2)
        self.assertIn("Enter 13 or 14 tiles", error.getvalue())
