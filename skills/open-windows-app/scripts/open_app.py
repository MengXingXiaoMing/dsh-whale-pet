#!/usr/bin/env python3
"""可靠地打开 / 检查 Windows 桌面软件（供鲸鲸的对话代理调用）。

为什么需要它：单纯 `Start-Process steam.exe` 不设置工作目录、只看进程存在 3 秒，
不足以证明软件真的打开了窗口（Steam 等引导程序可能很快闪退或只留下后台进程）。

用法（在 Windows 上，Python 3 标准库，无需安装依赖）：
    python open_app.py --name steam
    python open_app.py --name 计算器 --timeout 15
    python open_app.py --path "C:\\Program Files\\SomeApp\\app.exe" --args "--flag"
    python open_app.py --name steam --dry-run     # 只解析路径，不启动

输出为 JSON：
    ok: true/false
    status: already_running | launched_visible | started_no_visible_window | failed | dry_run
    exe / workingDir / pid / windowTitle / windowPid / waitedSec / message
"""
from __future__ import annotations

import argparse
import ctypes
import json
import os
import re
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from ctypes import wintypes
from pathlib import Path

ALIASES = {
    "steam": ["steam"],
    "微信": ["wechat", "weixin"],
    "wechat": ["wechat", "weixin"],
    "weixin": ["wechat", "weixin"],
    "企业微信": ["wxwork"],
    "wxwork": ["wxwork"],
    "qq": ["qq"],
    "浏览器": ["msedge", "chrome"],
    "edge": ["msedge", "msedge"],
    "msedge": ["msedge"],
    "chrome": ["chrome"],
    "google chrome": ["chrome"],
    "记事本": ["notepad"],
    "notepad": ["notepad"],
    "计算器": ["calc", "calculator"],
    "calc": ["calc"],
    "calculator": ["calc", "calculator"],
    "资源管理器": ["explorer"],
    "explorer": ["explorer"],
    "文件资源管理器": ["explorer"],
    "vscode": ["code"],
    "vs code": ["code"],
    "code": ["code"],
    "终端": ["wt", "windowsterminal"],
    "windows terminal": ["wt"],
    "wt": ["wt"],
    "cmd": ["cmd"],
    "powershell": ["powershell"],
    "记事本.exe": ["notepad"],
    "任务管理器": ["taskmgr"],
    "taskmgr": ["taskmgr"],
    "设置": ["systemsettings"],
    "画图": ["mspaint"],
    "mspaint": ["mspaint"],
    "网易云音乐": ["cloudmusic"],
    "cloudmusic": ["cloudmusic"],
    "qq音乐": ["qqmusic"],
    "钉钉": ["dingtalk"],
    "dingtalk": ["dingtalk"],
    "飞书": ["feishu", "lark"],
    "feishu": ["feishu", "lark"],
    "lark": ["feishu", "lark"],
    "百度网盘": ["baidunetdisk"],
    "potplayer": ["potplayer64", "potplayer"],
    "bilibili": ["bilibili"],
    "哔哩哔哩": ["bilibili"],
}

# Additional helper processes that may own the visible UI window of a bootstrap app.
HELPER_PREFIXES = {
    "steam": ("steam", "steamwebhelper", "gameoverlayui", "steamservice"),
}

# Error / crash dialogs are NOT a successfully opened app.
_BAD_WINDOW_RE = re.compile(
    r"(致命错误|fatal error|application error|应用程序错误|已停止工作|stopped working|"
    r"crash|错误报告|error report|not responding|未响应|未能启动|could not start|couldn't start|failed to start)",
    re.I,
)

