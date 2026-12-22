"""口袋鲸鲸：本机 ↔ 自建 HTTPS 中转 ↔ 手机 PWA 的安全远程连接。

原理：
- 家里这台电脑只主动向外连接你自建的 HTTPS 中转（HTTPS 长轮询），**不在路由器上开任何入站端口**；
- 手机 PWA 用同一个一次性配对码连接到同一个 room；中转只转发经过白名单过滤的 `/api/pocket/*` 请求，
  不接触模型密钥/浏览器 Cookie/账号密码，也不保存聊天记录（只在内存队列短暂停留后返回并清理）；
- 配对码只保存在本机 runtime/pocket/pairing.json 与手机浏览器本地，不写日志、不写状态文件、不输出到远程请求。
- 用户可在桌面「口袋鲸鲸」配对页复制链接/配对码给手机，或以后用二维码；关闭开关后中转显示家端离线。
"""
from __future__ import annotations

import base64
import concurrent.futures
import hashlib
import json
import logging
import os
import re
import secrets
import threading
import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

log = logging.getLogger("whale_pet.pocket_link")

DEFAULT_POCKET: dict[str, Any] = {
    "enabled": True,
    "serverUrl": "",
    "pollIntervalSec": 0.9,
    "localApi": "http://127.0.0.1:8793",
    "enabledForRemote": True,
}

# 手机端通过中转能访问的本地路径白名单（绝不含配对页/本地管理/模型工厂等）
REMOTE_ALLOWLIST: dict[str, set[str]] = {
    "/api/pocket/ping": {"GET"},
    "/api/pocket/overview": {"GET"},
    "/api/pocket/chat": {"POST"},
    "/api/pocket/mode": {"POST"},
    "/api/pocket/timer": {"POST"},
    "/api/pocket/room": {"GET", "POST"},
    "/api/pocket/play": {"GET", "POST"},
    "/api/pocket/diary": {"GET", "POST"},
    "/api/pocket/growth": {"GET", "POST"},
    "/api/pocket/creator": {"GET", "POST"},
    "/api/pocket/events": {"GET"},
    "/api/pocket/messages": {"GET"},
    "/api/pocket/proactive": {"GET", "POST"},
    "/api/pocket/task-voice": {"GET", "POST"},
    "/api/pocket/minutes": {"GET", "POST"},
}

_CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # 去掉容易混淆的 I/O/0/1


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


def generate_pair_code() -> str:
    """生成 24 位高熵配对码（按 4 位分组显示，方便手抄/复制）。"""
    raw = "".join(secrets.choice(_CODE_ALPHABET) for _ in range(24))
    return "-".join(raw[i:i + 4] for i in range(0, 24, 4))


def normalize_pair_code(code: str) -> str:
    return re.sub(r"[^A-Z2-9]", "", str(code or "").upper())


def room_for_code(code: str) -> str:
    return hashlib.sha256(normalize_pair_code(code).encode("utf-8")).hexdigest()[:20]


def build_pair_link(base_url: str, code: str) -> str:
    base = str(base_url or "").rstrip("/")
    return f"{base}/#pair={normalize_pair_code(code)}"


