"""Desktop photo review and Riichi score calculator."""

import os
import sys
from collections.abc import Callable
from html import escape
from pathlib import Path

from PySide6.QtCore import QRectF, Qt, QThread, QTimer, Signal
from PySide6.QtGui import QColor, QFont, QFontDatabase, QImageReader, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QFormLayout,
    QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMainWindow, QPushButton,
    QScrollArea, QSpinBox, QSplitter, QTabWidget, QTextBrowser, QVBoxLayout, QWidget,
)

from .hand import EVENT_METHOD, Hand, Rules, WinContext
from .scoring import Analysis, WaitTile, YakuValue, analyze
from .terms import STATUS_LABELS, WINDS
from .tiles import Wind
from .vision import Detection, detect_image

EVENT_LABELS = {
    "normal": "Ordinary win",
    "haitei": "Last draw · Haitei (海底)",
    "houtei": "Last discard · Houtei (河底)",
    "rinshan": "Kan replacement draw · Rinshan kaihou (嶺上開花)",
    "chankan": "Robbing a kan · Chankan (搶槓)",
    "tenhou": "Blessing of heaven · Tenhou (天和)",
    "chiihou": "Blessing of earth · Chiihou (地和)",
    "renhou": "Blessing of man · Renhou (人和)",
}
RULE_LABELS = {
    "open_tanyao": "Open all simples · Kuitan (喰い断)",
    "red_dora": "Red five bonus · Aka dora (赤ドラ)",
    "ura_dora": "Hidden dora · Ura dora (裏ドラ)",
    "kiriage": "Round up to mangan · Kiriage mangan (切り上げ満貫)",
    "kazoe_yakuman": "Counted yakuman · Kazoe yakuman (数え役満)",
    "double_yakuman": "Double yakuman variants (ダブル役満)",
    "pao": "Liability payments · Pao (包)",
    "daisharin": "Big wheel · Daisharin (大車輪)",
    "daisharin_other_suits": "Big wheel in all suits · Daisharin variants (大竹林・大数隣)",
    "daichisei": "Seven stars · Daichisei (大七星)",
}

STYLE = """
QWidget { background: #f3f2ea; color: #192c24; font-size: 13px; }
QLabel#heading { font-size: 31px; font-weight: 700; color: #173e32; }
QLabel#muted { color: #4d6558; }
QLabel#resultHeading { font-size: 17px; font-weight: 650; }
QLabel#points { color: #17593f; font-size: 30px; font-weight: 700; }
QFrame#surface, QWidget#options, QTextBrowser { background: #fffdf7; }
QFrame#surface { border: 1px solid #d8e0d3; border-radius: 12px; }
QFrame#surface QLabel, QWidget#options QLabel, QWidget#options QCheckBox { background: transparent; }
QPushButton, QLineEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background: #ffffff; border: 1px solid #bdccbe; border-radius: 6px; padding: 6px 8px;
}
QPushButton { font-weight: 600; padding: 8px 12px; }
QPushButton:hover { background: #e3eee4; }
QPushButton#primary { background: #17593f; color: #ffffff; border-color: #17593f; }
QPushButton#primary:hover { background: #216e4f; }
QPushButton:disabled { background: #eeeee8; color: #6b786f; }
QLineEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus { border: 1px solid #287956; }
QTabWidget::pane { border: 1px solid #d8e0d3; background: #fffdf7; }
QTabBar::tab { background: #e7eae1; padding: 8px 14px; margin-right: 3px; }
QTabBar::tab:selected { background: #fffdf7; color: #17593f; font-weight: 600; }
QScrollArea, QTextBrowser { border: 0; }
"""


