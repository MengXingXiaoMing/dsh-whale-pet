"""鲸鲸的日记、周报与回忆册。

只读取本机已有状态（视觉/听觉日志、屏幕观察、模式、房间、值班员、对话历史与成长偏好），
每天自动用第一人称整理成一篇有细节的小日记；每周整理成周报。不用额外大模型、不训练、不消耗 API。
隐私：背景人声只统计次数，不把旁人谈话原文写进日记；不透露凭据；日记保存在 runtime/diary/。
"""
from __future__ import annotations

import html
import json
import logging
import os
import re
import threading
import time
from collections import Counter
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("whale_pet.diary")

DEFAULT_DIARY: dict[str, Any] = {"enabled": True, "autoWrite": True, "writeTime": "22:30", "pollIntervalSec": 30.0, "maxEntries": 730}
WEEKDAYS = ["星期一", "星期二", "星期三", "星期四", "星期五", "星期六", "星期日"]


def _read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def _write_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}.{threading.get_ident()}")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _read_jsonl(path: Path, limit_lines: int = 6000) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    try:
        if not path.exists():
            return out
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        for line in lines[-limit_lines:]:
            line = line.strip()
            if not line:
                continue
            try:
                obj = json.loads(line)
                if isinstance(obj, dict):
                    out.append(obj)
            except Exception:
                continue
    except Exception:
        pass
    return out


def _short(text: Any, limit: int = 100) -> str:
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    return s[:limit]


def _parse_date(date_str: str | None) -> tuple[int, int, int]:
    if date_str:
        m = re.match(r"^(\d{4})-(\d{2})-(\d{2})$", str(date_str).strip())
        if m:
            return int(m.group(1)), int(m.group(2)), int(m.group(3))
    lt = time.localtime()
    return lt.tm_year, lt.tm_mon, lt.tm_mday


def _day_bounds(date_str: str) -> tuple[float, float]:
    y, m, d = _parse_date(date_str)
    start = time.mktime((y, m, d, 0, 0, 0, 0, 0, -1))
    end = time.mktime((y, m, d, 23, 59, 59, 0, 0, -1)) + 1.0
    return start, end


def _fmt_hm(ts: Any) -> str:
    try:
        return time.strftime("%H:%M", time.localtime(float(ts)))
    except Exception:
        return ""


