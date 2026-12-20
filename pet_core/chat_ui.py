"""PyQt6 widgets for 鲸鲸's independent input port and dedicated conversation.

PetDockInput: a slim always-visible input pill that sits beside the pet.
PetChatPanel: the full conversation + prompt transparency + memory book.

Visual direction: 「深海信笺」— a warm ivory paper card pinned to the desktop,
deep navy ink, soft fabric blue for the user's words, coral for the whale's
small presence marks.  Body 10pt, meta 8.5pt, clear one-primary-action hierarchy.
"""
from __future__ import annotations

import html
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

from PyQt6.QtCore import QPoint, QPointF, QRect, QRectF, QSize, Qt, QThread, QTimer, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QIcon, QKeySequence, QPainter, QPainterPath, QPen, QPixmap, QShortcut
from PyQt6.QtWidgets import (
    QApplication,
    QDialog,
    QFrame,
    QGraphicsDropShadowEffect,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QStackedWidget,
    QTextBrowser,
    QToolButton,
    QVBoxLayout,
    QWidget,
)
from pet_core.voice_input import VoiceInputController
from pet_core.voice_wake import VoiceWakeController
from pet_core.reply_ack import is_stop_command, plan_pre_ack
from pet_core.activity_log import source_label


def history_display_items(turn: dict[str, Any]) -> list[dict[str, Any]]:
    """把一条历史回合展开成聊天窗口要显示的消息项（纯函数，方便测试）。

    主动消息（kind=proactive）显示为鲸鲸自己说的一条话，并注明来源与是否已记入回忆；
    普通聊天仍按 用户 → 插话 → 问题卡 → 对方回复 的顺序展开。
    """
    items: list[dict[str, Any]] = []
    if not isinstance(turn, dict):
        return items
    ts = turn.get("createdAt")
    id_str = str(turn.get("id") or "·")
    kind = str(turn.get("kind") or "chat")
    if kind == "proactive":
        text = str(turn.get("replyText") or "").strip()
        if not text:
            return items
        src = str(turn.get("source") or "senses")
        meta = f"她自己主动说的 · {source_label(src)}"
        if turn.get("memoryAdded"):
            meta += " · 已记入回忆"
        items.append({"role": "assistant", "text": text, "meta": meta, "createdAt": ts, "composed": "", "proactive": True})
        return items
    user_text = str(turn.get("userText") or "")
    if user_text:
        items.append({"role": "user", "text": user_text, "meta": "", "createdAt": ts})
    if turn.get("ackText"):
        items.append({"role": "assistant", "text": str(turn.get("ackText") or ""), "meta": "先应你一声", "createdAt": ts})
    for it in turn.get("interjections") or []:
        if isinstance(it, dict) and it.get("text"):
            items.append({"role": "user", "text": str(it.get("text") or ""), "meta": "插话", "createdAt": it.get("createdAt") or ts})
    for q in turn.get("questions") or []:
        if isinstance(q, dict):
            items.append({"role": "question", "question": q, "createdAt": ts})
    if turn.get("error"):
        items.append({"role": "error", "text": "这一轮当时没有顺利完成，稍后再对鲸鲸说一次吧。", "meta": "", "createdAt": ts})
    elif turn.get("replyText"):
        items.append({
            "role": "assistant",
            "text": str(turn.get("replyText") or ""),
            "meta": f"第 {id_str} 次对话 · 记住了 {int(turn.get('memoryCount') or 0)} 件事",
            "createdAt": ts,
            "composed": str(turn.get("composedPrompt") or ""),
        })
    return items


def history_signature(turns: list[dict[str, Any]]) -> tuple:
    """用于轮询对比的完整指纹：每一回合的展示内容都算进去，不只盯最后一条。

    旧版只看最后一回合的 id/长度，导致历史里较早回合被更新、问题被回答、
    主动消息补记等情况轮询发现不了；现在逐回合包含展示需要的文本/问答状态。
    """
    rows: list[tuple] = []
    for t in turns or []:
        if not isinstance(t, dict):
            continue
        questions = []
        for q in t.get("questions") or []:
            if isinstance(q, dict):
                questions.append((
                    str(q.get("id") or ""), str(q.get("question") or ""),
                    tuple(str(x) for x in (q.get("options") or [])),
                    bool(q.get("allowFreeText", True)), str(q.get("status") or ""), str(q.get("answer") or ""),
                ))
        interjections = tuple(
            (str(it.get("text") or ""), it.get("createdAt"))
            for it in (t.get("interjections") or []) if isinstance(it, dict)
        )
        rows.append((
            t.get("id"), t.get("createdAt"), t.get("kind") or "chat",
            str(t.get("userText") or ""), str(t.get("ackText") or ""), str(t.get("replyText") or ""),
            str(t.get("error") or ""), str(t.get("composedPrompt") or ""),
            interjections, tuple(questions), int(t.get("memoryCount") or 0),
            bool(t.get("memoryAdded")), str(t.get("source") or ""),
        ))
    return tuple(rows) if rows else (0,)

COLORS = {
    "ink": "#182440",
    "ink_soft": "#3E4D63",
    "muted": "#58667F",
    "navy": "#1B2B4B",
    "navy_2": "#2B456F",
    "paper": "#F8F5EE",
    "paper_2": "#F1ECE1",
    "bubble_user": "#DEE9F8",
    "bubble_bot": "#FFFFFF",
    "line": "#C9D3E3",
    "line_soft": "#E1E6EF",
    "blue": "#2F4C7C",
    "blue_hover": "#3D6196",
    "blue_disabled": "#A8B6CC",
    "coral": "#F2B4C3",
    "coral_deep": "#C8647E",
    "good": "#3E7C63",
    "warn_bg": "#FBEFE4",
    "warn_line": "#E8C9AE",
    # 深海信笺 · 语义分类色（背景 / 前景 / 左边条）
    "cat_done": "#2F8A6D", "cat_done_bg": "#E7F6EF",
    "cat_warn": "#B4631E", "cat_warn_bg": "#FFF1E1",
    "cat_info": "#2E6FAF", "cat_info_bg": "#E8F2FD",
    "cat_tip": "#6B55B6", "cat_tip_bg": "#F0ECFF",
    "cat_err": "#B4434D", "cat_err_bg": "#FDEBEC",
    "code_bg": "#EDF2F8", "code_ink": "#284565",
}


def _font(pt: float, bold: bool = False) -> QFont:
    f = QFont("Microsoft YaHei UI")
    f.setPointSizeF(float(pt))
    f.setBold(bool(bold))
    return f


def _read_dialogue_cfg(base_dir: Path) -> dict[str, Any]:
    try:
        cfg = json.loads((base_dir / "runtime" / "config.json").read_text(encoding="utf-8-sig"))
        sec = cfg.get("dialogue") if isinstance(cfg, dict) else None
        return sec if isinstance(sec, dict) else {}
    except Exception:
        return {}


class ChatBridge:
    """Tiny stdlib client for the loopback dialogue port."""

    def __init__(self, base_dir: Path, config: dict[str, Any]):
        self.base_dir = Path(base_dir)
        self.config = config or {}
        sec = {}
        if isinstance(self.config.get("dialogue"), dict):
            sec = dict(self.config["dialogue"])
        else:
            sec = _read_dialogue_cfg(self.base_dir)
        self.host = str(sec.get("host") or "127.0.0.1")
        self.port = int(sec.get("port") or 8793)
        # 0 = 不设对话时长上限（默认）：长任务可以一直跑，直到完成或用户喊停。
        self.timeout = float(sec.get("timeoutSec") or 0)
        self.base_url = f"http://{self.host}:{self.port}"
        self._starting = False

    def get(self, path: str, timeout: float = 2.0) -> dict[str, Any]:
        try:
            with urllib.request.urlopen(self.base_url + path, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return data if isinstance(data, dict) else {"ok": False, "error": "bad_response"}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"network: {exc}"}

    def post(self, path: str, payload: dict[str, Any], timeout: float | None = None) -> dict[str, Any]:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        req = urllib.request.Request(
            self.base_url + path,
            data=body,
            headers={"Content-Type": "application/json; charset=utf-8"},
            method="POST",
        )
        effective = timeout
        if effective is None:
            effective = None if self.timeout <= 0 else self.timeout + 25
        elif effective <= 0:
            effective = None
        try:
            kwargs = {} if effective is None else {"timeout": effective}
            with urllib.request.urlopen(req, **kwargs) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                return data if isinstance(data, dict) else {"ok": False, "error": "bad_response"}
        except urllib.error.HTTPError as exc:
            try:
                data = json.loads(exc.read().decode("utf-8"))
                if isinstance(data, dict):
                    return data
            except Exception:
                pass
            return {"ok": False, "error": f"http_{exc.code}"}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"network: {exc}"}

    def health(self) -> bool:
        return bool(self.get("/api/health", timeout=0.45).get("ok"))

    def ensure_server(self) -> bool:
        if self.health():
            return True
        if self._starting:
            return False
        self._starting = True
        try:
            script = self.base_dir / "tools" / "pet_chat_server.py"
            if not script.exists():
                return False
            kwargs: dict[str, Any] = {}
            if os.name == "nt":
                kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
            subprocess.Popen(
                [sys.executable, str(script), "--host", self.host, "--port", str(self.port)],
                cwd=str(self.base_dir),
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                **kwargs,
            )
            deadline = time.time() + 4.0
            while time.time() < deadline:
                if self.health():
                    return True
                time.sleep(0.15)
            return False
        except Exception:
            return False
        finally:
            self._starting = False


class ApiWorker(QThread):
    done = pyqtSignal(dict)

    def __init__(self, fn, parent=None):
        super().__init__(parent)
        self._fn = fn

    def run(self) -> None:  # noqa: D401
        try:
            result = self._fn()
            if not isinstance(result, dict):
                result = {"ok": False, "error": "bad_result"}
        except Exception as exc:  # noqa: BLE001
            result = {"ok": False, "error": str(exc)}
        self.done.emit(result)


def soft_break_text(text: str) -> str:
    """为长 ASCII 串（路径、URL、实体 id）插入不可见换行机会。

    QLabel 的 wordWrap 只在词边界换行：一个超过气泡宽度的长 token 会直接溢出
    并被裁掉（聊天记录里表现为“文字被遮住/少了半截”）。这里仅在显示层插入
    U+200B 零宽空格，原始消息内容与历史不变；中文本来就可以逐字换行。
    """
    def _break_token(m: re.Match[str]) -> str:
        token = m.group(0)
        out: list[str] = []
        since = 0
        last = len(token) - 1
        for i, ch in enumerate(token):
            out.append(ch)
            since += 1
            if i == last:
                break
            if ch in "/\\._:?&=#%-+@":
                out.append("\u200b")
                since = 0
            elif since >= 10:
                out.append("\u200b")
                since = 0
        return "".join(out)
    return re.sub(r"[A-Za-z0-9_./:\\?&=%+@#~-]{13,}", _break_token, str(text or ""))


class WrapLabel(QLabel):
    """带正确 heightForWidth 的换行标签：长文本不再撑大聊天卡片最小宽度。"""

    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self.setWordWrap(True)
        sp = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        sp.setHeightForWidth(True)
        self.setSizePolicy(sp)
        self.setMinimumWidth(0)

    def minimumSizeHint(self) -> QSize:  # noqa: N802
        # 高度由 heightForWidth(实际宽度) 决定；若把 QLabel 在极窄宽度下的最小
        # 高度返回给布局，会把整个滚动容器的最小高度虚增，底部出现大段空白。
        return QSize(0, 0)


