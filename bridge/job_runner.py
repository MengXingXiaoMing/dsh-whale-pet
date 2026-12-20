"""Detached job runner: runs one long task and records its state/log.

Usage: job_runner.py <job-id>

The bridge starts this process detached; it spawns the real command, streams
both stdout and stderr into runtime/jobs/<job-id>.log and keeps
runtime/jobs/<job-id>.json up to date atomically.  Nothing is printed to the
parent's stdout because the parent has already exited.
"""
from __future__ import annotations

import os
import subprocess
import sys
import time
import traceback
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from common import JOBS, now_iso, read_json, write_json_atomic  # noqa: E402


def main() -> int:
    if len(sys.argv) < 2:
        return 2
    job_id = sys.argv[1]
    spec_path = JOBS / f"{job_id}.spec.json"
    spec = read_json(spec_path)
    if not isinstance(spec, dict):
        return 2
    record_path = JOBS / f"{job_id}.json"
    log_path = JOBS / f"{job_id}.log"
    record = {
        "id": job_id,
        "action": spec.get("action"),
        "status": "starting",
        "pid": None,
        "startedAt": now_iso(),
        "finishedAt": None,
        "exitCode": None,
        "logPath": str(log_path),
        "command": spec.get("argv"),
        "cwd": spec.get("cwd"),
    }
    write_json_atomic(record_path, record)
    env = os.environ.copy()
    env.update(spec.get("env") or {})
    env.setdefault("PYTHONUTF8", "1")
    env.setdefault("PYTHONIOENCODING", "utf-8")
    creationflags = 0
    if os.name == "nt":
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    try:
        with log_path.open("ab") as log:
            log.write(f"\n===== job {job_id} ({spec.get('action')}) started {record['startedAt']} =====\n".encode("utf-8"))
            log.flush()
            proc = subprocess.Popen(
                spec["argv"],
                cwd=spec.get("cwd") or str(HERE.parent),
                env=env,
                stdin=subprocess.DEVNULL,
                stdout=log,
                stderr=subprocess.STDOUT,
                creationflags=creationflags,
            )
            record.update({"status": "running", "pid": proc.pid})
            write_json_atomic(record_path, record)
            rc = proc.wait()
            record.update(
                {
                    "status": "succeeded" if rc == 0 else "failed",
                    "exitCode": rc,
                    "finishedAt": now_iso(),
                }
            )
            write_json_atomic(record_path, record)
            log.write(f"===== job {job_id} finished rc={rc} {record['finishedAt']} =====\n".encode("utf-8"))
            log.flush()
            return 0
    except Exception as exc:  # noqa: BLE001 - must persist any failure
        record.update(
            {
                "status": "failed",
                "finishedAt": now_iso(),
                "error": str(exc),
            }
        )
        write_json_atomic(record_path, record)
        try:
            with log_path.open("ab") as log:
                log.write(("job_runner error:\n" + traceback.format_exc()).encode("utf-8", "replace"))
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
