"""陪看 / 会议小记：纯本地、无额外大模型消耗的轻量记录与整理。

- 开始一次「会议小记」或「陪看小记」，你手动记下要点；同时把本机已转写的环境语音片段
  （鲸鲸耳朵在本机转写、不保存原始录音）按时间归入这次小记。
- 结束时用关键词+抽样的可解释规则提取「要点 / 待办 / 结论」，写成 Markdown 小记。
- 不做声纹识别、不声称逐字准确（环境转写可能漏字/听错），也不上传到云端。
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("whale_pet.minutes")

DEFAULT_MINUTES: dict[str, Any] = {"enabled": True, "maxLines": 400, "maxNoteLength": 300}
FILLER_RE = re.compile(r"^(嗯+|啊+|哦+|好的?|好吧|对|是的?|谢谢|哈哈+|ok|okay|嗯哼|那个|这个|然后呢?)[。.!！?？~～]*$", re.I)
TODO_RE = re.compile(r"(要|需要|得去|记得|别忘了|安排|负责|完成|截止|明天|后天|下周|稍后|待办|todo|deadline|之前|赶在)")
DECISION_RE = re.compile(r"(决定|确定|结论|同意|就按|采用|选定|敲定|定下来|最终|方案是|就这么)")
KEY_RE = re.compile(r"(问题|风险|注意|重点是|核心|目标|计划|方案|进度|预算|时间|结果|原因|建议|总结|下一步|确认)")


def _read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def _write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}.{threading.get_ident()}")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _clean(s: Any, limit: int = 240) -> str:
    return re.sub(r"\s+", " ", str(s or "")).strip()[:limit]


def _unique_keep_order(items: list[str], limit: int) -> list[str]:
    out: list[str] = []
    seen: set[str] = set()
    for x in items:
        k = re.sub(r"[\s，。,.!?？、]+", "", x).lower()
        if not k or k in seen:
            continue
        seen.add(k)
        out.append(x)
        if len(out) >= limit:
            break
    return out


class MinutesService:
    def __init__(self, base_dir: Path | str, config: dict[str, Any] | None = None, *, clock: Callable[[], float] | None = None,
                 on_event: Callable[[dict[str, Any]], Any] | None = None):
        self.base_dir = Path(base_dir).resolve()
        self.runtime = self.base_dir / "runtime"
        self.dir = self.runtime / "minutes"
        self.sessions_dir = self.dir / "sessions"
        for d in (self.dir, self.sessions_dir):
            d.mkdir(parents=True, exist_ok=True)
        self.state_path = self.dir / "state.json"
        self.hearing_path = self.runtime / "eyes" / "hearing_journal.jsonl"
        if config is None:
            config = _read_json(self.runtime / "config.json", {}) or {}
        cfg = config.get("minutes") if isinstance(config, dict) else None
        self.cfg = dict(DEFAULT_MINUTES)
        if isinstance(cfg, dict):
            self.cfg.update(cfg)
        self.enabled = bool(self.cfg.get("enabled", True))
        self._clock = clock or time.time
        self._on_event = on_event
        self._lock = threading.RLock()
        self._state = _read_json(self.state_path, {}) or {}
        if not isinstance(self._state, dict):
            self._state = {}
        self._state.setdefault("active", None)
        self._state.setdefault("history", [])

    def _persist(self) -> None:
        try:
            _write_json(self.state_path, self._state)
        except Exception:
            log.debug("persist minutes state failed", exc_info=True)

    def _emit(self, typ: str, remark: str, **extra: Any) -> None:
        ev = {"id": f"minutes-{typ}-{int(self._clock() * 1000)}", "type": typ, "createdAt": self._clock(), "cameraId": "minutes", "source": "minutes", "cameraLabel": "陪看 / 会议小记", "priority": "high", "remark": remark, **extra}
        if callable(self._on_event):
            try:
                self._on_event(ev)
            except Exception:
                log.debug("minutes emit failed", exc_info=True)

    def _read_hearing(self, start: float, end: float) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        try:
            if not self.hearing_path.exists():
                return out
            with self.hearing_path.open("r", encoding="utf-8", errors="replace") as f:
                for line in f:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        e = json.loads(line)
                    except Exception:
                        continue
                    if not isinstance(e, dict) or e.get("kind") != "speech":
                        continue
                    ts = float(e.get("createdAt") or 0)
                    if ts < start or ts > end:
                        continue
                    txt = _clean(e.get("text"), 220)
                    if len(txt) < 2 or FILLER_RE.match(txt):
                        continue
                    out.append({"at": ts, "text": txt, "directed": bool(e.get("directed"))})
        except Exception:
            log.debug("read hearing journal failed", exc_info=True)
        # 去重连续重复，并限制长度
        dedup: list[dict[str, Any]] = []
        last = ""
        for it in out:
            k = re.sub(r"[\s，。,.!?？]+", "", it["text"]).lower()
            if k == last:
                continue
            last = k
            dedup.append(it)
        return dedup[-int(self.cfg.get("maxLines", 400) or 400):]

    def _current_lines(self, active: dict[str, Any]) -> list[dict[str, Any]]:
        try:
            start = float(active.get("startedAt") or 0)
        except Exception:
            start = 0.0
        return self._read_hearing(start, self._clock())

    def _view(self, active: dict[str, Any] | None) -> dict[str, Any] | None:
        if not isinstance(active, dict):
            return None
        lines = self._current_lines(active)
        return {**active, "lines": lines, "lineCount": len(lines), "durationSec": max(0, int(self._clock() - float(active.get("startedAt") or self._clock())))}

    def status(self) -> dict[str, Any]:
        with self._lock:
            act = self._view(self._state.get("active"))
            history = list(self._state.get("history") or [])[-12:]
        return {"ok": True, "enabled": self.enabled, "active": act, "history": history, "hearingAvailable": self.hearing_path.exists(), "note": "纯本地规则整理；环境语音由本机转写，可能有听错/漏字，请核对后再使用。"}

    def start(self, kind: str = "meeting", title: str = "") -> dict[str, Any]:
        kind = "watch" if str(kind or "").lower() in ("watch", "movie", "watchalong", "陪看") else "meeting"
        with self._lock:
            if not self.enabled:
                return {"ok": False, "error": "disabled", "message": "小记功能暂时关闭。"}
            if isinstance(self._state.get("active"), dict):
                return {"ok": False, "error": "already_active", "message": "已经有一次小记正在进行，先结束它再开新的吧。", "active": self._view(self._state.get("active"))}
            now = self._clock()
            default_title = ("陪看小记" if kind == "watch" else "会议小记")
            title = _clean(title, 60) or default_title
            active = {"id": f"min-{uuid.uuid4().hex[:10]}", "kind": kind, "title": title, "startedAt": now, "notes": []}
            self._state["active"] = active
            self._persist()
            self._emit("minutes_started", f"{'陪看小记' if kind == 'watch' else '会议小记'}开始记录啦，主人专心聊/看就好，需要记的可以告诉我～")
            return {"ok": True, "active": self._view(active), "status": self.status()}

    def add_note(self, text: str) -> dict[str, Any]:
        clean = _clean(text, int(self.cfg.get("maxNoteLength", 300) or 300))
        if not clean:
            return {"ok": False, "error": "empty_note", "message": "要记的要点是空的哦～"}
        with self._lock:
            active = self._state.get("active")
            if not isinstance(active, dict):
                return {"ok": False, "error": "no_active", "message": "现在没有正在进行的小记，先开始一次吧。"}
            active.setdefault("notes", []).append({"at": self._clock(), "text": clean})
            self._persist()
            return {"ok": True, "note": active["notes"][-1], "active": self._view(active)}

    async def _try_llm_summary(self, payload: dict[str, Any]) -> str:
        """可选：如果环境配置了文本 LLM，可生成更自然的小结；不可用/超时就回退规则整理。"""
        return ""

    def stop(self, extra_note: str = "") -> dict[str, Any]:
        with self._lock:
            active = self._state.get("active")
            if not isinstance(active, dict):
                return {"ok": False, "error": "no_active", "message": "现在没有正在进行的小记。"}
            end = self._clock()
            if extra_note and str(extra_note).strip():
                active.setdefault("notes", []).append({"at": end, "text": _clean(extra_note, 300)})
            lines = self._read_hearing(float(active.get("startedAt") or end), end)
            notes = list(active.get("notes") or [])
            kind = active.get("kind") or "meeting"
            title = active.get("title") or ("陪看小记" if kind == "watch" else "会议小记")
            texts = [ln["text"] for ln in lines] + [n["text"] for n in notes]
            # 要点：先优先含关键信息的句子，再均匀补充
            key_candidates = [t for t in texts if KEY_RE.search(t) or TODO_RE.search(t) or DECISION_RE.search(t)]
            if len(key_candidates) < 5:
                rest = [t for t in texts if t not in key_candidates and len(t) >= 6]
                step = max(1, len(rest) // max(1, 8 - len(key_candidates)))
                key_candidates += rest[::step]
            key_points = _unique_keep_order(key_candidates, 8)
            todos = _unique_keep_order([t for t in texts if TODO_RE.search(t)], 6)
            decisions = _unique_keep_order([t for t in texts if DECISION_RE.search(t)], 5)
            if kind == "watch":
                decisions = []
            started = float(active.get("startedAt") or end)
            dur = max(0, int(end - started))
            dur_txt = f"{dur // 60} 分 {dur % 60} 秒" if dur >= 60 else f"{dur} 秒"
            date_txt = time.strftime("%Y-%m-%d %H:%M", time.localtime(started))
            md: list[str] = [f"# {title}", "", f"- 类型：{'陪看小记' if kind == 'watch' else '会议小记'}", f"- 时间：{date_txt} · 时长约 {dur_txt}", f"- 环境语音片段：{len(lines)} 条 · 手动记下要点：{len(notes)} 条", ""]
            md.append("## 要点")
            if key_points:
                md.extend(f"- {x}" for x in key_points)
            else:
                md.append("- 这次没有收集到可整理的要点（可能是大家还没说话/环境太安静，或没有手动记要点）。")
            md.append("")
            if kind == "meeting":
                md.append("## 待办 / 跟进")
                md.extend([f"- [ ] {x}" for x in todos] or ["- 暂未从环境语音里识别到明确待办，请手动补充。"])
                md.append("")
                md.append("## 结论 / 决定")
                md.extend([f"- {x}" for x in decisions] or ["- 暂未识别到明确结论，请手动补充。"])
                md.append("")
            if notes:
                md.append("## 我手动记下的要点")
                md.extend(f"- {n['text']}" for n in notes)
                md.append("")
            md.append("## 时间轴（本机转写片段，供回查）")
            if lines or notes:
                timeline: list[tuple[float, str, str]] = [(ln["at"], "语音", ln["text"]) for ln in lines] + [(n["at"], "笔记", n["text"]) for n in notes]
                timeline.sort(key=lambda x: x[0])
                for ts, src, txt in timeline[-80:]:
                    md.append(f"- {time.strftime('%H:%M:%S', time.localtime(ts))} [{src}] {txt}")
            else:
                md.append("- 暂无记录。")
            md.append("")
            md.append("> 说明：本小记在本地生成，环境语音来自鲸鲸耳朵的本机转写，可能漏字或听错；待办/结论为关键词规则提取，请核对后使用。")
            markdown = "\n".join(md)
            sid = active["id"]
            stamp = time.strftime("%Y%m%d_%H%M%S", time.localtime(started))
            md_path = self.sessions_dir / f"{stamp}_{sid}.md"
            json_path = self.sessions_dir / f"{stamp}_{sid}.json"
            record = {"id": sid, "kind": kind, "title": _clean(title, 60), "startedAt": started, "endedAt": end, "durationSec": dur, "date": time.strftime("%Y-%m-%d", time.localtime(started)), "keyPoints": key_points, "todos": todos, "decisions": decisions, "notes": notes, "lineCount": len(lines), "transcript": lines[-200:], "markdown": markdown, "mdPath": str(md_path), "createdAt": end}
            try:
                md_path.write_text(markdown + "\n", encoding="utf-8")
                _write_json(json_path, {**record, "relMd": f"sessions/{md_path.name}", "relJson": f"sessions/{json_path.name}"})
            except Exception:
                log.debug("write minutes files failed", exc_info=True)
            hist = {k: record[k] for k in ("id", "kind", "title", "startedAt", "endedAt", "durationSec", "date", "keyPoints", "todos", "decisions", "lineCount", "mdPath", "createdAt")}
            hist["snippet"] = "；".join(str(x) for x in key_points[:3])[:140]
            self._state["history"] = (self._state.get("history") or [])[-40:] + [hist]
            self._state["active"] = None
            self._persist()
            remark = f"《{title}》整理好啦，约 {dur_txt}。要我现在把要点念给你听，还是发到手机上慢慢看？" if (key_points or todos or notes) else f"《{title}》结束啦，约 {dur_txt}。这次没记到什么内容，需要我帮你手动补几条要点吗？"
            self._emit("minutes_done", remark, minutesId=sid)
            return {"ok": True, "record": record, "status": self.status()}

    def list_sessions(self, limit: int = 12) -> list[dict[str, Any]]:
        with self._lock:
            return list(self._state.get("history") or [])[-max(1, int(limit)):][::-1]

    def get_session(self, sid: str = "") -> dict[str, Any] | None:
        sid = str(sid or "").strip()
        with self._lock:
            hist = list(self._state.get("history") or [])
            for h in reversed(hist):
                if not sid or h.get("id") == sid:
                    files = sorted(self.sessions_dir.glob(f"*_{h['id']}.json"))
                    if files:
                        data = _read_json(files[-1], None)
                        if isinstance(data, dict):
                            return data
                    return h
        return None


def format_minutes_text(st: dict[str, Any], record: dict[str, Any] | None = None) -> str:
    if record:
        lines = [f"《{record.get('title')}》（{'陪看' if record.get('kind') == 'watch' else '会议'}小记 · {record.get('date')} · 约 {record.get('durationSec', 0)} 秒）", "", record.get("markdown") or ""]
        return "\n".join(lines)
    if not isinstance(st, dict):
        return "陪看/会议小记还没有状态。"
    act = st.get("active")
    out: list[str] = []
    if act:
        out.append(f"【进行中的小记】《{act.get('title')}》· {'陪看' if act.get('kind') == 'watch' else '会议'} · 已进行 {act.get('durationSec', 0)} 秒 · 已捕获环境语音 {act.get('lineCount', 0)} 条 · 手动要点 {len(act.get('notes') or [])} 条")
        for n in (act.get("notes") or [])[-6:]:
            out.append(f"- 笔记 {time.strftime('%H:%M', time.localtime(float(n.get('at') or 0)))}：{n.get('text')}")
        for ln in (act.get("lines") or [])[-6:]:
            out.append(f"- 语音 {time.strftime('%H:%M', time.localtime(float(ln.get('at') or 0)))}：{ln.get('text')}")
    else:
        out.append("【陪看 / 会议小记】现在没有进行中的小记。")
    hist = st.get("history") or []
    if hist:
        out.append("最近的小记：")
        for h in hist[-6:][::-1]:
            out.append(f"- {h.get('id')} · {h.get('date')} · 《{h.get('title')}》（约 {h.get('durationSec', 0)} 秒，{h.get('lineCount', 0)} 条语音）{('：' + str(h.get('snippet'))[:80]) if h.get('snippet') else ''}")
    out.append(f"说明：{st.get('note') or ''}")
    out.append("用法：whale_minutes（status/start kind=meeting|watch title=…/note text=…/stop/ list/get）；网页在「鲸鲸模式」页底部的「陪看 / 会议小记」面板。")
    return "\n".join(out)
