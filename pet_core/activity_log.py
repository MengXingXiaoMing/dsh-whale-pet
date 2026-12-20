"""鲸鲸的统一「动静账本」——她说过的话、冒过的泡、做过的事、以及为什么做/没做。

为什么需要它
------------
以前桌宠主动说话（感官/同桌鲸鲸/值班员提醒）只弹气泡 + 朗读，没有写进对话历史；
`pet.log` 又只有语音分块，出了问题很难查。这里用标准库 sqlite3 建一个跨进程
（桌宠进程 + 本地聊天服务）安全的活动日志，同时落一份人眼可读的每日文本日志：

    runtime/activity/activity.db      结构化事件（可筛选、分页）
    runtime/activity/whale-YYYY-MM-DD.log   人类可读时间线

隐私：只写本机 `runtime/activity/`；不写任何密钥（record 会过滤敏感键名）；
不保存屏幕截图/原始画面/图片 data URL（调用方只传摘要）。
所有写入失败都吞掉异常（返回 None），绝不影响桌宠主流程。
"""
from __future__ import annotations

import json
import os
import re
import sqlite3
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any

RETENTION_DAYS = 45
MAX_ROWS = 12000
MAX_TEXT_LINES = 2000

# 类别和来源的中文名（给 UI / 文本日志用；前端也有一份兜底映射）
CATEGORY_LABELS: dict[str, str] = {
    "chat": "聊天",
    "proactive": "主动说话",
    "bubble": "桌宠气泡",
    "voice": "语音朗读",
    "event": "提醒事件",
    "sense": "感官观察",
    "watch": "值班员",
    "companion": "陪伴模式",
    "play": "鲸鲸玩伴",
    "modes": "鲸鲸模式",
    "room": "鲸鲸小屋",
    "diary": "日记",
    "growth": "成长",
    "creator": "创作工坊",
    "minutes": "陪看小记",
    "pocket": "口袋鲸鲸",
    "settings": "开关设置",
    "system": "系统",
}

SOURCE_LABELS: dict[str, str] = {
    "watchman": "值班员",
    "login_guard": "登录小管家",
    "login": "登录小管家",
    "hearing": "耳朵",
    "eyes": "眼睛/感官",
    "senses": "感官",
    "screen": "同桌鲸鲸（屏幕）",
    "modes": "鲸鲸模式",
    "play": "鲸鲸玩伴",
    "minutes": "陪看/会议小记",
    "away": "看家小报告",
    "chat": "桌面聊天",
    "pocket": "口袋鲸鲸",
    "hub": "小书桌",
    "autonomous": "自己玩",
    "voice": "语音",
    "manual": "你点的朗读/试听",
    "proactive": "她自己",
    "system": "系统",
}

STATUS_LABELS: dict[str, str] = {
    "spoken": "已说出口",
    "shown": "已显示",
    "ok": "完成",
    "error": "出错",
    "failed": "失败",
    "skipped": "未播报",
    "queued": "排队中",
    "pending": "刚产生",
    "requested": "开始朗读",
    "running": "进行中",
    "delivered": "已送达",
}

PROACTIVE_REASON_LABELS: dict[str, str] = {
    "quiet_mode": "当前是安静模式，普通感官/屏幕提醒先不打扰",
    "proactive_disabled": "感官主动提醒已关闭",
    "proactive_off": "主动交互开关已关闭，她不会主动说话或冒泡",
    "quiet_hours": "现在是夜间自动安静时段，她不会主动说话或冒泡",
    "watchman_proactive_off": "值班员主动播报已关闭",
    "login_proactive_off": "登录提醒主动播报已关闭",
    "screen_proactive_off": "同桌鲸鲸主动搭话已关闭",
    "expired": "事件已经过期，不再补报",
    "cooldown": "还在冷却时间内，避免连续念叨",
    "busy": "你正在和她聊天，先排队/稍后再说",
    "voice_speaking": "她正在朗读，先不打断",
    "voice_session": "正在语音对话中，先不插话",
    "hidden": "桌宠窗口此刻不可见，先不冒泡",
    "empty_remark": "这条提醒没有可说的话",
    "delivered": "已播报并记入消息记录",
    "queued_for_retry": "本地聊天服务暂时没响应，等它回来补记",
}

