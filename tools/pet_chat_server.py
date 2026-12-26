#!/usr/bin/env python
"""Local HTTP input port for 鲸鲸's dedicated DSH conversation (default :8793).

Only binds loopback.  The pet UI and tests talk to this small service:
  GET  /api/health            liveness + compact status
  GET  /api/status            fixed session / memory / busy state
  GET  /api/history?limit=30  recent turns, raw user input + composed prompt + reply
  GET  /api/memory            the pet's independent memory book
  GET  /api/persona           current persona settings
  POST /api/chat              {"text": "..."} -> compose -> fixed DSH session -> reply
  POST /api/chat/interject    {"text": "..."} -> queue a live interjection for the running task
  POST /api/chat/cancel       {} -> immediately stop the running task (kills the DSH process tree)
  GET  /api/interaction/state -> pending question + interjection counts (+ busy)
  POST /api/interaction/ask   {"question","options","allowFreeText","timeoutSec"} -> blocks until user answers (used by whale_ask_user)
  POST /api/interaction/answer {"questionId","answer"} -> answer the pending question
  POST /api/interaction/inbox/pull -> headless tools pull new interjections to append to tool results
  POST /api/memory/delete     {"id": "mem-..."} -> remove one memory
"""
from __future__ import annotations

import argparse
import base64
import json
import logging
import os
import sys
import threading
import time
import uuid
from urllib.parse import unquote
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

BASE_DIR = Path(__file__).resolve().parent.parent
if str(BASE_DIR) not in sys.path:
    sys.path.insert(0, str(BASE_DIR))

from pet_core.dialogue import BASE_DIR as PET_BASE, BusyError, DialogueService
from pet_core.eyes import EyesService
from pet_core.watchman import WatchmanService
from pet_core.login_guard import LoginGuard
from pet_core.screen_aware import ScreenService, format_screen_text
from pet_core.modes import ModesService, format_modes_text
from pet_core.play import PlayService, format_play_text
from pet_core.room import RoomService, format_room_text
from pet_core.growth import GrowthService, format_growth_text
from pet_core.diary import DiaryService, format_diary_text
from pet_core.creator import CreatorService, format_creator_text
from pet_core.pocket_link import PocketLinkService, format_pocket_status
from pet_core.minutes import MinutesService, format_minutes_text
from pet_core.activity_log import ActivityLog, PROACTIVE_REASON_LABELS, category_label, source_label
from pet_core.proactive import proactive_state, set_proactive_enabled, is_proactive_enabled, set_quiet_hours
from pet_core.task_voice import get_task_voice_state, is_dsh_task_voice_enabled, set_dsh_task_voice_enabled

log = logging.getLogger("whale_chat")
_SERVICE: DialogueService | None = None
_SERVICE_LOCK = threading.Lock()
_EYES: EyesService | None = None
_EYES_LOCK = threading.Lock()
_WATCHMAN: WatchmanService | None = None
_WATCHMAN_LOCK = threading.Lock()
_LOGIN_GUARD: LoginGuard | None = None
_LOGIN_LOCK = threading.Lock()
_MODES: ModesService | None = None
_MODES_LOCK = threading.Lock()
_ROOM: RoomService | None = None
_ROOM_LOCK = threading.Lock()
_GROWTH: GrowthService | None = None
_GROWTH_LOCK = threading.Lock()
_DIARY: DiaryService | None = None
_DIARY_LOCK = threading.Lock()
_PLAY: PlayService | None = None
_PLAY_LOCK = threading.Lock()
_CREATOR: CreatorService | None = None
_CREATOR_LOCK = threading.Lock()
_SCREEN: ScreenService | None = None
_SCREEN_LOCK = threading.Lock()
_POCKET: PocketLinkService | None = None
_POCKET_LOCK = threading.Lock()
_MINUTES: MinutesService | None = None
_MINUTES_LOCK = threading.Lock()
_ACTIVITY: ActivityLog | None = None
_ACTIVITY_LOCK = threading.Lock()


def get_activity() -> ActivityLog:
    global _ACTIVITY
    with _ACTIVITY_LOCK:
        if _ACTIVITY is None:
            _ACTIVITY = ActivityLog(PET_BASE)
        return _ACTIVITY


def _log_activity(category: str, action: str, title: str, detail: str = "", **kw) -> dict | None:
    """统一活动账本的薄封装：任何日志失败都不能影响正常 API。"""
    try:
        return get_activity().record(category, action, title, detail, **kw)
    except Exception:
        log.debug("activity record failed", exc_info=True)
        return None


def get_proactive_state() -> dict:
    """主动交互总开关 + 夜间自动安静状态（与桌宠进程共用 runtime/proactive_config.json）。"""
    return proactive_state(PET_BASE)


_PROACTIVE_RESPONSE_KEYS = ("enabled", "quietHours", "quietNow", "effectiveEnabled", "muteReason", "updatedAt", "updatedBy", "source")


def _proactive_payload(st: dict) -> dict:
    return {"ok": bool(st.get("ok", True)), **{k: st.get(k) for k in _PROACTIVE_RESPONSE_KEYS}}


def set_proactive_global(enabled: bool | None, *, source: str = "hub") -> dict:
    cur = bool(proactive_state(PET_BASE).get("enabled", True))
    target = (not cur) if enabled is None else bool(enabled)
    st = set_proactive_enabled(PET_BASE, target, source=source)
    quiet_now = bool(st.get("quietNow", False))
    log.info("proactive interaction -> %s (effective=%s, source=%s)", target, st.get("effectiveEnabled"), source)
    try:
        _log_activity(
            "settings", "toggle",
            ("开启" if target else "关闭") + "主动交互",
            ("现在处于夜间自动安静时段，暂不主动打扰；你直接找她仍会正常回应" if quiet_now else "恢复主动说话/冒泡提醒") if target else "不再主动说话/冒泡；你找她时仍会正常回应",
            status="ok", visibility="user", source=source,
        )
    except Exception:
        pass
    return _proactive_payload(st)


def set_proactive_quiet_hours_global(enabled: bool | None = None, *, start: str | None = None, end: str | None = None, source: str = "hub") -> dict:
    try:
        st = set_quiet_hours(PET_BASE, enabled=enabled, start=start, end=end, source=source)
    except ValueError:
        return {"ok": False, "error": "invalid_quiet_hours", "message": "夜间安静时段格式不对：需要 HH:MM，且开始和结束时间不能相同。"}
    qh = st.get("quietHours") or {}
    q_enabled = bool(qh.get("enabled", True))
    window = f"{qh.get('start', '23:00')}–{qh.get('end', '07:30')}"
    log.info("proactive quiet hours -> %s (%s, source=%s)", q_enabled, window, source)
    try:
        _log_activity(
            "settings", "toggle",
            ("开启" if q_enabled else "关闭") + "夜间自动安静",
            f"每天 {window} 自动不主动说话/冒泡；你直接找她仍会正常回应" if q_enabled else "夜间按主动交互总开关执行",
            status="ok", visibility="user", source=source,
        )
    except Exception:
        pass
    return _proactive_payload(st)


def set_task_voice_global(enabled: bool | None, *, source: str = "hub") -> dict:
    cur = is_dsh_task_voice_enabled(PET_BASE)
    target = (not cur) if enabled is None else bool(enabled)
    st = set_dsh_task_voice_enabled(PET_BASE, target, source=source)
    log.info("DSH task completion voice -> %s (source=%s)", target, source)
    try:
        _log_activity(
            "settings", "toggle",
            ("开启" if target else "关闭") + "DSH 任务完成语音播报",
            "DSH 任务完成后用语音说一句（独立于自动朗读；仍遵守主动交互和夜间自动安静）" if target else "DSH 任务完成后只冒泡提示，不播报语音",
            status="ok", visibility="user", source=source,
        )
    except Exception:
        pass
    return {"ok": True, **{k: st.get(k) for k in ("dshVoiceEnabled", "updatedAt", "updatedBy", "source")}}


def _short_text(value, limit: int = 100) -> str:
    s = " ".join(str(value or "").split())
    return s if len(s) <= limit else s[: max(1, limit - 1)] + "…"


def get_service() -> DialogueService:
    global _SERVICE
    with _SERVICE_LOCK:
        if _SERVICE is None:
            _SERVICE = DialogueService(PET_BASE)
        return _SERVICE


def get_eyes_service() -> EyesService:
    global _EYES
    with _EYES_LOCK:
        if _EYES is None:
            _EYES = EyesService(PET_BASE)
            try:
                _EYES.start()
                first = _EYES.status_text().splitlines()[0] if _EYES.status_text() else "ok"
                log.info("eyes service started: %s", first)
            except Exception:
                log.exception("eyes service start failed")
        return _EYES


def _forward_service_event(ev: dict) -> None:
    """把值班员/登录小管家的高优先级提醒并入桌宠主动事件流（由眼睛状态轮询统一送给 pet_app）。"""
    try:
        eyes = _EYES or get_eyes_service()
        eyes.push_event(ev)
    except Exception:
        log.debug("forward service event failed", exc_info=True)
    try:
        if isinstance(ev, dict):
            src = str(ev.get("cameraId") or ev.get("source") or "system")
            etype = str(ev.get("type") or "event")
            label = source_label(src)
            remark = str(ev.get("remark") or ev.get("text") or "").strip()
            _log_activity(
                "event",
                "raised",
                f"{label} · {etype}",
                remark,
                status="pending",
                visibility="activity",
                source=src,
                related_id=str(ev.get("id") or ""),
                meta={
                    "eventId": str(ev.get("id") or ""), "eventType": etype, "rawSource": src,
                    "priority": str(ev.get("priority") or ""), "cameraLabel": str(ev.get("cameraLabel") or ""),
                },
            )
    except Exception:
        log.debug("activity event raised failed", exc_info=True)


