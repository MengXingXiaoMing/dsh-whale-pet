#!/usr/bin/env python
"""鲸鲸桌宠启动器 / 窗口控制（托盘、桌面快捷方式、DSH 工具共用）。

- 保证后台守护 pet_daemon → pet_chat_server + pet_app 在线（像 QQ 一样常驻托盘）
- 给正在运行的桌宠发命令：显示桌宠 / 打开聊天 / 隐藏 / 设置置顶 / 退出
- 安装桌面和开始菜单快捷方式（图标与托盘一致）
只使用标准库 + Pillow（仅生成图标时用），不依赖 PyQt，可被 bridge 子进程安全调用。
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import subprocess
import sys
import time
import uuid
from pathlib import Path
from typing import Any

BASE = Path(__file__).resolve().parent.parent
RUNTIME = BASE / "runtime"
VENV_DIR = BASE.parent / "venv"
VENV_SITE = VENV_DIR / "Lib" / "site-packages"
if VENV_SITE.exists() and str(VENV_SITE) not in sys.path:
    # 用系统基础 Python（与桌面 shell 同一完整性级别）启动 GUI/托盘时，
    # 仍要能找到 venv 里的 PyQt6/Pillow 等第三方包。
    sys.path.insert(0, str(VENV_SITE))


def _base_python() -> Path:
    """读取 pyvenv.cfg 找到基础解释器。

    本机 venv 的 python.exe 是带 asInvoker 清单的启动器，从管理员 shell 启动会
    被降成 Medium，而资源管理器是 High，导致 Shell_NotifyIcon 返回 Access Denied、
    Qt 托盘图标静默消失。直接用基础 python.exe/pythonw.exe 启动可保持与父进程
    相同的完整性级别（管理员环境=High，普通环境=Medium），托盘才能注册成功。
    """
    try:
        for line in (VENV_DIR / "pyvenv.cfg").read_text(encoding="utf-8", errors="replace").splitlines():
            if line.strip().lower().startswith("home"):
                home = line.split("=", 1)[1].strip()
                cand = Path(home) / "python.exe"
                if cand.exists():
                    return cand
    except Exception:
        pass
    return Path(sys.executable)


PY = _base_python()
PYTHONW = PY.with_name("pythonw.exe") if PY.with_name("pythonw.exe").exists() else PY
PY_EXE = str(PYTHONW)
PET_APP = BASE / "pet_app.py"
DAEMON = BASE / "tools" / "pet_daemon.py"
CHAT_SERVER = BASE / "tools" / "pet_chat_server.py"
COMMAND_FILE = RUNTIME / "pet_command.json"
STATE_FILE = RUNTIME / "pet_window_state.json"
PET_PID = RUNTIME / "pet.pid"
PET_HB = RUNTIME / "pet.heartbeat"
DAEMON_PID = RUNTIME / "pet_daemon.pid"
CHAT_PID = RUNTIME / "pet_chat.pid"


def _log(msg: str) -> None:
    try:
        RUNTIME.mkdir(parents=True, exist_ok=True)
        with (RUNTIME / "pet_launcher.log").open("a", encoding="utf-8") as fh:
            fh.write(f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}\n")
    except Exception:
        pass


def _read_text(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8-sig").strip()
    except Exception:
        return ""


def _read_pid(path: Path) -> int:
    try:
        return int(_read_text(path))
    except Exception:
        return 0


def pid_alive(pid: int) -> bool:
    if not pid or pid <= 0:
        return False
    if os.name == "nt":
        try:
            k32 = ctypes.windll.kernel32
            PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
            handle = k32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
            if not handle:
                return False
            try:
                code = ctypes.c_ulong(0)
                if not k32.GetExitCodeProcess(handle, ctypes.byref(code)):
                    return False
                return int(code.value) == 259  # STILL_ACTIVE
            finally:
                k32.CloseHandle(handle)
        except Exception:
            pass
    try:
        os.kill(int(pid), 0)
        return True
    except Exception:
        return False


def heartbeat_age() -> float | None:
    try:
        value = float(_read_text(PET_HB))
    except Exception:
        value = 0.0
    if value > 0:
        return max(0.0, time.time() - value)
    try:
        return max(0.0, time.time() - PET_HB.stat().st_mtime)
    except Exception:
        return None


def read_state() -> dict[str, Any]:
    try:
        data = json.loads(_read_text(STATE_FILE) or "{}")
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def _atomic_write(path: Path, text: str) -> None:
    RUNTIME.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}.{time.time_ns()}")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def _runtime_env() -> dict[str, str]:
    env = os.environ.copy()
    if VENV_SITE.exists():
        old = env.get("PYTHONPATH", "")
        env["PYTHONPATH"] = str(VENV_SITE) + (os.pathsep + old if old else "")
        env["VIRTUAL_ENV"] = str(VENV_DIR)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _spawn_hidden(args: list[str], env_extra: dict[str, str] | None = None) -> None:
    env = _runtime_env()
    env.update({"PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"})
    env.update(env_extra or {})
    flags = 0
    if os.name == "nt":
        flags = (
            getattr(subprocess, "DETACHED_PROCESS", 0)
            | getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0)
            | getattr(subprocess, "CREATE_NO_WINDOW", 0)
        )
    subprocess.Popen(
        args,
        cwd=str(BASE),
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        close_fds=True,
        creationflags=flags,
    )


def _kill_pid(pid: int, *, tree: bool = False) -> bool:
    if not pid or not pid_alive(pid):
        return True
    try:
        if os.name == "nt":
            cmd = ["taskkill", "/PID", str(pid)]
            if tree:
                cmd.append("/T")
            cmd.append("/F")
            subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, timeout=6,
                           creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        else:
            os.kill(pid, 15)
    except Exception:
        pass
    return not pid_alive(pid)


def ensure_daemon(timeout: float = 6.0) -> bool:
    pid = _read_pid(DAEMON_PID)
    if pid_alive(pid):
        return True
    if not DAEMON.exists():
        return False
    _log("daemon missing -> starting")
    _spawn_hidden([PY_EXE, str(DAEMON)], {"WHALE_PET_LAUNCHED_BY": "launcher"})
    deadline = time.time() + timeout
    while time.time() < deadline:
        pid = _read_pid(DAEMON_PID)
        if pid_alive(pid):
            return True
        time.sleep(0.15)
    return pid_alive(_read_pid(DAEMON_PID))


def pet_ready() -> bool:
    pid = _read_pid(PET_PID)
    if not pid_alive(pid):
        return False
    age = heartbeat_age()
    return age is not None and age < 15.0


def ensure_pet(timeout: float = 24.0) -> bool:
    if pet_ready():
        return True
    ensure_daemon()
    deadline = time.time() + timeout
    while time.time() < deadline:
        if pet_ready():
            # 新启动的桌宠等它写出首份窗口状态
            if read_state().get("pid") == _read_pid(PET_PID):
                return True
            time.sleep(0.15)
            continue
        # 守护进程被停了但 pid 还在，补一次 daemon
        if not pid_alive(_read_pid(DAEMON_PID)):
            ensure_daemon()
        time.sleep(0.25)
    return pet_ready()


def send_command(action: str, *, timeout: float = 9.0, wait_pet: bool = True, **extra: Any) -> dict[str, Any]:
    if wait_pet and not ensure_pet():
        return {"ok": False, "error": "桌宠没有成功启动，请查看 runtime/pet_daemon.log 与 runtime/pet.log", "action": action}
    cmd_id = uuid.uuid4().hex[:12]
    payload: dict[str, Any] = {"id": cmd_id, "action": action, "ts": time.time()}
    payload.update(extra)
    try:
        _atomic_write(COMMAND_FILE, json.dumps(payload, ensure_ascii=False))
    except Exception as exc:
        return {"ok": False, "error": f"写入桌宠命令失败：{exc}", "action": action}
    deadline = time.time() + timeout
    while time.time() < deadline:
        st = read_state()
        if str(st.get("lastCommandId") or "") == cmd_id:
            err = str(st.get("lastCommandError") or "")
            return {"ok": not err, "action": action, "commandId": cmd_id, "state": st, **({"error": err} if err else {})}
        if not pid_alive(_read_pid(PET_PID)):
            break
        time.sleep(0.08)
    return {"ok": False, "error": f"桌宠没有在 {timeout:.1f} 秒内响应「{action}」", "action": action, "state": read_state()}


def chat_server_ok() -> bool:
    try:
        import urllib.request

        with urllib.request.urlopen("http://127.0.0.1:8793/api/health", timeout=0.8) as resp:
            return bool(json.loads(resp.read().decode("utf-8")).get("ok"))
    except Exception:
        return False


def status() -> dict[str, Any]:
    pet_pid = _read_pid(PET_PID)
    running = pid_alive(pet_pid) and pet_ready()
    st = read_state() if running else {}
    age = heartbeat_age() if running else None
    out: dict[str, Any] = {
        "ok": True,
        "running": bool(running),
        "pid": pet_pid if running else 0,
        "visible": bool(st.get("visible")) if running else False,
        "chatVisible": bool(st.get("chatVisible")) if running else False,
        "dockVisible": bool(st.get("dockVisible")) if running else False,
        "alwaysOnTop": bool(st.get("alwaysOnTop")) if running else False,
        "trayAvailable": bool(st.get("trayAvailable")) if running else False,
        "heartbeatAgeSec": round(float(age), 1) if isinstance(age, (int, float)) else None,
        "daemonRunning": pid_alive(_read_pid(DAEMON_PID)),
        "chatServerRunning": chat_server_ok(),
        "updatedAt": st.get("updatedAt") if running else None,
    }
    return out


def control(action: str, *, enabled: bool | None = None) -> dict[str, Any]:
    action = (action or "open").strip().lower()
    aliases = {
        "show": "open", "start": "open", "launch": "open",
        "chat": "open_chat", "open-chat": "open_chat", "open_chat": "open_chat",
        "set-topmost": "set_always_on_top", "topmost": "set_always_on_top",
        "always_on_top": "set_always_on_top",
        "get_status": "status",
    }
    action = aliases.get(action, action)
    if action == "status":
        return status()
    if action == "quit_all":
        pet = _read_pid(PET_PID)
        if pid_alive(pet):
            # 先让桌宠自己停掉守护与对话服务并退出
            try:
                _atomic_write(COMMAND_FILE, json.dumps({"id": uuid.uuid4().hex[:12], "action": "quit_all"}, ensure_ascii=False))
            except Exception:
                pass
            deadline = time.time() + 3.0
            while time.time() < deadline and pid_alive(pet):
                time.sleep(0.1)
            _kill_pid(pet, tree=True)
        _kill_pid(_read_pid(DAEMON_PID))
        _kill_pid(_read_pid(CHAT_PID), tree=True)
        return {"ok": True, "action": "quit_all", "running": False}
    if action == "open":
        res = send_command("show", timeout=10.0)
    elif action == "open_chat":
        res = send_command("open_chat_panel", timeout=10.0)
    elif action == "hide":
        if not pet_ready():
            return {"ok": True, "action": "hide", "running": False, "visible": False}
        res = send_command("hide", timeout=6.0)
    elif action == "set_always_on_top":
        if enabled is None:
            return {"ok": False, "action": action, "error": "缺少 enabled(true/false)"}
        res = send_command("set_always_on_top", timeout=7.0, enabled=bool(enabled))
    elif action == "toggle_always_on_top":
        cur = status()
        target = not bool(cur.get("alwaysOnTop")) if cur.get("running") else True
        res = send_command("set_always_on_top", timeout=7.0, enabled=target)
    else:
        return {"ok": False, "action": action, "error": f"不支持的窗口动作：{action}"}
    if not res.get("ok"):
        _log(f"control {action} failed: {res.get('error')}")
        return {"ok": False, "action": action, "error": res.get("error") or "控制失败", "state": res.get("state")}
    st = res.get("state") or {}
    result = {"ok": True, "action": action, "state": st}
    result.update({k: st.get(k) for k in ("visible", "chatVisible", "alwaysOnTop", "trayAvailable", "pid") if k in st})
    return result


def _ensure_icon() -> Path:
    ui = BASE / "assets" / "ui"
    ico = ui / "whale_face.ico"
    if ico.exists() and ico.stat().st_size > 500:
        return ico
    try:
        from PIL import Image

        src = ui / "whale_avatar_master_1024.png"
        if not src.exists():
            src = ui / "whale_tray.png"
        if not src.exists():
            src = ui / "whale_chat_icon_96.png"
        im = Image.open(src).convert("RGBA")
        im.save(ico, format="ICO", sizes=[(16, 16), (20, 20), (24, 24), (32, 32), (40, 40), (48, 48), (64, 64), (128, 128), (256, 256)])
        return ico
    except Exception:
        _log("create icon failed")
        return ui / "whale_tray.png"


def install_shortcuts() -> dict[str, Any]:
    ico = _ensure_icon()
    started = time.time() - 2.0
    desktop = Path(os.environ.get("USERPROFILE") or str(Path.home())) / "Desktop"
    start_menu = Path(os.environ.get("APPDATA") or str(Path.home() / "AppData" / "Roaming")) / "Microsoft" / "Windows" / "Start Menu" / "Programs"
    targets = [desktop / "鲸鲸.lnk", start_menu / "鲸鲸.lnk"]
    def ps_quote(s: str) -> str:
        return "'" + s.replace("'", "''") + "'"
    shortcut_args = '"' + str(Path(__file__).resolve()) + '" open-chat'
    lines = ["$ErrorActionPreference = 'Stop'"]
    for lnk in targets:
        try:
            lnk.parent.mkdir(parents=True, exist_ok=True)
        except Exception:
            pass
        lines += [
            "$ws = New-Object -ComObject WScript.Shell",
            f"$sc = $ws.CreateShortcut({ps_quote(str(lnk))})",
            f"$sc.TargetPath = {ps_quote(str(PYTHONW if PYTHONW.exists() else PY))}",
            f"$sc.Arguments = {ps_quote(shortcut_args)}",
            f"$sc.WorkingDirectory = {ps_quote(str(BASE))}",
            f"$sc.IconLocation = {ps_quote(str(ico) + ',0')}",
            f"$sc.Description = {ps_quote('鲸鲸桌宠：打开桌宠和聊天窗口')}",
            "$sc.WindowStyle = 1",
            "$sc.Save()",
        ]
    script = "\n".join(lines)
    created: list[str] = []
    ps1 = RUNTIME / "_install_shortcuts.ps1"
    try:
        RUNTIME.mkdir(parents=True, exist_ok=True)
        ps1.write_text(script, encoding="utf-8-sig")
        proc = subprocess.run(
            ["powershell.exe", "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(ps1)],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=25,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        for lnk in targets:
            if lnk.exists() and lnk.stat().st_size > 200 and lnk.stat().st_mtime >= started:
                created.append(str(lnk))
        ok = len(created) == len(targets)
        return {"ok": ok, "created": created, "icon": str(ico),
                "error": "" if ok else ((proc.stderr or "").strip()[:300] or "快捷方式未创建成功")}
    except Exception as exc:
        return {"ok": False, "created": created, "error": str(exc)}
    finally:
        try:
            ps1.unlink(missing_ok=True)
        except Exception:
            pass


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="鲸鲸桌宠启动器/窗口控制")
    parser.add_argument("command", nargs="?", default="open-chat",
                        choices=["open", "show", "open-chat", "open_chat", "chat", "hide", "status", "set-topmost",
                                 "set_always_on_top", "always_on_top", "toggle-always-on-top", "toggle_always_on_top",
                                 "install-shortcuts", "quit-all", "quit_all"])
    parser.add_argument("value", nargs="?", default=None, help="set-topmost 的 on/off/toggle")
    args = parser.parse_args(argv)
    cmd = args.command
    if cmd == "install-shortcuts":
        res = install_shortcuts()
    elif cmd in ("open-chat", "open_chat", "chat"):
        res = control("open_chat")
    elif cmd in ("set-topmost", "set_always_on_top", "always_on_top"):
        v = str(args.value or "").strip().lower()
        enabled = True if v in ("on", "1", "true", "yes", "开", "开启") else (False if v in ("off", "0", "false", "no", "关", "关闭") else None)
        res = control("set_always_on_top", enabled=enabled) if enabled is not None else control("toggle_always_on_top")
    elif cmd in ("toggle-always-on-top", "toggle_always_on_top"):
        res = control("toggle_always_on_top")
    elif cmd == "status":
        res = status()
    elif cmd in ("quit-all", "quit_all"):
        res = control("quit_all")
    elif cmd == "hide":
        res = control("hide")
    else:
        res = control("open")
    if sys.stdout is not None:
        try:
            print(json.dumps(res, ensure_ascii=False))
        except Exception:
            pass
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