_SECRET_KEY_RE = re.compile(r"(?i)(pass(word|wd)?|secret|token|cookie|authorization|credential|api[_-]?key|apikey|key)$")
_SAFE_META_SCALARS = (str, int, float, bool, type(None))
_ALLOWED_VISIBILITY = {"message", "user", "ambient", "activity", "system"}
_ALLOWED_STATUS = set(STATUS_LABELS.keys()) | {"delivered", "ignored", "info", "warn"}


def source_label(source: str) -> str:
    s = str(source or "").strip()
    if s in SOURCE_LABELS:
        return SOURCE_LABELS[s]
    if s.startswith("autonomous"):
        return "自己玩"
    if s.startswith("proactive:"):
        return SOURCE_LABELS.get(s.split(":", 1)[1], s)
    return s or "鲸鲸"


def category_label(category: str) -> str:
    return CATEGORY_LABELS.get(str(category or ""), str(category or "活动"))


def _clean_text(value: Any, limit: int) -> str:
    s = str(value if value is not None else "")
    s = re.sub(r"data:image/[a-zA-Z0-9.+-]+;base64,[A-Za-z0-9+/=\s]+", "[图片已省略]", s)
    s = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f]", " ", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s[:limit]


def _sanitize_meta(value: Any, depth: int = 0) -> Any:
    """只保留可读的小字段；删除密钥字段、深层对象与图片 data URL。"""
    if depth > 3:
        return None
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for k, v in list(value.items())[:30]:
            key = str(k)[:60]
            if _SECRET_KEY_RE.search(key):
                continue
            if isinstance(v, (dict, list)):
                cleaned = _sanitize_meta(v, depth + 1)
                if cleaned not in (None, {}, []):
                    out[key] = cleaned
            elif isinstance(v, _SAFE_META_SCALARS):
                out[key] = _clean_text(v, 500) if isinstance(v, str) else v
        return out
    if isinstance(value, (list, tuple)):
        out_list = []
        for item in list(value)[:20]:
            if isinstance(item, _SAFE_META_SCALARS):
                out_list.append(_clean_text(item, 300) if isinstance(item, str) else item)
            elif isinstance(item, dict):
                cleaned = _sanitize_meta(item, depth + 1)
                if cleaned:
                    out_list.append(cleaned)
        return out_list
    if isinstance(value, _SAFE_META_SCALARS):
        return value
    return None


def _format_local(ts: float) -> tuple[str, str]:
    dt = datetime.fromtimestamp(ts).astimezone()
    return dt.strftime("%Y-%m-%d %H:%M:%S"), dt.strftime("%Y-%m-%d")


