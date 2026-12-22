"""鲸鲸的任务值班员：替主人盯着长任务，做完/失败时主动汇报。

监控来源（全部本地、低开销、只读状态文件）：
1. `runtime/jobs/*.json`：通过 whale 工具启动的桥接后台任务（如 LlamaFactory 训练/导出/评测），
   job_runner 会把 starting/running/succeeded/failed 原子写入任务记录。值班员发现任务从进行中
   变为结束，就生成高优先级通知。
2. `jimeng_assets/prototype_3d/video_progress.json`：即梦视频素材生成批次（running/phase/done/failed）。
   发现批次从 running 变为结束（完成或部分失败）时主动汇报。
3. `runtime/watchman/host_events.jsonl`：DSH Host 插件在 `turn/end` 等事件写入的轻量遥测（只含耗时、
   工具调用次数/错误数，不含用户内容）。长于 minDshTurnSec 的 DSH 任务结束后，值班员主动冒泡/语音提醒。

通知事件会并入桌宠的主动事件流（由聊天服务桥接到 EyesService），即使主人切走屏幕/在忙也会排队，
等不忙、不在语音对话时再提醒一次（带去重和冷却）。所有状态可重启恢复，不保存凭据或对话内容。
"""
from __future__ import annotations

import json
import logging
import os
import threading
import time
from pathlib import Path
from typing import Any, Callable

from pet_core.task_voice import is_dsh_task_voice_enabled

log = logging.getLogger("whale_pet.watchman")

DEFAULT_WATCHMAN: dict[str, Any] = {
    "enabled": True,
    "proactive": True,
    "pollIntervalSec": 1.5,
    "notifyJobs": True,
    "notifyDshTurns": True,
    "dshVoiceEnabled": True,
    "minDshTurnSec": 12.0,
    "maxRecentEvents": 40,
    "journalMaxEntries": 300,
}

ACTIVE_JOB_STATUSES = {"starting", "running", "pending", "queued", "stopping"}
TERMINAL_JOB_STATUSES = {"succeeded", "failed", "cancelled", "canceled", "stopped", "error", "killed", "timeout"}

JOB_LABELS: dict[str, str] = {
    "train": "模型训练",
    "export": "模型导出",
    "eval": "模型评测",
    "api": "模型 API 服务",
    "webui": "LlamaFactory WebUI",
    "webchat": "模型对话服务",
    "chat": "模型对话",
}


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


def _fmt_duration(seconds: float | int | None) -> str:
    try:
        s = max(0, int(round(float(seconds or 0))))
    except Exception:
        s = 0
    if s < 60:
        return f"{s} 秒"
    m, sec = divmod(s, 60)
    if m < 60:
        return f"{m} 分 {sec} 秒" if sec else f"{m} 分钟"
    h, m = divmod(m, 60)
    return f"{h} 小时 {m} 分钟"


def _parse_iso_ts(value: Any) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except Exception:
        pass
    try:
        text = str(value).strip().replace("Z", "+00:00")
        from datetime import datetime
        return datetime.fromisoformat(text).timestamp()
    except Exception:
        return None


def _job_label(action: Any) -> str:
    a = str(action or "").strip().lower()
    return JOB_LABELS.get(a, f"后台任务（{a or '未知类型'}）")