def get_watchman_service() -> WatchmanService:
    global _WATCHMAN
    with _WATCHMAN_LOCK:
        if _WATCHMAN is None:
            _WATCHMAN = WatchmanService(PET_BASE, on_event=_forward_service_event)
            _WATCHMAN.start()
            st = _WATCHMAN.status()
            log.info(
                "watchman service started: enabled=%s active_jobs=%s batch_running=%s",
                st.get("enabled"), len(st.get("activeJobs") or []), bool((st.get("batch") or {}).get("running")),
            )
        return _WATCHMAN


def get_login_guard() -> LoginGuard:
    global _LOGIN_GUARD
    with _LOGIN_LOCK:
        if _LOGIN_GUARD is None:
            _LOGIN_GUARD = LoginGuard(PET_BASE, on_event=_forward_service_event)
            _LOGIN_GUARD.start()
            st = _LOGIN_GUARD.status()
            b = st.get("browser") or {}
            log.info(
                "login guard started: enabled=%s cookiesPersist=%s profiles=%s",
                st.get("enabled"), b.get("cookiesPersist"), len(b.get("profiles") or []),
            )
        return _LOGIN_GUARD


def get_modes_service() -> ModesService:
    global _MODES
    with _MODES_LOCK:
        if _MODES is None:
            _MODES = ModesService(PET_BASE, on_event=_forward_service_event, eyes_provider=lambda: get_eyes_service().listen())
            _MODES.start()
            log.info("modes service started: current=%s", _MODES.status().get("current"))
        return _MODES


def get_room_service() -> RoomService:
    global _ROOM
    with _ROOM_LOCK:
        if _ROOM is None:
            _ROOM = RoomService(PET_BASE)
        return _ROOM


def get_growth_service() -> GrowthService:
    global _GROWTH
    with _GROWTH_LOCK:
        if _GROWTH is None:
            svc = get_service()

            def _mem_add(text: str, **kw):
                return svc.memory.add(text, **kw)

            def _mem_del(mid: str):
                return svc.memory.delete(mid)

            _GROWTH = GrowthService(PET_BASE, memory_add=_mem_add, memory_delete=_mem_del)
            log.info("growth service ready: %s", _GROWTH.status().get("counts"))
        return _GROWTH


def get_diary_service() -> DiaryService:
    global _DIARY
    with _DIARY_LOCK:
        if _DIARY is None:
            svc = get_service()
            _DIARY = DiaryService(PET_BASE, growth=get_growth_service(), history_provider=lambda limit: svc.history(limit))
            _DIARY.start()
            log.info("diary service started: entries=%s", _DIARY.status().get("entryCount"))
        return _DIARY


def get_play_service() -> PlayService:
    global _PLAY
    with _PLAY_LOCK:
        if _PLAY is None:
            _PLAY = PlayService(PET_BASE, on_event=_forward_service_event, reward=lambda kind, amount, reason: get_room_service().reward(kind, amount, reason))
            log.info("play service ready: %s", _PLAY.status().get("stats"))
        return _PLAY


def get_creator_service() -> CreatorService:
    global _CREATOR
    with _CREATOR_LOCK:
        if _CREATOR is None:
            _CREATOR = CreatorService(PET_BASE, diary=get_diary_service())
            log.info("creator service ready: tracks=%s", _CREATOR.status().get("tracksAvailable"))
        return _CREATOR


def get_screen_service() -> ScreenService:
    global _SCREEN
    with _SCREEN_LOCK:
        if _SCREEN is None:
            _SCREEN = ScreenService(PET_BASE, on_event=_forward_service_event)
            _SCREEN.start()
            log.info("screen service started: enabled=%s", _SCREEN.status().get("enabled"))
        return _SCREEN


def get_pocket_service() -> PocketLinkService:
    global _POCKET
    with _POCKET_LOCK:
        if _POCKET is None:
            _POCKET = PocketLinkService(PET_BASE)
            _POCKET.start()
            log.info("pocket link service started: enabled=%s server=%s", _POCKET.status().get("enabled"), _POCKET.status().get("serverUrl"))
        return _POCKET


def get_minutes_service() -> MinutesService:
    global _MINUTES
    with _MINUTES_LOCK:
        if _MINUTES is None:
            _MINUTES = MinutesService(PET_BASE, on_event=_forward_service_event)
        return _MINUTES


# ===========================================================================
# 生活陪伴功能：屏幕共视 / 模式 / 玩伴 / 小屋 / 成长 / 日记 / 创作 / 口袋接口
# ===========================================================================

def _read_json_file(path: Path, default=None):
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def _finite_list(xs, limit=8):
    return list(xs or [])[-limit:]


def _decode_data_url(data_url: str, max_bytes: int = 950_000) -> bytes:
    s = str(data_url or "").strip()
    if s.startswith("data:"):
        if "," not in s:
            raise ValueError("bad_data_url")
        head, b64 = s.split(",", 1)
        if not any(t in head for t in ("image/png", "image/jpeg", "image/jpg", "image/webp")):
            raise ValueError("unsupported_image_type")
        s = b64
    raw = base64.b64decode(s, validate=False)
    if not raw or len(raw) > max_bytes:
        raise ValueError("image_too_large_or_empty")
    # 验证确实是图片
    from PIL import Image
    import io as _io
    with Image.open(_io.BytesIO(raw)) as im:
        im.verify()
    return raw


def _screen_look() -> tuple[int, dict]:
    res = get_screen_service().observe(force=True)
    log.info("screen look ok=%s skipped=%s notified=%s", res.get("ok"), res.get("skipped"), res.get("notified"))
    return 200, res


def _play_action(action: str, body: dict) -> tuple[int, dict]:
    play = get_play_service()
    act = str(action or "status").strip().lower()
    try:
        if act == "status":
            return 200, play.status()
        if act == "plans":
            return 200, play.plans()
        if act == "exercise_start":
            res = play.start_exercise(str(body.get("kind") or "stretch"))
            return 200, {**res, "room": get_room_service().status(), "status": play.status()}
        if act == "exercise_complete":
            res = play.complete_exercise(str(body.get("kind") or "stretch"), float(body.get("elapsedSec") or 0))
            return 200, {**res, "room": get_room_service().status(), "status": play.status()}
        if act == "draw_start":
            return 200, play.start_draw_guess()
        if act == "draw_hint":
            return 200, play.draw_hint()
        if act == "draw_guess":
            try:
                raw = _decode_data_url(str(body.get("image") or body.get("imageDataUrl") or ""))
            except Exception as exc:  # noqa: BLE001
                return 400, {"ok": False, "error": "invalid_image", "message": f"画作图片无法识别：{type(exc).__name__}"}
            res = play.guess_drawing(raw)
            if res.get("solved"):
                res["room"] = get_room_service().status()
            res["status"] = play.status()
            return 200, res
        if act == "quiz_start":
            return 200, play.quiz_start()
        if act == "quiz_answer":
            res = play.quiz_answer(str(body.get("answer") or ""))
            if res.get("ok") and res.get("correct"):
                res["room"] = get_room_service().status()
            return 200 if res.get("ok") else 409, res
        return 400, {"ok": False, "error": "unknown_action", "message": f"玩伴不支持动作：{action}"}
    except Exception as exc:  # noqa: BLE001
        log.exception("play action %s failed", action)
        return 500, {"ok": False, "error": "play_error", "message": str(exc)[:160]}


def _diary_action(action: str, body: dict, query: dict | None = None) -> tuple[int, dict]:
    diary = get_diary_service()
    act = str(action or "latest").strip().lower()
    q = query or {}
    try:
        if act == "state":
            return 200, diary.status()
        if act in ("latest", "today"):
            entry = diary.get_entry(body.get("date") or None)
            if entry is None and body.get("generate", True):
                entry = diary.write_daily(body.get("date") or None, auto=True).get("entry")
            return 200, {"ok": True, "entry": entry, **diary.status()}
        if act == "get":
            return 200, {"ok": True, "entry": diary.get_entry(body.get("date") or None)}
        if act == "list":
            limit = int(body.get("limit") or 14)
            return 200, {"ok": True, "entries": diary.list_entries(limit=max(1, min(120, limit))), "status": diary.status()}
        if act == "write":
            return 200, diary.write_daily(body.get("date") or None, auto=False)
        if act == "weekly":
            return 200, diary.write_weekly(body.get("endDate") or body.get("date") or None)
        if act == "recall":
            query_text = str(body.get("query") or body.get("q") or "")
            return 200, {"ok": True, "query": query_text, "entries": diary.recall(query_text, int(body.get("limit") or 6))}
        return 400, {"ok": False, "error": "unknown_action", "message": f"日记不支持动作：{action}"}
    except Exception as exc:  # noqa: BLE001
        log.exception("diary action %s failed", action)
        return 500, {"ok": False, "error": "diary_error", "message": str(exc)[:160]}


def _growth_reflect(period: str = "weekly") -> tuple[int, dict]:
    growth = get_growth_service()
    diary = get_diary_service()
    try:
        if str(period).lower() == "daily":
            e = diary.get_entry() or diary.write_daily(None, auto=True).get("entry") or {}
            st = e.get("stats") or {}
            prefs = [p.get("text") for p in growth.preferences()[-3:]]
            text = f"今天我的小日记叫《{e.get('title') or '和主人一起的小日子'}》。我记得今天看到主人 {st.get('ownerSeen', 0)} 次、聊天 {st.get('chatTurns', 0)} 轮、一起动一动 {st.get('exercise', 0)} 次。"
            if prefs:
                text += "今天记住的约定是：" + "；".join(str(x) for x in prefs) + "。"
            text += " 明天也要更懂分寸地陪在主人身边。"
            highlights = e.get("highlights") or []
            stats = st
            p = "daily"
        else:
            wk = diary.write_weekly(None).get("weekly") or {}
            st = wk.get("stats") or {}
            prefs = [p.get("text") for p in growth.preferences()[-3:]]
            text = (f"这一周，我看到了主人 {st.get('ownerSeen', 0)} 次，和主人聊天 {st.get('chatTurns', 0)} 轮，一起动一动 {st.get('exercise', 0)} 次，"
                    f"帮主人守住了 {st.get('tasksFinished', 0)} 个后台任务。")
            if prefs:
                text += " 我重新提醒自己要记得：" + "；".join(str(x) for x in prefs) + "。"
            if st.get("tasksFailed"):
                text += f" 有 {st.get('tasksFailed')} 个任务没成功，下周要更早、更清楚地提醒主人看日志。"
            text += " 下周想继续练习更懂主人的分寸感，多留一点一起玩的时间。"
            highlights = wk.get("highlights") or []
            stats = st
            p = "weekly"
        res = growth.add_reflection(p, text, highlights=highlights[:6], stats=stats)
        return 200 if res.get("ok") else 400, {**res, "growth": growth.status()}
    except Exception as exc:  # noqa: BLE001
        log.exception("growth reflect failed")
        return 500, {"ok": False, "error": "reflect_error", "message": str(exc)[:160]}


