"""鲸鲸模式：专注、厨房、电影、睡前、看家与日常。

模式不是简单的“换皮肤”，而是她陪你生活时的行为准则：
- 专注：安静陪坐，每隔一段时间提醒你起来和鲸鲸动一动；不主动念叨屏幕/环境；
- 厨房：计时器（水开/关火自由命名），并从环境听觉里留意“水开/溢锅/糊了/冒烟/关火”等词；
- 电影：安静陪看，不主动插话；
- 睡前：晚间睡觉提醒 + 晚安语气，少打扰；
- 看家：把摄像头/听觉发现的重要动静记成“看家小报告”，供鲸鲸和口袋鲸鲸查看；
- 日常：正常活泼陪伴。

模式事件通过 on_event 并入桌宠主动事件流（冒泡+语音）；所有提醒都有节流/去重，不读写任何密码/隐私。
Home Assistant 的自动写入不在本版默认范围内（当前家里没有可控主灯且高风险写操作需单独确认）；
预留 MODE_DEFS[mode]["haHints"] 供以后在用户确认后接入。
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("whale_pet.modes")

DEFAULT_MODES: dict[str, Any] = {
    "enabled": True,
    "defaultMode": "normal",
    "focusStretchEveryMin": 45.0,
    "focusBreakSnoozeMin": 10.0,
    "sleepReminderEnabled": True,
    "sleepReminderTime": "23:00",
    "kitchenKeywordWatch": True,
    "kitchenCooldownSec": 90.0,
    "awayAlerts": True,
    "pollIntervalSec": 1.0,
}

MODE_DEFS: dict[str, dict[str, Any]] = {
    "normal": {
        "label": "日常", "short": "日常", "quiet": False, "emotion": "happy",
        "remark": "回到日常模式啦～鲸鲸继续陪着你！", "desc": "正常活泼地陪伴，常驻感官与值班员照常工作。",
    },
    "focus": {
        "label": "专注", "short": "专注", "quiet": True, "emotion": "happy",
        "remark": "进入专注模式啦，我会安静陪着你，坐太久再提醒你起来活动～", "desc": "安静陪坐、不主动念叨屏幕与环境；定时提醒起来和鲸鲸动一动。",
    },
    "kitchen": {
        "label": "厨房", "short": "厨房", "quiet": False, "emotion": "excited",
        "remark": "厨房模式启动！水开、计时、菜谱都可以喊我～", "desc": "厨房计时器 + 留意环境声里的水开/溢锅/糊了/冒烟/关火提醒。",
    },
    "movie": {
        "label": "电影", "short": "电影", "quiet": True, "emotion": "sleepy",
        "remark": "电影模式～我在旁边安静陪着，不打扰你看片。", "desc": "安静陪看，不主动插话；任务值班员和登录提醒仍会通知。",
    },
    "sleep": {
        "label": "睡前", "short": "睡前", "quiet": True, "emotion": "sleepy",
        "remark": "晚安模式开启，该准备睡觉啦～", "desc": "晚间提醒睡觉、安静陪伴、少打扰。",
    },
    "away": {
        "label": "看家", "short": "看家", "quiet": True, "emotion": "proud",
        "remark": "看家模式交给我吧，有情况我会记下来通知你。", "desc": "记录摄像头/听觉发现的重要动静为看家小报告，方便回来查看或手机查看。",
    },
}

KITCHEN_KEYWORDS = ["水开", "水开了", "溢锅", "溢出来", "溢了", "噗锅", "扑锅", "糊了", "烧焦", "焦了", "冒烟", "关火", "着火", "起火了"]
AWAY_EVENT_TYPES = {"person_arrived", "loud_sound"}


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return None


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}.{threading.get_ident()}")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _parse_hhmm(text: Any, default: tuple[int, int] = (23, 0)) -> tuple[int, int]:
    try:
        m = re.match(r"^\s*(\d{1,2})[:：](\d{1,2})\s*$", str(text or ""))
        if not m:
            return default
        h, mi = int(m.group(1)), int(m.group(2))
        if 0 <= h <= 23 and 0 <= mi <= 59:
            return h, mi
    except Exception:
        pass
    return default


class ModesService:
    def __init__(self, base_dir: Path | str, config: dict[str, Any] | None = None, *,
                 on_event: Callable[[dict[str, Any]], None] | None = None,
                 eyes_provider: Callable[[], dict[str, Any]] | None = None,
                 clock: Callable[[], float] | None = None,
                 localtime_fn: Callable[[float], time.struct_time] | None = None):
        self.base_dir = Path(base_dir).resolve()
        self.runtime = self.base_dir / "runtime"
        self.dir = self.runtime / "modes"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.state_path = self.dir / "state.json"
        self.journal_path = self.dir / "journal.jsonl"
        if config is None:
            config = _read_json(self.runtime / "config.json") or {}
        mcfg = config.get("modes") if isinstance(config, dict) else None
        self.cfg = dict(DEFAULT_MODES)
        if isinstance(mcfg, dict):
            self.cfg.update(mcfg)
        self.enabled = bool(self.cfg.get("enabled", True))
        self.default_mode = str(self.cfg.get("defaultMode") or "normal")
        if self.default_mode not in MODE_DEFS:
            self.default_mode = "normal"
        self.focus_every_sec = max(1.0, float(self.cfg.get("focusStretchEveryMin", 45.0) or 45.0) * 60.0)
        self.sleep_enabled = bool(self.cfg.get("sleepReminderEnabled", True))
        self.sleep_hhmm = _parse_hhmm(self.cfg.get("sleepReminderTime"), (23, 0))
        self.kitchen_watch = bool(self.cfg.get("kitchenKeywordWatch", True))
        self.kitchen_cooldown = max(5.0, float(self.cfg.get("kitchenCooldownSec", 90.0) or 90.0))
        self.away_enabled = bool(self.cfg.get("awayAlerts", True))
        self.poll_interval = max(0.3, min(10.0, float(self.cfg.get("pollIntervalSec", 1.0) or 1.0)))
        self.on_event = on_event
        self.eyes_provider = eyes_provider
        self._clock = clock or time.time
        self._localtime = localtime_fn or time.localtime
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        now = self._clock()
        self.current = self.default_mode
        self.since = now
        self.history: list[dict[str, Any]] = []
        self.timers: list[dict[str, Any]] = []
        self.away_alerts: list[dict[str, Any]] = []
        self._event_seq = 0
        self._events: list[dict[str, Any]] = []
        self._focus_started_at: float | None = None
        self._next_focus_break_at: float | None = None
        self._last_focus_break_at: float | None = None
        self._sleep_last_date = ""
        self._away_since: float | None = None
        self._away_seen: set[str] = set()
        self._kitchen_seen: set[str] = set()
        self._last_kitchen_alert_at = 0.0
        self._stats = {"modeChanges": 0, "focusBreaks": 0, "timersDone": 0, "sleepReminders": 0, "awayAlerts": 0, "kitchenAlerts": 0}
        self._load_existing()
        self._reconcile_locked()

    # ------------------------------------------------------------- persistence
    def _load_existing(self) -> None:
        try:
            data = _read_json(self.state_path)
            if not isinstance(data, dict):
                return
            mode = str(data.get("current") or self.default_mode)
            self.current = mode if mode in MODE_DEFS else self.default_mode
            self.since = float(data.get("since") or self.since)
            self.history = [x for x in (data.get("history") or []) if isinstance(x, dict)][-20:]
            self.timers = [x for x in (data.get("timers") or []) if isinstance(x, dict)]
            self.away_alerts = [x for x in (data.get("awayAlerts") or []) if isinstance(x, dict)][-30:]
            self._events = [x for x in (data.get("events") or []) if isinstance(x, dict)][-20:]
            self._event_seq = int(data.get("eventSeq") or len(self._events) or 0)
            self._focus_started_at = data.get("focusStartedAt")
            self._next_focus_break_at = data.get("nextFocusBreakAt")
            self._last_focus_break_at = data.get("lastFocusBreakAt")
            self._sleep_last_date = str(data.get("sleepLastDate") or "")
            self._away_since = data.get("awaySince")
            self._away_seen = set(data.get("awaySeen") or [])
            self._kitchen_seen = set(data.get("kitchenSeen") or [])
            self._last_kitchen_alert_at = float(data.get("lastKitchenAlertAt") or 0.0)
            st = data.get("stats") if isinstance(data.get("stats"), dict) else {}
            for k in list(self._stats):
                try:
                    self._stats[k] = int(st.get(k, self._stats[k]) or 0)
                except Exception:
                    pass
        except Exception:
            log.debug("load modes state failed", exc_info=True)

    def _state_locked(self) -> dict[str, Any]:
        now = self._clock()
        mode = self.current if self.current in MODE_DEFS else "normal"
        md = MODE_DEFS[mode]
        timers_out = []
        for t in self.timers:
            try:
                remain = max(0, int(round(float(t.get("endAt") or now) - now)))
            except Exception:
                remain = 0
            timers_out.append({**t, "remainingSec": remain})
        return {
            "ok": True,
            "enabled": bool(self.enabled),
            "running": bool(self._thread is not None and self._thread.is_alive() and not self._stop.is_set()),
            "updatedAt": now,
            "current": mode,
            "label": md["label"],
            "short": md.get("short", md["label"]),
            "quiet": bool(md.get("quiet")),
            "desc": md.get("desc", ""),
            "emotion": md.get("emotion", "happy"),
            "since": self.since,
            "history": self.history[-12:],
            "timers": timers_out,
            "awayAlerts": self.away_alerts[-20:],
            "focus": {
                "active": mode == "focus",
                "startedAt": self._focus_started_at,
                "nextBreakAt": self._next_focus_break_at if mode == "focus" else None,
                "lastBreakAt": self._last_focus_break_at,
                "stretchEveryMin": round(self.focus_every_sec / 60.0, 1),
            },
            "sleep": {"enabled": self.sleep_enabled, "time": f"{self.sleep_hhmm[0]:02d}:{self.sleep_hhmm[1]:02d}", "lastDate": self._sleep_last_date},
            "config": {"pollIntervalSec": self.poll_interval, "kitchenKeywordWatch": self.kitchen_watch, "awayAlerts": self.away_enabled},
            "stats": dict(self._stats),
            "events": self._events[-12:],
            "available": [{"id": k, "label": v["label"], "desc": v["desc"], "quiet": bool(v.get("quiet"))} for k, v in MODE_DEFS.items()],
            "note": "模式自动控制只涉及鲸鲸的陪伴行为、提醒与记录；不会自动操作家里的电器/灯具或机器狗运动。",
        }

    def _persist(self) -> None:
        with self._lock:
            data = self._state_locked()
            data["focusStartedAt"] = self._focus_started_at
            data["nextFocusBreakAt"] = self._next_focus_break_at
            data["lastFocusBreakAt"] = self._last_focus_break_at
            data["sleepLastDate"] = self._sleep_last_date
            data["awaySince"] = self._away_since
            data["awaySeen"] = list(self._away_seen)[-60:]
            data["kitchenSeen"] = list(self._kitchen_seen)[-80:]
            data["lastKitchenAlertAt"] = self._last_kitchen_alert_at
            data["eventSeq"] = self._event_seq
        try:
            _atomic_write_json(self.state_path, data)
        except Exception:
            log.debug("persist modes state failed", exc_info=True)

    def _append_journal(self, entry: dict[str, Any]) -> None:
        try:
            with self.journal_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
            try:
                lines = self.journal_path.read_text(encoding="utf-8", errors="replace").splitlines()
                if len(lines) > 420:
                    self.journal_path.write_text("\n".join(lines[-360:]) + "\n", encoding="utf-8")
            except Exception:
                pass
        except Exception:
            log.debug("append modes journal failed", exc_info=True)

    # ---------------------------------------------------------------- lifecycle
    def start(self) -> bool:
        with self._lock:
            if self._thread is not None and self._thread.is_alive() and not self._stop.is_set():
                return True
            self._stop = threading.Event()
            self._thread = threading.Thread(target=self._loop, name="whale-modes", daemon=True)
            self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()
        t = self._thread
        if t is not None and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=2.0)
        self._persist()

    shutdown = stop

    def _loop(self) -> None:
        stop = self._stop
        if stop.wait(1.0):
            return
        while not stop.is_set():
            try:
                self.poll_once()
            except Exception:
                log.debug("modes poll failed", exc_info=True)
            stop.wait(self.poll_interval)

    # ------------------------------------------------------------- event helper
    def _make_event_locked(self, etype: str, remark: str, now: float, **extra: Any) -> dict[str, Any]:
        self._event_seq += 1
        ev = {
            "id": f"mode-{int(now * 1000)}-{self._event_seq}",
            "type": etype, "priority": "high", "source": "modes", "cameraId": "modes", "cameraLabel": "鲸鲸模式",
            "createdAt": now, "remark": remark, "text": extra.pop("text", remark),
            "mode": self.current, "emotion": extra.pop("emotion", MODE_DEFS.get(self.current, MODE_DEFS["normal"]).get("emotion", "happy")),
        }
        ev.update(extra)
        self._events.append(ev)
        self._events = self._events[-20:]
        self._append_journal(ev)
        return ev

    def _emit(self, events: list[dict[str, Any]]) -> None:
        for ev in events:
            if callable(self.on_event):
                try:
                    self.on_event(ev)
                except Exception:
                    log.debug("modes on_event failed", exc_info=True)

    def _reconcile_locked(self) -> None:
        now = self._clock()
        if self.current == "focus":
            if not self._focus_started_at:
                self._focus_started_at = now
            if not self._next_focus_break_at:
                self._next_focus_break_at = self._focus_started_at + self.focus_every_sec
        if self.current == "away" and self._away_since is None:
            self._away_since = now
            self._prime_away_seen_locked()

    def _prime_away_seen_locked(self) -> None:
        try:
            snap = self.eyes_provider() if callable(self.eyes_provider) else None
        except Exception:
            snap = None
        if isinstance(snap, dict):
            for ev in snap.get("events") or []:
                if isinstance(ev, dict) and ev.get("id"):
                    self._away_seen.add(str(ev["id"]))
            self._away_seen = set(list(self._away_seen)[-60:])

    def _prime_kitchen_seen_locked(self) -> None:
        try:
            snap = self.eyes_provider() if callable(self.eyes_provider) else None
        except Exception:
            snap = None
        if isinstance(snap, dict):
            h = snap.get("hearing") if isinstance(snap.get("hearing"), dict) else {}
            for it in (h.get("recentAmbient") or [])[-12:]:
                if isinstance(it, dict) and it.get("id"):
                    self._kitchen_seen.add(str(it["id"]))
            self._kitchen_seen = set(list(self._kitchen_seen)[-80:])

    # ---------------------------------------------------------------- public API
    def status(self) -> dict[str, Any]:
        with self._lock:
            return self._state_locked()

    def brief(self) -> dict[str, Any]:
        st = self.status()
        return {k: st.get(k) for k in ("current", "label", "short", "quiet", "desc", "since", "timers", "focus")}

    def set_enabled(self, enabled: bool) -> dict[str, Any]:
        self.enabled = bool(enabled)
        self._persist()
        return self.status()

    def set_mode(self, mode: str, *, source: str = "user") -> dict[str, Any]:
        name = str(mode or "").strip().lower()
        if name not in MODE_DEFS:
            raise ValueError(f"未知模式：{mode}（可用：{', '.join(MODE_DEFS)}）")
        emitted: list[dict[str, Any]] = []
        with self._lock:
            now = self._clock()
            changed = name != self.current
            if changed:
                prev = self.current
                self.current = name
                self.since = now
                self._stats["modeChanges"] = int(self._stats.get("modeChanges", 0)) + 1
                self.history.append({"from": prev, "to": name, "at": now, "source": str(source or "user")[:20]})
                self.history = self.history[-20:]
                self._last_kitchen_alert_at = 0.0
                if name == "focus":
                    self._focus_started_at = now
                    self._next_focus_break_at = now + self.focus_every_sec
                else:
                    self._focus_started_at = None
                    self._next_focus_break_at = None
                if name == "away":
                    self._away_since = now
                    self._prime_away_seen_locked()
                else:
                    self._away_since = None
                if name == "kitchen":
                    self._prime_kitchen_seen_locked()
                md = MODE_DEFS[name]
                ev = self._make_event_locked(
                    "mode_changed", md["remark"], now, text=f"鲸鲸模式切换：{MODE_DEFS[prev]['label']} → {md['label']}", to=name, previous=prev, emotion=md.get("emotion", "happy"),
                )
                emitted.append(ev)
        if emitted:
            self._persist()
            self._emit(emitted)
        return self.status()

    def snooze_focus(self, minutes: float | None = None) -> dict[str, Any]:
        with self._lock:
            now = self._clock()
            mins = float(minutes if minutes is not None else self.cfg.get("focusBreakSnoozeMin", 10.0) or 10.0)
            mins = max(1.0, min(240.0, mins))
            if self.current == "focus":
                self._next_focus_break_at = max(float(self._next_focus_break_at or now), now + mins * 60.0)
        self._persist()
        return self.status()

    def add_timer(self, minutes: float, label: str = "", *, seconds: float | None = None) -> dict[str, Any]:
        try:
            sec = float(seconds) if seconds is not None else float(minutes) * 60.0
        except Exception:
            sec = 0.0
        if not sec or sec <= 0:
            raise ValueError("计时时长必须大于 0")
        sec = max(0.1, min(24 * 3600.0, sec))
        now = self._clock()
        with self._lock:
            self._event_seq += 1
            tid = f"timer-{int(now * 1000)}-{self._event_seq}"
            timer = {"id": tid, "label": (str(label or "").strip() or "计时")[:40], "minutes": round(sec / 60.0, 2), "seconds": round(sec, 1), "createdAt": now, "endAt": now + sec, "mode": self.current}
            self.timers.append(timer)
            self.timers = self.timers[-20:]
            self._append_journal({"type": "timer_added", "at": now, **timer})
        self._persist()
        return {"ok": True, "timer": timer, "status": self.status()}

    def cancel_timer(self, timer_id: str) -> bool:
        with self._lock:
            before = len(self.timers)
            self.timers = [t for t in self.timers if str(t.get("id")) != str(timer_id)]
            ok = len(self.timers) != before
        if ok:
            self._persist()
        return ok

    # ------------------------------------------------------------------ polling
    def poll_once(self) -> int:
        """检查专注休息、计时器、睡眠提醒、看家/厨房线索；返回产生的高优先级事件数。"""
        emitted: list[dict[str, Any]] = []
        with self._lock:
            now = self._clock()
            if not self.enabled:
                return 0
            # 1) timers
            remaining: list[dict[str, Any]] = []
            for t in self.timers:
                try:
                    due = now >= float(t.get("endAt") or 0)
                except Exception:
                    due = True
                if due:
                    label = str(t.get("label") or "计时")
                    self._stats["timersDone"] = int(self._stats.get("timersDone", 0)) + 1
                    ev = self._make_event_locked("timer_done", f"{label}时间到啦～", now, text=f"计时器「{label}」到点（{t.get('minutes')} 分钟）", timerId=t.get("id"), emotion="happy")
                    emitted.append(ev)
                else:
                    remaining.append(t)
            self.timers = remaining
            # 2) focus stretch break
            if self.current == "focus":
                if not self._focus_started_at:
                    self._focus_started_at = now
                if not self._next_focus_break_at:
                    self._next_focus_break_at = float(self._focus_started_at) + self.focus_every_sec
                if now >= float(self._next_focus_break_at):
                    self._next_focus_break_at = now + self.focus_every_sec
                    self._last_focus_break_at = now
                    self._stats["focusBreaks"] = int(self._stats.get("focusBreaks", 0)) + 1
                    ev = self._make_event_locked(
                        "focus_break", "主人，已经专注好久啦，起来和鲸鲸动一动、伸个懒腰吧～", now,
                        text=f"专注模式已持续一段时间，提醒起来活动（每 {round(self.focus_every_sec / 60)} 分钟一次）", playAction="stretch", emotion="happy",
                    )
                    emitted.append(ev)
            # 3) sleep reminder window
            if self.sleep_enabled and self.current not in ("sleep", "away"):
                lt = self._localtime(now)
                date_key = time.strftime("%Y-%m-%d", lt)
                hh, mm = self.sleep_hhmm
                target_today = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, hh, mm, 0, 0, 0, -1))
                if self._sleep_last_date != date_key and target_today <= now < target_today + 6 * 3600:
                    self._sleep_last_date = date_key
                    self._stats["sleepReminders"] = int(self._stats.get("sleepReminders", 0)) + 1
                    ev = self._make_event_locked("sleep_reminder", "到睡觉时间啦～主人，洗漱一下早点休息好不好？", now, text="睡前提醒：该准备休息啦", emotion="sleepy")
                    emitted.append(ev)
            # 4) away alerts from eyes events (only newly arrived high events)
            if self.current == "away" and self.away_enabled and callable(self.eyes_provider):
                try:
                    snap = self.eyes_provider()
                except Exception:
                    snap = None
                if isinstance(snap, dict):
                    new_alerts = []
                    for ev in snap.get("events") or []:
                        if not isinstance(ev, dict):
                            continue
                        eid = str(ev.get("id") or "")
                        if not eid or eid in self._away_seen:
                            continue
                        # 忽略鲸鲸自身模式/值班员/登录提醒产生的事件，只看环境/摄像头
                        if str(ev.get("cameraId") or "") in ("modes", "watchman", "login_guard", "screen"):
                            self._away_seen.add(eid)
                            continue
                        try:
                            created = float(ev.get("createdAt") or 0)
                        except Exception:
                            created = 0.0
                        if self._away_since is not None and created and created < float(self._away_since) - 1.0:
                            self._away_seen.add(eid)
                            continue
                        etype = str(ev.get("type") or "")
                        self._away_seen.add(eid)
                        if str(ev.get("priority") or "") == "high" and etype in AWAY_EVENT_TYPES:
                            label = str(ev.get("cameraLabel") or ev.get("cameraId") or "家里")
                            detail = str(ev.get("remark") or ev.get("text") or "有新的动静").strip()[:90]
                            alert = {"id": f"away-{int(now * 1000)}-{len(self.away_alerts) + 1}", "createdAt": now, "sourceEventId": eid, "sourceType": etype, "label": label, "text": str(ev.get("text") or detail)[:140], "remark": f"看家提醒（{label}）：{detail}"}
                            new_alerts.append(alert)
                    self._away_seen = set(list(self._away_seen)[-60:])
                    if new_alerts:
                        self.away_alerts.extend(new_alerts)
                        self.away_alerts = self.away_alerts[-30:]
                        self._stats["awayAlerts"] = int(self._stats.get("awayAlerts", 0)) + len(new_alerts)
                        first = new_alerts[0]
                        ev = self._make_event_locked("away_alert", first["remark"], now, text=first["text"], alertId=first["id"], emotion="surprised")
                        emitted.append(ev)
            # 5) kitchen keywords from ambient speech
            if self.current == "kitchen" and self.kitchen_watch and callable(self.eyes_provider) and now - self._last_kitchen_alert_at >= self.kitchen_cooldown:
                try:
                    snap = self.eyes_provider()
                except Exception:
                    snap = None
                if isinstance(snap, dict):
                    h = snap.get("hearing") if isinstance(snap.get("hearing"), dict) else {}
                    for it in h.get("recentAmbient") or []:
                        if not isinstance(it, dict):
                            continue
                        iid = str(it.get("id") or "")
                        if not iid or iid in self._kitchen_seen:
                            continue
                        self._kitchen_seen.add(iid)
                        try:
                            created = float(it.get("createdAt") or 0)
                        except Exception:
                            created = 0.0
                        if created and created < self.since - 1.0:
                            continue
                        text = str(it.get("text") or "")
                        hit = next((kw for kw in KITCHEN_KEYWORDS if kw in text), "")
                        if hit:
                            self._last_kitchen_alert_at = now
                            self._stats["kitchenAlerts"] = int(self._stats.get("kitchenAlerts", 0)) + 1
                            ev = self._make_event_locked("kitchen_alert", f"厨房那边好像提到“{hit}”啦，主人要不要去看看？", now, text=f"厨房模式从环境声中听到“{hit}”（只提示关键词，不复述整段对话）", emotion="surprised")
                            emitted.append(ev)
                            self._kitchen_seen = set(list(self._kitchen_seen)[-80:])
                            break
                        if len(self._kitchen_seen) > 200:
                            self._kitchen_seen = set(list(self._kitchen_seen)[-80:])
            if emitted or True:
                self._persist()
        self._emit(emitted)
        return len(emitted)


def format_modes_text(st: dict[str, Any]) -> str:
    if not isinstance(st, dict):
        return "鲸鲸模式还没有状态。"
    lines = [f"【鲸鲸模式】当前：{st.get('label') or st.get('current')}（{st.get('current')}）{' · 安静陪伴中' if st.get('quiet') else ''}；{'开启' if st.get('enabled') else '关闭'}"]
    lines.append(f"说明：{st.get('desc') or ''}")
    lines.append("可选模式：" + "、".join(f"{m.get('label')}({m.get('id')})" for m in (st.get("available") or [])))
    timers = st.get("timers") if isinstance(st.get("timers"), list) else []
    if timers:
        lines.append("正在计时的厨房/小计时器：")
        for t in timers:
            rem = int(t.get("remainingSec") or 0)
            lines.append(f"- {t.get('label')}：还剩 {rem // 60} 分 {rem % 60} 秒")
    f = st.get("focus") if isinstance(st.get("focus"), dict) else {}
    if st.get("current") == "focus":
        if f.get("nextBreakAt"):
            remain = max(0, int(float(f["nextBreakAt"]) - float(st.get("updatedAt") or 0)))
            lines.append(f"下一次起来活动提醒：约 {remain // 60} 分 {remain % 60} 秒后（每 {f.get('stretchEveryMin')} 分钟一次）")
    sl = st.get("sleep") if isinstance(st.get("sleep"), dict) else {}
    if sl:
        lines.append(f"睡前提醒：{'开启' if sl.get('enabled') else '关闭'}，每天 {sl.get('time')}（今天是否已提醒：{'是' if sl.get('lastDate') else '否'}）")
    alerts = st.get("awayAlerts") if isinstance(st.get("awayAlerts"), list) else []
    if alerts:
        lines.append("最近看家小报告：")
        for a in alerts[-5:]:
            when = time.strftime("%H:%M", time.localtime(float(a.get("createdAt") or 0)))
            lines.append(f"- {when} {a.get('remark') or a.get('text')}")
    lines.append("（模式只改变鲸鲸的陪伴行为/提醒/记录，不会自动操作灯具、插座、风扇或机器狗运动；家电控制仍需主人明确指令并走风险审批。）")
    lines.append("用法：whale_modes action=set mode=focus/kitchen/movie/sleep/away/normal；add_timer 可加计时器（minutes,label）；off 回到日常。")
    return "\n".join(lines)