class WatchmanService:
    """扫描后台任务状态并生成高优先级汇报事件的本地服务。"""

    def __init__(self, base_dir: Path | str, config: dict[str, Any] | None = None, *,
                 on_event: Callable[[dict[str, Any]], None] | None = None,
                 jobs_dir: Path | str | None = None,
                 batch_path: Path | str | None = None,
                 host_events_path: Path | str | None = None):
        self.base_dir = Path(base_dir).resolve()
        self.runtime = self.base_dir / "runtime"
        self.dir = self.runtime / "watchman"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.state_path = self.dir / "state.json"
        self.journal_path = self.dir / "journal.jsonl"
        self.jobs_dir = Path(jobs_dir).resolve() if jobs_dir else (self.runtime / "jobs")
        self.batch_path = Path(batch_path).resolve() if batch_path else (self.base_dir / "jimeng_assets" / "prototype_3d" / "video_progress.json")
        self.host_events_path = Path(host_events_path).resolve() if host_events_path else (self.dir / "host_events.jsonl")
        if config is None:
            config = _read_json(self.runtime / "config.json") or {}
        wcfg = (config.get("watchman") if isinstance(config, dict) else None) or {}
        self.cfg = dict(DEFAULT_WATCHMAN)
        if isinstance(wcfg, dict):
            self.cfg.update(wcfg)
        self.enabled = bool(self.cfg.get("enabled", True))
        self.proactive = bool(self.cfg.get("proactive", True))
        self.poll_interval = max(0.3, min(30.0, float(self.cfg.get("pollIntervalSec", 1.5) or 1.5)))
        self.notify_jobs = bool(self.cfg.get("notifyJobs", True))
        self.notify_dsh_turns = bool(self.cfg.get("notifyDshTurns", True))
        self.min_dsh_turn_sec = max(2.0, float(self.cfg.get("minDshTurnSec", 12.0) or 12.0))
        self.max_recent_events = max(5, min(200, int(self.cfg.get("maxRecentEvents", 40) or 40)))
        self.journal_max = max(30, min(5000, int(self.cfg.get("journalMaxEntries", 300) or 300)))
        self.on_event = on_event
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self.jobs: dict[str, dict[str, Any]] = {}
        self._batch: dict[str, Any] | None = None
        self._batch_notified = False
        self._recent_dsh: list[dict[str, Any]] = []
        self._events: list[dict[str, Any]] = []
        self._event_seq = 0
        self._stats = {"jobsStarted": 0, "jobsFinished": 0, "jobsFailed": 0, "batchesFinished": 0, "dshTurnsNotified": 0, "events": 0}
        self._host_offset = 0
        self._leftover = b""
        self._initialized = False
        self._restored = False
        self._load_existing()

    # -------------------------------------------------------------- persistence
    def _load_existing(self) -> None:
        try:
            data = _read_json(self.state_path)
            if isinstance(data, dict):
                self._restored = True
                self._events = [e for e in (data.get("events") or []) if isinstance(e, dict)][-self.max_recent_events:]
                self._event_seq = int(data.get("eventSeq") or len(self._events) or 0)
                st = data.get("stats") if isinstance(data.get("stats"), dict) else {}
                for k in list(self._stats.keys()):
                    try:
                        self._stats[k] = int(st.get(k, self._stats[k]) or 0)
                    except Exception:
                        pass
                raw_jobs = data.get("jobs") or {}
                if isinstance(raw_jobs, dict):
                    job_items = list(raw_jobs.items())
                elif isinstance(raw_jobs, list):
                    job_items = [(str(j.get("id") or ""), j) for j in raw_jobs if isinstance(j, dict)]
                else:
                    job_items = []
                for jid, j in job_items:
                    if not isinstance(j, dict):
                        continue
                    status = str(j.get("status") or "").lower()
                    if status in ACTIVE_JOB_STATUSES and not j.get("notified"):
                        self.jobs[str(jid)] = dict(j)
                batch = data.get("batch")
                if isinstance(batch, dict) and batch.get("running") and not batch.get("notified"):
                    self._batch = dict(batch)
                    self._batch_notified = False
                rd = data.get("recentDsh")
                if isinstance(rd, list):
                    self._recent_dsh = [x for x in rd if isinstance(x, dict)][-20:]
        except Exception:
            log.debug("load watchman state failed", exc_info=True)

    def _append_journal(self, event: dict[str, Any]) -> None:
        try:
            with self.journal_path.open("a", encoding="utf-8") as fh:
                fh.write(json.dumps(event, ensure_ascii=False) + "\n")
            try:
                lines = self.journal_path.read_text(encoding="utf-8", errors="replace").splitlines()
                if len(lines) > self.journal_max + 60:
                    self.journal_path.write_text("\n".join(lines[-self.journal_max:]) + "\n", encoding="utf-8")
            except Exception:
                pass
        except Exception:
            log.debug("append watchman journal failed", exc_info=True)

    def _state_locked(self) -> dict[str, Any]:
        jobs = list(self.jobs.values())
        jobs.sort(key=lambda j: (float(j.get("firstSeenAt") or 0), str(j.get("id") or "")))
        active = [j for j in jobs if str(j.get("status") or "").lower() in ACTIVE_JOB_STATUSES]
        return {
            "ok": True,
            "enabled": bool(self.enabled),
            "proactive": bool(self.proactive),
            "running": bool(self._thread is not None and self._thread.is_alive() and not self._stop.is_set()),
            "updatedAt": time.time(),
            "jobs": jobs[-30:],
            "activeJobs": active,
            "batch": dict(self._batch) if isinstance(self._batch, dict) else None,
            "recentDsh": self._recent_dsh[-10:],
            "events": self._events[-self.max_recent_events:],
            "stats": dict(self._stats),
            "dshVoiceEnabled": is_dsh_task_voice_enabled(self.base_dir, {"watchman": self.cfg}),
            "config": {
                "pollIntervalSec": self.poll_interval,
                "notifyJobs": self.notify_jobs,
                "notifyDshTurns": self.notify_dsh_turns,
                "dshVoiceEnabled": is_dsh_task_voice_enabled(self.base_dir, {"watchman": self.cfg}),
                "minDshTurnSec": self.min_dsh_turn_sec,
            },
            "scope": "值班员只读取本地任务状态/耗时遥测，不读取对话内容、不保存凭据。",
        }

    def _persist(self) -> None:
        with self._lock:
            data = self._state_locked()
        try:
            _atomic_write_json(self.state_path, data)
        except Exception:
            log.debug("persist watchman state failed", exc_info=True)

    # ---------------------------------------------------------------- lifecycle
    def start(self) -> bool:
        with self._lock:
            if self._thread is not None and self._thread.is_alive() and not self._stop.is_set():
                return True
            self._stop = threading.Event()
            self._prime_locked()
            self._thread = threading.Thread(target=self._loop, name="whale-watchman", daemon=True)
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
        # 启动后稍等一下，避免和桌宠/聊天服务启动抢时间
        if stop.wait(1.2):
            return
        while not stop.is_set():
            try:
                self.poll_once()
            except Exception:
                log.debug("watchman poll failed", exc_info=True)
            stop.wait(self.poll_interval)

    def _prime_locked(self) -> None:
        """启动时建立基线：已在进行的任务继续追踪；早已结束的历史任务不重播通知。"""
        now = time.time()
        for record in self._scan_job_records():
            jid = record["id"]
            status = record["status"]
            if jid in self.jobs:
                # 已恢复的进行中任务：保留 firstSeenAt 和旧状态，首次 poll 会检测完成
                prev = self.jobs[jid]
                if str(prev.get("status") or "").lower() not in ACTIVE_JOB_STATUSES:
                    continue
                if status in ACTIVE_JOB_STATUSES:
                    prev.update(record)
                # 若已完成则保持旧状态直到 poll 处理转换
                continue
            if status in ACTIVE_JOB_STATUSES:
                self.jobs[jid] = {**record, "firstSeenAt": now, "notified": False}
            # 历史已完成任务不进入 jobs（避免旧通知重播）
        # 清理已结束的旧记录，只保留最近 20 个
        done = [j for j in self.jobs.values() if str(j.get("status") or "").lower() in TERMINAL_JOB_STATUSES]
        if len(done) > 20:
            done.sort(key=lambda j: float(j.get("finishedAt") or j.get("finishedAtEpoch") or j.get("firstSeenAt") or 0))
            for j in done[: len(done) - 20]:
                self.jobs.pop(str(j.get("id")), None)
        # 即梦批次基线
        b = self._read_batch()
        if b is not None:
            if isinstance(self._batch, dict) and self._batch.get("running") and not self._batch.get("notified"):
                # 恢复的进行中批次继续追踪
                pass
            elif b.get("running"):
                self._batch = {**b, "notified": False, "firstSeenAt": now}
                self._batch_notified = False
            else:
                self._batch = {**b, "notified": True, "firstSeenAt": now}
                self._batch_notified = True
        # DSH host 遥测：只消费启动后的新行
        try:
            self._host_offset = self.host_events_path.stat().st_size if self.host_events_path.exists() else 0
        except Exception:
            self._host_offset = 0
        self._leftover = b""
        self._initialized = True

    # ----------------------------------------------------------------- scanning
    def _scan_job_records(self) -> list[dict[str, Any]]:
        out: list[dict[str, Any]] = []
        try:
            if not self.jobs_dir.exists():
                return out
            files = sorted(p for p in self.jobs_dir.glob("*.json") if not p.name.endswith(".spec.json"))
        except Exception:
            return out
        for path in files:
            data = _read_json(path)
            if not isinstance(data, dict):
                continue
            jid = str(data.get("id") or path.stem)
            status = str(data.get("status") or "unknown").lower()
            action = str(data.get("action") or "job")
            started_ts = _parse_iso_ts(data.get("startedAt")) or float(data.get("startedAtEpoch") or 0) or None
            finished_ts = _parse_iso_ts(data.get("finishedAt")) or float(data.get("finishedAtEpoch") or 0) or None
            label = _job_label(action)
            out.append({
                "id": jid,
                "action": action,
                "label": label,
                "status": status,
                "pid": data.get("pid"),
                "exitCode": data.get("exitCode"),
                "startedAt": data.get("startedAt"),
                "finishedAt": data.get("finishedAt"),
                "startedAtEpoch": started_ts,
                "finishedAtEpoch": finished_ts,
                "logPath": str(data.get("logPath") or (self.jobs_dir / f"{jid}.log")),
                "error": str(data.get("error") or "")[:300],
                "source": "bridge_job",
            })
        return out

    def _read_batch(self) -> dict[str, Any] | None:
        data = _read_json(self.batch_path)
        if not isinstance(data, dict):
            return None
        running = bool(data.get("running"))
        phase = str(data.get("phase") or "")
        failed = data.get("failed") if isinstance(data.get("failed"), list) else []
        pending = data.get("pending") if isinstance(data.get("pending"), list) else []
        completed = data.get("completed") if isinstance(data.get("completed"), list) else []
        done = data.get("done")
        try:
            done_n = int(done) if done is not None else len(completed)
        except Exception:
            done_n = len(completed)
        return {
            "id": "jimeng:video_batch",
            "kind": "batch",
            "label": "即梦视频素材批次",
            "running": running,
            "phase": phase,
            "done": done_n,
            "totalToDo": data.get("totalToDo"),
            "pendingCount": len(pending),
            "failedCount": len(failed),
            "failed": [str(x)[:60] for x in failed[:10]],
            "updatedAt": data.get("updatedAt"),
            "lastMsg": str(data.get("lastMsg") or "")[:160],
            "version": data.get("version"),
        }

    def _emit_locked(self, event: dict[str, Any]) -> dict[str, Any]:
        now = time.time()
        ev = dict(event)
        self._event_seq += 1
        ev.setdefault("id", f"wm-{int(now * 1000)}-{self._event_seq}")
        ev.setdefault("createdAt", now)
        ev.setdefault("cameraId", "watchman")
        ev.setdefault("cameraLabel", "值班员")
        ev.setdefault("priority", "high")
        self._events.append(ev)
        self._events = self._events[-self.max_recent_events:]
        self._stats["events"] = int(self._stats.get("events", 0)) + 1
        self._append_journal(ev)
        return ev

    def poll_once(self) -> int:
        """扫描一次所有来源并返回新产生的高优先级事件数（测试可直接调用）。"""
        emitted: list[dict[str, Any]] = []
        with self._lock:
            if not self.enabled:
                return 0
            now = time.time()
            changed = False
            # 1) bridge jobs
            if self.notify_jobs:
                for rec in self._scan_job_records():
                    jid = rec["id"]
                    status = rec["status"]
                    prev = self.jobs.get(jid)
                    if prev is None:
                        if status in ACTIVE_JOB_STATUSES:
                            self.jobs[jid] = {**rec, "firstSeenAt": now, "notified": False}
                            self._stats["jobsStarted"] = int(self._stats.get("jobsStarted", 0)) + 1
                            self._emit_locked({
                                "type": "job_started", "priority": "normal", "source": "watchman", "jobId": jid,
                                "jobAction": rec.get("action"), "jobLabel": rec.get("label"),
                                "text": f"{rec.get('label')}已开始（任务 {jid}），我会替主人盯着，结束来汇报。",
                            })
                            emitted_high = False
                        else:
                            # 第一次见到但已经结束的旧任务：静默记入最近列表，不通知
                            self.jobs[jid] = {**rec, "firstSeenAt": now, "notified": True, "silent": True}
                        changed = True
                        continue
                    old_status = str(prev.get("status") or "").lower()
                    was_active = old_status in ACTIVE_JOB_STATUSES
                    updated = {**prev, **rec}
                    if was_active and status in TERMINAL_JOB_STATUSES and not prev.get("notified"):
                        updated["notified"] = True
                        self.jobs[jid] = updated
                        changed = True
                        failed = status != "succeeded"
                        label = str(rec.get("label") or "后台任务")
                        exit_code = rec.get("exitCode")
                        dur = None
                        if rec.get("startedAtEpoch") and rec.get("finishedAtEpoch"):
                            dur = max(0.0, float(rec["finishedAtEpoch"]) - float(rec["startedAtEpoch"]))
                        dur_txt = _fmt_duration(dur) if dur else ""
                        if failed:
                            self._stats["jobsFailed"] = int(self._stats.get("jobsFailed", 0)) + 1
                            remark = f"{label}出了点问题，没成功…你有空来看看日志吧～"
                            if exit_code is not None:
                                remark = f"{label}出了点问题（退出码 {exit_code}）…你有空来看看日志吧～"
                            text = f"{label}执行失败，任务 {jid}，退出码 {exit_code}，用时 {dur_txt or '未知'}；日志：{rec.get('logPath')}"
                            ev = self._emit_locked({
                                "type": "job_failed", "priority": "high", "source": "watchman", "jobId": jid,
                                "jobAction": rec.get("action"), "jobLabel": label, "remark": remark, "text": text,
                            })
                            emitted.append(ev)
                        else:
                            self._stats["jobsFinished"] = int(self._stats.get("jobsFinished", 0)) + 1
                            if rec.get("action") == "train":
                                remark = "模型训练跑完啦！任务结束了，快来看看结果吧～"
                            elif rec.get("action") == "export":
                                remark = "模型导出完成啦～"
                            elif rec.get("action") == "eval":
                                remark = "评测跑完啦～"
                            else:
                                remark = f"{label}完成啦～"
                            text = f"{label}执行成功，任务 {jid}，退出码 {exit_code}，用时 {dur_txt or '未知'}；日志：{rec.get('logPath')}"
                            ev = self._emit_locked({
                                "type": "job_finished", "priority": "high", "source": "watchman", "jobId": jid,
                                "jobAction": rec.get("action"), "jobLabel": label, "remark": remark, "text": text,
                            })
                            emitted.append(ev)
                    elif updated != prev:
                        # 运行中更新 pid/状态，不通知
                        self.jobs[jid] = updated
                        changed = True
                # 清理旧的已通知记录，保留最近 20 个已结束
                done_jobs = [j for j in self.jobs.values() if str(j.get("status") or "").lower() in TERMINAL_JOB_STATUSES]
                if len(done_jobs) > 20:
                    done_jobs.sort(key=lambda j: float(j.get("finishedAtEpoch") or j.get("firstSeenAt") or 0))
                    for j in done_jobs[: len(done_jobs) - 20]:
                        self.jobs.pop(str(j.get("id")), None)
                        changed = True
            # 2) jimeng batch
            try:
                batch = self._read_batch()
            except Exception:
                batch = None
            if batch is not None:
                if not isinstance(self._batch, dict):
                    self._batch = {**batch, "notified": not batch.get("running"), "firstSeenAt": now}
                    self._batch_notified = not batch.get("running")
                    changed = True
                else:
                    prev_running = bool(self._batch.get("running"))
                    now_running = bool(batch.get("running"))
                    if prev_running and not now_running and not bool(self._batch.get("notified")):
                        self._batch = {**batch, "notified": True, "firstSeenAt": self._batch.get("firstSeenAt", now)}
                        self._batch_notified = True
                        changed = True
                        failed_n = int(batch.get("failedCount") or 0)
                        done_n = int(batch.get("done") or 0)
                        total = batch.get("totalToDo")
                        tail = f"（{done_n}/{total}）" if total else f"（{done_n} 个）"
                        if failed_n:
                            remark = f"即梦素材这一批生成完啦：成功 {done_n} 个，失败 {failed_n} 个，你有空来看看吧～"
                            etype = "batch_failed"
                            self._stats["jobsFailed"] = int(self._stats.get("jobsFailed", 0)) + 1
                        else:
                            remark = f"即梦素材这一批全部生成完啦，完成 {done_n} 个，快来看看吧～"
                            etype = "batch_finished"
                            self._stats["jobsFinished"] = int(self._stats.get("jobsFinished", 0)) + 1
                        ev = self._emit_locked({
                            "type": etype, "priority": "high", "source": "watchman", "jobId": "jimeng:video_batch",
                            "jobLabel": "即梦视频素材批次", "remark": remark,
                            "text": f"即梦视频素材批次结束：完成 {done_n}/{total if total is not None else '?'}，失败 {failed_n}，阶段 {batch.get('phase')}，{batch.get('lastMsg')}",
                        })
                        emitted.append(ev)
                    elif bool(batch.get("running")) != prev_running or batch.get("done") != self._batch.get("done") or batch.get("updatedAt") != self._batch.get("updatedAt"):
                        if batch.get("running"):
                            batch = {**batch, "notified": False, "firstSeenAt": self._batch.get("firstSeenAt", now)}
                        else:
                            batch = {**batch, "notified": True, "firstSeenAt": self._batch.get("firstSeenAt", now)}
                        if batch != self._batch:
                            self._batch = batch
                            changed = True
            # 3) DSH host telemetry (turn end etc)
            host_events, changed_host = self._read_host_events_locked(now)
            if changed_host:
                changed = True
            for item in host_events:
                emitted.append(item)
            if changed or emitted:
                state = self._state_locked()
                try:
                    _atomic_write_json(self.state_path, state)
                except Exception:
                    pass
        # 回调在锁外，通知桌宠（只推送高优先级）
        for ev in emitted:
            if callable(self.on_event):
                try:
                    self.on_event(ev)
                except Exception:
                    log.debug("watchman on_event failed", exc_info=True)
        return len(emitted)

    def _read_host_events_locked(self, now: float) -> tuple[list[dict[str, Any]], bool]:
        emitted: list[dict[str, Any]] = []
        if not self.host_events_path.exists():
            return emitted, False
        try:
            size = self.host_events_path.stat().st_size
            if size < self._host_offset:
                self._host_offset = 0
                self._leftover = b""
            if size == self._host_offset:
                return emitted, False
            with self.host_events_path.open("rb") as fh:
                fh.seek(self._host_offset)
                chunk = fh.read()
            self._host_offset += len(chunk)
        except Exception:
            return emitted, False
        data = self._leftover + chunk
        parts = data.split(b"\n")
        if not parts:
            return emitted, False
        if data.endswith(b"\n"):
            self._leftover = b""
            lines = parts[:-1]
        else:
            self._leftover = parts[-1]
            lines = parts[:-1]
        changed = True
        for raw in lines:
            if not raw.strip():
                continue
            try:
                ev = json.loads(raw.decode("utf-8", "replace"))
            except Exception:
                continue
            if not isinstance(ev, dict):
                continue
            if ev.get("type") == "dsh_turn" and ev.get("event") == "end":
                try:
                    dur = float(ev.get("durationSec") or 0.0)
                except Exception:
                    dur = 0.0
                rec = {
                    "sessionId": str(ev.get("sessionId") or "")[:80],
                    "startedAt": ev.get("startedAt"),
                    "endedAt": ev.get("endedAt") or now,
                    "durationSec": round(dur, 2),
                    "toolCalls": ev.get("toolCalls"),
                    "errors": ev.get("errors"),
                    "lastTool": str(ev.get("lastTool") or "")[:80],
                    "createdAt": now,
                }
                self._recent_dsh.append(rec)
                self._recent_dsh = self._recent_dsh[-20:]
                if not self.notify_dsh_turns or dur < self.min_dsh_turn_sec:
                    continue
                dur_txt = _fmt_duration(dur)
                errors_n = 0
                try:
                    errors_n = int(ev.get("errors") or 0)
                except Exception:
                    errors_n = 0
                tools_n = ev.get("toolCalls")
                tail = f"（调用了 {tools_n} 次工具）" if tools_n else ""
                if errors_n > 0:
                    remark = f"刚才那个任务忙了 {dur_txt}，中间有点小插曲，已经结束啦～要不再看看结果？"
                    etype = "dsh_task_failed"
                else:
                    remark = f"刚才那个任务忙了 {dur_txt}，已经完成啦～"
                    etype = "dsh_task_finished"
                self._stats["dshTurnsNotified"] = int(self._stats.get("dshTurnsNotified", 0)) + 1
                emitted.append(self._emit_locked({
                    "type": etype, "priority": "high", "source": "watchman", "jobId": "dsh:turn",
                    "jobLabel": "DSH 会话任务", "remark": remark,
                    "text": f"DSH 会话任务完成：耗时 {dur_txt}{tail}，最后工具 {ev.get('lastTool') or '无'}，错误 {errors_n} 次",
                }))
        return emitted, changed

    # ---------------------------------------------------------------- public API
    def status(self) -> dict[str, Any]:
        with self._lock:
            data = self._state_locked()
        data["ok"] = True
        return data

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


