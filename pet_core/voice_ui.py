"""鲸鲸的声音调音台：开关自动朗读、选声线、调音调/语速/音量，实时试听并保存。"""
from __future__ import annotations

import math
import logging
from pathlib import Path
from typing import Any

from PyQt6.QtCore import QPoint, QRect, Qt, QTimer
from PyQt6.QtGui import QColor, QFont, QPainter, QPainterPath, QPixmap
from PyQt6.QtWidgets import (
    QApplication,
    QFrame,
    QHBoxLayout,
    QInputDialog,
    QLabel,
    QLineEdit,
    QPushButton,
    QSlider,
    QToolButton,
    QVBoxLayout,
    QWidget,
)

from pet_core.voice import LOCAL_PREVIEW_TEXT, PRESETS, VoiceService

log = logging.getLogger("whale_pet.voice_ui")

INK = "#182440"
INK_SOFT = "#425572"
MUTED = "#76839A"
NAVY = "#182B4D"
NAVY_2 = "#27436C"
PAPER = "#F7F4ED"
CARD = "#FFFFFF"
LINE = "#DDE3EC"
CORAL = "#E46F63"
CORAL_DARK = "#C9554B"
MINT = "#2F9B7A"
LAVENDER = "#EEEAFB"


def _font(pt: float, bold: bool = False) -> QFont:
    f = QFont("Microsoft YaHei UI")
    f.setPointSizeF(pt)
    f.setBold(bold)
    return f


QUICK_PRESETS: list[tuple[str, str, int, int, str]] = [
    ("自然原声", "zh-CN-XiaoxiaoNeural", 0, 0, "旁白同款"),
    ("温柔微甜", "zh-CN-XiaoxiaoNeural", 10, -3, "当前默认"),
    ("可爱微甜", "zh-CN-XiaoxiaoNeural", 18, -4, "推荐 · 更软更甜"),
    ("软糯超萌", "zh-CN-XiaoyiNeural", 10, -4, "更幼更动漫"),
    ("元气活泼", "zh-CN-XiaoyiNeural", 0, 0, "清脆轻快"),
]