COMMON_PATHS = {
    "steam": [
        os.path.join(os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"), "Steam", "steam.exe"),
        os.path.join(os.environ.get("ProgramFiles", r"C:\Program Files"), "Steam", "steam.exe"),
        r"D:\Steam\steam.exe",
    ],
    "notepad": [r"C:\Windows\System32\notepad.exe", r"C:\Windows\notepad.exe"],
    "explorer": [r"C:\Windows\explorer.exe"],
    "mspaint": [r"C:\Windows\System32\mspaint.exe"],
    "taskmgr": [r"C:\Windows\System32\Taskmgr.exe"],
    "wt": [os.path.join(os.environ.get("LOCALAPPDATA", ""), r"Microsoft\WindowsApps\wt.exe")],
}

APP_PATHS = [
    (r"Software\Microsoft\Windows\CurrentVersion\App Paths", "HKCU"),
    (r"Software\Microsoft\Windows\CurrentVersion\App Paths", "HKLM"),
]


def _is_windows() -> bool:
    return os.name == "nt"


def _norm_exe_name(name: str) -> str:
    n = str(name or "").strip().strip('"')
    n = n.replace("/", "\\").split("\\")[-1].lower()
    if n.endswith(".exe"):
        n = n[:-4]
    return n


def _reg_query(value_name: str, subkey: str, hive_name: str) -> str:
    if not _is_windows():
        return ""
    try:
        import winreg  # type: ignore
        hive = winreg.HKEY_CURRENT_USER if hive_name == "HKCU" else winreg.HKEY_LOCAL_MACHINE
        with winreg.OpenKey(hive, subkey) as key:
            val, _ = winreg.QueryValueEx(key, value_name)
            return str(val or "").strip()
    except Exception:
        return ""


def _resolve_lnk(lnk_path: str) -> tuple[str, str, str]:
    """Resolve a Windows .lnk to (target, arguments, workingDir) via WScript.Shell."""
    try:
        safe = lnk_path.replace("'", "''")
        ps = (
            "$s=(New-Object -ComObject WScript.Shell).CreateShortcut('" + safe + "');"
            "[pscustomobject]@{Target=$s.TargetPath;Arguments=$s.Arguments;WorkingDirectory=$s.WorkingDirectory}"
            "| ConvertTo-Json -Compress"
        )
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command", ps],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=8,
        )
        if out.returncode == 0 and out.stdout.strip():
            d = json.loads(out.stdout.strip().splitlines()[-1])
            return str(d.get("Target") or ""), str(d.get("Arguments") or ""), str(d.get("WorkingDirectory") or "")
    except Exception:
        pass
    return "", "", ""


def _find_via_start_menu(names: list[str]) -> dict | None:
    roots = []
    for env in ("APPDATA", "ProgramData"):
        base = os.environ.get(env)
        if base:
            roots.append(Path(base) / r"Microsoft\Windows\Start Menu\Programs")
    if not roots:
        return None
    wanted = [n.lower() for n in names]
    candidates: list[Path] = []
    for root in roots:
        if not root.exists():
            continue
        try:
            for p in root.rglob("*.lnk"):
                stem = p.stem.lower()
                if stem in wanted or any(stem == w or stem.startswith(w + " ") for w in wanted):
                    candidates.append(p)
        except Exception:
            continue
    # 避免卸载/帮助/官网快捷方式
    bad = re.compile(r"(卸载|uninstall|帮助|help|website|官网|readme|documentation)", re.I)
    for lnk in sorted(candidates, key=lambda p: len(p.name))[:8]:
        if bad.search(lnk.name):
            continue
        target, args, wd = _resolve_lnk(str(lnk))
        if target and Path(target).is_file():
            return {"exe": target, "args": args, "workingDir": wd or str(Path(target).parent), "source": f"startmenu:{lnk.name}"}
    return None


def _known_special(name: str) -> dict | None:
    n = _norm_exe_name(name)
    if n in ("steam", "steam.exe"):
        for hive in ("HKCU", "HKLM"):
            exe = _reg_query("SteamExe", r"Software\Valve\Steam", hive)
            if exe and Path(exe).is_file():
                return {"exe": exe, "args": "", "workingDir": str(Path(exe).parent), "source": f"registry:{hive}\\Valve\\Steam"}
        for hive in ("HKCU", "HKLM"):
            path = _reg_query("SteamPath", r"Software\Valve\Steam", hive)
            if path:
                exe = str(Path(path) / "steam.exe")
                if Path(exe).is_file():
                    return {"exe": exe, "args": "", "workingDir": str(Path(exe).parent), "source": f"registry:{hive}\\Valve\\Steam"}
    return None