def format_watchman_text(st: dict[str, Any], *, limit: int = 12) -> str:
    """把值班员状态整理成中文工具/日志文本。"""
    if not isinstance(st, dict):
        return "值班员还没有状态信息。"
    lines: list[str] = []
    lines.append(f"【鲸鲸的任务值班员】{'开启' if st.get('enabled') else '关闭'}；后台线程：{'运行中' if st.get('running') else '未运行'}；主动汇报：{'开启' if st.get('proactive', True) else '关闭'}")
    jobs = st.get("activeJobs") if isinstance(st.get("activeJobs"), list) else []
    if jobs:
        lines.append("正在盯着的后台任务：")
        now = time.time()
        for j in jobs:
            started = j.get("startedAtEpoch") or j.get("firstSeenAt")
            age = f"，已进行 {_fmt_duration(max(0, now - float(started)))}" if started else ""
            lines.append(f"- {j.get('label') or j.get('action')}（{j.get('id')}）：{j.get('status')}，pid={j.get('pid')}{age}")
    else:
        lines.append("现在没有正在运行的后台任务（代码里的任务开始后我会自动接手盯着）。")
    batch = st.get("batch") if isinstance(st.get("batch"), dict) else None
    if batch:
        lines.append(f"- 即梦素材批次：running={batch.get('running')}，阶段={batch.get('phase')}，完成 {batch.get('done')}，失败 {batch.get('failedCount')}，{batch.get('lastMsg')}")
    # 最近结束的任务（从 jobs 里取）
    recent_jobs = [j for j in (st.get("jobs") or []) if isinstance(j, dict) and str(j.get("status") or "").lower() in TERMINAL_JOB_STATUSES]
    recent_jobs = recent_jobs[-min(6, limit):]
    if recent_jobs:
        lines.append("最近结束的任务：")
        for j in recent_jobs:
            lines.append(f"- {j.get('label') or j.get('action')}（{j.get('id')}）：{j.get('status')}，exit={j.get('exitCode')}，日志 {j.get('logPath')}")
    rd = st.get("recentDsh") if isinstance(st.get("recentDsh"), list) else []
    if rd:
        lines.append("最近 DSH 会话耗时：")
        for r in rd[-4:]:
            try:
                dur = _fmt_duration(r.get("durationSec"))
            except Exception:
                dur = "?"
            lines.append(f"- {dur}，工具 {r.get('toolCalls')} 次，错误 {r.get('errors')} 次")
    evs = st.get("events") if isinstance(st.get("events"), list) else []
    if evs:
        lines.append("最近通知事件：")
        now = time.time()
        for ev in evs[-min(8, limit):]:
            try:
                created = float(ev.get("createdAt") or now)
            except Exception:
                created = now
            age = max(0, int(now - created))
            when = f"{age}秒前" if age < 60 else (f"{age // 60}分钟前" if age < 3600 else f"{age // 3600}小时前")
            lines.append(f"- {when} {ev.get('text') or ev.get('remark') or ev.get('type')}")
    lines.append("（值班员只读本地任务状态/耗时，不读取你的对话内容；DSH 会话任务汇报由鲸鲸插件遥测提供，若未生效可在 DSH 里重载鲸鲸插件。）")
    return "\n".join(lines)