def _growth_action(action: str, body: dict) -> tuple[int, dict]:
    growth = get_growth_service()
    act = str(action or "status").strip().lower()
    if act == "status":
        return 200, growth.status()
    if act in ("remember", "add_preference", "preference"):
        res = growth.add_preference(str(body.get("text") or ""), str(body.get("category") or "preference"), "user")
        return 200 if res.get("ok") else 400, {**res, "growth": growth.status()}
    if act in ("forget", "remove_preference", "delete_preference"):
        res = growth.remove_preference(str(body.get("id") or ""), str(body.get("text") or ""))
        return 200 if res.get("ok") else 404, {**res, "growth": growth.status()}
    if act in ("skill", "learn_skill", "add_skill"):
        res = growth.add_skill(str(body.get("title") or ""), body.get("steps") or [], tags=body.get("tags") or [], source="agent")
        return 200 if res.get("ok") else 400, {**res, "growth": growth.status()}
    if act in ("reflect", "reflection"):
        return _growth_reflect(str(body.get("period") or "weekly"))
    if act == "reflections":
        return 200, {"ok": True, "reflections": growth.reflections(20)}
    return 400, {"ok": False, "error": "unknown_action", "message": f"成长记录不支持动作：{action}"}


def _creator_action(action: str, body: dict) -> tuple[int, dict]:
    creator = get_creator_service()
    act = str(action or "status").strip().lower()
    if act in ("status", "list"):
        st = creator.status()
        kind = str(body.get("kind") or "").strip() or None
        if kind:
            st["items"] = creator.items(kind)
        return 200, st
    if act in ("stickers", "sticker", "generate_stickers"):
        themes = body.get("themeIds") or body.get("themes")
        res = creator.generate_stickers(themes if isinstance(themes, list) else None)
        if res.get("ok") and body.get("mobile"):
            items = (res.get("pack") or {}).get("stickers") or []
            if items:
                try:
                    p = creator.dir / str(items[0].get("png") or "")
                    if p.is_file():
                        res["previewDataUrl"] = "data:image/png;base64," + base64.b64encode(p.read_bytes()).decode("ascii")
                except Exception:
                    pass
        return 200, {**res, "status": creator.status()}
    if act in ("comic", "generate_comic"):
        res = creator.generate_comic(body.get("date") or None)
        if res.get("ok") and body.get("mobile"):
            try:
                p = creator.dir / str((res.get("comic") or {}).get("image") or "")
                if p.is_file():
                    res["previewDataUrl"] = "data:image/png;base64," + base64.b64encode(p.read_bytes()).decode("ascii")
            except Exception:
                pass
        return 200, {**res, "status": creator.status()}
    if act in ("radio", "generate_radio"):
        res = creator.generate_radio(str(body.get("kind") or "daily"), generate_audio=body.get("generateAudio") if isinstance(body.get("generateAudio"), bool) else None)
        return 200, {**res, "status": creator.status()}
    return 400, {"ok": False, "error": "unknown_action", "message": f"创作工坊不支持动作：{action}"}


def _room_action(action: str, body: dict) -> tuple[int, dict]:
    room = get_room_service()
    res = room.perform(action, body)
    # 小屋的业务提示(小鱼干不足/已签到)用 200 返回让前端温柔展示
    return 200, res


def _eyes_events_compact(limit: int = 20) -> list[dict]:
    events: list[dict] = []
    try:
        eyes_st = get_eyes_service().status()
        for e in eyes_st.get("events") or []:
            if isinstance(e, dict):
                events.append({"id": e.get("id"), "source": "senses", "type": e.get("type"), "createdAt": e.get("createdAt"), "priority": e.get("priority"), "label": e.get("cameraLabel") or e.get("cameraId") or "感官", "remark": e.get("remark") or "", "text": e.get("text") or ""})
    except Exception:
        pass
    try:
        for e in get_watchman_service().status().get("events") or []:
            if isinstance(e, dict):
                events.append({"id": e.get("id"), "source": "watchman", "type": e.get("type"), "createdAt": e.get("createdAt"), "priority": e.get("priority") or "normal", "label": "值班员", "remark": e.get("remark") or "", "text": e.get("text") or ""})
    except Exception:
        pass
    try:
        for e in get_login_guard().status().get("events") or []:
            if isinstance(e, dict):
                events.append({"id": e.get("id"), "source": "login", "type": e.get("type"), "createdAt": e.get("createdAt"), "priority": "high", "label": "登录小管家", "remark": e.get("remark") or "", "text": e.get("text") or ""})
    except Exception:
        pass
    try:
        for a in get_modes_service().status().get("awayAlerts") or []:
            if isinstance(a, dict):
                events.append({"id": a.get("id"), "source": "away", "type": "away_alert", "createdAt": a.get("createdAt"), "priority": "high", "label": "看家小报告", "remark": a.get("remark") or "", "text": a.get("text") or ""})
    except Exception:
        pass
    events.sort(key=lambda e: float(e.get("createdAt") or 0), reverse=True)
    out, seen = [], set()
    for e in events:
        key = e.get("id") or (e.get("source"), e.get("type"), e.get("createdAt"), e.get("remark"))
        if key in seen:
            continue
        seen.add(key)
        out.append(e)
        if len(out) >= limit:
            break
    return out


def _pocket_diary_view() -> dict:
    diary = get_diary_service()
    latest = diary.get_entry() or diary.write_daily(None, auto=True).get("entry")
    entries = diary.list_entries(limit=14)
    weekly = None
    wk_dir = diary.weekly_dir
    try:
        files = sorted(wk_dir.glob("*_weekly.json"))
        if files:
            weekly = _read_json_file(files[-1], None)
    except Exception:
        weekly = None
    return {"ok": True, "latest": latest, "entries": entries, "weekly": weekly, "status": diary.status()}


def _pocket_overview() -> dict:
    modes = get_modes_service().status()
    wm = get_watchman_service().status()
    lg = get_login_guard().status()
    eyes = get_eyes_service().status()
    room = get_room_service().status()
    growth = get_growth_service().status()
    play = get_play_service().status()
    diary_st = get_diary_service().status()
    creator_st = get_creator_service().status()
    screen_st = get_screen_service().status()
    env = _read_json_file(BASE_DIR / "runtime" / "environment.json", {}) or {}
    host = _read_json_file(BASE_DIR / "runtime" / "state.json", {}) or {}
    b = lg.get("browser") or {}
    latest_entry = diary_st.get("latest")
    overview = {
        "ok": True,
        "serverTime": time.time(),
        "proactive": get_proactive_state(),
        "taskVoice": get_task_voice_state(PET_BASE),
        "mode": {"current": modes.get("current"), "label": modes.get("label"), "quiet": modes.get("quiet"), "desc": modes.get("desc"), "since": modes.get("since"), "timers": modes.get("timers"), "focus": modes.get("focus"), "available": modes.get("available")},
        "host": {"bubble": host.get("bubble") or "", "hostTrack": host.get("hostTrack") or "idle", "emotion": host.get("emotion") or "", "sessionActive": bool(host.get("sessionActive"))},
        "screen": {"enabled": screen_st.get("enabled"), "pausedReason": screen_st.get("pausedReason"), "current": screen_st.get("current")},
        "eyes": {"enabled": eyes.get("enabled"), "latestSummary": str(eyes.get("latestSummary") or "")[:260], "hearing": {"enabled": (eyes.get("hearing") or {}).get("enabled"), "label": (eyes.get("hearing") or {}).get("label"), "summary": str((eyes.get("hearing") or {}).get("summary") or "")[:160]}, "camerasOnline": sum(1 for c in (eyes.get("cameras") or {}).values() if isinstance(c, dict) and c.get("online"))},
        "environment": {k: env.get(k) for k in ("rain", "hot", "cold", "night", "temperature", "humidity", "temperatureAvailable", "humidityAvailable", "weather", "updatedAt") if k in env},
        "room": room,
        "watchman": {"enabled": wm.get("enabled"), "activeJobs": wm.get("activeJobs") or [], "batch": wm.get("batch"), "stats": wm.get("stats") or {}, "recent": (wm.get("events") or [])[-4:]},
        "login": {"enabled": lg.get("enabled"), "cookiesPersist": b.get("cookiesPersist"), "sites": [{"label": s.get("label"), "domain": s.get("domain"), "state": s.get("state")} for s in (lg.get("sites") or [])], "events": (lg.get("events") or [])[-3:]},
        "diary": {"entryCount": diary_st.get("entryCount"), "latest": {"date": (latest_entry or {}).get("date"), "title": (latest_entry or {}).get("title"), "mood": (latest_entry or {}).get("mood"), "text": (latest_entry or {}).get("text")}},
        "growth": {"counts": growth.get("counts"), "preferences": [p.get("text") for p in growth.get("preferences", [])[-5:]], "skills": [s.get("title") for s in growth.get("skills", [])[-4:]], "latestReflection": (growth.get("reflections") or [])[-1] if growth.get("reflections") else None},
        "play": {"stats": play.get("stats"), "recent": (play.get("recent") or [])[-4:]},
        "creator": {"stats": creator_st.get("stats"), "items": (creator_st.get("items") or [])[:6]},
        "events": _eyes_events_compact(12),
        "awayAlerts": (modes.get("awayAlerts") or [])[-6:],
        "minutes": {"active": bool((get_minutes_service().status().get("active") or {}).get("id")), "title": ((get_minutes_service().status().get("active") or {}).get("title") or ""), "reason": ""},
    }
    return overview


