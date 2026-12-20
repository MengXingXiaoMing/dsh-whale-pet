"""无训练的成长系统：从你的纠正里记住偏好、把成功经验固化成技能卡、写反思。

不训练/不改任何模型权重，也没有 GPU 消耗；所有内容保存在本地 runtime/growth/，
偏好会同步一条到鲸鲸的长期记忆本（MemoryStore，kind=explicit）里，让她下次更懂你。
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
import uuid
from pathlib import Path
from typing import Any, Callable

log = logging.getLogger("whale_pet.growth")

DEFAULT_GROWTH: dict[str, Any] = {"enabled": True, "autoCapturePreferences": True, "maxPreferences": 120, "maxSkills": 120, "maxReflections": 60}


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


def _clean(text: Any, limit: int = 160) -> str:
    return re.sub(r"\s+", " ", str(text or "")).strip()[:limit]


def detect_preference(text: str) -> str:
    """保守识别“主人对鲸鲸的相处偏好/纠正”；返回 category 或空字符串。"""
    t = _clean(text, 140)
    if len(t) < 4:
        return ""
    if t.endswith(("吗", "？", "?", "呢")):
        return ""
    if t.startswith(("帮我", "帮我看看", "你去", "把", "查一下", "打开", "关掉", "运行", "训练", "生成")):
        return ""
    if re.search(r"(以后|今后|下次|以后都|从现在起|往后).{0,6}(别|不要|要|记得|先|可以|多|少|叫我|直接|不用|必须)", t):
        return "boundary" if re.search(r"别|不要|不用|不许", t) else "preference"
    if re.search(r"^(别|不要|不许|少|记住|记得|我希望|我喜欢|我不喜欢|我讨厌|能不能别|可不可以别|你不要|你别)", t):
        if re.search(r"别|不要|不许|少|讨厌|不喜欢", t):
            return "boundary"
        return "preference"
    if re.search(r"(我喜欢你|我不喜欢你|你太啰嗦|太正式了|说话太长|别这么正式|别这么啰嗦|别打断我|别插嘴|别催我|安静一点|安静点)", t):
        return "style"
    return ""


class GrowthService:
    def __init__(self, base_dir: Path | str, config: dict[str, Any] | None = None, *,
                 memory_add: Callable[..., Any] | None = None,
                 memory_delete: Callable[[str], Any] | None = None):
        self.base_dir = Path(base_dir).resolve()
        self.runtime = self.base_dir / "runtime"
        self.dir = self.runtime / "growth"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.pref_path = self.dir / "preferences.json"
        self.skills_path = self.dir / "skills.json"
        self.reflections_path = self.dir / "reflections.json"
        self.skills_md_path = self.dir / "SKILLS.md"
        if config is None:
            config = _read_json(self.runtime / "config.json", {}) or {}
        gcfg = config.get("growth") if isinstance(config, dict) else None
        self.cfg = dict(DEFAULT_GROWTH)
        if isinstance(gcfg, dict):
            self.cfg.update(gcfg)
        self.enabled = bool(self.cfg.get("enabled", True))
        self.auto_capture = bool(self.cfg.get("autoCapturePreferences", True))
        self.memory_add = memory_add
        self.memory_delete = memory_delete
        self._lock = threading.RLock()
        self._prefs: list[dict[str, Any]] = self._load_list(self.pref_path, "preferences")
        self._skills: list[dict[str, Any]] = self._load_list(self.skills_path, "skills")
        self._reflections: list[dict[str, Any]] = self._load_list(self.reflections_path, "reflections")

    def _load_list(self, path: Path, key: str) -> list[dict[str, Any]]:
        data = _read_json(path, {})
        if isinstance(data, dict) and isinstance(data.get(key), list):
            return [x for x in data[key] if isinstance(x, dict)]
        if isinstance(data, list):
            return [x for x in data if isinstance(x, dict)]
        return []

    def _save_list(self, path: Path, key: str, items: list[dict[str, Any]]) -> None:
        try:
            _write_json_atomic(path, {key: items})
        except Exception:
            log.debug("save growth file failed", exc_info=True)

    # ------------------------------------------------------------ preferences
    def preferences(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(x) for x in self._prefs]

    def add_preference(self, text: str, category: str = "general", source: str = "user", *, pinned: bool = False) -> dict[str, Any]:
        clean = _clean(text, 160)
        if len(clean) < 2:
            return {"ok": False, "error": "empty", "message": "这条偏好太短啦，没记住～"}
        category = _clean(category or "general", 20) or "general"
        norm = re.sub(r"[\s，。！？,.!?~～]+", "", clean).lower()
        with self._lock:
            for old in self._prefs:
                if re.sub(r"[\s，。！？,.!?~～]+", "", str(old.get("text") or "")).lower() == norm:
                    old["updatedAt"] = time.time()
                    old["count"] = int(old.get("count", 1)) + 1
                    self._save_list(self.pref_path, "preferences", self._prefs)
                    return {"ok": True, "duplicate": True, "preference": dict(old), "message": "这条鲸鲸已经记住啦～"}
            now = time.time()
            entry = {"id": f"pref-{uuid.uuid4().hex[:10]}", "text": clean, "category": category, "source": source[:24], "createdAt": now, "updatedAt": now, "count": 1, "memoryId": ""}
            if callable(self.memory_add):
                try:
                    mem = self.memory_add(clean, kind="explicit", weight=2.2 if category == "boundary" else 2.0, pinned=bool(pinned), source="growth-preference", tags=["鲸鲸约定", category])
                    if isinstance(mem, dict) and mem.get("id"):
                        entry["memoryId"] = str(mem["id"])
                except Exception:
                    log.debug("memory_add failed", exc_info=True)
            self._prefs.append(entry)
            self._prefs = self._prefs[-int(self.cfg.get("maxPreferences", 120) or 120):]
            self._save_list(self.pref_path, "preferences", self._prefs)
        return {"ok": True, "preference": dict(entry), "message": "记住啦～以后鲸鲸会照着这个来。"}

    def remove_preference(self, pref_id: str = "", text: str = "") -> dict[str, Any]:
        with self._lock:
            target = None
            for p in self._prefs:
                if (pref_id and p.get("id") == pref_id) or (text and normalize_text(p.get("text")) == normalize_text(text)):
                    target = p
                    break
            if target is None:
                return {"ok": False, "error": "not_found", "message": "没有找到这条偏好哦～"}
            self._prefs = [p for p in self._prefs if p is not target]
            self._save_list(self.pref_path, "preferences", self._prefs)
            mid = str(target.get("memoryId") or "")
            if mid and callable(self.memory_delete):
                try:
                    self.memory_delete(mid)
                except Exception:
                    log.debug("memory_delete failed", exc_info=True)
        return {"ok": True, "removed": dict(target), "message": "已经忘掉这条偏好啦～"}

    def maybe_capture_from_chat(self, text: str) -> dict[str, Any] | None:
        if not self.enabled or not self.auto_capture:
            return None
        cat = detect_preference(text)
        if not cat:
            return None
        res = self.add_preference(text, category=cat, source="chat-auto")
        if res.get("ok") and not res.get("duplicate"):
            return res
        return None

    # ----------------------------------------------------------------- skills
    def skills(self) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(x) for x in self._skills]

    def add_skill(self, title: str, steps: Any, *, tags: list[str] | None = None, source: str = "agent") -> dict[str, Any]:
        t = _clean(title, 80)
        if len(t) < 2:
            return {"ok": False, "error": "empty_title", "message": "技能标题太短啦～"}
        if isinstance(steps, list):
            step_list = [_clean(s, 200) for s in steps if _clean(s, 200)]
        else:
            step_list = [_clean(line, 200) for line in re.split(r"[\n；;]+", str(steps or "")) if _clean(line, 200)]
        if not step_list:
            return {"ok": False, "error": "empty_steps", "message": "技能还没有具体步骤呢～"}
        with self._lock:
            now = time.time()
            for old in self._skills:
                if normalize_text(old.get("title")) == normalize_text(t):
                    old["steps"] = step_list
                    old["updatedAt"] = now
                    old["uses"] = int(old.get("uses", 0)) + 1
                    if tags:
                        old["tags"] = sorted(set(old.get("tags", [])) | {_clean(x, 20) for x in tags if _clean(x, 20)})
                    self._save_skills_locked()
                    return {"ok": True, "updated": True, "skill": dict(old), "message": "把这条经验补充完整啦～"}
            entry = {"id": f"skill-{uuid.uuid4().hex[:10]}", "title": t, "steps": step_list, "tags": sorted({_clean(x, 20) for x in (tags or []) if _clean(x, 20)}), "source": source[:24], "createdAt": now, "updatedAt": now, "uses": 1}
            self._skills.append(entry)
            self._skills = self._skills[-int(self.cfg.get("maxSkills", 120) or 120):]
            self._save_skills_locked()
        return {"ok": True, "skill": dict(entry), "message": "又点亮了一个新技能～下次遇到就会做啦！"}

    def _save_skills_locked(self) -> None:
        self._save_list(self.skills_path, "skills", self._skills)
        try:
            lines = ["# 鲸鲸学会的技能卡（无训练经验蒸馏）", ""]
            for s in self._skills[-80:]:
                lines.append(f"## {s.get('title')}")
                for i, step in enumerate(s.get("steps") or [], 1):
                    lines.append(f"{i}. {step}")
                lines.append("")
            self.skills_md_path.write_text("\n".join(lines), encoding="utf-8")
        except Exception:
            pass

    def auto_record_job(self, ev: dict[str, Any]) -> dict[str, Any] | None:
        """值班员报告后台任务成功后，把可复用流程记成技能卡（不是模型训练）。"""
        if not self.enabled or not isinstance(ev, dict) or ev.get("type") != "job_finished":
            return None
        action = str(ev.get("jobAction") or "").strip().lower()
        if action not in ("train", "export", "eval"):
            return None
        label = str(ev.get("jobLabel") or action)
        title = {"train": "LlamaFactory 训练任务跑完后的验收流程", "export": "LlamaFactory 模型导出后的检查流程", "eval": "LlamaFactory 评测任务完成后的查看流程"}.get(action, f"{label}完成流程")
        steps = [
            f"通过 whale_llm_factory 的 {action} 启动真实任务；先用 validate_config / environment 检查配置与环境。",
            "鲸鲸任务值班员自动观察 runtime/jobs 状态，结束后发来成功汇报。",
            f"查看最近一次任务详情与日志：{ev.get('text') or ev.get('remark') or ''}",
            "确认输出文件/评测指标后，再向主人汇报结果；失败时保留日志并用 job_status 排查，不重复启动同一任务。",
        ]
        return self.add_skill(title, steps, tags=["llm_factory", action], source="watchman-job")

    # ------------------------------------------------------------- reflections
    def reflections(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._lock:
            return [dict(x) for x in self._reflections[-max(1, limit):]]

    def add_reflection(self, period: str, text: str, *, highlights: list[str] | None = None, stats: dict[str, Any] | None = None) -> dict[str, Any]:
        clean = _clean(text, 900)
        if len(clean) < 2:
            return {"ok": False, "error": "empty"}
        now = time.time()
        entry = {"id": f"refl-{uuid.uuid4().hex[:10]}", "period": _clean(period or "daily", 16), "date": time.strftime("%Y-%m-%d", time.localtime(now)), "createdAt": now, "text": clean, "highlights": [_clean(h, 120) for h in (highlights or []) if _clean(h, 120)][:8], "stats": dict(stats or {})}
        with self._lock:
            self._reflections.append(entry)
            self._reflections = self._reflections[-int(self.cfg.get("maxReflections", 60) or 60):]
            self._save_list(self.reflections_path, "reflections", self._reflections)
        return {"ok": True, "reflection": entry}

    def status(self) -> dict[str, Any]:
        with self._lock:
            prefs = [dict(x) for x in self._prefs]
            skills = [dict(x) for x in self._skills]
            refl = [dict(x) for x in self._reflections[-12:]]
        return {"ok": True, "enabled": self.enabled, "autoCapture": self.auto_capture, "preferences": prefs, "skills": skills, "reflections": refl, "counts": {"preferences": len(prefs), "skills": len(skills), "reflections": len(self._reflections)}}


def normalize_text(s: Any) -> str:
    return re.sub(r"[\s，。！？,.!?~～、:：;；\"'“”‘’()（）]+", "", str(s or "")).lower()


def format_growth_text(st: dict[str, Any]) -> str:
    if not isinstance(st, dict):
        return "成长记录还没有状态。"
    out = [f"【鲸鲸的成长记录 · 无训练经验蒸馏】偏好 {st.get('counts', {}).get('preferences', 0)} 条｜技能卡 {st.get('counts', {}).get('skills', 0)} 张｜反思 {st.get('counts', {}).get('reflections', 0)} 篇"]
    prefs = st.get("preferences") or []
    if prefs:
        out.append("记住的约定/偏好（会进长期记忆影响以后回复）：")
        for p in prefs[-8:]:
            out.append(f"- [{p.get('category')}] {p.get('text')}")
    skills = st.get("skills") or []
    if skills:
        out.append("学会的技能卡：")
        for s in skills[-5:]:
            steps = " → ".join(str(x) for x in (s.get("steps") or [])[:4])
            out.append(f"- {s.get('title')}：{steps[:180]}")
    refl = st.get("reflections") or []
    if refl:
        out.append("最近反思：")
        for r in refl[-3:]:
            out.append(f"- [{r.get('period')} {r.get('date')}] {r.get('text')}")
    out.append("用法：whale_growth（status/preferences/remember/forget/skills/learn_skill/reflect）；你也可以直接对鲸鲸说“以后别……”“我喜欢……”，她会自动记下来。")
    return "\n".join(out)
