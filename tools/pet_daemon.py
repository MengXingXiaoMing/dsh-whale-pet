#!/usr/bin/env python
""" whale-pet 后台守护进程（独立于 DSH 桌面端，像 QQ 一样常驻托盘）。

职责：
  1. 保证 127.0.0.1:8793 的专属对话/任务端口在线（pet_chat_server.py）；
  2. 保证桌宠 pet_app.py 在线（PID + 心跳双检，卡死自动重启）；
  3. 自身由 Windows 启动文件夹里的 VBS 以 pythonw 隐藏启动，不依赖 DSH。

只管理 whale-pet 自己的进程，不会关闭 DSH、聊天服务以外的任何程序。
"""
from __future__ import annotations

import json
import os
import subprocess
import socket
import sys
import time
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent.parent
RUNTIME = BASE / "runtime"
VENV_DIR = BASE.parent / "venv"
VENV_SITE = VENV_DIR / "Lib" / "site-packages"


def _base_python() -> Path:
    try:
        for line in (VENV_DIR / "pyvenv.cfg").read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip().lower().startswith("home"):
                cand = Path(line.split("=", 1)[1].strip()) / "python.exe"
                if cand.exists():
                    return cand
    except Exception:
        pass
    return Path(sys.executable)


PY = _base_python()
PYTHONW = PY.with_name("pythonw.exe")
PY_EXE = str(PYTHONW if PYTHONW.exists() else PY)


def log(msg: str) -> None:
    try:
        RUNTIME.mkdir(parents=True, exist_ok=True)
        with (RUNTIME / "pet_daemon.log").open("a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")
    except Exception:
        pass


def alive(pid: int) -> bool:
    if pid <= 0:
        return False
    try:
        out = subprocess.run(
            ["tasklist", "/FI", f"PID eq {pid}", "/NH", "/FO", "CSV"],
            capture_output=True, text=True, timeout=5,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        ).stdout
        return f'"{pid}"' in out
    except Exception:
        return False


def port_ok(port: int = 8793) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1.2) as r:
            return bool(json.loads(r.read().decode("utf-8")).get("ok"))
    except Exception:
        return False


def spawn(args: list[str], env_extra: dict[str, str] | None = None) -> None:
    env = os.environ.copy()
    env.update({"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8", "WHALE_PET_LAUNCHED_BY": "daemon"})
    if VENV_SITE.exists():
        old = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = str(VENV_SITE) + (os.pathsep + old if old else "")
        env["VIRTUAL_ENV"] = str(VENV_DIR)
    env.update(env_extra or {})
    flags = 0
    if os.name == "nt":
        flags = getattr(subprocess, "DETACHED_PROCESS", 0) | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0)
    subprocess.Popen(args, cwd=str(BASE), env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, creationflags=flags)

def ha_port_ok() -> bool:
    try:
        with socket.create_connection(("127.0.0.1", 8123), timeout=1.0):
            return True
    except OSError:
        return False

