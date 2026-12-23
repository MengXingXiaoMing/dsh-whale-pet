#!/usr/bin/env python
"""鲸鲸桌宠 — PyQt6 renderer for the whale-pet state machine.

The window is a frameless, transparent, always-on-top desktop pet.  It reads
runtime/state.json (written by the DSH host plugin) and runtime/environment.json
(written by the environment bridge / Home Assistant), and drives
pet_core.engine.PetEngine.  User interaction is local and immediate.

Run:  python pet_app.py
"""
from __future__ import annotations

import argparse
import ctypes
import json
import logging
import math
import os
import re
import subprocess
import sys
import threading
import time
import urllib.request
from collections import OrderedDict
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from PyQt6.QtCore import QEvent, QPoint, QPointF, QRect, QRectF, Qt, QTimer, QUrl
from PyQt6.QtGui import (
    QAction,
    QColor,
    QCursor,
    QDesktopServices,
    QFont,
    QFontMetrics,
    QIcon,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
)
from PyQt6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

from pet_core.config import load_config
from pet_core.activity_log import ActivityLog, PROACTIVE_REASON_LABELS, SOURCE_LABELS, source_label
from pet_core.chat_ui import ChatBridge, PetChatPanel, PetDockInput, PetStatusDialog
from pet_core.engine import FrameSnapshot, PetEngine
from pet_core.manifest import Manifest
from pet_core.voice import PREVIEW_TEXT, PRESETS, VoiceService
from pet_core.voice_ui import VoiceTunePanel
from pet_core.dog_ui import DogVisionPanel
from pet_core.menu_ui import build_pet_menu
from pet_core.proactive import is_proactive_enabled, is_proactive_allowed, proactive_state, set_proactive_enabled, set_quiet_hours
from pet_core.task_voice import get_task_voice_state, is_dsh_task_voice_enabled, set_dsh_task_voice_enabled

log = logging.getLogger("whale_pet")

FEED_DISPLAY_TEXT = "🍚 投喂了一碗大白饭 · 自己找件低风险的小事做"
FEED_TASK_PROMPT = (
    "【投喂大白饭 · 自主低风险小任务】主人给你投喂了一碗香喷喷的大白饭，你吃饱啦！"
    "现在请你像 QQ 宠物一样自己找一件低风险的小事完成，当作饭后消遣。\n"
    "只允许做这些：查看项目/运行状态、整理只读信息、写一条简短的工作笔记到 runtime/pet_notes/、或对安全的小文本做整理。\n"
    "绝对不要做：删除或覆盖用户资料、改系统设置、安装卸载软件、联网支付/发消息、生图或生成动画（消耗积分）、控制机器狗或写 Home Assistant、执行任何有破坏风险或不可撤销的命令。\n"
    "请尽量用 1 到 3 个工具步骤完成，不要展开大型任务；完成后用简短的中文向我汇报你做了什么、结果如何。"
)

THEME = {
    "ink": "#182440",
    "deep": "#586AB0",
    "cyan": "#98AAE8",
    "foam": "#F2F7FF",
    "coral": "#F7B5C8",
    "sun": "#FFD166",
    "muted": "#6E7EA8",
    "white": "#FFFFFF",
}


def _now() -> float:
    # Wall-clock seconds: the scheduler derives night/day from localtime() and
    # the host heartbeat is Date.now() milliseconds, so both clocks must be
    # epoch-based.
    return time.time()