def resolve_app(name: str | None = None, path: str | None = None) -> dict:
    """Resolve an app path; never launches anything."""
    if path:
        p = Path(os.path.expandvars(str(path).strip().strip('"'))).expanduser()
        if not p.is_file():
            return {"ok": False, "error": "app_not_found", "message": f"指定的程序不存在：{p}"}
        exe = str(p.resolve())
        return {"ok": True, "exe": exe, "args": "", "workingDir": str(Path(exe).parent), "source": "explicit-path"}
    raw = str(name or "").strip().strip('"')
    if not raw:
        return {"ok": False, "error": "missing_name", "message": "请提供 --name 应用名或 --path 程序路径"}
    # If a path or an existing exe path is given as --name
    p = Path(os.path.expandvars(raw)).expanduser()
    try:
        if p.is_file() and p.suffix.lower() == ".exe":
            exe = str(p.resolve())
            return {"ok": True, "exe": exe, "args": "", "workingDir": str(Path(exe).parent), "source": "path"}
    except Exception:
        pass
    key = raw.lower()
    candidates = list(ALIASES.get(key) or ALIASES.get(key.strip()) or [])
    if not candidates:
        base = _norm_exe_name(raw)
        candidates = [base]
    # aliases might have .exe suffix; normalize
    candidates = list(dict.fromkeys(_norm_exe_name(c) for c in candidates))
    # 1) special registry entries (Steam etc.)
    for c in candidates:
        sp = _known_special(c)
        if sp:
            return {"ok": True, **sp}
    # 2) App Paths registry
    for c in candidates:
        exe_name = c + ".exe"
        for sub, hive in APP_PATHS:
            val = _reg_query("", f"{sub}\\{exe_name}", hive)
            if not val:
                val = _reg_query("", f"{sub}\\{c}", hive)
            if val:
                exe = val.strip().strip('"')
                if Path(exe).is_file():
                    return {"ok": True, "exe": exe, "args": "", "workingDir": str(Path(exe).parent), "source": f"apppaths:{hive}"}
    # 3) PATH / where.exe
    for c in candidates:
        exe_name = c + ".exe" if not c.endswith(".exe") else c
        found = shutil.which(exe_name) or shutil.which(c)
        if found and Path(found).is_file():
            return {"ok": True, "exe": str(Path(found).resolve()), "args": "", "workingDir": str(Path(found).resolve().parent), "source": "PATH"}
        try:
            w = subprocess.run(["where", exe_name], capture_output=True, text=True, timeout=5)
            if w.returncode == 0:
                for line in (w.stdout or "").splitlines():
                    line = line.strip()
                    if line and Path(line).is_file():
                        return {"ok": True, "exe": str(Path(line).resolve()), "args": "", "workingDir": str(Path(line).resolve().parent), "source": "where"}
        except Exception:
            pass
    # 4) common install paths
    for c in candidates:
        for cp in COMMON_PATHS.get(c, []):
            if cp and Path(cp).is_file():
                return {"ok": True, "exe": str(Path(cp).resolve()), "args": "", "workingDir": str(Path(cp).resolve().parent), "source": "common-path"}
    # 5) Start menu shortcuts
    sm = _find_via_start_menu(candidates)
    if sm:
        # If shortcut contains args, return them as a single string; launcher will split.
        return {"ok": True, **sm}
    return {"ok": False, "error": "app_not_found", "message": f"没有找到应用「{raw}」的可执行文件；请给出它的完整路径（例如 --path \"C:\\...\\app.exe\"）或确认已安装。"}


# ------------------------------------------------------------------ Windows desktop helpers
class _RECT(ctypes.Structure):
    _fields_ = [("left", wintypes.LONG), ("top", wintypes.LONG), ("right", wintypes.LONG), ("bottom", wintypes.LONG)]


if _is_windows():
    _user32 = ctypes.windll.user32
    _kernel32 = ctypes.windll.kernel32
    _user32.IsWindowVisible.argtypes = [wintypes.HWND]
    _user32.IsWindowVisible.restype = wintypes.BOOL
    _user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    _user32.GetWindowTextLengthW.restype = ctypes.c_int
    _user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    _user32.GetWindowTextW.restype = ctypes.c_int
    _user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    _user32.GetWindowThreadProcessId.restype = wintypes.DWORD
    _user32.ShowWindow.argtypes = [wintypes.HWND, ctypes.c_int]
    _user32.SetForegroundWindow.argtypes = [wintypes.HWND]
    _kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    _kernel32.OpenProcess.restype = wintypes.HANDLE
    _kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    _kernel32.CloseHandle.restype = wintypes.BOOL
    _kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE, wintypes.DWORD, wintypes.LPWSTR, ctypes.POINTER(wintypes.DWORD)
    ]
    _kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL


def _visible_windows() -> list[dict]:
    """Return visible top-level windows with non-empty titles (Windows only)."""
    if not _is_windows():
        return []
    user32 = _user32
    result: list[dict] = []
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    try:
        def cb(hwnd, lparam):
            try:
                if not user32.IsWindowVisible(hwnd):
                    return True
                n = user32.GetWindowTextLengthW(hwnd)
                if n <= 0:
                    return True
                buf = ctypes.create_unicode_buffer(n + 1)
                user32.GetWindowTextW(hwnd, buf, n + 1)
                title = buf.value.strip()
                if not title:
                    return True
                pid = wintypes.DWORD(0)
                user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
                result.append({"hwnd": int(hwnd), "title": title, "pid": int(pid.value)})
            except Exception:
                pass
            return True
        user32.EnumWindows(WNDENUMPROC(cb), 0)
    except Exception:
        pass
    return result


def _pid_image_name(pid: int) -> str:
    if not _is_windows() or not pid:
        return ""
    try:
        kernel32 = _kernel32
        PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
        h = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, int(pid))
        if not h:
            return ""
        try:
            size = wintypes.DWORD(2048)
            buf = ctypes.create_unicode_buffer(size.value)
            if kernel32.QueryFullProcessImageNameW(h, 0, buf, ctypes.byref(size)):
                return Path(buf.value).name.lower()
        finally:
            kernel32.CloseHandle(h)
    except Exception:
        pass
    return ""


def _process_names(exe_stem: str) -> tuple[str, ...]:
    stem = exe_stem.lower()
    names = {stem}
    names.update(HELPER_PREFIXES.get(stem, ()))
    return tuple(sorted(names))


def _process_matches(image_name: str, names: tuple[str, ...]) -> bool:
    n = (image_name or "").lower()
    if not n:
        return False
    stem = n[:-4] if n.endswith(".exe") else n
    for w in names:
        ws = w[:-4] if w.endswith(".exe") else w
        if stem == ws or (stem.startswith(ws) and ws in ("steam",)):
            return True
    return False


def _find_windows_for_names(names: tuple[str, ...], skip_hwnds: set[int] | None = None) -> list[dict]:
    out = []
    skip_hwnds = skip_hwnds or set()
    for w in _visible_windows():
        if w["hwnd"] in skip_hwnds:
            continue
        img = _pid_image_name(w["pid"])
        if img and _process_matches(img, names):
            out.append({**w, "image": img})
    return out


def _matching_processes(names: tuple[str, ...]) -> list[dict]:
    if not _is_windows():
        return []
    try:
        out = subprocess.run(
            ["powershell", "-NoProfile", "-Command",
             "Get-Process | Where-Object { $_.MainWindowTitle -ne $null -or $_.ProcessName -ne $null } | Select-Object Id,ProcessName,MainWindowTitle,MainWindowHandle | ConvertTo-Json -Compress"],
            capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=8,
        )
        if out.returncode != 0 or not out.stdout.strip():
            return []
        rows = json.loads(out.stdout.strip().splitlines()[-1])
        if isinstance(rows, dict):
            rows = [rows]
        res = []
        for r in rows:
            pn = str(r.get("ProcessName") or "").lower()
            if _process_matches(pn, names):
                res.append({"pid": int(r.get("Id") or 0), "name": pn, "title": str(r.get("MainWindowTitle") or ""), "hwnd": int(r.get("MainWindowHandle") or 0)})
        return res
    except Exception:
        return []


def _foreground(hwnd: int) -> bool:
    try:
        _user32.ShowWindow(wintypes.HWND(hwnd), 9)  # SW_RESTORE
        _user32.SetForegroundWindow(wintypes.HWND(hwnd))
        return True
    except Exception:
        return False


def _split_args(raw: str) -> list[str]:
    raw = str(raw or "").strip()
    if not raw:
        return []
    try:
        import shlex
        return [x.strip('"') for x in shlex.split(raw, posix=False) if x.strip()]
    except Exception:
        return raw.split()