class MicButton(QPushButton):
    """手绘小麦克风按钮：待机蓝 / 聆听珊瑚红（显示停止方块）/ 处理中琥珀色。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._voice_state = "idle"
        self._hover = False
        self.setFixedSize(38, 38)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFlat(True)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setAccessibleName("语音输入")
        self._apply_tip()

    def _apply_tip(self) -> None:
        tips = {
            "idle": "点一下和我说话（Alt+M）\n也可以直接喊「欧鲸鲸」唤醒我，像朋友一样接着聊～",
            "preparing": "正在准备耳朵…再点一下取消",
            "listening": "我在听呢～说完会自动停下\n再点一下可以提前结束并发送",
            "processing": "正在识别你刚才的话…点一下取消",
        }
        self.setToolTip(tips.get(self._voice_state, "语音输入"))

    def set_voice_state(self, state: str) -> None:
        self._voice_state = state or "idle"
        self._apply_tip()
        self.update()

    def enterEvent(self, event) -> None:  # noqa: N802
        self._hover = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self._hover = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        r = QRectF(1, 1, self.width() - 2, self.height() - 2)
        st = self._voice_state
        if st == "listening":
            bg = QColor("#E4695B") if not self.isDown() else QColor("#CF574A")
            ring = QColor(228, 105, 91, 70)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(ring)
            p.drawEllipse(r.adjusted(-1.5, -1.5, 1.5, 1.5))
            fg = QColor("#FFFFFF")
        elif st in ("preparing", "processing"):
            bg = QColor("#E6A84E") if not self.isDown() else QColor("#D2953E")
            fg = QColor("#FFFFFF")
        else:
            bg = QColor("#D5E8FB") if self._hover else QColor("#E8F2FD")
            fg = QColor("#2E6FAF")
        p.setPen(QPen(QColor("#C4D6EC"), 1) if st == "idle" else Qt.PenStyle.NoPen)
        p.setBrush(bg)
        p.drawRoundedRect(r, 19, 19)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        p.setPen(Qt.PenStyle.NoPen)
        if st == "listening":
            # 停止方块：再点一下提前结束并转写
            p.setBrush(fg)
            p.drawRoundedRect(QRectF(cx - 4.5, cy - 4.5, 9, 9), 2.2, 2.2)
        elif st == "processing":
            # 三个跳动小点
            p.setBrush(fg)
            for dx, dy in ((-6, 0), (0, -3), (6, 0)):
                p.drawEllipse(QRectF(cx + dx - 1.6, cy + dy - 1.6, 3.2, 3.2))
        else:
            p.setBrush(fg)
            p.drawRoundedRect(QRectF(cx - 4.2, cy - 10.0, 8.4, 12.6), 4.2, 4.2)
            pen = QPen(fg, 1.9)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawArc(QRectF(cx - 8.0, cy - 4.6, 16.0, 12.2), 200 * 16, 140 * 16)
            p.drawLine(QPointF(cx, cy + 7.4), QPointF(cx, cy + 10.6))
            p.drawLine(QPointF(cx - 4.6, cy + 10.6), QPointF(cx + 4.6, cy + 10.6))
        p.end()


class PetDockInput(QWidget):
    """Always-visible input pill beside the pet (the actual input port)."""

    submitted = pyqtSignal(str)
    openRequested = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("对鲸鲸说…")
        self.setFixedSize(312, 48)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, False)
        lay = QHBoxLayout(self)
        lay.setContentsMargins(10, 7, 8, 7)
        lay.setSpacing(6)

        self.badge = QLabel("鲸")
        self.badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.badge.setFixedSize(28, 28)
        self.badge.setFont(_font(10.5, True))
        self.badge.setStyleSheet(
            f"background: {COLORS['coral']}; color: {COLORS['ink']}; border-radius: 14px;"
        )
        lay.addWidget(self.badge)

        self.input = QLineEdit()
        self.input.setPlaceholderText("对鲸鲸说点什么…")
        self.input.setFrame(False)
        self.input.setFont(_font(10))
        self.input.setStyleSheet(
            f"QLineEdit {{ background: transparent; color: #F4F8FF; border: none; "
            f"selection-background-color: #536FA8; selection-color: #FFFFFF; }}"
            f"QLineEdit {{ placeholder-text-color: #A9BADA; }}"
        )
        self.input.returnPressed.connect(self._submit)
        lay.addWidget(self.input, 1)

        self.open_btn = QToolButton()
        self.open_btn.setText("记录")
        self.open_btn.setToolTip("打开和鲸鲸的对话记录")
        self.open_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.open_btn.setFixedHeight(28)
        self.open_btn.setFont(_font(8.5))
        self.open_btn.setStyleSheet(
            "QToolButton { color: #C3D2EC; background: transparent; border: none; padding: 3px 4px; border-radius: 8px; }"
            "QToolButton:hover { background: #2C4470; color: #FFFFFF; }"
        )
        self.open_btn.clicked.connect(self.openRequested.emit)
        lay.addWidget(self.open_btn)

        self.send_btn = QToolButton()
        self.send_btn.setText("↑")
        self.send_btn.setToolTip("发送（Enter）")
        self.send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_btn.setFixedSize(30, 30)
        self.send_btn.setFont(_font(11, True))
        self.send_btn.setStyleSheet(
            f"QToolButton {{ background: {COLORS['coral']}; color: {COLORS['ink']}; border: none; "
            "border-radius: 15px; padding-bottom: 2px; }"
            "QToolButton:hover { background: #FFD0DB; }"
            "QToolButton:pressed { background: #E39BAE; }"
        )
        self.send_btn.clicked.connect(self._submit)
        lay.addWidget(self.send_btn)

    def _submit(self) -> None:
        text = self.input.text().strip()
        if not text:
            self.input.setFocus()
            return
        self.input.clear()
        self.submitted.emit(text)

    def anchor_to(self, pet_rect: QRect) -> None:
        """Always sit centered directly under the pet's feet."""
        screen = QApplication.primaryScreen()
        avail = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)
        w, h = self.width(), self.height()
        x = pet_rect.center().x() - w // 2
        y = pet_rect.bottom() - 2
        x = max(avail.left() + 8, min(x, avail.right() - w - 8))
        y = max(avail.top() + 8, min(y, avail.bottom() - h - 8))
        self.move(x, y)

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        try:
            p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            # soft shadow + deep-sea glass pill
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(11, 25, 47, 42))
            p.drawRoundedRect(2, 4, self.width() - 4, self.height() - 5, 23, 23)
            p.setBrush(QColor(27, 43, 75, 247))
            p.setPen(QPen(QColor(84, 113, 164, 210), 1.1))
            p.drawRoundedRect(1, 1, self.width() - 2, self.height() - 3, 22, 22)
            # small inner highlight line
            p.setPen(QPen(QColor(255, 255, 255, 24), 1))
            p.drawLine(QPoint(26, 4), QPoint(self.width() - 26, 4))
        finally:
            p.end()


