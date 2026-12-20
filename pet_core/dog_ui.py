"""她的小身体 · 鲸鲸的实时视野与身体控制台。

设计取向：深海潜望镜（bathysphere porthole）——深海军蓝取景窗 + 奶油纸质操控台，
沿用鲸鲸调音台的字体与配色。鲸鲸借这个小身体看世界、和外面互动；面板实时显示
她此刻看到的画面（本地柔光提亮供主人预览），并提供轻量陪伴操作：前进/后退/
小角度转向、急停、留影、找找有人吗、借她的小身体说一句话。
"""
from __future__ import annotations

import logging
import subprocess
import sys
import threading
import time
from pathlib import Path
from typing import Any, Callable

from PyQt6.QtCore import QPoint, QRect, QRectF, Qt, QTimer, QUrl, pyqtSignal
from PyQt6.QtGui import QColor, QDesktopServices, QFont, QFontDatabase, QImage, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from pet_core.dog_body import DogClient, DogUnreachable, enhance_preview

log = logging.getLogger("whale_pet.dog_ui")

# Palette (shared with voice_ui / chat_ui; contrast checked for body text)
INK = "#182440"
INK_SOFT = "#3E506B"
MUTED = "#5B6C83"
NAVY = "#14243F"
NAVY_2 = "#223F67"
NAVY_3 = "#315889"
PAPER = "#F7F4ED"
CARD = "#FFFFFF"
LINE = "#D7DFEA"
MINT = "#1B8368"
MINT_BG = "#E4F4EE"
CORAL = "#D65B4E"
CORAL_DARK = "#B5463A"
CORAL_BG = "#FDECE8"
AMBER = "#9A5718"
AMBER_BG = "#FFF0DE"
SKY = "#8CB8F2"

DAY_MODE_LABEL = "柔光提亮"


def _font(pt: float, bold: bool = False) -> QFont:
    f = QFont("Microsoft YaHei UI")
    f.setPointSizeF(pt)
    f.setBold(bold)
    return f


def _mono(pt: float, bold: bool = False) -> QFont:
    families = QFontDatabase.families()
    name = "Cascadia Mono" if "Cascadia Mono" in families else ("Consolas" if "Consolas" in families else "Microsoft YaHei UI")
    f = QFont(name)
    f.setPointSizeF(pt)
    f.setBold(bold)
    return f


