"""鲸鲸桌宠窗口控制：让 DSH 或其它 agent 主动打开/显示/隐藏桌宠、打开聊天、切换置顶。

底层复用 tools/pet_launcher.py：保证后台守护/托盘常驻，通过原子命令文件驱动 pet_app。
"""
from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any

from common import BridgeError

ROOT = Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"
if str(TOOLS) not in sys.path:
    sys.path.insert(0, str(TOOLS))

import pet_launcher  # noqa: E402


def dispatch(action: str, payload: dict[str, Any] | None) -> str:
    p = payload if isinstance(payload, dict) else {}
    if action == "status":
        res = pet_launcher.status()
    elif action in ("open", "show"):
        res = pet_launcher.control("open")
    elif action == "open_chat":
        res = pet_launcher.control("open_chat")
    elif action == "hide":
        res = pet_launcher.control("hide")
    elif action == "set_always_on_top":
        if "enabled" not in p:
            raise BridgeError("invalid_parameter", "set_always_on_top 需要 enabled(true/false)")
        res = pet_launcher.control("set_always_on_top", enabled=bool(p.get("enabled")))
    elif action == "toggle_always_on_top":
        res = pet_launcher.control("toggle_always_on_top")
    else:
        raise BridgeError("unknown_action", f"pet_window 不支持动作：{action}")
    if action != "status" and not res.get("ok"):
        raise BridgeError("pet_window_failed", str(res.get("error") or "桌宠窗口操作失败"))
    return json.dumps(res, ensure_ascii=False)
