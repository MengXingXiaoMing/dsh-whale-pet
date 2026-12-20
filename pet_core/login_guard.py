"""登录小管家（轻量版）：确保 DSH 浏览器登录态持久化 + 登录过期/需要验证时提醒。

边界（和用户确认的轻量版一致）：
- **不保存账号、密码、验证码，也不读取/导出/恢复 Cookie 内容**；不绕过任何验证码、扫码或二次验证。
- 只确保 `dsh-builtin-browser` 的 `cookies.persist` 设置显式开启（默认本来就开着），并检查持久化
  profile / Cookie 数据库（只 stat 元数据）是否存在；具体登录动作始终由用户亲自在 DSH 浏览器完成。
- DSH Host 插件在浏览器工具结果里看到“扫码登录/请登录/登录已过期/人机验证”等提示时，把
  `{type:"login_wall", url, reason}` 写入 `runtime/login_guard/events.jsonl`（只存去参数域名与命中原因，
  不存页面正文/密码/Cookie）；鲸鲸的桥接工具 `whale_login report_login_needed` 也可以上报。
- 本服务按网站记录登录状态与提醒冷却，触发高优先级主动提醒（并入桌宠事件流，冒泡+语音），并允许
  `mark_logged_in` 标记已经手动登录好了；全部状态在 `runtime/login_guard/state.json`。
"""
from __future__ import annotations

import json
import logging
import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

log = logging.getLogger("whale_pet.login_guard")

DEFAULT_LOGIN_GUARD: dict[str, Any] = {
    "enabled": True,
    "proactive": True,
    "ensurePersistCookies": True,
    "pollIntervalSec": 1.2,
    "cooldownSec": 900,
    "maxRecentEvents": 30,
    "watchSites": {
        "jimeng.jianying.com": "即梦AI",
        "www.pixellab.ai": "PixelLab",
        "open.feishu.cn": "飞书开放平台",
    },
}

LOGIN_KEYWORDS = (
    "扫码登录", "手机号登录", "验证码登录", "账号登录", "密码登录", "请先登录", "请登录后",
    "登录已过期", "登录已失效", "登录状态已失效", "重新登录", "登录/注册", "立即登录",
    "Sign in", "Log in",
)
VERIFY_KEYWORDS = ("人机验证", "安全验证", "请完成验证", "CAPTCHA", "Turnstile", "Cloudflare")

_LOGIN_URL_HINT_RE = re.compile(r"(login|signin|sign-in|passport|auth|sso|account)", re.I)


def _atomic_write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}.{threading.get_ident()}")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return None


def sanitize_url(url: Any) -> str:
    """去掉查询参数/片段/用户信息，避免登录跳转里的 token 进入本地日志或提醒。"""
    text = str(url or "").strip()
    if not text:
        return ""
    try:
        p = urlparse(text if "://" in text else "https://" + text)
        host = (p.hostname or "").lower()
        if not host:
            return ""
        scheme = p.scheme if p.scheme in ("http", "https") else "https"
        path = p.path if len(p.path) <= 160 else p.path[:160]
        return f"{scheme}://{host}{path}"
    except Exception:
        return ""


def domain_of(value: Any) -> str:
    raw = str(value or "").strip().lower()
    if not raw:
        return ""
    if "://" in raw:
        try:
            return (urlparse(raw).hostname or "").lower()
        except Exception:
            return ""
    if "/" in raw or "?" in raw or "#" in raw:
        try:
            return (urlparse("https://" + raw).hostname or "").lower()
        except Exception:
            return ""
    return raw.strip(" .")


def login_inbox_path(base_dir: Path | str) -> Path:
    return Path(base_dir).resolve() / "runtime" / "login_guard" / "events.jsonl"


def append_login_event(base_dir: Path | str, event: dict[str, Any]) -> bool:
    """DSH 插件/工具写登录提醒事件到 inbox（单行 JSON）。"""
    try:
        ev = dict(event)
        ev.setdefault("createdAt", time.time())
        path = login_inbox_path(base_dir)
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(ev, ensure_ascii=False) + "\n")
        return True
    except Exception:
        return False


