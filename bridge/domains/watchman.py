"""任务值班员（whale_watchman）：查询/控制聊天服务里的 WatchmanService。"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

from common import BridgeError

CHAT_URL = str(os.environ.get("WHALE_CHAT_URL") or "http://127.0.0.1:8793").rstrip("/")


def _request(method: str, path: str, payload: dict[str, Any] | None = None, timeout: float = 20.0) -> dict[str, Any]:
    data = json.dumps(payload or {}, ensure_ascii=False).encode("utf-8") if method == "POST" else None
    req = urllib.request.Request(CHAT_URL + path, data=data, method=method, headers={"Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read().decode("utf-8", "replace")
            obj = json.loads(raw) if raw else {}
            return obj if isinstance(obj, dict) else {"ok": True, "result": obj}
    except urllib.error.HTTPError as exc:
        try:
            obj = json.loads(exc.read().decode("utf-8", "replace"))
        except Exception:
            obj = {}
        raise BridgeError("watchman_http", f"任务值班员服务返回 HTTP {exc.code}：{obj.get('error') or ''}") from exc
    except Exception as exc:  # noqa: BLE001
        raise BridgeError("watchman_unavailable", f"鲸鲸的聊天服务未在线，任务值班员暂时不可用（{type(exc).__name__}）") from exc


def dispatch(action: str, p: dict[str, Any]) -> str:
    from pet_core.watchman import format_watchman_text

    act = str(action or "status").strip().lower()
    p = p if isinstance(p, dict) else {}
    if act in ("status", "state", "jobs", "progress", "check_status"):
        st = _request("GET", "/api/watchman/state", timeout=10.0)
        return format_watchman_text(st)
    if act in ("check", "scan", "poll", "refresh", "check_now"):
        st = _request("POST", "/api/watchman/check", {}, timeout=20.0)
        n = st.get("newEvents", 0)
        return f"值班员已扫描一次任务状态，新产生 {n} 条待汇报提醒。\n" + format_watchman_text(st)
    if act in ("set_enabled", "enable", "disable", "toggle", "on", "off", "set_proactive"):
        if act in ("enable", "on"):
            enabled = True
        elif act in ("disable", "off"):
            enabled = False
        elif act == "set_proactive":
            cur = _request("GET", "/api/watchman/state", timeout=10.0)
            enabled = bool(p.get("enabled")) if "enabled" in p else (not bool(cur.get("proactive", True)))
        elif act == "toggle":
            cur = _request("GET", "/api/watchman/state", timeout=10.0)
            enabled = not bool(cur.get("enabled"))
        else:
            if "enabled" in p:
                enabled = bool(p.get("enabled"))
            else:
                cur = _request("GET", "/api/watchman/state", timeout=10.0)
                enabled = not bool(cur.get("enabled"))
        st = _request("POST", "/api/watchman/toggle", {"enabled": enabled}, timeout=10.0)
        head = "任务值班员已开启，我会替你盯着后台长任务。" if enabled else "任务值班员已关闭，不再主动汇报任务。"
        return head + "\n" + format_watchman_text(st)
    raise BridgeError("unknown_action", f"watchman 不支持动作：{action}（可用：status / check / set_enabled / toggle）")