class PhotoPreview(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self.setMinimumHeight(172)
        self.photo = QPixmap()
        self.detections: tuple[Detection, ...] = ()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
        painter.fillRect(self.rect(), QColor("#e6ece1"))
        if self.photo.isNull():
            painter.setPen(QColor("#4d6558"))
            painter.drawText(self.rect(), Qt.AlignmentFlag.AlignCenter, "Upload a hand photo to preview it here")
            return
        scale = min(self.width() / self.photo.width(), self.height() / self.photo.height())
        width, height = scale * self.photo.width(), scale * self.photo.height()
        left, top = (self.width() - width) / 2, (self.height() - height) / 2
        painter.drawPixmap(QRectF(left, top, width, height), self.photo, QRectF(self.photo.rect()))
        for position, detection in enumerate(self.detections, start=1):
            x1, y1, x2, y2 = detection.box
            x, y = left + x1 * scale, top + y1 * scale
            rect = QRectF(x, y, (x2 - x1) * scale, (y2 - y1) * scale)
            painter.setPen(QPen(QColor("#53df9b"), 2))
            painter.drawRect(rect)
            caption = f"{position} · {detection.tile}"
            label = QRectF(x, y, painter.fontMetrics().horizontalAdvance(caption) + 8, 20)
            painter.fillRect(label, QColor("#17593f"))
            painter.setPen(Qt.GlobalColor.white)
            painter.drawText(label, Qt.AlignmentFlag.AlignCenter, caption)


class DetectionThread(QThread):
    detected = Signal(object)
    failed = Signal(str)

    def __init__(self, detector: Callable, photo: Path, weights: Path, confidence: float, parent: QWidget) -> None:
        super().__init__(parent)
        self.detector = detector
        self.photo = photo
        self.weights = weights
        self.confidence = confidence

    def run(self) -> None:
        try:
            self.detected.emit(self.detector(self.photo, self.weights, confidence=self.confidence))
        except Exception as error:
            self.failed.emit(str(error))


class MainWindow(QMainWindow):
    def __init__(self, detector: Callable = detect_image) -> None:
        super().__init__()
        self.setWindowTitle("Riichi Mahjong · 立直麻雀")
        self.resize(1160, 820)
        self.setMinimumSize(860, 620)
        self.setFont(_ui_font())
        self.setStyleSheet(STYLE)
        self.detector = detector
        self.photo_path: Path | None = None
        self.weights_path: Path | None = None
        self.worker: DetectionThread | None = None
        self.last_analysis: Analysis | None = None
        self.timer = QTimer(self)
        self.timer.setInterval(200)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.update_analysis)

        root = QWidget()
        layout = QVBoxLayout(root)
        layout.setContentsMargins(22, 16, 22, 20)
        layout.setSpacing(12)
        heading = QLabel("Riichi Mahjong  立直麻雀")
        heading.setObjectName("heading")
        layout.addWidget(heading)
        panels = QSplitter(Qt.Orientation.Horizontal)
        panels.addWidget(self._input_panel())
        panels.addWidget(self._result_panel())
        panels.setSizes([630, 470])
        panels.setCollapsible(0, False)
        panels.setCollapsible(1, False)
        layout.addWidget(panels, 1)
        self.setCentralWidget(root)
        self._refresh_choices()
        self._connect_inputs()
        self.update_analysis()

    def _input_panel(self) -> QWidget:
        panel = QWidget()
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(0, 0, 6, 0)
        layout.setSpacing(9)

        photo, photo_layout = _surface()
        tools = QHBoxLayout()
        self.upload = QPushButton("Upload photo")
        self.upload.clicked.connect(self.choose_photo)
        self.weights = QPushButton("Select weights")
        self.weights.clicked.connect(self.choose_weights)
        self.detect = QPushButton("Detect tiles")
        self.detect.setEnabled(False)
        self.detect.clicked.connect(self.start_detection)
        self.confidence = QDoubleSpinBox()
        self.confidence.setRange(0.01, 1.0)
        self.confidence.setSingleStep(0.05)
        self.confidence.setValue(0.50)
        self.confidence.setAccessibleName("Detection confidence threshold")
        for widget in (self.upload, self.weights, self.detect, QLabel("Confidence"), self.confidence):
            tools.addWidget(widget)
        tools.addStretch()
        photo_layout.addLayout(tools)
        self.preview = PhotoPreview()
        photo_layout.addWidget(self.preview)
        self.photo_status = _muted("Crop the photo to one horizontal row of hand tiles.")
        photo_layout.addWidget(self.photo_status)
        layout.addWidget(photo)

        self.tiles = QLineEdit()
        self.tiles.setPlaceholderText("123m 34555p 456678s")
        self.tiles.setToolTip("m: characters, p: circles, s: bamboo, z: honors. Use 0 for a red five.")
        self.winning = QLineEdit()
        self.winning.setPlaceholderText("Optional, e.g. 8s")
        self.melds = QLineEdit()
        self.melds.setPlaceholderText("chi:123m, pon:555z, ankan:9999s")
        hand_fields = QFormLayout()
        hand_fields.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        hand_fields.addRow("Tiles (editable)", self.tiles)
        hand_fields.addRow("Winning tile · Agarihai (和了牌)", self.winning)
        hand_fields.addRow("Declared melds", self.melds)
        layout.addLayout(hand_fields)

        tabs = QTabWidget()
        tabs.addTab(self._game_tab(), "Game")
        tabs.addTab(self._bonus_tab(), "Dora and counters")
        tabs.addTab(self._rules_tab(), "Rules and yaku")
        layout.addWidget(tabs, 1)
        submit = QPushButton("Analyze hand")
        submit.setObjectName("primary")
        submit.clicked.connect(self.update_analysis)
        layout.addWidget(submit)
        return panel

    def _game_tab(self) -> QScrollArea:
        self.game = _choices((("Yonma (四麻) · 4 players", 4), ("Sanma (三麻) · 3 players", 3)))
        self.method = _choices((("Discard win · Ron (ロン)", "ron"), ("Self-draw · Tsumo (ツモ)", "tsumo")))
        self.seat = QComboBox()
        self.round = _choices(_wind_choices(tuple(Wind)))
        self.discarder = QComboBox()
        self.pao_seat = QComboBox()
        self.event = QComboBox()
        fields = QFormLayout()
        fields.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        fields.addRow("Game", self.game)
        fields.addRow("Win method", self.method)
        fields.addRow("Winner seat", self.seat)
        fields.addRow("Round wind", self.round)
        fields.addRow("Discarder seat", self.discarder)
        fields.addRow("Liable seat · Pao (包)", self.pao_seat)
        fields.addRow("Win event", self.event)
        return _scrolled(fields)

    def _bonus_tab(self) -> QScrollArea:
        self.riichi = _choices((("None", 0), ("Riichi (立直)", 1), ("Double riichi (ダブル立直)", 2)))
        self.ippatsu = QCheckBox("Ippatsu (一発)")
        self.honba = _number()
        self.sticks = _number()
        self.nuki = _number(4)
        self.dora_input = _choices((("Indicators", "indicators"), ("Bonus tile types", "tiles")))
        self.dora = QLineEdit()
        self.dora.setPlaceholderText("e.g. 4p 1z")
        self.ura = QLineEdit()
        self.ura.setPlaceholderText("Hidden indicators or tile types")
        fields = QFormLayout()
        fields.setRowWrapPolicy(QFormLayout.RowWrapPolicy.WrapLongRows)
        fields.addRow("Dora input format", self.dora_input)
        fields.addRow("Dora (ドラ)", self.dora)
        fields.addRow("Ura dora (裏ドラ)", self.ura)
        fields.addRow("Extracted North · Nuki (抜き)", self.nuki)
        fields.addRow("Riichi", self.riichi)
        fields.addRow("", self.ippatsu)
        fields.addRow("Honba (本場)", self.honba)
        fields.addRow("Riichi deposits · Kyoutaku (供託)", self.sticks)
        return _scrolled(fields)

    def _rules_tab(self) -> QScrollArea:
        defaults = Rules()
        self.toggles = {}
        layout = QGridLayout()
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        for row, (field, label) in enumerate(RULE_LABELS.items()):
            toggle = QCheckBox(label)
            toggle.setChecked(getattr(defaults, field))
            self.toggles[field] = toggle
            layout.addWidget(toggle, row, 0, 1, 2)
        self.renhou = _choices((("Off", "off"), ("5 han", "five_han"), ("Yakuman", "yakuman")))
        layout.addWidget(QLabel("Blessing of man · Renhou (人和)"), len(RULE_LABELS), 0)
        layout.addWidget(self.renhou, len(RULE_LABELS), 1)
        return _scrolled(layout)

    def _result_panel(self) -> QFrame:
        panel, layout = _surface()
        self.result_title = QLabel()
        self.result_title.setObjectName("resultHeading")
        self.result_title.setWordWrap(True)
        layout.addWidget(self.result_title)
        self.points = QLabel()
        self.points.setObjectName("points")
        layout.addWidget(self.points)
        self.details = QTextBrowser()
        self.details.document().setDocumentMargin(2)
        layout.addWidget(self.details, 1)
        return panel

    def _connect_inputs(self) -> None:
        for field in (self.tiles, self.winning, self.melds, self.dora, self.ura):
            field.textChanged.connect(self._schedule_analysis)
        for field in (self.seat, self.round, self.discarder, self.pao_seat, self.dora_input):
            field.currentIndexChanged.connect(self._schedule_analysis)
        for field in (self.game, self.method, self.event, self.riichi, self.renhou):
            field.currentIndexChanged.connect(self._refresh_choices)
        for field in (self.honba, self.sticks, self.nuki):
            field.valueChanged.connect(self._schedule_analysis)
        for field in (self.ippatsu, *self.toggles.values()):
            field.toggled.connect(self._schedule_analysis)
        self.toggles["pao"].toggled.connect(self.pao_seat.setEnabled)

    def _schedule_analysis(self) -> None:
        self.timer.start()

    def _refresh_choices(self) -> None:
        rules = Rules(players=self.game.currentData())
        _replace_choices(self.seat, _wind_choices(rules.seats), default="S")
        optional_winds = (("Unspecified", None), *_wind_choices(rules.seats))
        _replace_choices(self.discarder, optional_winds)
        _replace_choices(self.pao_seat, optional_winds)
        method = self.method.currentData()
        self.discarder.setEnabled(method == "ron")
        self.nuki.setEnabled(rules.sanma)
        events = tuple((label, event) for event, label in EVENT_LABELS.items() if (
            event == "normal" or (
                EVENT_METHOD[event] == method and (event != "renhou" or self.renhou.currentData() != "off")
            )
        ))
        _replace_choices(self.event, events)
        self.ippatsu.setEnabled(self.riichi.currentData() != 0 and self.event.currentData() not in ("rinshan", "houtei"))
        self.timer.start()

    def choose_photo(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Upload a hand photo", "", "Images (*.png *.jpg *.jpeg *.webp *.bmp *.tif *.tiff)")
        if path:
            self.load_photo(Path(path))

    def load_photo(self, path: Path) -> None:
        reader = QImageReader(str(path))
        reader.setAutoTransform(True)
        image = reader.read()
        if image.isNull():
            self.photo_status.setText(f"Unable to open {path.name}: {reader.errorString()}")
            return
        self.photo_path = path
        self.preview.photo = QPixmap.fromImage(image)
        self.preview.detections = ()
        self.preview.update()
        self.photo_status.setText(f"{path.name} · {'Ready to detect tiles' if self.weights_path else 'Select a trained .pt checkpoint or enter tiles below.'}")
        self.detect.setEnabled(self.weights_path is not None)

    def choose_weights(self) -> None:
        path, _ = QFileDialog.getOpenFileName(self, "Select trained tile-detector weights", "", "YOLO checkpoints (*.pt)")
        if path:
            self.weights_path = Path(path)
            self.weights.setToolTip(self.weights_path.name)
            self.photo_status.setText(f"Weights: {self.weights_path.name}")
            self.detect.setEnabled(self.photo_path is not None)

    def start_detection(self) -> None:
        if self.worker is not None or self.photo_path is None or self.weights_path is None:
            return
        self.photo_status.setText("Detecting tiles…")
        for widget in (self.upload, self.weights, self.detect, self.tiles, self.winning):
            widget.setEnabled(False)
        worker = DetectionThread(self.detector, self.photo_path, self.weights_path, self.confidence.value(), self)
        worker.detected.connect(self._apply_detections)
        worker.failed.connect(self.photo_status.setText)
        worker.finished.connect(self._finish_detection)
        self.worker = worker
        worker.start()

    def _apply_detections(self, detections: tuple[Detection, ...]) -> None:
        self.preview.detections = detections
        self.preview.update()
        if not detections:
            self.photo_status.setText("No tiles detected at this confidence. Enter tile codes or try another photo.")
            return
        self.winning.clear()
        self.tiles.setText(" ".join(item.tile for item in detections))
        self.photo_status.setText(f"{len(detections)} model detections. Edit tile codes below to correct, add, or remove tiles.")
        self.update_analysis()

    def _finish_detection(self) -> None:
        worker, self.worker = self.worker, None
        worker.deleteLater()
        for widget in (self.upload, self.weights, self.detect, self.tiles, self.winning):
            widget.setEnabled(True)

    def closeEvent(self, event) -> None:
        if self.worker is not None:
            self.photo_status.setText("Detection in progress. Close the window when it finishes.")
            event.ignore()
        else:
            event.accept()

    def update_analysis(self) -> None:
        self.timer.stop()
        self.last_analysis = None
        self.points.clear()
        if not self.tiles.text().strip():
            self.result_title.setText("Hand analysis")
            self.details.setPlainText("Enter tile codes or detect tiles from a photo. Add a winning tile to calculate points for a complete hand.")
            return
        try:
            rules = Rules(
                players=self.game.currentData(), renhou=self.renhou.currentData(),
                **{name: widget.isChecked() for name, widget in self.toggles.items()},
            )
            hand = Hand.from_text(
                self.tiles.text(), winning=self.winning.text(),
                melds=tuple(text.strip() for text in self.melds.text().split(",") if text.strip()),
                dora=self.dora.text(), ura_dora=self.ura.text(), dora_input=self.dora_input.currentData(),
                nuki=self.nuki.value() if rules.sanma else 0,
            )
            discarder = self.discarder.currentData() if self.discarder.isEnabled() else None
            pao_seat = self.pao_seat.currentData() if rules.pao else None
            context = WinContext(
                self.method.currentData(), Wind[self.seat.currentData()], Wind[self.round.currentData()],
                riichi=self.riichi.currentData(), ippatsu=self.ippatsu.isEnabled() and self.ippatsu.isChecked(),
                event=self.event.currentData(), honba=self.honba.value(), riichi_sticks=self.sticks.value(),
                discarder=Wind[discarder] if discarder else None, pao_seat=Wind[pao_seat] if pao_seat else None,
            )
            result = analyze(hand, context, rules)
        except ValueError as error:
            self.result_title.setText("Review hand inputs")
            self.details.setPlainText(str(error))
            return
        self.last_analysis = result
        self.result_title.setText(STATUS_LABELS[result.status])
        if result.score:
            self.points.setText(f"{result.score.total_points:,} points")
        self.details.setHtml(_result_html(result))


def _result_html(result: Analysis) -> str:
    score = result.score
    if score is None:
        readiness = result.before_win or result.readiness
        if result.status == "choose_winning_tile":
            return "<p>The tiles form a complete hand. Enter the claimed tile and choose Ron or Tsumo to score it.</p>"
        html = [f"<h3>{'Before the claim · ' if result.before_win else ''}Shanten (向聴): {readiness.shanten}</h3>"]
        if readiness.waits:
            html.append(f"<p>Structural waits: {_wait_text(readiness.waits)}</p>")
        if readiness.discards:
            rows = "".join(
                f"<li><b>{escape(option.tile)}</b>{' → ' + _wait_text(option.waits) if option.waits else ''}</li>"
                for option in readiness.discards
            )
            html.append(f"<h3>Best discards</h3><ul>{rows}</ul>")
        return "".join(html)

    breakdown = f"{score.yakuman} × yakuman (役満)" if score.yakuman else f"{score.han} han (翻) · {score.fu} fu (符)"
    if score.limit and not score.yakuman:
        breakdown += f" · {escape(score.limit.title())}"
    html = [f"<p><b>{breakdown}</b></p><h3>Scoring patterns · Yaku (役)</h3>", _yaku_list(score.yaku)]
    if score.bonuses:
        html.extend(("<h3>Dora bonuses (ドラ)</h3>", _yaku_list(score.bonuses)))
    html.append("<h3>Payments</h3><ul>")
    for payment in score.payments:
        payer = WINDS[payment.payer][0] if payment.payer in WINDS else "Discarder"
        html.append(f"<li>{payer}: <b>{payment.points:,}</b></li>")
    if score.honba_points:
        html.append(f"<li>Honba already included in payments: {score.honba_points:,}</li>")
    if score.riichi_points:
        html.append(f"<li>Riichi deposits from the table: {score.riichi_points:,}</li>")
    if score.pao_yaku:
        html.append(f"<li>Pao liability applied for {escape(score.pao_yaku)}</li>")
    html.append("</ul>")
    if score.fu_details:
        html.append("<h3>Minipoints · Fu (符)</h3><ul>")
        for item in score.fu_details:
            reason = escape(item["reason"].replace("_", " ").capitalize())
            html.append(f"<li>{reason}: {item['fu']}</li>")
        html.append("</ul>")
    return "".join(html)


def _yaku_list(items: tuple[YakuValue, ...]) -> str:
    rows = []
    for item in items:
        value = f"{item.yakuman}× yakuman" if item.yakuman else f"{item.han} han"
        rows.append(f"<li><b>{escape(item.english)}</b> · {escape(item.romaji)} ({escape(item.japanese)}) · {value}</li>")
    return "<ul>" + "".join(rows) + "</ul>"


def _wait_text(waits: tuple[WaitTile, ...]) -> str:
    return ", ".join(f"<b>{escape(wait.tile)}</b> ({wait.unseen_copies} unseen)" for wait in waits)


def _choices(items: tuple) -> QComboBox:
    box = QComboBox()
    _replace_choices(box, items)
    return box


def _replace_choices(box: QComboBox, items: tuple, default=None) -> None:
    previous = box.currentData() if box.count() else default
    prior_state = box.blockSignals(True)
    box.clear()
    for label, value in items:
        box.addItem(label, value)
    selected = box.findData(previous)
    if selected < 0:
        selected = box.findData(default)
    box.setCurrentIndex(max(0, selected))
    box.blockSignals(prior_state)


def _wind_choices(winds: tuple[Wind, ...]) -> tuple:
    choices = []
    for wind in winds:
        english, romaji, japanese = WINDS[wind.name]
        choices.append((f"{english} · {romaji} ({japanese})", wind.name))
    return tuple(choices)


def _ui_font() -> QFont:
    preferred = ("Yu Gothic UI", "Noto Sans CJK JP", "Noto Sans JP", "Hiragino Sans", "Meiryo")
    available = QFontDatabase.families()
    for family in preferred:
        if family in available:
            return QFont(family)
    if sys.platform == "win32":
        fonts = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts"
        for filename in ("YuGothR.ttc", "meiryo.ttc", "msgothic.ttc"):
            path = fonts / filename
            if path.is_file():
                font_id = QFontDatabase.addApplicationFont(str(path))
                families = QFontDatabase.applicationFontFamilies(font_id)
                if families:
                    family = preferred[0] if preferred[0] in families else families[0]
                    return QFont(family)
    return QApplication.font()


def _number(maximum: int = 99) -> QSpinBox:
    field = QSpinBox()
    field.setRange(0, maximum)
    return field


def _surface() -> tuple[QFrame, QVBoxLayout]:
    panel = QFrame()
    panel.setObjectName("surface")
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(13, 13, 13, 13)
    return panel, layout


def _muted(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("muted")
    label.setTextFormat(Qt.TextFormat.PlainText)
    label.setWordWrap(True)
    return label


def _scrolled(layout) -> QScrollArea:
    widget = QWidget()
    widget.setObjectName("options")
    widget.setLayout(layout)
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setWidget(widget)
    return area


def launch() -> int:
    app = QApplication([])
    window = MainWindow()
    if getattr(sys, "frozen", False):
        bundled_weights = Path(sys._MEIPASS) / "models" / "riichi-foto.pt"
        if bundled_weights.is_file():
            window.weights_path = bundled_weights
            window.weights.setToolTip(bundled_weights.name)
            window.photo_status.setText(f"Weights: {bundled_weights.name}")
            window.confidence.setValue(0.30)
    window.show()
    return app.exec()