class ActivityLog:
    """线程/多进程安全的追加式活动日志（SQLite WAL + 纯文本每日文件）。"""

    def __init__(self, base_dir: Path | str, *, retention_days: int = RETENTION_DAYS, max_rows: int = MAX_ROWS):
        self.base_dir = Path(base_dir).resolve()
        self.dir = self.base_dir / "runtime" / "activity"
        self.db_path = self.dir / "activity.db"
        self.retention_days = int(retention_days)
        self.max_rows = int(max_rows)
        self._init_lock = threading.Lock()
        self._initialized = False
        self._write_count = 0
        self._init_db()

    # ------------------------------------------------------------------ storage
    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path), timeout=8.0, isolation_level=None)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA busy_timeout=8000")
        except Exception:
            pass
        return conn

    def _init_db(self) -> None:
        if self._initialized:
            return
        with self._init_lock:
            if self._initialized:
                return
            self.dir.mkdir(parents=True, exist_ok=True)
            conn = self._connect()
            try:
                try:
                    conn.execute("PRAGMA journal_mode=WAL")
                    conn.execute("PRAGMA synchronous=NORMAL")
                except Exception:
                    pass
                conn.execute(
                    """
                    CREATE TABLE IF NOT EXISTS events (
                        id INTEGER PRIMARY KEY AUTOINCREMENT,
                        ts REAL NOT NULL,
                        iso TEXT NOT NULL,
                        day TEXT NOT NULL,
                        category TEXT NOT NULL,
                        action TEXT NOT NULL,
                        title TEXT NOT NULL,
                        detail TEXT NOT NULL DEFAULT '',
                        status TEXT NOT NULL DEFAULT 'ok',
                        visibility TEXT NOT NULL DEFAULT 'user',
                        source TEXT NOT NULL DEFAULT '',
                        related_id TEXT NOT NULL DEFAULT '',
                        meta TEXT NOT NULL DEFAULT '{}'
                    )
                    """
                )
                conn.execute("CREATE INDEX IF NOT EXISTS idx_events_ts ON events(ts)")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_events_category ON events(category, ts)")
                conn.execute("CREATE INDEX IF NOT EXISTS idx_events_related ON events(related_id)")
            finally:
                conn.close()
            self._initialized = True

    def _append_text(self, iso: str, day: str, category: str, action: str, title: str, detail: str, status: str, source: str, event_id: int | None = None) -> None:
        try:
            self.dir.mkdir(parents=True, exist_ok=True)
            path = self.dir / f"whale-{day}.log"
            src = f" source={source_label(source)}" if source else ""
            eid = f" #{event_id}" if event_id else ""
            line = f"{iso} [{category}/{action}]{eid} {title}{src} status={status} | {detail}\n"
            # 单次 O_APPEND 写入，避免多进程写一半交错
            data = line.encode("utf-8", "replace")
            fd = os.open(str(path), os.O_CREAT | os.O_APPEND | os.O_WRONLY, 0o600)
            try:
                os.write(fd, data)
            finally:
                os.close(fd)
        except Exception:
            pass

    # ------------------------------------------------------------------ public API
    def record(
        self,
        category: str,
        action: str,
        title: str,
        detail: str = "",
        *,
        status: str = "ok",
        visibility: str = "user",
        source: str = "",
        related_id: str = "",
        meta: dict[str, Any] | None = None,
        ts: float | None = None,
    ) -> dict[str, Any] | None:
        """追加一条活动记录；永不抛异常（失败返回 None 并写 debug 日志）。"""
        try:
            self._init_db()
            now = float(ts if ts is not None else time.time())
            iso, day = _format_local(now)
            cat = _clean_text(category, 40).lower() or "system"
            act = _clean_text(action, 40).lower() or "event"
            title_c = _clean_text(title, 160) or category_label(cat)
            detail_c = _clean_text(detail, 4000)
            status_c = _clean_text(status, 32).lower() or "ok"
            if status_c not in _ALLOWED_STATUS:
                status_c = "ok"
            visibility_c = _clean_text(visibility, 24).lower() or "user"
            if visibility_c not in _ALLOWED_VISIBILITY:
                visibility_c = "user"
            source_c = _clean_text(source, 100)
            rel_c = _clean_text(related_id, 140)
            meta_json = "{}"
            if isinstance(meta, dict) and meta:
                cleaned = _sanitize_meta(meta)
                try:
                    meta_json = json.dumps(cleaned, ensure_ascii=False, separators=(",", ":"))[:6000]
                except Exception:
                    meta_json = "{}"
            conn = self._connect()
            try:
                cur = conn.execute(
                    "INSERT INTO events(ts, iso, day, category, action, title, detail, status, visibility, source, related_id, meta) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                    (now, iso, day, cat, act, title_c, detail_c, status_c, visibility_c, source_c, rel_c, meta_json),
                )
                eid = int(cur.lastrowid)
            finally:
                conn.close()
            self._append_text(iso, day, cat, act, title_c, detail_c, status_c, source, eid)
            self._write_count += 1
            if self._write_count == 1 or self._write_count % 150 == 0:
                self._prune()
            return {
                "id": eid, "ts": now, "iso": iso, "category": cat, "action": act, "title": title_c,
                "detail": detail_c, "status": status_c, "visibility": visibility_c, "source": source_c,
                "sourceLabel": source_label(source_c), "relatedId": rel_c, "meta": json.loads(meta_json or "{}"),
            }
        except Exception:
            return None

    def _row_to_event(self, row: sqlite3.Row) -> dict[str, Any]:
        try:
            meta = json.loads(row["meta"] or "{}")
            if not isinstance(meta, dict):
                meta = {}
        except Exception:
            meta = {}
        return {
            "id": row["id"], "ts": row["ts"], "iso": row["iso"], "day": row["day"],
            "category": row["category"], "categoryLabel": category_label(row["category"]),
            "action": row["action"], "title": row["title"], "detail": row["detail"],
            "status": row["status"], "statusLabel": STATUS_LABELS.get(row["status"], row["status"]),
            "visibility": row["visibility"], "source": row["source"], "sourceLabel": source_label(row["source"]),
            "relatedId": row["related_id"], "meta": meta,
        }

    def query(
        self,
        *,
        limit: int = 40,
        before_id: int | None = None,
        category: str = "",
        status: str = "",
        visibility: str = "",
        q: str = "",
        since: float | None = None,
        include_ambient: bool = True,
    ) -> dict[str, Any]:
        """按时间倒序返回最近事件（分页用 before_id）。"""
        self._init_db()
        try:
            n = max(1, min(200, int(limit or 40)))
        except Exception:
            n = 40
        where: list[str] = []
        params: list[Any] = []
        category = str(category or "").strip().lower()
        if category and category not in ("all", "*"):
            if category == "speech":
                where.append("((category = 'proactive' AND action = 'say') OR category = 'voice')")
            elif category == "life":
                where.append("category IN ('modes','play','room','diary','growth','creator','minutes','pocket')")
            elif category == "senses":
                where.append("category IN ('event','sense','proactive','bubble')")
            elif category == "notable":
                where.append("category NOT IN ('bubble','voice','settings','system') AND action != 'decision'")
            elif category == "ambient":
                where.append("category IN ('bubble','voice')")
            else:
                where.append("category = ?")
                params.append(category)
        if status:
            where.append("status = ?")
            params.append(str(status).strip().lower())
        if visibility:
            where.append("visibility = ?")
            params.append(str(visibility).strip().lower())
        elif not include_ambient:
            where.append("visibility != 'ambient'")
        if before_id:
            where.append("id < ?")
            params.append(int(before_id))
        if since is not None:
            where.append("ts >= ?")
            params.append(float(since))
        qs = str(q or "").strip()
        if qs:
            where.append("(title LIKE ? ESCAPE '\\' OR detail LIKE ? ESCAPE '\\' OR source LIKE ? ESCAPE '\\')")
            pat = "%" + re.sub(r"([\\%_])", r"\\\1", qs[:80]) + "%"
            params.extend([pat, pat, pat])
        sql = "SELECT * FROM events"
        if where:
            sql += " WHERE " + " AND ".join(where)
        sql += " ORDER BY id DESC LIMIT ?"
        params.append(n)
        conn = self._connect()
        try:
            rows = conn.execute(sql, params).fetchall()
            latest = conn.execute("SELECT COALESCE(MAX(id), 0) AS m FROM events").fetchone()["m"]
        finally:
            conn.close()
        events = [self._row_to_event(r) for r in rows]
        return {"events": events, "count": len(events), "latestId": int(latest), "hasMore": len(events) >= n, "logFile": str(self.dir / f"whale-{_format_local(time.time())[1]}.log"), "logDir": str(self.dir), "dbFile": str(self.db_path)}

    def summary(self) -> dict[str, Any]:
        self._init_db()
        now = time.time()
        today = _format_local(now)[1]
        conn = self._connect()
        try:
            total = int(conn.execute("SELECT COUNT(*) AS c FROM events").fetchone()["c"])
            today_rows = conn.execute("SELECT category, COUNT(*) AS c FROM events WHERE day = ? GROUP BY category ORDER BY c DESC", (today,)).fetchall()
            recent_rows = conn.execute("SELECT status, COUNT(*) AS c FROM events WHERE ts >= ? GROUP BY status", (now - 86400,)).fetchall()
        finally:
            conn.close()
        return {
            "total": total,
            "today": today,
            "todayCount": sum(int(r["c"]) for r in today_rows),
            "todayByCategory": [{"category": r["category"], "label": category_label(r["category"]), "count": int(r["c"])} for r in today_rows],
            "last24hByStatus": [{"status": r["status"], "label": STATUS_LABELS.get(r["status"], r["status"]), "count": int(r["c"])} for r in recent_rows],
            "retentionDays": self.retention_days,
            "logDir": str(self.dir),
            "logFile": str(self.dir / f"whale-{today}.log"),
            "dbFile": str(self.db_path),
        }

    def read_text_log(self, *, day: str = "", lines: int = 200) -> dict[str, Any]:
        day_s = str(day or "").strip() or _format_local(time.time())[1]
        if not re.match(r"^\d{4}-\d{2}-\d{2}$", day_s):
            return {"ok": False, "error": "invalid_day"}
        path = self.dir / f"whale-{day_s}.log"
        try:
            n = max(1, min(MAX_TEXT_LINES, int(lines or 200)))
        except Exception:
            n = 200
        if not path.is_file():
            return {"ok": True, "day": day_s, "file": str(path), "lines": [], "exists": False}
        try:
            with path.open("r", encoding="utf-8", errors="replace") as f:
                tail = f.readlines()[-n:]
            return {"ok": True, "day": day_s, "file": str(path), "lines": [ln.rstrip("\n") for ln in tail], "exists": True}
        except Exception as exc:  # noqa: BLE001
            return {"ok": False, "error": f"{type(exc).__name__}: {str(exc)[:120]}", "file": str(path)}

    def _prune(self) -> None:
        try:
            now = time.time()
            conn = self._connect()
            try:
                cutoff = now - self.retention_days * 86400
                conn.execute("DELETE FROM events WHERE ts < ?", (cutoff,))
                total = int(conn.execute("SELECT COUNT(*) AS c FROM events").fetchone()["c"])
                if total > self.max_rows:
                    # 先丢最旧的 ambient（DSH 状态气泡/朗读分块等高频小动静），
                    # 保证真正主动说的话、提醒决策、聊天与生活操作能留满 45 天。
                    excess = total - self.max_rows
                    conn.execute(
                        "DELETE FROM events WHERE id IN (SELECT id FROM events WHERE visibility = 'ambient' ORDER BY id ASC LIMIT ?)",
                        (excess,),
                    )
                    total = int(conn.execute("SELECT COUNT(*) AS c FROM events").fetchone()["c"])
                    if total > self.max_rows:
                        conn.execute(
                            "DELETE FROM events WHERE id IN (SELECT id FROM events ORDER BY id ASC LIMIT ?)",
                            (total - self.max_rows,),
                        )
            finally:
                conn.close()
            # 清理过期文本日志
            try:
                for p in self.dir.glob("whale-*.log"):
                    if p == self.dir / f"whale-{_format_local(now)[1]}.log":
                        continue
                    if p.stat().st_mtime < now - self.retention_days * 86400:
                        p.unlink(missing_ok=True)
            except Exception:
                pass
        except Exception:
            pass
