"""主动交互总开关（跨进程持久化）。

关闭后：
- 鲸鲸不再主动冒泡或语音（值班员、登录提醒、模式/计时器提醒、感官/屏幕/玩伴事件等全部静音）；
- 不再播报 ``whale_say`` 的主动进展；
- 桌宠自己玩时的嘀咕气泡也关闭；
- **仍然正常回应你直接对她说的话/语音唤醒/手动操作**。

状态保存在 ``runtime/proactive_config.json``（优先于 config.json 的 proactive.enabled），
这样桌宠进程、聊天服务（小书桌/手机远程）读写的是同一份开关。
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

_LOCK = threading.RLock()
FILENAME = "proactive_config.json"


def _runtime_path(base_dir: str | Path) -> Path:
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
        sec = (cfg or {}).get("proactive") if isinstance(cfg, dict) else None
        if isinstance(sec, dict):
            return bool(sec.get("enabled", True))
    except Exception:
        pass
    return True


def load_proactive_state(base_dir: str | Path, config: dict[str, Any] | None = None) -> dict[str, Any]:
    """读取当前开关；即使文件损坏也安全回退到默认开启，绝不影响桌宠运行。"""
    path = _runtime_path(base_dir)
    if path.exists():
        try:
            data = json.loads(path.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict) and "enabled" in data:
                return {
                    "enabled": bool(data.get("enabled")),
                    "updatedAt": data.get("updatedAt"),
                    "updatedBy": str(data.get("updatedBy") or ""),
                    "source": "file",
                }
        except Exception:
            pass
    return {"enabled": _config_fallback(base_dir, config), "updatedAt": None, "updatedBy": "", "source": "config"}


def proactive_state(base_dir: str | Path, config: dict[str, Any] | None = None) -> dict[str, Any]:
    st = load_proactive_state(base_dir, config)
    return {"ok": True, **st}


def is_proactive_enabled(base_dir: str | Path, config: dict[str, Any] | None = None) -> bool:
    try:
        return bool(load_proactive_state(base_dir, config).get("enabled", True))
    except Exception:
        return True


def set_proactive_enabled(base_dir: str | Path, enabled: bool, *, source: str = "local") -> dict[str, Any]:
    """原子写入开关并返回最新状态。"""
    path = _runtime_path(base_dir)
    data = {
        "enabled": bool(enabled),
        "updatedAt": time.time(),
        "updatedBy": str(source or "local")[:40],
    }
    with _LOCK:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, path)
    return {"ok": True, **data, "source": "file"}