def _overlay_state() -> dict:
    host = _read_json_file(BASE_DIR / "runtime" / "state.json", {}) or {}
    env = _read_json_file(BASE_DIR / "runtime" / "environment.json", {}) or {}
    modes = get_modes_service().status()
    emotion = str(host.get("emotion") or "")
    host_track = str(host.get("hostTrack") or "idle")
    anim = "idle_breathe"
    if host.get("sessionActive") and host_track in ("thinking", "working_type", "working_tool", "working_browser", "writing", "error_curl", "celebrate"):
        anim = {"error_curl": "sad"}.get(host_track, host_track)
    elif emotion in ("happy", "excited", "love", "proud", "giggle", "wink", "celebrate", "surprised", "sad", "sleepy", "angry"):
        anim = emotion
    if modes.get("current") == "sleep" and not host.get("sessionActive"):
        anim = "sleep_breathe"
    bubble = str(host.get("bubble") or "")
    screen_cur = get_screen_service().current()
    return {"ok": True, "animation": anim, "bubble": bubble, "emotion": emotion, "hostTrack": host_track, "mode": modes.get("current"), "modeLabel": modes.get("label"), "environment": {k: env.get(k) for k in ("rain", "hot", "cold", "night", "temperature", "humidity", "weather") if k in env}, "screenSummary": (screen_cur or {}).get("summary") if isinstance(screen_cur, dict) else "", "updatedAt": time.time()}


def _feature_get(path: str, query: dict) -> tuple[int, dict] | None:
    try:
        if path == "/api/activity":
            def _qint(name: str, default: int) -> int:
                try:
                    return int((query.get(name) or [str(default)])[0])
                except Exception:
                    return default
            def _qfloat(name: str):
                raw = (query.get(name) or [""])[0]
                try:
                    return float(raw) if str(raw).strip() else None
                except Exception:
                    return None
            act = get_activity()
            limit = max(1, min(200, _qint("limit", 40)))
            before = _qint("beforeId", 0) or None
            res = act.query(
                limit=limit,
                before_id=before,
                category=str((query.get("category") or [""])[0]),
                status=str((query.get("status") or [""])[0]),
                q=str((query.get("q") or [""])[0]),
                since=_qfloat("since"),
            )
            res.update({"ok": True, "summary": act.summary(), "now": time.time()})
            return 200, res
        if path == "/api/activity/log":
            day = str((query.get("day") or [""])[0])
            try:
                lines = int((query.get("lines") or ["200"])[0])
            except Exception:
                lines = 200
            return 200, get_activity().read_text_log(day=day, lines=lines)
        if path == "/api/pocket/messages":
            try:
                limit = int((query.get("limit") or ["12"])[0])
            except Exception:
                limit = 12
            return 200, {"ok": True, "messages": get_service().proactive_messages(limit), "serverTime": time.time()}
        if path in ("/api/proactive/state", "/api/pocket/proactive"):
            return 200, get_proactive_state()
        if path in ("/api/task-voice/state", "/api/pocket/task-voice"):
            return 200, get_task_voice_state(PET_BASE)
        if path == "/api/screen/state":
            return 200, get_screen_service().status()
        if path == "/api/modes/state":
            return 200, get_modes_service().status()
        if path == "/api/play/state":
            return 200, get_play_service().status()
        if path == "/api/play/plans":
            return 200, get_play_service().plans()
        if path == "/api/room/state":
            return 200, get_room_service().status()
        if path == "/api/growth/state":
            return 200, get_growth_service().status()
        if path == "/api/diary/state":
            return 200, get_diary_service().status()
        if path == "/api/diary/list":
            limit = int((query.get("limit") or ["20"])[0])
            return 200, {"ok": True, "entries": get_diary_service().list_entries(limit=max(1, min(120, limit)))}
        if path in ("/api/diary/latest", "/api/diary/today"):
            return _diary_action("latest", {}, query)
        if path == "/api/diary/recall":
            return _diary_action("recall", {"query": (query.get("q") or query.get("query") or [""])[0], "limit": int((query.get("limit") or ["6"])[0])}, query)
        if path == "/api/creator/state":
            return 200, get_creator_service().status()
        if path == "/api/overlay/state":
            return 200, _overlay_state()
        if path == "/api/pocket/ping":
            return 200, {"ok": True, "service": "whale-pocket", "time": time.time()}
        if path == "/api/pocket/overview":
            return 200, _pocket_overview()
        if path == "/api/pocket/room":
            return 200, get_room_service().status()
        if path == "/api/pocket/play":
            st = get_play_service().status()
            st["plans"] = get_play_service().plans().get("plans")
            st["games"] = get_play_service().plans().get("games")
            return 200, st
        if path == "/api/pocket/diary":
            return 200, _pocket_diary_view()
        if path == "/api/pocket/growth":
            return 200, get_growth_service().status()
        if path == "/api/pocket/creator":
            return 200, get_creator_service().status()
        if path == "/api/pocket/events":
            return 200, {"ok": True, "events": _eyes_events_compact(30)}
        if path == "/api/pocket/pairing":
            return 200, get_pocket_service().pairing_info()
        if path == "/api/pocket/status":
            return 200, get_pocket_service().status()
        if path == "/api/pocket/status_full":
            return 200, format_pocket_status(get_pocket_service().status(), get_pocket_service().pairing_info(), include_pairing=True)
        if path == "/api/minutes/state":
            return 200, get_minutes_service().status()
        if path == "/api/minutes/list":
            return 200, {"ok": True, "sessions": get_minutes_service().list_sessions(int((query.get("limit") or ["12"])[0]))}
        if path == "/api/minutes/get":
            rec = get_minutes_service().get_session((query.get("id") or [""])[0])
            return 200, {"ok": bool(rec), "record": rec, "text": format_minutes_text(get_minutes_service().status(), rec) if rec else "没有找到这条小记。"}
    except Exception as exc:  # noqa: BLE001
        log.exception("feature GET %s failed", path)
        return 500, {"ok": False, "error": f"server_error: {type(exc).__name__}: {str(exc)[:120]}"}
    return None


