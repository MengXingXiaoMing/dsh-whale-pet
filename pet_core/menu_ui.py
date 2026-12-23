"""鲸鲸的右键主菜单：从单调节目单升级为有头像、分区、图标与开关状态的小卡片。

设计北星：手账式小控制台 —— 深海军蓝头像页眉 + 暖纸白卡片 + 手绘感线性图标。
所有行都是自绘 QWidgetAction（QMenu 背景透明），复用调音台的字体/配色；
不依赖 QGraphicsDropShadowEffect（在透明置顶桌宠环境里开销大且有捕捉怪症）。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from PyQt6.QtCore import QPointF, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QMenu, QPushButton, QVBoxLayout, QWidget, QWidgetAction

INK = "#182440"
INK_SOFT = "#43546D"
MUTED = "#5B6C83"
NAVY = "#14243F"
NAVY_2 = "#24416A"
PAPER_WHITE = "#FCFBF8"
LINE = "#D6DEE9"
MINT = "#1B8368"
MINT_BG = "#DDF3EB"
CORAL = "#D65B4E"
CORAL_BG = "#FDECE8"

ROW_H = 48
MENU_W = 340


def _font(pt: float, bold: bool = False) -> QFont:
    f = QFont("Microsoft YaHei UI")
    f.setPointSizeF(pt)
    f.setBold(bold)
    return f


class _MenuRow(QWidget):
    def __init__(self, *, title: str, subtitle: str, icon: str, bg: str, fg: str,
                 on_click: Callable[[], None], toggle: bool | None = None,
                 badge: str | None = None, danger: bool = False, parent=None):
        super().__init__(parent)
        self.title = title
        self.subtitle = subtitle
        self.icon = icon
        self.bg = bg
        self.fg = fg
        self.on_click = on_click
        self.toggle = toggle  # None | True | False
        self.badge = badge
        self.danger = danger
        self._hover = False
        self.setFixedHeight(ROW_H)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover, True)
        self.setToolTip(subtitle)

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(event.position().toPoint()):
            # Let QMenu close first via callback wrapper in menu builder.
            try:
                self.on_click()
            except Exception:
                pass
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        if self._hover:
            bgc = QColor("#FDECE8") if self.danger else QColor("#EDF3FB")
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(bgc)
            p.drawRoundedRect(QRectF(0, 1, w, h - 2), 11, 11)
        # icon tile
        ix, iy, isz = 10, (h - 32) // 2, 32
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(self.bg))
        p.drawRoundedRect(QRectF(ix, iy, isz, isz), 10, 10)
        self._draw_icon(p, QRectF(ix, iy, isz, isz), QColor(self.fg))
        # texts
        tx = ix + isz + 10
        p.setPen(QColor("#A23D33" if self.danger and self._hover else INK))
        p.setFont(_font(10.0, True))
        p.drawText(QRectF(tx, 6, w - tx - 66, 20), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self.title)
        p.setPen(QColor("#9A4338" if self.danger and self._hover else INK_SOFT))
        p.setFont(_font(8.0))
        # elide if long
        fm = p.fontMetrics()
        sub = fm.elidedText(self.subtitle, Qt.TextElideMode.ElideRight, int(w - tx - 56))
        p.drawText(QRectF(tx, 25, w - tx - 50, 17), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, sub)

        # right-side accessories
        rx = w - 14
        if self.toggle is not None:
            self._draw_switch(p, rx, h)
        elif self.badge:
            self._draw_badge(p, rx, h)
        else:
            # subtle chevron
            pen = QPen(QColor("#9AAAC0" if not self.danger else "#C79088"))
            pen.setWidthF(1.5)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            p.setPen(pen)
            cx, cy = w - 19, h // 2
            p.drawLine(cx, cy - 4, cx + 4, cy)
            p.drawLine(cx + 4, cy, cx, cy + 4)
        p.end()

    def _draw_switch(self, p: QPainter, right: int, h: int) -> None:
        on = bool(self.toggle)
        sw, sh = 36, 20
        x = right - sw - 2
        y = (h - sh) // 2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#1B8368" if on else "#C5CFDB"))
        p.drawRoundedRect(QRectF(x, y, sw, sh), sh / 2, sh / 2)
        p.setBrush(QColor("#FFFFFF"))
        kx = x + sw - sh / 2 - 2 if on else x + sh / 2 + 2
        p.drawEllipse(QPointF(kx, y + sh / 2), 7, 7)
        p.setPen(QColor("#2A7A64" if on else "#7B8AA0"))
        p.setFont(_font(7.0, True))
        p.drawText(QRectF(x - 26, y, 22, sh), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, "开" if on else "关")

    def _draw_badge(self, p: QPainter, right: int, h: int) -> None:
        text = self.badge or ""
        f = _mono(7.2, True)
        fm = p.fontMetrics()
        p.setFont(f)
        tw = p.fontMetrics().horizontalAdvance(text)
        bw = max(30, tw + 16)
        x = right - bw - 2
        y = (h - 20) // 2
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor("#DDF3EB"))
        p.drawRoundedRect(QRectF(x, y, bw, 20), 10, 10)
        p.setPen(QColor("#176E59"))
        p.setFont(f)
        p.drawText(QRectF(x, y, bw, 20), Qt.AlignmentFlag.AlignCenter, text)

    # ------------------------------------------------------------ hand-drawn icons
    def _draw_icon(self, p: QPainter, r: QRectF, c: QColor) -> None:
        pen = QPen(c)
        pen.setWidthF(1.7)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        p.setPen(pen)
        p.setBrush(Qt.BrushStyle.NoBrush)
        cx, cy = r.center().x(), r.center().y()
        k = self.icon
        if k == "chat":
            path = QPainterPath()
            path.addRoundedRect(QRectF(cx - 8.5, cy - 7, 17, 12), 4, 4)
            p.drawPath(path)
            p.drawLine(QPointF(cx - 4, cy + 5), QPointF(cx - 6, cy + 9))
            p.drawLine(QPointF(cx - 6, cy + 9), QPointF(cx - 1, cy + 5.5))
            p.setBrush(c); p.setPen(Qt.PenStyle.NoPen)
            for dx in (-4, 0, 4):
                p.drawEllipse(QPointF(cx + dx, cy - 1), 1.2, 1.2)
        elif k == "memory":
            p.drawRoundedRect(QRectF(cx - 8, cy - 8.5, 16, 17), 2.5, 2.5)
            p.drawLine(QPointF(cx, cy - 7), QPointF(cx, cy + 7))
            p.drawLine(QPointF(cx - 5, cy - 3), QPointF(cx - 2.5, cy - 3))
            p.drawLine(QPointF(cx + 2.5, cy - 3), QPointF(cx + 5, cy - 3))
        elif k == "feed":
            path = QPainterPath()
            path.moveTo(cx - 9, cy)
            path.quadTo(cx, cy + 12, cx + 9, cy)
            p.drawPath(path)
            p.drawLine(QPointF(cx - 6, cy + 6.5), QPointF(cx + 6, cy + 6.5))
            for dx in (-4, 0, 4):
                p.drawLine(QPointF(cx + dx, cy - 4), QPointF(cx + dx + 1.5, cy - 8.5))
        elif k == "dogeye":
            p.drawEllipse(QPointF(cx, cy), 10, 10)
            p.drawEllipse(QPointF(cx, cy), 4.2, 4.2)
            p.setBrush(c); p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(cx + 1.2, cy - 1.2), 1.4, 1.4)
        elif k == "voice":
            path = QPainterPath()
            path.moveTo(cx - 9, cy - 3.5); path.lineTo(cx - 5, cy - 3.5)
            path.lineTo(cx, cy - 7.5); path.lineTo(cx, cy + 7.5); path.lineTo(cx - 5, cy + 3.5); path.lineTo(cx - 9, cy + 3.5); path.closeSubpath()
            p.drawPath(path)
            p.drawArc(QRectF(cx - 1, cy - 5.5, 9, 11), -55 * 16, 110 * 16)
            p.drawArc(QRectF(cx - 1, cy - 8.5, 14, 17), -48 * 16, 96 * 16)
        elif k == "tune":
            for i, x in enumerate((cx - 6, cx, cx + 6)):
                p.drawLine(QPointF(x, cy - 8), QPointF(x, cy + 8))
                p.setBrush(c)
                p.drawEllipse(QPointF(x, cy + (-3 if i == 0 else (3 if i == 1 else -1))), 2.2, 2.2)
                p.setBrush(Qt.BrushStyle.NoBrush)
        elif k == "pin":
            p.drawRoundedRect(QRectF(cx - 8.5, cy - 1.5, 17, 8), 3, 3)
            p.drawLine(QPointF(cx - 2, cy - 1.5), QPointF(cx - 2, cy - 7))
            p.drawLine(QPointF(cx + 2, cy - 1.5), QPointF(cx + 2, cy - 7))
            p.drawLine(QPointF(cx - 5, cy - 7), QPointF(cx + 5, cy - 7))
            p.setBrush(c); p.setPen(Qt.PenStyle.NoPen); p.drawEllipse(QPointF(cx - 4.5, cy + 3.2), 1.2, 1.2); p.drawEllipse(QPointF(cx + 4.5, cy + 3.2), 1.2, 1.2)
        elif k == "film":
            p.drawRoundedRect(QRectF(cx - 9, cy - 7.5, 18, 15), 3, 3)
            path = QPainterPath(); path.moveTo(cx - 2.5, cy - 3.5); path.lineTo(cx + 4, cy); path.lineTo(cx - 2.5, cy + 3.5); path.closeSubpath()
            p.setBrush(c); p.drawPath(path)
        elif k == "folder":
            path = QPainterPath()
            path.moveTo(cx - 9, cy - 5); path.lineTo(cx - 3, cy - 5); path.lineTo(cx - 1, cy - 3); path.lineTo(cx + 9, cy - 3)
            path.lineTo(cx + 9, cy + 7); path.quadTo(cx + 9, cy + 8.5, cx + 7.5, cy + 8.5); path.lineTo(cx - 7.5, cy + 8.5)
            path.quadTo(cx - 9, cy + 8.5, cx - 9, cy + 7); path.closeSubpath()
            p.drawPath(path)
            p.drawLine(QPointF(cx - 9, cy + 1), QPointF(cx + 9, cy + 1))
        elif k == "status":
            path = QPainterPath()
            path.moveTo(cx - 10, cy + 1); path.lineTo(cx - 5, cy + 1); path.lineTo(cx - 2.5, cy - 7); path.lineTo(cx + 1.5, cy + 7.5); path.lineTo(cx + 4.5, cy - 2.5); path.lineTo(cx + 6.5, cy + 1); path.lineTo(cx + 10, cy + 1)
            p.drawPath(path)
        elif k == "quit":
            p.drawArc(QRectF(cx - 8.5, cy - 8.5, 17, 17), 125 * 16, 290 * 16)
            p.drawLine(QPointF(cx, cy - 10), QPointF(cx, cy - 1))
        elif k == "poke":
            # hand / sparkle
            p.drawEllipse(QPointF(cx - 3, cy + 1), 6.5, 7.5)
            p.drawLine(QPointF(cx - 6, cy - 5), QPointF(cx - 8, cy - 9))
            p.drawLine(QPointF(cx - 1, cy - 7), QPointF(cx - 1, cy - 11))
            p.drawLine(QPointF(cx + 4, cy - 5), QPointF(cx + 7, cy - 9))
        elif k == "moon":
            # crescent moon for quiet hours
            full = QPainterPath(); full.addEllipse(QRectF(cx - 8.5, cy - 8.5, 17, 17))
            cut = QPainterPath(); cut.addEllipse(QRectF(cx - 1.5, cy - 11, 15, 15))
            p.setBrush(c); p.setPen(Qt.PenStyle.NoPen)
            p.drawPath(full.subtracted(cut))
        elif k == "hub":
            # 2x2 dashboard tiles for Jingjing's little desk / hub
            for dx, dy, filled in ((-7.5, -7.5, False), (1.0, -7.5, False), (-7.5, 1.0, True), (1.0, 1.0, False)):
                tile = QPainterPath(); tile.addRoundedRect(QRectF(cx + dx, cy + dy, 6.5, 6.5), 1.8, 1.8)
                if filled:
                    p.setBrush(c); p.setPen(Qt.PenStyle.NoPen); p.drawPath(tile); p.setBrush(Qt.BrushStyle.NoBrush); p.setPen(pen)
                else:
                    p.drawPath(tile)
    def sizeHint(self) -> QSize:  # noqa: N802
        return QSize(MENU_W - 16, ROW_H)


def _mono(pt: float, bold: bool = False) -> QFont:
    f = QFont("Cascadia Mono")
    f.setPointSizeF(pt)
    f.setBold(bold)
    return f


class _SectionLabel(QLabel):
    def __init__(self, text: str, parent=None):
        super().__init__(text, parent)
        self.setFont(_font(8.0, True))
        self.setStyleSheet(f"color: {MUTED}; background: transparent; padding: 4px 10px 1px 11px; letter-spacing: 1px;")


class _MenuHeader(QWidget):
    def __init__(self, avatar_path: Path, name: str, status: str, on_poke: Callable[[], None], parent=None):
        super().__init__(parent)
        self.setFixedHeight(92)
        self._avatar_path = avatar_path
        self._pixmap: QPixmap | None = None
        self._name = name
        self._status = status
        self._on_poke = on_poke
        self._hover_poke = False
        self._pixmap = QPixmap(str(avatar_path)) if avatar_path.exists() else None
        self._poke_rect = QRectF(0, 0, 0, 0)
        self.setMouseTracking(True)

    def _poke_btn_rect(self) -> QRectF:
        return QRectF(self.width() - 88, 47, 74, 28)

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        hov = self._poke_btn_rect().contains(event.position())
        if hov != self._hover_poke:
            self._hover_poke = hov
            self.setCursor(Qt.CursorShape.PointingHandCursor if hov else Qt.CursorShape.ArrowCursor)
            self.update()

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover_poke = False
        self.setCursor(Qt.CursorShape.ArrowCursor)
        self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._poke_btn_rect().contains(event.position()):
            self._on_poke()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        w, h = self.width(), self.height()
        path = QPainterPath()
        # Top rounded header, square bottom (extend below the clip so the bottom
        # corners stay square where the menu rows begin).
        path.addRoundedRect(QRectF(0, 0, w, h + 22), 18, 18)
        p.setClipPath(path)
        grad = QLinearGradient(0, 0, w, h)
        grad.setColorAt(0.0, QColor("#102039"))
        grad.setColorAt(0.55, QColor("#1F3D66"))
        grad.setColorAt(1.0, QColor("#2F5A8E"))
        p.fillRect(0, 0, w, h, grad)
        # decorative sonar ripples in the corner
        for i, alpha in enumerate((26, 18, 12)):
            p.setPen(QPen(QColor(160, 205, 255, alpha), 1.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            r = 34 + i * 18
            p.drawEllipse(QPointF(w - 20, -6), r, r)
        # a couple of tiny bubbles
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(157, 205, 255, 65))
        p.drawEllipse(QPointF(w - 112, 20), 3.5, 3.5)
        p.drawEllipse(QPointF(w - 94, 37), 2.0, 2.0)
        p.setBrush(QColor(157, 205, 255, 38))
        p.drawEllipse(QPointF(w - 52, 72), 8, 8)

        # avatar in white ring
        ax, ay, asz = 15, 18, 54
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(255, 255, 255, 38))
        p.drawEllipse(QRectF(ax - 3, ay - 3, asz + 6, asz + 6))
        avatar_path = QPainterPath()
        avatar_path.addEllipse(QRectF(ax, ay, asz, asz))
        p.save()
        p.setClipPath(avatar_path, Qt.ClipOperation.IntersectClip)
        if self._pixmap is not None and not self._pixmap.isNull():
            scaled = self._pixmap.scaled(asz, asz, Qt.AspectRatioMode.KeepAspectRatioByExpanding, Qt.TransformationMode.SmoothTransformation)
            p.drawPixmap(ax, ay, scaled)
        else:
            p.fillRect(QRectF(ax, ay, asz, asz), QColor("#E9C1CE"))
            p.setPen(QColor("#182440"))
            p.setFont(_font(19, True))
            p.drawText(QRectF(ax, ay, asz, asz), Qt.AlignmentFlag.AlignCenter, "鲸")
        p.restore()

        # name
        p.setPen(QColor("#FFFFFF"))
        p.setFont(_font(14.5, True))
        name_w = p.fontMetrics().horizontalAdvance(self._name)
        p.drawText(QRectF(82, 17, 180, 26), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, self._name)
        # online dot pill
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(40, 120, 104, 220))
        p.drawRoundedRect(QRectF(82 + name_w + 8, 21, 54, 20), 10, 10)
        p.setBrush(QColor("#8DF0CB"))
        p.drawEllipse(QPointF(82 + name_w + 20, 31), 2.6, 2.6)
        p.setPen(QColor("#E1FFF4"))
        p.setFont(_font(7.4, True))
        p.drawText(QRectF(82 + name_w + 19, 21, 40, 20), Qt.AlignmentFlag.AlignCenter, "在线")

        # status line
        p.setPen(QColor("#C9DBF4"))
        p.setFont(_font(8.3))
        fm = p.fontMetrics()
        p.drawText(QRectF(83, 44, w - 180, 18), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, fm.elidedText(self._status, Qt.TextElideMode.ElideRight, int(w - 180)))
        # tiny caption
        p.setPen(QColor("#9BB6D9"))
        p.setFont(_font(7.8))
        p.drawText(QRectF(83, 63, 200, 16), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, "你的小鲸鱼管家 · 右键小卡片")

        # poke button
        r = self._poke_btn_rect()
        p.setPen(QPen(QColor("#6D98C9"), 1.0))
        p.setBrush(QColor("#3E6BA0") if self._hover_poke else QColor(255, 255, 255, 26))
        p.drawRoundedRect(r, 14, 14)
        p.setPen(QColor("#EAF4FF"))
        p.setFont(_font(8.2, True))
        p.drawText(r, Qt.AlignmentFlag.AlignCenter, "摸摸头")
        p.end()


def build_pet_menu(
    parent: QMenu | None,
    *,
    avatar_path: Path,
    status_text: str,
    voice_enabled: bool,
    input_pinned: bool,
    always_on_top: bool = True,
    wake_word: bool = True,
    eyes_enabled: bool = True,
    proactive_enabled: bool = True,
    quiet_hours_enabled: bool = True,
    quiet_hours_text: str = "23:00–07:30",
    dsh_voice_enabled: bool = True,
    actions: dict[str, Callable[[], None]],
    menu_factory: Callable[[QMenu | None], QMenu] | None = None,
) -> QMenu:
    """Create the custom whale right-click menu. Caller owns/pops it up."""
    menu = menu_factory(parent) if menu_factory else QMenu(parent)
    menu.setWindowFlags(menu.windowFlags() | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint)
    menu.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
    menu.setStyleSheet("QMenu { background: transparent; border: none; padding: 0px; margin: 0px; }")

    card = QWidget()
    card.setObjectName("whaleMenuCard")
    card.setFixedWidth(MENU_W)
    card.setStyleSheet(f"QWidget#whaleMenuCard {{ background: transparent; }}")
    outer = QVBoxLayout(card)
    outer.setContentsMargins(0, 0, 0, 0)
    outer.setSpacing(0)

    # We paint the card background in a custom wrapper so rounded corners are crisp.
    class _CardBody(QWidget):
        def paintEvent(self, event):  # noqa: N802
            p = QPainter(self)
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            r = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
            path = QPainterPath()
            path.addRoundedRect(r, 20, 20)
            p.setPen(QPen(QColor("#B4C5DA"), 1.2))
            p.setBrush(QColor(PAPER_WHITE))
            p.drawPath(path)
            p.end()

    shell = _CardBody()
    shell.setFixedWidth(MENU_W)
    sh = QVBoxLayout(shell)
    sh.setContentsMargins(1, 1, 1, 7)
    sh.setSpacing(1)

    def _act(name: str):
        def run():
            try:
                menu.close()
            except Exception:
                pass
            cb = actions.get(name)
            if cb is not None:
                try:
                    cb()
                except Exception:
                    pass
        return run

    header = _MenuHeader(avatar_path, "鲸鲸", status_text, _act("poke"))
    sh.addWidget(header)
    rows_box = QVBoxLayout()
    rows_box.setContentsMargins(8, 1, 8, 1)
    rows_box.setSpacing(0)

    rows_box.addWidget(_SectionLabel("常用入口"))
    rows_box.addWidget(_MenuRow(title="打开鲸鲸的小书桌", subtitle="今天 / 模式 / 一起玩 / 日记 / 小屋 / 口袋鲸鲸", icon="hub", bg="#DFF1F0", fg="#1B6B6F", on_click=_act("hub")))
    rows_box.addWidget(_MenuRow(title="和鲸鲸说话…", subtitle="打字，或点输入框旁的麦克风直接说（Alt+M）", icon="chat", bg="#E3EEFC", fg="#295A99", on_click=_act("chat")))
    rows_box.addWidget(_MenuRow(title="翻翻她的小记忆本", subtitle="看看她记住了哪些关于你的事", icon="memory", bg="#EFEAFA", fg="#6548A8", on_click=_act("memory")))
    rows_box.addWidget(_MenuRow(title="投喂一碗大白饭", subtitle="让她自己找件低风险的小事做", icon="feed", bg="#FFF0DE", fg="#9A5718", on_click=_act("feed")))

    rows_box.addWidget(_SectionLabel("她的身体与声音"))
    rows_box.addWidget(_MenuRow(title="她的小身体 · 看看她在看什么", subtitle="实时视野与轻触陪伴 · 她正感受着外面", icon="dogeye", bg="#DFF4EE", fg="#176E59", badge="新", on_click=_act("dog")))
    rows_box.addWidget(_MenuRow(title="自动朗读", subtitle="已开启 · 点一下让她安静" if voice_enabled else "已关闭 · 点一下让她开口", icon="voice", bg="#FDECE8", fg="#B94B40", toggle=voice_enabled, on_click=_act("voice_toggle")))
    rows_box.addWidget(_MenuRow(title="主动交互", subtitle="已开启 · 会主动说话/冒泡提醒（睡前可关）" if proactive_enabled else "已关闭 · 不主动说话/冒泡，你找她照常回应", icon="chat", bg="#EAF6F1", fg="#246B59", toggle=proactive_enabled, on_click=_act("proactive")))
    rows_box.addWidget(_MenuRow(title="夜间自动安静", subtitle=f"已开启 · 每天 {quiet_hours_text} 自动不主动说话/冒泡" if quiet_hours_enabled else f"已关闭 · 点一下让 {quiet_hours_text} 自动安静", icon="moon", bg="#EAF0FA", fg="#3E5D9A", toggle=quiet_hours_enabled, on_click=_act("quiet_hours")))
    rows_box.addWidget(_MenuRow(title="DSH 任务完成语音播报", subtitle="已开启 · 独立于自动朗读；仍遵守主动交互/夜间安静" if dsh_voice_enabled else "已关闭 · DSH 任务完成后只冒泡不朗读", icon="voice", bg="#EAF6F1", fg="#246B59", toggle=dsh_voice_enabled, on_click=_act("dsh_voice")))
    rows_box.addWidget(_MenuRow(title="调整声音 · 可爱调音台", subtitle="换声线、调音调语速、试听", icon="tune", bg="#F2E8F8", fg="#7D4A9E", on_click=_act("tune")))

    rows_box.addWidget(_SectionLabel("桌面小窝"))
    rows_box.addWidget(_MenuRow(title="输入框常驻桌面", subtitle="已开启 · 输入框固定在桌宠下方" if input_pinned else "默认关闭 · 点一下固定在桌宠下方", icon="pin", bg="#E8F0F8", fg="#3D5F87", toggle=input_pinned, on_click=_act("pin")))
    rows_box.addWidget(_MenuRow(title="窗口置顶", subtitle="已开启 · 桌宠和聊天框保持最前" if always_on_top else "已关闭 · 点一下钉在最前面", icon="pin", bg="#E4EEFC", fg="#2F5A94", toggle=always_on_top, on_click=_act("always_on_top")))
    rows_box.addWidget(_MenuRow(title="语音唤醒 · 喊「欧鲸鲸」", subtitle="已开启 · 叫我就会答应，还能接着聊" if wake_word else "已关闭 · 点一下让我竖起耳朵", icon="voice", bg="#E4F6EE", fg="#176E59", toggle=wake_word, on_click=_act("wake_word")))
    rows_box.addWidget(_MenuRow(title="鲸鲸的感官 · 眼睛与耳朵", subtitle="已开启 · 常看常听，记住并关心变化" if eyes_enabled else "已关闭 · 点一下睁开眼睛和耳朵", icon="dogeye", bg="#E8EEFC", fg="#315AA6", toggle=eyes_enabled, on_click=_act("eyes")))
    rows_box.addWidget(_MenuRow(title="更多工具…", subtitle="动画工坊 / 素材库目录 / 查看状态", icon="folder", bg="#EEF2F7", fg="#425B78", on_click=_act("more_tools")))

    sh.addLayout(rows_box)
    # divider + quit
    class _Sep(QWidget):
        def paintEvent(self, event):  # noqa: N802
            p = QPainter(self)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#DCE3EC"))
            p.drawRoundedRect(QRectF(20, 4, self.width() - 40, 1), 0.5, 0.5)
            p.end()

    sep = _Sep()
    sep.setFixedHeight(9)
    sh.addWidget(sep)
    quit_box = QVBoxLayout()
    quit_box.setContentsMargins(8, 0, 8, 0)
    quit_box.setSpacing(0)
    quit_box.addWidget(_MenuRow(title="让鲸鲸去休息", subtitle="完全退出桌宠与后台，不再打扰你", icon="quit", bg="#FDECE8", fg="#B94B40", on_click=_act("quit"), danger=True))
    sh.addLayout(quit_box)

    outer.addWidget(shell)

    act = QWidgetAction(menu)
    act.setDefaultWidget(card)
    menu.addAction(act)
    menu.setFixedWidth(MENU_W)
    return menu