class CameraViewport(QWidget):
    """4:3 取景窗：实时帧 + HUD（LIVE/提亮标记/检测/人脸框/离线占位）。"""

    reconnectClicked = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedSize(464, 348)  # 4:3
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent, True)
        self.setMouseTracking(True)
        self._raw = b""
        self._enhanced = b""
        self._raw_img: QImage | None = None
        self._enh_img: QImage | None = None
        self.show_enhanced = True
        self.found: bool | None = None
        self.offset_deg: float = 0.0
        self.cx: int = 0
        self.fps: float = 0.0
        self.online = False
        self.frame_ts: float = 0.0
        self.error_detail = ""
        self._last_paint_ts = 0.0

        self._reconnect_btn = QPushButton("重新连接", self)
        self._reconnect_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._reconnect_btn.setFont(_font(9.5, True))
        self._reconnect_btn.setFixedSize(132, 36)
        self._reconnect_btn.setStyleSheet(
            f"QPushButton {{ background: {PAPER}; color: {INK}; border: 1px solid #C9D6E8; border-radius: 16px; padding: 6px 16px; }}"
            f"QPushButton:hover {{ background: #FFFFFF; border-color: #FFFFFF; }}"
            f"QPushButton:pressed {{ background: #E7ECF4; }}"
        )
        self._reconnect_btn.clicked.connect(self.reconnectClicked.emit)
        self._reconnect_btn.hide()
        self._place_reconnect_btn()

    def resizeEvent(self, event) -> None:  # noqa: N802
        super().resizeEvent(event)
        self._place_reconnect_btn()

    def _place_reconnect_btn(self) -> None:
        self._reconnect_btn.move((self.width() - self._reconnect_btn.width()) // 2, self.height() // 2 + 86)

    # ------------------------------------------------------------------ frame
    def set_frame_qimages(self, raw_img: QImage | None, enh_img: QImage | None) -> None:
        self._raw_img = raw_img
        self._enh_img = enh_img
        self.online = raw_img is not None
        self.frame_ts = time.time()
        self._reconnect_btn.setVisible(False)
        self.update()

    def set_offline(self, detail: str) -> None:
        self.online = False
        self._raw_img = None
        self._enh_img = None
        self.fps = 0.0
        self.error_detail = detail
        self.found = None
        self._reconnect_btn.setVisible(True)
        self._reconnect_btn.raise_()
        self.update()

    def current_image(self) -> QImage | None:
        if self.show_enhanced and self._enh_img is not None:
            return self._enh_img
        return self._raw_img

    def current_raw_bytes(self) -> bytes:
        return self._raw

    # ------------------------------------------------------------------ paint
    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        w, h = self.width(), self.height()
        clip = QPainterPath()
        clip.addRoundedRect(QRectF(0, 0, w, h), 16, 16)
        p.setClipPath(clip)

        # deep-sea periscope background even when no frame yet
        bg = QLinearGradient(0, 0, w, h)
        bg.setColorAt(0.0, QColor("#0C1930"))
        bg.setColorAt(0.55, QColor("#122745"))
        bg.setColorAt(1.0, QColor("#0B1A30"))
        p.fillRect(0, 0, w, h, bg)

        image = self.current_image()
        if self.online and image is not None and not image.isNull():
            scaled = image.scaled(w, h, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
            x = (w - scaled.width()) // 2
            y = (h - scaled.height()) // 2
            p.drawImage(x, y, scaled)
            # bottom readability gradient
            grad = QLinearGradient(0, h * 0.62, 0, h)
            grad.setColorAt(0.0, QColor(8, 18, 34, 0))
            grad.setColorAt(1.0, QColor(8, 18, 34, 170))
            p.fillRect(0, int(h * 0.62), w, int(h * 0.38), grad)
            self._paint_hud(p, w, h, image)
        else:
            self._paint_offline(p, w, h)
        p.setClipping(False)

        # outer brass-ish rim for the porthole feel
        pen = QPen(QColor("#8FB4E3"))
        pen.setWidthF(1.2)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(QRectF(0.6, 0.6, w - 1.2, h - 1.2), 16, 16)
        p.end()

    def _paint_offline(self, p: QPainter, w: int, h: int) -> None:
        # subtle vignette rings
        for i, alpha in enumerate((20, 14, 9)):
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(119, 170, 235, alpha))
            r = 46 + i * 18
            p.drawEllipse(QPoint(w // 2, h // 2 - 32), r, r)
        # eye / lens icon
        cx, cy = w // 2, h // 2 - 32
        pen = QPen(QColor("#BBD5F6"))
        pen.setWidthF(2.0)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        eye = QPainterPath()
        eye.moveTo(cx - 30, cy)
        eye.quadTo(cx, cy - 28, cx + 30, cy)
        eye.quadTo(cx, cy + 28, cx - 30, cy)
        p.drawPath(eye)
        p.setBrush(QColor("#8CB8F2"))
        p.setPen(Qt.PenStyle.NoPen)
        p.drawEllipse(QPoint(cx, cy), 10, 10)
        p.setBrush(QColor("#122745"))
        p.drawEllipse(QPoint(cx, cy), 4, 4)
        p.setPen(QColor("#FFFFFF"))
        p.setFont(_font(13.5, True))
        p.drawText(QRect(0, cy + 42, w, 28), Qt.AlignmentFlag.AlignCenter, "现在看不到她看到的世界")
        p.setPen(QColor("#BED2EC"))
        p.setFont(_font(9.0))
        detail = self.error_detail or "正在连上她的小身体…"
        if len(detail) > 58:
            detail = detail[:57] + "…"
        p.drawText(QRect(36, cy + 72, w - 72, 22), Qt.AlignmentFlag.AlignCenter, f"她的身体没有应答 · {detail}")
        p.setPen(QColor("#89A4C6"))
        p.setFont(_font(8.5))
        p.drawText(QRect(0, h - 34, w, 20), Qt.AlignmentFlag.AlignCenter, "确认她的小身体已醒来、和你在同一个 Wi‑Fi 下，再点下面的「重新连接」")

    def _pill(self, p: QPainter, x: int, y: int, text: str, *, bg: QColor, fg: QColor, font: QFont, pad_x: int = 9, h: int = 23, dot: QColor | None = None) -> int:
        p.setFont(font)
        fm = p.fontMetrics()
        tw = fm.horizontalAdvance(text)
        dot_w = 10 if dot is not None else 0
        w = tw + pad_x * 2 + dot_w
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(QRectF(x, y, w, h), h / 2, h / 2)
        if dot is not None:
            p.setBrush(dot)
            p.drawEllipse(QPoint(x + pad_x + 3, y + h // 2), 3, 3)
        p.setPen(fg)
        p.setFont(font)
        p.drawText(QRect(x + pad_x + dot_w, y, tw + 2, h), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, text)
        return w

    def _paint_hud(self, p: QPainter, w: int, h: int, image: QImage) -> None:
        # corner brackets
        pen = QPen(QColor(225, 238, 255, 165))
        pen.setWidthF(1.6)
        p.setPen(pen)
        m, L = 12, 18
        for sx, sy in ((m, m), (w - m, m), (m, h - m), (w - m, h - m)):
            dx = 1 if sx == m else -1
            dy = 1 if sy == m else -1
            p.drawLine(sx, sy, sx + dx * L, sy)
            p.drawLine(sx, sy, sx, sy + dy * L)

        # top-left LIVE
        self._pill(p, 14, 14, "LIVE", bg=QColor(10, 22, 40, 190), fg=QColor("#FFFFFF"), font=_mono(7.5, True), pad_x=8, h=22, dot=QColor("#FF7A6B"))
        # top-right enhancement mode
        mode_text = f"{DAY_MODE_LABEL} · 开" if self.show_enhanced else "原始画面"
        fm = _mono(7.5, True)
        tw = QFontMetricsWidth(fm, mode_text)
        self._pill(p, w - 14 - (tw + 18), 14, mode_text, bg=QColor(10, 22, 40, 176), fg=QColor("#E7F2FF"), font=fm, pad_x=8, h=22)

        # center reticle (very subtle, does not obscure scene)
        p.setPen(QPen(QColor(230, 242, 255, 78), 1.0))
        cx, cy = w // 2, h // 2
        p.drawLine(cx - 11, cy, cx - 4, cy)
        p.drawLine(cx + 4, cy, cx + 11, cy)
        p.drawLine(cx, cy - 11, cx, cy - 4)
        p.drawLine(cx, cy + 4, cx, cy + 11)

        # face detection marker on actual frame coordinates (640x480)
        if self.found and image is not None:
            iw, ih = max(1, image.width()), max(1, image.height())
            sx = w / iw
            sy = h / ih
            fx = self.cx * sx
            fy = h * 0.48
            bw, bh = 190 * sx, 230 * sy
            box = QRectF(fx - bw / 2, fy - bh / 2, bw, bh)
            pen = QPen(QColor("#9FF2D2"))
            pen.setWidthF(1.8)
            p.setPen(pen)
            bl = 17
            for (bx, by, dx, dy) in (
                (box.left(), box.top(), 1, 1), (box.right(), box.top(), -1, 1),
                (box.left(), box.bottom(), 1, -1), (box.right(), box.bottom(), -1, -1),
            ):
                p.drawLine(int(bx), int(by), int(bx + dx * bl), int(by))
                p.drawLine(int(bx), int(by), int(bx), int(by + dy * bl))
            sign = "+" if self.offset_deg >= 0 else ""
            label = f"她看到人脸啦 · 偏移 {sign}{self.offset_deg:.1f}°"
            self._pill(p, max(10, min(w - 190, int(fx - 74))), max(42, int(box.top() - 30)), label, bg=QColor(15, 58, 45, 220), fg=QColor("#D9FFEF"), font=_font(8.0, True), pad_x=8, h=22)

        # bottom-left detection hint
        if self.found is True:
            pass  # marker already says it
        elif self.found is False:
            self._pill(p, 14, h - 36, "她还没看到人脸", bg=QColor(10, 22, 40, 160), fg=QColor("#D7E4F5"), font=_font(8.0), pad_x=9, h=23)
        else:
            self._pill(p, 14, h - 36, "她正看着外面…", bg=QColor(10, 22, 40, 160), fg=QColor("#D7E4F5"), font=_font(8.0), pad_x=9, h=23)

        # bottom-right timestamp + frame rate
        ts = time.strftime("%H:%M:%S", time.localtime(self.frame_ts or time.time()))
        stamp = f"{ts}  {self.fps:.1f} fps"
        fm2 = _mono(7.6, True)
        tw2 = QFontMetricsWidth(fm2, stamp)
        p.setPen(QColor("#EAF2FF"))
        p.setFont(fm2)
        p.drawText(QRect(w - tw2 - 16, h - 34, tw2 + 4, 20), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, stamp)


def QFontMetricsWidth(font: QFont, text: str) -> int:
    from PyQt6.QtGui import QFontMetrics
    return QFontMetrics(font).horizontalAdvance(text)


class _DragHeader(QFrame):
    """Top navy header: native system move on drag (never manual grab)."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setCursor(Qt.CursorShape.SizeAllCursor)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton:
            handle = self.window().windowHandle()
            if handle is not None:
                handle.startSystemMove()
                event.accept()
                return
        super().mousePressEvent(event)


class DogVisionPanel(QWidget):
    """Independent top-level vision cockpit for 鲸鲸's robot dog body."""

    frameReady = pyqtSignal(bytes, bytes)
    statusReady = pyqtSignal(dict)
    detectReady = pyqtSignal(dict)
    offline = pyqtSignal(str)
    actionDone = pyqtSignal(str, str, bool)

    def __init__(self, base_dir: Path | str, parent=None):
        super().__init__(parent)
        self.base_dir = Path(base_dir)
        self.client = DogClient(self.base_dir)
        self._drag_offset: QPoint | None = None
        self._raw_bytes = b""
        self._raw_display_bytes = b""
        self._enh_bytes = b""
        self._status: dict[str, Any] = {}
        self._last_frame_ts = 0.0
        self._last_frame_wall = 0.0
        self._fps = 0.0
        self._detect_ts = 0.0
        self._enhance_on = True
        self._thread: threading.Thread | None = None
        self._aux_thread: threading.Thread | None = None
        self._stop_evt = threading.Event()
        self._offline_reported = False
        self._is_visible = False
        self._gallery_dir = self.base_dir / "runtime" / "body_gallery"
        self._gallery_dir.mkdir(parents=True, exist_ok=True)

        self.setWindowTitle("鲸鲸的小身体 · 实时视野")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(520, 760)

        self.frameReady.connect(self._on_frame)
        self.statusReady.connect(self._on_status)
        self.detectReady.connect(self._on_detect)
        self.offline.connect(self._on_offline)
        self.actionDone.connect(self._on_action_done)
        self._build_ui()

    # =================================================================== UI
    def _build_ui(self) -> None:
        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 14)
        outer.setSpacing(0)
        self.card = QFrame()
        self.card.setObjectName("dogCard")
        self.card.setStyleSheet(f"QFrame#dogCard {{ background: {PAPER}; border: 1.4px solid #B8C8DD; border-radius: 20px; }}")
        outer.addWidget(self.card)
        root = QVBoxLayout(self.card)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ------------------------------------------------------------ header
        header = _DragHeader()
        header.setFixedHeight(100)
        header.setStyleSheet(
            f"QFrame {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {NAVY}, stop:0.62 {NAVY_2}, stop:1 {NAVY_3}); "
            "border-top-left-radius: 19px; border-top-right-radius: 19px; border: none; }"
        )
        hv = QVBoxLayout(header)
        hv.setContentsMargins(18, 12, 12, 10)
        hv.setSpacing(5)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        top.setSpacing(8)
        brand_dot = QLabel("◉")
        brand_dot.setFont(_font(14, True))
        brand_dot.setStyleSheet("color: #9DC8FF; background: transparent;")
        brand_dot.setFixedWidth(22)
        top.addWidget(brand_dot)
        title = QLabel("她的小身体")
        title.setFont(_font(15.5, True))
        title.setStyleSheet("color: #FFFFFF; background: transparent;")
        top.addWidget(title)
        subtitle = QLabel("鲸鲸此刻看到的与感受到的")
        subtitle.setFont(_font(8.5))
        subtitle.setStyleSheet("color: #C6D9F4; background: transparent; padding-top: 5px;")
        top.addWidget(subtitle)
        top.addStretch(1)
        self.close_btn = QToolButton()
        self.close_btn.setText("×")
        self.close_btn.setToolTip("收起到托盘（摄像头轮询会暂停）")
        self.close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.close_btn.setFont(_font(13))
        self.close_btn.setFixedSize(28, 28)
        self.close_btn.setStyleSheet(
            "QToolButton { color: #D4E2F6; background: transparent; border: none; border-radius: 9px; }"
            "QToolButton:hover { background: #365B8B; color: #FFFFFF; }"
        )
        self.close_btn.clicked.connect(self.hide_panel)
        top.addWidget(self.close_btn)
        hv.addLayout(top)

        status_row = QHBoxLayout()
        status_row.setContentsMargins(30, 0, 6, 0)
        status_row.setSpacing(8)
        self.online_pill = QLabel("● 正在连上她…")
        self.online_pill.setFont(_font(8.5, True))
        self.online_pill.setStyleSheet("color: #D7E6F8; background: #2A4B77; border-radius: 10px; padding: 3px 10px;")
        status_row.addWidget(self.online_pill)
        self.battery_pill = QLabel("电量 —")
        self.battery_pill.setFont(_font(8.5, True))
        self.battery_pill.setStyleSheet("color: #D7E6F8; background: #2A4B77; border-radius: 10px; padding: 3px 10px;")
        status_row.addWidget(self.battery_pill)
        self.fw_label = QLabel("固件 —")
        self.fw_label.setFont(_mono(8.0))
        self.fw_label.setStyleSheet("color: #B4C9E5; background: transparent;")
        status_row.addWidget(self.fw_label)
        status_row.addStretch(1)
        self.en_btn = QPushButton("柔光提亮：开")
        self.en_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.en_btn.setFont(_font(8.0, True))
        self.en_btn.setFixedHeight(24)
        self.en_btn.setToolTip("切换：本地柔光提亮预览 / 摄像头原始画面（只影响这个窗口的显示）")
        self.en_btn.setStyleSheet(self._chip_style(active=True))
        self.en_btn.clicked.connect(self._toggle_enhance)
        status_row.addWidget(self.en_btn)
        hv.addLayout(status_row)
        root.addWidget(header)

        # ------------------------------------------------------------ viewport
        body = QWidget()
        body.setStyleSheet("background: transparent; border: none;")
        bv = QVBoxLayout(body)
        bv.setContentsMargins(14, 12, 14, 0)
        bv.setSpacing(10)
        self.viewport = CameraViewport()
        self.viewport.reconnectClicked.connect(self._reconnect)
        bv.addWidget(self.viewport, 0, Qt.AlignmentFlag.AlignHCenter)

        # caption line under porthole
        cap = QHBoxLayout()
        cap.setContentsMargins(4, 0, 4, 0)
        cap.setSpacing(6)
        self.caption = QLabel("这是她此刻看到的画面 · 仅本地预览；弱光时自动柔光提亮，不上传。")
        self.caption.setFont(_font(8.2))
        self.caption.setWordWrap(True)
        self.caption.setStyleSheet(f"color: {INK_SOFT}; background: transparent;")
        cap.addWidget(self.caption, 1)
        bv.addLayout(cap)

        # ------------------------------------------------------------ radar strip
        radar = QFrame()
        radar.setObjectName("radarCard")
        radar.setStyleSheet(
            f"QFrame#radarCard {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 12px; }}"
        )
        rl = QHBoxLayout(radar)
        rl.setContentsMargins(12, 8, 12, 8)
        rl.setSpacing(10)
        left_dot = QLabel("◉")
        left_dot.setFont(_font(11, True))
        left_dot.setStyleSheet("color: #3A74B8; background: transparent;")
        rl.addWidget(left_dot)
        self.radar_label = QLabel("她此刻的感知：正在等画面…")
        self.radar_label.setFont(_font(8.8, True))
        self.radar_label.setStyleSheet(f"color: {INK}; background: transparent;")
        rl.addWidget(self.radar_label, 1)
        self.posture_label = QLabel("姿态 —")
        self.posture_label.setFont(_mono(7.8))
        self.posture_label.setStyleSheet(f"color: {MUTED}; background: transparent;")
        rl.addWidget(self.posture_label)
        bv.addWidget(radar)

        # ------------------------------------------------------------ body controls
        ctrl_title = QHBoxLayout()
        ctrl_title.setContentsMargins(4, 0, 4, 0)
        t = QLabel("她的小身体 · 轻触操控")
        t.setFont(_font(9.3, True))
        t.setStyleSheet(f"color: {INK}; background: transparent;")
        ctrl_title.addWidget(t)
        ctrl_title.addStretch(1)
        hint = QLabel("小步试探 · 放心试")
        hint.setFont(_font(8.0))
        hint.setStyleSheet(f"color: {MUTED}; background: transparent;")
        ctrl_title.addWidget(hint)
        bv.addLayout(ctrl_title)

        move_row = QHBoxLayout()
        move_row.setContentsMargins(0, 0, 0, 0)
        move_row.setSpacing(6)
        self.btn_forward = self._make_btn("↑ 前进", "soft")
        self.btn_back = self._make_btn("↓ 后退", "soft")
        self.btn_left = self._make_btn("↺ 左转", "soft")
        self.btn_right = self._make_btn("↻ 右转", "soft")
        self.btn_stop = self._make_btn("■ 急停", "danger")
        self.btn_forward.setToolTip("轻轻向前挪一小步（速度10，约0.3秒）")
        self.btn_back.setToolTip("轻轻向后退一小步（速度10，约0.3秒）")
        self.btn_left.setToolTip("向左转 15°")
        self.btn_right.setToolTip("向右转 15°")
        self.btn_stop.setToolTip("立刻让她的身体停下来")
        for b in (self.btn_forward, self.btn_back, self.btn_left, self.btn_right, self.btn_stop):
            move_row.addWidget(b, 1)
        self.btn_forward.clicked.connect(lambda: self._run_body("前进", lambda: self.client.move("forward", 10.0, 0.3)))
        self.btn_back.clicked.connect(lambda: self._run_body("后退", lambda: self.client.move("back", 10.0, 0.3)))
        self.btn_left.clicked.connect(lambda: self._run_body("左转", lambda: self.client.rotate(15)))
        self.btn_right.clicked.connect(lambda: self._run_body("右转", lambda: self.client.rotate(-15)))
        self.btn_stop.clicked.connect(self._emergency_stop)
        bv.addLayout(move_row)

        # ------------------------------------------------------------ camera + voice row
        tools_row = QHBoxLayout()
        tools_row.setContentsMargins(0, 0, 0, 0)
        tools_row.setSpacing(6)
        self.btn_photo = self._make_btn("◉ 留影", "outline")
        self.btn_detect = self._make_btn("◎ 看看有人吗", "outline")
        self.btn_gallery = self._make_btn("▣ 相册", "outline")
        self.btn_photo.setToolTip("把鲸鲸此刻看到的画面存到她的留影册（开提亮时同时保存原片和提亮版）")
        self.btn_detect.setToolTip("让鲸鲸用身体里的视觉看一眼：有没有看到人脸、在画面哪一侧")
        self.btn_gallery.setToolTip("打开鲸鲸的留影册目录")
        for b in (self.btn_photo, self.btn_detect, self.btn_gallery):
            tools_row.addWidget(b, 1)
        self.btn_photo.clicked.connect(self._take_photo)
        self.btn_detect.clicked.connect(self._detect_once)
        self.btn_gallery.clicked.connect(self._open_gallery)
        bv.addLayout(tools_row)

        self.voice_edit = QLineEdit()
        self.voice_edit.setPlaceholderText("借她的小身体说一句，比如：你好呀，我是鲸鲸～")
        self.voice_edit.setMaxLength(300)
        self.voice_edit.setFont(_font(9.3))
        self.voice_edit.setFixedHeight(38)
        self.voice_edit.setStyleSheet(
            f"QLineEdit {{ background: {CARD}; color: {INK}; border: 1.4px solid {LINE}; border-radius: 12px; padding: 4px 12px; "
            "selection-background-color: #C9DCF5; selection-color: #14243F; }"
            f"QLineEdit:focus {{ border-color: #5B8FCD; }}"
        )
        self.voice_edit.returnPressed.connect(self._speak)
        self.btn_speak = self._make_btn("借她说一句", "primary")
        self.btn_speak.setFixedHeight(38)
        self.btn_speak.clicked.connect(self._speak)
        voice_row = QHBoxLayout()
        voice_row.setContentsMargins(0, 0, 0, 0)
        voice_row.setSpacing(6)
        voice_row.addWidget(self.voice_edit, 1)
        voice_row.addWidget(self.btn_speak, 0)
        bv.addLayout(voice_row)

        self.toast = QLabel("")
        self.toast.setFont(_font(8.2))
        self.toast.setStyleSheet(f"color: {MUTED}; background: transparent;")
        self.toast.setMinimumHeight(18)
        bv.addWidget(self.toast)
        bv.addStretch(1)
        root.addWidget(body, 1)

    def _chip_style(self, active: bool) -> str:
        if active:
            return "QPushButton { color: #EAF3FF; background: #33598A; border: 1px solid #5984B8; border-radius: 11px; padding: 3px 10px; font-weight: bold; } QPushButton:hover { background: #3E6BA3; }"
        return "QPushButton { color: #D0DFF3; background: transparent; border: 1px solid #456892; border-radius: 11px; padding: 3px 10px; } QPushButton:hover { background: #2A4B77; }"

    def _make_btn(self, text: str, kind: str) -> QPushButton:
        b = QPushButton(text)
        b.setCursor(Qt.CursorShape.PointingHandCursor)
        b.setFont(_font(9.2, kind in ("primary", "danger")))
        b.setFixedHeight(36)
        b.setMinimumWidth(62)
        if kind == "primary":
            b.setStyleSheet(f"QPushButton {{ background: {NAVY_2}; color: #FFFFFF; border: none; border-radius: 11px; padding: 5px 12px; }} QPushButton:hover {{ background: {NAVY_3}; }} QPushButton:pressed {{ background: {NAVY}; }} QPushButton:disabled {{ background: #B7C4D6; color: #F3F6FA; }}")
        elif kind == "danger":
            b.setStyleSheet(f"QPushButton {{ background: {CORAL}; color: #FFFFFF; border: none; border-radius: 11px; padding: 5px 8px; }} QPushButton:hover {{ background: {CORAL_DARK}; }} QPushButton:pressed {{ background: #96382F; }} QPushButton:disabled {{ background: #D9B0AB; color: #FFF8F7; }}")
        elif kind == "soft":
            b.setStyleSheet(f"QPushButton {{ background: {CARD}; color: {INK}; border: 1px solid {LINE}; border-radius: 11px; padding: 5px 5px; }} QPushButton:hover {{ background: #EDF3FB; border-color: #A9C2E0; }} QPushButton:pressed {{ background: #DCE9F8; }} QPushButton:disabled {{ background: #F0F1F2; color: #9AA7B8; border-color: #E2E6EC; }}")
        else:
            b.setStyleSheet(f"QPushButton {{ background: {CARD}; color: {INK}; border: 1px solid {LINE}; border-radius: 11px; padding: 5px 8px; }} QPushButton:hover {{ background: #EDF3FB; border-color: #A9C2E0; }} QPushButton:pressed {{ background: #DCE9F8; }} QPushButton:disabled {{ background: #F0F1F2; color: #9AA7B8; }}")
        return b

    # ================================================================== geometry
    def open_near(self, pet_geom: QRect) -> None:
        self.show()
        self.raise_()
        self.activateWindow()
        screen = self.screen()
        avail = screen.availableGeometry() if screen is not None else QRect(0, 0, 1920, 1040)
        x = pet_geom.right() + 10
        if x + self.width() > avail.right():
            x = pet_geom.left() - self.width() - 10
        if x < avail.left():
            x = max(avail.left(), avail.right() - self.width() - 12)
        y = pet_geom.top() - 16
        y = max(avail.top(), min(y, avail.bottom() - self.height() - 4))
        self.move(x, y)
        self._start_feed()

    def hide_panel(self) -> None:
        self._stop_feed()
        self.hide()

    def closeEvent(self, event) -> None:  # noqa: N802
        self._stop_feed()
        event.ignore()
        self.hide()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._is_visible = True
        self._start_feed()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._is_visible = False
        self._stop_feed()
        super().hideEvent(event)

    # ================================================================== feed thread
    def _start_feed(self) -> None:
        if self._thread is not None and self._thread.is_alive():
            return
        self._stop_evt.clear()
        self._thread = threading.Thread(target=self._feed_loop, name="dog-vision-feed", daemon=True)
        self._thread.start()
        self._aux_thread = threading.Thread(target=self._aux_loop, name="dog-vision-aux", daemon=True)
        self._aux_thread.start()

    def _stop_feed(self) -> None:
        self._stop_evt.set()
        for t in (self._thread, self._aux_thread):
            if t is not None and t.is_alive() and t is not threading.current_thread():
                t.join(timeout=0.3)
        self._thread = None
        self._aux_thread = None

    def _feed_loop(self) -> None:
        """Frames only (~3 fps); status/detect live on a separate thread."""
        client = self.client
        while not self._stop_evt.is_set():
            t0 = time.monotonic()
            try:
                raw = client.frame(timeout=1.6)
                try:
                    enh = enhance_preview(raw)
                except Exception:
                    enh = raw
                self.frameReady.emit(raw, enh)
                self._offline_reported = False
            except DogUnreachable as exc:
                if not self._offline_reported:
                    self._offline_reported = True
                    self.offline.emit(str(exc)[:160])
                self._stop_evt.wait(1.0)
                continue
            except Exception as exc:  # noqa: BLE001
                if not self._offline_reported:
                    self._offline_reported = True
                    self.offline.emit(str(exc)[:160])
                self._stop_evt.wait(1.0)
                continue

            # approximately 3 fps; account for work already spent
            elapsed = time.monotonic() - t0
            wait = max(0.06, 0.30 - elapsed)
            self._stop_evt.wait(wait)

    def _aux_loop(self) -> None:
        """Telemetry + local face detection, kept off the frame path."""
        client = self.client
        while not self._stop_evt.is_set():
            try:
                st = client.status(timeout=1.5)
                if isinstance(st, dict):
                    self.statusReady.emit(st)
            except Exception:
                pass
            # Telemetry is slow-changing; HOG face detection costs ~1s of Pi CPU,
            # so keep the automatic pass around every ~6s to preserve battery.
            if self._stop_evt.wait(2.0):
                break
            try:
                det = client.detect(timeout=2.2)
                if isinstance(det, dict):
                    self.detectReady.emit(det)
            except Exception:
                pass
            if self._stop_evt.wait(3.0):
                break

    # ================================================================== feed slots (UI thread)
    def _on_frame(self, raw: bytes, enh: bytes) -> None:
        now = time.time()
        if self._last_frame_wall:
            dt = now - self._last_frame_wall
            if 0.05 < dt < 2.5:
                inst = 1.0 / dt
                self._fps = inst if self._fps <= 0 else self._fps * 0.72 + inst * 0.28
        self._last_frame_wall = now
        self._raw_bytes = raw
        self._enh_bytes = enh
        raw_img = QImage.fromData(raw)
        enh_img = QImage.fromData(enh)
        if raw_img.isNull():
            return
        self.viewport._raw = raw
        self.viewport.fps = self._fps
        self.viewport.found = None if time.time() - self._detect_ts > 4.5 else self.viewport.found
        self.viewport.set_frame_qimages(raw_img, enh_img if not enh_img.isNull() else raw_img)
        self.viewport._raw_img = raw_img
        self.viewport._enh_img = enh_img if not enh_img.isNull() else raw_img
        self.viewport.update()
        self._set_controls_enabled(True)
        if self._offline_reported:
            self._offline_reported = False

    def _on_status(self, st: dict) -> None:
        self._status = st
        bat = st.get("battery")
        fw = st.get("firmware")
        try:
            bat_i = int(bat)
        except Exception:
            bat_i = None
        if bat_i is None:
            self.battery_pill.setText("电量 —")
            self.battery_pill.setStyleSheet("color: #D7E6F8; background: #2A4B77; border-radius: 10px; padding: 3px 10px;")
        elif bat_i <= 15:
            self.battery_pill.setText(f"电量 {bat_i}% · 该充电啦")
            self.battery_pill.setStyleSheet("color: #6B370D; background: #FFE4C4; border-radius: 10px; padding: 3px 10px;")
        elif bat_i <= 30:
            self.battery_pill.setText(f"电量 {bat_i}% · 偏低")
            self.battery_pill.setStyleSheet("color: #6B370D; background: #FFE9CE; border-radius: 10px; padding: 3px 10px;")
        else:
            self.battery_pill.setText(f"电量 {bat_i}%")
            self.battery_pill.setStyleSheet("color: #D7F5E9; background: #1F6B5A; border-radius: 10px; padding: 3px 10px;")
        self.online_pill.setText("● 在线 · 她醒着")
        self.online_pill.setStyleSheet("color: #D9F8EC; background: #1F6B5A; border-radius: 10px; padding: 3px 10px;")
        self.fw_label.setText(f"固件 {fw or '—'}")
        try:
            roll = float(st.get("roll", 0.0)); pitch = float(st.get("pitch", 0.0)); yaw = float(st.get("yaw", 0.0))
            self.posture_label.setText(f"姿态 r {roll:+.1f}° p {pitch:+.1f}° y {yaw:+.1f}°")
        except Exception:
            self.posture_label.setText("姿态 —")
        # disable movement on critically low battery
        if bat_i is not None and bat_i <= 5:
            for b in (self.btn_forward, self.btn_back, self.btn_left, self.btn_right):
                b.setEnabled(False)
            self.btn_stop.setEnabled(True)
        else:
            self._set_controls_enabled(True)

    def _on_detect(self, det: dict) -> None:
        self._detect_ts = time.time()
        found = bool(det.get("found"))
        self.viewport.found = found
        try:
            self.viewport.cx = int(det.get("cx") or 320)
            self.viewport.offset_deg = float(det.get("offset_deg") or 0.0)
        except Exception:
            self.viewport.cx = 320; self.viewport.offset_deg = 0.0
        if found:
            sign = "+" if self.viewport.offset_deg >= 0 else ""
            side = "正前方" if abs(self.viewport.offset_deg) < 8 else ("左侧" if self.viewport.offset_deg > 0 else "右侧")
            self.radar_label.setText(f"她看到人脸啦 · {side}偏移 {sign}{self.viewport.offset_deg:.1f}°")
        else:
            self.radar_label.setText("她正看着外面 · 还没看到人脸")
        self.viewport.update()

    def _on_offline(self, detail: str) -> None:
        self.online_pill.setText("● 离线 · 还没连上")
        self.online_pill.setStyleSheet("color: #FFE1DC; background: #6E3A34; border-radius: 10px; padding: 3px 10px;")
        self.battery_pill.setText("电量 —")
        self.battery_pill.setStyleSheet("color: #D7E6F8; background: #2A4B77; border-radius: 10px; padding: 3px 10px;")
        self.posture_label.setText("姿态 —")
        self.radar_label.setText("她暂时看不到外面的画面，身体也动不了")
        self.viewport.set_offline(detail)
        self._set_controls_enabled(False)
        self.toast.setText("她暂时没连上小身体：确认它已开机；点画面里的「重新连接」或稍等自动重试")
        self.toast.setStyleSheet(f"color: {CORAL_DARK}; background: transparent;")

    def _set_controls_enabled(self, online: bool) -> None:
        for b in (self.btn_forward, self.btn_back, self.btn_left, self.btn_right, self.btn_stop, self.btn_photo, self.btn_detect, self.btn_speak):
            b.setEnabled(online)
        if online:
            # movement buttons may still be disabled by very low battery in _on_status
            try:
                bat = int(self._status.get("battery")) if self._status else None
            except Exception:
                bat = None
            if bat is not None and bat <= 5:
                for b in (self.btn_forward, self.btn_back, self.btn_left, self.btn_right):
                    b.setEnabled(False)
        self.btn_gallery.setEnabled(True)
        self.voice_edit.setEnabled(online)

    # ================================================================== controls
    def _toggle_enhance(self) -> None:
        self._enhance_on = not self._enhance_on
        self.viewport.show_enhanced = self._enhance_on
        self.en_btn.setText("柔光提亮：开" if self._enhance_on else "原始画面")
        self.en_btn.setStyleSheet(self._chip_style(active=self._enhance_on))
        self.en_btn.setToolTip("当前：本地柔光提亮预览（点击切回原始画面）" if self._enhance_on else "当前：她身体的原始画面（点击开启本地柔光提亮）")
        self.viewport.update()

    def _set_toast(self, text: str, ok: bool = True) -> None:
        self.toast.setText(text)
        self.toast.setStyleSheet(f"color: {MINT if ok else CORAL_DARK}; background: transparent;")

    def _run_body(self, label: str, fn: Callable[[], str]) -> None:
        self._set_toast(f"正在让鲸鲸{label}…", True)

        def worker() -> None:
            try:
                res = fn()
                self.actionDone.emit(label, str(res), True)
            except Exception as exc:  # noqa: BLE001
                self.actionDone.emit(label, str(exc), False)

        threading.Thread(target=worker, name=f"dog-action-{label}", daemon=True).start()

    def _emergency_stop(self) -> None:
        self._set_toast("急停指令已发出…", True)

        def worker() -> None:
            try:
                self.client.stop()
                self.actionDone.emit("急停", "已立刻停下", True)
            except Exception as exc:  # noqa: BLE001
                self.actionDone.emit("急停", str(exc), False)

        threading.Thread(target=worker, name="dog-stop", daemon=True).start()

    def _on_action_done(self, label: str, result: str, ok: bool) -> None:
        if ok:
            short = result if len(result) <= 28 else result[:27] + "…"
            self._set_toast(f"{label}：{short}", True)
        else:
            self._set_toast(f"{label}没成功：{result[:52]}", False)

    def _take_photo(self) -> None:
        raw = self._raw_bytes
        if not raw:
            self._set_toast("还没收到画面，稍等一下再留影～", False)
            return
        enhance_on = self._enhance_on
        client = self.client

        def worker() -> None:
            try:
                path = client.save_photo(raw)
                extra = ""
                if enhance_on:
                    try:
                        enh = enhance_preview(raw)
                        lifted = path.with_name(path.stem + "_lifted.jpg")
                        lifted.write_bytes(enh)
                        extra = "（原片 + 柔光提亮版）"
                    except Exception:
                        pass
                self.actionDone.emit("留影", f"已收进留影册 {path.name} {extra}", True)
            except Exception as exc:  # noqa: BLE001
                self.actionDone.emit("留影", str(exc), False)

        threading.Thread(target=worker, name="dog-photo", daemon=True).start()

    def _detect_once(self) -> None:
        self._set_toast("让她仔细看看画面里有没有人…", True)

        def worker() -> None:
            try:
                det = self.client.detect(timeout=2.5)
                self.detectReady.emit(det)
                if det.get("found"):
                    self.actionDone.emit("看看有人吗", f"看到人脸，偏移 {float(det.get('offset_deg') or 0.0):+.1f}°", True)
                else:
                    self.actionDone.emit("看看有人吗", "她还没看到人脸", True)
            except Exception as exc:  # noqa: BLE001
                self.actionDone.emit("看看有人吗", str(exc), False)

        threading.Thread(target=worker, name="dog-detect", daemon=True).start()

    def _open_gallery(self) -> None:
        self._gallery_dir.mkdir(parents=True, exist_ok=True)
        try:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self._gallery_dir)))
            self._set_toast(f"留影册目录：{self._gallery_dir}", True)
        except Exception as exc:  # noqa: BLE001
            self._set_toast(f"打不开目录：{exc}", False)

    def _speak(self) -> None:
        text = self.voice_edit.text().strip()
        if not text:
            self._set_toast("先写一句想借她的小身体说的话呀～", False)
            self.voice_edit.setFocus()
            return
        self._set_toast("正在把这句话交给鲸鲸，让她替你说出口…", True)

        def worker() -> None:
            try:
                res = self.client.speak(text)
                self.actionDone.emit("借她说一句", res, True)
            except Exception as exc:  # noqa: BLE001
                self.actionDone.emit("借她说一句", str(exc), False)

        threading.Thread(target=worker, name="dog-speak", daemon=True).start()

    def _reconnect(self) -> None:
        self._set_toast("正在重新连接她的小身体，必要时会轻轻叫醒她…", True)
        self._offline_reported = False
        base = self.base_dir
        bridge = base / "bridge" / "server.py"
        py = str(Path(sys.executable))

        def worker() -> None:
            try:
                # First just peek: the feed thread auto-reconnects if it is back.
                try:
                    self.client.status(timeout=1.2)
                    self.actionDone.emit("重新连接", "她已经醒着啦", True)
                    return
                except Exception:
                    pass
                proc = subprocess.run(
                    [py, str(bridge), "robot_dog", "ensure_server"],
                    input="{}", capture_output=True, text=True, encoding="utf-8", errors="replace",
                    cwd=str(base), timeout=90,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                out = (proc.stdout or "").strip().splitlines()
                ok = False
                msg = ""
                if out:
                    try:
                        import json as _json
                        payload = _json.loads(out[-1])
                        ok = bool(payload.get("ok"))
                        msg = str(payload.get("result") or (payload.get("error") or {}).get("message") or "")
                    except Exception:
                        msg = out[-1][:120]
                if ok:
                    self.actionDone.emit("重新连接", "她的小身体已经醒来，正在重新看世界…", True)
                    self._offline_reported = False
                else:
                    safe_msg = (msg or "").replace("机器狗服务", "她的小身体").replace("机器狗", "她的小身体")
                    self.actionDone.emit("重新连接", safe_msg or "还没能唤醒她的小身体", False)
            except Exception as exc:  # noqa: BLE001
                self.actionDone.emit("重新连接", str(exc), False)

        threading.Thread(target=worker, name="dog-reconnect", daemon=True).start()