class PetChatPanel(QWidget):
    """Frameless paper card: history, prompt transparency, memory book, input."""

    userSent = pyqtSignal(str)
    replyReady = pyqtSignal(dict)
    busyChanged = pyqtSignal(bool)
    panelClosed = pyqtSignal()
    speakRequested = pyqtSignal(str)
    ackReady = pyqtSignal(str)
    answerChosen = pyqtSignal(str)
    stopRequested = pyqtSignal()
    voiceInputStarted = pyqtSignal()
    questionAsked = pyqtSignal(dict)
    questionClosed = pyqtSignal(str)
    interjectionQueued = pyqtSignal(str)
    progressSaid = pyqtSignal(str)
    voiceSettingsRequested = pyqtSignal()
    dogVisionRequested = pyqtSignal()
    voiceWake = pyqtSignal(str)
    voiceWakeCommand = pyqtSignal(str)
    voiceWakeCancelled = pyqtSignal(str)
    voiceWakeNotice = pyqtSignal(str)
    voiceWakeState = pyqtSignal(str, str)

    def __init__(self, base_dir: Path, config: dict[str, Any], bridge: ChatBridge | None = None, parent=None):
        super().__init__(parent)
        self.base_dir = Path(base_dir)
        self.config = config or {}
        self.bridge = bridge or ChatBridge(self.base_dir, self.config)
        self._workers: list[ApiWorker] = []
        self._busy = False
        self._ready = False
        self._loaded = False
        self._turns = 0
        self._memory_count = 0
        self._session_id = ""
        self._typing_row: QWidget | None = None
        self._typing_label: QLabel | None = None
        self._typing_dots = 0
        self._typing_timer = QTimer(self)
        self._typing_timer.setInterval(420)
        self._typing_timer.timeout.connect(self._animate_typing)
        self._pending_user_text = ""
        self._scroll_pending = False
        self._welcome_card: QWidget | None = None
        self._message_epoch = 0
        self._history_sig: tuple = ()
        self._history_inflight = False
        self._history_loading = False
        self._history_turns: list[dict[str, Any]] = []
        self._local_turn_marker: dict[str, Any] | None = None
        # 聊天窗口开着时定时看看历史里有没有她新主动说的话（避免弹窗开着时永远看不到）。
        self._history_timer = QTimer(self)
        self._history_timer.setInterval(3500)
        self._history_timer.timeout.connect(lambda: self._load_history(force=False, poll=True))
        self._ensuring = False
        self._pending_ack: str = ""
        self._ack_seq: int = 0
        self._stop_inflight: bool = False
        self._activity_info: dict[str, Any] = {}
        self._activity_started_at: float = 0.0
        self._pending_question: dict | None = None
        self._answer_sending = False
        self._poll_inflight = False
        self._answered_question_ids: set[str] = set()
        self._question_cards: dict[str, dict] = {}
        self._say_cursor = 0
        self._turn_started_at = 0.0
        self._footer_default = "后台常驻 · 喊「欧鲸鲸」语音唤醒 · 工作时全权限（可读写文件/运行工具）"

        self.setWindowTitle("和鲸鲸说话")
        # 376 宽时页眉按钮组 + 气泡的最小宽度超过窗口，Qt 会把卡片撑出窗口右边界
        # 并被裁切；加宽到 440 并配合 WrapLabel/soft_break_text，长文本完整显示。
        self.setFixedSize(440, 600)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 18)
        outer.setSpacing(0)
        self.card = QFrame()
        self.card.setObjectName("chatCard")
        self.card.setStyleSheet(
            f"QFrame#chatCard {{ background: {COLORS['paper']}; border: 1px solid {COLORS['line']}; "
            "border-radius: 18px; }"
        )
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(30)
        shadow.setOffset(0, 9)
        shadow.setColor(QColor(10, 27, 51, 105))
        self.card.setGraphicsEffect(shadow)
        outer.addWidget(self.card)

        root = QVBoxLayout(self.card)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        # ------------------------------------------------------------ header
        header = QFrame()
        header.setObjectName("chatHeader")
        header.setFixedHeight(86)
        header.setStyleSheet(
            f"QFrame#chatHeader {{ background: {COLORS['navy']}; border: none; "
            "border-top-left-radius: 17px; border-top-right-radius: 17px; }"
        )
        hl = QVBoxLayout(header)
        hl.setContentsMargins(16, 12, 10, 9)
        hl.setSpacing(4)
        top = QHBoxLayout()
        top.setSpacing(6)
        self.header_avatar = QLabel()
        self.header_avatar.setFixedSize(44, 44)
        self.header_avatar.setStyleSheet("background: transparent; border: none;")
        avatar_pm = self._pixmap("whale_chat_icon_96.png")
        if avatar_pm is not None:
            self.header_avatar.setPixmap(avatar_pm.scaled(44, 44, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
        else:
            self.header_avatar.setText("鲸")
            self.header_avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self.header_avatar.setStyleSheet("background: #E9C1CE; color: #182440; border-radius: 22px;")
        top.addWidget(self.header_avatar)
        title = QLabel("鲸鲸")
        title.setFont(_font(14, True))
        title.setStyleSheet("color: #FFFFFF; background: transparent;")
        top.addWidget(title)
        pill = QLabel("深海信笺")
        pill.setFont(_font(8))
        pill.setStyleSheet(
            "color: #DDE8FF; background: #304974; border-radius: 8px; padding: 2px 8px;"
        )
        top.addWidget(pill)
        self.voice_btn = QToolButton()
        self.voice_btn.setText("声音")
        self.voice_btn.setToolTip("打开声音调音台：开关自动朗读、调整可爱音色")
        self.voice_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.voice_btn.setFont(_font(8.5, True))
        self.voice_btn.setFixedHeight(25)
        self.voice_btn.setStyleSheet(
            "QToolButton { color: #FFE8E1; background: #3B5E92; border: none; padding: 2px 8px; border-radius: 8px; }"
            "QToolButton:hover { background: #4C73AC; color: #FFFFFF; }"
        )
        self.voice_btn.clicked.connect(self.voiceSettingsRequested.emit)
        top.addWidget(self.voice_btn)
        self.dog_btn = QToolButton()
        self.dog_btn.setText("身体")
        self.dog_btn.setToolTip("看看她的小身体：鲸鲸此刻看到的画面，还能轻触陪她感受外面")
        self.dog_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.dog_btn.setFont(_font(8.5, True))
        self.dog_btn.setFixedHeight(25)
        self.dog_btn.setStyleSheet(
            "QToolButton { color: #D9FFF3; background: #27665E; border: none; padding: 2px 8px; border-radius: 8px; }"
            "QToolButton:hover { background: #357E73; color: #FFFFFF; }"
        )
        self.dog_btn.clicked.connect(self.dogVisionRequested.emit)
        top.addWidget(self.dog_btn)
        top.addStretch(1)
        self.memory_btn = QToolButton()
        self.memory_btn.setText("记忆")
        self.memory_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.memory_btn.setFont(_font(9))
        self.memory_btn.setFixedHeight(26)
        self.memory_btn.setStyleSheet(
            "QToolButton { color: #D7E3F8; background: transparent; border: none; padding: 3px 8px; border-radius: 8px; }"
            "QToolButton:hover { background: #2E4570; color: #FFFFFF; }"
        )
        self.memory_btn.clicked.connect(self._toggle_memory)
        top.addWidget(self.memory_btn)
        close_btn = QToolButton()
        close_btn.setText("×")
        close_btn.setToolTip("收起对话（Esc）")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setFont(_font(13))
        close_btn.setFixedSize(26, 26)
        close_btn.setStyleSheet(
            "QToolButton { color: #C7D5EC; background: transparent; border: none; border-radius: 8px; }"
            "QToolButton:hover { background: #2E4570; color: #FFFFFF; }"
        )
        close_btn.clicked.connect(self.hide_panel)
        top.addWidget(close_btn)
        hl.addLayout(top)
        self.subtitle = QLabel("独立后台 · 自动思考 · 正在准备…")
        self.subtitle.setFont(_font(8.5))
        self.subtitle.setStyleSheet("color: #B8C8E4; background: transparent;")
        hl.addWidget(self.subtitle)
        root.addWidget(header)

        # 顶部任务活动条：任务进行中显示“当前在执行什么 + 原始任务 + 已运行时间”。
        self.activity_bar = QFrame()
        self.activity_bar.setObjectName("activityBar")
        self.activity_bar.setStyleSheet(
            "QFrame#activityBar { background: #EEF5FF; border: none; border-top: 1px solid #D5E3F5; "
            "border-bottom: 1px solid #D5E3F5; border-left: 3px solid #4F7BC3; }"
        )
        al = QVBoxLayout(self.activity_bar)
        al.setContentsMargins(11, 6, 11, 7)
        al.setSpacing(2)
        arow = QHBoxLayout()
        arow.setContentsMargins(0, 0, 0, 0)
        arow.setSpacing(6)
        self.activity_dot = QLabel("●")
        self.activity_dot.setFont(_font(7.5))
        self.activity_dot.setStyleSheet("color: #3E72C4; background: transparent;")
        arow.addWidget(self.activity_dot)
        self.activity_title = QLabel("正在处理任务…")
        self.activity_title.setFont(_font(9, True))
        self.activity_title.setStyleSheet("color: #1E3559; background: transparent;")
        arow.addWidget(self.activity_title, 1)
        self.activity_elapsed = QLabel("已运行 00:00")
        self.activity_elapsed.setFont(_font(8.2))
        self.activity_elapsed.setStyleSheet("color: #5C7194; background: transparent;")
        arow.addWidget(self.activity_elapsed)
        al.addLayout(arow)
        self.activity_task = QLabel("")
        self.activity_task.setFont(_font(8.4, True))
        self.activity_task.setStyleSheet("color: #314A70; background: transparent;")
        self.activity_task.setMinimumWidth(0)
        al.addWidget(self.activity_task)
        self.activity_detail = QLabel("")
        self.activity_detail.setFont(_font(8.2))
        self.activity_detail.setStyleSheet("color: #53647F; background: transparent;")
        self.activity_detail.setMinimumWidth(0)
        al.addWidget(self.activity_detail)
        self.activity_bar.setToolTip("任务进行中会实时显示正在执行的步骤")
        self.activity_bar.hide()
        root.addWidget(self.activity_bar)

        # -------------------------------------------------------------- body
        self.stack = QStackedWidget()
        self.stack.setStyleSheet("QStackedWidget { background: transparent; border: none; }")
        root.addWidget(self.stack, 1)

        # chat page
        chat_page = QWidget()
        chat_page.setStyleSheet("background: transparent;")
        cp = QVBoxLayout(chat_page)
        cp.setContentsMargins(0, 0, 0, 0)
        cp.setSpacing(0)
        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.scroll.setStyleSheet(
            "QScrollArea { background: transparent; border: none; }"
            "QScrollArea > QWidget > QWidget { background: transparent; }"
            "QScrollBar:vertical { background: transparent; width: 7px; margin: 4px 1px; }"
            "QScrollBar::handle:vertical { background: #C3CEDD; border-radius: 3px; min-height: 26px; }"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }"
        )
        self.messages_container = QWidget()
        self.messages_container.setStyleSheet("background: transparent;")
        self.messages_layout = QVBoxLayout(self.messages_container)
        self.messages_layout.setContentsMargins(13, 13, 13, 8)
        self.messages_layout.setSpacing(11)
        self.messages_layout.addStretch(1)
        self.scroll.setWidget(self.messages_container)
        cp.addWidget(self.scroll, 1)
        self.stack.addWidget(chat_page)

        # memory page
        mem_page = QWidget()
        mem_page.setStyleSheet("background: transparent;")
        mp = QVBoxLayout(mem_page)
        mp.setContentsMargins(14, 12, 14, 8)
        mp.setSpacing(7)
        mt = QLabel("鲸鲸记得的事")
        mt.setFont(_font(11, True))
        mt.setStyleSheet(f"color: {COLORS['ink']}; background: transparent;")
        mp.addWidget(mt)
        self.memory_hint = QLabel("这是她自己的记忆本，和主 DSH 工作区的记忆分开。")
        self.memory_hint.setFont(_font(8.5))
        self.memory_hint.setWordWrap(True)
        self.memory_hint.setStyleSheet(f"color: {COLORS['muted']}; background: transparent;")
        mp.addWidget(self.memory_hint)
        self.memory_scroll = QScrollArea()
        self.memory_scroll.setWidgetResizable(True)
        self.memory_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.memory_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.memory_scroll.setStyleSheet(self.scroll.styleSheet())
        self.memory_container = QWidget()
        self.memory_container.setStyleSheet("background: transparent;")
        self.memory_layout = QVBoxLayout(self.memory_container)
        self.memory_layout.setContentsMargins(0, 4, 2, 4)
        self.memory_layout.setSpacing(8)
        self.memory_layout.addStretch(1)
        self.memory_scroll.setWidget(self.memory_container)
        mp.addWidget(self.memory_scroll, 1)
        self.stack.addWidget(mem_page)

        # ------------------------------------------------------------ composer
        composer = QFrame()
        composer.setStyleSheet(
            f"QFrame {{ background: transparent; border: none; }}"
        )
        cl = QVBoxLayout(composer)
        cl.setContentsMargins(12, 4, 12, 11)
        cl.setSpacing(7)
        row = QHBoxLayout()
        row.setSpacing(7)
        self.input = QLineEdit()
        self.input.setPlaceholderText("想对鲸鲸说什么…")
        self.input.setFont(_font(10))
        self.input.setMinimumHeight(36)
        self.input.setMaximumHeight(36)
        self.input.setStyleSheet(
            f"QLineEdit {{ background: #FFFFFF; color: {COLORS['ink']}; border: 1.5px solid {COLORS['line']}; "
            "border-radius: 18px; padding: 0px 13px; }"
            f"QLineEdit:focus {{ border: 1.5px solid #6F8CBF; }}"
            f"QLineEdit:disabled {{ background: {COLORS['paper_2']}; color: {COLORS['muted']}; }}"
        )
        self.input.returnPressed.connect(self._submit_from_input)
        row.addWidget(self.input, 1)
        self.mic_btn = MicButton()
        self.mic_btn.clicked.connect(self._toggle_voice_input)
        row.addWidget(self.mic_btn)
        self.send_btn = QPushButton(" 发送")
        send_icon = self._pixmap("send_icon.png")
        if send_icon is not None:
            self.send_btn.setIcon(QIcon(send_icon))
            from PyQt6.QtCore import QSize
            self.send_btn.setIconSize(QSize(22, 22))
        self.send_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.send_btn.setFixedSize(62, 36)
        self.send_btn.setFont(_font(9.5, True))
        self.send_btn.setStyleSheet(
            f"QPushButton {{ background: {COLORS['blue']}; color: #FFFFFF; border: none; border-radius: 18px; }}"
            f"QPushButton:hover {{ background: {COLORS['blue_hover']}; }}"
            f"QPushButton:pressed {{ background: #263F68; }}"
            f"QPushButton:disabled {{ background: {COLORS['blue_disabled']}; color: #F4F7FB; }}"
        )
        self.send_btn.clicked.connect(self._submit_from_input)
        row.addWidget(self.send_btn)
        self.stop_btn = QPushButton("■ 停下")
        self.stop_btn.setToolTip("立刻停止当前任务，保留对话")
        self.stop_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.stop_btn.setFixedSize(58, 36)
        self.stop_btn.setFont(_font(9.2, True))
        self.stop_btn.setStyleSheet(
            "QPushButton { background: #FFF1EE; color: #B4473A; border: 1.5px solid #E6B0A7; border-radius: 18px; }"
            "QPushButton:hover { background: #FFE3DE; border-color: #D98E82; }"
            "QPushButton:pressed { background: #FAD7D0; }"
            "QPushButton:disabled { background: #F7EAE7; color: #C8A39D; border-color: #EBD3CE; }"
        )
        self.stop_btn.clicked.connect(self._request_stop_task)
        self.stop_btn.hide()
        row.addWidget(self.stop_btn)
        cl.addLayout(row)
        self.footer_hint = QLabel(self._footer_default)
        self.footer_hint.setFont(_font(8))
        self.footer_hint.setWordWrap(True)
        self.footer_hint.setStyleSheet(f"color: {COLORS['muted']}; background: transparent; padding-left: 4px;")
        cl.addWidget(self.footer_hint)
        root.addWidget(composer)

        self._show_welcome()
        self._refresh_controls()
        self.voice_input = VoiceInputController(self.base_dir, self, config=self.config)
        self.voice_input.stateChanged.connect(self._on_voice_state)
        self.voice_input.notice.connect(self._on_voice_notice)
        self.voice_input.transcriptReady.connect(self._on_voice_transcript)
        self.mic_btn.setToolTip("点一下和我说话（Alt+M）\n也可以直接喊「欧鲸鲸」唤醒我～")
        # 常驻唤醒：叫「欧鲸鲸」就答应，并进入自然多轮语音对话（与手动麦克风共用本地模型）。
        try:
            self.wake_word = VoiceWakeController(self.base_dir, self.voice_input.engine, self.config, self)
            self.wake_word.wakeDetected.connect(self._on_wake_detected)
            self.wake_word.commandHeard.connect(self._on_wake_command)
            self.wake_word.cancelled.connect(self._on_wake_cancelled)
            self.wake_word.stateChanged.connect(self._on_wake_state)
            self.wake_word.notice.connect(self._on_wake_notice)
        except Exception:
            log.exception("voice wake init failed")
            self.wake_word = None
        QTimer.singleShot(2600, self._start_voice_wake)
        self._voice_footer_timer = QTimer(self)
        self._voice_footer_timer.setSingleShot(True)
        self._voice_footer_timer.timeout.connect(self._reset_footer)
        self._mic_shortcut = QShortcut(QKeySequence("Alt+M"), self)
        self._mic_shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self._mic_shortcut.activated.connect(self._toggle_voice_input)
        self._interaction_timer = QTimer(self)
        self._interaction_timer.setInterval(450)
        self._interaction_timer.timeout.connect(self._poll_interaction)
        QTimer.singleShot(1800, self.voice_input.prewarm)

    # ----------------------------------------------------------------- utils
    def _later(self, fn, ms: int = 0) -> None:
        QTimer.singleShot(ms, fn)

    def _pixmap(self, name: str) -> QPixmap | None:
        path = self.base_dir / "assets" / "ui" / name
        if not path.exists():
            return None
        pm = QPixmap(str(path))
        return pm if not pm.isNull() else None

    def _spawn(self, fn, callback) -> None:
        worker = ApiWorker(fn, self)
        self._workers.append(worker)

        def _done(result: dict) -> None:
            try:
                callback(result)
            finally:
                try:
                    self._workers.remove(worker)
                except ValueError:
                    pass
                worker.deleteLater()

        worker.done.connect(_done)
        worker.start()

    def _scroll_bottom(self) -> None:
        QTimer.singleShot(25, self._do_scroll_bottom)

    def _do_scroll_bottom(self) -> None:
        # 换行标签的高度会在下一轮事件循环才最终稳定（尤其长回复/高 DPI）；
        # 多补几次滚动，确保最新一条消息的末尾不会被输入区挡住。
        def _to_bottom() -> None:
            try:
                self._fit_messages_height()
                bar = self.scroll.verticalScrollBar()
                bar.setValue(bar.maximum())
            except Exception:
                pass

        _to_bottom()
        QTimer.singleShot(60, _to_bottom)
        QTimer.singleShot(150, _to_bottom)
        QTimer.singleShot(300, _to_bottom)

    def _fit_messages_height(self) -> None:
        """按每条真实消息的尺寸精确设定滚动容器高度。

        只有底部 addStretch 的旧容器会被 QScrollArea 的布局最小值留在虚高的
        高度（末尾一截空白，滚到底反而看不到最后一条）。这里逐行累加真实高度，
        用固定高度把容器钉在正确值上；新增消息 / 展开提词后再调用即可。
        """
        lay = self.messages_layout
        lay.activate()
        margins = lay.contentsMargins()
        total = margins.top() + margins.bottom()
        avail_w = max(200, int(self.scroll.viewport().width()) - margins.left() - margins.right())
        n = 0
        for idx in range(lay.count()):
            it = lay.itemAt(idx)
            if it is None or it.widget() is None:
                continue
            w = it.widget()
            h = w.sizeHint().height()
            try:
                if w.hasHeightForWidth():
                    ww = w.width() if w.width() > 0 else avail_w
                    hfw = int(w.heightForWidth(ww))
                    if hfw > 0:
                        h = max(h, hfw)
            except Exception:
                pass
            if h <= 0:
                h = w.height()
            if n:
                total += lay.spacing()
            total += h
            n += 1
        want = max(self.scroll.viewport().height(), total)
        c = self.messages_container
        c.setFixedHeight(want)
        lay.activate()

    def _refresh_controls(self) -> None:
        # 任务进行中也保持输入/麦克风可用：可以回答她的提问，或者随时插话。
        self.input.setEnabled(True)
        self.send_btn.setEnabled(True)
        if self._pending_question is not None:
            if self._pending_question.get("allowFreeText", True):
                self.input.setPlaceholderText("回答她的问题，或点上面的选项…")
            else:
                self.input.setPlaceholderText("点上面的选项回答她…")
        elif self._busy:
            self.input.setPlaceholderText("想插话就随时说，她会带进正在做的事里…")
        else:
            self.input.setPlaceholderText("想对鲸鲸说什么…")
        if hasattr(self, "stop_btn"):
            self.stop_btn.setVisible(bool(self._busy))
            self.stop_btn.setEnabled(bool(self._busy) and not self._stop_inflight)
        if hasattr(self, "activity_bar") and not self._busy:
            self.activity_bar.hide()

    def _set_subtitle(self, text: str) -> None:
        self.subtitle.setText(text)

    def _show_welcome(self) -> None:
        card = QFrame()
        card.setStyleSheet(
            "QFrame { background: #FFFFFF; border: 1px solid #DFE6F0; border-radius: 14px; }"
        )
        lay = QVBoxLayout(card)
        lay.setContentsMargins(14, 13, 14, 13)
        lay.setSpacing(6)
        h = QLabel("我在这里呀。")
        h.setFont(_font(11.5, True))
        h.setStyleSheet(f"color: {COLORS['ink']}; border: none; background: transparent;")
        lay.addWidget(h)
        b = QLabel(
            "想聊天、想吐槽，或者有事要我去办，都可以直接跟我说。\n"
            "我干活时你也能随时插话或让我先停；需要你拿主意时，我会停下来弹选项/语音问你，等你回答再接着办。"
        )
        b.setFont(_font(9.5))
        b.setWordWrap(True)
        b.setStyleSheet(f"color: {COLORS['ink_soft']}; border: none; background: transparent; line-height: 150%;")
        lay.addWidget(b)
        tag = QLabel("每次发出的提词，你都可以点开看")
        tag.setFont(_font(8.5))
        tag.setStyleSheet("color: #4E6B96; border: none; background: transparent; padding-top: 2px;")
        lay.addWidget(tag)
        self.messages_layout.insertWidget(self.messages_layout.count() - 1, card)
        self._welcome_card = card

    # ------------------------------------------------------------- positioning
    def anchor_to(self, pet_rect: QRect) -> None:
        """Prefer rising directly above the pet; fall back to the side when
        the pet is pinned near the top edge."""
        screen = QApplication.primaryScreen()
        avail = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)
        w, h = self.width(), self.height()
        x = pet_rect.center().x() - w // 2
        y = pet_rect.top() - h + 16
        if y < avail.top() + 8:
            y = pet_rect.bottom() - h + 8
            x = pet_rect.right() - 48
            if x + w > avail.right() - 8:
                x = pet_rect.left() - w + 48
            if x < avail.left() + 8:
                x = pet_rect.center().x() - w // 2
            if y < avail.top() + 8:
                y = avail.top() + 8
        x = max(avail.left() + 8, min(x, avail.right() - w - 8))
        y = max(avail.top() + 8, min(y, avail.bottom() - h - 8))
        self.move(x, y)

    # ------------------------------------------------------------ show / refresh
    def showEvent(self, event) -> None:  # noqa: N802
        try:
            super().showEvent(event)
            self._history_timer.start()
            # 窗口重新打开时立刻对一次历史，不先拿上次隐藏前的旧界面晾 3.5 秒
            if self._loaded:
                QTimer.singleShot(0, lambda: self._load_history(force=False, poll=True))
        except Exception:
            pass

    def hideEvent(self, event) -> None:  # noqa: N802
        try:
            self._history_timer.stop()
        except Exception:
            pass
        try:
            super().hideEvent(event)
        except Exception:
            pass

    def ensure_ready(self) -> None:
        """Wake the dialogue port off the GUI thread, then refresh status/history."""
        if self._ensuring:
            return
        if self._ready and self._loaded:
            self.refresh_status()
            return
        self._ensuring = True

        def _call() -> dict:
            ok = self.bridge.ensure_server()
            if not ok:
                return {"ok": False, "error": "server_not_running"}
            return {"ok": True, "status": self.bridge.get("/api/status", timeout=2.0)}

        def _done(res: dict) -> None:
            self._ensuring = False
            if not res.get("ok"):
                if not self._ready:
                    self._set_subtitle("专属对话端口还没醒来 · 再发一次或检查 runtime/pet_chat.log")
                return
            self._ready = True
            self._apply_status(res.get("status") or {})
            if not self._loaded:
                self._loaded = True
                self._load_history()

        self._spawn(_call, _done)

    def _apply_status(self, res: dict) -> None:
        if not res.get("ok"):
            if not self._ready:
                self._set_subtitle("固定会话 · 独立记忆 · 等待连接")
            return
        self._turns = int(res.get("turns") or 0)
        self._memory_count = int(res.get("memoryCount") or 0)
        self._session_id = str(res.get("sessionId") or "")
        sid_label = f"固定会话 {self._session_id[-6:]}" if self._session_id else "固定会话待开启"
        self._set_subtitle(f"{sid_label} · 记住 {self._memory_count} 件事 · 已聊 {self._turns} 次")

    def refresh_status(self) -> None:
        def _call() -> dict:
            return self.bridge.get("/api/status", timeout=2.0)

        def _done(res: dict) -> None:
            self._apply_status(res)

        self._spawn(_call, _done)

    def _load_history(self, force: bool = True, poll: bool = False) -> None:
        if self._history_inflight:
            return
        if poll and (not self.isVisible() or self._busy or not self._loaded):
            return
        epoch = self._message_epoch
        self._history_inflight = True
        self._history_loading = True

        def _call() -> dict:
            return self.bridge.get("/api/history?limit=24", timeout=3.0)

        def _done(res: dict) -> None:
            self._history_inflight = False
            try:
                if not res.get("ok"):
                    return
                if self._busy or self._message_epoch != epoch:
                    return
                turns = [t for t in (res.get("turns") or []) if isinstance(t, dict)]
                if not turns:
                    return
                sig = history_signature(turns)
                if not force and poll and sig == self._history_sig:
                    return
                # 自己刚聊完的一轮：界面已经完整显示，不整页重建（防止闪烁、滚动跳走、问题卡片丢状态）
                if not force and poll and self._is_local_turn_append(self._history_turns, turns):
                    self._history_turns = [dict(t) for t in turns]
                    self._history_sig = sig
                    self._local_turn_marker = None
                    return
                bar = self.scroll.verticalScrollBar()
                keep_scroll = int(bar.value())
                near_bottom = keep_scroll >= max(0, int(bar.maximum()) - 30)
                self._rebuild_history_messages(turns)
                self._history_turns = [dict(t) for t in turns]
                self._history_sig = sig
                self._local_turn_marker = None
                if near_bottom or not poll:
                    self._do_scroll_bottom()
                else:
                    def _restore_scroll() -> None:
                        try:
                            self._fit_messages_height()
                            b = self.scroll.verticalScrollBar()
                            b.setValue(min(keep_scroll, int(b.maximum())))
                        except Exception:
                            pass
                    _restore_scroll()
                    QTimer.singleShot(0, _restore_scroll)
                    QTimer.singleShot(120, _restore_scroll)
            finally:
                self._history_loading = False

        self._spawn(_call, _done)

    def _is_local_turn_append(self, old_turns: list[dict], new_turns: list[dict]) -> bool:
        """判断历史变化是否只是自己刚刚本地渲染完的那一轮落库（可跳过整页重建）。"""
        marker = self._local_turn_marker
        if not isinstance(marker, dict) or not old_turns:
            return False
        if len(new_turns) != len(old_turns) + 1:
            return False
        try:
            old_prefix = [history_signature([t]) for t in old_turns]
            new_prefix = [history_signature([t]) for t in new_turns[:len(old_turns)]]
        except Exception:
            return False
        if old_prefix != new_prefix:
            return False
        last = new_turns[-1]
        if str(last.get("userText") or "") != str(marker.get("userText") or ""):
            return False
        try:
            if float(last.get("createdAt") or 0.0) + 5.0 < float(marker.get("startedAt") or 0.0):
                return False
        except Exception:
            pass
        if "replyLen" in marker:
            try:
                if len(str(last.get("replyText") or "").strip()) != int(marker.get("replyLen")):
                    return False
            except Exception:
                return False
        return True

    def _rebuild_history_messages(self, turns: list[dict]) -> None:
        """在独立容器里搭好整页历史，再一次性替换滚动区内容。

        1) 旧容器只在全部新控件建好后移除，不会出现“先清空再逐条加”的闪烁/半截重叠；
        2) 每次重建先清空 `_question_cards` 索引，避免历史刷新后仍指向已 deleteLater 的旧卡片
           （旧版会因此导致问题卡片消失，甚至访问已销毁控件报 wrapped C/C++ object 错误）。
        """
        self._remove_typing()
        self._question_cards.clear()
        old_container = self.messages_container
        new_container = QWidget()
        new_container.setStyleSheet("background: transparent;")
        new_layout = QVBoxLayout(new_container)
        new_layout.setContentsMargins(13, 13, 13, 8)
        new_layout.setSpacing(11)
        new_layout.addStretch(1)
        self.messages_container = new_container
        self.messages_layout = new_layout
        self._welcome_card = None
        for t in turns:
            for item in history_display_items(t):
                role = item.get("role")
                if role == "question":
                    self._add_question_card(item.get("question") or {}, interactive=False)
                    continue
                self._add_message(
                    str(role or "assistant"),
                    str(item.get("text") or ""),
                    meta=str(item.get("meta") or ""),
                    time_str=self._fmt_time(item.get("createdAt")),
                    composed=str(item.get("composed") or ""),
                    animate=False,
                )
        try:
            taken = self.scroll.takeWidget()
            if taken is not None and taken is not old_container:
                try:
                    taken.hide()
                    taken.setParent(None)
                    taken.deleteLater()
                except Exception:
                    pass
        except Exception:
            pass
        self.scroll.setWidget(new_container)
        if old_container is not None and old_container is not new_container:
            try:
                old_container.hide()
                old_container.setParent(None)
                old_container.deleteLater()
            except RuntimeError:
                pass
        try:
            new_layout.activate()
            self._fit_messages_height()
        except Exception:
            pass

    @staticmethod
    def _fmt_time(ts: Any) -> str:
        try:
            return datetime.fromtimestamp(float(ts)).strftime("%H:%M")
        except Exception:
            return ""

    def _clear_messages(self) -> None:
        self._remove_typing()
        self._welcome_card = None
        self._question_cards.clear()
        while self.messages_layout.count() > 1:
            item = self.messages_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

    # ---------------------------------------------------------------- bubbles
    @staticmethod
    def _reply_category(text: str) -> tuple[str, str, str, str]:
        """Return (label, fg, bg, stripe) semantic colour for one reply line."""
        t = str(text or "")
        if re.search(r"❌|失败|错误|报错|异常|超时|崩溃|卡死|无法|坏了|没能|dsh_error", t):
            return ("异常", COLORS["cat_err"], COLORS["cat_err_bg"], COLORS["cat_err"])
        if re.search(r"⚠|注意|风险|警告|小心|谨慎|未完成|还没|占用|残留|禁止|不要|待确认|暂未|需要留意", t):
            return ("注意", COLORS["cat_warn"], COLORS["cat_warn_bg"], "#E7A05A")
        if re.search(r"✅|✔|已完成|完成啦|成功了|成功|搞定|已通过|通过|运行中|正在运行|正常|可用|没问题|已修复|已启动|已打开|已更新|已生成|已保存|已整理|已检查", t):
            return ("完成", COLORS["cat_done"], COLORS["cat_done_bg"], "#45B08C")
        if re.search(r"💡|建议|推荐|可以试试|不妨|下一步|小贴士|指引|你可以|可以考虑|记得", t):
            return ("建议", COLORS["cat_tip"], COLORS["cat_tip_bg"], "#8B78D8")
        if re.search(r"ℹ|说明|原因|因为|由于|目前|现在|状态|信息|结果|关于|是|有|在", t):
            return ("说明", COLORS["cat_info"], COLORS["cat_info_bg"], "#5C9BDD")
        return ("记录", "#53657D", "#EEF2F7", "#9AAEC5")

    @staticmethod
    def _inline_md(line: str) -> str:
        clean = re.sub(r"[\u2705\u2714\u26a0\u274c\u2139\U0001f4a1]\ufe0f?", "", str(line or "")).strip()
        # Tokenise inline markdown first, then insert zero-width break opportunities
        # only inside visible text (never inside HTML tags/attributes).
        parts = re.split(r"(\*\*.+?\*\*|`[^`]+`)", clean)
        out: list[str] = []
        for part in parts:
            if not part:
                continue
            if part.startswith("**") and part.endswith("**") and len(part) >= 4:
                inner = soft_break_text(html.escape(part[2:-2], quote=False))
                out.append(f'<b style="color:#15284A;">{inner}</b>')
            elif part.startswith("`") and part.endswith("`") and len(part) >= 2:
                inner = soft_break_text(html.escape(part[1:-1], quote=False))
                out.append(
                    '<span style="font-family:Consolas,\'Microsoft YaHei UI\'; font-size:9pt; '
                    f'color:#26496E; background-color:#EAF1FA;">&nbsp;{inner}&nbsp;</span>'
                )
            else:
                out.append(soft_break_text(html.escape(part, quote=False)))
        return "".join(out)

    @staticmethod
    def _reply_blocks(text: str) -> list[tuple[str, str]]:
        """Lightweight markdown → (kind, text): h heading, li bullet, p paragraph, code block."""
        blocks: list[tuple[str, str]] = []
        in_code = False
        code_buf: list[str] = []
        for raw_line in str(text or "").replace("\r\n", "\n").split("\n"):
            line = raw_line.rstrip()
            if line.strip().startswith("```"):
                if in_code:
                    blocks.append(("code", "\n".join(code_buf)))
                    code_buf = []
                    in_code = False
                else:
                    in_code = True
                continue
            if in_code:
                code_buf.append(line)
                continue
            if not line.strip():
                continue
            if re.match(r"^\s*#{1,4}\s+", line):
                blocks.append(("h", re.sub(r"^\s*#{1,4}\s+", "", line).strip()))
                continue
            m = re.match(r"^\s*(?:[-*•]|\d+[.)、])\s+(.*)$", line)
            if m:
                blocks.append(("li", m.group(1).strip()))
                continue
            if re.match(r"^\s*(?:---+|\*\*\*+)\s*$", line):
                blocks.append(("hr", ""))
                continue
            # A short standalone line ending with a colon reads as a mini heading.
            if len(line.strip()) <= 22 and line.strip().endswith(("：", ":")) and not line.lstrip().startswith(("http", "`")):
                blocks.append(("h", line.strip().rstrip("：:")))
            else:
                blocks.append(("p", line.strip()))
        if in_code and code_buf:
            blocks.append(("code", "\n".join(code_buf)))
        return blocks

    def _reply_body_widget(self, text: str, max_width: int) -> QWidget:
        """白瓷信笺卡：彩色左边条 + 语义小标签，替代一大段灰黑纯文字。"""
        card = QFrame()
        card.setMaximumWidth(max_width)
        card.setMinimumWidth(0)
        if len(str(text or "")) > 24 or "\n" in str(text or ""):
            # 长回复用满额宽度，行数更少、可读性更好；短句保持自然宽度。
            card.setFixedWidth(max_width)
        card.setStyleSheet(
            "QFrame#replyCard { background: #FFFFFF; border: 1px solid #DDE5F0; border-radius: 15px; border-top-left-radius: 5px; }"
        )
        card.setObjectName("replyCard")
        cl = QVBoxLayout(card)
        cl.setContentsMargins(11, 10, 12, 11)
        cl.setSpacing(7)
        blocks = self._reply_blocks(text)
        if not blocks:
            blocks = [("p", str(text))]
        for kind, body in blocks:
            if kind == "hr":
                ln = QFrame()
                ln.setFixedHeight(1)
                ln.setStyleSheet("background: #E4EAF3; border: none;")
                cl.addWidget(ln)
                continue
            if kind == "code":
                lab = WrapLabel(soft_break_text(body))
                lab.setFont(QFont("Consolas", 8))
                lab.setTextFormat(Qt.TextFormat.PlainText)
                lab.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                lab.setStyleSheet(
                    "QLabel { background: #EDF3FA; color: #284565; border: 1px solid #D5E1F0; border-radius: 8px; padding: 8px 9px; }"
                )
                cl.addWidget(lab)
                continue
            label, fg, bg, stripe = self._reply_category(body)
            row_w = QWidget()
            row_w.setStyleSheet("background: transparent;")
            rl = QHBoxLayout(row_w)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.setSpacing(8)
            bar = QFrame()
            bar.setFixedWidth(3)
            bar.setStyleSheet(f"background: {stripe}; border: none; border-radius: 1px;")
            rl.addWidget(bar)
            cc = QVBoxLayout()
            cc.setContentsMargins(0, 0, 0, 0)
            cc.setSpacing(2)
            if kind == "h":
                hrow = QHBoxLayout()
                hrow.setSpacing(5)
                pill = QLabel(label)
                pill.setFont(_font(7.5, True))
                pill.setStyleSheet(f"color: {fg}; background: {bg}; border-radius: 6px; padding: 1px 6px;")
                hrow.addWidget(pill)
                ht = WrapLabel(self._inline_md(body))
                ht.setTextFormat(Qt.TextFormat.RichText)
                ht.setFont(_font(10.2, True))
                ht.setStyleSheet("color: #172A4B; background: transparent;")
                hrow.addWidget(ht, 1)
                cc.addLayout(hrow)
            elif kind == "li":
                hrow = QHBoxLayout()
                hrow.setSpacing(5)
                pill = QLabel(label)
                pill.setFixedWidth(32)
                pill.setAlignment(Qt.AlignmentFlag.AlignCenter)
                pill.setFont(_font(7.5, True))
                pill.setStyleSheet(f"color: {fg}; background: {bg}; border-radius: 6px; padding: 2px 0px;")
                hrow.addWidget(pill, 0, Qt.AlignmentFlag.AlignTop)
                txt = WrapLabel(self._inline_md(body))
                txt.setTextFormat(Qt.TextFormat.RichText)
                txt.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                txt.setFont(_font(9.6))
                txt.setStyleSheet("color: #233650; background: transparent; line-height: 145%;")
                hrow.addWidget(txt, 1)
                cc.addLayout(hrow)
            else:
                txt = WrapLabel(self._inline_md(body))
                txt.setTextFormat(Qt.TextFormat.RichText)
                txt.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                txt.setFont(_font(9.8, body.endswith(("：", ":"))))
                txt.setStyleSheet(f"color: #1C304D; background: transparent;")
                cc.addWidget(txt)
            rl.addLayout(cc, 1)
            cl.addWidget(row_w)
        return card

    @staticmethod
    def _question_status_text(q: dict) -> str:
        ans = str(q.get("answer") or "").strip()
        if ans:
            return "你的回答：" + ans
        st = str(q.get("status") or "")
        if st == "timeout":
            return "（她等了一会儿没等到回答，先停在这里了）"
        if st == "cancelled":
            return "（这道问题已取消）"
        return ""

    def _add_question_card(self, q: dict, *, interactive: bool = False) -> QWidget | None:
        """鲸鲸在任务中提问的卡片：实时可点选项/自由回答；历史里只读展示。"""
        qid = str(q.get("id") or "")
        if qid and qid in self._question_cards:
            return self._question_cards[qid].get("row")
        row = QWidget()
        row.setStyleSheet("background: transparent;")
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(6)
        av = QLabel("鲸")
        av.setAlignment(Qt.AlignmentFlag.AlignCenter)
        av.setFixedSize(28, 28)
        av.setFont(_font(9, True))
        av.setStyleSheet("background: #F2B4C3; color: #182440; border-radius: 13px; margin-top: 2px;")
        avw = QVBoxLayout()
        avw.setContentsMargins(0, 0, 0, 0)
        avw.addWidget(av)
        avw.addStretch(1)
        rl.addLayout(avw)
        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(4)
        name = QLabel("鲸鲸 · 想问问你")
        name.setFont(_font(9.2, True))
        name.setStyleSheet("color: #A14C36; background: transparent;")
        col.addWidget(name)
        card = QFrame()
        card.setFixedWidth(322)
        card.setStyleSheet(
            "QFrame { background: #FFF8EE; border: 1.4px solid #F0C99F; border-radius: 13px; }"
        )
        cl = QVBoxLayout(card)
        cl.setContentsMargins(11, 9, 11, 10)
        cl.setSpacing(7)
        ql = WrapLabel(soft_break_text(str(q.get("question") or "")))
        ql.setTextFormat(Qt.TextFormat.PlainText)
        ql.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        ql.setFont(_font(9.8, True))
        ql.setStyleSheet("color: #2B2A2A; background: transparent; border: none;")
        cl.addWidget(ql)
        options = [str(o) for o in (q.get("options") or []) if str(o).strip()][:6]
        buttons: list[tuple[QPushButton, str]] = []
        if interactive and options:
            for opt in options:
                b = QPushButton(opt)
                b.setCursor(Qt.CursorShape.PointingHandCursor)
                b.setMinimumHeight(31)
                b.setFont(_font(9.2, True))
                b.setStyleSheet(
                    "QPushButton { background: #FFFFFF; color: #285080; border: 1px solid #C6D7EB; border-radius: 9px; padding: 4px 10px; text-align: left; }"
                    "QPushButton:hover { background: #EAF3FF; border-color: #8FB2DB; }"
                    "QPushButton:pressed { background: #D8E8FB; }"
                    "QPushButton:disabled { background: #F2F0EA; color: #9A9388; border-color: #E3DDD1; }"
                )
                b.clicked.connect(lambda _=False, o=str(opt): self._submit_question_answer(o))
                b.setEnabled(str(q.get("status") or "pending") == "pending")
                cl.addWidget(b)
                buttons.append((b, str(opt)))
        hint = QLabel("点上面的选项，或直接在下面打字 / 按麦克风说" if q.get("allowFreeText", True) else "点上面的选项回答她")
        hint.setFont(_font(8))
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #8A6A50; background: transparent; border: none;")
        hint.setVisible(bool(interactive and (options or q.get("allowFreeText", True))))
        cl.addWidget(hint)
        status = QLabel("")
        status.setFont(_font(8.4, True))
        status.setWordWrap(True)
        status.setStyleSheet("color: #1F6B5A; background: transparent; border: none;")
        status.setText(self._question_status_text(q) if not interactive else "")
        status.setVisible(bool(status.text()) or interactive)
        cl.addWidget(status)
        col.addWidget(card)
        rl.addLayout(col)
        rl.addStretch(1)
        self._insert_message_widget(row)
        if qid:
            self._question_cards[qid] = {
                "row": row, "card": card, "buttons": buttons, "status": status,
                "hint": hint, "q": dict(q), "answered": bool(q.get("answer")),
            }
        if interactive:
            self._scroll_bottom()
        return row

    def _mark_question_sending(self, qid: str, text: str) -> None:
        refs = self._question_cards.get(str(qid))
        if not refs:
            return
        for b, _ in refs.get("buttons") or []:
            b.setEnabled(False)
        st = refs.get("status")
        if st is not None:
            st.setText(f"正在把「{text}」送给她…")
            st.setStyleSheet("color: #9A6A2F; background: transparent; border: none;")
            st.setVisible(True)

    def _mark_question_answered(self, qid: str, text: str) -> None:
        refs = self._question_cards.get(str(qid))
        if not refs:
            return
        refs["answered"] = True
        for b, _ in refs.get("buttons") or []:
            b.setEnabled(False)
        hint = refs.get("hint")
        if hint is not None:
            hint.setVisible(False)
        st = refs.get("status")
        if st is not None:
            st.setText("已回答：" + text)
            st.setStyleSheet("color: #1F6B5A; background: transparent; border: none;")
            st.setVisible(True)
        card = refs.get("card")
        if card is not None:
            try:
                card.setStyleSheet("QFrame { background: #F3FAF5; border: 1.4px solid #B6D9C5; border-radius: 13px; }")
            except Exception:
                pass

    def _mark_question_error(self, qid: str, msg: str) -> None:
        refs = self._question_cards.get(str(qid))
        if not refs:
            return
        for b, _ in refs.get("buttons") or []:
            b.setEnabled(True)
        st = refs.get("status")
        if st is not None:
            st.setText(msg or "没发出去，再试一次吧…")
            st.setStyleSheet("color: #B1473A; background: transparent; border: none;")
            st.setVisible(True)

    def _mark_question_ended(self, qid: str) -> None:
        refs = self._question_cards.get(str(qid))
        if not refs or refs.get("answered"):
            return
        for b, _ in refs.get("buttons") or []:
            b.setEnabled(False)
        hint = refs.get("hint")
        if hint is not None:
            hint.setVisible(False)
        st = refs.get("status")
        if st is not None and not st.text().strip():
            st.setText("（这道问题已经结束啦）")
            st.setStyleSheet(f"color: {COLORS['muted']}; background: transparent; border: none;")
            st.setVisible(True)

    def _insert_message_widget(self, widget: QWidget) -> None:
        idx = self.messages_layout.count() - 1
        if self._typing_row is not None:
            try:
                ti = self.messages_layout.indexOf(self._typing_row)
                if ti >= 0:
                    idx = ti
            except Exception:
                pass
        self.messages_layout.insertWidget(max(0, idx), widget)

    def _add_message(
        self,
        role: str,
        text: str,
        *,
        meta: str = "",
        time_str: str = "",
        composed: str = "",
        animate: bool = True,
    ) -> QWidget:
        self._message_epoch += 1
        row = QWidget()
        row.setStyleSheet("background: transparent;")
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(6)
        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        col.setSpacing(3)
        bubble_max = 288
        if role == "user":
            rl.addStretch(1)
            bubble = WrapLabel(soft_break_text(text))
            bubble.setTextFormat(Qt.TextFormat.PlainText)
            bubble.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            bubble.setFont(_font(10))
            if len(text) > 16 or "\n" in text:
                bubble.setFixedWidth(bubble_max)
            else:
                bubble.setMaximumWidth(bubble_max)
            bubble.setStyleSheet(
                f"QLabel {{ background: {COLORS['bubble_user']}; color: {COLORS['ink']}; "
                "border-radius: 14px; border-bottom-right-radius: 5px; padding: 9px 12px; }"
            )
            col.addWidget(bubble)
            meta_bits = [b for b in (meta, time_str) if b]
            if meta_bits:
                tl = QLabel(" · ".join(meta_bits))
                tl.setFont(_font(8))
                tl.setAlignment(Qt.AlignmentFlag.AlignRight)
                cap_color = "#B05A3C" if "插话" in meta else COLORS["muted"]
                tl.setStyleSheet(f"color: {cap_color}; background: transparent;")
                col.addWidget(tl)
            rl.addLayout(col)
        elif role == "assistant":
            av = QLabel()
            av.setAlignment(Qt.AlignmentFlag.AlignCenter)
            av.setFixedSize(28, 28)
            av.setStyleSheet("background: transparent; border: none; margin-top: 2px;")
            av_pm = self._pixmap("whale_chat_icon_96.png")
            if av_pm is not None:
                av.setPixmap(av_pm.scaled(28, 28, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))
            else:
                av.setText("鲸")
                av.setFont(_font(9, True))
                av.setStyleSheet(f"background: {COLORS['coral']}; color: {COLORS['ink']}; border-radius: 12px; margin-top: 2px;")
            wrap = QVBoxLayout()
            wrap.setContentsMargins(0, 0, 0, 0)
            wrap.addWidget(av)
            wrap.addStretch(1)
            rl.addLayout(wrap)
            # name line with effort badge
            name_row = QHBoxLayout()
            name_row.setContentsMargins(1, 0, 0, 0)
            name_row.setSpacing(6)
            who = QLabel("鲸鲸")
            who.setFont(_font(9.2, True))
            who.setStyleSheet("color: #1A3156; background: transparent;")
            name_row.addWidget(who)
            name_row.addStretch(1)
            col.addLayout(name_row)
            body_w = self._reply_body_widget(text, bubble_max + 22)
            col.addWidget(body_w)
            meta_row = QHBoxLayout()
            meta_row.setContentsMargins(2, 0, 0, 0)
            meta_row.setSpacing(8)
            meta_bits = [b for b in (meta, time_str) if b]
            if meta_bits:
                ml = QLabel(" · ".join(meta_bits))
                ml.setFont(_font(8))
                ml.setStyleSheet(f"color: {COLORS['muted']}; background: transparent;")
                meta_row.addWidget(ml)
            read_btn = QToolButton()
            read_btn.setText("朗读")
            read_btn.setToolTip("只朗读这一条；不受自动朗读开关影响")
            read_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            read_btn.setFont(_font(7.8, True))
            read_btn.setStyleSheet(
                "QToolButton { color: #2E6FAF; background: #E8F2FD; border: none; border-radius: 7px; padding: 2px 6px; }"
                "QToolButton:hover { background: #D5E8FB; color: #174C86; }"
            )
            read_btn.clicked.connect(lambda _=False, t=text: self.speakRequested.emit(t))
            meta_row.addWidget(read_btn)
            meta_row.addStretch(1)
            col.addLayout(meta_row)
            if composed:
                toggle = QToolButton()
                toggle.setText("查看这次重新组织后的提词（展开）")
                toggle.setCursor(Qt.CursorShape.PointingHandCursor)
                toggle.setFont(_font(8.5))
                toggle.setStyleSheet(
                    "QToolButton { color: #46689C; background: transparent; border: none; padding: 2px 1px; }"
                    "QToolButton:hover { color: #264A82; }"
                )
                prompt_box = WrapLabel(soft_break_text(composed))
                prompt_box.setTextFormat(Qt.TextFormat.PlainText)
                prompt_box.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                prompt_box.setFont(_font(8.2))
                prompt_box.setMaximumWidth(bubble_max + 8)
                prompt_box.setStyleSheet(
                    "QLabel { background: #EEF1F6; color: #3B4A60; border: 1px solid #DCE3EE; "
                    "border-radius: 9px; padding: 8px; }"
                )
                prompt_box.setVisible(False)

                def _toggle(_=False, b=prompt_box, t=toggle) -> None:
                    vis = not b.isVisible()
                    b.setVisible(vis)
                    t.setText("收起提词" if vis else "查看这次重新组织后的提词（展开）")
                    self._scroll_bottom()

                toggle.clicked.connect(_toggle)
                col.addWidget(toggle)
                col.addWidget(prompt_box)
            rl.addLayout(col)
            rl.addStretch(1)
        else:  # error / system
            lbl = WrapLabel(soft_break_text(text))
            lbl.setFont(_font(9))
            lbl.setStyleSheet(
                f"QLabel {{ background: {COLORS['warn_bg']}; color: #6A4530; border: 1px solid {COLORS['warn_line']}; "
                "border-radius: 11px; padding: 8px 11px; }"
            )
            lbl.setMaximumWidth(300)
            rl.addWidget(lbl)
            rl.addStretch(1)
        self._insert_message_widget(row)
        if animate:
            self._scroll_bottom()
        return row

    # --------------------------------------------------------------- typing
    def _animate_typing(self) -> None:
        if self._typing_label is None:
            return
        try:
            self._typing_dots = (self._typing_dots + 1) % 4
            self._typing_label.setText("鲸鲸在想" + "·" * (self._typing_dots + 1))
        except RuntimeError:
            self._typing_timer.stop()
            self._typing_label = None

    def _add_typing(self) -> None:
        row = QWidget()
        row.setStyleSheet("background: transparent;")
        rl = QHBoxLayout(row)
        rl.setContentsMargins(0, 0, 0, 0)
        rl.setSpacing(6)
        av = QLabel("鲸")
        av.setAlignment(Qt.AlignmentFlag.AlignCenter)
        av.setFixedSize(25, 25)
        av.setFont(_font(9, True))
        av.setStyleSheet(f"background: {COLORS['coral']}; color: {COLORS['ink']}; border-radius: 12px;")
        rl.addWidget(av, 0, Qt.AlignmentFlag.AlignTop)
        lbl = QLabel("鲸鲸在想·")
        lbl.setFont(_font(9.5))
        lbl.setStyleSheet(
            f"background: #FFFFFF; color: {COLORS['muted']}; border: 1px solid {COLORS['line_soft']}; "
            "border-radius: 13px; padding: 7px 12px;"
        )
        rl.addWidget(lbl, 0, Qt.AlignmentFlag.AlignTop)
        rl.addStretch(1)
        self.messages_layout.insertWidget(self.messages_layout.count() - 1, row)
        self._typing_row = row
        self._typing_label = lbl
        self._typing_dots = 0
        self._typing_timer.start()
        self._scroll_bottom()

    def _remove_typing(self) -> None:
        self._typing_timer.stop()
        self._typing_label = None
        if self._typing_row is not None:
            try:
                self.messages_layout.removeWidget(self._typing_row)
                self._typing_row.hide()
                self._typing_row.setParent(None)
                self._typing_row.deleteLater()
            except Exception:
                pass
            self._typing_row = None

    # ---------------------------------------------------------------- sending
    def _reset_footer(self) -> None:
        try:
            self.footer_hint.setText(self._footer_default)
            self.footer_hint.setStyleSheet(f"color: {COLORS['muted']}; background: transparent; padding-left: 4px;")
        except Exception:
            pass

    def _show_voice_footer(self, text: str, *, kind: str = "info", hold_ms: int = 5200) -> None:
        try:
            self._voice_footer_timer.stop()
            color = {"info": "#1F6B5A", "warn": "#A8562C", "error": "#B1473A"}.get(kind, COLORS["muted"])
            self.footer_hint.setText(text)
            self.footer_hint.setStyleSheet(f"color: {color}; background: transparent; padding-left: 4px; font-weight: 600;")
            if hold_ms > 0:
                self._voice_footer_timer.start(hold_ms)
        except Exception:
            pass

    def _toggle_voice_input(self) -> None:
        if self.stack.currentIndex() != 0:
            self._switch_view(0)
        st = self.voice_input.state
        if st == "idle":
            self.start_voice_input()
        elif st == "listening":
            self.voice_input.finish()
        else:
            self.voice_input.cancel()

    def start_voice_input(self, *, wait_timeout_s: float | None = None, quiet_timeout: bool = False) -> None:
        if self.stack.currentIndex() != 0:
            self._switch_view(0)
        try:
            if getattr(self, "wake_word", None) is not None:
                self.wake_word.suspend_for_manual()
        except Exception:
            pass
        # 先让鲸鲸闭嘴，避免她自己的声音被麦克风又收进去（也支持说话打断她）。
        self.voiceInputStarted.emit()
        self.voice_input.start(wait_timeout_s=wait_timeout_s, quiet_timeout=quiet_timeout)

    def _on_voice_state(self, state: str, message: str) -> None:
        try:
            self.mic_btn.set_voice_state(state)
        except Exception:
            pass
        if state == "idle":
            self._reset_footer()
            try:
                if getattr(self, "wake_word", None) is not None and not self._busy and self.voice_input.state == "idle" and self.wake_word.stage == "manual":
                    self.wake_word.resume_standby()
            except Exception:
                pass
        elif state == "listening":
            self._show_voice_footer(message or "我在听呢：你慢慢想、慢慢说，说完停顿一下我再发出去～", kind="info", hold_ms=0)
        elif state in ("preparing", "processing"):
            self._show_voice_footer(message or "正在准备…", kind="info", hold_ms=0)

    def _on_voice_notice(self, text: str) -> None:
        self._show_voice_footer(text, kind="warn", hold_ms=6500)

    # ------------------------------------------------- voice wake / conversation
    def _start_voice_wake(self) -> None:
        try:
            if getattr(self, "wake_word", None) is not None and self.wake_word.enabled and not self.wake_word.capturing:
                self.wake_word.start()
        except Exception:
            log.exception("start voice wake failed")

    def _on_wake_detected(self, remainder: str) -> None:
        self.voiceWake.emit(str(remainder or ""))

    def _on_wake_command(self, text: str) -> None:
        self.voiceWakeCommand.emit(str(text or ""))

    def _on_wake_cancelled(self, reason: str) -> None:
        self.voiceWakeCancelled.emit(str(reason or ""))

    def _on_wake_notice(self, text: str) -> None:
        self._show_voice_footer(text, kind="warn", hold_ms=6500)
        self.voiceWakeNotice.emit(text)

    def _on_wake_state(self, state: str, message: str) -> None:
        self.voiceWakeState.emit(state, message)
        try:
            if state == "listening":
                # 等她回答/追问时即使任务还在进行，也让主人看到“我在听”
                self._show_voice_footer(message or "我在听呢，你慢慢想，说完我再发出去～", kind="info", hold_ms=0)
                return
            if state == "busy" and self.footer_hint.text().startswith(("我在听", "我还在听")):
                self._reset_footer()
            if state == "standby" and self.footer_hint.text().startswith(("我在听", "我还在听")):
                # 等回答窗口静默超时：收起“我在听”，不要一直挂着误导主人
                self._reset_footer()
            if self._busy or self.voice_input.state != "idle":
                return
            if state == "standby":
                self._show_voice_footer("语音唤醒待命中：说「欧鲸鲸」就能叫我～", kind="info", hold_ms=0)
            elif state in ("off", "manual"):
                if self.footer_hint.text().startswith(("语音唤醒待命中", "我在听", "我还在听")):
                    self._reset_footer()
        except Exception:
            pass

    def wake_word_enabled(self) -> bool:
        w = getattr(self, "wake_word", None)
        return bool(w is not None and w.enabled)

    def set_wake_word_enabled(self, enabled: bool) -> bool:
        w = getattr(self, "wake_word", None)
        if w is None:
            return False
        return bool(w.set_enabled(bool(enabled)))

    def shutdown_voice(self) -> None:
        """真正退出程序时释放麦克风/唤醒线程（隐藏到托盘时保持唤醒可用）。"""
        try:
            self._voice_footer_timer.stop()
        except Exception:
            pass
        w = getattr(self, "wake_word", None)
        if w is not None:
            try:
                w.shutdown()
            except Exception:
                pass
        try:
            self.voice_input.shutdown()
        except Exception:
            pass

    def _on_voice_transcript(self, text: str) -> None:
        text = str(text or "").strip()
        if not text:
            return
        if not self._busy and is_stop_command(text):
            # 空闲时对麦克风说“停下/别说了”：开头已经停掉 TTS，这里不用再起一轮对话。
            self.input.clear()
            self._show_voice_footer("好呀，我已经安静下来啦～", kind="info", hold_ms=3200)
            return
        self.input.setText(text)
        try:
            self._voice_footer_timer.stop()
            self.footer_hint.setText(self._footer_default)
            self.footer_hint.setStyleSheet(f"color: {COLORS['muted']}; background: transparent; padding-left: 4px;")
        except Exception:
            pass
        self.submit_text(text)

    # ------------------------------------------------------- live interaction
    @staticmethod
    def _clip_activity(text: str, limit: int) -> str:
        clean = " ".join(str(text or "").split())
        return clean if len(clean) <= limit else clean[: max(1, limit - 1)] + "…"

    @staticmethod
    def _format_elapsed(seconds: float) -> str:
        sec = max(0, int(seconds or 0))
        hours, rem = divmod(sec, 3600)
        minutes, secs = divmod(rem, 60)
        if hours > 0:
            return f"已运行 {hours}:{minutes:02d}:{secs:02d}"
        return f"已运行 {minutes:02d}:{secs:02d}"

    def _update_activity(self, info: object) -> None:
        """用后端 activity 快照刷新聊天框顶部的“正在执行什么任务”条。"""
        if not self._busy:
            self.activity_bar.hide()
            return
        data = dict(info) if isinstance(info, dict) else {}
        merged = dict(self._activity_info)
        merged.update({k: v for k, v in data.items() if v is not None})
        self._activity_info = merged
        label = str(merged.get("label") or "正在处理任务…").strip()
        detail = str(merged.get("detail") or "").strip()
        task = str(merged.get("task") or "").strip()
        self.activity_title.setText(self._clip_activity(label, 26))
        task_line = f"任务：{task}" if task else ""
        self.activity_task.setText(self._clip_activity(task_line, 50))
        self.activity_task.setVisible(bool(task_line))
        self.activity_detail.setText(self._clip_activity(detail, 58))
        self.activity_detail.setVisible(bool(detail))
        tooltip = label + ("\n" + detail if detail else "") + ("\n任务：" + task if task else "")
        self.activity_bar.setToolTip(tooltip)
        self.activity_title.setToolTip(tooltip)
        self.activity_task.setToolTip(tooltip)
        self.activity_detail.setToolTip(tooltip)
        elapsed = merged.get("elapsedSec")
        if not isinstance(elapsed, (int, float)) or elapsed <= 0:
            elapsed = time.time() - float(self._activity_started_at or time.time())
        self.activity_elapsed.setText(self._format_elapsed(float(elapsed)))
        self.activity_bar.show()

    def _submit_question_answer(self, answer: str) -> None:
        if self._answer_pending_question(answer):
            self.input.clear()

    def _start_interaction_poll(self) -> None:
        if not self._interaction_timer.isActive():
            self._interaction_timer.start()
        QTimer.singleShot(240, self._poll_interaction)

    def _stop_interaction_poll(self) -> None:
        try:
            self._interaction_timer.stop()
        except Exception:
            pass

    def _poll_interaction(self) -> None:
        if self._poll_inflight:
            return
        if not self._busy and self._pending_question is None:
            return
        self._poll_inflight = True

        def _call() -> dict:
            try:
                return self.bridge.get(f"/api/interaction/state?sinceSay={int(self._say_cursor)}", timeout=2.0)
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "error": str(exc)}

        def _done(res: dict) -> None:
            self._poll_inflight = False
            if not self._busy and self._pending_question is None:
                return
            if isinstance(res, dict) and res.get("ok"):
                for msg in res.get("messages") or []:
                    if not isinstance(msg, dict):
                        continue
                    try:
                        created = float(msg.get("createdAt") or 0.0)
                    except Exception:
                        created = 0.0
                    # 只显示本轮任务期间她主动说的话，忽略上一个任务遗留在 broker 里的旧话。
                    if created >= (self._turn_started_at - 0.05):
                        self._on_progress_message(msg)
                try:
                    seq = int(res.get("saySeq") or 0)
                    if seq > self._say_cursor:
                        self._say_cursor = seq
                except Exception:
                    pass
                self._sync_pending_question(res.get("pendingQuestion"))
                if isinstance(res.get("activity"), dict):
                    self._update_activity(res.get("activity"))

        self._spawn(_call, _done)

    def _on_progress_message(self, msg: dict) -> None:
        text = str((msg or {}).get("text") or "").strip()
        if not text:
            return
        self._ack_seq += 1
        self._pending_ack = ""
        try:
            seq = int((msg or {}).get("seq") or 0)
            if seq > self._say_cursor:
                self._say_cursor = seq
        except Exception:
            pass
        self._add_message(
            "assistant",
            text,
            meta="边做边说",
            time_str=datetime.now().strftime("%H:%M"),
            animate=True,
        )
        self.progressSaid.emit(text)

    def _sync_pending_question(self, q: object) -> None:
        if isinstance(q, dict) and q.get("id"):
            qid = str(q.get("id"))
            if str(q.get("status") or "pending") != "pending":
                return
            if qid in self._answered_question_ids:
                return
            cur = self._pending_question
            if cur is None or str(cur.get("id") or "") != qid:
                self._ack_seq += 1
                self._pending_ack = ""
                if cur is not None:
                    old_qid = str(cur.get("id") or "")
                    self._mark_question_ended(old_qid)
                    self.questionClosed.emit(old_qid)
                self._pending_question = dict(q)
                if self.stack.currentIndex() != 0:
                    self._switch_view(0)
                self._add_question_card(q, interactive=True)
                self._refresh_controls()
                self._scroll_bottom()
                self.questionAsked.emit(dict(q))
            else:
                self._pending_question = dict(q)
            return
        if q is None and self._pending_question is not None:
            qid = str(self._pending_question.get("id") or "")
            self._pending_question = None
            self._mark_question_ended(qid)
            self.questionClosed.emit(qid)
            self._refresh_controls()
            if qid not in self._answered_question_ids:
                self._show_voice_footer("她没有等到回答，先停在这里了～", kind="warn", hold_ms=4500)

    def _answer_pending_question(self, text: str) -> bool:
        q = self._pending_question
        if not isinstance(q, dict):
            return False
        clean = str(text or "").strip()
        if not clean:
            return False
        qid = str(q.get("id") or "")
        opts = [str(x) for x in (q.get("options") or []) if str(x).strip()]
        if opts and not q.get("allowFreeText", True) and clean not in opts:
            def _norm_choice(x: str) -> str:
                return re.sub(r"[^0-9a-z\u4e00-\u9fff]+", "", str(x).lower())
            cn = _norm_choice(clean)
            matched = [opt for opt in opts if _norm_choice(opt) == cn]
            if len(matched) == 1 and cn:
                clean = matched[0]
            else:
                self._show_voice_footer("这道题要选上面的选项哦～", kind="warn", hold_ms=4500)
                return False
        if self._answer_sending:
            return True
        self._answer_sending = True
        self._mark_question_sending(qid, clean)
        self._show_voice_footer("正在把回答送给她…", kind="info", hold_ms=0)
        self.answerChosen.emit(clean)

        def _call() -> dict:
            return self.bridge.post("/api/interaction/answer", {"questionId": qid, "answer": clean}, timeout=6.0)

        def _done(res: dict) -> None:
            self._answer_sending = False
            if isinstance(res, dict) and res.get("ok"):
                self._answered_question_ids.add(qid)
                if self._pending_question is not None and str(self._pending_question.get("id") or "") == qid:
                    self._pending_question = None
                self._mark_question_answered(qid, clean)
                self.questionClosed.emit(qid)
                self._refresh_controls()
                self._show_voice_footer("收到啦，我继续去办～", kind="info", hold_ms=3200)
                if self.isVisible():
                    self.input.setFocus()
                return
            err = str((res or {}).get("error") or "")
            if err == "no_pending_question":
                self._pending_question = None
                self._mark_question_ended(qid)
                self.questionClosed.emit(qid)
                self._refresh_controls()
                self._show_voice_footer("这道问题已经结束啦～", kind="warn", hold_ms=4500)
                return
            self._mark_question_error(qid, "答案没送出去，再点一下试试～")
            self._show_voice_footer("答案没送到，再试一次吧～", kind="warn", hold_ms=5000)
            if not self.input.text().strip():
                self.input.setText(clean)

        self._spawn(_call, _done)
        return True

    def _send_interjection(self, text: str) -> bool:
        if not self._busy:
            return False
        visible = str(text or "").strip()
        if not visible:
            return False
        self._ack_seq += 1
        self._pending_ack = ""
        self.input.clear()
        stamp = datetime.now().strftime("%H:%M")
        self._add_message("user", visible, meta="插话 · 正在带给她", time_str=stamp)
        self._show_voice_footer("插话已送出，她下一步就会看到并回应～", kind="info", hold_ms=5200)
        self.interjectionQueued.emit(visible)

        def _call() -> dict:
            return self.bridge.post("/api/chat/interject", {"text": visible}, timeout=5.0)

        def _done(res: dict) -> None:
            if isinstance(res, dict) and res.get("ok"):
                return
            err = str((res or {}).get("error") or "")
            if err == "not_busy":
                self._add_message("error", "她刚好忙完这一轮，这句插话没送进去。要不再对她说一次？")
                self._show_voice_footer("她刚好忙完啦，这句没送进去，再发一次吧～", kind="warn", hold_ms=6500)
                if not self.input.text().strip():
                    self.input.setText(visible)
            else:
                self._show_voice_footer("插话刚才没送到，等会儿可以再补一句～", kind="warn", hold_ms=6500)

        self._spawn(_call, _done)
        return True

    def _request_stop_task(self) -> bool:
        """点“停下”或语音/打字喊停：请求服务端立刻取消当前任务（含机器狗急停双保险）。"""
        if not self._busy:
            self._show_voice_footer("现在没有在忙的事哦～", kind="info", hold_ms=2600)
            return False
        if self._stop_inflight:
            return True
        self._stop_inflight = True
        self._ack_seq += 1
        self._pending_ack = ""
        self._refresh_controls()
        self._show_voice_footer("好，我这就停下来…", kind="warn", hold_ms=0)
        self._update_activity({"active": True, "kind": "stopping", "label": "正在停下当前任务…", "detail": "", "tool": ""})
        self.stopRequested.emit()

        def _call() -> dict:
            try:
                return self.bridge.post("/api/chat/cancel", {}, timeout=5.0)
            except Exception as exc:  # noqa: BLE001
                return {"ok": False, "error": str(exc)}

        def _done(res: dict) -> None:
            self._stop_inflight = False
            if isinstance(res, dict) and res.get("ok"):
                self._show_voice_footer("已经让她停下啦，正在收尾…", kind="info", hold_ms=2600)
            elif isinstance(res, dict) and res.get("error") == "not_busy":
                self._refresh_controls()
                self._show_voice_footer("刚好已经忙完啦～", kind="info", hold_ms=3000)
            else:
                self._refresh_controls()
                self._show_voice_footer("刚才没停成功，再点一下试试～", kind="warn", hold_ms=5000)

        self._spawn(_call, _done)
        return True

    def _submit_from_input(self) -> None:
        self.submit_text(self.input.text())

    def submit_text(self, text: str, *, display_text: str | None = None) -> bool:
        text = str(text or "").strip()
        if not text:
            return False
        try:
            if getattr(self, "wake_word", None) is not None:
                self.wake_word.suspend_processing()
        except Exception:
            pass
        if self.stack.currentIndex() != 0:
            self._switch_view(0)
        try:
            if getattr(self, "voice_input", None) is not None and self.voice_input.state != "idle":
                self.voice_input.cancel()
        except Exception:
            pass
        if self._busy and is_stop_command(text):
            self.input.clear()
            self._request_stop_task()
            return True
        if self._pending_question is not None:
            ok = self._answer_pending_question(text)
            if ok:
                self.input.clear()
            return ok
        if self._busy:
            return self._send_interjection(text)
        self.input.clear()
        if self._welcome_card is not None:
            try:
                self.messages_layout.removeWidget(self._welcome_card)
                self._welcome_card.hide()
                self._welcome_card.setParent(None)
                self._welcome_card.deleteLater()
            except Exception:
                pass
            self._welcome_card = None
        visible = str(display_text or text).strip() or text
        self._pending_user_text = visible
        self._add_message("user", visible, time_str=datetime.now().strftime("%H:%M"))
        self._busy = True
        self._stop_inflight = False
        self._turn_started_at = time.time()
        self._activity_started_at = self._turn_started_at
        self._activity_info = {"task": self._clip_activity(visible, 60), "startedAt": self._turn_started_at}
        self._refresh_controls()
        self._update_activity({
            "active": True,
            "kind": "starting",
            "label": "正在理解你的请求…",
            "detail": "",
            "task": self._clip_activity(visible, 60),
            "elapsedSec": 0.0,
        })
        self._start_interaction_poll()
        self._add_typing()
        self._set_subtitle("后台处理中 · 自动匹配思考档位…")
        self.busyChanged.emit(True)
        self.userSent.emit(visible)
        # 与 DialogueService 同样只按文本决定短应答，保证实时气泡与历史记录一致。
        ack = plan_pre_ack(visible)
        if ack is not None:
            ack_text = ack.text
            ack_stamp = datetime.now().strftime("%H:%M")
            self._pending_ack = ack_text
            self._ack_seq += 1
            ack_seq = self._ack_seq

            def _show_pre_ack() -> None:
                if self._ack_seq != ack_seq or self._pending_ack != ack_text or not self._busy:
                    return
                self._pending_ack = ""
                self._add_message("assistant", ack_text, meta="先应你一声", time_str=ack_stamp, animate=True)
                self.ackReady.emit(ack_text)

            QTimer.singleShot(80, _show_pre_ack)

        def _call() -> dict:
            if not self.bridge.ensure_server():
                return {"ok": False, "error": "server_not_running"}
            payload = {"text": text}
            if display_text:
                payload["displayText"] = visible
            return self.bridge.post("/api/chat", payload, timeout=0)

        self._spawn(_call, self._on_chat_done)
        return True

    def _on_chat_done(self, result: dict) -> None:
        self._stop_interaction_poll()
        self._ack_seq += 1
        self._pending_ack = ""
        self._stop_inflight = False
        self._remove_typing()
        if self._pending_question is not None:
            qid = str(self._pending_question.get("id") or "")
            self._pending_question = None
            self._answer_sending = False
            self._mark_question_ended(qid)
        self._busy = False
        self._activity_info = {}
        self.activity_bar.hide()
        self._refresh_controls()
        self.busyChanged.emit(False)
        for q in result.get("questions") or []:
            if isinstance(q, dict) and q.get("id") and str(q.get("id")) not in self._question_cards:
                self._add_question_card(q, interactive=False)
        if result.get("ok"):
            reply = str(result.get("reply") or "").strip()
            mem_used = len(result.get("memoriesUsed") or [])
            dur = result.get("durationSec")
            meta = f"第 {result.get('turnId') or '·'} 次对话 · 想起 {mem_used} 条记忆"
            effort = str(result.get("reasoningEffort") or "")
            if effort:
                meta += f" · 思考 {effort}"
            if isinstance(dur, (int, float)):
                meta += f" · {dur:.1f}s"
            if result.get("cancelled"):
                meta += " · 已停止"
            self._add_message(
                "assistant",
                reply,
                meta=meta,
                time_str=datetime.now().strftime("%H:%M"),
                composed=str(result.get("composedPrompt") or ""),
            )
            self._turns = max(self._turns + 1, int(result.get("turnId") or 0))
            self._memory_count = int(result.get("memoryCount") or self._memory_count)
            self._session_id = str(result.get("sessionId") or self._session_id)
            if self._session_id:
                self._set_subtitle(
                    f"固定会话 {self._session_id[-6:]} · 记住 {self._memory_count} 件事 · 已聊 {self._turns} 次"
                )
            else:
                self.refresh_status()
        else:
            err = str(result.get("error") or "unknown")
            if err == "server_not_running":
                msg = "专属对话端口没能启动。看看 runtime/pet_chat.log，或稍后再试试。"
            elif err == "timeout":
                msg = "这一轮我想得太久，超时了…要不要换个说法再告诉我一次？"
            elif err == "busy":
                msg = "我还在想上一句呢，等我一下呀。"
            elif err.startswith("network"):
                msg = "刚刚没连上我的专属对话端口，再发一次试试？"
            else:
                msg = f"刚刚走神了一下（{err}），再对我说一次好不好？"
            self._add_message("error", msg)
            self._set_subtitle("这一轮没有顺利完成 · 可以再试一次")
            self.refresh_status()
        try:
            self._local_turn_marker = (
                {
                    "userText": str(self._pending_user_text or "").strip(),
                    "startedAt": float(self._turn_started_at or 0.0),
                    "replyLen": len(str((result or {}).get("reply") or "").strip()) if result.get("ok") else -1,
                }
                if result.get("ok") and str(self._pending_user_text or "").strip()
                else None
            )
        except Exception:
            self._local_turn_marker = None
        self.replyReady.emit(result)
        if self.isVisible():
            self.input.setFocus()
        self._scroll_bottom()

    # ---------------------------------------------------------------- memory
    def _toggle_memory(self) -> None:
        if self.stack.currentIndex() == 0:
            self._switch_view(1)
            self._load_memory()
        else:
            self._switch_view(0)

    def _switch_view(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        if index == 1:
            self.memory_btn.setText("返回对话")
        else:
            self.memory_btn.setText("记忆")
            self.input.setFocus()

    def _clear_memory_cards(self) -> None:
        while self.memory_layout.count() > 0:
            item = self.memory_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.hide()
                w.setParent(None)
                w.deleteLater()

    def _load_memory(self) -> None:
        self.memory_hint.setText("正在翻开小本子…")
        self._clear_memory_cards()

        def _call() -> dict:
            if not self.bridge.ensure_server():
                return {"ok": False, "error": "server_not_running"}
            return self.bridge.get("/api/memory", timeout=3.0)

        def _done(res: dict) -> None:
            self._clear_memory_cards()
            if not res.get("ok"):
                self.memory_hint.setText("小本子暂时打不开，稍后再试试。")
                self.memory_layout.addStretch(1)
                return
            items = res.get("memories") or []
            self._memory_count = len(items)
            self.memory_hint.setText(
                f"这是她自己的记忆本（{len(items)} 条），和主 DSH 工作区的记忆分开。每次说话只挑相关的想起。"
            )
            kind_label = {
                "core": "一直知道",
                "explicit": "你让我记住",
                "noted": "我悄悄记下",
                "episode": "相处片段",
            }
            for m in items:
                if not isinstance(m, dict):
                    continue
                card = QFrame()
                card.setStyleSheet(
                    f"QFrame {{ background: #FFFFFF; border: 1px solid {COLORS['line_soft']}; border-radius: 11px; }}"
                )
                cl = QVBoxLayout(card)
                cl.setContentsMargins(10, 8, 10, 9)
                cl.setSpacing(4)
                head = QHBoxLayout()
                kind = str(m.get("kind") or "episode")
                chip = QLabel(kind_label.get(kind, "记忆"))
                chip.setFont(_font(8))
                chip.setStyleSheet(
                    "background: #EAF0F8; color: #3D5A86; border: none; border-radius: 6px; padding: 2px 6px;"
                )
                head.addWidget(chip)
                if m.get("pinned"):
                    pin = QLabel("置顶")
                    pin.setFont(_font(8))
                    pin.setStyleSheet(
                        f"background: {COLORS['coral']}; color: {COLORS['ink']}; border: none; border-radius: 6px; padding: 2px 6px;"
                    )
                    head.addWidget(pin)
                head.addStretch(1)
                try:
                    stamp = datetime.fromtimestamp(float(m.get("updatedAt") or 0)).strftime("%m-%d %H:%M")
                except Exception:
                    stamp = ""
                tl = QLabel(stamp)
                tl.setFont(_font(8))
                tl.setStyleSheet(f"color: {COLORS['muted']}; border: none; background: transparent;")
                head.addWidget(tl)
                cl.addLayout(head)
                body = QLabel(str(m.get("text") or ""))
                body.setWordWrap(True)
                body.setTextFormat(Qt.TextFormat.PlainText)
                body.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
                body.setFont(_font(9.5))
                body.setStyleSheet(f"color: {COLORS['ink']}; border: none; background: transparent;")
                cl.addWidget(body)
                self.memory_layout.addWidget(card)
            self.memory_layout.addStretch(1)

        self._spawn(_call, _done)

    # -------------------------------------------------------------- visibility
    def open_panel(self, pet_rect: QRect, *, memory: bool = False) -> None:
        self.anchor_to(pet_rect)
        self.show()
        self.raise_()
        self.activateWindow()
        self.ensure_ready()
        if memory:
            self._switch_view(1)
            self._load_memory()
        else:
            self._switch_view(0)
            self.input.setFocus()
        try:
            w = getattr(self, "wake_word", None)
            if w is not None and w.capturing and w.stage in ("standby", "conversation") and self.voice_input.state == "idle":
                self._show_voice_footer("语音唤醒待命中：说「欧鲸鲸」就能叫我，然后直接说要做什么～", kind="info", hold_ms=0)
        except Exception:
            pass

    def hide_panel(self) -> None:
        try:
            self.voice_input.cancel()
        except Exception:
            pass
        self.hide()
        self.panelClosed.emit()

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.hide_panel()
            return
        super().keyPressEvent(event)

    def closeEvent(self, event) -> None:  # noqa: N802
        event.ignore()
        self.hide_panel()


class PetStatusDialog(QDialog):
    """In-app read-only status card.

    Opening runtime/state.json through the OS file association could block the
    Qt GUI thread (especially when no editor is registered for .json), which
    made the whole pet look frozen.  This card never leaves the process and
    never blocks the animation timer.
    """

    def __init__(self, title: str, text: str, raw_json: str, parent=None):
        super().__init__(parent)
        self._raw = raw_json
        self.setWindowTitle(title)
        self.setWindowFlags(
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
        )
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        self.setFixedSize(440, 566)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(14, 12, 14, 16)
        outer.setSpacing(0)
        card = QFrame()
        card.setStyleSheet(
            f"QFrame {{ background: {COLORS['paper']}; border: 1px solid {COLORS['line']}; border-radius: 16px; }}"
        )
        shadow = QGraphicsDropShadowEffect(self)
        shadow.setBlurRadius(26)
        shadow.setOffset(0, 8)
        shadow.setColor(QColor(10, 27, 51, 100))
        card.setGraphicsEffect(shadow)
        outer.addWidget(card)
        root = QVBoxLayout(card)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)

        header = QFrame()
        header.setStyleSheet(
            "QFrame { background: #1B2B4B; border: none; border-top-left-radius: 15px; border-top-right-radius: 15px; }"
        )
        header.setFixedHeight(58)
        hl = QHBoxLayout(header)
        hl.setContentsMargins(16, 8, 10, 8)
        htitle = QLabel("鲸鲸此刻的状态")
        htitle.setFont(_font(12.5, True))
        htitle.setStyleSheet("color: #FFFFFF; background: transparent; border: none;")
        hl.addWidget(htitle)
        hl.addStretch(1)
        close_btn = QToolButton()
        close_btn.setText("×")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.setFixedSize(28, 28)
        close_btn.setFont(_font(13))
        close_btn.setStyleSheet(
            "QToolButton { color: #D3DFF4; background: transparent; border: none; border-radius: 8px; }"
            "QToolButton:hover { background: #2E4570; color: #FFFFFF; }"
        )
        close_btn.clicked.connect(self.close)
        hl.addWidget(close_btn)
        root.addWidget(header)

        self.browser = QTextBrowser()
        self.browser.setObjectName("statusBody")
        self.browser.setPlainText(text)
        self.browser.setOpenExternalLinks(False)
        self.browser.setFrameShape(QFrame.Shape.NoFrame)
        self.browser.setStyleSheet(
            f"QTextBrowser#statusBody {{ background: transparent; color: {COLORS['ink']}; "
            f"border: none; padding: 12px 14px; font-family: 'Microsoft YaHei UI', 'Consolas'; font-size: 9.5pt; }}"
            "QScrollBar:vertical { background: transparent; width: 7px; margin: 4px 1px; }"
            "QScrollBar::handle:vertical { background: #C3CEDD; border-radius: 3px; min-height: 26px; }"
            "QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical { height: 0px; }"
        )
        root.addWidget(self.browser, 1)

        footer = QFrame()
        footer.setStyleSheet("QFrame { background: transparent; border: none; }")
        fl = QHBoxLayout(footer)
        fl.setContentsMargins(12, 6, 12, 12)
        fl.setSpacing(8)
        self.copy_btn = QPushButton("复制为 JSON")
        self.copy_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.copy_btn.setFixedHeight(34)
        self.copy_btn.setFont(_font(9.5))
        self.copy_btn.setStyleSheet(
            f"QPushButton {{ background: #FFFFFF; color: {COLORS['ink']}; border: 1px solid {COLORS['line']}; "
            "border-radius: 10px; padding: 0 14px; }"
            "QPushButton:hover { background: #EEF3FA; }"
        )
        self.copy_btn.clicked.connect(self._copy)
        fl.addWidget(self.copy_btn)
        fl.addStretch(1)
        done_btn = QPushButton("知道了")
        done_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        done_btn.setFixedHeight(34)
        done_btn.setFixedWidth(86)
        done_btn.setFont(_font(9.5, True))
        done_btn.setStyleSheet(
            f"QPushButton {{ background: {COLORS['blue']}; color: #FFFFFF; border: none; border-radius: 10px; }}"
            f"QPushButton:hover {{ background: {COLORS['blue_hover']}; }}"
        )
        done_btn.clicked.connect(self.close)
        fl.addWidget(done_btn)
        root.addWidget(footer)

    def _copy(self) -> None:
        try:
            QApplication.clipboard().setText(self._raw)
            self.copy_btn.setText("已复制")
            QTimer.singleShot(1300, lambda: self.copy_btn.setText("复制为 JSON") if self.copy_btn else None)
        except Exception:
            self.copy_btn.setText("复制失败")

    def keyPressEvent(self, event) -> None:  # noqa: N802
        if event.key() == Qt.Key.Key_Escape:
            self.close()
            return
        super().keyPressEvent(event)