class PetWindow(QWidget):
    def __init__(self, manifest: Manifest, config: dict, base_dir: Path, snapshot_path: str | None = None):
        super().__init__()
        self.manifest = manifest
        self.config = config
        self.base_dir = base_dir
        self.activity = ActivityLog(base_dir)
        self.pet_cfg = config.get("pet", {})
        self.anim_cfg = config.get("animation", {})
        self.bubble_cfg = config.get("bubble", {})
        self.width = int(self.pet_cfg.get("windowWidth", 320))
        self.height = int(self.pet_cfg.get("windowHeight", 360))
        self.sprite_size = int(self.pet_cfg.get("spriteSize", 220))
        self.engine = PetEngine(manifest, config)
        self.runtime_dir = base_dir / "runtime"
        self.engine.on_bubble = self._on_engine_bubble
        self._pending_proactive_path = self.runtime_dir / "pending_proactive.jsonl"
        self._pending_proactive_lock = threading.Lock()
        self._last_pending_flush = 0.0
        self._proactive_trace_seen: set[str] = set()
        self.state_path = base_dir / config.get("host", {}).get("stateFile", "runtime/state.json")
        self.env_path = base_dir / config.get("host", {}).get("environmentFile", "runtime/environment.json")
        self.position_path = self.runtime_dir / "position.json"
        self.ui_pref_path = self.runtime_dir / "pet_ui.json"
        self._input_pinned = False
        self._always_on_top = bool(self.pet_cfg.get("alwaysOnTop", True))
        try:
            pref = json.loads(self.ui_pref_path.read_text(encoding="utf-8-sig"))
            if isinstance(pref, dict):
                self._input_pinned = bool(pref.get("inputPinned", False))
                if "alwaysOnTop" in pref:
                    self._always_on_top = bool(pref.get("alwaysOnTop"))
        except Exception:
            self._input_pinned = False
        self._window_state_path = self.runtime_dir / "pet_window_state.json"
        self._tray = None
        self._tray_menu = None
        self._tray_pin_action = None
        self._app = None
        self._last_tray_check = 0.0
        self._last_window_state_write = 0.0
        self._last_window_state = ""
        self._last_command_id = ""
        self._last_command_name = ""
        self._last_command_error = ""
        self._hiding_to_tray = False
        self._tray_tip_shown = False
        self._tray_wake_action = None
        self._tray_eyes_action = None
        self._voice_session_active = False
        self._voice_waiting_reply = False
        self._voice_watch_seq = 0
        self._eyes_state: dict = {}
        self._eyes_poll_inflight = False
        self._eyes_poll_result = None
        self._pending_watchman_events: list[dict] = []
        self._eyes_poll_lock = threading.Lock()
        self._eyes_last_poll = 0.0
        self._eyes_seen_events: set[str] = set()
        self._eyes_initialized = False
        self._eyes_start_at = time.time()
        self._last_proactive_eye_at = 0.0
        self._last_voice_speaking = False
        self._last_voice_end_at = 0.0

        self._host_state: dict | None = None
        self._host_mtime_ns: int | None = None
        self._env_state: dict = {}
        self._env_mtime_ns: int | None = None
        self._cursor_pos: QPoint | None = None
        # Bounded LRU: the old unbounded dict held every frame ever shown
        # (hundreds of QPixmaps) and could grow to >200 MB, causing GC and
        # paint stalls during long sessions.
        self._pixmap_cache: OrderedDict[str, QPixmap] = OrderedDict()
        self._pixmap_cache_limit = max(16, int(self.pet_cfg.get("pixmapCacheSize", 96)))
        self._snapshot: FrameSnapshot | None = None
        self._fade_from: dict | None = None
        self._crossfade_sec = max(0.0, min(1.5, float(self.anim_cfg.get("crossfadeMs", 260)) / 1000.0))
        # Optional short premultiplied handover on ordinary state switches.
        # Default is 0 (hard cut on aligned neutral frames): a full-body
        # crossfade between different poses produces visible double outlines,
        # which is worse than a clean cut once positions/scales are aligned.
        # Explicit studio dissolve rules still work; a user may opt into e.g.
        # 60ms here if desired.
        self._handover_sec = max(0.0, min(0.6, float(self.anim_cfg.get("handoverMs", 0)) / 1000.0))
        self._snapshot_path = snapshot_path
        self._closing = False
        self._menu_open = False
        self._menu: QMenu | None = None
        self._heartbeat_path = self.runtime_dir / "pet.heartbeat"
        self._last_heartbeat = 0.0
        self._last_cmd_check = 0.0
        self._drag_candidate = False
        self._dragging = False
        self._press_global: QPoint | None = None
        self._press_window: QPoint | None = None
        self._click_timer = QTimer(self)
        self._click_timer.setSingleShot(True)
        self._click_timer.setInterval(220)
        self._click_timer.timeout.connect(self._emit_poke)
        self._last_pos_save = 0.0
        self._chat_bridge: ChatBridge | None = None
        self._chat_panel: PetChatPanel | None = None
        self._chat_dock: PetDockInput | None = None
        self._chat_busy = False
        self._chat_busy_seq = 0
        self._chat_busy_text = ""
        self._status_dialog: PetStatusDialog | None = None
        self._drag_landing_pending = False
        self.voice: VoiceService | None = None
        self._voice_panel: VoiceTunePanel | None = None
        self._dog_panel: DogVisionPanel | None = None
        if not snapshot_path:
            try:
                self.voice = VoiceService(self.base_dir, self.config, self)
                self.voice.statusChanged.connect(lambda msg: log.info("voice status: %s", msg))
                self.voice.spoken.connect(self._on_voice_spoken)
            except Exception:
                log.exception("voice init failed; continuing text-only")
                self.voice = None

        self.setWindowTitle("鲸鲸")
        self.setFixedSize(self.width, self.height)
        flags = (
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus
        )
        if not self._always_on_top:
            flags &= ~Qt.WindowType.WindowStaysOnTopHint
        if self.pet_cfg.get("clickThrough", False):
            flags |= Qt.WindowType.WindowTransparentForInput
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating, True)
        self.setMouseTracking(True)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.DefaultContextMenu)

        self._restore_position()
        self.engine.on_start(_now())

        self._font_bubble = QFont(self._pick_font_family(), int(self.bubble_cfg.get("fontPointSize", 10)))
        self._font_bubble.setBold(False)

        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._tick)

    # ------------------------------------------------------------------ fonts
    def _pick_font_family(self) -> str:
        configured = self.config.get("theme", {}).get("fontFamily")
        if configured:
            return configured
        from PyQt6.QtGui import QFontDatabase

        families = set(QFontDatabase.families())
        for fam in ("Microsoft YaHei UI", "Microsoft YaHei", "Segoe UI", "Noto Sans CJK SC"):
            if fam in families:
                return fam
        return QFont().family()

    # --------------------------------------------------------------- position
    def _restore_position(self) -> None:
        x = self.pet_cfg.get("startPosition", {}).get("x")
        y = self.pet_cfg.get("startPosition", {}).get("y")
        saved = None
        if self.position_path.exists():
            try:
                saved = json.loads(self.position_path.read_text(encoding="utf-8-sig"))
            except Exception:
                saved = None
        if isinstance(saved, dict) and isinstance(saved.get("x"), (int, float)) and isinstance(saved.get("y"), (int, float)):
            x, y = saved["x"], saved["y"]
        screen = QApplication.primaryScreen()
        geo = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)
        if not isinstance(x, (int, float)) or not isinstance(y, (int, float)):
            x = geo.x() + geo.width() - self.width - 24
            y = geo.y() + geo.height() - self.height - 24
        x = int(x)
        y = int(y)
        # keep the pet reachable when the monitor layout changed
        x = max(geo.x() - self.width + 60, min(x, geo.x() + geo.width() - 60))
        y = max(geo.y() - self.height + 60, min(y, geo.y() + geo.height() - 60))
        self.move(x, y)

    def _save_position(self) -> None:
        try:
            self.runtime_dir.mkdir(parents=True, exist_ok=True)
            pos = self.pos()
            self.position_path.write_text(json.dumps({"x": pos.x(), "y": pos.y()}), encoding="utf-8")
        except Exception as exc:  # pragma: no cover - best effort
            log.debug("save position failed: %s", exc)

    # ------------------------------------------------------------- file polling
    def _read_state_file(self) -> None:
        try:
            st = self.state_path.stat()
            if st.st_mtime_ns != self._host_mtime_ns:
                self._host_mtime_ns = st.st_mtime_ns
                self._host_state = json.loads(self.state_path.read_text(encoding="utf-8-sig"))
        except FileNotFoundError:
            if self._host_state is not None:
                self._host_state = None
        except Exception as exc:
            # Half-written file or invalid JSON: keep the previous reading until
            # the host's heartbeat expires in the engine.
            log.debug("state read failed: %s", exc)
        try:
            st = self.env_path.stat()
            if st.st_mtime_ns != self._env_mtime_ns:
                self._env_mtime_ns = st.st_mtime_ns
                data = json.loads(self.env_path.read_text(encoding="utf-8-sig"))
                self._env_state = data if isinstance(data, dict) else {}
        except FileNotFoundError:
            self._env_state = {}
        except Exception as exc:
            log.debug("environment read failed: %s", exc)

    # -------------------------------------------------------------------- tick
    def _write_heartbeat(self, now: float) -> None:
        if self._snapshot_path:
            return
        if now - self._last_heartbeat < 1.0:
            return
        self._last_heartbeat = now
        try:
            self._heartbeat_path.write_text(f"{now:.3f}", encoding="utf-8")
        except Exception:
            pass

    def _tick(self) -> None:
        # A single uncaught exception inside a Qt slot can abort the whole
        # pet process (PyQt6), which looks like a sudden freeze.  Keep the
        # timer alive and log details instead.
        try:
            now = _now()
            self._read_state_file()
            self._write_heartbeat(now)
            try:
                self._sync_proactive_gate()
            except Exception:
                log.debug("sync proactive gate failed", exc_info=True)
            try:
                self._sync_task_voice_menu_labels()
            except Exception:
                log.debug("sync task voice labels failed", exc_info=True)
            try:
                if not self._snapshot_path and self._chat_panel is not None:
                    w = self._wake_service()
                    if w is not None:
                        speaking = self._voice_is_speaking()
                        if speaking:
                            self._last_voice_end_at = now
                            if not getattr(self, "_last_voice_speaking", False):
                                self._last_voice_speaking = True
                                w.set_voice_guard(True)
                        elif getattr(self, "_last_voice_speaking", False) and now - float(getattr(self, "_last_voice_end_at", 0.0) or 0.0) >= 1.0:
                            # 播完后再留 1 秒余量：扬声器尾音/房间混响不再进麦克风
                            self._last_voice_speaking = False
                            w.set_voice_guard(False)
            except Exception:
                log.debug("sync voice guard failed", exc_info=True)
            try:
                if not self._snapshot_path:
                    eyes_result = None
                    with self._eyes_poll_lock:
                        if self._eyes_poll_result is not None:
                            eyes_result = self._eyes_poll_result
                            self._eyes_poll_result = None
                    if eyes_result is not None:
                        self._on_eyes_state(eyes_result)
                    self._retry_pending_watchman_events()
                    if now - self._eyes_last_poll >= 1.8 and not self._eyes_poll_inflight:
                        self._eyes_last_poll = now
                        self._poll_eyes_async()
            except Exception:
                log.debug("eyes poll tick failed", exc_info=True)
            if not self._snapshot_path:
                self._write_window_state()
                if now - self._last_tray_check >= 5.0:
                    self._last_tray_check = now
                    if self._tray is None and self._app is not None:
                        self.setup_tray(self._app)
                    elif self._tray is not None:
                        try:
                            if not self._tray.isVisible():
                                self._tray.show()
                                self._write_window_state(force=True)
                        except Exception:
                            pass
            if not self._snapshot_path and now - self._last_cmd_check >= 0.25:
                self._last_cmd_check = now
                self._poll_command_file()
            cursor = QCursor.pos()
            if self._cursor_pos is None:
                self._cursor_pos = cursor
            else:
                moved = (cursor - self._cursor_pos).manhattanLength() >= 2
                self._cursor_pos = cursor
                if moved:
                    # Only notice the mouse when it comes near the pet itself.
                    # Tracking the global cursor made idle peek_mouse fire every
                    # few seconds while the user was just working elsewhere.
                    near = self.frameGeometry().adjusted(-90, -60, 90, 60).contains(cursor)
                    if near:
                        self.engine.on_mouse_move(now)
            effective_host = self._host_state
            if self._chat_busy and not (isinstance(effective_host, dict) and effective_host.get("sessionActive")):
                effective_host = dict(effective_host or {})
                effective_host.update(
                    {
                        "heartbeat": int(now * 1000),
                        "sessionActive": True,
                        "hostTrack": "thinking",
                        "bubble": self._chat_busy_text or "让我听听你想说什么…",
                        "bubbleSeq": 900000 + self._chat_busy_seq,
                        "activeTools": [],
                    }
                )
            snapshot = self.engine.update(now, effective_host, self._env_state)
            if self._drag_landing_pending and snapshot.base_track.id != "drag_hold":
                # Defer pinned-dock room adjustment until the landing/early-drop
                # animation has finished, so the pet window never jumps upward
                # while she is still settling.
                self._drag_landing_pending = False
                self._ensure_dock_space()
                self._position_chat_windows()
            old = self._snapshot
            if old is not None:
                duration = None  # None = no track/phase change this tick; keep current fade state
                old_id, new_id = old.base_track.id, snapshot.base_track.id
                if old_id != new_id:
                    effect = self.engine.get_transition_effect(old_id, new_id)
                    if effect.get("mode") == "dissolve":
                        duration = min(1.5, max(0.0, float(effect.get("durationMs", 0)) / 1000.0))
                    elif old_id not in ("appear", "disappear") and new_id not in ("appear", "disappear"):
                        duration = self._handover_sec
                elif old.base_phase != snapshot.base_phase and snapshot.base_track.phases:
                    # Same track, new phase: only a mid-loop drag release can
                    # jump to the outro's first frame; soften that handover.
                    if old.base_phase in ("loop", "enter") and snapshot.base_phase == "outro":
                        duration = self._handover_sec
                if duration is not None and duration > 0:
                    self._fade_from = {
                        "snapshot": old,
                        "opacity": self._base_opacity(old),
                        "started_at": now,
                        "duration": duration,
                    }
                elif duration == 0.0:
                    self._fade_from = None
            self._snapshot = snapshot
            fade_finished = False
            if self._fade_from is not None and now - self._fade_from["started_at"] >= self._fade_from["duration"]:
                self._fade_from = None
                fade_finished = True
            fade_running = self._fade_from is not None
            if (
                old is None
                or old.state != snapshot.state
                or old.base_frame != snapshot.base_frame
                or old.overlay_state != snapshot.overlay_state
                or old.overlay_frame != snapshot.overlay_frame
                or old.bubble != snapshot.bubble
                or fade_running
                or fade_finished
            ):
                self.update()
        except Exception:
            log.exception("tick failed; keeping the timer alive")
        if self._closing:
            return

    # ------------------------------------------------------------------ pixmaps
    def _pixmap(self, path: str) -> QPixmap | None:
        pm = self._pixmap_cache.get(path)
        if pm is not None:
            self._pixmap_cache.move_to_end(path)
            return pm
        if not os.path.exists(path):
            return None
        pm = QPixmap(path)
        if pm.isNull():
            return None
        self._pixmap_cache[path] = pm
        self._pixmap_cache.move_to_end(path)
        while len(self._pixmap_cache) > self._pixmap_cache_limit:
            self._pixmap_cache.popitem(last=False)
        return pm

    # ---------------------------------------------------------------- painting
    def paintEvent(self, event) -> None:  # noqa: N802 (Qt API)
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            snapshot = self._snapshot
            if snapshot is None:
                return

            if snapshot.bubble:
                self._draw_bubble(painter, snapshot.bubble)

            # sprite placement: bottom-centered, with a soft contact shadow
            sprite_rect = self._sprite_placement(snapshot.state, self._elapsed_for(snapshot))
            shadow_w = self.sprite_size * 0.62
            shadow_rect = QRectF(
                (self.width - shadow_w) / 2.0,
                self.height - 26,
                shadow_w,
                16,
            )
            shadow = QRadialGradient(shadow_rect.center(), shadow_w / 2.0)
            shadow.setColorAt(0.0, QColor(11, 34, 57, 44))
            shadow.setColorAt(1.0, QColor(11, 34, 57, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(shadow)
            painter.drawEllipse(shadow_rect)

            # appear/disappear opacity ramp (F transition)
            opacity = self._base_opacity(snapshot)
            fade = self._fade_from
            progress = 1.0
            if fade is not None and fade["duration"] > 0:
                progress = max(0.0, min(1.0, (_now() - fade["started_at"]) / fade["duration"]))
            if fade is not None and progress < 1.0:
                # Short cross-fade between the previous base track and the
                # current one.  Outside this window every state is still a
                # single complete full-body sequence (no lingering overlay).
                self._draw_crossfade(painter, fade, snapshot, sprite_rect, opacity, progress)
            else:
                painter.setOpacity(opacity)
                self._draw_track(painter, snapshot.base_track, snapshot.base_frame, sprite_rect)
        except Exception:
            log.exception("paint failed; dropping this frame instead of aborting")
        finally:
            painter.setOpacity(1.0)
            painter.end()

    def _elapsed_for(self, snapshot: FrameSnapshot) -> float:
        return snapshot.base_elapsed

    def _sprite_placement(self, state: str, elapsed: float) -> QRectF:
        rect = QRectF(
            (self.width - self.sprite_size) / 2.0,
            self.height - self.sprite_size - 8,
            self.sprite_size,
            self.sprite_size,
        )
        if state in ("swim_cycle", "chase_tail"):
            dx = math.sin(elapsed * 2.4) * 9.0
            rect.translate(dx, 0)
        return rect

    def _base_opacity(self, snapshot: FrameSnapshot) -> float:
        if snapshot.state == "appear":
            dur = max(0.2, snapshot.base_track.duration)
            return max(0.0, min(1.0, self._elapsed_for(snapshot) / (dur * 0.65)))
        if snapshot.state == "disappear":
            dur = max(0.2, snapshot.base_track.duration)
            return max(0.0, min(1.0, 1.0 - self._elapsed_for(snapshot) / dur))
        return 1.0

    def _draw_crossfade(self, painter: QPainter, fade: dict, snapshot: FrameSnapshot,
                        new_rect: QRectF, new_opacity: float, progress: float) -> None:
        old: FrameSnapshot = fade["snapshot"]
        old_rect = self._sprite_placement(old.state, self._elapsed_for(old))
        old_opacity = float(fade.get("opacity", 1.0))
        # Compose the weighted blend in premultiplied space.  Drawing the two
        # sprites directly with SourceOver would leave a translucent ghost at
        # the midpoint; Plus gives old*(1-p) + new*p with exact alpha.
        buf = QImage(self.width, self.height, QImage.Format.Format_ARGB32_Premultiplied)
        buf.fill(Qt.GlobalColor.transparent)
        blend = QPainter(buf)
        try:
            blend.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            blend.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            blend.setCompositionMode(QPainter.CompositionMode.CompositionMode_Plus)
            blend.setOpacity(old_opacity * (1.0 - progress))
            self._draw_track(blend, old.base_track, old.base_frame, old_rect)
            blend.setOpacity(new_opacity * progress)
            self._draw_track(blend, snapshot.base_track, snapshot.base_frame, new_rect)
        finally:
            blend.end()
        painter.save()
        painter.setOpacity(1.0)
        painter.drawImage(QPointF(0.0, 0.0), buf)
        painter.restore()

    def _draw_track(self, painter: QPainter, track, frame: int, rect: QRectF) -> None:
        if not track.frame_paths:
            self._draw_fallback(painter, rect)
            return
        frame = max(0, min(track.frames - 1, int(frame)))
        path = track.frame_paths[min(frame, len(track.frame_paths) - 1)]
        pm = self._pixmap(path)
        if pm is None:
            self._draw_fallback(painter, rect)
            return
        painter.drawPixmap(rect, pm, QRectF(pm.rect()))

    def _draw_fallback(self, painter: QPainter, rect: QRectF) -> None:
        # A minimal vector whale, only used if an asset frame is unreadable.
        body = rect.adjusted(rect.width() * 0.10, rect.height() * 0.28, -rect.width() * 0.10, -rect.height() * 0.16)
        grad = QLinearGradient(body.topLeft(), body.bottomRight())
        grad.setColorAt(0.0, QColor(THEME["cyan"]))
        grad.setColorAt(1.0, QColor(THEME["deep"]))
        painter.setPen(QPen(QColor(THEME["ink"]), 3))
        painter.setBrush(grad)
        painter.drawEllipse(body)
        belly = body.adjusted(body.width() * 0.16, body.height() * 0.45, -body.width() * 0.16, -body.height() * 0.04)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(THEME["foam"]))
        painter.drawEllipse(belly)
        painter.setBrush(QColor(THEME["ink"]))
        eye_y = body.top() + body.height() * 0.36
        painter.drawEllipse(QPointF(body.left() + body.width() * 0.34, eye_y), 5, 6)
        painter.drawEllipse(QPointF(body.left() + body.width() * 0.68, eye_y), 5, 6)
        painter.setBrush(QColor(THEME["coral"]))
        painter.drawEllipse(QPointF(body.left() + body.width() * 0.22, eye_y + 18), 8, 5)
        painter.drawEllipse(QPointF(body.left() + body.width() * 0.80, eye_y + 18), 8, 5)

    def _wrap_bubble(self, text: str, max_width: int) -> tuple[list[str], int]:
        metrics = QFontMetrics(self._font_bubble)
        max_lines = int(self.bubble_cfg.get("maxLines", 3))
        lines: list[str] = []
        current = ""
        truncated = False
        for ch in text.replace("\r", "").replace("\n", " "):
            if metrics.horizontalAdvance(current + ch) <= max_width:
                current += ch
            else:
                if current:
                    lines.append(current)
                current = ch
                if len(lines) >= max_lines:
                    truncated = True
                    break
        if current and len(lines) < max_lines:
            lines.append(current)
        elif current:
            truncated = True
        if not lines:
            lines = [text[:1]]
        line_h = metrics.height() + 2
        if len(lines) > max_lines:
            lines = lines[:max_lines]
            truncated = True
        if truncated and lines:
            last = lines[-1]
            while last and metrics.horizontalAdvance(last + "…") > max_width:
                last = last[:-1]
            lines[-1] = last + "…"
        return lines, line_h * len(lines)

    def _draw_bubble(self, painter: QPainter, text: str) -> int:
        max_w = int(self.bubble_cfg.get("maxWidth", 270))
        max_w = min(max_w, self.width - 24)
        metrics = QFontMetrics(self._font_bubble)
        lines, text_h = self._wrap_bubble(text, max_w)
        pad_x, pad_y = 14, 9
        bubble_w = min(max_w, max(metrics.horizontalAdvance(line) for line in lines) + pad_x * 2 + 4)
        bubble_h = text_h + pad_y * 2
        # anchor above the sprite
        sprite_top = self.height - self.sprite_size - 8
        bottom = sprite_top - 16
        x = (self.width - bubble_w) / 2.0
        y = max(6.0, bottom - bubble_h)
        rect = QRectF(x, y, bubble_w, bubble_h)
        path = QPainterPath()
        radius = 14
        path.addRoundedRect(rect, radius, radius)
        # speech tail
        tail = QPainterPath()
        cx = rect.center().x()
        tail.moveTo(cx - 9, rect.bottom() - 1)
        tail.lineTo(cx + 1, rect.bottom() + 10)
        tail.lineTo(cx + 9, rect.bottom() - 1)
        tail.closeSubpath()
        path = path.united(tail)
        painter.setPen(QPen(QColor(THEME["ink"]), 2.2))
        painter.setBrush(QColor(255, 255, 255, 244))
        painter.drawPath(path)
        painter.setPen(QColor(THEME["ink"]))
        painter.setFont(self._font_bubble)
        line_h = metrics.height() + 2
        ty = rect.top() + pad_y + metrics.ascent()
        for i, line in enumerate(lines):
            painter.drawText(QRectF(rect.left() + pad_x, ty - metrics.ascent() + i * line_h, rect.width() - pad_x * 2, line_h), int(Qt.AlignmentFlag.AlignHCenter | Qt.AlignmentFlag.AlignVCenter), line)
        return int(bubble_h + 12)

    # ------------------------------------------------------------- interactions
    def enterEvent(self, event) -> None:  # noqa: N802
        if not self._closing:
            self.engine.on_hover(_now())
        super().enterEvent(event)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        if self._closing:
            return
        if event.button() == Qt.MouseButton.LeftButton:
            self._press_global = event.globalPosition().toPoint()
            self._press_window = self.pos()
            self._drag_candidate = True
            self._dragging = False
        elif event.button() == Qt.MouseButton.RightButton:
            self._click_timer.stop()
            self.engine.on_right_click(_now())
            self._show_context_menu(event.globalPosition().toPoint())

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        if self._closing or self._press_global is None or not (event.buttons() & Qt.MouseButton.LeftButton):
            return
        global_pos = event.globalPosition().toPoint()
        if not self._dragging:
            if (global_pos - self._press_global).manhattanLength() < 6:
                return
            self._dragging = True
            self._drag_candidate = False
            self._click_timer.stop()
            self.engine.on_drag_start(_now())
            # switch cursor for clear affordance
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
        delta = global_pos - self._press_global
        self.move(self._press_window + delta)
        self._position_chat_windows()
        # drag_start was queued when the drag crossed the threshold; do not
        # re-queue it for every pointer move while the drag is active.

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() != Qt.MouseButton.LeftButton:
            return
        was_dragging = self._dragging
        self._drag_candidate = False
        if was_dragging:
            self._dragging = False
            self.setCursor(Qt.CursorShape.ArrowCursor)
            self._save_position()
            self._position_chat_windows()
            self._drag_landing_pending = True
            self.engine.on_drag_end(_now())
            if self.engine.current_id != "drag_hold":
                self._drag_landing_pending = False
                self._ensure_dock_space()
                self._position_chat_windows()
            self._press_global = None
            return
        self._press_global = None
        if not self._closing:
            self._click_timer.start()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and not self._closing:
            self._click_timer.stop()
            self._drag_candidate = False
            self.engine.on_double_click(_now())

    def _emit_poke(self) -> None:
        if not self._closing and not self._dragging:
            self.engine.on_poke(_now())

    def _emit_feed(self) -> None:
        if self._closing or self._dragging:
            return
        # 动画：先开心干饭；随后真正进入自主小任务模式（不再只是播个吃饭动画）。
        self.engine.on_feed(_now())
        self._open_chat_panel(False)
        panel = self._chat_panel
        if panel is None:
            return
        started = panel.submit_text(FEED_TASK_PROMPT, display_text=FEED_DISPLAY_TEXT)
        if not started:
            now = _now()
            self.engine.set_bubble("我还在忙上一件事，等会儿吃饱再自己找事做～", now, duration=5.0, force=True)
        else:
            now = _now()
            self.engine.set_bubble("吃饱啦！我去找件低风险的小事做～", now, duration=7.0, force=True)

    def _show_context_menu(self, global_pos: QPoint) -> None:
        if self._menu_open:
            return
        menu = self._build_context_menu()
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose, True)
        menu.aboutToHide.connect(self._menu_hidden)
        self._menu = menu
        self._menu_open = True
        studio_url = str(self.config.get("studio", {}).get("url", "http://127.0.0.1:8791/"))
        # popup() is non-blocking: exec() froze the animation timer and the
        # whole pet loop while the menu was open.
        menu.popup(global_pos)

    def _menu_status_text(self) -> str:
        panel = self._dog_panel
        if panel is not None and getattr(panel.viewport, "online", False):
            try:
                bat = panel._status.get("battery")
                if bat is not None:
                    return f"身体在线 · 电量 {int(bat)}%"
            except Exception:
                pass
            return "正用身体陪你看世界"
        if self._chat_busy:
            return "正在认真帮你办事…"
        if self.voice is not None and self.voice.enabled:
            return "声音软软的，正陪在你桌边"
        return "安静地陪你待在桌面上"

    def _build_context_menu(self) -> QMenu:
        studio_url = str(self.config.get("studio", {}).get("url", "http://127.0.0.1:8791/"))
        voice_on = self.voice is not None and self.voice.enabled
        actions = {
            "hub": self._open_hub,
            "chat": lambda: self._open_chat_panel(False),
            "voice_input": self._start_voice_input,
            "memory": lambda: self._open_chat_panel(True),
            "feed": self._emit_feed,
            "dog": self._open_dog_panel,
            "voice_toggle": self._toggle_voice,
            "tune": self._open_voice_panel,
            "pin": self._toggle_input_pinned,
            "always_on_top": self._toggle_always_on_top,
            "wake_word": self._toggle_wake_word,
            "eyes": self._toggle_eyes,
            "proactive": self._toggle_proactive,
            "quiet_hours": self._toggle_proactive_quiet_hours,
            "dsh_voice": self._toggle_dsh_task_voice,
            "more_tools": lambda: self._show_more_tools_menu(studio_url),
            "studio": lambda: self._open_studio(studio_url),
            "assets": lambda: self._open_external_async("file", self.base_dir / "assets"),
            "state": self._show_status_dialog,
            "quit": self.close_pet,
            "poke": self._emit_poke,
        }
        try:
            _qh = proactive_state(self.base_dir, self.config).get("quietHours") or {}
        except Exception:
            _qh = {}
        quiet_enabled = bool(_qh.get("enabled", True))
        quiet_text = f"{_qh.get('start', '23:00')}–{_qh.get('end', '07:30')}"
        return build_pet_menu(
            None,
            avatar_path=self.base_dir / "assets" / "ui" / "whale_chat_icon_96.png",
            status_text=self._menu_status_text(),
            voice_enabled=voice_on,
            input_pinned=bool(self._input_pinned),
            always_on_top=bool(self._always_on_top),
            wake_word=self._wake_word_enabled(),
            eyes_enabled=self._eyes_enabled(),
            proactive_enabled=self._proactive_enabled(),
            quiet_hours_enabled=quiet_enabled,
            quiet_hours_text=quiet_text,
            dsh_voice_enabled=self._dsh_task_voice_enabled(),
            actions=actions,
        )

    def _open_dog_panel(self) -> None:
        """她的小身体实时视野与控制台；打开时后台轮询 /frame，隐藏自动停轮询。"""
        try:
            if self._dog_panel is None:
                self._dog_panel = DogVisionPanel(self.base_dir, parent=None)
                self._sync_panel_pin(self._dog_panel)
                self._dog_panel.open_near(self.frameGeometry())
                if self._always_on_top:
                    PetWindow._native_topmost(self._dog_panel, True)
        except Exception:
            log.exception("open dog panel failed")

    # ------------------------------------------------------- dedicated dialogue
    def _build_voice_menu(self, parent_menu: QMenu) -> QMenu:
        vm = QMenu("鲸鲸的声音与音色", parent_menu)
        vm.setFont(QFont(self._pick_font_family(), 10))
        voice = self.voice
        if voice is None:
            a = vm.addAction("语音服务未启用")
            a.setEnabled(False)
            return vm
        for key, spec in PRESETS.items():
            act = vm.addAction(spec["label"])
            act.setCheckable(True)
            act.setChecked(key == voice.preset)
            act.triggered.connect(lambda _=False, k=key: self._choose_voice_preset(k))
        vm.addSeparator()
        preview = vm.addAction("试听当前音色")
        preview.triggered.connect(lambda: self.voice and self.voice.preview())
        stop = vm.addAction("让她先别说话")
        stop.triggered.connect(lambda: self.voice and self.voice.stop())
        samples = vm.addAction("打开音色试听样例目录")
        samples.triggered.connect(lambda: self._open_external_async("file", self.base_dir / "voice_samples"))
        return vm

    def _toggle_voice(self) -> None:
        if self.voice is None:
            return
        self.voice.set_enabled(not self.voice.enabled)
        now = _now()
        msg = "好呀，我开口说话啦～" if self.voice.enabled else "好，我先安静陪着你～"
        if self.voice.enabled:
            self._wake_note_spoken(msg)
            self.voice.speak(msg)
        self.engine.set_bubble(msg, now, duration=4.0, force=True)
        if self._voice_panel is not None:
            self._voice_panel.refresh()
        tr = getattr(self, "_tray_voice_toggle", None)
        if tr is not None:
            tr.setText("自动朗读：已开启（点击关闭）" if self.voice.enabled else "自动朗读：已关闭（点击开启）")

    # ------------------------------------------------------- proactive interaction switch
    def _proactive_enabled(self) -> bool:
        """主动交互总开关（启动时读 config，之后以 runtime/proactive_config.json 为准，按 mtime 缓存）。"""
        path = self.runtime_dir / "proactive_config.json"
        try:
            st = path.stat()
            key = (st.st_mtime_ns, st.st_size)
        except OSError:
            key = None
        cache = getattr(self, "_proactive_gate_cache", None)
        if isinstance(cache, tuple) and len(cache) == 2 and cache[0] == key:
            return bool(cache[1])
        try:
            enabled = bool(is_proactive_enabled(self.base_dir, self.config))
        except Exception:
            enabled = True
        self._proactive_gate_cache = (key, enabled)
        return enabled

    def _proactive_skip_reason(self) -> str:
        """返回此刻不该主动打扰的原因：proactive_off / quiet_hours；空串表示允许主动交互。"""
        if not self._proactive_enabled():
            return "proactive_off"
        try:
            st = proactive_state(self.base_dir, self.config)
            if st.get("quietNow") and bool((st.get("quietHours") or {}).get("enabled", True)):
                return "quiet_hours"
        except Exception:
            return ""
        return ""

    def _proactive_allowed(self) -> bool:
        return not bool(self._proactive_skip_reason())

    def _sync_proactive_menu_labels(self) -> None:
        try:
            st = proactive_state(self.base_dir, self.config)
        except Exception:
            st = {"enabled": self._proactive_enabled(), "quietHours": {"enabled": True, "start": "23:00", "end": "07:30"}, "quietNow": False}
        enabled = bool(st.get("enabled", self._proactive_enabled()))
        qh = st.get("quietHours") or {}
        quiet_enabled = bool(qh.get("enabled", True))
        quiet_now = bool(st.get("quietNow", False))
        window = f"{qh.get('start', '23:00')}–{qh.get('end', '07:30')}"
        self._proactive_ui_state = st
        action = getattr(self, "_tray_proactive_action", None)
        if action is not None:
            try:
                action.setChecked(enabled)
                if not enabled:
                    label = "主动交互：已关闭（不主动说话/冒泡）"
                elif quiet_now:
                    label = f"主动交互：已开启 · 夜间自动安静中（{window}）"
                else:
                    label = "主动交互：已开启（会主动说话/冒泡）"
                action.setText(label)
            except Exception:
                pass
        qaction = getattr(self, "_tray_quiet_hours_action", None)
        if qaction is not None:
            try:
                qaction.setChecked(quiet_enabled)
                qaction.setText(f"夜间自动安静（{window}）：{'已开启' if quiet_enabled else '已关闭'}")
            except Exception:
                pass

    def _apply_proactive_off_effects(self) -> None:
        """关闭主动交互时：清空排队中的主动提醒，并停下正在播报的主动语音（不打断用户发起的对话）。"""
        try:
            pending = getattr(self, "_pending_watchman_events", None)
            if pending:
                pending.clear()
        except Exception:
            pass
        try:
            if (
                self.voice is not None
                and self._voice_is_speaking()
                and not getattr(self, "_chat_busy", False)
                and not getattr(self, "_voice_session_active", False)
            ):
                self.voice.stop()
        except Exception:
            log.debug("stop proactive voice failed", exc_info=True)

    def _sync_proactive_gate(self) -> bool:
        """让引擎/托盘菜单/待报队列与持久化开关 + 夜间安静时段保持一致；跨进程改了文件下一 tick 生效。"""
        try:
            st = proactive_state(self.base_dir, self.config)
            master = bool(st.get("enabled", True))
            allowed = bool(st.get("effectiveEnabled", master))
        except Exception:
            master = self._proactive_enabled()
            allowed = master
            st = {"enabled": master, "effectiveEnabled": allowed, "quietNow": False}
        try:
            if getattr(self, "engine", None) is not None:
                self.engine.autonomous_bubbles_enabled = allowed
        except Exception:
            pass
        prev = getattr(self, "_proactive_last_active", None)
        if prev is not None and prev != allowed:
            if not allowed:
                self._apply_proactive_off_effects()
            log.info(
                "proactive interaction gate changed -> %s (master=%s, quiet_hours=%s)",
                allowed, master, bool(st.get("quietNow", False)),
            )
        self._proactive_last_active = allowed
        self._sync_proactive_menu_labels()
        return allowed

    def _set_proactive_enabled(self, enabled: bool, *, announce: bool = True, source: str = "local") -> bool:
        enabled = bool(enabled)
        prev = self._proactive_enabled()
        try:
            set_proactive_enabled(self.base_dir, enabled, source=source, config=self.config)
        except Exception:
            log.exception("save proactive switch failed")
            return False
        self._proactive_gate_cache = None
        try:
            st = proactive_state(self.base_dir, self.config)
        except Exception:
            st = {"enabled": enabled, "effectiveEnabled": enabled, "quietNow": False, "quietHours": {"enabled": True, "start": "23:00", "end": "07:30"}}
        allowed = bool(st.get("effectiveEnabled", enabled))
        if not allowed:
            self._apply_proactive_off_effects()
        self._proactive_last_active = allowed
        self._sync_proactive_gate()
        try:
            self._log_activity(
                "settings", "toggle",
                ("开启" if enabled else "关闭") + "主动交互",
                ("恢复主动说话/冒泡提醒" if allowed else f"现在处于夜间自动安静时段（{((st.get('quietHours') or {}).get('start') or '23:00')}–{((st.get('quietHours') or {}).get('end') or '07:30')}），暂不主动打扰") if enabled else "不再主动说话/冒泡；你找她时仍会正常回应",
                status="ok", visibility="user", source=source,
            )
        except Exception:
            pass
        log.info("proactive interaction -> %s (effective=%s, source=%s)", enabled, allowed, source)
        if announce and not getattr(self, "_closing", False) and not getattr(self, "_snapshot_path", None) and prev != enabled:
            try:
                now = _now()
                qh = st.get("quietHours") or {}
                window = f"{qh.get('start', '23:00')}–{qh.get('end', '07:30')}"
                if not enabled:
                    msg = "好，我先不主动说话、不主动冒泡啦，你好好休息～叫我我还是会应。"
                elif not allowed:
                    msg = f"好呀，我把主动交互打开啦～不过现在是夜间自动安静时段（{window}），我会先安安静静的，你直接叫我才应～"
                else:
                    msg = "好呀，我又可以主动陪你说话、提醒你啦～"
                self.engine.set_bubble(msg, now, duration=4.5, force=True)
            except Exception:
                pass
        return True

    def _toggle_proactive(self) -> None:
        self._set_proactive_enabled(not self._proactive_enabled(), announce=True, source="local")

    def _set_proactive_quiet_hours(self, enabled: bool, *, announce: bool = True, source: str = "local") -> bool:
        try:
            st = set_quiet_hours(self.base_dir, enabled=bool(enabled), source=source, config=self.config)
        except Exception:
            log.exception("save quiet hours failed")
            return False
        self._proactive_gate_cache = None
        self._sync_proactive_gate()
        qh = st.get("quietHours") or {}
        window = f"{qh.get('start', '23:00')}–{qh.get('end', '07:30')}"
        try:
            self._log_activity(
                "settings", "toggle",
                ("开启" if enabled else "关闭") + "夜间自动安静",
                f"每天 {window} 自动不主动说话/冒泡；你直接找她仍会正常回应" if enabled else "夜间按主动交互总开关执行",
                status="ok", visibility="user", source=source,
            )
        except Exception:
            pass
        log.info("proactive quiet hours -> %s (%s, source=%s)", bool(enabled), window, source)
        if announce and not getattr(self, "_closing", False) and not getattr(self, "_snapshot_path", None):
            try:
                now = _now()
                msg = f"好，我记住了：每天 {window} 我会自动安静，不主动说话打扰你～" if enabled else "好，夜间自动安静先关掉啦。"
                self.engine.set_bubble(msg, now, duration=4.5, force=True)
            except Exception:
                pass
        return True

    def _toggle_proactive_quiet_hours(self) -> None:
        try:
            qh = (proactive_state(self.base_dir, self.config).get("quietHours") or {})
        except Exception:
            qh = {}
        self._set_proactive_quiet_hours(not bool(qh.get("enabled", True)), announce=True, source="local")

    # ----------------------------------------------- DSH task completion voice switch
    def _task_voice_state(self, *, fresh: bool = False) -> dict:
        """DSH 任务完成语音开关状态（runtime/task_voice_config.json，按 mtime 缓存）。"""
        path = self.runtime_dir / "task_voice_config.json"
        try:
            st = path.stat()
            key = (st.st_mtime_ns, st.st_size)
        except OSError:
            key = None
        cache = getattr(self, "_task_voice_gate_cache", None)
        if not fresh and isinstance(cache, tuple) and len(cache) == 2 and cache[0] == key:
            return dict(cache[1])
        try:
            state = get_task_voice_state(self.base_dir, self.config)
        except Exception:
            state = {"ok": True, "dshVoiceEnabled": True, "updatedAt": None, "updatedBy": "", "source": "config"}
        self._task_voice_gate_cache = (key, state)
        return dict(state)

    def _dsh_task_voice_enabled(self) -> bool:
        return bool(self._task_voice_state().get("dshVoiceEnabled", True))

    def _sync_task_voice_menu_labels(self) -> None:
        enabled = self._dsh_task_voice_enabled()
        action = getattr(self, "_tray_dsh_voice_action", None)
        if action is not None:
            try:
                action.setChecked(enabled)
                action.setText("DSH 任务完成语音播报：已开启（独立于自动朗读）" if enabled else "DSH 任务完成语音播报：已关闭")
            except Exception:
                pass

    def _set_dsh_task_voice_enabled(self, enabled: bool, *, announce: bool = True, source: str = "local") -> bool:
        try:
            st = set_dsh_task_voice_enabled(self.base_dir, bool(enabled), source=source, config=self.config)
        except Exception:
            log.exception("save DSH task voice switch failed")
            return False
        self._task_voice_gate_cache = None
        self._sync_task_voice_menu_labels()
        try:
            self._log_activity(
                "settings", "toggle",
                ("开启" if enabled else "关闭") + "DSH 任务完成语音播报",
                "DSH 任务完成后用语音说一句（独立于自动朗读；仍遵守主动交互总开关和夜间自动安静）" if enabled else "DSH 任务完成后只冒泡提示，不播报语音",
                status="ok", visibility="user", source=source,
            )
        except Exception:
            pass
        log.info("DSH task completion voice -> %s (source=%s)", bool(enabled), source)
        if announce and not getattr(self, "_closing", False) and not getattr(self, "_snapshot_path", None):
            try:
                now = _now()
                if not enabled:
                    msg = "好，DSH 任务完成后我只冒泡，不播报语音啦～"
                elif not self._proactive_enabled():
                    msg = "好，DSH 任务完成语音播报已开启～不过主动交互总开关现在关着，暂时还不会出声；想听的话把主动交互一起打开就好。"
                else:
                    try:
                        quiet_now = bool(proactive_state(self.base_dir, self.config).get("quietNow"))
                    except Exception:
                        quiet_now = False
                    if quiet_now:
                        qh = (proactive_state(self.base_dir, self.config).get("quietHours") or {})
                        window = f"{qh.get('start', '23:00')}–{qh.get('end', '07:30')}"
                        msg = f"好，DSH 任务完成语音播报已开启～现在夜间自动安静中，等 {window} 结束后的任务完成再播报给你。"
                    else:
                        msg = "好，DSH 任务完成后我会用语音告诉你啦～（独立于自动朗读，仍遵守主动交互和夜间安静）"
                self.engine.set_bubble(msg, now, duration=5.5, force=True)
            except Exception:
                pass
        return True

    def _toggle_dsh_task_voice(self) -> None:
        self._set_dsh_task_voice_enabled(not self._dsh_task_voice_enabled(), announce=True, source="local")

    def _choose_voice_preset(self, key: str) -> None:
        if self.voice is None:
            return
        spec = PRESETS.get(key, {})
        if spec.get("engine") == "breeze" and not self.voice.has_breeze_key():
            self._open_voice_panel()
            if self._voice_panel is not None:
                self._voice_panel._apply_dafeiyu()
            return
        if not self.voice.set_preset(key):
            return
        if self._voice_panel is not None:
            self._voice_panel.refresh()
        now = _now()
        self.engine.set_bubble("已换好新音色～想听可以点“试听当前音色”", now, duration=5.0, force=True)

    def _open_voice_panel(self) -> None:
        if self.voice is None:
            return
        if self._voice_panel is None:
            # 保持独立顶层窗口（不 parent 到无焦点的透明置顶桌宠窗口，否则 Windows
            # 上会出现窗口可见但全部子控件收不到鼠标的怪症）。
            self._voice_panel = VoiceTunePanel(self.base_dir, self.voice, parent=None)
            self._sync_panel_pin(self._voice_panel)
        self._voice_panel.open_near(self.frameGeometry())
        if self._always_on_top:
            PetWindow._native_topmost(self._voice_panel, True)

    def _speak_manual(self, text: str) -> None:
        """点聊天气泡旁的“朗读”：即使自动朗读关闭也只读这一句。"""
        if self.voice is None:
            return
        self._wake_note_spoken(str(text or ""))
        self.voice.speak(str(text or ""), force=True)

    def _init_chat_ui(self) -> None:
        if self._chat_panel is not None:
            return
        if not bool(self.config.get("dialogue", {}).get("enabled", True)):
            return
        self._chat_bridge = ChatBridge(self.base_dir, self.config)
        self._chat_panel = PetChatPanel(self.base_dir, self.config, self._chat_bridge)
        self._chat_panel.userSent.connect(self._on_chat_user_sent)
        self._chat_panel.replyReady.connect(self._on_chat_reply)
        self._chat_panel.busyChanged.connect(self._on_chat_busy)
        self._chat_panel.panelClosed.connect(self._on_chat_panel_closed)
        self._chat_panel.speakRequested.connect(self._speak_manual)
        self._chat_panel.voiceSettingsRequested.connect(self._open_voice_panel)
        self._chat_panel.dogVisionRequested.connect(self._open_dog_panel)
        self._chat_panel.ackReady.connect(self._on_chat_ack)
        self._chat_panel.answerChosen.connect(self._on_answer_chosen)
        self._chat_panel.stopRequested.connect(self._on_stop_requested)
        self._chat_panel.voiceInputStarted.connect(self._on_voice_input_started)
        self._chat_panel.questionAsked.connect(self._on_question_asked)
        self._chat_panel.questionClosed.connect(self._on_question_closed)
        self._chat_panel.interjectionQueued.connect(self._on_interjection_queued)
        self._chat_panel.progressSaid.connect(self._on_progress_said)
        self._chat_panel.voiceWake.connect(self._on_voice_wake)
        self._chat_panel.voiceWakeCommand.connect(self._on_voice_wake_command)
        self._chat_panel.voiceWakeCancelled.connect(self._on_voice_wake_cancelled)
        self._chat_panel.voiceWakeNotice.connect(self._on_voice_wake_notice)
        self._chat_panel.voiceWakeState.connect(self._on_voice_wake_state)
        self._sync_wake_menu_labels()
        self._chat_dock = PetDockInput()
        self._sync_panel_pin(self._chat_panel)
        self._sync_panel_pin(self._chat_dock)
        self._chat_dock.anchor_to(self.frameGeometry())
        self._chat_dock.submitted.connect(self._on_dock_submit)
        self._chat_dock.openRequested.connect(lambda: self._open_chat_panel(False))

    def _load_ui_pref(self) -> None:
        try:
            pref = json.loads(self.ui_pref_path.read_text(encoding="utf-8-sig"))
            if isinstance(pref, dict):
                self._input_pinned = bool(pref.get("inputPinned", False))
        except Exception:
            pass

    def _save_ui_pref(self) -> None:
        try:
            self.runtime_dir.mkdir(parents=True, exist_ok=True)
            pref = {"inputPinned": bool(self._input_pinned), "alwaysOnTop": bool(self._always_on_top)}
            self.ui_pref_path.write_text(json.dumps(pref, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            log.debug("save ui pref failed", exc_info=True)

    # ------------------------------------------------------- window pin / tray
    @staticmethod
    def _native_topmost(widget, enabled: bool) -> None:
        """Windows 真置顶：SetWindowPos(HWND_TOPMOST) 比仅靠 Qt 标志更可靠。"""
        if os.name != "nt" or widget is None:
            return
        try:
            hwnd = int(widget.winId())
            if hwnd:
                flags = 0x0001 | 0x0002 | 0x0010  # SWP_NOSIZE | SWP_NOMOVE | SWP_NOACTIVATE
                ctypes.windll.user32.SetWindowPos(hwnd, -1 if enabled else -2, 0, 0, 0, 0, flags)
        except Exception:
            log.debug("native topmost failed", exc_info=True)

    def _set_widget_pinned(self, widget, enabled: bool, *, refresh: bool = True) -> None:
        if widget is None:
            return
        try:
            was_visible = bool(widget.isVisible())
            widget.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, bool(enabled))
            if refresh and was_visible:
                widget.show()
                widget.raise_()
            PetWindow._native_topmost(widget, bool(enabled))
        except Exception:
            log.debug("set widget pinned failed", exc_info=True)

    def _sync_panel_pin(self, widget) -> None:
        if widget is None:
            return
        try:
            self._set_widget_pinned(widget, bool(self._always_on_top), refresh=False)
        except Exception:
            pass

    def _set_always_on_top(self, enabled: bool, *, save: bool = True, announce: bool = True) -> None:
        enabled = bool(enabled)
        changed = enabled != bool(self._always_on_top)
        self._always_on_top = enabled
        if save:
            self._save_ui_pref()
        try:
            was_visible = self.isVisible()
            self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, enabled)
            if was_visible:
                self.show()
            PetWindow._native_topmost(self, enabled)
            if was_visible:
                self.raise_()
            for panel in (self._chat_panel, self._chat_dock, self._voice_panel, self._dog_panel):
                if panel is not None:
                    self._set_widget_pinned(panel, enabled, refresh=True)
            action = getattr(self, "_tray_pin_action", None)
            if action is not None:
                action.setChecked(enabled)
                action.setText("窗口置顶：已开启（点击关闭）" if enabled else "窗口置顶：已关闭（点击开启）")
            if announce and changed and not self._snapshot_path:
                msg = "好呀，我把窗口钉在最上面啦～" if enabled else "好，我把窗口放下来，不再压着别的窗口～"
                self.engine.set_bubble(msg, _now(), duration=4.0, force=True)
            log.info("always_on_top -> %s", enabled)
        except Exception:
            log.exception("set always_on_top failed")
        self._write_window_state(force=True)

    def _toggle_always_on_top(self, *, announce: bool = True) -> None:
        self._set_always_on_top(not bool(self._always_on_top), announce=announce)

    def _write_window_state(self, *, force: bool = False) -> None:
        if getattr(self, "_snapshot_path", None):
            return
        now = time.time()
        if not force and now - float(getattr(self, "_last_window_state_write", 0.0)) < 0.7:
            return
        try:
            tray = getattr(self, "_tray", None)
            data = {
                "pid": os.getpid(),
                "visible": bool(self.isVisible()),
                "chatVisible": bool(self._chat_panel is not None and self._chat_panel.isVisible()),
                "dockVisible": bool(self._chat_dock is not None and self._chat_dock.isVisible()),
                "alwaysOnTop": bool(self._always_on_top),
                "proactiveEnabled": bool(self._proactive_enabled()),
                "trayAvailable": bool(tray is not None and tray.isVisible()),
                "lastCommandId": str(getattr(self, "_last_command_id", "") or ""),
                "lastCommand": str(getattr(self, "_last_command_name", "") or ""),
                "lastCommandError": str(getattr(self, "_last_command_error", "") or ""),
                "updatedAt": now,
            }
            text = json.dumps(data, ensure_ascii=False)
            self._last_window_state_write = now
            if text == getattr(self, "_last_window_state", ""):
                return
            self._last_window_state = text
            path = self.runtime_dir / "pet_window_state.json"
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
            tmp.write_text(text, encoding="utf-8")
            os.replace(tmp, path)
        except Exception:
            log.debug("write window state failed", exc_info=True)

    def _show_pet_window(self, open_chat: bool = False) -> None:
        if self._closing:
            return
        try:
            if not self.isVisible():
                self.show()
            if self._always_on_top:
                PetWindow._native_topmost(self, True)
            self.raise_()
            if self._input_pinned and not self._snapshot_path:
                self._show_chat_dock()
                if self._chat_dock is not None and self._always_on_top:
                    PetWindow._native_topmost(self._chat_dock, True)
            if open_chat:
                self._open_chat_panel(False)
            log.info("pet window shown always_on_top=%s", self._always_on_top)
        except Exception:
            log.exception("show pet window failed")
        self._write_window_state(force=True)

    def _hide_all_windows(self) -> None:
        self._hiding_to_tray = True
        try:
            if self._chat_panel is not None:
                try:
                    self._chat_panel.hide_panel()
                except Exception:
                    self._chat_panel.hide()
            if self._chat_dock is not None:
                self._chat_dock.hide()
            if self._voice_panel is not None:
                self._voice_panel.hide()
            if self._dog_panel is not None:
                try:
                    self._dog_panel.hide_panel()
                except Exception:
                    self._dog_panel.hide()
            self.hide()
        except Exception:
            log.exception("hide windows failed")
        finally:
            self._hiding_to_tray = False
        self._write_window_state(force=True)

    def hide_to_tray(self) -> None:
        self._hide_all_windows()
        try:
            tray = getattr(self, "_tray", None)
            if tray is not None and not getattr(self, "_tray_tip_shown", False):
                tray.showMessage("鲸鲸还在托盘里陪着你", "点一下任务栏通知区域的小鲸鱼，就能把她叫回来～", QSystemTrayIcon.MessageIcon.Information, 3500)
                self._tray_tip_shown = True
        except Exception:
            pass

    def _quit_everything(self) -> None:
        """托盘/菜单的彻底退出：同时停掉守护和对话服务，不再自动拉起；可由快捷方式/DSH 重新打开。"""
        try:
            def _pid_of(name: str) -> int:
                try:
                    return int((self.runtime_dir / name).read_text(encoding="utf-8-sig").strip())
                except Exception:
                    return 0

            def _kill(pid: int, *, tree: bool = False) -> None:
                if pid <= 0 or pid == os.getpid():
                    return
                try:
                    cmd = ["taskkill", "/PID", str(pid)] + (["/T"] if tree else []) + ["/F"]
                    subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=5,
                                   creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
                except Exception:
                    pass

            _kill(_pid_of("pet_daemon.pid"), tree=False)
            _kill(_pid_of("pet_chat.pid"), tree=True)
            for name in ("pet_daemon.pid", "pet_chat.pid", "pet_daemon.heartbeat"):
                try:
                    (self.runtime_dir / name).unlink(missing_ok=True)
                except Exception:
                    pass
        except Exception:
            log.exception("quit everything cleanup failed")
        self.close_pet()

    def _ensure_dock_space(self) -> None:
        """When the dock is pinned below the pet, nudge the pet upward just
        enough to keep the whole input bar on screen."""
        if not self._input_pinned or self._chat_dock is None or self._snapshot_path:
            return
        screen = QApplication.primaryScreen()
        avail = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)
        geo = self.frameGeometry()
        needed_bottom = geo.bottom() - 2 + self._chat_dock.height() + 8
        if needed_bottom > avail.bottom():
            shift = needed_bottom - avail.bottom()
            new_y = max(avail.top() + 8, geo.top() - shift)
            if new_y != geo.top():
                self.move(geo.x(), new_y)
                self._save_position()
        if geo.right() > avail.right() - 8 or geo.left() < avail.left() + 8:
            new_x = max(avail.left() + 8, min(geo.x(), avail.right() - geo.width() - 8))
            self.move(new_x, self.pos().y())
            self._save_position()

    def _show_chat_dock(self, *, force: bool = False) -> None:
        if self._chat_dock is not None and not self._closing and (self._input_pinned or force):
            self._ensure_dock_space()
            self._chat_dock.anchor_to(self.frameGeometry())
            if not self._snapshot_path:
                self._chat_dock.show()
                self._chat_dock.raise_()
                if self._always_on_top:
                    PetWindow._native_topmost(self._chat_dock, True)

    def _toggle_input_pinned(self) -> None:
        self._set_input_pinned(not self._input_pinned, save=True)

    def _set_input_pinned(self, pinned: bool, *, save: bool = True) -> None:
        self._input_pinned = bool(pinned)
        if save:
            self._save_ui_pref()
        self._init_chat_ui()
        if self._chat_dock is None:
            return
        if self._input_pinned:
            panel_open = self._chat_panel is not None and self._chat_panel.isVisible()
            if not panel_open and not self._snapshot_path:
                self._show_chat_dock(force=True)
        else:
            self._chat_dock.hide()

    def _position_chat_windows(self) -> None:
        rect = self.frameGeometry()
        if self._chat_dock is not None and self._chat_dock.isVisible():
            self._chat_dock.anchor_to(rect)
        if self._chat_panel is not None and self._chat_panel.isVisible():
            self._chat_panel.anchor_to(rect)

    def _open_chat_panel(self, memory: bool = False) -> None:
        if not self.isVisible():
            self._show_pet_window(False)
        self._init_chat_ui()
        if self._chat_panel is None:
            return
        if self._chat_dock is not None:
            self._chat_dock.hide()
        self._chat_panel.open_panel(self.frameGeometry(), memory=memory)
        self._set_widget_pinned(self._chat_panel, bool(self._always_on_top), refresh=True)
        if self._always_on_top:
            PetWindow._native_topmost(self._chat_panel, True)
        self._write_window_state(force=True)

    def _on_dock_submit(self, text: str) -> None:
        self._open_chat_panel(False)
        if self._chat_panel is not None:
            self._chat_panel.submit_text(text)

    def _on_chat_panel_closed(self) -> None:
        if not self._closing and not getattr(self, "_hiding_to_tray", False):
            self._show_chat_dock()
        self._write_window_state(force=True)

    def _on_chat_user_sent(self, text: str) -> None:
        # 主人发新消息就是打断：立刻停掉正在朗读的旧回复（不管是打字还是语音），
        # 别让上一题的回答在新消息发出后还继续说，等新回复生成完再开口。
        try:
            if self.voice is not None:
                self.voice.stop()
        except Exception:
            pass
        self._chat_busy = True
        self._chat_busy_seq += 1
        preview = text.strip().replace("\n", " ")
        if len(preview) > 18:
            preview = preview[:17] + "…"
        self._chat_busy_text = f"「{preview}」…让我认真想想"
        self.engine.set_bubble(self._chat_busy_text, _now(), duration=120.0, force=True)

    def _on_chat_busy(self, busy: bool) -> None:
        if not busy:
            self._chat_busy = False

    # ---------------------------------------------------- voice wake / natural talk
    def _wake_service(self):
        return getattr(self._chat_panel, "wake_word", None) if self._chat_panel is not None else None

    def _wake_note_spoken(self, text: str) -> None:
        """登记她刚说出口的 TTS 文本，唤醒耳朵用它丢弃延迟回声/自听残留。"""
        try:
            w = self._wake_service()
            if w is not None:
                w.note_spoken(str(text or ""))
        except Exception:
            pass

    def _wake_prompt_timeout(self) -> float:
        try:
            return float(self.config.get("voiceWake", {}).get("promptTimeoutSec", 20.0) or 20.0)
        except Exception:
            return 20.0

    def _wake_followup_timeout(self) -> float:
        try:
            wake_cfg = self.config.get("voiceWake", {}) or {}
            wait = wake_cfg.get("replyWaitSec")
            if wait is None:
                wait = max(60.0, float(wake_cfg.get("followupTimeoutSec", 60.0) or 60.0))
            return float(wait or 60.0)
        except Exception:
            return 60.0

    def _wake_reply_wait_timeout(self) -> float:
        try:
            return float(self.config.get("voiceWake", {}).get("replyWaitSec", 60.0) or 60.0)
        except Exception:
            return 60.0

    def _wake_word_enabled(self) -> bool:
        w = self._wake_service()
        return bool(w is not None and w.enabled)

    def _sync_wake_menu_labels(self) -> None:
        enabled = self._wake_word_enabled()
        action = getattr(self, "_tray_wake_action", None)
        if action is not None:
            try:
                action.setChecked(enabled)
                action.setText("语音唤醒：已开启（喊「欧鲸鲸」）" if enabled else "语音唤醒：已关闭（点击开启）")
            except Exception:
                pass

    def _set_wake_word_enabled(self, enabled: bool, *, announce: bool = True) -> bool:
        w = self._wake_service()
        if w is None:
            return False
        enabled = bool(enabled)
        ok = bool(w.set_enabled(enabled))
        if enabled and not ok:
            # 打不开（没有麦克风/模型等）：恢复关闭状态，避免菜单显示已开启却其实没在听。
            try:
                w.enabled = False
                w._save_enabled()
            except Exception:
                pass
        self._sync_wake_menu_labels()
        if announce and not self._closing:
            now = _now()
            if enabled and ok:
                msg = "好呀，我会一直听着啦～叫我「欧鲸鲸」就行！"
                self.engine.set_bubble(msg, now, duration=5.0, force=True)
                if self.voice is not None and self.voice.enabled:
                    try:
                        w.set_voice_guard(True)
                        self._last_voice_speaking = True
                        self._wake_note_spoken("好呀，我会一直听着啦。叫我欧鲸鲸就行。")
                        self.voice.speak("好呀，我会一直听着啦。叫我欧鲸鲸就行。")
                    except Exception:
                        pass
            elif not enabled:
                msg = "好，我先不听唤醒词啦，想用再打开～（Alt+M 仍可以直接说话）"
                self.engine.set_bubble(msg, now, duration=5.0, force=True)
            else:
                self.engine.set_bubble("语音唤醒没能打开，检查一下麦克风或模型设置吧～", now, duration=6.0, force=True)
        return ok

    def _toggle_wake_word(self) -> None:
        self._set_wake_word_enabled(not self._wake_word_enabled(), announce=True)

    # ------------------------------------------------------------ eyes / embodied perception
    def _chat_api(self, method: str, path: str, payload: dict | None = None, timeout: float = 4.0) -> dict:
        data = None
        headers = {"Accept": "application/json"}
        if method == "POST":
            data = json.dumps(payload or {}, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json; charset=utf-8"
        req = urllib.request.Request("http://127.0.0.1:8793" + path, data=data, method=method, headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
        obj = json.loads(raw) if raw else {}
        return obj if isinstance(obj, dict) else {"ok": True, "result": obj}

    def _poll_eyes_async(self) -> None:
        if self._eyes_poll_inflight:
            return
        self._eyes_poll_inflight = True

        def _work() -> None:
            result = None
            try:
                result = self._chat_api("GET", "/api/eyes/state", timeout=2.5)
            except Exception:
                result = None
            finally:
                with self._eyes_poll_lock:
                    self._eyes_poll_result = result
                    self._eyes_poll_inflight = False

        try:
            threading.Thread(target=_work, name="whale-eyes-poll", daemon=True).start()
        except Exception:
            self._eyes_poll_inflight = False

    def _eyes_enabled(self) -> bool:
        st = getattr(self, "_eyes_state", None) or {}
        if isinstance(st, dict) and "enabled" in st:
            return bool(st.get("enabled"))
        try:
            return bool(((self.config.get("eyes") or {}).get("enabled", True)))
        except Exception:
            return True

    def _eyes_proactive(self) -> bool:
        st = getattr(self, "_eyes_state", None) or {}
        if isinstance(st, dict) and "proactive" in st:
            return bool(st.get("proactive"))
        try:
            return bool(((self.config.get("eyes") or {}).get("proactive", True)))
        except Exception:
            return True

    def _sync_eyes_menu_labels(self) -> None:
        enabled = self._eyes_enabled()
        action = getattr(self, "_tray_eyes_action", None)
        if action is not None:
            try:
                action.setChecked(enabled)
                action.setText(
                    "感官常驻观察：已开启（眼睛和耳朵都是我的感官）" if enabled
                    else "感官常驻观察：已关闭（点击睁开眼睛和耳朵）"
                )
            except Exception:
                pass

    def _on_eyes_state(self, data: dict) -> None:
        if not isinstance(data, dict) or data.get("ok") is False:
            return
        self._eyes_state = data
        self._sync_eyes_menu_labels()
        events = data.get("events") if isinstance(data.get("events"), list) else []
        current_ids: set[str] = set()
        for ev in events:
            if not isinstance(ev, dict):
                continue
            eid = str(ev.get("id") or "")
            if not eid:
                continue
            current_ids.add(eid)
            if not self._eyes_initialized:
                self._eyes_seen_events.add(eid)
                continue
            if eid in self._eyes_seen_events:
                continue
            self._eyes_seen_events.add(eid)
            self._maybe_proactive_eye_event(ev)
        # 清理已经滚出事件窗口的旧 id，避免集合无限增长
        self._eyes_seen_events &= current_ids
        self._eyes_initialized = True

    # ------------------------------------------------------- 活动账本 / 主动消息留痕
    def _log_activity(self, category: str, action: str, title: str, detail: str = "", *, status: str = "ok", visibility: str = "user", source: str = "", related_id: str = "", meta: dict | None = None) -> dict | None:
        """记入统一活动日志（runtime/activity/）。失败绝不影响桌宠运行。"""
        try:
            lg = getattr(self, "activity", None)
            if lg is None:
                return None
            return lg.record(category, action, title, detail, status=status, visibility=visibility, source=source, related_id=related_id, meta=meta or {})
        except Exception:
            log.debug("activity log failed", exc_info=True)
            return None

    def _on_engine_bubble(self, text: str, info: dict | None = None) -> None:
        """桌宠引擎每次真正显示了新气泡都记一笔（含自己玩时的小嘀咕，不再只是闪一下就消失）。"""
        try:
            meta = dict(info or {})
            raw_src = str(meta.get("source") or "pet")
            if raw_src.startswith("autonomous"):
                src = "autonomous"
                title = "桌宠气泡 · 自己玩时的小嘀咕"
            elif raw_src == "host":
                src = "host"
                title = "桌宠气泡 · 来自 DSH 会话状态"
            else:
                src = raw_src or "pet"
                title = "桌宠气泡"
            self._log_activity("bubble", "show", title, str(text or ""), status="shown", visibility="ambient", source=src, meta=meta)
        except Exception:
            log.debug("bubble activity log failed", exc_info=True)

    def _on_voice_spoken(self, text: str, forced: bool = False) -> None:
        """VoiceService 真正开始朗读/合成时调用：把完整朗读文本写进活动日志，方便核对。"""
        self._log_activity(
            "voice",
            "speak",
            "语音朗读 · 手动点读/试听" if forced else "语音朗读",
            str(text or ""),
            status="requested",
            visibility="ambient",
            source="manual" if forced else "auto",
            meta={"forced": bool(forced)},
        )

    @staticmethod
    def _proactive_title(source_key: str) -> str:
        return {
            "watchman": "值班员提醒",
            "login_guard": "登录小管家提醒",
            "hearing": "耳朵听到的动静",
            "screen": "同桌鲸鲸想说的话",
            "modes": "鲸鲸模式提醒",
            "play": "鲸鲸玩伴提醒",
            "minutes": "陪看/会议小记提醒",
            "senses": "感官留意",
        }.get(source_key, "主动提醒")

    def _trace_proactive_decision(self, ev: dict, source_key: str, status: str, reason: str, extra: dict | None = None) -> None:
        """记录一次主动提醒的决策（排队/未播报及原因）；同一事件同一原因只记一次，避免刷屏。"""
        try:
            eid = str(ev.get("id") or "")
            dedupe = f"{eid}|{status}|{reason}"
            seen = getattr(self, "_proactive_trace_seen", None)
            if seen is None:
                seen = set()
                try:
                    self._proactive_trace_seen = seen
                except Exception:
                    pass
            if dedupe in seen:
                return
            seen.add(dedupe)
            if len(seen) > 800:
                seen.clear()
            remark = str(ev.get("remark") or ev.get("text") or "").strip()
            meta = {
                "eventId": eid,
                "eventType": str(ev.get("type") or ""),
                "rawSource": str(ev.get("source") or ev.get("cameraId") or ""),
                "cameraLabel": str(ev.get("cameraLabel") or ""),
                "priority": str(ev.get("priority") or ""),
                "reason": reason,
                "reasonLabel": PROACTIVE_REASON_LABELS.get(reason, reason),
                **(extra or {}),
            }
            title = f"{self._proactive_title(source_key)} · " + ("已排队，等空闲补报" if status == "queued" else "这次没有播报")
            self._log_activity("proactive", "decision", title, f"{remark}（原因：{PROACTIVE_REASON_LABELS.get(reason, reason)}）" if remark else PROACTIVE_REASON_LABELS.get(reason, reason), status=status, visibility="activity", source=source_key, related_id=eid, meta=meta)
        except Exception:
            log.debug("proactive decision trace failed", exc_info=True)

    def _queue_pending_proactive(self, payload: dict) -> None:
        """本地聊天服务暂时不可用时，把主动消息排队，等服务回来补记到消息/记忆，避免漏账。"""
        try:
            path = getattr(self, "_pending_proactive_path", None)
            if path is None:
                return
            lock = getattr(self, "_pending_proactive_lock", None)
            ctx = lock if lock is not None else threading.Lock()
            with ctx:
                path.parent.mkdir(parents=True, exist_ok=True)
                with path.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(payload, ensure_ascii=False) + "\n")
        except Exception:
            log.debug("queue pending proactive failed", exc_info=True)

    def _record_proactive_message(self, remark: str, *, source_key: str, ev: dict, emotion: str = "", reason: str = "delivered") -> dict:
        """把真正播报的主动消息写进共享对话历史 + 记忆（经本地聊天服务）。"""
        payload = {
            "text": remark,
            "source": source_key,
            "trigger": str(ev.get("type") or ""),
            "emotion": str(emotion or ""),
            "eventId": str(ev.get("id") or ""),
            "reason": reason,
            "title": f"她主动对你说 · {source_label(source_key)}",
            "meta": {
                "cameraLabel": str(ev.get("cameraLabel") or ""),
                "rawSource": str(ev.get("source") or ev.get("cameraId") or ""),
                "eventType": str(ev.get("type") or ""),
                "priority": str(ev.get("priority") or ""),
            },
        }
        try:
            res = self._chat_api("POST", "/api/proactive/say", payload, timeout=3.0)
            if isinstance(res, dict) and res.get("ok"):
                return res
            log.warning("proactive say not recorded: %s", str((res or {}).get("error") or res)[:100])
        except Exception as exc:
            log.warning("proactive say post failed: %s", str(exc)[:100])
        self._queue_pending_proactive(payload)
        self._log_activity("proactive", "say_queued", f"{self._proactive_title(source_key)} · 已播报，消息记录待补记", remark, status="queued", visibility="message", source=source_key, related_id=str(ev.get("id") or ""), meta={"reason": "queued_for_retry", "reasonLabel": PROACTIVE_REASON_LABELS.get("queued_for_retry", "")})
        return {"ok": False, "queued": True}

    def _flush_pending_proactive(self) -> None:
        """每几秒尝试把排队的主动消息补记进历史/记忆。"""
        try:
            path = getattr(self, "_pending_proactive_path", None)
            if path is None or not path.exists():
                return
            now = _now()
            if now - float(getattr(self, "_last_pending_flush", 0.0) or 0.0) < 4.0:
                return
            lock = getattr(self, "_pending_proactive_lock", None)
            ctx = lock if lock is not None else threading.Lock()
            with ctx:
                try:
                    lines = [ln for ln in path.read_text(encoding="utf-8").splitlines() if ln.strip()]
                except Exception:
                    return
                if not lines:
                    try:
                        path.unlink(missing_ok=True)
                    except Exception:
                        pass
                    return
                self._last_pending_flush = now
                remaining: list[str] = []
                for i, line in enumerate(lines):
                    try:
                        payload = json.loads(line)
                    except Exception:
                        continue  # 丢弃损坏行
                    try:
                        res = self._chat_api("POST", "/api/proactive/say", payload, timeout=2.0)
                    except Exception:
                        res = {}
                    if isinstance(res, dict) and res.get("ok"):
                        continue
                    remaining = lines[i:]
                    break
                tmp = path.with_suffix(".tmp")
                if remaining:
                    tmp.write_text("\n".join(remaining) + "\n", encoding="utf-8")
                    os.replace(tmp, path)
                else:
                    try:
                        path.unlink(missing_ok=True)
                    except Exception:
                        pass
        except Exception:
            log.debug("flush pending proactive failed", exc_info=True)

    def _maybe_proactive_eye_event(self, ev: dict) -> None:
        try:
            if self._closing or not self._eyes_proactive():
                return
            if str(ev.get("priority") or "") != "high":
                return
            now = _now()
            try:
                created = float(ev.get("createdAt") or 0.0)
            except Exception:
                created = 0.0
            source = str(ev.get("cameraId") or ev.get("source") or "")
            etype = str(ev.get("type") or "")
            eid = str(ev.get("id") or "")
            remark = str(ev.get("remark") or "咦，我眼睛看到画面里有新变化～").strip()
            is_watchman = bool(source in ("watchman", "dsh", "watchman_dsh") or etype.startswith(("job_", "batch_", "dsh_task_")))
            is_dsh_task = bool(is_watchman and etype in ("dsh_task_finished", "dsh_task_failed"))
            is_login = bool(source == "login_guard" or etype in ("login_required", "verification_required"))
            is_hearing = bool(source == "hearing" or etype == "loud_sound")
            is_modes = bool(source == "modes" or etype in ("mode_changed", "timer_done", "focus_break", "sleep_reminder", "kitchen_alert", "away_alert"))
            is_play = bool(source == "play" or etype in ("exercise_start", "exercise_done", "quiz_answered", "draw_guess_solved"))
            is_screen = bool(source == "screen" or etype == "screen_notice")
            is_minutes = bool(source == "minutes" or etype.startswith("minutes_"))
            if is_watchman:
                source_key = "watchman"
            elif is_login:
                source_key = "login_guard"
            elif is_hearing:
                source_key = "hearing"
            elif is_screen:
                source_key = "screen"
            elif is_modes:
                source_key = "modes"
            elif is_play:
                source_key = "play"
            elif is_minutes:
                source_key = "minutes"
            else:
                source_key = "senses"

            def trace(status: str, reason: str, extra: dict | None = None) -> None:
                fn = getattr(self, "_trace_proactive_decision", None)
                if callable(fn):
                    try:
                        fn(ev, source_key, status, reason, extra or {})
                    except Exception:
                        pass

            # 主动交互总开关 / 夜间自动安静：任何来源（值班员、登录小管家、模式/计时器、感官、屏幕、玩伴、小记）
            # 都不主动冒泡或语音；你直接找她说话/点按钮的操作仍然正常回应。
            skip_fn = getattr(self, "_proactive_skip_reason", None)
            skip_reason = ""
            if callable(skip_fn):
                try:
                    skip_reason = str(skip_fn() or "")
                except Exception:
                    skip_reason = ""
            if skip_reason:
                trace("skipped", skip_reason)
                return

            # 安静型模式（专注/电影/睡前/看家）下，不主动播报普通感官、屏幕、玩伴事件；
            # 但值班员、登录提醒和模式本身的事件（睡眠提醒/计时器/厨房/看家）仍然送达。
            try:
                _mode_ctx = ((getattr(self, "_eyes_state", None) or {}).get("modes") or {})
                _quiet_mode = bool(_mode_ctx.get("quiet"))
            except Exception:
                _quiet_mode = False
            if _quiet_mode and not (is_watchman or is_login or is_modes or is_minutes):
                trace("skipped", "quiet_mode")
                return
            if is_watchman and not bool(((self.config.get("watchman") or {}).get("proactive", True))):
                trace("skipped", "watchman_proactive_off")
                return
            if is_login and not bool(((self.config.get("loginGuard") or {}).get("proactive", True))):
                trace("skipped", "login_proactive_off")
                return
            if is_screen and not bool(((self.config.get("screen") or {}).get("proactive", True))):
                trace("skipped", "screen_proactive_off")
                return
            pending = getattr(self, "_pending_watchman_events", None)
            if pending is None:
                pending = []
                self._pending_watchman_events = pending
            queueable = bool(is_watchman or is_modes or is_play or is_minutes)
            if queueable:
                # 任务完成/失败汇报很重要：忙或正在语音时先排队，最多保留 15 分钟，空闲后补报一次
                ttl = 900.0 if is_watchman else (300.0 if is_modes else (600.0 if is_minutes else 90.0))
                if created < self._eyes_start_at - 3.0 or now - created > ttl:
                    trace("skipped", "expired", {"ttlSec": ttl, "ageSec": round(now - created, 1)})
                    return
                if eid and not any(str(x.get("id") or "") == eid for x in pending):
                    pending.append(dict(ev))
                    pending[:] = pending[-15:]
                pending[:] = [x for x in pending if now - float(x.get("createdAt") or 0.0) <= 900.0]
            else:
                _ttl = 60.0 if is_screen else 25.0
                if created < self._eyes_start_at - 3.0 or now - created > _ttl:
                    trace("skipped", "expired", {"ttlSec": _ttl, "ageSec": round(now - created, 1)})
                    return
            if is_hearing:
                cooldown = 40.0
            elif is_watchman:
                cooldown = 25.0
            elif is_login:
                cooldown = 60.0
            elif is_modes:
                cooldown = 8.0
            elif is_play:
                cooldown = 8.0
            elif is_screen:
                cooldown = 60.0
            elif is_minutes:
                cooldown = 10.0
            else:
                cooldown = float(((self.config.get("eyes") or {}).get("proactiveCooldownSec", 180) or 180))
            effective_cooldown = max(6.0 if (is_modes or is_play or is_minutes) else 20.0, cooldown)
            if now - self._last_proactive_eye_at < effective_cooldown:
                trace("skipped", "cooldown", {"remainingSec": round(max(0.0, effective_cooldown - (now - self._last_proactive_eye_at)), 1)})
                return
            block_reason = ""
            if self._chat_busy:
                block_reason = "busy"
            elif self._voice_is_speaking():
                block_reason = "voice_speaking"
            elif self._voice_session_active:
                block_reason = "voice_session"
            elif not self.isVisible():
                block_reason = "hidden"
            if block_reason:
                queued_ok = bool(queueable and eid and any(str(x.get("id") or "") == eid for x in pending))
                trace("queued" if queued_ok else "skipped", block_reason, {"queued": queued_ok})
                return
            if not remark:
                trace("skipped", "empty_remark")
                return
            self._last_proactive_eye_at = now
            self.engine.set_bubble(remark, now, duration=6.0, force=True)
            emotion = ""
            try:
                if is_hearing:
                    emotion = "surprised"
                elif is_watchman:
                    emotion = "sad" if etype in ("job_failed", "batch_failed", "dsh_task_failed") else "happy"
                elif is_login:
                    emotion = ""
                elif is_modes or is_play or is_screen:
                    emotion = str(ev.get("emotion") or ("happy" if is_play else "surprised" if is_screen else ""))
                elif is_minutes:
                    emotion = "happy"
                else:
                    emotion = "happy"
                if emotion in ("happy", "sleepy", "angry", "surprised", "confused", "proud", "sad", "excited", "shy", "teary", "love", "dizzy", "wink"):
                    self.engine._trigger_emotion(emotion, now, force=True)
            except Exception:
                pass
            # 先落进消息历史 + 独立记忆 + 活动账本（此前这里只冒泡/朗读，历史里查不到）。
            record_fn = getattr(self, "_record_proactive_message", None)
            if callable(record_fn):
                try:
                    record_fn(remark, source_key=source_key, ev=ev, emotion=emotion if emotion in ("happy", "sleepy", "angry", "surprised", "confused", "proud", "sad", "excited", "shy", "teary", "love", "dizzy", "wink") else "", reason="delivered")
                except Exception:
                    log.debug("record proactive message failed", exc_info=True)
            # DSH 任务完成播报有独立开关：开启时即使「自动朗读」关着也强制朗读这一条；
            # 关闭时即使「自动朗读」开着也不读这一条（仍冒泡并落历史）。其它事件沿用自动朗读。
            speak_force: bool | None = None
            if self.voice is not None:
                if is_dsh_task:
                    tv_fn = getattr(self, "_dsh_task_voice_enabled", None)
                    task_voice_on = bool(tv_fn()) if callable(tv_fn) else True
                    if task_voice_on:
                        speak_force = not bool(self.voice.enabled)
                elif self.voice.enabled:
                    speak_force = False
            if speak_force is not None:
                try:
                    w = self._wake_service()
                    if w is not None:
                        w.set_voice_guard(True)
                        self._last_voice_speaking = True
                    self._wake_note_spoken(remark)
                    if speak_force:
                        self.voice.speak(remark, force=True)
                    else:
                        self.voice.speak(remark)
                except Exception as exc:
                    log.debug("eyes proactive voice failed", exc_info=True)
                    log_fn = getattr(self, "_log_activity", None)
                    if callable(log_fn):
                        try:
                            log_fn("voice", "speak_failed", f"{self._proactive_title(source_key)} · 朗读失败", f"{remark}（{type(exc).__name__}: {str(exc)[:100]}）", status="error", visibility="ambient", source=source_key, related_id=eid)
                        except Exception:
                            pass
            if queueable and pending:
                pending[:] = [x for x in pending if not eid or str(x.get("id") or "") != eid]
        except Exception:
            log.debug("eyes proactive event failed", exc_info=True)

    def _retry_pending_watchman_events(self) -> None:
        """每 tick 尝试补报排队中的任务值班员通知（忙/语音对话/冷却结束后送达一次）。"""
        try:
            allowed_fn = getattr(self, "_proactive_allowed", None)
            if callable(allowed_fn) and not allowed_fn():
                pending0 = getattr(self, "_pending_watchman_events", None)
                if pending0:
                    pending0.clear()
                return
            flush = getattr(self, "_flush_pending_proactive", None)
            if callable(flush):
                try:
                    flush()
                except Exception:
                    pass
            pending = getattr(self, "_pending_watchman_events", None)
            if not pending:
                return
            now = _now()
            pending[:] = [x for x in pending if now - float(x.get("createdAt") or 0.0) <= 900.0]
            for ev in list(pending):
                self._maybe_proactive_eye_event(ev)
        except Exception:
            log.debug("retry pending watchman events failed", exc_info=True)

    def _set_eyes_enabled(self, enabled: bool, *, announce: bool = True) -> bool:
        enabled = bool(enabled)
        ok = False
        data = None
        try:
            data = self._chat_api("POST", "/api/eyes/toggle", {"enabled": enabled}, timeout=4.0)
            ok = bool(data.get("ok", True) is not False)
            if ok:
                self._eyes_state = data
                self._sync_eyes_menu_labels()
        except Exception as exc:
            log.warning("toggle eyes failed: %s", exc)
        if announce and not self._closing:
            now = _now()
            if ok and enabled:
                msg = "好呀，我会睁大眼睛、竖起耳朵，记住看到的和听到的～"
            elif ok and not enabled:
                msg = "好，我先闭上眼睛和耳朵休息一会儿，想让我看再打开～"
            else:
                msg = "感官服务还没准备好，等聊天服务起来再试试吧～"
            self.engine.set_bubble(msg, now, duration=5.0, force=True)
            if ok and enabled and self.voice is not None and self.voice.enabled:
                try:
                    self._wake_note_spoken("好呀，我会睁大眼睛、竖起耳朵，记住看到和听到的。")
                    self.voice.speak("好呀，我会睁大眼睛、竖起耳朵，记住看到和听到的。")
                except Exception:
                    pass
        return ok

    def _toggle_eyes(self) -> None:
        self._set_eyes_enabled(not self._eyes_enabled(), announce=True)

    def _voice_is_speaking(self) -> bool:
        try:
            return bool(self.voice is not None and getattr(self.voice, "speaking", False))
        except Exception:
            return False

    def _voice_watch_cancel(self) -> None:
        self._voice_watch_seq += 1

    def _voice_watch_then(self, callback, *, initial_delay: float = 0.35, max_wait: float = 120.0) -> None:
        """等她这一轮 TTS 真正说完（或没有语音）后，再执行回调（例如重新开麦）。"""
        self._voice_watch_seq += 1
        seq = self._voice_watch_seq
        started = time.time()

        def _poll() -> None:
            if seq != self._voice_watch_seq or self._closing:
                return
            elapsed = time.time() - started
            if elapsed < initial_delay or (self._voice_is_speaking() and elapsed < max_wait):
                QTimer.singleShot(120, _poll)
                return
            try:
                callback()
            except Exception:
                log.exception("voice watch callback failed")

        QTimer.singleShot(100, _poll)

    def _on_voice_wake(self, remainder: str) -> None:
        """听到「欧鲸鲸」：答应并听主人发布任务；若同一句直接带了请求，直接开始处理。"""
        if self._closing or self._chat_panel is None:
            return
        rem = str(remainder or "").strip()
        self._show_pet_window(False)
        now = _now()
        self._voice_watch_cancel()
        self._voice_session_active = True
        self._voice_waiting_reply = False
        try:
            self.engine._trigger_emotion("happy", now, force=True)
        except Exception:
            pass
        if rem:
            # 一口气说“欧鲸鲸，帮我…”：直接提交，由这一轮任务的应答/回复回应她。
            self.engine.set_bubble("诶，我在呢～", now, duration=4.0, force=True)
            self._voice_waiting_reply = True
            ok = False
            try:
                ok = bool(self._chat_panel.submit_text(rem))
            except Exception:
                log.exception("wake direct command submit failed")
            if not ok:
                self._voice_waiting_reply = False
                self._voice_session_active = False
                w = self._wake_service()
                if w is not None:
                    w.resume_standby()
            return
        # 只喊了名字：先答应一声，等这句话说完再竖起耳朵等任务。
        ack = "诶，我在呢～"
        self.engine.set_bubble("诶，我在呢～ 想让我做什么，直接说就好～", now, duration=6.0, force=True)
        spoke = False
        if self.voice is not None and self.voice.enabled:
            try:
                self._wake_note_spoken(ack)
                spoke = bool(self.voice.speak(ack))
            except Exception:
                log.exception("wake ack voice failed")
        if spoke:
            self._voice_watch_then(self._begin_voice_command_window, initial_delay=0.25)
        else:
            QTimer.singleShot(350, self._begin_voice_command_window)

    def _begin_voice_command_window(self) -> None:
        if self._closing or not self._voice_session_active or self._voice_waiting_reply:
            return
        w = self._wake_service()
        if w is not None and w.stage != "off":
            w.begin_command_window(self._wake_prompt_timeout())

    def _on_voice_wake_command(self, text: str) -> None:
        """唤醒后（或上一轮回复后的追问窗口里）主人说的话：作为下一轮自然对话提交。"""
        text = str(text or "").strip()
        if self._closing or not text or self._chat_panel is None:
            return
        self._voice_watch_cancel()
        self._voice_session_active = True
        self._voice_waiting_reply = True
        self._show_pet_window(False)
        ok = False
        try:
            ok = bool(self._chat_panel.submit_text(text))
        except Exception:
            log.exception("wake command submit failed")
        if not ok:
            self._voice_waiting_reply = False
            self._voice_session_active = False
            w = self._wake_service()
            if w is not None:
                w.resume_standby()

    def _on_voice_wake_cancelled(self, reason: str) -> None:
        self._voice_watch_cancel()
        active = self._voice_session_active
        self._voice_session_active = False
        self._voice_waiting_reply = False
        reason = str(reason or "")
        if reason in ("followup_timeout", "reply_timeout"):
            if reason == "reply_timeout":
                log.info("voice reply window ended without speech; back to wake standby (question stays pending)")
            else:
                log.info("voice conversation follow-up window ended; back to wake standby")
            return
        now = _now()
        if reason == "timeout":
            bubble = "没听到要做什么，我先取消待命啦～"
            spoken = "嗯？没听到要做什么，那我先取消啦。想找我就再叫欧鲸鲸。"
        elif reason == "cancel":
            bubble = "好，取消啦～"
            spoken = "好呀，取消啦。有事再叫我欧鲸鲸。"
        elif reason == "goodbye":
            bubble = "好呀，回头见～"
            spoken = "好呀，那先这样啦。有事再叫我欧鲸鲸。"
        else:
            return
        if not active and reason == "timeout":
            # 极少数情况下唤醒会话已被别的操作结束；仍然只提示气泡，不抢话。
            self.engine.set_bubble(bubble, now, duration=4.0, force=True)
            return
        self.engine.set_bubble(bubble, now, duration=5.0, force=True)
        try:
            self.engine._trigger_emotion("happy", now, force=True)
        except Exception:
            pass
        if self.voice is not None and self.voice.enabled:
            try:
                w = self._wake_service()
                if w is not None:
                    w.set_voice_guard(True)
                    self._last_voice_speaking = True
                self._wake_note_spoken(spoken)
                self.voice.speak(spoken)
            except Exception:
                log.exception("wake cancel voice failed")

    def _on_voice_wake_notice(self, text: str) -> None:
        msg = str(text or "").strip()
        if msg and not self._closing:
            self.engine.set_bubble(msg, _now(), duration=5.0, force=True)

    def _on_voice_wake_state(self, state: str, message: str) -> None:
        self._sync_wake_menu_labels()

    @staticmethod
    def _reply_awaits_answer(text: str) -> bool:
        """她的回复是不是以问句收尾（在等主人回答）？"""
        s = str(text or "").strip()
        if not s:
            return False
        s = re.sub(r"[*_`#>\s]+$", "", s)
        s = s.rstrip("”’\"'」』）)】]")
        lines = [x.strip() for x in s.splitlines() if x.strip()]
        last = lines[-1] if lines else s
        return bool(last) and last.endswith(("？", "?"))

    def _after_chat_reply_voice(self, was_voice: bool, await_reply: bool = False) -> None:
        if self._closing or self._chat_panel is None:
            return
        if await_reply:
            # 她这句回复在等你回答（例如“要不要我帮你……？”）：自动继续语音输入；
            # 你的回答会被当成下一句自然对话，不需要喊唤醒词，慢慢想多久都行（默认60秒）。
            self._voice_waiting_reply = False
            opened = PetWindow._open_voice_reply_listening(self, require_pending_question=False)
            if not opened:
                w0 = self._wake_service()
                if w0 is not None and w0.stage in ("busy", "manual"):
                    w0.resume_standby()
            return
        w = self._wake_service()
        if w is None:
            return
        if was_voice and self._voice_session_active:
            w.resume_followup(self._wake_followup_timeout())
        else:
            self._voice_session_active = False
            self._voice_waiting_reply = False
            vi = getattr(self._chat_panel, "voice_input", None)
            manual_active = bool(vi is not None and getattr(vi, "active", False))
            if w.stage in ("busy", "manual") and not manual_active:
                w.resume_standby()
            elif w.stage == "conversation" and w.machine.kind == "reply":
                w.resume_standby()

    def _on_chat_reply(self, result: dict) -> None:
        self._chat_busy = False
        was_voice_reply = bool(self._voice_session_active and self._voice_waiting_reply)
        if was_voice_reply:
            self._voice_waiting_reply = False
        now = _now()
        if result.get("ok"):
            # 当鲸鲸动用她的小身体/视野时，自动把“她的小身体”实时视野打开，
            # 让主人能同步看到她此刻在感受什么（已打开则置前）。
            try:
                used_tools = result.get("tools") or []
                if any(str(t) == "whale_robot_dog" for t in used_tools):
                    self._open_dog_panel()
            except Exception:
                pass
            full_reply = str(result.get("reply") or "").strip()
            awaiting_reply = bool(full_reply) and PetWindow._reply_awaits_answer(full_reply)
            if full_reply and self.voice is not None and self.voice.enabled:
                try:
                    self._wake_note_spoken(full_reply)
                    self.voice.speak(full_reply)
                except Exception:
                    log.exception("voice speak failed")
            reply = full_reply.replace("\n", " ")
            if len(reply) > 58:
                reply = reply[:57] + "…"
            if reply:
                self.engine.set_bubble(reply, now, duration=6.5, force=True)
            try:
                self.engine._trigger_emotion("happy", now, force=True)
            except Exception:
                pass
        else:
            awaiting_reply = False
            try:
                self.engine._trigger_emotion("sad", now, force=True)
            except Exception:
                pass
        # 等她把这轮回复真正说完再开麦：语音对话自动进入追问窗口；普通打字/手动语音则回到常驻唤醒。
        try:
            w = self._wake_service()
            ok = bool(result.get("ok"))
            if was_voice_reply:
                self._voice_watch_then(lambda: self._after_chat_reply_voice(was_voice_reply and ok, await_reply=awaiting_reply))
            elif awaiting_reply or (w is not None and (w.stage in ("busy", "manual") or (w.stage == "conversation" and w.machine.kind == "reply"))):
                self._voice_watch_then(lambda: self._after_chat_reply_voice(False, await_reply=awaiting_reply))
        except Exception:
            log.exception("schedule wake resume failed")

    def _open_studio(self, url: str) -> None:
        """Open the local Animation Studio without ever blocking the pet UI."""
        threading.Thread(target=self._open_studio_worker, args=(url,), daemon=True).start()

    def _on_chat_ack(self, text: str) -> None:
        """先应一声：短句在气泡/语音里立即出现，真正任务完成后再接完整回复。"""
        msg = str(text or "").strip()
        if not msg:
            return
        now = _now()
        self.engine.set_bubble(msg, now, duration=4.5, force=True)
        try:
            self.engine._trigger_emotion("happy", now, force=True)
        except Exception:
            pass
        if self.voice is not None and self.voice.enabled:
            try:
                self._wake_note_spoken(msg)
                self.voice.speak(msg)
            except Exception:
                log.exception("ack voice failed")

    def _start_voice_input(self) -> None:
        """打开聊天面板并立即竖起耳朵；延迟一点等面板显示、焦点就位。"""
        self._open_chat_panel(False)
        if self._chat_panel is not None:
            QTimer.singleShot(280, self._chat_panel.start_voice_input)

    def _on_voice_input_started(self) -> None:
        """用户开口时先停掉正在播放的朗读，避免她自己的声音被麦克风收进去。"""
        try:
            if self.voice is not None:
                self.voice.stop()
        except Exception:
            pass

    def _on_answer_chosen(self, text: str) -> None:
        """主人回答了她的提问：先停掉正在念的问题，避免答案和问题语音重叠。"""
        try:
            self._voice_watch_cancel()
        except Exception:
            pass
        try:
            if self.voice is not None:
                self.voice.stop()
        except Exception:
            pass
        try:
            w = self._wake_service()
            if w is not None and w.stage == "conversation" and w.machine.kind == "reply":
                w.suspend_processing()
        except Exception:
            pass

    def _on_stop_requested(self) -> None:
        """用户喊停：立即闭麦，桌宠冒泡说正在停下来，等 chat 服务返回停止收尾。"""
        try:
            if self.voice is not None:
                self.voice.stop()
            now = _now()
            self.engine.set_bubble("听到啦，我马上停下来…", now, duration=8.0, force=True)
            try:
                self.engine._trigger_emotion("thinking", now, force=True)
            except Exception:
                pass
        except Exception:
            log.exception("stop presentation failed")

    def _on_question_asked(self, q: dict) -> None:
        """她在任务中停下来问主人：自动弹出聊天卡片、冒泡并读出来（可点选项/打字/语音答）。"""
        try:
            question = str((q or {}).get("question") or "").strip()
            if not question:
                return
            options = [str(o) for o in ((q or {}).get("options") or []) if str(o).strip()]
            self._open_chat_panel(False)
            now = _now()
            short_q = question.replace("\n", " ")
            if len(short_q) > 56:
                short_q = short_q[:55] + "…"
            self.engine.set_bubble("想问问你：" + short_q, now, duration=12.0, force=True)
            try:
                self.engine._trigger_emotion("confused", now, force=True)
            except Exception:
                pass
            spoke = False
            if self.voice is not None and self.voice.enabled:
                spoken = question
                if options:
                    spoken += "。选项是：" + "、".join(options)
                spoken += "。可以直接跟我说。"
                self._wake_note_spoken(spoken)
                spoke = bool(self.voice.speak(spoken))
            # 她问完/说完后会等你回答：自动竖起耳朵（不需要再喊唤醒词）。
            # 你慢慢想，只有真正说完（停顿够了）才会把话转成文字送给她。
            if spoke:
                self._voice_watch_then(self._begin_voice_reply_window, initial_delay=0.35)
            else:
                QTimer.singleShot(450, self._begin_voice_reply_window)
        except Exception:
            log.exception("question presentation failed")

    def _open_voice_reply_listening(self, *, require_pending_question: bool = False) -> bool:
        """自动竖起耳朵等主人回复：优先复用常驻唤醒的 reply 窗口，没开唤醒就打开聊天麦克风。"""
        if self._closing or self._chat_panel is None:
            return False
        if require_pending_question:
            pending = getattr(self._chat_panel, "_pending_question", None)
            if not isinstance(pending, dict):
                return False
            if getattr(self._chat_panel, "_answer_sending", False):
                return False
        vi = getattr(self._chat_panel, "voice_input", None)
        if vi is not None and getattr(vi, "active", False):
            return False
        w = self._wake_service()
        if w is not None and w.enabled and w.capturing:
            w.begin_reply_window(self._wake_reply_wait_timeout())
            why = "pending question" if require_pending_question else "waiting for reply to her question"
            log.info("voice reply window opened (%s, timeout=%.1fs)", why, self._wake_reply_wait_timeout())
            return True
        # 没开常驻唤醒时：用聊天面板的麦克风自动等回答（同样只在你说完后转文字）
        try:
            engine = getattr(vi, "engine", None) if vi is not None else None
            if vi is not None and engine is not None and getattr(engine, "available", False):
                self._open_chat_panel(False)
                self._chat_panel.start_voice_input(wait_timeout_s=self._wake_reply_wait_timeout(), quiet_timeout=True)
                return True
        except Exception:
            log.exception("auto reply voice input failed")
        return False

    def _begin_voice_reply_window(self) -> None:
        """有等她回复的内容（提问/等回答）：自动继续开启语音输入，等主人慢慢想、说完再转文字。"""
        PetWindow._open_voice_reply_listening(self, require_pending_question=True)

    def _on_question_closed(self, qid: str) -> None:
        """她不再等这个提问了（答完/被撤回/换下一题）：收起语音回答窗口，避免误把背景话当答案。"""
        try:
            self._voice_watch_cancel()
            w = self._wake_service()
            if w is not None and w.stage == "conversation" and w.machine.kind == "reply":
                if self._chat_busy:
                    w.suspend_processing()
                else:
                    w.resume_standby()
        except Exception:
            pass

    def _on_interjection_queued(self, text: str) -> None:
        """主人在任务进行中插话：停掉正在播的声音，给个收到的小反馈，不打断任务。"""
        try:
            if self.voice is not None:
                self.voice.stop()
            now = _now()
            preview = str(text or "").strip().replace("\n", " ")
            if len(preview) > 24:
                preview = preview[:23] + "…"
            self.engine.set_bubble("听到主人插话啦：" + preview + "，我带进正在做的事里～", now, duration=8.0, force=True)
            try:
                self.engine._trigger_emotion("thinking", now, force=True)
            except Exception:
                pass
        except Exception:
            log.exception("interjection presentation failed")

    def _on_progress_said(self, text: str) -> None:
        """她在干活中途用 whale_say 主动说的进展：气泡 + 自动语音（若正开着麦克风听主人就不外放）。"""
        try:
            allowed_fn = getattr(self, "_proactive_allowed", None)
            if callable(allowed_fn) and not allowed_fn():
                return
            msg = str(text or "").strip()
            if not msg:
                return
            now = _now()
            short_msg = msg.replace("\n", " ")
            if len(short_msg) > 58:
                short_msg = short_msg[:57] + "…"
            self.engine.set_bubble(short_msg, now, duration=7.0, force=True)
            try:
                self.engine._trigger_emotion("thinking", now, force=True)
            except Exception:
                pass
            listening = bool(self._chat_panel is not None and getattr(getattr(self._chat_panel, "voice_input", None), "active", False))
            w = self._wake_service()
            wake_listening = bool(w is not None and w.capturing and w.stage == "conversation")
            if self.voice is not None and self.voice.enabled and not listening and not wake_listening:
                self._wake_note_spoken(msg)
                self.voice.speak(msg)
        except Exception:
            log.exception("progress presentation failed")

    def _open_studio_worker(self, url: str) -> None:
        def reachable() -> bool:
            try:
                with urllib.request.urlopen(url, timeout=0.45) as resp:
                    return 200 <= int(getattr(resp, "status", 200)) < 500
            except Exception:
                return False

        if not reachable():
            try:
                script = self.base_dir / "tools" / "animation_studio.py"
                kwargs: dict = {}
                if os.name == "nt":
                    kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
                subprocess.Popen(
                    [sys.executable, str(script)],
                    cwd=str(self.base_dir),
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    **kwargs,
                )
                deadline = time.time() + 3.0
                while time.time() < deadline and not reachable():
                    time.sleep(0.12)
            except Exception:
                log.exception("could not launch studio server")
        self._launch_external_quiet("url", url)

    @staticmethod
    def _launch_external_quiet(kind: str, target: str) -> None:
        try:
            if os.name == "nt":
                if kind == "file" and Path(target).is_dir():
                    # 目录固定交给资源管理器，避免 .html/.lnk 等默认关联抢占或静默失败。
                    subprocess.Popen(["explorer.exe", str(Path(target).resolve())], close_fds=True)
                else:
                    os.startfile(str(target))  # type: ignore[attr-defined]
            else:
                cmd = ["xdg-open", str(target)]
                subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        except Exception:
            log.exception("could not open %s: %s", kind, target)

    def _open_external_async(self, kind: str, target) -> None:
        threading.Thread(target=self._launch_external_quiet, args=(kind, str(target)), daemon=True).start()

    def _hub_url(self, fragment: str = "") -> str:
        base = str(((self.config or {}).get("hub") or {}).get("url") or "http://127.0.0.1:8793/hub/").strip()
        base = base.rstrip("/") + "/"
        if fragment:
            return f"{base}#{str(fragment).lstrip('#')}"
        return base

    def _open_hub(self, fragment: str = "") -> None:
        self._open_external_async("url", self._hub_url(fragment))

    def _show_more_tools_menu(self, studio_url: str) -> None:
        """右键菜单「更多工具…」的小浮层：动画工坊 / 素材目录 / 状态。"""
        try:
            m = QMenu(self)
            m.setFont(QFont(self._pick_font_family(), 10))
            a_studio = m.addAction("动画工坊 · 预览动画与衔接设置")
            a_studio.triggered.connect(lambda: self._open_studio(studio_url))
            a_assets = m.addAction("打开素材库目录")
            a_assets.triggered.connect(lambda: self._open_external_async("file", self.base_dir / "assets"))
            m.addSeparator()
            a_state = m.addAction("查看她的状态")
            a_state.triggered.connect(self._show_status_dialog)
            m.exec(QCursor.pos())
        except Exception:
            log.exception("open more tools menu failed")

    def setup_tray(self, app: QApplication) -> None:
        """QQ 式后台入口：托盘常驻，DSH 桌面端关掉/收起后她仍能被打招呼和干活。"""
        try:
            self._app = app
            if self._tray is not None:
                try:
                    self._tray.show()
                    self._tray.setVisible(True)
                    self._write_window_state(force=True)
                except Exception:
                    pass
                return
            if not QSystemTrayIcon.isSystemTrayAvailable():
                log.debug("system tray not available yet; will retry")
                return
            ui_dir = self.base_dir / "assets" / "ui"
            ico_path = ui_dir / "whale_face.ico"
            icon_path = ui_dir / "whale_tray.png"
            icon = QIcon(str(ico_path)) if ico_path.exists() else (QIcon(str(icon_path)) if icon_path.exists() else self.windowIcon())
            if icon.isNull() and self.windowIcon() is not None:
                icon = self.windowIcon()
            tray = QSystemTrayIcon(icon, app)
            tray.setToolTip("鲸鲸 · 小鲸鱼管家（点一下打开，右键有菜单）")
            menu = QMenu()
            menu.setFont(QFont(self._pick_font_family(), 10))
            open_pet = menu.addAction("打开鲸鲸（显示桌宠）")
            open_pet.triggered.connect(lambda: self._show_pet_window(False))
            open_chat = menu.addAction("打开和鲸鲸说话")
            open_chat.triggered.connect(lambda: self._open_chat_panel(False))
            open_hub = menu.addAction("打开鲸鲸的小书桌（今天 / 模式 / 一起玩 / 日记 / 小屋）")
            open_hub.triggered.connect(lambda: self._open_hub())
            toggle_pet = menu.addAction("显示 / 隐藏桌宠")
            toggle_pet.triggered.connect(
                lambda: self._hide_all_windows() if self.isVisible() else self._show_pet_window(False)
            )
            self._tray_pin_action = QAction("窗口置顶：已开启（点击关闭）" if self._always_on_top else "窗口置顶：已关闭（点击开启）", menu)
            self._tray_pin_action.setCheckable(True)
            self._tray_pin_action.setChecked(bool(self._always_on_top))
            self._tray_pin_action.triggered.connect(lambda checked=False: self._set_always_on_top(bool(checked), announce=True))
            menu.addAction(self._tray_pin_action)
            menu.addSeparator()
            self._tray_wake_action = QAction("语音唤醒：已开启（喊「欧鲸鲸」）", menu)
            self._tray_wake_action.setCheckable(True)
            self._tray_wake_action.setChecked(self._wake_word_enabled())
            self._tray_wake_action.triggered.connect(lambda checked=False: self._set_wake_word_enabled(bool(checked), announce=True))
            menu.addAction(self._tray_wake_action)
            self._sync_wake_menu_labels()
            self._tray_proactive_action = QAction(
                "主动交互：已开启（会主动说话/冒泡）" if self._proactive_enabled() else "主动交互：已关闭（不主动说话/冒泡）", menu
            )
            self._tray_proactive_action.setCheckable(True)
            self._tray_proactive_action.setChecked(self._proactive_enabled())
            self._tray_proactive_action.triggered.connect(lambda checked=False: self._set_proactive_enabled(bool(checked), announce=True, source="tray"))
            menu.addAction(self._tray_proactive_action)
            self._tray_quiet_hours_action = QAction("夜间自动安静（23:00–07:30）：已开启", menu)
            self._tray_quiet_hours_action.setCheckable(True)
            self._tray_quiet_hours_action.setChecked(True)
            self._tray_quiet_hours_action.triggered.connect(lambda checked=False: self._set_proactive_quiet_hours(bool(checked), announce=True, source="tray"))
            menu.addAction(self._tray_quiet_hours_action)
            self._sync_proactive_menu_labels()
            self._tray_eyes_action = QAction("感官常驻观察：已开启（眼睛和耳朵都是我的感官）", menu)
            self._tray_eyes_action.setCheckable(True)
            self._tray_eyes_action.setChecked(self._eyes_enabled())
            self._tray_eyes_action.triggered.connect(lambda checked=False: self._set_eyes_enabled(bool(checked), announce=True))
            menu.addAction(self._tray_eyes_action)
            self._sync_eyes_menu_labels()
            t_voice_in = menu.addAction("语音输入 · 直接和鲸鲸说话")
            t_voice_in.triggered.connect(self._start_voice_input)
            t_dog = menu.addAction("她的小身体 · 看看她在看什么（实时视野）")
            t_dog.triggered.connect(self._open_dog_panel)
            voice_on = self.voice is not None and self.voice.enabled
            t_toggle = menu.addAction("自动朗读：已开启（点击关闭）" if voice_on else "自动朗读：已关闭（点击开启）")
            t_toggle.triggered.connect(self._toggle_voice)
            self._tray_voice_toggle = t_toggle
            t_dsh_voice = QAction(
                "DSH 任务完成语音播报：已开启（独立于自动朗读）" if self._dsh_task_voice_enabled() else "DSH 任务完成语音播报：已关闭", menu
            )
            t_dsh_voice.setCheckable(True)
            t_dsh_voice.setChecked(self._dsh_task_voice_enabled())
            t_dsh_voice.triggered.connect(lambda checked=False: self._set_dsh_task_voice_enabled(bool(checked), announce=True, source="tray"))
            menu.addAction(t_dsh_voice)
            self._tray_dsh_voice_action = t_dsh_voice
            self._sync_task_voice_menu_labels()
            t_tune = menu.addAction("调整声音（可爱调音台）…")
            t_tune.triggered.connect(self._open_voice_panel)
            menu.addMenu(self._build_voice_menu(menu))
            menu.addSeparator()
            t_hub_play = menu.addAction("和鲸鲸一起动一动 / 你画我猜 / 英语角")
            t_hub_play.triggered.connect(lambda: self._open_hub("play"))
            t_hub_room = menu.addAction("去鲸鲸的小屋（投喂 / 签到 / 添置家具）")
            t_hub_room.triggered.connect(lambda: self._open_hub("room"))
            t_hub_pocket = menu.addAction("口袋鲸鲸 · 手机配对 / 自建 HTTPS 中转")
            t_hub_pocket.triggered.connect(lambda: self._open_hub("pocket"))
            menu.addSeparator()
            open_assets = menu.addAction("打开素材库目录")
            open_assets.triggered.connect(lambda: self._open_external_async("file", self.base_dir / "assets"))
            menu.addSeparator()
            quit_action = menu.addAction("退出鲸鲸（完全退出并停后台）")
            quit_action.triggered.connect(self._quit_everything)
            tray.setContextMenu(menu)
            tray.activated.connect(lambda reason: self._open_chat_panel(False) if reason in (QSystemTrayIcon.ActivationReason.Trigger, QSystemTrayIcon.ActivationReason.DoubleClick) else None)
            tray.show()
            try:
                tray.setVisible(True)
            except Exception:
                pass
            self._tray = tray
            self._tray_menu = menu
            self._tray_retry_logged = False
            log.info("tray shown available=%s visible=%s icon=%s", QSystemTrayIcon.isSystemTrayAvailable(), tray.isVisible(), ico_path.exists() or icon_path.exists())
            self._write_window_state(force=True)
        except Exception:
            log.exception("tray init failed")

    def _warm_chat_service(self) -> None:
        """后台自动拉起专属对话端口（无需先打开 DSH 桌面端）。"""
        try:
            self._init_chat_ui()
            bridge = getattr(self, "_chat_bridge", None)
            if bridge is not None:
                threading.Thread(target=bridge.ensure_server, daemon=True).start()
        except Exception:
            log.exception("could not warm chat service")

    def _show_status_dialog(self) -> None:
        """Show a blocking-safe in-app status card instead of shell-opening the JSON file."""
        now = _now()
        snap = self._snapshot
        host = self._host_state if isinstance(self._host_state, dict) else {}
        env = self._env_state if isinstance(self._env_state, dict) else {}
        tools = host.get("activeTools") or []
        tool_names = ", ".join(str(t.get("name") if isinstance(t, dict) else t) for t in tools) or "无"
        hb = host.get("heartbeat")
        try:
            hb_age = round(now - float(hb) / (1000.0 if float(hb) > 1e12 else 1.0), 1)
        except Exception:
            hb_age = None
        base_id = getattr(getattr(snap, "base_track", None), "id", "—") if snap is not None else "—"
        base_frame = getattr(snap, "base_frame", 0) if snap is not None else 0
        base_phase = getattr(snap, "base_phase", "") if snap is not None else ""
        bubble = getattr(snap, "bubble", "") if snap is not None else ""
        emotion = getattr(getattr(snap, "overlay_track", None), "id", "") if snap is not None else ""
        dialogue_dir = self.runtime_dir / "pet_dialogue"
        try:
            sess = json.loads((dialogue_dir / "session.json").read_text(encoding="utf-8"))
        except Exception:
            sess = {}
        try:
            mem = json.loads((dialogue_dir / "memory.json").read_text(encoding="utf-8"))
            mem_count = len(mem.get("memories", [])) if isinstance(mem, dict) else 0
        except Exception:
            mem_count = 0
        try:
            hist = json.loads((dialogue_dir / "history.json").read_text(encoding="utf-8"))
            turns = len(hist.get("turns", [])) if isinstance(hist, dict) else 0
        except Exception:
            turns = 0
        dcfg = self.config.get("dialogue", {}) if isinstance(self.config.get("dialogue"), dict) else {}
        dport = dcfg.get("port", 8793)
        payload = {
            "time": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now)),
            "snapshot": {
                "state": getattr(snap, "state", None),
                "baseTrack": base_id,
                "baseFrame": base_frame,
                "basePhase": base_phase,
                "overlayState": emotion,
                "bubble": bubble,
            },
            "hostState": host,
            "environment": env,
            "engine": {
                "currentTrack": getattr(self.engine, "current_id", None),
                "phase": getattr(self.engine, "current_phase", None),
                "hostTrack": getattr(self.engine, "last_host_track", None),
            },
            "dialogue": {
                "inputPinned": self._input_pinned,
                "busy": self._chat_busy,
                "port": dport,
                "session": sess,
                "memoryCount": mem_count,
                "turns": turns,
            },
            "paths": {
                "stateFile": str(self.state_path),
                "config": str(self.runtime_dir / "config.json"),
                "dialogueDir": str(dialogue_dir),
            },
        }
        lines = [
            f"时间　{payload['time']}",
            "",
            "── 正在陪你 ──",
            f"动画轨道　{base_id}（{getattr(getattr(snap, 'base_track', None), 'label', '')}）",
            f"当前帧　　{base_frame}" + (f"　阶段 {base_phase}" if base_phase else ""),
            f"头顶气泡　{bubble or '（无）'}",
            f"情绪表演　{emotion or '（无）'}",
            "",
            "── 主 DSH 会话 ──",
            f"会话活动　{'进行中' if host.get('sessionActive') else '空闲'}",
            f"宿主轨道　{host.get('hostTrack', '—')}",
            f"正在用的工具　{tool_names}",
            f"心跳年龄　{hb_age if hb_age is not None else '—'} 秒",
            "",
            "── 环境 ──",
            (json.dumps(env, ensure_ascii=False)[:260] if env else "（暂无环境数据）"),
            "",
            "── 专属对话 ──",
            f"输入框常驻　{'开 · 显示在桌宠下方' if self._input_pinned else '关 · 默认隐藏，右键可打开'}",
            f"固定会话　　{sess.get('sessionId', '尚未开启（第一句话会自动创建）')}",
            f"记忆 / 对话　{mem_count} 条记忆 · {turns} 轮记录",
            f"处理状态　　{'正在思考…' if self._chat_busy else '空闲'}　端口 {dport}",
            "",
            "── 文件 ──",
            f"状态文件　{self.state_path}",
            f"配置　　　{self.runtime_dir / 'config.json'}",
            f"对话目录　{dialogue_dir}",
        ]
        try:
            if self._status_dialog is not None:
                self._status_dialog.close()
        except Exception:
            pass
        dlg = PetStatusDialog("鲸鲸的状态", "\n".join(lines), json.dumps(payload, ensure_ascii=False, indent=2), self)
        self._status_dialog = dlg
        # Place it near the pet (above if possible), like the chat card.
        geo = self.frameGeometry()
        screen = QApplication.primaryScreen()
        avail = screen.availableGeometry() if screen else QRect(0, 0, 1920, 1080)
        x = max(avail.left() + 8, min(geo.center().x() - dlg.width() // 2, avail.right() - dlg.width() - 8))
        y = geo.top() - dlg.height() + 18
        if y < avail.top() + 8:
            y = max(avail.top() + 8, min(avail.bottom() - dlg.height() - 8, geo.bottom() - dlg.height() + 8))
        dlg.move(x, y)
        dlg.show()
        dlg.raise_()
        dlg.activateWindow()

    def _menu_hidden(self) -> None:
        self._menu_open = False
        self._menu = None

    def close_pet(self) -> None:
        if self._closing:
            return
        self._closing = True
        self._voice_watch_cancel()
        if self._chat_panel is not None:
            try:
                self._chat_panel.shutdown_voice()
            except Exception:
                pass
        if self.voice is not None:
            try:
                self.voice.shutdown()
            except Exception:
                pass
        if self._voice_panel is not None:
            try:
                self._voice_panel.hide()
            except Exception:
                pass
        if self._dog_panel is not None:
            try:
                self._dog_panel.hide_panel()
            except Exception:
                pass
        for w in (self._chat_panel, self._chat_dock):
            try:
                if w is not None:
                    w.hide()
            except Exception:
                pass
        now = _now()
        self.engine.request_disappear(now)
        disappear = self.manifest.get("disappear") if self.manifest.has("disappear") else None
        wait_ms = int((disappear.duration if disappear else 0.5) * 1000) + 140
        QTimer.singleShot(wait_ms, QApplication.quit)

    def closeEvent(self, event) -> None:  # noqa: N802
        # 用户点关闭/Alt+F4：只是收进托盘，桌宠继续在后台陪着；真正退出走 close_pet/_quit_everything。
        if self._closing or self._snapshot_path:
            super().closeEvent(event)
            return
        event.ignore()
        self.hide_to_tray()

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        QTimer.singleShot(0, lambda: self._write_window_state(force=True))

    def hideEvent(self, event) -> None:  # noqa: N802
        super().hideEvent(event)
        QTimer.singleShot(0, lambda: self._write_window_state(force=True))

    # ------------------------------------------------------------------ startup
    def start(self) -> None:
        self._timer.start()
        self._init_chat_ui()
        if not self._snapshot_path:
            QTimer.singleShot(900, self._warm_chat_service)
        if not self._snapshot_path and self._input_pinned:
            self._set_input_pinned(True, save=False)
        if self._snapshot_path:
            QTimer.singleShot(int(float(os.environ.get("WHALE_PET_SNAPSHOT_AFTER", "2.2")) * 1000), self._take_snapshot)

    def _poll_command_file(self) -> None:
        """可选的本机调试/自动化命令入口：runtime/pet_command.json → 执行一次后删除。"""
        path = self.runtime_dir / "pet_command.json"
        if not path.exists():
            return
        cmd: dict = {}
        try:
            cmd = json.loads(path.read_text(encoding="utf-8-sig"))
            path.unlink(missing_ok=True)
            action = str((cmd or {}).get("action") or "")
            self._last_command_id = str((cmd or {}).get("id") or "")
            self._last_command_name = action
            self._last_command_error = ""
            handled = True
            if action in ("show", "open", "show_pet"):
                self._show_pet_window(False)
            elif action == "show_and_chat":
                self._show_pet_window(True)
            elif action == "hide":
                self._hide_all_windows()
            elif action == "set_always_on_top":
                if "enabled" not in (cmd or {}):
                    raise ValueError("set_always_on_top 需要 enabled")
                self._set_always_on_top(bool((cmd or {}).get("enabled")), announce=False)
            elif action == "toggle_always_on_top":
                self._toggle_always_on_top(announce=False)
            elif action == "status":
                pass
            elif action == "voice_wake_on":
                self._set_wake_word_enabled(True, announce=False)
            elif action == "voice_wake_off":
                self._set_wake_word_enabled(False, announce=False)
            elif action == "voice_wake_toggle":
                self._toggle_wake_word()
            elif action == "proactive_on":
                self._set_proactive_enabled(True, announce=False, source="command")
            elif action == "proactive_off":
                self._set_proactive_enabled(False, announce=False, source="command")
            elif action == "proactive_toggle":
                self._toggle_proactive()
            elif action == "proactive_quiet_on":
                self._set_proactive_quiet_hours(True, announce=False, source="command")
            elif action == "proactive_quiet_off":
                self._set_proactive_quiet_hours(False, announce=False, source="command")
            elif action == "proactive_quiet_toggle":
                self._toggle_proactive_quiet_hours()
            elif action == "dsh_voice_on":
                self._set_dsh_task_voice_enabled(True, announce=False, source="command")
            elif action == "dsh_voice_off":
                self._set_dsh_task_voice_enabled(False, announce=False, source="command")
            elif action == "dsh_voice_toggle":
                self._toggle_dsh_task_voice()
            elif action == "proactive_state":
                pass
            elif action == "voice_wake_simulate":
                w = self._wake_service()
                if w is None:
                    raise RuntimeError("语音唤醒服务尚未初始化")
                w.simulate_transcript(str((cmd or {}).get("text") or ""))
            elif action == "quit_all":
                self._quit_everything()
                return
            elif action == "open_voice_panel":
                self._open_voice_panel()
            elif action == "voice_input":
                self._start_voice_input()
            elif action == "open_chat_voice":
                self._open_chat_panel(False)
                if self._chat_panel is not None:
                    QTimer.singleShot(280, self._chat_panel.start_voice_input)
            elif action == "close_voice_panel" and self._voice_panel is not None:
                self._voice_panel.hide()
            elif action == "open_dog_panel":
                self._open_dog_panel()
            elif action == "close_dog_panel" and self._dog_panel is not None:
                self._dog_panel.hide_panel()
            elif action == "show_context_menu":
                self._show_context_menu(self.mapToGlobal(QPoint(self.width() - 40, self.height() // 2)))
            elif action == "open_chat_panel":
                self._open_chat_panel(False)
            elif action == "chat_debug_geometry":
                self._dump_chat_debug()
            elif action == "toggle_voice":
                self._toggle_voice()
            elif action == "speak_text":
                self._speak_manual(str((cmd or {}).get("text") or ""))
            elif action == "quit":
                self.close_pet()
            elif action == "install_skills":
                self._install_global_skills()
            else:
                handled = False
            if not handled:
                self._last_command_error = f"未知命令：{action}"
                log.warning("unknown pet command: %s", action)
            log.info("command: %s", action)
        except Exception as exc:
            self._last_command_error = str(exc) or type(exc).__name__
            log.exception("command file failed")
        finally:
            self._write_window_state(force=True)

    def _dump_chat_debug(self) -> None:
        """把聊天窗口真实几何写到 runtime/chat_debug.json，供高 DPI 溢出排查。"""
        try:
            panel = self._chat_panel
            if panel is None:
                return
            def _info(w) -> dict:
                g = w.geometry()
                sh = w.sizeHint()
                mh = w.minimumSizeHint()
                d = {
                    "class": type(w).__name__,
                    "name": w.objectName(),
                    "geometry": [g.x(), g.y(), g.width(), g.height()],
                    "sizeHint": [sh.width(), sh.height()],
                    "minSizeHint": [mh.width(), mh.height()],
                    "visible": bool(w.isVisible()),
                    "dpr": float(w.devicePixelRatioF()),
                }
                if hasattr(w, "text") and callable(getattr(w, "text")):
                    try:
                        d["text"] = str(w.text())[:40]
                    except Exception:
                        pass
                if hasattr(w, "mapTo"):
                    try:
                        top = w.mapTo(panel, QPoint(0, 0))
                        d["inPanel"] = [top.x(), top.y()]
                    except Exception:
                        pass
                return d
            data = {
                "dpr": float(panel.devicePixelRatioF()),
                "panel": _info(panel),
                "panelFrameGeometry": [panel.frameGeometry().x(), panel.frameGeometry().y(), panel.frameGeometry().width(), panel.frameGeometry().height()],
                "widgets": [],
            }
            widgets = [panel] + panel.findChildren(QWidget)
            for w in widgets[:240]:
                try:
                    data["widgets"].append(_info(w))
                except Exception:
                    pass
            (self.runtime_dir / "chat_debug.json").write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        except Exception:
            log.exception("chat debug dump failed")

    def _install_global_skills(self) -> None:
        """把 repo skills/ 同步到用户 ~/.dsh/skills，让桌面 DSH 也能发现鲸鲸专项技能。"""
        import shutil
        try:
            src_root = self.base_dir / "skills"
            dst_root = Path.home() / ".dsh" / "skills"
            if not src_root.is_dir():
                return
            dst_root.mkdir(parents=True, exist_ok=True)
            for d in src_root.iterdir():
                if d.is_dir() and (d / "SKILL.md").exists():
                    try:
                        shutil.copytree(d, dst_root / d.name, dirs_exist_ok=True)
                    except Exception:
                        log.debug("copy skill failed: %s", d.name, exc_info=True)
            log.info("global skills synced")
        except Exception:
            log.exception("install_skills failed")

    def _take_snapshot(self) -> None:
        # let one more event-loop turn paint the current frame
        self._tick()
        self.repaint()
        pixmap = self.grab()
        path = Path(self._snapshot_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        pixmap.save(str(path), "PNG")
        log.info("snapshot saved: %s", path)
        self._closing = True
        QTimer.singleShot(120, QApplication.quit)


def _load_system_fonts() -> None:
    """Register Windows CJK fonts explicitly.

    The PyQt6 offscreen platform starts with an empty font database (and prints
    "Cannot find font directory"), which renders Chinese as tofu boxes in
    verification screenshots.  On the real desktop the same fonts are present
    and harmless to load again.
    """
    from PyQt6.QtGui import QFontDatabase

    for name in ("msyh.ttc", "msyhbd.ttc", "simhei.ttf", "segoeui.ttf"):
        candidate = Path(os.environ.get("WINDIR", r"C:\Windows")) / "Fonts" / name
        if candidate.exists():
            QFontDatabase.addApplicationFont(str(candidate))


_INSTANCE_MUTEX = None


def _acquire_single_instance() -> bool:
    """Windows 命名互斥体：保证同时只有一只桌宠；重复启动只唤醒旧的那只。"""
    global _INSTANCE_MUTEX
    if os.name != "nt":
        return True
    try:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.CreateMutexW.restype = ctypes.c_void_p
        k32.CreateMutexW.argtypes = [ctypes.c_void_p, ctypes.c_bool, ctypes.c_wchar_p]
        handle = k32.CreateMutexW(None, False, "Local\\WhalePetDesktop_SingleInstance_v1")
        err = ctypes.get_last_error()
        if err == 183:  # ERROR_ALREADY_EXISTS
            if handle:
                k32.CloseHandle(ctypes.c_void_p(handle))
            return False
        _INSTANCE_MUTEX = handle
        return True
    except Exception:
        log.exception("single instance check failed; continuing")
        return True


def _activate_existing_instance() -> None:
    try:
        path = BASE_DIR / "runtime" / "pet_command.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}")
        payload = {"id": f"second-{int(time.time() * 1000)}", "action": "show_and_chat"}
        tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
        os.replace(tmp, path)
    except Exception:
        pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="鲸鲸 DSH 桌宠")
    parser.add_argument("--snapshot", default=None, help="render one frame to PNG and exit (verification)")
    parser.add_argument("--snapshot-at", type=float, default=2.2, help="seconds before snapshot")
    args = parser.parse_args(argv)
    if args.snapshot:
        os.environ.setdefault("WHALE_PET_SNAPSHOT_AFTER", str(args.snapshot_at))

    (BASE_DIR / "runtime").mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=os.environ.get("WHALE_PET_LOG", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[logging.FileHandler(BASE_DIR / "runtime" / "pet.log", encoding="utf-8"), logging.StreamHandler()],
    )
    config = load_config(str(BASE_DIR / "runtime" / "config.json"), base_dir=BASE_DIR)
    manifest = Manifest.load(root=str(BASE_DIR))
    if not args.snapshot and not _acquire_single_instance():
        _activate_existing_instance()
        return 0

    app = QApplication(sys.argv if argv is None else [sys.argv[0], *argv])
    app.setApplicationName("鲸鲸")
    app.setApplicationDisplayName("鲸鲸")
    app_icon_path = BASE_DIR / "assets" / "ui" / "whale_face.ico"
    if app_icon_path.exists():
        app.setWindowIcon(QIcon(str(app_icon_path)))
    app.setQuitOnLastWindowClosed(False)
    _load_system_fonts()
    pid_file = BASE_DIR / "runtime" / "pet.pid"
    if not args.snapshot:
        try:
            pid_file.write_text(str(os.getpid()), encoding="utf-8")
        except Exception:
            pass
    window = PetWindow(manifest, config, BASE_DIR, snapshot_path=args.snapshot)
    window.show()
    if not args.snapshot:
        window.setup_tray(app)
    window.start()
    try:
        rc = app.exec()
    finally:
        if not args.snapshot:
            try:
                if pid_file.exists() and pid_file.read_text(encoding="utf-8").strip() == str(os.getpid()):
                    pid_file.unlink()
            except Exception:
                pass
            try:
                (BASE_DIR / "runtime" / "pet.heartbeat").unlink(missing_ok=True)
            except Exception:
                pass
    return int(rc)


if __name__ == "__main__":
    raise SystemExit(main())
