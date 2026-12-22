"""DSH 任务完成语音播报开关（独立于「自动朗读」，跨进程持久化）。

- 开启时：主 DSH 会话里的任务完成/带小插曲结束后，鲸鲸会用语音播报一句；
  即使「自动朗读」总开关关着，也会朗读这一条 DSH 任务完成播报。
- 关闭时：DSH 任务完成只冒泡提示，不播报语音（即使「自动朗读」开着也不读这一条）。
- 依然遵守「主动交互」总开关与「夜间自动安静」：总开关关闭或处于安静时段时不会出声。

状态保存在 runtime/task_voice_config.json；文件缺失/损坏时回退
config.json 的 watchman.dshVoiceEnabled（默认开启）。
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

_LOCK = threading.RLock()
FILENAME = "task_voice_config.json"


def _now() -> float:
    return time.time()


def _path(base_dir: str | Path) -> Path:
    return Path(base_dir) / "runtime" / FILENAME


def _config_fallback(base_dir: str | Path, config: dict[str, Any] | None = None) -> bool:
    cfg = config
    if not isinstance(cfg, dict):
        try:
            p = Path(base_dir) / "runtime" / "config.json"
            raw = json.loads(p.read_text(encoding="utf-8-sig")) if p.exists() else {}
            cfg = raw if isinstance(raw, dict) else {}
        except Exception:
            cfg = {}
    try:
        w = (cfg or {}).get("watchman") if isinstance(cfg, dict) else None
        if isinstance(w, dict) and "dshVoiceEnabled" in w:
            return bool(w.get("dshVoiceEnabled"))
    except Exception:
        pass
    return True


def get_task_voice_state(base_dir: str | Path, config: dict[str, Any] | None = None) -> dict[str, Any]:
    path = _path(base_dir)
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict) and "dshVoiceEnabled" in data:
                return {
                    "ok": True,
                    "dshVoiceEnabled": bool(data.get("dshVoiceEnabled")),
                    "updatedAt": data.get("updatedAt"),
                    "updatedBy": str(data.get("updatedBy") or ""),
                    "source": "file",
                }
        except Exception:
            pass
    return {
        "ok": True,
        "dshVoiceEnabled": _config_fallback(base_dir, config),
        "updatedAt": None,
        "updatedBy": "",
        "source": "config",
    }


def is_dsh_task_voice_enabled(base_dir: str | Path, config: dict[str, Any] | None = None) -> bool:
    try:
        return bool(get_task_voice_state(base_dir, config).get("dshVoiceEnabled", True))
    except Exception:
        return True


def set_dsh_task_voice_enabled(
    base_dir: str | Path, enabled: bool, *, source: str = "local", now: float | None = None,
    config: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """原子写入 DSH 任务完成语音开关并返回最新状态。"""
    path = _path(base_dir)
    data = {
        "dshVoiceEnabled": bool(enabled),
        "updatedAt": _now() if now is None else float(now),
        "updatedBy": str(source or "local")[:40],
    }
    with _LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)
    return get_task_voice_state(base_dir, config)
