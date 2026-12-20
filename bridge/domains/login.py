"""登录小管家（whale_login）：轻量登录态持久化检查 + 需要登录/验证时提醒。"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any

from common import BridgeError

CHAT_URL = str(os.environ.get("WHALE_CHAT_URL") or "http://127.0.0.1:8793").rstrip("/")


def _request(method: str, path: str, payload: dict[str, Any] | None = None, timeout: float = 15.0) -> dict[str, Any]:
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
        raise BridgeError("login_http", f"登录小管家服务返回 HTTP {exc.code}：{obj.get('error') or ''}") from exc
    except Exception as exc:  # noqa: BLE001
        raise BridgeError("login_unavailable", f"鲸鲸的聊天服务未在线，登录小管家暂时不可用（{type(exc).__name__}）") from exc


def dispatch(action: str, p: dict[str, Any]) -> str:
    from pet_core.login_guard import format_login_text, sanitize_url

    act = str(action or "status").strip().lower()
    p = p if isinstance(p, dict) else {}
    if act in ("status", "state", "check", "sites"):
        st = _request("GET", "/api/login/state", timeout=10.0)
        return format_login_text(st)
    if act in ("report_login_needed", "need_login", "login_wall", "report", "report_verification"):
        url = sanitize_url(str(p.get("url") or "").strip())
        site = str(p.get("site") or p.get("domain") or "").strip()
        label = str(p.get("label") or "").strip()
        reason = str(p.get("reason") or ("检测到人机验证" if "verif" in act else "检测到登录提示")).strip()
        if not url and not site:
            raise BridgeError("invalid_parameter", "report_login_needed 需要 url 或 site（例如 url=https://jimeng.jianying.com/...）")
        res = _request("POST", "/api/login/event", {"type": "login_wall", "url": url, "site": site, "label": label, "reason": reason}, timeout=12.0)
        msg = "已经登记并会提醒主人亲自登录/验证。" if res.get("notified") else "已经登记；提醒冷却中或主动提醒未开启，主人在状态里能看到。"
        return msg + "\n" + format_login_text(res.get("status") or _request("GET", "/api/login/state", timeout=10.0))
    if act in ("mark_logged_in", "logged_in", "login_ok", "mark_ready"):
        site = str(p.get("site") or p.get("domain") or "").strip()
        url = sanitize_url(str(p.get("url") or "").strip())
        label = str(p.get("label") or "").strip()
        if not site and not url:
            raise BridgeError("invalid_parameter", "mark_logged_in 需要 site 或 url")
        res = _request("POST", "/api/login/mark_logged_in", {"site": site, "url": url, "label": label}, timeout=12.0)
        return "好的，我记下这个网站主人已经手动登录好啦。\n" + format_login_text(res.get("status") or _request("GET", "/api/login/state", timeout=10.0))
    if act in ("watch_site", "add_site", "remember_site"):
        site = str(p.get("site") or p.get("domain") or "").strip()
        url = sanitize_url(str(p.get("url") or "").strip())
        label = str(p.get("label") or "").strip()
        if not site and not url:
            raise BridgeError("invalid_parameter", "watch_site 需要 site（域名）或 url")
        res = _request("POST", "/api/login/watch_site", {"site": site, "url": url, "label": label}, timeout=12.0)
        if not res.get("ok"):
            raise BridgeError("login_watch_failed", str(res.get("error") or "添加网站失败"))
        return "已把这个网站加入登录关注清单。\n" + format_login_text(res.get("status") or _request("GET", "/api/login/state", timeout=10.0))
    if act in ("set_enabled", "enable", "disable", "toggle", "on", "off", "set_proactive"):
        if act in ("enable", "on"):
            enabled = True
        elif act in ("disable", "off"):
            enabled = False
        elif act == "toggle":
            cur = _request("GET", "/api/login/state", timeout=10.0)
            enabled = not bool(cur.get("enabled"))
        else:
            if "enabled" in p:
                enabled = bool(p.get("enabled"))
            else:
                cur = _request("GET", "/api/login/state", timeout=10.0)
                enabled = not bool(cur.get("enabled"))
        st = _request("POST", "/api/login/toggle", {"enabled": enabled}, timeout=10.0)
        head = "登录小管家已开启。" if enabled else "登录小管家已关闭。"
        return head + "\n" + format_login_text(st)
    raise BridgeError("unknown_action", f"login 不支持动作：{action}（可用：status / report_login_needed / mark_logged_in / watch_site / set_enabled / toggle）")