class PocketLinkService:
    def __init__(self, base_dir: Path | str, config: dict[str, Any] | None = None, *,
                 local_post: Callable[[str, str, dict[str, Any]], tuple[int, dict[str, Any]]] | None = None,
                 relay_post: Callable[[str, dict[str, Any], float], dict[str, Any]] | None = None,
                 clock: Callable[[], float] | None = None):
        self.base_dir = Path(base_dir).resolve()
        self.runtime = self.base_dir / "runtime"
        self.dir = self.runtime / "pocket"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.pairing_path = self.dir / "pairing.json"
        self.state_path = self.dir / "state.json"
        if config is None:
            config = _read_json(self.runtime / "config.json", {}) or {}
        pcfg = config.get("pocket") if isinstance(config, dict) else None
        self.cfg = dict(DEFAULT_POCKET)
        if isinstance(pcfg, dict):
            self.cfg.update(pcfg)
        self.enabled = bool(self.cfg.get("enabled", True))
        self.server_url = str(self.cfg.get("serverUrl") or os.environ.get("WHALE_POCKET_RELAY_URL") or DEFAULT_POCKET["serverUrl"]).rstrip("/")
        self.poll_interval = max(0.3, min(10.0, float(self.cfg.get("pollIntervalSec", 0.9) or 0.9)))
        self.local_api = str(self.cfg.get("localApi") or "http://127.0.0.1:8793").rstrip("/")
        self._clock = clock or time.time
        self._local_post = local_post
        self._relay_post = relay_post
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._registered = False
        self._last_register_at = 0.0
        self._last_poll_at = 0.0
        self._last_reply_at = 0.0
        self._last_error = ""
        self._connected = False
        self._handled = 0
        self._errors = 0
        self._workers = concurrent.futures.ThreadPoolExecutor(max_workers=3, thread_name_prefix="whale-pocket-handler")
        self._inflight: set[concurrent.futures.Future[Any]] = set()
        self._recent_requests: list[dict[str, Any]] = []
        self._load_existing()
        self._pairing = self._load_or_create_pairing()

    def _load_or_create_pairing(self) -> dict[str, Any]:
        data = _read_json(self.pairing_path, {})
        code = normalize_pair_code((data or {}).get("code") if isinstance(data, dict) else "")
        if len(code) < 16:
            code = normalize_pair_code(generate_pair_code())
            data = {"code": code, "createdAt": self._clock(), "version": 1}
            _write_json_atomic(self.pairing_path, data)
            try:
                os.chmod(self.pairing_path, 0o600)
            except Exception:
                pass
        room = room_for_code(code)
        pretty = "-".join(code[i:i + 4] for i in range(0, len(code), 4))
        return {"code": pretty, "normalized": code, "room": room}

    def _load_existing(self) -> None:
        try:
            saved = _read_json(self.runtime / "pocket" / "prefs.json", {}) or {}
            if isinstance(saved, dict) and "enabled" in saved:
                self.enabled = bool(saved["enabled"])
        except Exception:
            pass

    def _save_prefs(self) -> None:
        try:
            _write_json_atomic(self.dir / "prefs.json", {"enabled": bool(self.enabled)})
        except Exception:
            pass

    # --------------------------------------------------------------- lifecycle
    def start(self) -> bool:
        with self._lock:
            if self._thread is not None and self._thread.is_alive() and not self._stop.is_set():
                return True
            self._stop = threading.Event()
            self._thread = threading.Thread(target=self._loop, name="whale-pocket-link", daemon=True)
            self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()
        t = self._thread
        if t is not None and t.is_alive() and t is not threading.current_thread():
            t.join(timeout=2.0)
        self._persist()

    shutdown = stop

    def _loop(self) -> None:
        stop = self._stop
        if stop.wait(2.0):
            return
        backoff = 0.0
        while not stop.is_set():
            if not self.enabled or not self.server_url:
                self._connected = False
                if self.enabled and not self.server_url:
                    self._last_error = "not_configured"
                stop.wait(1.0 if not self.enabled else 5.0)
                continue
            try:
                ok = self.poll_once()
                backoff = 0.0 if ok else min(20.0, max(2.0, backoff * 1.7 if backoff else 2.0))
            except Exception as exc:  # noqa: BLE001
                self._last_error = f"{type(exc).__name__}"
                self._connected = False
                self._errors += 1
                backoff = min(20.0, max(2.0, backoff * 1.7 if backoff else 2.0))
                log.debug("pocket link poll failed: %s", self._last_error)
            self._persist()
            stop.wait(self.poll_interval if backoff == 0 else backoff)

    # ------------------------------------------------------------ relay / local
    def _default_relay_post(self, path: str, payload: dict[str, Any], timeout: float) -> dict[str, Any]:
        import requests
        url = self.server_url + path
        resp = requests.post(url, json=payload, timeout=timeout, headers={"User-Agent": "whale-pocket-link/1.0", "Accept": "application/json"})
        try:
            data = resp.json()
        except Exception:
            data = {}
        if not isinstance(data, dict):
            data = {}
        data.setdefault("ok", resp.status_code == 200)
        data["_http"] = resp.status_code
        return data

    def _relay(self, path: str, payload: dict[str, Any], timeout: float = 12.0) -> dict[str, Any]:
        if callable(self._relay_post):
            return self._relay_post(path, payload, timeout)
        return self._default_relay_post(path, payload, timeout)

    def _default_local_call(self, method: str, path: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        import requests
        url = self.local_api + path
        try:
            if method == "GET":
                resp = requests.get(url, params=body or None, timeout=150.0)
            else:
                resp = requests.post(url, json=body or {}, timeout=170.0)
            try:
                data = resp.json()
            except Exception:
                data = {"ok": False, "error": "invalid_local_response"}
            return resp.status_code, data if isinstance(data, dict) else {"ok": True, "data": data}
        except Exception as exc:  # noqa: BLE001
            return 502, {"ok": False, "error": "local_unavailable", "message": "鲸鲸的本地服务暂时没有响应，请稍后再试～"}

    def _local_call(self, method: str, path: str, body: dict[str, Any]) -> tuple[int, dict[str, Any]]:
        if callable(self._local_post):
            return self._local_post(method, path, body)
        return self._default_local_call(method, path, body)

    def register(self) -> bool:
        if not self.server_url:
            with self._lock:
                self._registered = False
                self._last_error = "not_configured"
            return False
        try:
            res = self._relay("/api/agent/register", {"room": self._pairing["room"], "code": self._pairing["normalized"], "name": "鲸鲸的电脑", "ts": self._clock()}, timeout=10.0)
            ok = bool(res.get("ok")) and int(res.get("_http", 200) or 200) == 200
            with self._lock:
                self._registered = ok
                self._last_register_at = self._clock() if ok else self._last_register_at
                self._last_error = "" if ok else f"register_failed:{res.get('error') or res.get('_http')}"
            return ok
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                self._registered = False
                self._last_error = f"register_error:{type(exc).__name__}"
            return False

    def poll_once(self) -> bool:
        """注册（如需要）并拉取一批手机请求执行；返回本轮是否与中转正常通信。"""
        if not self.enabled:
            self._connected = False
            return True
        if not self._registered:
            if not self.register():
                return False
        res = self._relay("/api/agent/poll", {"room": self._pairing["room"], "code": self._pairing["normalized"], "ts": self._clock()}, timeout=15.0)
        http_code = int(res.get("_http", 200) or 200)
        if http_code in (401, 403, 404) or not res.get("ok"):
            self._registered = False
            self._connected = False
            self._last_error = f"poll_failed:{res.get('error') or http_code}"
            return False
        now = self._clock()
        with self._lock:
            self._connected = True
            self._last_poll_at = now
            self._last_error = ""
        requests_list = res.get("requests") if isinstance(res.get("requests"), list) else []
        for item in requests_list[:20]:
            if not isinstance(item, dict):
                continue
            # 独立线程执行本地请求：聊天可能要几十秒，不能阻塞家端继续心跳/拉取其它请求
            fut = self._workers.submit(self._handle_request, item)
            with self._lock:
                self._inflight.add(fut)
            fut.add_done_callback(self._forget_future)
        return True

    def _forget_future(self, fut: concurrent.futures.Future[Any]) -> None:
        with self._lock:
            self._inflight.discard(fut)

    def wait_idle(self, timeout: float = 5.0) -> bool:
        """等待所有正在执行的本地手机请求处理完（测试/优雅退出用）。"""
        deadline = time.time() + timeout
        while time.time() < deadline:
            with self._lock:
                pending = [f for f in self._inflight if not f.done()]
            if not pending:
                return True
            time.sleep(0.03)
        return False

    def _handle_request(self, item: dict[str, Any]) -> None:
        rid = str(item.get("id") or "")[:64]
        method = str(item.get("method") or "GET").upper()
        path = str(item.get("path") or "")
        body = item.get("body") if isinstance(item.get("body"), dict) else {}
        if not rid:
            return
        # 只允许白名单路径与 GET/POST；路径规范化，拒绝 ../、查询字符串、奇怪字符
        clean_path = path.split("?", 1)[0].rstrip("/")
        allowed = REMOTE_ALLOWLIST.get(clean_path)
        remote_enabled = bool(self.cfg.get("enabledForRemote", True))
        if not remote_enabled:
            status, reply = 403, {"ok": False, "error": "remote_disabled", "message": "鲸鲸暂时关闭了手机远程访问。"}
        elif not allowed or method not in allowed or not re.match(r"^/api/pocket/[a-z0-9_-]+$", clean_path) or ".." in path:
            status, reply = 403, {"ok": False, "error": "forbidden_path", "message": "这个操作不允许从手机远程访问哦～"}
        else:
            try:
                status, reply = self._local_call(method, clean_path, body)
            except Exception as exc:  # noqa: BLE001
                status, reply = 500, {"ok": False, "error": "handler_failed", "message": f"本地处理失败：{type(exc).__name__}"}
        try:
            self._relay("/api/agent/reply", {"room": self._pairing["room"], "code": self._pairing["normalized"], "id": rid, "status": int(status), "body": reply}, timeout=12.0)
            with self._lock:
                self._last_reply_at = self._clock()
                self._handled += 1
                self._recent_requests.append({"at": self._clock(), "method": method, "path": clean_path, "status": int(status)})
                self._recent_requests = self._recent_requests[-20:]
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                self._errors += 1
                self._last_error = f"reply_error:{type(exc).__name__}"

    # ---------------------------------------------------------------- public API
    def pairing_info(self) -> dict[str, Any]:
        """仅限本机页面/本机工具读取：包含配对码与配对链接。"""
        code = self._pairing["code"]
        return {
            "ok": True,
            "serverUrl": self.server_url,
            "pairLink": build_pair_link(self.server_url, self._pairing["normalized"]),
            "code": code,
            "phoneInstructions": "手机扫码/打开配对链接，或在「口袋鲸鲸」App 里粘贴配对码；同一 Wi-Fi 下也可直接访问电脑本机页面。",
            "security": "配对码相当于你家鲸鲸的钥匙，请不要发到公开群里；可在电脑上点“重置配对码”让旧手机失效。",
        }

    def reset_pairing(self) -> dict[str, Any]:
        """生成新的配对码，旧手机会立刻失效；需要重新把新链接发给手机。"""
        code = normalize_pair_code(generate_pair_code())
        with self._lock:
            _write_json_atomic(self.pairing_path, {"code": code, "createdAt": self._clock(), "version": 1})
            try:
                os.chmod(self.pairing_path, 0o600)
            except Exception:
                pass
            self._pairing = {"code": "-".join(code[i:i + 4] for i in range(0, len(code), 4)), "normalized": code, "room": room_for_code(code)}
            self._registered = False
            self._connected = False
        return self.pairing_info()

    def status(self) -> dict[str, Any]:
        with self._lock:
            return {
                "ok": True, "enabled": bool(self.enabled), "running": bool(self._thread is not None and self._thread.is_alive() and not self._stop.is_set()),
                "serverUrl": self.server_url, "connected": bool(self._connected), "registered": bool(self._registered),
                "lastRegisterAt": self._last_register_at, "lastPollAt": self._last_poll_at, "lastReplyAt": self._last_reply_at,
                "lastError": self._last_error, "handledRequests": self._handled, "errors": self._errors,
                "enabledForRemote": bool(self.cfg.get("enabledForRemote", True)),
                "recentRequests": list(self._recent_requests[-10:]),
            "note": "家里电脑只主动连接你自建的 HTTPS 中转，不在路由器开放任何入站端口；远程只能访问白名单里的口袋接口，看不到密码、Cookie、模型密钥或任意文件。",
            }

    def set_enabled(self, enabled: bool) -> dict[str, Any]:
        self.enabled = bool(enabled)
        if not self.enabled:
            self._connected = False
        self._save_prefs()
        self._persist()
        return self.status()

    def _persist(self) -> None:
        try:
            _write_json_atomic(self.state_path, {**self.status(), "updatedAt": self._clock()})
        except Exception:
            pass


def format_pocket_status(st: dict[str, Any], pairing: dict[str, Any] | None = None, *, include_pairing: bool = False) -> str:
    if not isinstance(st, dict):
        return "口袋鲸鲸还没有状态。"
    state = "已连接 HTTPS 中转，手机可远程访问" if st.get("connected") else ("中转未连通（家端离线/网络问题）" if st.get("enabled") else "已关闭")
    lines = [f"【口袋鲸鲸 · 手机远程】{'开启' if st.get('enabled') else '关闭'}；状态：{state}", f"中转地址：{st.get('serverUrl')}", f"已处理手机请求 {st.get('handledRequests', 0)} 次，错误 {st.get('errors', 0)} 次" + (f"；最近错误：{st.get('lastError')}" if st.get("lastError") else "")]
    if include_pairing and isinstance(pairing, dict):
        lines.append(f"手机配对链接：{pairing.get('pairLink')}")
        lines.append(f"配对码：{pairing.get('code')}（只给主人自己的手机，不要发到公开群）")
    lines.append(f"说明：{st.get('note')}")
    return "\n".join(lines)
