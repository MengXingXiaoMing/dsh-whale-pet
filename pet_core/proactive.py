"""主动交互总开关 + 夜间自动安静（跨进程持久化）。

关闭总开关后：
- 鲸鲸不再主动冒泡或语音（值班员、登录提醒、模式/计时器提醒、感官/屏幕/玩伴事件等全部静音）；
- 不再播报 ``whale_say`` 的主动进展，桌宠自己玩时的嘀咕气泡也关闭；
- **仍然正常回应你直接对她说的话/语音唤醒/手动操作**。

夜间自动安静（默认 23:00–07:30，可单独关闭/改时段）：
- 即使总开关开着，到了安静时段也自动按「关闭主动交互」处理，不会主动说话打扰睡眠；
- 到点结束自动恢复，不改变用户手动设置的总开关；你直接找她说话仍会正常回应。

状态保存在 ``runtime/proactive_config.json``（优先于 config.json 的 proactive 段），
桌宠进程、聊天服务（小书桌/手机远程）读写的是同一份开关。
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
from pathlib import Path
from typing import Any

_LOCK = threading.RLock()
FILENAME = "proactive_config.json"
DEFAULT_QUIET_HOURS: dict[str, Any] = {"enabled": True, "start": "23:00", "end": "07:30"}
_TIME_RE = re.compile(r"^([01]?\d|2[0-3]):([0-5]\d)$")


def _now() -> float:
    return time.time()


def _runtime_path(base_dir: str | Path) -> Path:
    return Path(base_dir) / "runtime" / FILENAME


def _normalize_time(value: Any, default: str) -> str:
    if isinstance(value, str):
        m = _TIME_RE.match(value.strip())
        if m:
            return f"{int(m.group(1)):02d}:{m.group(2)}"
    return default


def _parse_minutes(value: Any) -> int | None:
    m = _TIME_RE.match(str(value or "").strip())
    if not m:
        return None
    return int(m.group(1)) * 60 + int(m.group(2))


def normalize_quiet_hours(raw: Any = None, fallback: Any = None) -> dict[str, Any]:
    """合并并校验夜间安静时段；非法/相等边界回退到 fallback/默认值。"""
    base = dict(DEFAULT_QUIET_HOURS)
    if isinstance(fallback, dict):
        base["enabled"] = bool(fallback.get("enabled", base["enabled"]))
        base["start"] = _normalize_time(fallback.get("start"), base["start"])
        base["end"] = _normalize_time(fallback.get("end"), base["end"])
        if base["start"] == base["end"]:
            base = dict(DEFAULT_QUIET_HOURS)
    out = dict(base)
    if isinstance(raw, dict):
        if "enabled" in raw:
            out["enabled"] = bool(raw.get("enabled"))
        if "start" in raw:
            out["start"] = _normalize_time(raw.get("start"), out["start"])
        if "end" in raw:
            out["end"] = _normalize_time(raw.get("end"), out["end"])
        if out["start"] == out["end"]:
            out = dict(base)
    return {"enabled": bool(out["enabled"]), "start": str(out["start"]), "end": str(out["end"])}


def quiet_now(quiet: Any, now: float | None = None) -> bool:
    """当前本地时间是否处于夜间安静时段（支持跨午夜，如 23:00–07:30）。"""
    qh = normalize_quiet_hours(quiet)
    if not qh["enabled"]:
        return False
    s, e = _parse_minutes(qh["start"]), _parse_minutes(qh["end"])
    if s is None or e is None or s == e:
        return False
    lt = time.localtime(_now() if now is None else float(now))
    cur = lt.tm_hour * 60 + lt.tm_min
    return (s <= cur < e) if s < e else (cur >= s or cur < e)


def _config_section(base_dir: str | Path, config: dict[str, Any] | None = None) -> dict[str, Any]:
    cfg = config
    if not isinstance(cfg, dict):
        try:
            p = Path(base_dir) / "runtime" / "config.json"
            raw = json.loads(p.read_text(encoding="utf-8-sig")) if p.exists() else {}
            cfg = raw if isinstance(raw, dict) else {}
        except Exception:
            cfg = {}
    try:
        sec = (cfg or {}).get("proactive") if isinstance(cfg, dict) else None
        if isinstance(sec, dict):
            return sec
    except Exception:
        pass
    return {}


def _read_file(base_dir: str | Path) -> dict[str, Any] | None:
    path = _runtime_path(base_dir)
    if not path.exists():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
        if isinstance(data, dict) and "enabled" in data:
            return data
    except Exception:
        pass
    return None


def load_proactive_state(base_dir: str | Path, config: dict[str, Any] | None = None, now: float | None = None) -> dict[str, Any]:
    """读取当前状态（包含夜间自动安静是否生效）。文件损坏时安全回退配置。"""
    sec = _config_section(base_dir, config)
    cfg_enabled = bool(sec.get("enabled", True))
    cfg_quiet = normalize_quiet_hours(sec.get("quietHours"))
    f = _read_file(base_dir)
    if f is not None:
        master = bool(f.get("enabled"))
        quiet = normalize_quiet_hours(f.get("quietHours"), fallback=cfg_quiet)
        qnow = quiet_now(quiet, now)
        return {
            "enabled": master,
            "quietHours": quiet,
            "quietNow": qnow,
            "effectiveEnabled": bool(master and not qnow),
            "muteReason": "master_off" if not master else ("quiet_hours" if qnow else ""),
            "updatedAt": f.get("updatedAt"),
            "updatedBy": str(f.get("updatedBy") or ""),
            "source": "file",
        }
    qnow = quiet_now(cfg_quiet, now)
    return {
        "enabled": cfg_enabled,
        "quietHours": cfg_quiet,
        "quietNow": qnow,
        "effectiveEnabled": bool(cfg_enabled and not qnow),
        "muteReason": "master_off" if not cfg_enabled else ("quiet_hours" if qnow else ""),
        "updatedAt": None,
        "updatedBy": "",
        "source": "config",
    }


def proactive_state(base_dir: str | Path, config: dict[str, Any] | None = None, now: float | None = None) -> dict[str, Any]:
    st = load_proactive_state(base_dir, config, now)
    return {"ok": True, **st}


def is_proactive_enabled(base_dir: str | Path, config: dict[str, Any] | None = None) -> bool:
    """总开关（用户设置）是否开启；实际是否允许主动打扰请用 is_proactive_allowed。"""
    try:
        return bool(load_proactive_state(base_dir, config).get("enabled", True))
    except Exception:
        return True


def is_proactive_allowed(base_dir: str | Path, config: dict[str, Any] | None = None, now: float | None = None) -> bool:
    """此刻是否允许主动说话/冒泡（总开关开启且不在夜间自动安静时段）。"""
    try:
        return bool(load_proactive_state(base_dir, config, now).get("effectiveEnabled", True))
    except Exception:
        return True


def _write(base_dir: str | Path, *, enabled: bool, quiet: dict[str, Any], source: str) -> None:
    path = _runtime_path(base_dir)
    data = {
        "enabled": bool(enabled),
        "quietHours": normalize_quiet_hours(quiet),
        "updatedAt": _now(),
        "updatedBy": str(source or "local")[:40],
    }
    with _LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)


def set_proactive_enabled(
    base_dir: str | Path, enabled: bool, *, source: str = "local", now: float | None = None,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """原子写入总开关（保留已设置的夜间安静时段）并返回最新状态。"""
    cur = load_proactive_state(base_dir, config, now=now)
    _write(base_dir, enabled=bool(enabled), quiet=cur.get("quietHours") or DEFAULT_QUIET_HOURS, source=source)
    return proactive_state(base_dir, config, now=now)


def set_quiet_hours(
    base_dir: str | Path,
    *,
    enabled: bool | None = None,
    start: str | None = None,
    end: str | None = None,
    source: str = "local",
    now: float | None = None,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """修改夜间自动安静（保留总开关）；非法时间或首尾相同会抛 ValueError。"""
    cur = load_proactive_state(base_dir, config, now=now)
    quiet = dict(cur.get("quietHours") or DEFAULT_QUIET_HOURS)
    if enabled is not None:
        quiet["enabled"] = bool(enabled)
    if start is not None:
        if _parse_minutes(start) is None:
            raise ValueError("invalid_quiet_start")
        quiet["start"] = _normalize_time(start, quiet["start"])
    if end is not None:
        if _parse_minutes(end) is None:
            raise ValueError("invalid_quiet_end")
        quiet["end"] = _normalize_time(end, quiet["end"])
    if quiet["start"] == quiet["end"]:
        raise ValueError("quiet_hours_equal")
    _write(base_dir, enabled=bool(cur.get("enabled", True)), quiet=quiet, source=source)
    return proactive_state(base_dir, config, now=now)