def _broker_launch(broker: str, exe: str, args_str: str, cwd: str) -> dict | None:
    """Ask the persistent local pet server to launch the app (survives headless DSH task cleanup)."""
    url = str(broker or "").rstrip("/") + "/api/host/launch_app"
    data = json.dumps({"exe": exe, "args": args_str, "cwd": cwd}).encode("utf-8")
    req = urllib.request.Request(url, data=data, headers={"Content-Type": "application/json"}, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:
            raw = resp.read().decode("utf-8", "replace")
            return json.loads(raw) if raw.strip() else None
    except urllib.error.HTTPError as exc:
        try:
            return json.loads(exc.read().decode("utf-8", "replace"))
        except Exception:
            return {"ok": False, "error": f"broker_http_{exc.code}"}
    except Exception:
        return None


def _bad_window_titles(windows: list[dict]) -> list[str]:
    return [str(w.get("title") or "") for w in windows if _BAD_WINDOW_RE.search(str(w.get("title") or ""))]


def launch_app(resolved: dict, *, timeout: float = 20.0, extra_args: list[str] | None = None, broker: str | None = None) -> dict:
    exe = str(Path(resolved["exe"]).resolve())
    exe_path = Path(exe)
    working_dir = str(resolved.get("workingDir") or exe_path.parent)
    if not Path(working_dir).is_dir():
        working_dir = str(exe_path.parent)
    extra_args = list(extra_args or []) + _split_args(str(resolved.get("args") or ""))
    stem = _norm_exe_name(exe_path.name)
    names = _process_names(stem)
    t0 = time.time()
    before = _visible_windows()
    before_hwnds = {w["hwnd"] for w in before}
    existing_windows = _find_windows_for_names(names)
    good_existing = [w for w in existing_windows if not _BAD_WINDOW_RE.search(w["title"])]
    bad_existing = _bad_window_titles(existing_windows)
    if good_existing:
        w = good_existing[0]
        _foreground(w["hwnd"])
        procs = _matching_processes(names)
        return {
            "ok": True, "status": "already_running", "exe": exe, "workingDir": working_dir,
            "pid": procs[0]["pid"] if procs else w["pid"], "windowTitle": w["title"],
            "windowPid": w["pid"], "waitedSec": round(time.time() - t0, 2),
            "message": f"应用本来就在运行，已找到可见窗口「{w['title']}」并尝试切到前台（不是新启动的）。",
        }
    if bad_existing:
        return {
            "ok": False, "status": "error_dialog", "error": "error_dialog", "exe": exe,
            "workingDir": working_dir, "windowTitle": bad_existing[0], "waitedSec": round(time.time() - t0, 2),
            "message": f"应用当前显示的是错误窗口「{bad_existing[0]}」，不是正常主界面，不能算已经打开。请检查报错或日志后重试。",
        }
    existing_procs = _matching_processes(names)
    # Launch via Windows ShellExecute (like double-clicking in Explorer / Start-Process) with an explicit
    # working directory. Direct CreateProcess with DETACHED_PROCESS made Steam show "Steam - 致命错误".
    args_str = subprocess.list2cmdline(extra_args) if extra_args else ""
    launched_via = "direct"
    broker_info = _broker_launch(broker, exe, args_str, working_dir) if broker else None
    if broker_info is not None:
        if not broker_info.get("ok"):
            return {
                "ok": False, "status": "failed", "exe": exe, "workingDir": working_dir,
                "error": str(broker_info.get("error") or "broker_launch_failed"),
                "message": f"启动代理拒绝了请求：{str(broker_info.get('error') or broker_info.get('message') or '未知原因')[:160]}",
            }
        launched_via = "pet-broker"
    else:
        try:
            os.startfile(exe, "open", args_str, working_dir or "")  # type: ignore[attr-defined]
        except Exception as exc:
            return {
                "ok": False, "status": "failed", "exe": exe, "workingDir": working_dir,
                "error": "launch_failed", "message": f"启动失败：{type(exc).__name__}: {str(exc)[:160]}",
            }
    deadline = time.time() + max(1.0, float(timeout or 20.0))
    last_procs: list[dict] = []
    bad_seen: list[str] = []
    candidate: dict | None = None
    good_since = 0.0
    while time.time() < deadline:
        time.sleep(0.35)
        wins = _find_windows_for_names(names)
        bad_now = _bad_window_titles(wins)
        for t in bad_now:
            if t not in bad_seen:
                bad_seen.append(t)
        good = [w for w in wins if not _BAD_WINDOW_RE.search(w["title"])]
        if good and not bad_now:
            w = next((x for x in good if x["hwnd"] not in before_hwnds), good[0])
            if candidate is not None and candidate["hwnd"] == w["hwnd"] and (time.time() - good_since) >= 0.9:
                procs = _matching_processes(names)
                return {
                    "ok": True, "status": "launched_visible", "exe": exe, "workingDir": working_dir,
                    "pid": procs[0]["pid"] if procs else w["pid"], "windowTitle": w["title"],
                    "windowPid": w["pid"], "waitedSec": round(time.time() - t0, 2),
                    "was_existing_process": bool(existing_procs), "launchedVia": launched_via,
                    "message": f"已启动并检测到稳定的可见窗口「{w['title']}」",
                }
            if candidate is None or candidate["hwnd"] != w["hwnd"]:
                candidate = w
                good_since = time.time()
        else:
            candidate = None
            good_since = 0.0
        last_procs = _matching_processes(names)
        # If launcher/process exited and no window remains, stop only after a short grace period
        # (Steam-like bootstrappers may hand off to another process before showing UI).
        if not last_procs and not wins and time.time() - t0 > 6.0:
            break
    wins = _find_windows_for_names(names)
    bad_final = _bad_window_titles(wins) or bad_seen
    procs = _matching_processes(names) or last_procs
    if bad_final:
        return {
            "ok": False, "status": "error_dialog", "error": "error_dialog", "exe": exe,
            "workingDir": working_dir, "windowTitle": bad_final[0],
            "pid": procs[0]["pid"] if procs else 0, "waitedSec": round(time.time() - t0, 2),
            "message": f"启动后弹出错误窗口「{bad_final[0]}」，没有正常打开主界面，不能算已经打开。请检查报错或日志后重试。",
        }
    if procs:
        return {
            "ok": False, "status": "started_no_visible_window", "exe": exe, "workingDir": working_dir,
            "pid": procs[0]["pid"], "waitedSec": round(time.time() - t0, 2),
            "error": "no_visible_window",
            "message": f"进程已启动（PID {procs[0]['pid']}），但等待 {round(time.time() - t0, 1)} 秒仍没有检测到正常可见窗口；不能算已经打开。可能还在加载、被最小化到托盘或启动失败，请检查桌面/托盘后再确认。",
        }
    return {
        "ok": False, "status": "failed", "exe": exe, "workingDir": working_dir,
        "pid": 0, "error": "exited_without_window", "waitedSec": round(time.time() - t0, 2),
        "message": f"程序启动后没有留下进程或可见窗口（可能很快闪退/启动失败）；不能算已经打开。请检查安装是否完整或报错日志。",
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Reliably open / check a Windows desktop application (Jingjing helper).")
    ap.add_argument("--name", default="", help="应用名（如 steam / 计算器 / 微信 / notepad）")
    ap.add_argument("--path", default="", help="可执行文件完整路径")
    ap.add_argument("--args", default="", help="传给应用的命令行参数")
    ap.add_argument("--timeout", type=float, default=20.0, help="等待可见窗口的秒数（默认 20）")
    ap.add_argument("--broker", default=os.environ.get("WHALE_PET_BROKER", "http://127.0.0.1:8793"),
                    help="常驻桌宠服务地址（默认 http://127.0.0.1:8793，用它启动让软件在任务结束后继续运行）；传空字符串可禁用")
    ap.add_argument("--dry-run", action="store_true", help="只解析路径，不启动")
    ns = ap.parse_args(argv)
    if not _is_windows():
        print(json.dumps({"ok": False, "status": "failed", "error": "windows_only", "message": "这个辅助脚本只支持 Windows。"}, ensure_ascii=False))
        return 3
    resolved = resolve_app(name=ns.name, path=ns.path)
    if not resolved.get("ok"):
        print(json.dumps({"ok": False, "status": "failed", **resolved}, ensure_ascii=False, indent=2))
        return 3
    if ns.dry_run:
        print(json.dumps({"ok": True, "status": "dry_run", **resolved}, ensure_ascii=False, indent=2))
        return 0
    res = launch_app(resolved, timeout=ns.timeout, extra_args=_split_args(ns.args), broker=(ns.broker or None))
    print(json.dumps(res, ensure_ascii=False, indent=2))
    return 0 if res.get("ok") else 2


if __name__ == "__main__":
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    raise SystemExit(main())