def ensure_home_assistant() -> None:
    """Keep HA reachable so whale_home_assistant works without user babysitting."""
    if ha_port_ok():
        return
    vbs = RUNTIME / "WhaleHomeAssistant.vbs"
    if not vbs.exists():
        return
    log("HA port 8123 not listening -> launching WhaleHomeAssistant.vbs")
    try:
        subprocess.Popen(["wscript.exe", str(vbs)], stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except Exception as exc:
        log(f"HA launch failed: {exc}")


def ensure_chat() -> None:
    if port_ok(8793):
        return
    pid_file = RUNTIME / "pet_chat.pid"
    try:
        old = int(pid_file.read_text(encoding="utf-8").strip())
    except Exception:
        old = 0
    if alive(old) and old != os.getpid():
        return  # 端口也许正在启动，给它下次轮询
    log("chat server missing -> starting")
    spawn([PY_EXE, str(BASE / "tools" / "pet_chat_server.py")])


def ensure_pet() -> None:
    pid_file = RUNTIME / "pet.pid"
    hb_file = RUNTIME / "pet.heartbeat"
    spawn_lock = RUNTIME / "pet_spawn.lock"
    try:
        if time.time() - spawn_lock.stat().st_mtime < 12.0:
            return  # 刚拉起还在启动，给足写 PID/心跳的宽限，避免一次开两只
    except Exception:
        pass
    try:
        pid = int(pid_file.read_text(encoding="utf-8").strip())
    except Exception:
        pid = 0
    now = time.time()
    if alive(pid):
        try:
            hb = float(hb_file.read_text(encoding="utf-8").strip())
        except Exception:
            hb = 0.0
        # 心跳文件每 tick 更新；若刚启动还没写心跳，用 pid 文件年龄给 15 秒宽限。
        try:
            age = now - pid_file.stat().st_mtime
        except Exception:
            age = 999.0
        if (hb and now - hb < 12.0) or age < 15.0:
            return
        log(f"pet pid={pid} heartbeat stale ({now - hb:.1f}s) -> restart")
        try:
            subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, timeout=6,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception:
            pass
        time.sleep(0.6)
    log("pet missing -> starting")
    try:
        spawn_lock.write_text(str(time.time()), encoding="utf-8")
    except Exception:
        pass
    spawn([PY_EXE, str(BASE / "pet_app.py")])


def main() -> int:
    RUNTIME.mkdir(parents=True, exist_ok=True)
    mypid = os.getpid()
    pid_path = RUNTIME / "pet_daemon.pid"
    try:
        old = int(pid_path.read_text(encoding="utf-8").strip())
        if old != mypid and alive(old):
            return 0  # 单实例
    except Exception:
        pass
    pid_path.write_text(str(mypid), encoding="utf-8")
    log(f"daemon started pid={mypid}")
    # 守护进程是唯一家长：接管/重启旧的桌宠与对话端口，确保它们继承后台守护的
    # 完整用户令牌（不受任何临时终端或 DSH Agent 沙箱影响）。
    for fname in ("pet.pid", "pet_chat.pid"):
        try:
            old = int((RUNTIME / fname).read_text(encoding="utf-8").strip())
            if old != mypid and alive(old):
                subprocess.run(["taskkill", "/PID", str(old), "/T", "/F"], capture_output=True, timeout=6,
                               creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        except Exception:
            pass
    for fname in ("pet.pid", "pet_chat.pid", "pet.heartbeat"):
        try:
            (RUNTIME / fname).unlink(missing_ok=True)
        except Exception:
            pass
    time.sleep(0.4)
    log("daemon takeover -> spawning chat + pet")
    try:
        (RUNTIME / "pet_spawn.lock").write_text(str(time.time()), encoding="utf-8")
    except Exception:
        pass
    spawn([PY_EXE, str(BASE / "tools" / "pet_chat_server.py")])
    spawn([PY_EXE, str(BASE / "pet_app.py")])
    time.sleep(0.8)
    last_chat_restart = 0.0
    last_pet_restart = 0.0
    last_ha_check = 0.0
    try:
        while True:
            (RUNTIME / "pet_daemon.heartbeat").write_text(str(time.time()), encoding="utf-8")
            try:
                if time.time() - last_chat_restart > 8:
                    before = port_ok(8793)
                    ensure_chat()
                    if not before:
                        last_chat_restart = time.time()
            except Exception as exc:
                log(f"chat ensure error: {exc}")
            try:
                if time.time() - last_pet_restart > 8:
                    before_pid = 0
                    try:
                        before_pid = int((RUNTIME / "pet.pid").read_text(encoding="utf-8").strip())
                    except Exception:
                        pass
                    ensure_pet()
                    try:
                        after_pid = int((RUNTIME / "pet.pid").read_text(encoding="utf-8").strip())
                    except Exception:
                        after_pid = 0
                    if after_pid != before_pid:
                        last_pet_restart = time.time()
            except Exception as exc:
                log(f"pet ensure error: {exc}")
            try:
                if time.time() - last_ha_check > 30:
                    last_ha_check = time.time()
                    ensure_home_assistant()
            except Exception as exc:
                log(f"ha ensure error: {exc}")
            time.sleep(2.5)
    finally:
        try:
            if pid_path.exists() and pid_path.read_text(encoding="utf-8").strip() == str(mypid):
                pid_path.unlink()
        except Exception:
            pass
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
