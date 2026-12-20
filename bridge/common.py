"""Shared helpers for the whale-pet bridge.

The bridge is a short-lived CLI process invoked by the DSH host plugin.  It
must never leak credentials and must never write into the prepared projects
(DigitalLife / MachineControl / LlamaFactory); all artefacts live under
whale-pet/runtime.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import subprocess
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
WORKSPACE = Path(os.environ.get("WHALE_WORKSPACE") or ROOT.parent)
DIGITAL_LIFE = WORKSPACE / "DigitalLife"
LLAMAFACTORY = Path(os.environ.get("WHALE_LLAMAFACTORY_DIR") or (WORKSPACE / "LlamaFactory"))
RUNTIME = ROOT / "runtime"
JOBS = RUNTIME / "jobs"
VENV_PYTHON = Path(os.environ.get("WHALE_PET_PYTHON") or (WORKSPACE / "venv" / "Scripts" / "python.exe"))
LLAMA_PYTHON = Path(os.environ.get("WHALE_LLAMA_PYTHON") or sys.executable)
JOB_RUNNER = Path(__file__).resolve().parent / "job_runner.py"
JOB_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,80}$")
SECRET_KEY_RE = re.compile(r"(key|token|password|secret|credential)", re.I)


class BridgeError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def clip(value: Any, limit: int = 12000) -> str:
    text = value if isinstance(value, str) else json.dumps(value, ensure_ascii=False, default=str)
    if len(text) <= limit:
        return text
    return text[: limit - 48] + f"\n…[已截断 {len(text) - limit + 48} 字符]"


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return default


def write_json_atomic(path: Path, payload: Any) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp.{os.getpid()}.{secrets.token_hex(3)}")
    tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    os.replace(tmp, path)


def load_digital_life_config() -> dict[str, Any]:
    cfg_path = DIGITAL_LIFE / "config.yaml"
    if not cfg_path.exists():
        raise BridgeError("config_missing", f"找不到现有 DigitalLife 配置：{cfg_path}")
    try:
        import yaml  # type: ignore
    except Exception as exc:  # pragma: no cover - dependency guard
        raise BridgeError("yaml_missing", f"缺少 PyYAML：{exc}") from exc
    try:
        data = yaml.safe_load(cfg_path.read_text(encoding="utf-8-sig"))
    except Exception as exc:
        raise BridgeError("config_invalid", f"读取 DigitalLife 配置失败：{exc}") from exc
    if not isinstance(data, dict):
        raise BridgeError("config_invalid", "DigitalLife 配置不是 YAML 映射")
    return data


def redact(value: Any) -> Any:
    """Recursively mask credentials before anything is returned to the model."""
    if isinstance(value, dict):
        out: dict[str, Any] = {}
        for key, item in value.items():
            if SECRET_KEY_RE.search(str(key)):
                out[key] = "***"
            else:
                out[key] = redact(item)
        return out
    if isinstance(value, list):
        return [redact(item) for item in value]
    return value


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def tail_file(path: Path, max_chars: int = 4000) -> str:
    try:
        text = Path(path).read_text(encoding="utf-8", errors="replace")
    except FileNotFoundError:
        return ""
    if len(text) > max_chars:
        return "…" + text[-max_chars:]
    return text


def spawn_job(action: str, argv: list[str], cwd: Path, extra_env: dict[str, str] | None = None) -> str:
    """Start a detached job through bridge/job_runner.py and return its id."""
    if not argv or not all(isinstance(item, str) for item in argv):
        raise BridgeError("invalid_command", "任务命令必须是非空字符串数组")
    job_id = time.strftime("%Y%m%d_%H%M%S") + "_" + secrets.token_hex(3)
    JOBS.mkdir(parents=True, exist_ok=True)
    spec = {
        "id": job_id,
        "action": action,
        "argv": argv,
        "cwd": str(cwd),
        "env": extra_env or {},
        "createdAt": now_iso(),
    }
    write_json_atomic(JOBS / f"{job_id}.spec.json", spec)
    creationflags = 0
    if os.name == "nt":
        creationflags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
    env = os.environ.copy()
    env.update({"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})
    try:
        proc = subprocess.Popen(
            [str(VENV_PYTHON), str(JOB_RUNNER), job_id],
            cwd=str(ROOT),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
            close_fds=True,
        )
    except Exception as exc:
        raise BridgeError("job_start_failed", f"启动后台任务失败：{exc}") from exc
    proc.pid  # noqa: B018 - detached; the runner owns the real process
    return job_id


def read_job(job_id: str) -> dict[str, Any]:
    if not JOB_ID_RE.match(job_id or ""):
        raise BridgeError("invalid_job_id", "任务 id 格式不合法")
    job = read_json(JOBS / f"{job_id}.json")
    if not isinstance(job, dict):
        raise BridgeError("job_not_found", f"找不到任务 {job_id}")
    return job