class SoundWaveBanner(QWidget):
    """一小段手绘感的声纹装饰，给调音台一点声音的呼吸感。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(44)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        bars = 38
        for i in range(bars):
            t = i / max(1, bars - 1)
            env = 0.35 + 0.65 * abs(math.sin(t * math.pi * 2.5))
            bh = int(h * env * (0.42 + 0.58 * abs(math.sin(i * 0.72))))
            x = 4 + int(t * (w - 12))
            alpha = int(90 + 150 * env)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(98, 158, 220, alpha))
            p.drawRoundedRect(x, (h - bh) // 2, 4, max(4, bh), 2, 2)
        p.end()


class VoiceTunePanel(QWidget):
    def __init__(self, base_dir: Path | str, voice: VoiceService, parent=None):
        super().__init__(parent)
        self.base_dir = Path(base_dir)
        self.voice = voice
        self._drag_offset: QPoint | None = None
        self._dirty = False
        self._hl_preset: str | None = "__unset__"
        self._last_label_texts: dict[str, str] = {}
        self._last_status_text = ""
        self._loading = True
        self._pending_live = False
        self._live_enabled = False
        self._dafeiyu_mode = False
        self._live_timer = QTimer(self)
        self._live_timer.setSingleShot(True)
        self._live_timer.setInterval(260)
        self._live_timer.timeout.connect(self._live_preview)
        self.setWindowTitle("鲸鲸的声音调音台")
        self.setWindowFlags(Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool | Qt.WindowType.WindowStaysOnTopHint)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setFixedSize(438, 798)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(12, 10, 12, 16)
        outer.setSpacing(0)
        self.card = QFrame()
        self.card.setObjectName("tuneCard")
        # 不用 QGraphicsDropShadowEffect：透明无边框窗口上，滑杆每次重绘都会触发
        # 整张 438x720 卡片实时高斯模糊。改用静态描边，重绘只发生在变化的小控件上。
        self.card.setStyleSheet(f"QFrame#tuneCard {{ background: {PAPER}; border: 1.4px solid #BCCBDE; border-radius: 20px; }}")
        outer.addWidget(self.card)
        root = QVBoxLayout(self.card)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ------------------------------------------------------------ header
        header = QFrame()
        header.setFixedHeight(96)
        header.setStyleSheet(
            f"QFrame {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {NAVY}, stop:0.72 {NAVY_2}, stop:1 #36578A); "
            "border-top-left-radius: 19px; border-top-right-radius: 19px; border: none; }}"
        )
        hl = QHBoxLayout(header)
        hl.setContentsMargins(16, 12, 12, 10)
        hl.setSpacing(10)
        avatar = QLabel()
        avatar.setFixedSize(52, 52)
        avatar.setStyleSheet("background: transparent; border: none;")
        pm_path = self.base_dir / "assets" / "ui" / "whale_chat_icon_96.png"
        if pm_path.exists():
            pm = QPixmap(str(pm_path))
            if not pm.isNull():
                avatar.setPixmap(pm.scaled(52, 52, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        hl.addWidget(avatar)
        titles = QVBoxLayout()
        titles.setContentsMargins(0, 2, 0, 0)
        titles.setSpacing(2)
        trow = QHBoxLayout()
        trow.setSpacing(7)
        title = QLabel("鲸鲸的声音调音台")
        title.setFont(_font(14.5, True))
        title.setStyleSheet("color: #FFFFFF; background: transparent; border: none;")
        trow.addWidget(title)
        pill = QLabel("深海声纹")
        pill.setFont(_font(7.5, True))
        pill.setStyleSheet("color: #FFE8E1; background: #3B5E92; border-radius: 7px; padding: 2px 7px; border: none;")
        trow.addWidget(pill)
        trow.addStretch(1)
        titles.addLayout(trow)
        sub = QLabel("把她的声音调成你最喜欢的样子 · 改动自动保存，点试听才发声")
        sub.setFont(_font(8.2))
        sub.setStyleSheet("color: #C7D6EC; background: transparent; border: none;")
        titles.addWidget(sub)
        hl.addLayout(titles, 1)
        close_btn = QToolButton()
        close_btn.setText("×")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setFont(_font(14))
        close_btn.setFixedSize(28, 28)
        close_btn.setStyleSheet("QToolButton { color: #D3E0F3; background: transparent; border: none; border-radius: 9px; } QToolButton:hover { background: #36578A; color: white; }")
        close_btn.clicked.connect(self.hide)
        hl.addWidget(close_btn, 0, Qt.AlignmentFlag.AlignTop)
        root.addWidget(header)

        body = QVBoxLayout()
        body.setContentsMargins(16, 12, 16, 10)
        body.setSpacing(10)

        # ---------------------------------------------------- auto speech toggle
        toggle_card = QFrame()
        toggle_card.setStyleSheet(f"QFrame {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 13px; }}")
        tl = QHBoxLayout(toggle_card)
        tl.setContentsMargins(12, 9, 10, 9)
        tl.setSpacing(10)
        tv = QVBoxLayout()
        tv.setSpacing(1)
        auto_title = QLabel("自动朗读每条回复")
        auto_title.setFont(_font(10.2, True))
        auto_title.setStyleSheet(f"color: {INK}; background: transparent; border: none;")
        tv.addWidget(auto_title)
        self.auto_hint = QLabel("关闭时不会打扰你；仍可点回复旁的「朗读」单独听某一句")
        self.auto_hint.setFont(_font(8))
        self.auto_hint.setWordWrap(True)
        self.auto_hint.setStyleSheet(f"color: {MUTED}; background: transparent; border: none;")
        tv.addWidget(self.auto_hint)
        tl.addLayout(tv, 1)
        self.auto_btn = QPushButton("已关闭")
        self.auto_btn.setCheckable(True)
        self.auto_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.auto_btn.setFixedSize(82, 32)
        self.auto_btn.setFont(_font(9.5, True))
        self.auto_btn.clicked.connect(self._toggle_auto)
        tl.addWidget(self.auto_btn)
        body.addWidget(toggle_card)

        self.summary = QLabel("")
        self.summary.setFont(_font(8.9, True))
        self.summary.setStyleSheet(
            "QLabel { color: #1B3B67; background: #EAF2FD; border: 1px solid #CFDDF0; border-radius: 9px; padding: 6px 10px; }"
        )
        body.addWidget(self.summary)

        self.fast_btn = QPushButton("⚡ 本地神经语音（离线秒回 · 小雅）")
        self.fast_btn.setCheckable(True)
        self.fast_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fast_btn.setFixedHeight(32)
        self.fast_btn.setFont(_font(8.6, True))
        self.fast_btn.clicked.connect(self._toggle_fast_local)
        body.addWidget(self.fast_btn)

        self.dafeiyu_btn = QPushButton("★ 大肥鱼 · 机灵少女（BreezeBlue 官方原声 · 一键换声）")
        self.dafeiyu_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.dafeiyu_btn.setFixedHeight(34)
        self.dafeiyu_btn.setFont(_font(8.7, True))
        self.dafeiyu_btn.setStyleSheet(
            f"QPushButton {{ background: qlineargradient(x1:0,y1:0,x2:1,y2:0, stop:0 {NAVY}, stop:1 #3E6396); color: white; border: none; border-radius: 11px; padding: 0 10px; }}"
            "QPushButton:hover { background: #2A4B78; } QPushButton:pressed { background: #13213B; }"
        )
        self.dafeiyu_btn.clicked.connect(self._apply_dafeiyu)
        body.addWidget(self.dafeiyu_btn)

        # --------------------------------------------------------- quick presets
        sec1 = QLabel("先挑一个喜欢的起点")
        sec1.setFont(_font(9, True))
        sec1.setStyleSheet(f"color: {INK_SOFT}; background: transparent;")
        body.addWidget(sec1)
        grid = QHBoxLayout()
        grid.setSpacing(5)
        self.preset_btns: dict[str, QPushButton] = {}
        for name, _voice, _pitch, _rate, tag in QUICK_PRESETS:
            b = QPushButton(("★ " if name == "可爱微甜" else "") + name)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFixedHeight(34)
            b.setFont(_font(8.7, name == "可爱微甜"))
            b.setToolTip(tag)
            b.clicked.connect(lambda _=False, n=name: self._apply_quick(n))
            grid.addWidget(b, 1)
            self.preset_btns[name] = b
        body.addLayout(grid)
        self.quick_hint = QLabel("★ 可爱微甜：保留晓晓的温柔底子，音调 +18Hz、语速 -4%，更软糯一点")
        self.quick_hint.setFont(_font(7.8))
        self.quick_hint.setStyleSheet(f"color: {MUTED}; background: transparent;")
        self.quick_hint.setWordWrap(True)
        body.addWidget(self.quick_hint)

        # ---------------------------------------------------------- tuning card
        tune_card = QFrame()
        tune_card.setStyleSheet(f"QFrame {{ background: {CARD}; border: 1px solid {LINE}; border-radius: 13px; }}")
        tcl = QVBoxLayout(tune_card)
        tcl.setContentsMargins(13, 11, 13, 11)
        tcl.setSpacing(8)

        base_row = QHBoxLayout()
        base_row.setSpacing(8)
        bl = QLabel("声线底子")
        bl.setFont(_font(9.2, True))
        bl.setStyleSheet(f"color: {INK}; background: transparent; border: none;")
        base_row.addWidget(bl)
        base_row.addStretch(1)
        self.base_xiao = QPushButton("晓晓 · 温暖自然")
        self.base_yi = QPushButton("晓伊 · 活泼动漫")
        for b, voice_name in ((self.base_xiao, "zh-CN-XiaoxiaoNeural"), (self.base_yi, "zh-CN-XiaoyiNeural")):
            b.setCheckable(True)
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.setFixedHeight(28)
            b.setFont(_font(8.3, True))
            b.clicked.connect(lambda _=False, v=voice_name: self._set_base_voice(v))
            base_row.addWidget(b)
        tcl.addLayout(base_row)

        self.pitch_slider, self.pitch_val, pitch_box = self._slider_row("音调", -20, 50, "低沉自然", "甜美偏高")
        tcl.addLayout(pitch_box)
        self.rate_slider, self.rate_val, rate_box = self._slider_row("语速", -20, 20, "慢 · 软糯", "快 · 利落")
        tcl.addLayout(rate_box)
        self.volume_slider, self.volume_val, vol_box = self._slider_row("音量", 0, 100, "轻声", "响亮")
        tcl.addLayout(vol_box)
        self.pitch_slider.valueChanged.connect(self._on_param_changed)
        self.rate_slider.valueChanged.connect(self._on_param_changed)
        self.volume_slider.valueChanged.connect(self._on_volume_changed)
        self.tip = QLabel("小贴士：晓晓底子 +16~+24Hz、语速 -3%~-6%，软甜不过幼。拖动即时生效并自动保存；点「试听这个声音」才会发声。")
        self.tip.setFont(_font(7.9))
        self.tip.setWordWrap(True)
        self.tip.setStyleSheet("color: #7B5C2E; background: #FFF6E7; border: 1px solid #F0DFC0; border-radius: 8px; padding: 6px 8px;")
        tcl.addWidget(self.tip)
        body.addWidget(tune_card)

        # ------------------------------------------------------------- preview
        sec2_row = QHBoxLayout()
        sec2_row.setContentsMargins(0, 0, 0, 0)
        sec2 = QLabel("试听这一句 · 松手自动保存，点下方按钮才发声")
        sec2.setFont(_font(8.6, True))
        sec2.setStyleSheet(f"color: {INK_SOFT}; background: transparent;")
        sec2_row.addWidget(sec2)
        sec2_row.addStretch(1)
        self.live_btn = QToolButton()
        self.live_btn.setText("自动试听：关")
        self.live_btn.setCheckable(True)
        self.live_btn.setChecked(False)
        self.live_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.live_btn.setFont(_font(7.8, True))
        self.live_btn.setStyleSheet(
            f"QToolButton {{ color: {MUTED}; background: #EEF1F5; border: none; border-radius: 7px; padding: 2px 6px; }}"
            "QToolButton:hover { background: #E2E8F0; }"
        )
        self.live_btn.clicked.connect(self._toggle_live)
        sec2_row.addWidget(self.live_btn)
        body.addLayout(sec2_row)
        self.preview_input = QLineEdit(LOCAL_PREVIEW_TEXT)
        self.preview_input.setFont(_font(9.3))
        self.preview_input.setFixedHeight(34)
        self.preview_input.setStyleSheet(
            f"QLineEdit {{ background: #FFFFFF; color: {INK}; border: 1.4px solid {LINE}; border-radius: 10px; padding: 0 10px; }}"
            "QLineEdit:focus { border: 1.4px solid #7C97C2; }"
        )
        body.addWidget(self.preview_input)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self.preview_btn = QPushButton("试听这个声音")
        self.preview_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.preview_btn.setFixedHeight(38)
        self.preview_btn.setFont(_font(9.6, True))
        self.preview_btn.setStyleSheet(
            f"QPushButton {{ background: {NAVY}; color: white; border: none; border-radius: 12px; padding: 0 14px; }}"
            f"QPushButton:hover {{ background: #26436C; }} QPushButton:pressed {{ background: #13213B; }}"
        )
        self.preview_btn.clicked.connect(self._preview)
        btn_row.addWidget(self.preview_btn, 1)
        self.save_btn = QPushButton("保存并使用")
        self.save_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.save_btn.setFixedHeight(38)
        self.save_btn.setFont(_font(9.6, True))
        self.save_btn.setStyleSheet(
            f"QPushButton {{ background: {CORAL}; color: white; border: none; border-radius: 12px; padding: 0 14px; }}"
            f"QPushButton:hover {{ background: {CORAL_DARK}; }} QPushButton:pressed {{ background: #B44940; }}"
        )
        self.save_btn.clicked.connect(self._save)
        btn_row.addWidget(self.save_btn, 1)
        body.addLayout(btn_row)

        foot = QHBoxLayout()
        foot.setSpacing(6)
        self.status = QLabel("准备就绪")
        self.status.setFont(_font(8.2))
        self.status.setWordWrap(True)
        self.status.setStyleSheet(f"color: {MUTED}; background: transparent;")
        foot.addWidget(self.status, 1)
        reset_btn = QToolButton()
        reset_btn.setText("恢复默认参数")
        reset_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        reset_btn.setFont(_font(8.2))
        reset_btn.setStyleSheet("QToolButton { color: #46689C; background: transparent; border: none; padding: 2px; } QToolButton:hover { color: #1D3C6B; text-decoration: underline; }")
        reset_btn.clicked.connect(self._reset)
        foot.addWidget(reset_btn, 0, Qt.AlignmentFlag.AlignBottom)
        body.addLayout(foot)
        body.addStretch(1)
        root.addLayout(body)

        self.voice.statusChanged.connect(self._on_voice_status)
        self.refresh()

    # ---------------------------------------------------------------- builders
    def _slider_row(self, label: str, lo: int, hi: int, left_hint: str, right_hint: str):
        box = QVBoxLayout()
        box.setSpacing(1)
        top = QHBoxLayout()
        name = QLabel(label)
        name.setFont(_font(9.1, True))
        name.setStyleSheet(f"color: {INK}; background: transparent; border: none;")
        val = QLabel("")
        val.setFont(_font(9.2, True))
        val.setStyleSheet(f"color: {CORAL_DARK}; background: transparent; border: none;")
        top.addWidget(name)
        top.addStretch(1)
        top.addWidget(val)
        box.addLayout(top)
        slider = QSlider(Qt.Orientation.Horizontal)
        slider.setRange(lo, hi)
        slider.setSingleStep(1)
        slider.setPageStep(2)
        slider.setFixedHeight(24)
        slider.setStyleSheet(
            "QSlider::groove:horizontal { height: 6px; background: #E6EBF3; border-radius: 3px; margin: 0 2px; }"
            "QSlider::sub-page:horizontal { background: #6E9ED8; border-radius: 3px; }"
            "QSlider::handle:horizontal { width: 18px; height: 18px; margin: -6px 0; border-radius: 9px; background: #FFFFFF; border: 2px solid #3D72B3; }"
            "QSlider::handle:horizontal:hover { border-color: #E46F63; background: #FFF4EF; }"
        )
        box.addWidget(slider)
        hints = QHBoxLayout()
        lh = QLabel(left_hint)
        rh = QLabel(right_hint)
        for h in (lh, rh):
            h.setFont(_font(7.5))
            h.setStyleSheet(f"color: {MUTED}; background: transparent; border: none;")
        hints.addWidget(lh)
        hints.addStretch(1)
        hints.addWidget(rh)
        box.addLayout(hints)
        return slider, val, box

    # ------------------------------------------------------------------ refresh
    def refresh(self) -> None:
        self._live_timer.stop()
        self._pending_live = False
        self._dirty = False
        self._refresh_fast_btn()
        spec = self.voice.current_spec()
        if spec.get("engine") == "breeze":
            self._dafeiyu_mode = True
            self._loading = True
            self.volume_slider.setValue(int(round(self.voice._audio_volume * 100)))
            self._loading = False
            self._set_auto_view(self.voice.enabled)
            for w in (self.pitch_slider, self.rate_slider, self.base_xiao, self.base_yi):
                w.setEnabled(False)
            self._hl_preset = None
            off = f"QPushButton {{ background: #FFFFFF; color: {INK_SOFT}; border: 1px solid {LINE}; border-radius: 10px; padding: 5px 2px; }}"
            for b in self.preset_btns.values():
                b.setStyleSheet(off)
            self.summary.setText("当前：大肥鱼 · 机灵少女（BreezeBlue 官方原声）　不用调音")
            self.quick_hint.setText("已选中视频同款大肥鱼官方声线：清甜、机灵、带一点奶气。点「试听这个声音」或直接聊天；想玩滑杆可点上面晓晓/晓伊预设切回。")
            self._set_status("大肥鱼官方声线已生效 · 改动无需手调；点「试听这个声音」用官方声线念一句")
            return
        self._dafeiyu_mode = False
        for w in (self.pitch_slider, self.rate_slider, self.base_xiao, self.base_yi):
            w.setEnabled(True)
        voice_id = spec.get("voice", "zh-CN-XiaoxiaoNeural")
        try:
            pitch = int(str(spec.get("pitch", "+10Hz")).replace("Hz", "").replace("+", ""))
        except Exception:
            pitch = 10
        try:
            rate = int(str(spec.get("rate", "-3%")).replace("%", "").replace("+", ""))
        except Exception:
            rate = -3
        self._loading = True
        self.pitch_slider.setValue(pitch)
        self.rate_slider.setValue(rate)
        self.volume_slider.setValue(int(round(self.voice._audio_volume * 100)))
        self._set_base_checked(voice_id)
        self._update_labels()
        self._set_auto_view(self.voice.enabled)
        self.quick_hint.setText("★ 可爱微甜：保留晓晓的温柔底子，音调 +18Hz、语速 -4%，更软糯一点；点一下即保存，想听再点「试听这个声音」。")
        self._dirty = False
        self._highlight_matching_preset()
        self._loading = False
        self._set_status("已载入当前设置 · 拖动即时更新、松手自动保存；点「试听这个声音」才会播放")

    def _set_base_checked(self, voice_id: str) -> None:
        xiao = "Xiaoyi" not in voice_id
        self.base_xiao.setChecked(xiao)
        self.base_yi.setChecked(not xiao)
        self._style_base_buttons()
        if hasattr(self, "_loading") and hasattr(self, "summary"):
            self._refresh_summary()

    def _style_base_buttons(self) -> None:
        common = "QPushButton { border-radius: 9px; padding: 3px 9px; }"
        on = common + f"QPushButton {{ background: {NAVY}; color: white; border: 1px solid {NAVY}; }}"
        off = common + f"QPushButton {{ background: #F2F5F9; color: {INK_SOFT}; border: 1px solid {LINE}; }} QPushButton:hover {{ background: #E8EEF7; }}"
        self.base_xiao.setStyleSheet(on if self.base_xiao.isChecked() else off)
        self.base_yi.setStyleSheet(on if self.base_yi.isChecked() else off)
        self.base_xiao.setEnabled(True)
        self.base_yi.setEnabled(True)

    def _update_labels(self, *_args) -> None:
        if not hasattr(self, "_loading"):
            return
        p = self.pitch_slider.value()
        r = self.rate_slider.value()
        v = self.volume_slider.value()
        texts = {"pitch": f"{p:+d} Hz", "rate": f"{r:+d} %", "vol": f"{v} %"}
        if self._last_label_texts != texts:
            if self._last_label_texts.get("pitch") != texts["pitch"]:
                self.pitch_val.setText(texts["pitch"])
            if self._last_label_texts.get("rate") != texts["rate"]:
                self.rate_val.setText(texts["rate"])
            if self._last_label_texts.get("vol") != texts["vol"]:
                self.volume_val.setText(texts["vol"])
            self._last_label_texts = texts
        self._refresh_summary()
        if hasattr(self, "quick_hint") and not getattr(self, "_loading", False):
            self._highlight_matching_preset()

    def _refresh_summary(self) -> None:
        if not hasattr(self, "summary") or not hasattr(self, "pitch_slider"):
            return
        if getattr(self, "_dafeiyu_mode", False):
            self.summary.setText("当前：大肥鱼 · 机灵少女（BreezeBlue 官方原声）　不用调音")
            return
        base = "晓伊 · 活泼动漫" if self.base_yi.isChecked() else "晓晓 · 温暖自然"
        self.summary.setText(
            f"当前：{base}　音调 {self.pitch_slider.value():+d}Hz　语速 {self.rate_slider.value():+d}%　音量 {self.volume_slider.value()}%"
        )

    def _refresh_fast_btn(self) -> None:
        if not hasattr(self, "fast_btn"):
            return
        local = self.voice.engine_mode == "local"
        self.fast_btn.setChecked(local)
        self.fast_btn.setText("⚡ 本地神经语音：已开启（离线秒回 · 小雅）" if local else "⚡ 本地神经语音（离线秒回 · 小雅）")
        if local:
            self.fast_btn.setStyleSheet(
                "QPushButton { background: #E8F7EF; color: #176B52; border: 1.5px solid #7AC9AA; border-radius: 9px; padding: 0 10px; }"
                "QPushButton:hover { background: #D9F1E5; }"
            )
        else:
            self.fast_btn.setStyleSheet(
                "QPushButton { background: #FFFFFF; color: #46689C; border: 1px solid #C8D6E8; border-radius: 9px; padding: 0 10px; }"
                "QPushButton:hover { background: #F1F6FD; }"
            )

    def _toggle_fast_local(self) -> None:
        want = "local" if self.fast_btn.isChecked() else "neural"
        self.voice.set_engine_mode(want)
        self._dafeiyu_mode = False
        self.refresh()
        if want == "local":
            self._set_status("已开启本地神经语音：完全离线、不用等 Edge 服务器，命中缓存几乎即开；随时可再点一下切回晓晓")
        else:
            self._set_status("已切回晓晓神经音色（更柔和自然；首次出声受 Edge 网络影响可能几秒）")

    def _highlight_matching_preset(self) -> None:
        """只有真正跨入/离开某个预设时才改按钮样式：拖动滑杆的每一帧不再
        重建 5 个子控件的样式表（这是之前拖动发卡的主要原因之一）。"""
        cur = (self.current_voice(), self.pitch_slider.value(), self.rate_slider.value())
        matched = None
        for name, voice, pitch, rate, _tag in QUICK_PRESETS:
            if (voice, pitch, rate) == cur:
                matched = name
                break
        if matched == self._hl_preset:
            return
        self._hl_preset = matched
        for name, b in self.preset_btns.items():
            if name == matched:
                b.setStyleSheet(
                    f"QPushButton {{ background: #FFF1EB; color: {CORAL_DARK}; border: 1.5px solid {CORAL}; border-radius: 10px; padding: 5px 2px; }}"
                )
            else:
                b.setStyleSheet(
                    f"QPushButton {{ background: #FFFFFF; color: {INK_SOFT}; border: 1px solid {LINE}; border-radius: 10px; padding: 5px 2px; }}"
                    "QPushButton:hover { background: #F3F7FC; border-color: #BFCEE2; }"
                )

    def _set_status(self, text: str) -> None:
        if text and text != self._last_status_text:
            self._last_status_text = text
            self.status.setText(text)

    def _set_auto_view(self, enabled: bool) -> None:
        self.auto_btn.blockSignals(True)
        self.auto_btn.setChecked(bool(enabled))
        self.auto_btn.setText("已开启" if enabled else "已关闭")
        self.auto_btn.setStyleSheet(
            f"QPushButton {{ background: {MINT}; color: white; border: none; border-radius: 16px; }}"
            if enabled else
            f"QPushButton {{ background: #E9EDF3; color: {INK_SOFT}; border: 1px solid #D5DDE8; border-radius: 16px; }}"
            "QPushButton:hover { background: #DFE6F0; }"
        )
        self.auto_hint.setText("开启：她每次回复完都会自动念给你听；不需要时可随时关掉" if enabled else "已关闭自动朗读，不打扰你；想听时点某条回复旁的「朗读」或下面「试听」")
        self.auto_btn.blockSignals(False)

    # ------------------------------------------------------------------ events
    def _toggle_auto(self) -> None:
        on = bool(self.auto_btn.isChecked())
        self.voice.set_enabled(on)
        self._set_auto_view(on)
        self._set_status("已开启自动朗读：每次回复会读出来" if on else "已关闭自动朗读：只在你点「朗读 / 试听」时说话")

    def _set_base_voice(self, voice_id: str) -> None:
        self._live_timer.stop()
        self._loading = True
        self._set_base_checked(voice_id)
        if voice_id == "zh-CN-XiaoyiNeural":
            self.pitch_slider.setValue(10)
            self.rate_slider.setValue(-4)
        else:
            self.pitch_slider.setValue(18)
            self.rate_slider.setValue(-4)
        self._loading = False
        self._update_labels()
        self._highlight_matching_preset()
        self._commit_candidate(preview=False, why="已切换声线底子")

    def _apply_quick(self, name: str) -> None:
        for n, voice, pitch, rate, _tag in QUICK_PRESETS:
            if n == name:
                self._live_timer.stop()
                self._loading = True
                self._set_base_checked(voice)
                self.pitch_slider.setValue(pitch)
                self.rate_slider.setValue(rate)
                self._loading = False
                self._update_labels()
                self._highlight_matching_preset()
                self._commit_candidate(preview=False, why=f"已应用「{name}」")
                return

    def current_voice(self) -> str:
        return "zh-CN-XiaoyiNeural" if self.base_yi.isChecked() else "zh-CN-XiaoxiaoNeural"

    def _on_param_changed(self, *_args) -> None:
        """拖动音调/语速：立刻刷新数值；停手 0.65 秒后自动保存并试听新参数。"""
        if getattr(self, "_loading", False):
            return
        self._update_labels()
        self._dirty = True
        self._pending_live = True
        if self._live_enabled and self.live_btn.isChecked():
            self._set_status("参数已调整，松手后会自动保存并试听…")
        else:
            self._set_status("参数已调整，松手后自动保存（不会自动发声）· 想听请点「试听这个声音」")
        self._live_timer.start()  # 拖动期间不处理，停手 260ms 后才保存/试听一次

    def _on_volume_changed(self, value: int) -> None:
        """音量滑杆立即生效，正在播放时也能马上听出大小变化；无需合成。"""
        if getattr(self, "_loading", False):
            return
        self._update_labels()
        self.voice.set_audio_volume(value / 100.0)
        self._set_status(f"音量已实时调为 {value}%（立即生效）· 音调/语速松手后会自动试听")

    def _mark_dirty(self) -> None:
        self._on_param_changed()

    def _toggle_live(self) -> None:
        on = bool(self.live_btn.isChecked())
        self._live_enabled = on
        self.live_btn.setText("自动试听：开" if on else "自动试听：关")
        self.live_btn.setStyleSheet(
            "QToolButton { color: #2E6FAF; background: #E8F2FD; border: none; border-radius: 7px; padding: 2px 6px; } QToolButton:hover { background: #D6E8FB; }"
            if on else
            f"QToolButton {{ color: {MUTED}; background: #EEF1F5; border: none; border-radius: 7px; padding: 2px 6px; }} QToolButton:hover {{ background: #E2E8F0; }}"
        )
        if not on:
            self._live_timer.stop()
            if self._dirty:
                self._set_status("自动试听已关闭 · 点「保存并使用」应用当前参数，点「试听这个声音」才会发声")
            else:
                self._set_status("自动试听已关闭 · 只有点「试听这个声音」或开启自动朗读后才会发声")
        else:
            self._set_status("已开启自动试听：松开音调/语速滑杆后会自动试听并保存")
            if self._pending_live and self._dirty:
                self._live_timer.start(120)

    def _live_preview(self) -> None:
        if not self._pending_live or not self._dirty:
            return
        want_audio = bool(self._live_enabled and self.live_btn.isChecked())
        self._commit_candidate(preview=want_audio, why="参数已调整")

    def _commit_candidate(self, *, preview: bool, why: str = "已应用") -> None:
        """把当前控件值保存为生效的自定义参数；可选立即用短句试听。"""
        self._live_timer.stop()
        self._dafeiyu_mode = False
        for w in (self.pitch_slider, self.rate_slider, self.base_xiao, self.base_yi):
            w.setEnabled(True)
        self._refresh_summary()
        spec = self.voice.save_candidate(
            self.current_voice(),
            self.pitch_slider.value(),
            self.rate_slider.value(),
            self.volume_slider.value() / 100.0,
        )
        self._dirty = False
        self._pending_live = False
        self._highlight_matching_preset()
        pretty = f"音调 {spec['pitch']} · 语速 {spec['rate']} · 音量 {self.volume_slider.value()}%"
        if preview:
            text = self.preview_input.text().strip() or "主人主人～我是鲸鲸呀！"
            self._set_status(f"{why}并已生效：{pretty} · 正在准备试听…")
            instant = self.voice.local_preview(spec["voice"], self.pitch_slider.value(), self.rate_slider.value(), text)
            if not instant:
                self.voice.preview_candidate(text, spec["voice"], self.pitch_slider.value(), self.rate_slider.value())
        else:
            auto = "自动朗读开启" if self.voice.enabled else "自动朗读关闭，可点回复旁「朗读」"
            self._set_status(f"{why}并已保存：{pretty} · {auto}")

    def _preview(self) -> None:
        if getattr(self, "_dafeiyu_mode", False):
            if not self.voice.has_breeze_key():
                self._apply_dafeiyu()
                return
            self._set_status("正在请求大肥鱼官方声线合成试听…")
            self.voice.preview()
            return
        self._commit_candidate(preview=True, why="已保存当前参数")

    def _save(self) -> None:
        if getattr(self, "_dafeiyu_mode", False):
            self._set_status("大肥鱼官方声线无需调音，已经生效并自动保存；点「试听这个声音」即可听")
            return
        self._commit_candidate(preview=False, why="已保存当前参数")

    def _apply_dafeiyu(self) -> None:
        if not self.voice.has_breeze_key():
            key, ok = QInputDialog.getText(
                self,
                "连接大肥鱼官方声线",
                "粘贴 BreezeBlue API Key（在 breezeblue.ai → 开发者 → API keys 创建；只需粘贴一次，保存在本机，不会显示在界面或日志）",
                QLineEdit.EchoMode.Password,
            )
            key = (key or "").strip()
            if not ok or not key:
                self._set_status("还没有 BreezeBlue API Key：免费注册后创建一把粘贴进来即可；也可先听 voice_samples 里已克隆好的样音")
                return
            self.voice.set_breeze_key(key)
        self.voice.set_preset("dafeiyu_clever")
        self.voice.configChanged.emit()
        self.refresh()
        self._set_status("已切换大肥鱼 · 机灵少女（官方声线）· 正在试听…")
        self.voice.preview()

    def _reset(self) -> None:
        self._live_timer.stop()
        self._loading = True
        self._set_base_checked("zh-CN-XiaoxiaoNeural")
        self.pitch_slider.setValue(10)
        self.rate_slider.setValue(-3)
        self.volume_slider.setValue(92)
        self._loading = False
        self._update_labels()
        self._highlight_matching_preset()
        self._commit_candidate(preview=False, why="已恢复温柔微甜默认")

    def _on_voice_status(self, text: str) -> None:
        if text.startswith("正在生成"):
            self._set_status("正在合成试听…（网络合成首次约需几秒，请稍等）")
        elif text.startswith("正在本地即时变声"):
            self._set_status("正在生成即时试听…")
        elif text.startswith("鲸鲸正在说话"):
            self._set_status("正在播放试听 · 参数已保存生效")
        elif "失败" in text or "不可用" in text or "没声音" in text or "BreezeBlue" in text or "API Key" in text:
            self._set_status(text)
        if text.startswith("语音："):
            self._set_auto_view(self.voice.enabled)

    # ---------------------------------------------------------------- dragging
    def open_near(self, pet_rect: QRect) -> None:
        self.refresh()
        screen = QApplication.primaryScreen()
        avail = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)
        x = pet_rect.center().x() - self.width() // 2
        y = pet_rect.top() - self.height() + 24
        if y < avail.top() + 8:
            y = max(avail.top() + 8, min(pet_rect.bottom() - self.height() + 24, avail.bottom() - self.height() - 8))
        x = max(avail.left() + 8, min(x, avail.right() - self.width() - 8))
        self.move(x, y)
        self.show()
        self.raise_()
        self.activateWindow()

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and event.position().y() < 110:
            self._stop_drag()
            # 让 Windows 自己完成窗口拖动（原生移动循环），完全不碰 Qt 的鼠标抓取，
            # 从根上避免“移完窗口后子控件全收不到点击”。仅当平台不支持时才走
            # 下面的 Qt 手动拖动回退。
            handle = self.windowHandle()
            if handle is not None:
                try:
                    if handle.startSystemMove():
                        log.info("voice panel native move started")
                        event.accept()
                        return
                except Exception:
                    log.debug("startSystemMove failed", exc_info=True)
            self._drag_offset = event.globalPosition().toPoint() - self.frameGeometry().topLeft()
            log.info("voice panel manual drag start offset=%s", self._drag_offset)
            try:
                self.grabMouse()
            except Exception:
                pass
            event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._drag_offset is not None:
            # 如果松手事件在跨窗口/快速挪动时丢了，物理左键已经抬起就直接解除抓取，
            # 否则 Qt 的隐式抓取会一直留在面板上，导致所有子控件都收不到点击。
            if not (event.buttons() & Qt.MouseButton.LeftButton) or not (QApplication.mouseButtons() & Qt.MouseButton.LeftButton):
                self._stop_drag()
                return
            self.move(event.globalPosition().toPoint() - self._drag_offset)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        self._stop_drag()

    def _stop_drag(self) -> None:
        if getattr(self, "_drag_offset", None) is not None:
            log.info("voice panel drag stop")
        self._drag_offset = None
        try:
            if QWidget.mouseGrabber() is self:
                self.releaseMouse()
        except Exception:
            pass

    def hideEvent(self, event) -> None:  # noqa: N802
        self._stop_drag()
        super().hideEvent(event)

    def enterEvent(self, event) -> None:  # noqa: N802
        if self._drag_offset is not None and not (QApplication.mouseButtons() & Qt.MouseButton.LeftButton):
            self._stop_drag()
        super().enterEvent(event)