def _fmt_duration(seconds: float | int | None) -> str:
    try:
        s = max(0, int(round(float(seconds or 0))))
    except Exception:
        s = 0
    if s < 60:
        return f"{s} 秒"
    m, sec = divmod(s, 60)
    if m < 60:
        return f"{m} 分钟"
    h, m = divmod(m, 60)
    return f"{h} 小时 {m} 分钟"


class LoginGuard:
    """登录态持久化检查 + 登录/验证提醒（绝不保存密码或 Cookie 值）。"""

    def __init__(self, base_dir: Path | str, config: dict[str, Any] | None = None, *,
                 on_event: Callable[[dict[str, Any]], None] | None = None,
                 dsh_home: Path | str | None = None,
                 appdata_dir: Path | str | None = None):
        self.base_dir = Path(base_dir).resolve()
        self.runtime = self.base_dir / "runtime"
        self.dir = self.runtime / "login_guard"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.state_path = self.dir / "state.json"
        self.journal_path = self.dir / "journal.jsonl"
        self.events_path = self.dir / "events.jsonl"
        if config is None:
            config = _read_json(self.runtime / "config.json") or {}
        lcfg = (config.get("loginGuard") if isinstance(config, dict) else None) or {}
        self.cfg = dict(DEFAULT_LOGIN_GUARD)
        if isinstance(lcfg, dict):
            self.cfg.update({k: v for k, v in lcfg.items() if k != "watchSites"})
            if isinstance(lcfg.get("watchSites"), dict):
                merged = dict(DEFAULT_LOGIN_GUARD["watchSites"])
                merged.update({str(k).lower(): str(v) for k, v in lcfg["watchSites"].items()})
                self.cfg["watchSites"] = merged
        self.enabled = bool(self.cfg.get("enabled", True))
        self.proactive = bool(self.cfg.get("proactive", True))
        self.ensure_persist_cookies = bool(self.cfg.get("ensurePersistCookies", True))
        self.poll_interval = max(0.4, min(30.0, float(self.cfg.get("pollIntervalSec", 1.2) or 1.2)))
        self.cooldown = max(30.0, float(self.cfg.get("cooldownSec", 900) or 900))
        self.max_recent = max(5, min(200, int(self.cfg.get("maxRecentEvents", 30) or 30)))
        self.on_event = on_event
        # DSH 路径：默认读取真实用户目录，可在测试中覆盖
        self.dsh_home = Path(dsh_home) if dsh_home else Path(os.environ.get("DSH_HOME") or (Path.home() / ".dsh"))
        self.appdata_dir = Path(appdata_dir) if appdata_dir else Path(os.environ.get("APPDATA") or (Path.home() / "AppData" / "Roaming"))
        self.host_dir = self.dsh_home / "dsh-builtin-browser-host"
        self.settings_path = self.host_dir / "settings.json"
        self.history_path = self.host_dir / "history.jsonl"
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._events_offset = 0
        self._leftover = b""
        self._last_refresh = 0.0
        self._pending_callbacks: list[dict[str, Any]] = []
        self._sites: dict[str, dict[str, Any]] = {}
        self._events: list[dict[str, Any]] = []
        self._event_seq = 0
        self._stats = {"loginWalls": 0, "notifications": 0, "loggedInMarks": 0, "events": 0}
        self._browser_meta: dict[str, Any] = {}
        self._settings_fix: dict[str, Any] = {"attempted": False, "changed": False, "error": ""}
        self._load_existing()
        self._init_default_sites()

    # ------------------------------------------------------------- persistence
    def _default_sites(self) -> dict[str, str]:
        out: dict[str, str] = {}
        ws = self.cfg.get("watchSites")
        if isinstance(ws, dict):
            for dom, label in ws.items():
                d = domain_of(dom)
                if d and d != "127.0.0.1" and d != "localhost":
                    out[d] = str(label or d)[:40]
        return out

    def _init_default_sites(self) -> None:
        for dom, label in self._default_sites().items():
            if dom not in self._sites:
                self._sites[dom] = {
                    "id": dom, "domain": dom, "label": label, "state": "unknown",
                    "lastVisitAt": None, "lastVisitTitle": "", "lastLoggedInAt": None,
                    "needsLoginAt": None, "lastNotifiedAt": None, "lastReason": "", "lastUrl": "",
                }

    def _load_existing(self) -> None:
        try:
            data = _read_json(self.state_path)
            if isinstance(data, dict):
                self._events = [e for e in (data.get("events") or []) if isinstance(e, dict)][-self.max_recent:]
                self._event_seq = int(data.get("eventSeq") or len(self._events) or 0)
                st = data.get("stats") if isinstance(data.get("stats"), dict) else {}
                for k in list(self._stats):
                    try:
                        self._stats[k] = int(st.get(k, self._stats[k]) or 0)
                    except Exception:
                        pass
                for site in data.get("sites") or []:
                    if isinstance(site, dict) and site.get("domain"):
                        d = domain_of(site.get("domain"))
                        if d:
                            self._sites[d] = dict(site)
                self._settings_fix = dict(data.get("settingsFix") or self._settings_fix)
        except Exception:
            log.debug("load login guard state failed", exc_info=True)

    def _append_journal(self, entry: dict[str, Any]) -> None:
        try:
            with self.journal_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(entry, ensure_ascii=False) + "\n")
            try:
                lines = self.journal_path.read_text(encoding="utf-8", errors="replace").splitlines()
                if len(lines) > 400:
                    self.journal_path.write_text("\n".join(lines[-300:]) + "\n", encoding="utf-8")
            except Exception:
                pass
        except Exception:
            log.debug("append login guard journal failed", exc_info=True)

    # ------------------------------------------------------ DSH browser profile
    def _ensure_cookies_persist(self) -> dict[str, Any]:
        """把 DSH 浏览器 cookies.persist 显式设为 true（保留用户其它设置）；只改设置，不碰 Cookie。"""
        info: dict[str, Any] = {"attempted": False, "changed": False, "error": "", "path": str(self.settings_path)}
        if not self.ensure_persist_cookies:
            info["skipped"] = True
            return info
        info["attempted"] = True
        try:
            data: dict[str, Any] = {}
            if self.settings_path.exists():
                try:
                    raw = json.loads(self.settings_path.read_text(encoding="utf-8-sig"))
                except Exception as exc:  # noqa: BLE001
                    info["error"] = f"settings.json 无法解析，未自动改写：{exc}"
                    return info
                if not isinstance(raw, dict):
                    info["error"] = "settings.json 内容不是对象，未自动改写"
                    return info
                data = raw
                cookies = data.get("cookies")
                if isinstance(cookies, dict) and cookies.get("persist") is True:
                    info["changed"] = False
                    return info
            cookies = data.get("cookies") if isinstance(data.get("cookies"), dict) else {}
            cookies["persist"] = True
            data["cookies"] = cookies
            self.host_dir.mkdir(parents=True, exist_ok=True)
            if self.settings_path.exists():
                try:
                    bak = self.host_dir / "settings.json.before-login-guard"
                    if not bak.exists():
                        bak.write_bytes(self.settings_path.read_bytes())
                except Exception:
                    pass
            _atomic_write_json(self.settings_path, data)
            info["changed"] = True
            log.info("login guard enabled persistent DSH browser cookies at %s", self.settings_path)
            return info
        except Exception as exc:  # noqa: BLE001
            info["error"] = str(exc)
            return info

    def _resolved_browser_settings(self) -> dict[str, Any]:
        """按 dsh-builtin-browser 的默认值解析设置（只读查看）。"""
        defaults = {
            "cookies": {"persist": True},
            "credentials": {"allowRead": True},
            "browser": {"channel": "bundled"},
            "history": {"enabled": True},
        }
        raw = _read_json(self.settings_path)
        out: dict[str, Any] = {}
        src = raw if isinstance(raw, dict) else {}
        out["cookiesPersist"] = bool(((src.get("cookies") or {}).get("persist")) if isinstance(src.get("cookies"), dict) and isinstance((src.get("cookies") or {}).get("persist"), bool) else True)
        out["explicitCookiesPersist"] = isinstance(src.get("cookies"), dict) and "persist" in (src.get("cookies") or {})
        out["allowCredentialRead"] = bool(((src.get("credentials") or {}).get("allowRead")) if isinstance(src.get("credentials"), dict) and isinstance((src.get("credentials") or {}).get("allowRead"), bool) else True)
        channel = (src.get("browser") or {}).get("channel") if isinstance(src.get("browser"), dict) else None
        out["browserChannel"] = channel if channel in ("bundled", "auto", "chrome", "edge") else "bundled"
        return out

    def _refresh_browser_meta_locked(self, force: bool = False) -> None:
        now = time.time()
        if not force and self._browser_meta and now - self._last_refresh < 5.0:
            return
        self._last_refresh = now
        meta: dict[str, Any] = {
            "dshHome": str(self.dsh_home),
            "hostDir": str(self.host_dir),
            "settingsPath": str(self.settings_path),
            "settingsExists": self.settings_path.exists(),
            "historyPath": str(self.history_path),
            "historyExists": self.history_path.exists(),
        }
        meta.update(self._resolved_browser_settings())
        profiles: list[dict[str, Any]] = []
        candidates = [
            ("bundled", self.appdata_dir / "dsh-builtin-browser-host"),
            ("chrome", self.host_dir / "chrome-profile"),
            ("edge", self.host_dir / "edge-profile"),
        ]
        for name, root in candidates:
            try:
                if not root.exists():
                    continue
                cookie_db = None
                for rel in ("Network/Cookies", "Cookies"):
                    cand = root / rel
                    if cand.exists():
                        cookie_db = cand
                        break
                info: dict[str, Any] = {"name": name, "path": str(root), "exists": True, "cookieDbExists": bool(cookie_db)}
                if cookie_db is not None:
                    try:
                        st = cookie_db.stat()
                        info["cookieDbBytes"] = st.st_size
                        info["cookieDbLastWriteAt"] = st.st_mtime
                    except Exception:
                        pass
                profiles.append(info)
            except Exception:
                continue
        meta["profiles"] = profiles
        meta["cookieDbFound"] = any(p.get("cookieDbExists") for p in profiles)
        try:
            if self.history_path.exists():
                meta["historyLastWriteAt"] = self.history_path.stat().st_mtime
                self._update_site_visits_locked(meta)
        except Exception:
            pass
        meta["persistModeOk"] = bool(meta.get("cookiesPersist"))
        meta["note"] = (
            "DSH 浏览器使用独立持久化 profile：在 DSH 浏览器里手动登录一次后，cookies.persist=true 会在重启后保留登录态（即梦等部分网站仍可能因自身会话过期而要求重新扫码）。"
        )
        self._browser_meta = meta

    def _update_site_visits_locked(self, meta: dict[str, Any]) -> None:
        try:
            lines = self.history_path.read_text(encoding="utf-8", errors="replace").splitlines()[-500:]
        except Exception:
            return
        latest: dict[str, dict[str, Any]] = {}
        for line in lines:
            try:
                item = json.loads(line)
            except Exception:
                continue
            if not isinstance(item, dict):
                continue
            host = domain_of(item.get("url"))
            if not host:
                continue
            at = item.get("at")
            try:
                at_s = float(at) / 1000.0 if at and float(at) > 1e12 else float(at or 0)
            except Exception:
                at_s = 0.0
            latest[host] = {"at": at_s, "title": str(item.get("title") or "")[:80]}
        for site in self._sites.values():
            dom = site["domain"]
            hit = None
            for host, info in latest.items():
                if host == dom or host.endswith("." + dom) or dom.endswith("." + host):
                    if hit is None or info["at"] > hit["at"]:
                        hit = info
            if hit:
                site["lastVisitAt"] = hit["at"]
                site["lastVisitTitle"] = hit["title"]

    # ---------------------------------------------------------------- lifecycle
    def start(self) -> bool:
        with self._lock:
            if self._thread is not None and self._thread.is_alive() and not self._stop.is_set():
                return True
            if bool(self.cfg.get("ensurePersistCookies", True)):
                fix = self._ensure_cookies_persist()
                fix["attemptedAt"] = time.time()
                self._settings_fix = fix
            self._refresh_browser_meta_locked(force=True)
            try:
                self._events_offset = self.events_path.stat().st_size if self.events_path.exists() else 0
            except Exception:
                self._events_offset = 0
            self._leftover = b""
            self._stop = threading.Event()
            self._thread = threading.Thread(target=self._loop, name="whale-login-guard", daemon=True)
            self._thread.start()
        self._persist()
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
        if stop.wait(0.8):
            return
        while not stop.is_set():
            try:
                self.poll_once()
            except Exception:
                log.debug("login guard poll failed", exc_info=True)
            stop.wait(self.poll_interval)

    # ---------------------------------------------------------------- processing
    def _find_or_create_site_locked(self, domain: str, label: str = "") -> dict[str, Any] | None:
        dom = domain_of(domain)
        if not dom:
            return None
        if dom in self._sites:
            site = self._sites[dom]
            if label and not site.get("label"):
                site["label"] = label[:40]
            return site
        # 匹配子域/父域已知站点
        for known, site in self._sites.items():
            if dom == known or dom.endswith("." + known) or known.endswith("." + dom):
                return site
        site = {
            "id": dom, "domain": dom, "label": (label or dom)[:40], "state": "unknown",
            "lastVisitAt": None, "lastVisitTitle": "", "lastLoggedInAt": None,
            "needsLoginAt": None, "lastNotifiedAt": None, "lastReason": "", "lastUrl": "",
            "autoLearned": True,
        }
        self._sites[dom] = site
        return site

    def _site_from_event_locked(self, ev: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
        url = sanitize_url(ev.get("url") or ev.get("siteUrl") or "")
        raw_site = str(ev.get("site") or ev.get("domain") or "").strip()
        label = str(ev.get("label") or "").strip()[:40]
        defaults = self._default_sites()
        # site 可能是域名，也可能是中文别名（如“即梦AI”）；先按默认表/已有站点匹配别名
        matched_by_alias = ""
        if raw_site:
            for d, lbl in defaults.items():
                if raw_site == lbl or raw_site.lower() == d:
                    matched_by_alias = d
                    label = label or lbl
                    break
            if not matched_by_alias:
                for d, site in self._sites.items():
                    if raw_site == str(site.get("label") or "") or raw_site.lower() == d:
                        matched_by_alias = d
                        label = label or str(site.get("label") or d)
                        break
        dom = domain_of(url) if url else (matched_by_alias or domain_of(raw_site))
        if not dom:
            return None, url
        # 如果 event 的 site 是中文别名，也当作 label
        if raw_site and raw_site != dom and raw_site.lower() != dom and not label:
            label = raw_site[:40]
        site = self._find_or_create_site_locked(dom, label)
        return site, url

    def _emit_locked(self, event: dict[str, Any]) -> dict[str, Any]:
        now = time.time()
        ev = dict(event)
        self._event_seq += 1
        ev.setdefault("id", f"login-{int(now * 1000)}-{self._event_seq}")
        ev.setdefault("createdAt", now)
        ev.setdefault("cameraId", "login_guard")
        ev.setdefault("cameraLabel", "登录小管家")
        ev.setdefault("priority", "high")
        self._events.append(ev)
        self._events = self._events[-self.max_recent:]
        self._stats["events"] = int(self._stats.get("events", 0)) + 1
        self._append_journal(ev)
        return ev

    def _process_event_locked(self, ev: dict[str, Any]) -> dict[str, Any] | None:
        """处理一条事件；返回需要通知桌宠的高优先级事件（否则 None）。"""
        if not isinstance(ev, dict):
            return None
        typ = str(ev.get("type") or "").strip().lower()
        now = time.time()
        try:
            created = float(ev.get("createdAt") or now)
        except Exception:
            created = now
        if typ in ("login_wall", "login_required", "verification_required", "need_login"):
            site, url = self._site_from_event_locked(ev)
            if site is None:
                return None
            reason = str(ev.get("reason") or "").strip()[:80]
            if not reason:
                reason = "检测到登录提示"
            verify = any(k.lower() in reason.lower() for k in VERIFY_KEYWORDS) or typ == "verification_required"
            site["state"] = "needs_login"
            site["needsLoginAt"] = created
            site["lastReason"] = reason
            site["lastUrl"] = url
            self._stats["loginWalls"] = int(self._stats.get("loginWalls", 0)) + 1
            self._append_journal({
                "type": "login_wall", "site": site["domain"], "label": site["label"], "url": url,
                "reason": reason, "createdAt": created, "source": str(ev.get("source") or "unknown")[:40],
            })
            if not self.enabled or not self.proactive:
                return None
            last = site.get("lastNotifiedAt")
            if last and now - float(last) < self.cooldown:
                return None
            site["lastNotifiedAt"] = now
            self._stats["notifications"] = int(self._stats.get("notifications", 0)) + 1
            label = site["label"]
            if verify:
                remark = f"{label}好像要你亲自验证一下～你有空在 DSH 浏览器里处理一下，弄好了告诉我一声哦。"
            else:
                remark = f"{label}的登录好像过期啦～你有空在 DSH 浏览器里重新登录一下，登录好了告诉我一声哦。"
            return self._emit_locked({
                "type": "login_required", "priority": "high", "source": "login_guard",
                "site": site["domain"], "siteLabel": label, "reason": reason,
                "remark": remark,
                "text": f"{label}（{site['domain']}）出现登录/验证提示：{reason}；链接：{url or '（未提供）'}。没有保存或填写任何密码，需要主人亲自在 DSH 浏览器里完成。",
            })
        if typ in ("logged_in", "login_ok", "login_success"):
            site, url = self._site_from_event_locked(ev)
            if site is None:
                return None
            site["state"] = "ready"
            site["lastLoggedInAt"] = now
            site["needsLoginAt"] = None
            site["lastNotifiedAt"] = None
            site["lastReason"] = ""
            if url:
                site["lastUrl"] = url
            self._stats["loggedInMarks"] = int(self._stats.get("loggedInMarks", 0)) + 1
            self._append_journal({"type": "logged_in", "site": site["domain"], "label": site["label"], "at": now})
            return None
        if typ in ("visit", "site_visit"):
            site, url = self._site_from_event_locked(ev)
            if site is not None:
                site["lastVisitAt"] = created
                if url:
                    site["lastUrl"] = url
            return None
        return None

    def _persist(self) -> None:
        with self._lock:
            self._refresh_browser_meta_locked()
            state = {
                "ok": True,
                "enabled": bool(self.enabled),
                "proactive": bool(self.proactive),
                "updatedAt": time.time(),
                "browser": dict(self._browser_meta),
                "settingsFix": dict(self._settings_fix),
                "sites": list(self._sites.values()),
                "events": self._events[-self.max_recent:],
                "eventSeq": self._event_seq,
                "stats": dict(self._stats),
                "scope": "只记录需要主人手动登录/验证的提醒和持久化设置检查；绝不保存账号密码、验证码或 Cookie 内容。",
            }
        try:
            _atomic_write_json(self.state_path, state)
        except Exception:
            log.debug("persist login guard state failed", exc_info=True)

    def poll_once(self) -> int:
        """消费 events.jsonl 新增事件并刷新浏览器元数据，返回产生的高优先级提醒数。"""
        emitted: list[dict[str, Any]] = []
        with self._lock:
            self._refresh_browser_meta_locked()
            if self.enabled and self.events_path.exists():
                try:
                    size = self.events_path.stat().st_size
                    if size < self._events_offset:
                        self._events_offset = 0
                        self._leftover = b""
                    if size > self._events_offset:
                        with self.events_path.open("rb") as fh:
                            fh.seek(self._events_offset)
                            chunk = fh.read()
                        self._events_offset += len(chunk)
                        data = self._leftover + chunk
                        parts = data.split(b"\n")
                        if data.endswith(b"\n"):
                            self._leftover = b""
                            lines = parts[:-1]
                        else:
                            self._leftover = parts[-1]
                            lines = parts[:-1]
                        for raw in lines:
                            if not raw.strip():
                                continue
                            try:
                                ev = json.loads(raw.decode("utf-8", "replace"))
                            except Exception:
                                continue
                            ev = dict(ev) if isinstance(ev, dict) else {}
                            ev.setdefault("source", "dsh_plugin")
                            out = self._process_event_locked(ev)
                            if out is not None:
                                emitted.append(out)
                except Exception:
                    log.debug("login guard read events failed", exc_info=True)
            self._pending_callbacks.extend(emitted)
            callbacks = list(self._pending_callbacks)
            self._pending_callbacks.clear()
        for ev in callbacks:
            if callable(self.on_event):
                try:
                    self.on_event(ev)
                except Exception:
                    log.debug("login guard on_event failed", exc_info=True)
        if emitted:
            self._persist()
        return len(emitted)

    # ---------------------------------------------------------------- public API
    def status(self) -> dict[str, Any]:
        with self._lock:
            self._refresh_browser_meta_locked()
            return {
                "ok": True,
                "enabled": bool(self.enabled),
                "proactive": bool(self.proactive),
                "running": bool(self._thread is not None and self._thread.is_alive() and not self._stop.is_set()),
                "updatedAt": time.time(),
                "browser": dict(self._browser_meta),
                "settingsFix": dict(self._settings_fix),
                "sites": list(self._sites.values()),
                "events": self._events[-self.max_recent:],
                "stats": dict(self._stats),
                "scope": "轻量登录小管家：确保 DSH 浏览器登录态持久化并提醒需要重新登录/验证的网站；不保存密码、验证码或 Cookie 内容，也不自动填写或提交登录表单。",
            }

    def _sync_event(self, ev: dict[str, Any]) -> dict[str, Any] | None:
        with self._lock:
            out = self._process_event_locked(ev)
            self._pending_callbacks.clear()
        if out is not None and callable(self.on_event):
            try:
                self.on_event(out)
            except Exception:
                log.debug("login guard on_event failed", exc_info=True)
        self._persist()
        return out

    def report_login_needed(self, *, url: str = "", site: str = "", label: str = "", reason: str = "检测到登录提示") -> dict[str, Any]:
        ev = self._sync_event({"type": "login_wall", "url": sanitize_url(url), "site": site, "label": label, "reason": reason, "source": "tool"})
        return {"ok": True, "notified": bool(ev), "event": ev, "status": self.status()}

    def mark_logged_in(self, *, site: str = "", url: str = "", label: str = "") -> dict[str, Any]:
        self._sync_event({"type": "logged_in", "site": site, "url": url, "label": label, "source": "tool"})
        return {"ok": True, "status": self.status()}

    def watch_site(self, *, site: str = "", label: str = "", url: str = "") -> dict[str, Any]:
        dom = domain_of(site) or domain_of(url)
        if not dom:
            return {"ok": False, "error": "需要 site 域名或 url"}
        with self._lock:
            s = self._find_or_create_site_locked(dom, label or dom)
            if s is not None and label:
                s["label"] = label[:40]
            self._refresh_browser_meta_locked(force=True)
        self._persist()
        return {"ok": True, "site": s, "status": self.status()}

    def set_enabled(self, enabled: bool) -> dict[str, Any]:
        self.enabled = bool(enabled)
        self.cfg["enabled"] = self.enabled
        self._persist()
        return self.status()

    def set_proactive(self, enabled: bool) -> dict[str, Any]:
        self.proactive = bool(enabled)
        self.cfg["proactive"] = self.proactive
        self._persist()
        return self.status()


def format_login_text(st: dict[str, Any]) -> str:
    """把登录小管家状态格式化为中文（供 whale_login 工具/日志）。"""
    if not isinstance(st, dict):
        return "登录小管家还没有状态。"
    b = st.get("browser") if isinstance(st.get("browser"), dict) else {}
    lines: list[str] = []
    lines.append(f"【鲸鲸的登录小管家】{'开启' if st.get('enabled') else '关闭'}；主动提醒：{'开启' if st.get('proactive', True) else '关闭'}；后台：{'运行中' if st.get('running') else '未运行'}")
    lines.append(
        f"DSH 浏览器登录态持久化：{'已开启' if b.get('cookiesPersist') else '未开启'}"
        + ("（cookies.persist=true）" if b.get("cookiesPersist") else "")
        + f"；浏览器通道：{b.get('browserChannel') or 'bundled'}"
    )
    fix = st.get("settingsFix") if isinstance(st.get("settingsFix"), dict) else {}
    if fix.get("changed"):
        lines.append(f"已把 DSH 浏览器的 cookies.persist 显式设为 true（{b.get('settingsPath')}），其它设置保持不变。")
    if fix.get("error"):
        lines.append(f"设置检查提示：{fix.get('error')}")
    profs = b.get("profiles") if isinstance(b.get("profiles"), list) else []
    if profs:
        for p in profs:
            if not isinstance(p, dict):
                continue
            cookie_txt = "Cookie 数据库已存在" if p.get("cookieDbExists") else "尚未生成 Cookie 数据库（登录一次后生成）"
            lines.append(f"- 持久化 profile「{p.get('name')}」：{p.get('path')}；{cookie_txt}")
    else:
        lines.append("- 还没有找到已生成的持久化浏览器 profile（第一次在 DSH 浏览器登录后会出现；设置已确保开启持久化）。")
    if b.get("historyExists"):
        lines.append("- 已找到 DSH 浏览器历史，可用于判断你常登录的站点；不会读取 Cookie 值。")
    lines.append("（说明：DSH 自带浏览器本来就使用独立持久化 profile，重启后登录态会保留；即梦等网站若自身会话过期仍需你手动扫码。这里只提醒，不保存密码/Cookie，也不绕过验证码。）")
    sites = st.get("sites") if isinstance(st.get("sites"), list) else []
    if sites:
        lines.append("关注的网站：")
        state_txt = {"ready": "已登录/正常", "needs_login": "需要重新登录/验证", "unknown": "还没标记登录状态"}
        now = time.time()
        for s in sites:
            if not isinstance(s, dict):
                continue
            bits = [f"{s.get('label') or s.get('domain')}（{s.get('domain')}）", state_txt.get(str(s.get("state")), str(s.get("state")))]
            if s.get("lastLoggedInAt"):
                bits.append(f"上次标记已登录：{_fmt_duration(now - float(s['lastLoggedInAt']))}前")
            if s.get("lastVisitAt"):
                bits.append(f"上次访问：{_fmt_duration(now - float(s['lastVisitAt']))}前")
            if s.get("state") == "needs_login" and s.get("lastReason"):
                bits.append(f"原因：{s.get('lastReason')}")
            lines.append("- " + "；".join(bits))
    else:
        lines.append("还没有关注任何网站，可用 watch_site 添加。")
    events = st.get("events") if isinstance(st.get("events"), list) else []
    if events:
        lines.append("最近提醒：")
        now = time.time()
        for ev in events[-5:]:
            if not isinstance(ev, dict):
                continue
            age = _fmt_duration(max(0, now - float(ev.get("createdAt") or now)))
            lines.append(f"- {age}前 {ev.get('text') or ev.get('remark') or ev.get('type')}")
    lines.append("（用法：遇到登录/验证码页面先停下来请主人亲自处理，可用 report_login_needed 登记并提醒主人；主人登录好后用 mark_logged_in 标记。绝不自动填写或提交登录表单。）")
    return "\n".join(lines)