def _feature_post(path: str, body: dict) -> tuple[int, dict] | None:
    try:
        if path == "/api/proactive/quiet_hours":
            st = set_proactive_quiet_hours_global(
                bool(body.get("enabled")) if "enabled" in body else None,
                start=body.get("start"), end=body.get("end"), source="hub",
            )
            return (200 if st.get("ok", True) else 400), st
        if path in ("/api/proactive/toggle", "/api/pocket/proactive"):
            source = "phone" if path.startswith("/api/pocket") else "hub"
            qraw = body.get("quietHours") if isinstance(body.get("quietHours"), dict) else body.get("quiet_hours") if isinstance(body.get("quiet_hours"), dict) else None
            if qraw is not None or str(body.get("action") or "") == "quiet_hours":
                q = qraw if isinstance(qraw, dict) else body
                st = set_proactive_quiet_hours_global(
                    bool(q["enabled"]) if "enabled" in q else None,
                    start=q.get("start"), end=q.get("end"), source=source,
                )
                return (200 if st.get("ok", True) else 400), st
            enabled = bool(body.get("enabled")) if "enabled" in body else None
            return 200, set_proactive_global(enabled, source=source)
        if path in ("/api/task-voice/toggle", "/api/pocket/task-voice"):
            enabled = bool(body.get("enabled")) if "enabled" in body else None
            source = "phone" if path.startswith("/api/pocket") else "hub"
            return 200, set_task_voice_global(enabled, source=source)
        if path == "/api/proactive/say":
            text = str(body.get("text") or "").strip()
            if not text:
                return 400, {"ok": False, "error": "empty_text"}
            meta = body.get("meta") if isinstance(body.get("meta"), dict) else {}
            res = get_service().record_proactive(
                text,
                source=str(body.get("source") or "senses"),
                trigger=str(body.get("trigger") or ""),
                emotion=str(body.get("emotion") or ""),
                event_id=str(body.get("eventId") or body.get("event_id") or ""),
                reason=str(body.get("reason") or "delivered"),
                title=str(body.get("title") or ""),
                meta=meta,
            )
            try:
                log.info("proactive say ok=%s turn=%s memory=%s chars=%s", res.get("ok"), res.get("turnId"), res.get("memoryAdded"), len(text))
            except Exception:
                pass
            return (200 if res.get("ok") else 400), res
        if path == "/api/screen/look":
            return _screen_look()
        if path == "/api/screen/ask":
            q = str(body.get("question") or body.get("text") or "").strip()
            if not q:
                return 400, {"ok": False, "error": "empty_question"}
            res = get_screen_service().ask(q)
            log.info("screen ask ok=%s chars=%s", res.get("ok"), len(str(res.get("answer") or "")))
            return 200, res
        if path == "/api/screen/toggle":
            scr = get_screen_service()
            enabled = bool(body.get("enabled")) if "enabled" in body else (not scr.enabled)
            res = scr.set_enabled(enabled)
            log.info("screen toggle enabled=%s", enabled)
            return 200, res
        if path == "/api/screen/proactive":
            scr = get_screen_service()
            enabled = bool(body.get("enabled")) if "enabled" in body else (not scr.proactive)
            return 200, scr.set_proactive(enabled)
        if path == "/api/modes/set":
            mode = str(body.get("mode") or body.get("name") or "").strip().lower()
            st = get_modes_service().set_mode(mode, source=str(body.get("source") or "user"))
            log.info("mode set -> %s", mode)
            return 200, {"ok": True, "status": st}
        if path == "/api/modes/enabled":
            modes = get_modes_service()
            enabled = bool(body.get("enabled")) if "enabled" in body else (not modes.enabled)
            return 200, modes.set_enabled(enabled)
        if path == "/api/modes/timer":
            modes = get_modes_service()
            sec = body.get("seconds")
            try:
                if sec is not None:
                    res = modes.add_timer(0, str(body.get("label") or "计时"), seconds=float(sec))
                else:
                    res = modes.add_timer(float(body.get("minutes") or 0), str(body.get("label") or "计时"))
            except (ValueError, TypeError) as exc:
                return 400, {"ok": False, "error": "invalid_timer", "message": str(exc)}
            return 200, res
        if path == "/api/modes/timer/cancel":
            return 200, {"ok": get_modes_service().cancel_timer(str(body.get("id") or body.get("timerId") or ""))}
        if path == "/api/modes/snooze_focus":
            return 200, {"ok": True, "status": get_modes_service().snooze_focus(body.get("minutes"))}
        if path == "/api/play/exercise/start":
            return _play_action("exercise_start", body)
        if path == "/api/play/exercise/complete":
            return _play_action("exercise_complete", body)
        if path == "/api/play/draw/start":
            return _play_action("draw_start", body)
        if path == "/api/play/draw/hint":
            return _play_action("draw_hint", body)
        if path == "/api/play/draw/guess":
            return _play_action("draw_guess", body)
        if path == "/api/play/quiz/start":
            return _play_action("quiz_start", body)
        if path == "/api/play/quiz/answer":
            return _play_action("quiz_answer", body)
        if path == "/api/room/action":
            return _room_action(str(body.get("action") or ""), body)
        if path == "/api/growth/preference":
            return _growth_action("remember", body)
        if path == "/api/growth/preference/delete":
            return _growth_action("forget", body)
        if path == "/api/growth/skill":
            return _growth_action("learn_skill", body)
        if path == "/api/growth/reflect":
            return _growth_action("reflect", body)
        if path == "/api/diary/write":
            return _diary_action("write", body)
        if path == "/api/diary/weekly":
            return _diary_action("weekly", body)
        if path == "/api/diary/recall":
            return _diary_action("recall", body)
        if path == "/api/creator/stickers":
            return _creator_action("stickers", body)
        if path == "/api/creator/comic":
            return _creator_action("comic", body)
        if path == "/api/creator/radio":
            return _creator_action("radio", body)
        # ---------- 口袋接口（手机通过中转或本机局域网调用同一套逻辑）
        if path == "/api/pocket/chat":
            text = str(body.get("text") or "").strip()
            if not text:
                return 400, {"ok": False, "error": "empty_input", "message": "想对鲸鲸说什么呢？"}
            if len(text) > 1000:
                return 400, {"ok": False, "error": "too_long", "message": "一次说太多啦，精简到 1000 字以内好不好～"}
            svc = get_service()
            try:
                result = svc.chat(text)
            except BusyError as exc:
                return 409, {"ok": False, "error": "busy", "message": "鲸鲸正在认真处理另一件事，等一小会儿再和她说吧～"}
            try:
                _log_chat_turn_activity(text, result, source="pocket")
            except Exception:
                pass
            try:
                get_growth_service().maybe_capture_from_chat(text)
            except Exception:
                pass
            log.info("pocket chat ok=%s dur=%ss", result.get("ok"), result.get("durationSec"))
            reply = result.get("reply") or result.get("replyText") or ""
            return 200, {"ok": bool(result.get("ok", True)), "reply": reply, "tools": result.get("tools") or [], "durationSec": result.get("durationSec"), "ackText": result.get("ackText") or "", "room": get_room_service().status() if result.get("ok") else None}
        if path == "/api/pocket/mode":
            mode = str(body.get("mode") or "").strip().lower()
            try:
                st = get_modes_service().set_mode(mode, source="phone")
            except ValueError as exc:
                return 400, {"ok": False, "error": "invalid_mode", "message": str(exc)}
            return 200, {"ok": True, "status": st}
        if path == "/api/pocket/timer":
            if str(body.get("action") or "").lower() in ("cancel", "remove", "delete"):
                return 200, {"ok": get_modes_service().cancel_timer(str(body.get("id") or body.get("timerId") or "")), "status": get_modes_service().status()}
            return _feature_post("/api/modes/timer", body) or (400, {"ok": False})
        if path == "/api/pocket/room":
            return _room_action(str(body.get("action") or ""), body)
        if path == "/api/pocket/play":
            return _play_action(str(body.get("action") or "status"), body)
        if path == "/api/pocket/diary":
            return _diary_action(str(body.get("action") or "latest"), body)
        if path == "/api/pocket/growth":
            return _growth_action(str(body.get("action") or "status"), body)
        if path == "/api/pocket/creator":
            return _creator_action(str(body.get("action") or "status"), body)
        if path == "/api/pocket/pairing/reset":
            return 200, get_pocket_service().reset_pairing()
        if path == "/api/pocket/toggle":
            pk = get_pocket_service()
            enabled = bool(body.get("enabled")) if "enabled" in body else (not pk.enabled)
            return 200, pk.set_enabled(enabled)
        if path == "/api/minutes/start":
            return 200, get_minutes_service().start(str(body.get("kind") or "meeting"), str(body.get("title") or ""))
        if path == "/api/minutes/note":
            return 200, get_minutes_service().add_note(str(body.get("text") or ""))
        if path == "/api/minutes/stop":
            return 200, get_minutes_service().stop(str(body.get("note") or ""))
        if path == "/api/minutes/list":
            return 200, {"ok": True, "sessions": get_minutes_service().list_sessions(int(body.get("limit") or 12))}
        if path == "/api/minutes/get":
            rec = get_minutes_service().get_session(str(body.get("id") or ""))
            return 200, {"ok": bool(rec), "record": rec, "text": format_minutes_text(get_minutes_service().status(), rec) if rec else "没有找到这条小记。"}
        if path == "/api/pocket/minutes":
            act = str(body.get("action") or "status").lower()
            if act in ("start", "begin"):
                return 200, get_minutes_service().start(str(body.get("kind") or "meeting"), str(body.get("title") or ""))
            if act in ("note", "add_note"):
                return 200, get_minutes_service().add_note(str(body.get("text") or ""))
            if act in ("stop", "finish"):
                return 200, get_minutes_service().stop(str(body.get("note") or ""))
            if act == "list":
                return 200, {"ok": True, "sessions": get_minutes_service().list_sessions(int(body.get("limit") or 12))}
            rec = get_minutes_service().get_session(str(body.get("id") or "")) if body.get("id") else None
            return 200, ({"ok": True, "record": rec, "status": get_minutes_service().status()} if rec else get_minutes_service().status())
    except Exception as exc:  # noqa: BLE001
        log.exception("feature POST %s failed", path)
        return 500, {"ok": False, "error": f"server_error: {type(exc).__name__}: {str(exc)[:120]}"}
    return None


_FEATURE_ACTIVITY: dict[str, tuple[str, str]] = {
    "/api/screen/look": ("screen", "看屏幕"),
    "/api/screen/ask": ("screen", "替你看屏幕"),
    "/api/screen/toggle": ("settings", "同桌鲸鲸开关"),
    "/api/screen/proactive": ("settings", "同桌鲸鲸主动搭话开关"),
    "/api/modes/set": ("modes", "切换鲸鲸模式"),
    "/api/modes/enabled": ("settings", "鲸鲸模式开关"),
    "/api/modes/timer": ("modes", "设置计时器"),
    "/api/modes/timer/cancel": ("modes", "取消计时器"),
    "/api/modes/snooze_focus": ("modes", "推迟专注伸展提醒"),
    "/api/play/exercise/start": ("play", "开始一起动一动"),
    "/api/play/exercise/complete": ("play", "完成一起动一动"),
    "/api/play/draw/start": ("play", "开始你画我猜"),
    "/api/play/draw/hint": ("play", "你画我猜提示"),
    "/api/play/draw/guess": ("play", "猜你画的画"),
    "/api/play/quiz/start": ("play", "开始英语角"),
    "/api/play/quiz/answer": ("play", "英语角答题"),
    "/api/room/action": ("room", "小屋互动"),
    "/api/growth/preference": ("growth", "记下相处偏好"),
    "/api/growth/preference/delete": ("growth", "忘掉一条偏好"),
    "/api/growth/skill": ("growth", "学会一项技能"),
    "/api/growth/reflect": ("growth", "写反思"),
    "/api/diary/write": ("diary", "写日记"),
    "/api/diary/weekly": ("diary", "生成周报"),
    "/api/creator/stickers": ("creator", "做表情包"),
    "/api/creator/comic": ("creator", "画四格漫画"),
    "/api/creator/radio": ("creator", "录鲸鲸电台"),
    "/api/minutes/start": ("minutes", "开始陪看/会议小记"),
    "/api/minutes/note": ("minutes", "记下小记要点"),
    "/api/minutes/stop": ("minutes", "整理小记"),
    "/api/pocket/mode": ("modes", "手机切换鲸鲸模式"),
    "/api/pocket/timer": ("modes", "手机设置计时器"),
    "/api/pocket/room": ("room", "手机 · 小屋互动"),
    "/api/pocket/play": ("play", "手机 · 鲸鲸玩伴"),
    "/api/pocket/diary": ("diary", "手机 · 日记"),
    "/api/pocket/growth": ("growth", "手机 · 成长"),
    "/api/pocket/creator": ("creator", "手机 · 创作工坊"),
    "/api/pocket/minutes": ("minutes", "手机 · 陪看/会议小记"),
    "/api/pocket/toggle": ("settings", "口袋鲸鲸远程开关"),
    "/api/pocket/pairing/reset": ("settings", "重置口袋鲸鲸配对码"),
}