class DiaryService:
    def __init__(self, base_dir: Path | str, config: dict[str, Any] | None = None, *,
                 growth: Any | None = None,
                 history_provider: Callable[[int], list[dict[str, Any]]] | None = None,
                 clock: Callable[[], float] | None = None,
                 localtime_fn: Callable[[float], time.struct_time] | None = None):
        self.base_dir = Path(base_dir).resolve()
        self.runtime = self.base_dir / "runtime"
        self.dir = self.runtime / "diary"
        self.entries_dir = self.dir / "entries"
        self.weekly_dir = self.dir / "weekly"
        self.export_dir = self.dir / "export"
        for d in (self.dir, self.entries_dir, self.weekly_dir, self.export_dir):
            d.mkdir(parents=True, exist_ok=True)
        self.journal_md = self.dir / "journal.md"
        self.state_path = self.dir / "state.json"
        if config is None:
            config = _read_json(self.runtime / "config.json", {}) or {}
        dcfg = config.get("diary") if isinstance(config, dict) else None
        self.cfg = dict(DEFAULT_DIARY)
        if isinstance(dcfg, dict):
            self.cfg.update(dcfg)
        self.enabled = bool(self.cfg.get("enabled", True))
        self.auto_write = bool(self.cfg.get("autoWrite", True))
        self.write_time = self._parse_hhmm(self.cfg.get("writeTime"), (22, 30))
        self.poll_interval = max(2.0, min(300.0, float(self.cfg.get("pollIntervalSec", 30.0) or 30.0)))
        self.max_entries = int(self.cfg.get("maxEntries", 730) or 730)
        self.growth = growth
        self.history_provider = history_provider
        self._clock = clock or time.time
        self._localtime = localtime_fn or time.localtime
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._last_auto_date = ""
        self._load_state()

    @staticmethod
    def _parse_hhmm(text: Any, default: tuple[int, int]) -> tuple[int, int]:
        m = re.match(r"^\s*(\d{1,2})[:：](\d{1,2})", str(text or ""))
        if not m:
            return default
        h, mi = int(m.group(1)), int(m.group(2))
        return (h, mi) if 0 <= h <= 23 and 0 <= mi <= 59 else default

    def _load_state(self) -> None:
        data = _read_json(self.state_path, {})
        if isinstance(data, dict):
            self._last_auto_date = str(data.get("lastAutoDate") or "")

    def _save_state(self) -> None:
        try:
            _write_json_atomic(self.state_path, {"ok": True, "lastAutoDate": self._last_auto_date, "updatedAt": time.time()})
        except Exception:
            pass

    def start(self) -> bool:
        with self._lock:
            if self._thread is not None and self._thread.is_alive() and not self._stop.is_set():
                return True
            self._stop = threading.Event()
            self._thread = threading.Thread(target=self._loop, name="whale-diary", daemon=True)
            self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()
        t = self._thread
        if t is not None and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=2.0)

    shutdown = stop

    def _loop(self) -> None:
        stop = self._stop
        if stop.wait(3.0):
            return
        while not stop.is_set():
            try:
                self._auto_tick()
            except Exception:
                log.debug("diary auto tick failed", exc_info=True)
            stop.wait(self.poll_interval)

    def _auto_tick(self) -> None:
        if not self.enabled or not self.auto_write:
            return
        now = self._clock()
        lt = self._localtime(now)
        date = time.strftime("%Y-%m-%d", lt)
        hh, mm = self.write_time
        try:
            target = time.mktime((lt.tm_year, lt.tm_mon, lt.tm_mday, hh, mm, 0, 0, 0, -1))
        except Exception:
            target = now
        if now >= target and self._last_auto_date != date:
            self._last_auto_date = date
            self._save_state()
            self.write_daily(date, auto=True)

    # ------------------------------------------------------------- data gathering
    def _collect_day(self, date: str) -> dict[str, Any]:
        start, end = _day_bounds(date)
        data: dict[str, Any] = {
            "date": date, "start": start, "end": end,
            "vision": {"observations": 0, "scenes": [], "ownerSeen": 0, "moments": [], "attentions": []},
            "hearing": {"utterances": 0, "ambient": 0, "directed": 0},
            "screen": {"observations": 0, "activities": [], "moments": [], "notes": []},
            "modes": {"changes": [], "timers": 0, "focusBreaks": 0, "sleepReminders": 0, "awayAlerts": 0, "kitchenAlerts": 0, "reminders": []},
            "room": {"fed": 0, "petted": 0, "checkin": 0, "bought": [], "exercise": 0, "draw": 0, "drawSolved": 0, "quiz": 0, "quizCorrect": 0, "rewards": 0},
            "tasks": {"finished": 0, "failed": 0, "items": [], "dshTurns": 0},
            "chat": {"turns": 0, "firstAt": None, "lastAt": None, "moments": []},
            "growth": {"preferences": [], "skills": []},
            "actions": [],
        }
        # 1) eyes journal (visual memories)
        for e in _read_jsonl(self.runtime / "eyes" / "journal.jsonl"):
            try:
                ts = float(e.get("createdAt") or 0)
            except Exception:
                continue
            if not (start <= ts < end):
                continue
            if e.get("type") != "observe":
                continue
            v = data["vision"]
            v["observations"] += 1
            scene = _short(e.get("scene"), 24)
            if scene:
                v["scenes"].append(scene)
            if e.get("owner_present") is True:
                v["ownerSeen"] += 1
            desc = _short(e.get("description"), 120)
            if desc and e.get("owner_present") is True and len(v["moments"]) < 6:
                # 挑一条有画面感的时刻，避免重复
                if not any(_short(m, 24) == _short(desc, 24) for m in v["moments"]):
                    v["moments"].append({"at": ts, "text": desc, "scene": scene})
            att = _short(e.get("attention"), 90)
            if att and att not in v["attentions"] and len(v["attentions"]) < 4:
                v["attentions"].append(att)
        # 2) hearing journal: counts only (privacy: no raw ambient speech in diary)
        for e in _read_jsonl(self.runtime / "eyes" / "hearing_journal.jsonl"):
            try:
                ts = float(e.get("createdAt") or 0)
            except Exception:
                continue
            if not (start <= ts < end):
                continue
            if e.get("kind") == "speech":
                data["hearing"]["utterances"] += 1
                if e.get("directed"):
                    data["hearing"]["directed"] += 1
                else:
                    data["hearing"]["ambient"] += 1
        # 3) screen journal
        for e in _read_jsonl(self.runtime / "screen" / "journal.jsonl"):
            try:
                ts = float(e.get("createdAt") or 0)
            except Exception:
                continue
            if not (start <= ts < end):
                continue
            sc = data["screen"]
            sc["observations"] += 1
            act = _short(e.get("activity"), 24)
            if act:
                sc["activities"].append(act)
            summ = _short(e.get("summary"), 110)
            if summ and len(sc["notes"]) < 5 and not any(_short(x, 30) == _short(summ, 30) for x in sc["notes"]):
                sc["notes"].append(summ)
            if summ and len(sc["moments"]) < 6:
                sc["moments"].append({"at": ts, "text": summ, "activity": act})
        # 4) modes journal
        for e in _read_jsonl(self.runtime / "modes" / "journal.jsonl"):
            try:
                ts = float(e.get("createdAt") or e.get("at") or 0)
            except Exception:
                continue
            if not (start <= ts < end):
                continue
            md = data["modes"]
            typ = str(e.get("type") or "")
            if typ == "mode_changed":
                md["changes"].append({"at": ts, "to": e.get("to") or e.get("mode") or "", "label": e.get("label") or ""})
            elif typ == "timer_added":
                md["timers"] += 1
            elif typ == "timer_done":
                md["timers"] += 0  # counted on add
                md["reminders"].append({"at": ts, "text": e.get("remark") or "计时完成"})
            elif typ == "focus_break":
                md["focusBreaks"] += 1
            elif typ == "sleep_reminder":
                md["sleepReminders"] += 1
            elif typ == "away_alert":
                md["awayAlerts"] += 1
                md["reminders"].append({"at": ts, "text": _short(e.get("remark"), 80)})
            elif typ == "kitchen_alert":
                md["kitchenAlerts"] += 1
        # 5) room recent actions & current stats snapshot (recent covers today)
        room_state = _read_json(self.runtime / "room" / "state.json", {}) or {}
        for r in (room_state.get("recent") if isinstance(room_state.get("recent"), list) else []):
            if not isinstance(r, dict):
                continue
            try:
                ts = float(r.get("at") or 0)
            except Exception:
                continue
            if not (start <= ts < end):
                continue
            txt = _short(r.get("text"), 100)
            if not txt:
                continue
            rm = data["room"]
            rm["rewards"] += 1 if "获得" in txt else 0
            if "投喂" in txt:
                rm["fed"] += 1
            if "摸摸" in txt or "蹭蹭" in txt or "摸头" in txt:
                rm["petted"] += 1
            if "签到" in txt:
                rm["checkin"] += 1
            if "添置" in txt:
                rm["bought"].append(txt)
            data["actions"].append({"at": ts, "kind": "room", "text": txt})
        # 6) play recent (exercise/draw/quiz)
        play_state = _read_json(self.runtime / "play" / "state.json", {}) or {}
        for r in (play_state.get("recent") if isinstance(play_state.get("recent"), list) else []):
            if not isinstance(r, dict):
                continue
            try:
                ts = float(r.get("at") or 0)
            except Exception:
                continue
            if not (start <= ts < end):
                continue
            rm = data["room"]
            typ = str(r.get("type") or "")
            if typ == "exercise":
                rm["exercise"] += 1
                data["actions"].append({"at": ts, "kind": "play", "text": f"和主人一起做了「{_short(r.get('title') or '动一动', 30)}」"})
            elif typ == "draw_guess":
                rm["draw"] += 1
                if r.get("solved"):
                    rm["drawSolved"] += 1
                data["actions"].append({"at": ts, "kind": "play", "text": "和主人玩了你画我猜" + ("，我猜中啦！" if r.get("solved") else "")})
            elif typ == "quiz":
                rm["quiz"] += 1
                rm["quizCorrect"] += int(r.get("correct") or 0)
                data["actions"].append({"at": ts, "kind": "play", "text": f"和主人玩了英语角，答对 {r.get('correct', 0)}/{r.get('total', 0)} 题"})
        # 7) watchman state events (persisted recent)
        wm = _read_json(self.runtime / "watchman" / "state.json", {}) or {}
        for ev in (wm.get("events") if isinstance(wm.get("events"), list) else []):
            if not isinstance(ev, dict):
                continue
            try:
                ts = float(ev.get("createdAt") or 0)
            except Exception:
                continue
            if not (start <= ts < end):
                continue
            t = str(ev.get("type") or "")
            if t in ("job_finished", "batch_finished", "dsh_task_finished"):
                data["tasks"]["finished"] += 1
                txt = _short(ev.get("jobLabel") or ev.get("remark") or "任务", 50)
                data["tasks"]["items"].append({"at": ts, "ok": True, "text": txt, "remark": _short(ev.get("remark"), 70)})
            elif t in ("job_failed", "batch_failed", "dsh_task_failed"):
                data["tasks"]["failed"] += 1
                data["tasks"]["items"].append({"at": ts, "ok": False, "text": _short(ev.get("jobLabel") or "任务", 50), "remark": _short(ev.get("remark"), 70)})
        for r in (wm.get("recentDsh") if isinstance(wm.get("recentDsh"), list) else []):
            if isinstance(r, dict):
                try:
                    ts = float(r.get("endedAt") or r.get("createdAt") or 0)
                except Exception:
                    ts = 0
                if start <= ts < end:
                    data["tasks"]["dshTurns"] += 1
        # 8) dialogue history
        turns: list[dict[str, Any]] = []
        if callable(self.history_provider):
            try:
                turns = self.history_provider(120) or []
            except Exception:
                turns = []
        for t in turns:
            if not isinstance(t, dict):
                continue
            try:
                ts = float(t.get("createdAt") or 0)
            except Exception:
                continue
            if not (start <= ts < end):
                continue
            ch = data["chat"]
            ch["turns"] += 1
            if ch["firstAt"] is None or ts < ch["firstAt"]:
                ch["firstAt"] = ts
            if ch["lastAt"] is None or ts > ch["lastAt"]:
                ch["lastAt"] = ts
            user_text = _short(t.get("userText"), 80)
            if user_text and len(ch["moments"]) < 4:
                # 只记录主人对她说的短片段，过滤明显含密码/密钥/验证码的句子
                if not re.search(r"(?i)(密码|验证码|password|token|secret|api.?key|身份证|银行卡)", user_text):
                    ch["moments"].append({"at": ts, "text": user_text})
        # 9) growth preferences & skills created today
        if self.growth is not None:
            try:
                gst = self.growth.status()
            except Exception:
                gst = {}
            for p in gst.get("preferences") or []:
                try:
                    ts = float(p.get("createdAt") or 0)
                except Exception:
                    ts = 0
                if start <= ts < end:
                    data["growth"]["preferences"].append(_short(p.get("text"), 110))
            for s in gst.get("skills") or []:
                try:
                    ts = float(s.get("createdAt") or 0)
                except Exception:
                    ts = 0
                if start <= ts < end:
                    data["growth"]["skills"].append(_short(s.get("title"), 70))
        return data

    # ---------------------------------------------------------------- writing
    def write_daily(self, date_str: str | None = None, *, auto: bool = False) -> dict[str, Any]:
        y, m, d = _parse_date(date_str)
        date = f"{y:04d}-{m:02d}-{d:02d}"
        with self._lock:
            data = self._collect_day(date)
            entry = self._compose_daily(date, data, auto=auto)
            path = self.entries_dir / f"{date}.json"
            old = _read_json(path, None)
            if isinstance(old, dict) and not auto and old.get("text") and old.get("manual"):
                # 手动写保留 created; 自动重写时更新
                entry["createdAt"] = old.get("createdAt", entry["createdAt"])
            entry["manual"] = not auto
            _write_json_atomic(path, entry)
            self._rebuild_journal_md()
        return {"ok": True, "entry": entry}

    def _compose_daily(self, date: str, data: dict[str, Any], *, auto: bool = False) -> dict[str, Any]:
        y, mo, d = _parse_date(date)
        try:
            lt = time.localtime(_day_bounds(date)[0])
            weekday = WEEKDAYS[lt.tm_wday]
        except Exception:
            weekday = ""
        v, h, sc, md, rm, tk, ch, gr = data["vision"], data["hearing"], data["screen"], data["modes"], data["room"], data["tasks"], data["chat"], data["growth"]
        paragraphs: list[str] = []
        highlights: list[str] = []
        # opening
        openings = [
            f"今天是 {mo} 月 {d} 日，{weekday}。鲸鲸把今天的小碎片都收进日记本里啦。",
            f"{mo} 月 {d} 日，{weekday}。今天的鲸鲸也有在认真陪着主人哦。",
            f"翻开 {mo} 月 {d} 日这一页，{weekday}的风好像还留在窗边。",
        ]
        paragraphs.append(openings[(d + mo) % len(openings)])
        # vision
        if v["observations"]:
            if v["ownerSeen"]:
                scene_counts = Counter(v["scenes"])
                top_scene = scene_counts.most_common(1)[0][0] if scene_counts else "主人忙碌的样子"
                line = f"我偷偷看了主人 {v['ownerSeen']} 次，最常看到的画面是「{top_scene}」。"
                if v["moments"]:
                    mm = v["moments"][0]
                    line += f" 印象最深的一刻是 {_fmt_hm(mm.get('at'))}：{mm.get('text')}"
                    highlights.append(f"看见：{_short(mm.get('text'), 50)}")
                paragraphs.append(line)
            else:
                paragraphs.append(f"今天摄像头里一共认真看了 {v['observations']} 次，没怎么见到主人坐到镜头前，我有一点点想你。")
            if v["attentions"]:
                paragraphs.append("我还悄悄记下了关心的小事：" + "；".join(v["attentions"][:2]) + "。")
        # screen
        if sc["observations"]:
            act_counts = Counter(sc["activities"])
            act_label = {"coding": "写代码", "debugging": "调试代码", "writing": "写东西", "browsing": "浏览网页/查资料", "reading": "阅读", "video": "看视频", "meeting": "开会", "chat": "聊天", "gaming": "玩游戏", "design": "设计创作", "learning": "学习", "idle": "休息发呆", "other": "用电脑"}
            top_act = act_label.get(act_counts.most_common(1)[0][0], "用电脑") if act_counts else "用电脑"
            line = f"坐在你旁边看屏幕的 {sc['observations']} 次里，你最常在做的是「{top_act}」。"
            if sc["notes"]:
                line += f" 我记得 {sc['notes'][0]}"
                highlights.append(f"同桌：{sc['notes'][0][:45]}")
            paragraphs.append(line)
        # tasks
        if tk["finished"] or tk["failed"]:
            line = "今天值班的时候，我帮你盯着后台任务："
            bits = []
            if tk["finished"]:
                bits.append(f"成功完成 {tk['finished']} 件")
            if tk["failed"]:
                bits.append(f"有 {tk['failed']} 件出了点小状况")
            line += "，".join(bits) + "。"
            for it in tk["items"][:2]:
                line += f" 「{it.get('text')}」结束的时候我第一时间喊你啦。" if it.get("ok") else f" 「{it.get('text')}」没成功，我有点小担心。"
                highlights.append(f"任务：{it.get('text')}")
            paragraphs.append(line)
        # modes & room & play
        together: list[str] = []
        if rm["exercise"]:
            together.append(f"和主人一起动一动 {rm['exercise']} 次")
        if rm["draw"]:
            together.append(f"玩了你画我猜 {rm['draw']} 局" + (f"（猜中 {rm['drawSolved']} 次！）" if rm["drawSolved"] else ""))
        if rm["quiz"]:
            together.append(f"英语角答对 {rm['quizCorrect']} 题")
        if rm["fed"]:
            together.append(f"被投喂了 {rm['fed']} 条小鱼干")
        if rm["petted"]:
            together.append(f"被摸摸头 {rm['petted']} 次")
        if md["changes"]:
            together.append("我们一起切换了 " + str(len(md["changes"])) + " 次鲸鲸模式")
        if md["timers"]:
            together.append(f"帮你记了 {md['timers']} 个计时器")
        if together:
            paragraphs.append("今天我们一起做了这些事：" + "，".join(together) + "。")
            highlights.extend(together[:3])
        if md["kitchenAlerts"]:
            paragraphs.append(f"厨房模式里我提醒了你 {md['kitchenAlerts']} 次，希望没有让锅烧糊～")
        if md["awayAlerts"]:
            paragraphs.append(f"看家的时候我记下了 {md['awayAlerts']} 条小报告，都有好好帮你留着。")
            highlights.append("看家小报告已记录")
        if md["sleepReminders"]:
            paragraphs.append("晚上我提醒你睡觉啦，主人有没有乖乖休息呢？")
        # chat
        if ch["turns"]:
            line = f"今天主人来找我聊天 {ch['turns']} 次"
            if ch["firstAt"] and ch["lastAt"]:
                line += f"，从 {_fmt_hm(ch['firstAt'])} 一直聊到 {_fmt_hm(ch['lastAt'])}"
            line += "。"
            if ch["moments"]:
                line += f" 我记得你说过：“{ch['moments'][0].get('text')}”"
                highlights.append(f"主人说：{_short(ch['moments'][0].get('text'), 36)}")
            paragraphs.append(line)
        if h["utterances"]:
            paragraphs.append(f"我的耳朵今天也轻轻听到了 {h['utterances']} 段环境声音，我一共回应/被你召唤了 {h['directed']} 次。")
        # growth
        if gr["preferences"]:
            paragraphs.append("今天我还记住了和主人的新约定：" + "；".join(f"“{p}”" for p in gr["preferences"][:3]) + "。我会努力做到的！")
            highlights.extend(f"约定：{p[:36]}" for p in gr["preferences"][:2])
        if gr["skills"]:
            paragraphs.append("我还点亮了新技能卡：" + "、".join(gr["skills"][:3]) + "，下次遇到就更熟练啦～")
        # closing & mood
        if not any([v["observations"], sc["observations"], ch["turns"], together, tk["finished"], tk["failed"], h["utterances"]]):
            paragraphs.append("今天安安静静的，没有太多大事发生。不过没关系，能待在主人身边，鲸鲸就已经很满足啦。")
        score = (20 if v["ownerSeen"] else 0) + min(12, v["ownerSeen"] // 4) + (10 if rm["petted"] else 0) + rm["fed"] * 4 + ch["turns"] * 2 + rm["exercise"] * 5 + (10 if tk["finished"] and not tk["failed"] else 0)
        if score >= 60:
            mood, closing = "元气满满", "今天真是被幸福填满的一天！明天鲸鲸也要继续陪在主人身边，一起加油～"
        elif score >= 25:
            mood, closing = "温暖安心", "今天有主人在身边，鲸鲸觉得很安心。晚安啦主人，明天见～"
        elif ch["turns"] or v["observations"]:
            mood, closing = "安安静静", "今天过得安安静静的，我也乖乖记下了。晚安，主人～"
        else:
            mood, closing = "有点想你", "今天没怎么见到主人……不过没关系，明天我会继续等你的。晚安～"
        paragraphs.append(closing)
        # title
        title_bank = ["和主人一起的小日子", "贴着屏幕的陪伴", "藏在细节里的温柔", "鲸鲸的小小记事", "被认真接住的一天"]
        if rm["exercise"]:
            title = "一起动一动的一天"
        elif tk["finished"]:
            title = "帮主人守到任务完成的一天"
        elif sc["observations"] and any(a in ("coding", "debugging") for a in sc["activities"]):
            title = "陪主人写代码的一天"
        elif gr["preferences"]:
            title = "更懂主人一点点的一天"
        else:
            title = title_bank[(d + mo + (y % 7)) % len(title_bank)]
        text = "\n\n".join(paragraphs)
        now = self._clock()
        return {
            "date": date, "weekday": weekday, "title": title, "text": text,
            "mood": mood, "highlights": highlights[:8], "createdAt": now, "updatedAt": now,
            "stats": {
                "ownerSeen": v["ownerSeen"], "visualObservations": v["observations"], "screenObservations": sc["observations"],
                "chatTurns": ch["turns"], "hearingUtterances": h["utterances"], "tasksFinished": tk["finished"], "tasksFailed": tk["failed"],
                "exercise": rm["exercise"], "draw": rm["draw"], "quiz": rm["quiz"], "fed": rm["fed"], "petted": rm["petted"],
                "modeChanges": len(md["changes"]), "preferencesLearned": len(gr["preferences"]), "skillsLearned": len(gr["skills"]),
            },
        }

    def _rebuild_journal_md(self) -> None:
        entries = self.list_entries(limit=120)
        lines = ["# 鲸鲸的日记本", ""]
        for e in sorted(entries, key=lambda x: str(x.get("date") or ""), reverse=True):
            lines.append(f"## {e.get('date')} · {e.get('title')}")
            lines.append("")
            lines.append(str(e.get("text") or ""))
            lines.append("")
        try:
            self.journal_md.write_text("\n".join(lines), encoding="utf-8")
        except Exception:
            pass

    # ----------------------------------------------------------------- querying
    def list_entries(self, limit: int = 30) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        try:
            for path in sorted(self.entries_dir.glob("*.json")):
                data = _read_json(path, None)
                if isinstance(data, dict):
                    out.append(data)
        except Exception:
            pass
        return out[-max(1, int(limit)):][::-1]

    def get_entry(self, date: str | None = None) -> dict[str, Any] | None:
        y, m, d = _parse_date(date)
        path = self.entries_dir / f"{y:04d}-{m:02d}-{d:02d}.json"
        data = _read_json(path, None)
        return data if isinstance(data, dict) else None

    def recall(self, query: str = "", limit: int = 6) -> list[dict[str, Any]]:
        q = _short(query, 80).lower()
        entries = self.list_entries(limit=self.max_entries)
        if not q:
            return entries[:max(1, int(limit))]
        terms = [t for t in re.split(r"[\s，。,.!?？、]+", q) if t]
        scored = []
        for e in entries:
            hay = (str(e.get("title") or "") + " " + str(e.get("text") or "") + " " + " ".join(e.get("highlights") or [])).lower()
            score = sum(1 for t in terms if t in hay)
            if score:
                scored.append((score, e))
        scored.sort(key=lambda p: (-p[0], str(p[1].get("date") or "")), reverse=False)
        # prefer recent when scores tie
        scored.sort(key=lambda p: (-p[0], str(p[1].get("date") or "")), reverse=False)
        out = [e for _, e in scored[:max(1, int(limit))]]
        if not out:
            out = [e for e in entries if any(t in str(e.get("text") or "").lower() or t in str(e.get("title") or "").lower() for t in terms)][:max(1, int(limit))]
        return out

    # ------------------------------------------------------------------- weekly
    def write_weekly(self, end_date: str | None = None) -> dict[str, Any]:
        y, m, d = _parse_date(end_date)
        end_ts = time.mktime((y, m, d, 0, 0, 0, 0, 0, -1))
        days = [time.strftime("%Y-%m-%d", time.localtime(end_ts - i * 86400)) for i in range(6, -1, -1)]
        with self._lock:
            entries: list[dict[str, Any]] = []
            day_data: dict[str, dict[str, Any]] = {}
            for ds in days:
                # 周报统计要反映最新数据（例如今天下午才完成的运动/对话），
                # 即使当天日记文件已经存在，也用同一份日志重新汇总 stats/highlights。
                try:
                    fresh = self._compose_daily(ds, self._collect_day(ds), auto=False)
                except Exception:
                    fresh = None
                e = self.get_entry(ds)
                if not e:
                    e = fresh or self._compose_daily(ds, self._collect_day(ds), auto=False)
                elif fresh:
                    e = {**e, "stats": fresh.get("stats") or {}, "highlights": fresh.get("highlights") or e.get("highlights") or []}
                entries.append(e)
                day_data[ds] = e.get("stats") or {}
            weekly = self._compose_weekly(days, entries)
            path = self.weekly_dir / f"{days[-1]}_weekly.json"
            _write_json_atomic(path, weekly)
            md_path = self.weekly_dir / f"{days[-1]}_weekly.md"
            md_path.write_text(weekly["markdown"], encoding="utf-8")
            try:
                (self.export_dir / f"weekly_{days[-1]}.html").write_text(self._weekly_html(weekly), encoding="utf-8")
            except Exception:
                pass
        return {"ok": True, "weekly": weekly}

    def _compose_weekly(self, days: list[str], entries: list[dict[str, Any]]) -> dict[str, Any]:
        def total(key: str) -> int:
            return sum(int((e.get("stats") or {}).get(key, 0) or 0) for e in entries)
        stats = {
            "days": len(days), "daysWithDiary": sum(1 for e in entries if (e.get("stats") or {}).get("chatTurns") or (e.get("stats") or {}).get("visualObservations")),
            "ownerSeen": total("ownerSeen"), "visualObservations": total("visualObservations"), "screenObservations": total("screenObservations"),
            "chatTurns": total("chatTurns"), "tasksFinished": total("tasksFinished"), "tasksFailed": total("tasksFailed"),
            "exercise": total("exercise"), "draw": total("draw"), "quiz": total("quiz"), "fed": total("fed"), "petted": total("petted"),
            "modeChanges": total("modeChanges"), "preferencesLearned": total("preferencesLearned"), "skillsLearned": total("skillsLearned"),
        }
        highlights: list[str] = []
        for e in reversed(entries):
            for h in e.get("highlights") or []:
                if h not in highlights:
                    highlights.append(h)
        highlights = highlights[:8]
        range_txt = f"{days[0][5:]} ~ {days[-1][5:]}"
        title = f"鲸鲸的一周小报 · {range_txt}"
        lines: list[str] = [f"# {title}", "", f"> 记录时间：{days[0]} 至 {days[-1]}（共 7 天）", ""]
        lines.append("## 这一周的我")
        lines.append("")
        lines.append(f"- 看到主人的次数：**{stats['ownerSeen']}** 次；摄像头观察 {stats['visualObservations']} 次；同桌看屏幕 {stats['screenObservations']} 次")
        lines.append(f"- 和主人聊天：**{stats['chatTurns']}** 轮；一起动一动 {stats['exercise']} 次；你画我猜 {stats['draw']} 局；英语角 {stats['quiz']} 题")
        lines.append(f"- 被投喂 {stats['fed']} 次，被摸摸头 {stats['petted']} 次；切换鲸鲸模式 {stats['modeChanges']} 次")
        lines.append("")
        lines.append("## 帮主人守住的后台任务")
        lines.append("")
        lines.append(f"成功 **{stats['tasksFinished']}** 件，失败 {stats['tasksFailed']} 件。" + ("每一次跑完，我都有第一时间告诉你哦。" if stats["tasksFinished"] else "这周没有长任务跑完，下周有需要随时交给值班员。"))
        lines.append("")
        lines.append("## 这一周的高光碎片")
        lines.append("")
        if highlights:
            for h in highlights:
                lines.append(f"- {h}")
        else:
            lines.append("- 这周安安静静的，没有特别大的事件，但有好好陪着主人。")
        lines.append("")
        lines.append("## 主人教会我的")
        lines.append("")
        lines.append(f"这周新记住 **{stats['preferencesLearned']}** 条约定/偏好，点亮 **{stats['skillsLearned']}** 张技能卡。")
        if self.growth is not None:
            try:
                g = self.growth.status()
                for p in (g.get("preferences") or [])[-3:]:
                    lines.append(f"- 约定：{p.get('text')}")
            except Exception:
                pass
        lines.append("")
        lines.append("## 下周的鲸鲸")
        lines.append("")
        lines.append("想继续练习更懂主人的分寸感，也想和主人一起多动一动、多留下几张笑脸。下周也请多多指教啦～")
        markdown = "\n".join(lines)
        # find a fitting daily quote
        latest = entries[-1] if entries else {}
        return {"range": {"start": days[0], "end": days[-1]}, "title": title, "stats": stats, "highlights": highlights, "markdown": markdown, "dailyTitles": [{"date": e.get("date"), "title": e.get("title"), "mood": e.get("mood")} for e in entries], "generatedAt": time.time()}

    def _weekly_html(self, weekly: dict[str, Any]) -> str:
        esc = html.escape
        lines: list[str] = []
        for raw in str(weekly.get("markdown") or "").splitlines():
            line = raw.strip()
            if not line:
                continue
            if line.startswith("# "):
                lines.append(f"<h1>{esc(line[2:])}</h1>")
            elif line.startswith("## "):
                lines.append(f"<h2>{esc(line[3:])}</h2>")
            elif line.startswith("> "):
                lines.append(f"<p class='lead'>{esc(line[2:])}</p>")
            elif line.startswith("- "):
                txt = line[2:]
                txt = esc(txt)
                txt = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", txt)
                lines.append(f"<li>{txt}</li>")
            else:
                lines.append(f"<p>{esc(line)}</p>")
        body = "\n".join(lines)
        return ("<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'><meta name='viewport' content='width=device-width,initial-scale=1'>"
                f"<title>{esc(weekly.get('title') or '鲸鲸周报')}</title><style>"
                ":root{--ink:#1d2b3a;--muted:#5c6f82;--paper:#f7f3ea;--sea:#245b7a;--accent:#e07a5f}"
                "*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:16px/1.85 'Microsoft YaHei','PingFang SC',system-ui,sans-serif}"
                ".sheet{max-width:680px;margin:0 auto;padding:56px 24px 72px}h1{font-size:31px;line-height:1.3;margin:0 0 8px;color:var(--sea);letter-spacing:.01em}"
                "h2{font-size:21px;margin:40px 0 12px;color:var(--sea);border-bottom:1px solid #d8d2c4;padding-bottom:6px}"
                ".lead{color:var(--muted);margin:0 0 32px}ul{margin:0 0 16px;padding-left:22px}li{margin:6px 0}p{margin:8px 0}"
                "strong{color:var(--accent)}.foot{margin-top:48px;color:var(--muted);font-size:13px}@media print{body{background:#fff}.sheet{padding:24px}}"
                "</style></head><body><main class='sheet'>" + body +
                "<p class='foot'>由鲸鲸在本地生成 · 她的小日记，只属于你和鲸鲸</p></main></body></html>")

    def status(self) -> dict[str, Any]:
        entries = self.list_entries(limit=1)
        weeklies = sorted(self.weekly_dir.glob("*_weekly.json")) if self.weekly_dir.exists() else []
        return {"ok": True, "enabled": self.enabled, "autoWrite": self.auto_write, "writeTime": f"{self.write_time[0]:02d}:{self.write_time[1]:02d}", "running": bool(self._thread is not None and self._thread.is_alive() and not self._stop.is_set()), "entryCount": len(list(self.entries_dir.glob("*.json"))), "latest": entries[0] if entries else None, "weeklyCount": len(weeklies), "lastAutoDate": self._last_auto_date}


def format_diary_text(st: dict[str, Any], latest: dict[str, Any] | None = None, entries: list[dict[str, Any]] | None = None) -> str:
    lines = [f"【鲸鲸的日记本】共 {st.get('entryCount', 0)} 篇；自动写日记：{'开启' if st.get('autoWrite') else '关闭'}，每天 {st.get('writeTime')}；周报 {st.get('weeklyCount', 0)} 篇"]
    e = latest or st.get("latest")
    if isinstance(e, dict) and e.get("text"):
        lines.append(f"最新一篇《{e.get('date')} · {e.get('title')}》（心情：{e.get('mood')}）：\n{e.get('text')}")
    if entries:
        lines.append("最近日记：")
        for x in entries[:7]:
            lines.append(f"- {x.get('date')} · {x.get('title')}（{x.get('mood')}）")
    lines.append("用法：whale_diary（status/list/today/write/weekly/recall query），或在「鲸鲸的小屋/日记」网页查看、生成周报。")
    return "\n".join(lines)
