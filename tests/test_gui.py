import os
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, skipUnless
from unittest.mock import Mock, patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

try:
    from PySide6.QtGui import QColor, QImage
    from PySide6.QtTest import QTest
    from PySide6.QtWidgets import QApplication
except ImportError:
    QApplication = None
else:
    from riichi.gui import MainWindow

from riichi.tiles import parse_tiles
from riichi.vision import Detection


@skipUnless(QApplication is not None, "Install the gui extra to run desktop tests.")
class DesktopTests(TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.detector = Mock()
        self.window = MainWindow(detector=self.detector)
        self.window.show()
        self.addCleanup(self.window.close)

    def test_upload_detect_correct_and_rescore(self):
        with TemporaryDirectory() as temporary:
            photo = Path(temporary) / "hand.png"
            image = QImage(560, 100, QImage.Format.Format_RGB32)
            image.fill(QColor("white"))
            self.assertTrue(image.save(str(photo)))
            weights = Path(temporary) / "best.pt"
            weights.touch()
            self.detector.return_value = tuple(
                Detection(tile.code, 0.9, (i * 40, 15, i * 40 + 37, 85))
                for i, tile in enumerate(parse_tiles("123m34555p456679s"))
            )
            with patch("riichi.gui.QFileDialog.getOpenFileName", return_value=(str(photo), "")):
                self.window.upload.click()
            self.assertFalse(self.window.preview.photo.isNull())
            with patch("riichi.gui.QFileDialog.getOpenFileName", return_value=(str(weights), "")):
                self.window.weights.click()
            self.window.detect.click()
            worker = self.window.worker
            self.assertIsNotNone(worker)
            self.assertTrue(worker.wait(5000))
            self.app.processEvents()

        self.detector.assert_called_once_with(photo, weights, confidence=0.5)
        self.assertEqual(self.window.preview.detections[-1].tile, "9s")
        self.assertIn("9s", self.window.tiles.text())
        self.assertEqual(self.window.last_analysis.status, "tenpai")
        self.window.tiles.setText(self.window.tiles.text().replace("9s", "8s"))
        self.window.winning.setText("8s")
        QTest.qWait(310)
        self.assertEqual(self.window.last_analysis.status, "agari")
        self.assertEqual(self.window.points.text(), "1,000 points")
        self.assertIn("平和", self.window.details.toPlainText())

        self.window.winning.clear()
        self.window.tiles.setText("123m34555p45667s")
        self.window.update_analysis()
        self.assertIn("Tenpai", self.window.result_title.text())
        self.assertEqual(self.window.points.text(), "")

    def test_sanma_dora_and_pao_rule_controls(self):
        self.window.game.setCurrentIndex(self.window.game.findData(3))
        self.assertEqual(self.window.seat.findData("N"), -1)
        self.assertTrue(self.window.nuki.isEnabled())
        self.window.method.setCurrentIndex(self.window.method.findData("tsumo"))
        self.assertFalse(self.window.discarder.isEnabled())
        self.window.toggles["pao"].setChecked(False)
        self.assertFalse(self.window.pao_seat.isEnabled())
        self.window.tiles.setText("12334555p456678s")
        self.window.winning.setText("8s")
        self.window.nuki.setValue(2)
        self.window.dora.setText("3z")
        self.window.update_analysis()
        self.assertEqual(self.window.points.text(), "9,000 points")
        self.assertIn("抜きドラ", self.window.details.toPlainText())

    def test_local_yaku_toggle_changes_score(self):
        self.window.tiles.setText("22334455667788p")
        self.window.winning.setText("4p")
        self.window.update_analysis()
        self.assertEqual(self.window.last_analysis.score.yakuman, 0)
        self.window.toggles["daisharin"].setChecked(True)
        self.window.update_analysis()
        self.assertEqual(self.window.last_analysis.score.yakuman, 1)
        self.assertIn("大車輪", self.window.details.toPlainText())