_ROOM_ACTION_LABELS = {
    "feed": "投喂鲸鲸", "pet": "摸摸鲸鲸", "checkin": "小屋签到", "buy": "买家具",
    "equip": "摆放家具", "unequip": "收起家具", "toggle_item": "整理家具",
}


def _log_chat_turn_activity(user_text: str, result: dict, *, source: str = "chat") -> None:
    try:
        ok = bool(result.get("ok"))
        reply = str(result.get("reply") or result.get("replyText") or "")
        err = result.get("error")
        detail = reply if ok else f"这一轮没有完成：{err or '未知错误'}"
        _log_activity(
            "chat",
            "reply" if ok else "error",
            f"你说：{_short_text(user_text, 56)}",
            detail,
            status="ok" if ok else "error",
            visibility="message",
            source=source,
            related_id=f"turn:{result.get('turnId', '')}",
            meta={
                "turnId": result.get("turnId"), "tools": result.get("tools") or [],
                "durationSec": result.get("durationSec"), "memoryCount": result.get("memoryCount"),
                "cancelled": bool(result.get("cancelled")), "messageKind": "chat",
                "displaySource": "pocket" if source == "pocket" else "desktop",
            },
        )
    except Exception:
        log.debug("chat activity failed", exc_info=True)


def _log_feature_post_activity(path: str, body: dict, code: int, payload: dict) -> None:
    """把通过 HTTP 触发的小书桌/手机操作写进活动账本（只记安全摘要，绝不记图片 base64）。"""
    try:
        cat, base_title = _FEATURE_ACTIVITY.get(path, ("", ""))
        if not cat:
            return
        if not isinstance(payload, dict):
            payload = {}
        ok = code < 400 and payload.get("ok") is not False
        status = "ok" if ok else "error"
        title = base_title
        detail = str(payload.get("remark") or payload.get("reply") or payload.get("message") or payload.get("answer") or payload.get("error") or "")
        meta: dict = {}
        action = str(body.get("action") or "").strip().lower()
        for key in ("mode", "kind", "period", "minutes", "seconds", "label", "title", "name"):
            if body.get(key) not in (None, ""):
                meta[key] = _short_text(body.get(key), 60)
        if path == "/api/modes/set":
            st = payload.get("status") if isinstance(payload.get("status"), dict) else {}
            title = f"切换鲸鲸模式 → {st.get('label') or body.get('mode') or '?'}"
            detail = str(st.get("desc") or "") if ok else str(payload.get("message") or payload.get("error") or "")
        elif path in ("/api/modes/timer", "/api/pocket/timer"):
            if str(body.get("action") or "").lower() in ("cancel", "remove", "delete"):
                title = "取消计时器"
            else:
                title = f"设置计时器 · {body.get('label') or '计时'} {body.get('minutes') or body.get('seconds') or ''}"
        elif path == "/api/screen/look":
            obs = payload.get("observation") if isinstance(payload.get("observation"), dict) else {}
            if str(payload.get("skipped") or "") == "sensitive_window":
                title = "看屏幕 · 遇到隐私窗口，她闭上了眼睛"
                detail = str(payload.get("reason") or "")
                meta["skipped"] = "sensitive_window"
            elif str(payload.get("skipped") or "") == "unchanged":
                title = "看屏幕 · 画面没变化，没有重新分析"
                detail = "省略一次不必要的观察"
                meta["skipped"] = "unchanged"
            else:
                detail = str(obs.get("summary") or payload.get("error") or "")
                meta["notified"] = bool(payload.get("notified"))
                if obs.get("activityLabel"):
                    meta["activityLabel"] = str(obs.get("activityLabel"))
        elif path == "/api/screen/ask":
            title = f"替你看屏幕：{_short_text(body.get('question'), 36)}"
            meta["notified"] = False
        elif path == "/api/screen/toggle":
            title = ("开启" if payload.get("enabled") else "关闭") + "同桌鲸鲸（屏幕共视）"
            meta["enabled"] = bool(payload.get("enabled"))
        elif path == "/api/screen/proactive":
            title = ("开启" if payload.get("proactive") else "关闭") + "同桌鲸鲸主动搭话"
        elif path == "/api/play/exercise/start":
            title = f"一起动一动 · 开始 {body.get('kind') or '拉伸'}"
            detail = str(payload.get("remark") or (payload.get("plan") or {}).get("name") or "")
        elif path == "/api/play/exercise/complete":
            title = "一起动一动 · 完成，奖励小鱼干"
            detail = str(payload.get("remark") or f"+{payload.get('coins', '')} 小鱼干")
        elif path == "/api/play/draw/start":
            title = "你画我猜 · 开始"; detail = str(payload.get("hint") or payload.get("message") or payload.get("prompt") or "")
        elif path == "/api/play/draw/guess":
            title = f"猜你画的画：{_short_text(payload.get('guess') or payload.get('word') or body.get('word') or '', 24)}"
            detail = str(payload.get("remark") or payload.get("message") or f"correct={payload.get('correct')}")
        elif path == "/api/play/quiz/answer":
            title = "英语角 · 回答一题"; detail = str(payload.get("remark") or payload.get("explanation") or "")
        elif path in ("/api/room/action", "/api/pocket/room"):
            act_label = _ROOM_ACTION_LABELS.get(action, action or "互动")
            title = f"{'手机 · ' if path.startswith('/api/pocket') else ''}小屋 · {act_label}"
            detail = str(payload.get("message") or payload.get("remark") or "")
            if payload.get("coins") is not None:
                meta["coins"] = payload.get("coins")
        elif path == "/api/growth/preference":
            title = "记下一条相处偏好"; detail = _short_text(body.get("text") or payload.get("message") or "", 220)
        elif path == "/api/growth/preference/delete":
            title = "忘掉一条相处偏好"; detail = _short_text(body.get("text") or body.get("id") or payload.get("message") or "", 120)
        elif path == "/api/growth/skill":
            title = "学会一项技能"; detail = _short_text(body.get("title") or payload.get("message") or "", 160)
        elif path == "/api/growth/reflect":
            period = str(body.get("period") or "weekly")
            title = f"写{'周' if period == 'weekly' else '日'}反思"
            detail = _short_text(payload.get("message") or (payload.get("reflection") or {}).get("text") if isinstance(payload.get("reflection"), dict) else payload.get("message") or "", 260)
        elif path == "/api/diary/write":
            title = "写日记"; detail = _short_text((payload.get("entry") or {}).get("title") if isinstance(payload.get("entry"), dict) else payload.get("title") or payload.get("message") or "", 160)
        elif path == "/api/diary/weekly":
            title = "生成周报"; detail = _short_text(payload.get("title") or payload.get("message") or "", 180)
        elif path == "/api/creator/stickers":
            title = "创作工坊 · 做表情包"; detail = _short_text(payload.get("title") or payload.get("message") or body.get("kind") or "", 160)
        elif path == "/api/creator/comic":
            title = "创作工坊 · 画四格漫画"; detail = _short_text(payload.get("title") or payload.get("message") or "", 160)
        elif path == "/api/creator/radio":
            title = f"创作工坊 · 录鲸鲸电台（{body.get('kind') or 'daily'}）"; detail = _short_text(payload.get("title") or payload.get("message") or "", 180)
        elif path == "/api/minutes/start":
            title = f"开始{'陪看' if str(body.get('kind')) == 'watch' else '会议'}小记"; detail = _short_text(body.get("title") or payload.get("message") or "", 100)
        elif path == "/api/minutes/note":
            title = "陪看/会议小记 · 记下一条要点"; detail = _short_text(body.get("text") or payload.get("message") or "", 220)
        elif path == "/api/minutes/stop":
            title = "陪看/会议小记 · 整理完成"; detail = _short_text(payload.get("remark") or payload.get("title") or payload.get("message") or "", 220)
        elif path == "/api/pocket/mode":
            title = f"手机切换鲸鲸模式 → {body.get('mode') or '?'}"
        elif path == "/api/pocket/toggle":
            title = ("手机开启" if body.get("enabled") else "手机关闭") + "口袋鲸鲸远程入口"
        if not detail:
            detail = "完成" if ok else "失败，没有进一步说明"
        _log_activity(
            cat, "action" if ok else "failed", title, detail,
            status=status, visibility="user",
            source="pocket" if path.startswith("/api/pocket") else "hub",
            meta={**meta, "route": path, "action": action} if action else {**meta, "route": path},
        )
    except Exception:
        log.debug("feature activity log failed", exc_info=True)


class ChatHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class Handler(BaseHTTPRequestHandler):
    server_version = "WhaleChat/1.0"

    def log_message(self, fmt: str, *args) -> None:  # noqa: A003
        log.debug("%s - %s", self.address_string(), fmt % args)

    def _send(self, code: int, payload: dict) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("Access-Control-Allow-Origin", self._cors_origin())
        self.send_header("Vary", "Origin")
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:
            pass

    def _send_bytes(self, code: int, body: bytes, content_type: str, *, cache: str = "no-cache", extra_headers: dict | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", cache)
        self.send_header("X-Content-Type-Options", "nosniff")
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        try:
            self.wfile.write(body)
        except Exception:
            pass

    def _serve_static(self, raw_path: str) -> bool:
        """提供 Hub 网页、创作工坊产物与预生成动画素材（只读、防目录穿越）。"""
        mime = {
            ".html": "text/html; charset=utf-8", ".css": "text/css; charset=utf-8", ".js": "application/javascript; charset=utf-8",
            ".mjs": "application/javascript; charset=utf-8", ".json": "application/json; charset=utf-8", ".png": "image/png", ".jpg": "image/jpeg",
            ".jpeg": "image/jpeg", ".gif": "image/gif", ".webp": "image/webp", ".svg": "image/svg+xml", ".ico": "image/x-icon",
            ".mp3": "audio/mpeg", ".wav": "audio/wav", ".webmanifest": "application/manifest+json", ".txt": "text/plain; charset=utf-8",
            ".md": "text/markdown; charset=utf-8", ".woff2": "font/woff2",
        }
        path = unquote(raw_path)
        routes = (
            ("/hub", BASE_DIR / "hub", "no-cache", "index.html"),
            ("/creator", BASE_DIR / "runtime" / "creator", "public, max-age=300", None),
            ("/web_assets", BASE_DIR / "assets" / "web", "public, max-age=3600", None),
            ("/diary", BASE_DIR / "runtime" / "diary" / "export", "no-cache", None),
            ("/pocket_app", BASE_DIR / "pocket", "no-cache", "index.html"),
        )
        for prefix, root, cache, default in routes:
            if path == prefix or path.startswith(prefix + "/"):
                rel = path[len(prefix):].lstrip("/")
                if not rel and default:
                    rel = default
                if not rel:
                    self._send_bytes(302, b"", "text/plain", extra_headers={"Location": prefix + "/"})
                    return True
                try:
                    root_res = root.resolve()
                    full = (root_res / rel).resolve()
                    if not str(full).startswith(str(root_res)) or not full.is_file():
                        self._send(404, {"ok": False, "error": "not_found"})
                        return True
                    data = full.read_bytes()
                    ctype = mime.get(full.suffix.lower(), "application/octet-stream")
                    self._send_bytes(200, data, ctype, cache=cache)
                    return True
                except Exception:
                    self._send(404, {"ok": False, "error": "not_found"})
                    return True
        return False

    def _json_body(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0") or 0)
            if length <= 0 or length > 1_500_000:
                return {}
            raw = self.rfile.read(length)
            data = json.loads(raw.decode("utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception:
            return {}

    def _cors_origin(self) -> str:
        """允许本机回环页面（Hub 8791、DSH Web 等）读取本机 API；不信任外站 Origin。"""
        origin = str(self.headers.get("Origin") or "").strip()
        try:
            u = urlparse(origin)
            if u.scheme in ("http", "https") and (u.hostname or "").lower() in ("127.0.0.1", "localhost", "::1"):
                return origin
        except Exception:
            pass
        return "http://127.0.0.1:8791"

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", self._cors_origin())
        self.send_header("Vary", "Origin")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        query = parse_qs(parsed.query)
        try:
            if self._serve_static(self.path.split("?", 1)[0]):
                return
            feat = _feature_get(path, query)
            if feat is not None:
                self._send(feat[0], feat[1])
                return
            service = get_service()
            if path in ("/", "/api/health"):
                st = service.status()
                self._send(200, {"ok": True, "service": "whale-pet-dialogue", "alive": True, "status": st})
            elif path == "/api/status":
                self._send(200, {"ok": True, **service.status()})
            elif path == "/api/history":
                try:
                    limit = int((query.get("limit") or ["30"])[0])
                except Exception:
                    limit = 30
                self._send(200, {"ok": True, "turns": service.history(limit)})
            elif path == "/api/memory":
                self._send(200, {"ok": True, **service.memory_view()})
            elif path == "/api/persona":
                self._send(200, {"ok": True, "persona": service.persona_view()})
            elif path == "/api/events":
                self._send(200, {"ok": True, "events": []})
            elif path == "/api/interaction/state":
                try:
                    since_say = int((query.get("sinceSay") or ["0"])[0])
                except Exception:
                    since_say = 0
                st = service.interactions.state(since_say=since_say)
                self._send(200, {"ok": True, "busy": service.busy, "activity": service.activity_view(), **st})
            elif path == "/api/interaction/questions":
                self._send(200, {"ok": True, "questions": service.interactions.all_questions()})
            elif path == "/api/eyes/state":
                st_eyes = get_eyes_service().status()
                try:
                    st_eyes["modes"] = get_modes_service().brief()
                except Exception:
                    pass
                self._send(200, st_eyes)
            elif path == "/api/eyes/hearing":
                self._send(200, get_eyes_service().listen())
            elif path == "/api/watchman/state":
                self._send(200, get_watchman_service().status())
            elif path == "/api/login/state":
                self._send(200, get_login_guard().status())
            elif path == "/api/eyes/listen":
                self._send(200, get_eyes_service().listen())
            elif path == "/api/eyes/journal":
                try:
                    limit = int((query.get("limit") or ["10"])[0])
                except Exception:
                    limit = 10
                eyes = get_eyes_service()
                self._send(200, {"ok": True, "entries": eyes.journal(limit), "status": eyes.status()})
            else:
                self._send(404, {"ok": False, "error": "not_found"})
        except Exception as exc:  # noqa: BLE001
            log.exception("GET %s failed", path)
            self._send(500, {"ok": False, "error": f"server_error: {exc}"})

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path.rstrip("/") or "/"
        body = self._json_body()
        service = get_service()
        try:
            feat = _feature_post(path, body)
            if feat is not None:
                _log_feature_post_activity(path, body, feat[0], feat[1])
                self._send(feat[0], feat[1])
                return
            if path == "/api/host/launch_app":
                # 鲸鲸在 DSH headless 会话里调用的桌面软件启动代理：
                # headless 任务结束时可能清理它的子进程树，所以由常驻的本服务来启动；
                # 只接受本机回环请求，手机中转白名单不包含这个路径。
                client = str((self.client_address or [""])[0])
                if client not in ("127.0.0.1", "::1", "localhost"):
                    self._send(403, {"ok": False, "error": "local_only"})
                    return
                try:
                    exe = str(body.get("exe") or "").strip()
                    p = Path(exe)
                    if not exe or not p.is_absolute() or p.suffix.lower() != ".exe" or not p.is_file():
                        self._send(400, {"ok": False, "error": "invalid_exe", "message": "需要本机已存在的 .exe 绝对路径"})
                        return
                    args = str(body.get("args") or "")
                    cwd = str(body.get("cwd") or "").strip()
                    cp = Path(cwd) if cwd else p.parent
                    if not cp.is_absolute() or not cp.is_dir():
                        cp = p.parent
                    os.startfile(str(p), "open", args, str(cp))
                    log.info("host launch app ok name=%s", p.name)
                    self._send(200, {"ok": True, "launched": True, "exe": str(p), "cwd": str(cp)})
                except Exception as exc:
                    log.warning("host launch app failed: %s", str(exc)[:160])
                    self._send(500, {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:160]}"})
                return
            if path == "/api/host/pet_window":
                # DSH 左侧「鲸鲸小书桌」面板控制桌宠窗口；只接受本机回环请求。
                client = str((self.client_address or [""])[0])
                if client not in ("127.0.0.1", "::1", "localhost"):
                    self._send(403, {"ok": False, "error": "local_only"})
                    return
                action = str(body.get("action") or "").strip().lower()
                action_map = {"show": "show", "hide": "hide", "open_chat": "open_chat_panel", "status": "status"}
                if action not in action_map:
                    self._send(400, {"ok": False, "error": "invalid_action", "message": "action 支持 show / hide / open_chat / status"})
                    return
                try:
                    rt = BASE_DIR / "runtime"
                    cmd_id = uuid.uuid4().hex[:12]
                    payload = {"id": cmd_id, "action": action_map[action], "ts": time.time()}
                    tmp = rt / f"pet_command.json.tmp.{os.getpid()}.{cmd_id}"
                    tmp.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
                    os.replace(tmp, rt / "pet_command.json")
                    state_path = rt / "pet_window_state.json"
                    state: dict = {}
                    deadline = time.time() + 6.0
                    while time.time() < deadline:
                        time.sleep(0.12)
                        try:
                            state = json.loads(state_path.read_text(encoding="utf-8-sig"))
                        except Exception:
                            state = {}
                        if str(state.get("lastCommandId") or "") == cmd_id:
                            break
                    if str(state.get("lastCommandId") or "") != cmd_id:
                        self._send(504, {"ok": False, "error": "pet_not_responding", "message": "桌宠没有在 6 秒内响应；可能没在运行。"})
                        return
                    if state.get("lastCommandError"):
                        self._send(502, {"ok": False, "error": str(state.get("lastCommandError")), "state": state})
                        return
                    self._send(200, {"ok": True, "action": action, "state": state})
                except Exception as exc:
                    log.warning("pet window command failed: %s", str(exc)[:160])
                    self._send(500, {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:160]}"})
                return
            if path == "/api/chat":
                text = str(body.get("text") or "").strip()
                if not text:
                    self._send(400, {"ok": False, "error": "empty_input"})
                    return
                try:
                    display = str(body.get("displayText") or "").strip() or None
                    result = service.chat(text, display)
                except BusyError as exc:
                    self._send(409, {"ok": False, "error": "busy", "message": str(exc)})
                    return
                log.info(
                    "chat turn ok=%s dur=%ss sid=%s memory=%s",
                    result.get("ok"),
                    result.get("durationSec"),
                    str(result.get("sessionId"))[:18],
                    result.get("memoryCount"),
                )
                _log_chat_turn_activity(text, result, source="chat")
                self._send(200, result)
            elif path == "/api/chat/cancel":
                res = service.cancel_current()
                log.info("cancel request ok=%s killed=%s dropped=%s", res.get("ok"), res.get("killedProcess"), res.get("droppedInterjections"))
                self._send(200 if res.get("ok") else 409, res)
            elif path == "/api/memory/delete":
                mid = str(body.get("id") or "")
                ok = service.memory.delete(mid) if mid else False
                self._send(200, {"ok": ok, "count": service.memory.count()})
            elif path == "/api/reload_persona":
                persona = service.composer.reload()
                self._send(200, {"ok": True, "persona": persona})
            elif path == "/api/chat/interject":
                text = str(body.get("text") or "").strip()
                if not text:
                    self._send(400, {"ok": False, "error": "empty_interjection"})
                    return
                if not service.busy:
                    self._send(409, {"ok": False, "error": "not_busy", "message": "她刚好忙完啦，这句话没能插进去，请再发一次～"})
                    return
                added = service.interactions.add_interjection(text)
                if added.get("ok"):
                    log.info("interjection queued id=%s chars=%s", added["interjection"]["id"], len(text))
                self._send(200 if added.get("ok") else 400, added)
            elif path == "/api/interaction/ask":
                question = str(body.get("question") or "").strip()
                if not question:
                    self._send(400, {"ok": False, "error": "empty_question"})
                    return
                opts = body.get("options")
                if isinstance(opts, str):
                    opts = [x.strip() for x in opts.replace("；", "、").split("、") if x.strip()]
                allow = body.get("allowFreeText", body.get("allow_free_text", True))
                try:
                    timeout = float(body.get("timeoutSec", body.get("timeout_sec", 300)) or 300)
                except Exception:
                    timeout = 300.0
                log.info("ask_user pending question chars=%s options=%s timeout=%s", len(question), len(opts or []), timeout)
                res = service.interactions.ask(
                    question,
                    options=opts if isinstance(opts, list) else None,
                    allow_free_text=bool(allow),
                    timeout_sec=timeout,
                    kind=str(body.get("kind") or "question"),
                )
                log.info("ask_user resolved ok=%s answered=%s timedOut=%s", res.get("ok"), res.get("answered"), res.get("timedOut"))
                self._send(200, res)
            elif path == "/api/interaction/answer":
                qid = str(body.get("questionId") or body.get("question_id") or body.get("id") or "")
                res = service.interactions.answer(qid, str(body.get("answer") or ""))
                if res.get("ok"):
                    log.info("ask_user answered questionId=%s", res.get("questionId"))
                self._send(200 if res.get("ok") else 409, res)
            elif path == "/api/interaction/cancel":
                qid = str(body.get("questionId") or body.get("question_id") or "")
                ok = service.interactions.cancel_pending_question(qid)
                self._send(200, {"ok": ok})
            elif path == "/api/interaction/inbox/pull":
                try:
                    limit = int(body.get("limit", 5) or 5)
                except Exception:
                    limit = 5
                msgs = service.interactions.pull_interjections(limit=limit, mark_delivered=True)
                self._send(200, {"ok": True, "messages": msgs, "busy": service.busy})
            elif path == "/api/interaction/say":
                text = str(body.get("text") or "").strip()
                if not text:
                    self._send(400, {"ok": False, "error": "empty_say"})
                    return
                if not service.busy:
                    self._send(409, {"ok": False, "error": "not_busy"})
                    return
                added = service.interactions.add_say(text)
                if added.get("ok"):
                    log.info("progress said seq=%s chars=%s", added["message"]["seq"], len(text))
                self._send(200 if added.get("ok") else 400, added)
            elif path == "/api/eyes/look":
                eyes = get_eyes_service()
                camera = str(body.get("camera") or "").strip() or None
                if body.get("force", True):
                    res = eyes.look(camera, reason="tool")
                else:
                    res = eyes.observe(force=False, camera=camera, reason="tool")
                log.info("eyes look ok=%s analyzed=%s", res.get("ok"), sum(1 for o in res.get("observations", []) if o.get("analyzed")))
                try:
                    obs = [o for o in (res.get("observations") or []) if isinstance(o, dict)]
                    desc = " / ".join(str(o.get("description") or o.get("summary") or "") for o in obs if o.get("description") or o.get("summary"))[:300]
                    _log_activity("sense", "look", "看了一眼摄像头/感官", desc or str(res.get("error") or "没有可用摄像头或没有新画面"), status="ok" if res.get("ok") else "error", visibility="user", source="eyes", meta={"camera": camera or "all", "analyzed": sum(1 for o in obs if o.get("analyzed"))})
                except Exception:
                    pass
                self._send(200, res)
            elif path == "/api/eyes/ask":
                eyes = get_eyes_service()
                question = str(body.get("question") or body.get("text") or "").strip()
                camera = str(body.get("camera") or "").strip() or None
                res = eyes.ask(question, camera)
                log.info("eyes ask ok=%s chars=%s", res.get("ok"), len(str(res.get("answer") or "")))
                try:
                    _log_activity("sense", "ask", f"替你看了看：{_short_text(question, 40)}", str(res.get("answer") or res.get("error") or "")[:500], status="ok" if res.get("ok") else "error", visibility="user", source="eyes")
                except Exception:
                    pass
                self._send(200, res)
            elif path == "/api/eyes/toggle":
                eyes = get_eyes_service()
                enabled = bool(body.get("enabled")) if "enabled" in body else (not eyes.enabled)
                res = eyes.set_enabled(enabled)
                log.info("eyes toggle enabled=%s", enabled)
                _log_activity("settings", "toggle", ("开启" if enabled else "关闭") + "鲸鲸的感官（眼睛/耳朵）", "", status="ok", visibility="user", source="hub")
                self._send(200, res)
            elif path == "/api/eyes/proactive":
                eyes = get_eyes_service()
                enabled = bool(body.get("enabled")) if "enabled" in body else (not eyes.proactive)
                _log_activity("settings", "toggle", ("开启" if enabled else "关闭") + "鲸鲸的感官主动搭话", "", status="ok", visibility="user", source="hub")
                self._send(200, eyes.set_proactive(enabled))
            elif path == "/api/eyes/cameras/refresh":
                self._send(200, get_eyes_service().refresh_cameras())
            elif path == "/api/watchman/toggle":
                svc = get_watchman_service()
                enabled = bool(body.get("enabled")) if "enabled" in body else (not svc.enabled)
                _log_activity("settings", "toggle", ("开启" if enabled else "关闭") + "值班员", "", status="ok", visibility="user", source="hub")
                self._send(200, svc.set_enabled(enabled))
            elif path == "/api/watchman/check":
                svc = get_watchman_service()
                n = svc.poll_once()
                _log_activity("watch", "poll", "检查了值班员任务", f"新提醒 {n} 条，正在盯 {len(svc.status().get('activeJobs') or [])} 件事", status="ok", visibility="user", source="watchman")
                self._send(200, {**svc.status(), "newEvents": n})
            elif path == "/api/login/toggle":
                guard = get_login_guard()
                enabled = bool(body.get("enabled")) if "enabled" in body else (not guard.enabled)
                _log_activity("settings", "toggle", ("开启" if enabled else "关闭") + "登录小管家", "", status="ok", visibility="user", source="hub")
                self._send(200, guard.set_enabled(enabled))
            elif path == "/api/login/event":
                guard = get_login_guard()
                typ = str(body.get("type") or "login_wall").strip().lower()
                url = str(body.get("url") or "").strip()
                site = str(body.get("site") or "").strip()
                label = str(body.get("label") or "").strip()
                if typ in ("logged_in", "login_ok", "login_success"):
                    self._send(200, guard.mark_logged_in(site=site, url=url, label=label))
                else:
                    reason = str(body.get("reason") or "检测到登录提示")
                    self._send(200, guard.report_login_needed(url=url, site=site, label=label, reason=reason))
            elif path == "/api/login/mark_logged_in":
                guard = get_login_guard()
                self._send(200, guard.mark_logged_in(site=str(body.get("site") or ""), url=str(body.get("url") or ""), label=str(body.get("label") or "")))
            elif path == "/api/login/watch_site":
                guard = get_login_guard()
                res = guard.watch_site(site=str(body.get("site") or body.get("domain") or ""), url=str(body.get("url") or ""), label=str(body.get("label") or ""))
                self._send(200 if res.get("ok") else 400, res)
            else:
                self._send(404, {"ok": False, "error": "not_found"})
        except Exception as exc:  # noqa: BLE001
            log.exception("POST %s failed", path)
            self._send(500, {"ok": False, "error": f"server_error: {exc}"})


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="鲸鲸专属对话本地输入端口")
    parser.add_argument("--host", default=None)
    parser.add_argument("--port", type=int, default=None)
    parser.add_argument("--pid-file", default=None)
    args = parser.parse_args(argv)
    (BASE_DIR / "runtime").mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        level=os.environ.get("WHALE_CHAT_LOG", "INFO"),
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        handlers=[
            logging.FileHandler(BASE_DIR / "runtime" / "pet_chat.log", encoding="utf-8"),
            logging.StreamHandler(),
        ],
    )
    service = get_service()
    get_eyes_service()
    get_watchman_service()
    get_login_guard()
    get_modes_service()
    get_growth_service()
    get_diary_service()
    get_room_service()
    get_play_service()
    get_creator_service()
    get_screen_service()
    get_pocket_service()
    get_minutes_service()
    host = args.host or str(service.config.get("host") or "127.0.0.1")
    port = int(args.port or service.config.get("port") or 8793)
    server = ChatHTTPServer((host, port), Handler)
    pid_path = Path(args.pid_file) if args.pid_file else (BASE_DIR / "runtime" / "pet_chat.pid")
    try:
        pid_path.write_text(str(os.getpid()), encoding="utf-8")
    except Exception:
        pass
    log.info("whale chat port listening on http://%s:%s", host, port)
    try:
        server.serve_forever(poll_interval=0.25)
    except KeyboardInterrupt:
        pass
    finally:
        try:
            if _POCKET is not None:
                _POCKET.stop()
        except Exception:
            pass
        try:
            if _SCREEN is not None:
                _SCREEN.stop()
        except Exception:
            pass
        try:
            if _DIARY is not None:
                _DIARY.stop()
        except Exception:
            pass
        try:
            if _MODES is not None:
                _MODES.stop()
        except Exception:
            pass
        try:
            if _WATCHMAN is not None:
                _WATCHMAN.stop()
        except Exception:
            pass
        try:
            if _LOGIN_GUARD is not None:
                _LOGIN_GUARD.stop()
        except Exception:
            pass
        try:
            if _EYES is not None:
                _EYES.shutdown()
        except Exception:
            pass
        try:
            server.server_close()
        except Exception:
            pass
        try:
            if pid_path.exists() and pid_path.read_text(encoding="utf-8").strip() == str(os.getpid()):
                pid_path.unlink()
        except Exception:
            pass
        log.info("whale chat port stopped")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
