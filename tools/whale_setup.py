#!/usr/bin/env python3
"""鲸鲸（dsh-whale-pet）自检与安装器 —— 只用 Python 标准库，不修改系统环境。

设计原则
--------
* 所有安装都落在用户自己的鲸鲸数据目录（WHALE_PET_HOME / 系统用户数据目录），
  绝不使用 sudo / 管理员权限，绝不 pip install 到系统 Python。
* 先自检、后行动：Python 版本、venv、磁盘、网络、清单完整性任何一项不达标就停下并解释，
  不做“硬装”。可选语音组件失败不影响核心桌宠。
* 所有 Python 依赖都是官方 PyPI 的预编译 wheel（--only-binary=:all:），不执行源码构建；
  可选动画素材包从本仓库 GitHub Release 下载，校验大小 + SHA-256 后才在受控目录里解压。
* 版本化 venv + 原子切换 + 保留上一版：新版本安装失败或自检失败可一键回滚；
  用户数据（runtime/）与安装目录彻底分离，更新插件/卸载重装都不会清掉聊天、日记和小屋。
* 安装脚本本身没有任何第三方依赖，可直接用系统 Python 3.10+ 运行。

命令：preflight / install / status / verify / rollback / config-info
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import secrets
import shutil
import subprocess
import sys
import tarfile
import time
import urllib.request
from pathlib import Path
from typing import Any

PKG_ROOT = Path(__file__).resolve().parent.parent
MANIFEST_FILE = PKG_ROOT / "installer" / "dependencies.json"
ASSET_CATEGORIES = ("A_core", "B_session", "C_interaction", "D_autonomous", "E_emotion", "F_transition", "G_environment")


# --------------------------------------------------------------------------- paths & io
def default_home() -> Path:
    env = os.environ.get("WHALE_PET_HOME", "").strip()
    if env:
        return Path(env).expanduser().resolve()
    if sys.platform.startswith("win"):
        base = os.environ.get("LOCALAPPDATA") or str(Path.home() / "AppData" / "Local")
        return Path(base) / "WhalePet"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / "WhalePet"
    base = os.environ.get("XDG_DATA_HOME") or str(Path.home() / ".local" / "share")
    return Path(base) / "whale-pet"


HOME = default_home()
STATE_DIR = HOME / "state"
LOG_DIR = HOME / "logs"
DOWNLOADS_DIR = HOME / "downloads"
VENVS_DIR = HOME / "venvs"
SETUP_FILE = STATE_DIR / "setup.json"
PROGRESS_FILE = STATE_DIR / "progress.json"


def _now() -> float:
    return time.time()


def _iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def read_json(path: Path, default: Any = None) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def write_json(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}.{secrets.token_hex(2)}")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def setup_state() -> dict[str, Any]:
    st = read_json(SETUP_FILE, {})
    if not isinstance(st, dict):
        st = {}
    st.setdefault("schemaVersion", 1)
    st.setdefault("active", None)
    st.setdefault("previous", None)
    st.setdefault("assets", None)
    st.setdefault("previousAssets", None)
    st.setdefault("history", [])
    return st


def progress(phase: str, percent: int, message: str, **extra: Any) -> None:
    try:
        write_json(PROGRESS_FILE, {"phase": phase, "percent": max(0, min(100, int(percent))), "message": message, "updatedAt": _now(), "iso": _iso(), **extra})
    except Exception:
        pass
    if not quiet_mode:
        print(f"[{phase} {max(0, min(100, int(percent))):3d}%] {message}", flush=True)


def load_manifest() -> dict[str, Any]:
    m = read_json(MANIFEST_FILE)
    if not isinstance(m, dict) or m.get("manifestVersion") != 1:
        raise RuntimeError(f"依赖清单缺失或格式不对：{MANIFEST_FILE}")
    return m


def package_version() -> str:
    pj = read_json(PKG_ROOT / "package.json", {}) or {}
    return str(pj.get("version") or "0.0.0")


def asset_entry(manifest: dict[str, Any]) -> dict[str, Any]:
    for d in manifest.get("githubDependencies") or []:
        if isinstance(d, dict) and d.get("id") == "animation-pack":
            return d
    raise RuntimeError("依赖清单缺少 animation-pack")


# --------------------------------------------------------------------------- preflight
def _total_ram_mb() -> int | None:
    try:
        if sys.platform.startswith("win"):
            import ctypes

            class _MemStatus(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong), ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong), ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong), ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong), ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

            m = _MemStatus()
            m.dwLength = ctypes.sizeof(_MemStatus)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(m)):
                return int(m.ullTotalPhys // (1024 * 1024))
        elif sys.platform == "darwin":
            out = subprocess.run(["sysctl", "-n", "hw.memsize"], capture_output=True, text=True, timeout=5)
            return int(int(out.stdout.strip()) // (1024 * 1024))
        else:
            for line in Path("/proc/meminfo").read_text().splitlines():
                if line.startswith("MemTotal:"):
                    return int(int(line.split()[1]) // 1024)
    except Exception:
        return None
    return None


def _net_probe(url: str, timeout: float = 8.0) -> tuple[bool, str]:
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "WhalePet-Setup/1.0 (+https://github.com/MengXingXiaoMing/dsh-whale-pet)", "Range": "bytes=0-0"})
        with urllib.request.urlopen(req, timeout=timeout) as r:
            try:
                r.read(1)
            except Exception:
                pass
            code = int(getattr(r, "status", 200))
            return code in (200, 206), f"HTTP {code}"
    except Exception as exc:  # noqa: BLE001
        return False, f"{type(exc).__name__}: {str(exc)[:110]}"


def preflight(manifest: dict[str, Any] | None = None, *, want_voice: bool = False, want_assets: bool = True, check_network: bool = False) -> dict[str, Any]:
    manifest = manifest or load_manifest()
    checks: list[dict[str, Any]] = []

    def add(cid: str, label: str, status: str, detail: str, fix: str = "", required: bool = True) -> None:
        checks.append({"id": cid, "label": label, "status": status, "detail": detail, "fix": fix, "required": required})

    v = sys.version_info
    py_ok = (3, 10) <= (v.major, v.minor) < (3, 14)
    add("python", "Python 版本", "ok" if py_ok else "fail", f"{v.major}.{v.minor}.{v.micro}（{sys.executable}）", "请安装 Python 3.10–3.13（推荐 3.11 或 3.12），再重新运行安装。当前版本过旧或过新都可能没有预编译轮子。" if not py_ok else "")
    try:
        import venv  # noqa: F401
        import ensurepip  # noqa: F401
        add("venv", "标准库 venv / pip 种子", "ok", "可用，会在独立目录创建虚拟环境")
    except Exception as exc:  # noqa: BLE001
        add("venv", "标准库 venv / pip 种子", "fail", f"缺少 venv 或 ensurepip：{type(exc).__name__}", "Debian/Ubuntu 可安装 python3-venv；Windows 请使用 python.org 官方安装包并勾选 pip。")
    plat_ok = sys.platform.startswith(("win", "linux", "darwin"))
    add("platform", "操作系统", "ok" if plat_ok else "warn", f"{platform.system()} {platform.release()} · {platform.machine()}", "非 Windows/macOS/Linux 平台未做完整测试，可尝试但可能缺少 PyQt6 轮子。", required=False)
    # 数据目录可写
    try:
        HOME.mkdir(parents=True, exist_ok=True)
        probe = STATE_DIR / f".probe-{os.getpid()}"
        probe.parent.mkdir(parents=True, exist_ok=True)
        probe.write_text("ok", encoding="utf-8")
        probe.unlink(missing_ok=True)
        add("home", "鲸鲸数据目录可写", "ok", str(HOME))
    except Exception as exc:  # noqa: BLE001
        add("home", "鲸鲸数据目录可写", "fail", f"{type(exc).__name__}: {str(exc)[:120]}", "请检查磁盘权限，或设置环境变量 WHALE_PET_HOME 指向可写目录。")
    # 磁盘空间
    need_mb = int(manifest.get("support", {}).get("diskFreeMb", {}).get("core", 1800))
    if want_voice:
        need_mb += int(manifest.get("support", {}).get("diskFreeMb", {}).get("voice", 800))
    if want_assets:
        need_mb += int(manifest.get("support", {}).get("diskFreeMb", {}).get("assets", 1600))
    try:
        probe_dir = HOME if HOME.exists() else HOME.parent
        free_b = shutil.disk_usage(str(probe_dir)).free
        free_mb = int(free_b // (1024 * 1024))
        add("disk", "磁盘剩余空间", "ok" if free_mb >= need_mb else "fail", f"可用 {free_mb} MB，本次约需 {need_mb} MB（含下载/暂存/旧版回滚余量）", f"请清理出至少 {need_mb} MB 空间，或只安装核心（--no-assets / 不装语音扩展）后再试。")
    except Exception as exc:  # noqa: BLE001
        add("disk", "磁盘剩余空间", "fail", f"无法读取磁盘信息：{type(exc).__name__}: {str(exc)[:100]}", "检查 WHALE_PET_HOME 所在磁盘是否可用。")
    # 内存只警告
    ram = _total_ram_mb()
    warn_ram = int(manifest.get("support", {}).get("ramWarnMb", 2048))
    if ram is None:
        add("ram", "内存", "warn", "无法读取内存大小，仅提醒：建议 2 GB 以上可用内存。", "", required=False)
    else:
        add("ram", "内存", "ok" if ram >= warn_ram else "warn", f"总内存约 {ram} MB" + ("" if ram >= warn_ram else f"（低于建议的 {warn_ram} MB，可能较卡但不阻止安装）"), "", required=False)
    # 清单与素材
    try:
        py = manifest.get("python") or {}
        core = py.get("core") or []
        add("manifest", "依赖清单", "ok" if core else "fail", f"核心 Python 包 {len(core)} 个；可选扩展 {', '.join((py.get('extras') or {}).keys()) or '无'}；GitHub 素材依赖 {len(manifest.get('githubDependencies') or [])} 个")
        if want_assets:
            a = asset_entry(manifest)
            sha_ok = isinstance(a.get("sha256"), str) and len(a["sha256"]) == 64 and all(c in "0123456789abcdef" for c in a["sha256"])
            size_ok = isinstance(a.get("size"), int) and a["size"] > 0
            url_ok = isinstance(a.get("url"), str) and a["url"].startswith("https://github.com/")
            add("asset-manifest", "动画素材包清单（SHA-256 / 大小 / GitHub 来源）", "ok" if (sha_ok and size_ok and url_ok) else "fail", f"v{a.get('version')} · {a.get('size')} 字节 · {a.get('tracks')} 轨/{a.get('frames')} 帧 · sha256={'已固定' if sha_ok else '未固定/占位'}", "素材包清单尚未固定（开发版或未发布）；请使用正式 Release 版本，或在配置中关闭素材包后仅安装核心（不推荐：桌宠动画会缺失）。")
    except Exception as exc:  # noqa: BLE001
        add("manifest", "依赖清单", "fail", f"{type(exc).__name__}: {exc}")
    if check_network:
        ok, detail = _net_probe(str((manifest.get("python") or {}).get("indexUrl") or "https://pypi.org/simple/"))
        add("network-pypi", "PyPI 网络连通性", "ok" if ok else "fail", detail, "请检查网络、代理或稍后重试；安装器不会绕过网络限制强行安装。")
        if want_assets:
            try:
                url = asset_entry(manifest)["url"]
                ok2, detail2 = _net_probe(url, timeout=12)
                add("network-assets", "GitHub Release 素材包可达性", "ok" if ok2 else "fail", detail2, "如果 GitHub 下载不了，可稍后再试或检查网络代理；不会从其它不明来源下载素材。")
            except Exception as exc:  # noqa: BLE001
                add("network-assets", "GitHub Release 素材包可达性", "fail", str(exc)[:120])
    fails = [c for c in checks if c["status"] == "fail" and c.get("required", True)]
    warns = [c for c in checks if c["status"] == "warn"]
    return {"ok": not fails, "python": sys.version.split()[0], "platform": platform.platform(), "home": str(HOME), "packageVersion": package_version(), "wantVoice": bool(want_voice), "wantAssets": bool(want_assets), "checks": checks, "failed": len(fails), "warnings": len(warns)}


def print_preflight(result: dict[str, Any]) -> None:
    print(f"鲸鲸自检报告 · 数据目录：{result['home']} · Python {result['python']} · 包版本 {result['packageVersion']}")
    icon = {"ok": "✓", "warn": "!", "fail": "✗"}
    for c in result["checks"]:
        print(f"  {icon.get(c['status'], '-')} {c['label']}：{c['detail']}")
        if c["status"] != "ok" and c.get("fix"):
            print(f"      → {c['fix']}")
    print("结论：" + ("通过，可以安装/运行。" if result["ok"] else f"未通过（{result['failed']} 项必须先解决），不会继续安装，也不会改动系统或旧版本。"))
    if result.get("warnings"):
        print(f"提醒：{result['warnings']} 项警告，不影响安装但建议看一眼。")


# --------------------------------------------------------------------------- python packages
def _venv_python(venv_dir: Path) -> Path:
    return venv_dir / ("Scripts/python.exe" if sys.platform.startswith("win") else "bin/python")


def _run_logged(cmd: list[str], log_path: Path, env_extra: dict[str, str], timeout: int, phase: str, start_pct: int, end_pct: int, label: str) -> int:
    log_path.parent.mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.update(env_extra)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    with log_path.open("ab") as log:
        log.write(f"\n$ {' '.join(cmd)}\n".encode("utf-8", "replace"))
        log.flush()
        try:
            proc = subprocess.Popen(cmd, stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, env=env)
        except Exception as exc:  # noqa: BLE001
            log.write(f"启动失败：{type(exc).__name__}: {exc}\n".encode("utf-8", "replace"))
            return 127
        t0 = time.time()
        last_update = 0.0
        while True:
            rc = proc.poll()
            now = time.time()
            if rc is not None:
                return rc
            if now - t0 > timeout:
                try:
                    proc.kill()
                except Exception:
                    pass
                log.write(f"\n超时（{timeout}s），已终止。\n".encode("utf-8", "replace"))
                return 124
            if now - last_update >= 3:
                last_update = now
                elapsed = int(now - t0)
                pct = start_pct + min(end_pct - start_pct - 1, int((end_pct - start_pct - 1) * (elapsed / max(1, min(timeout, 120)))))
                progress(phase, pct, f"{label}… 已用 {elapsed} 秒（日志：{log_path.name}）")
            time.sleep(0.35)


def _requirements(manifest: dict[str, Any], want_voice: bool) -> list[dict[str, Any]]:
    py = manifest.get("python") or {}
    reqs = list(py.get("core") or [])
    if want_voice:
        reqs += list((py.get("extras") or {}).get("voice") or [])
    return reqs


def _verify_interpreter(venv_py: Path, reqs: list[dict[str, Any]], log_path: Path) -> dict[str, Any]:
    code = r"""
import importlib, importlib.metadata as md, json, sys
mods = {'PyQt6':'PyQt6.QtWidgets','Pillow':'PIL.Image','requests':'requests','numpy':'numpy','PyYAML':'yaml','edge-tts':'edge_tts','faster-whisper':'faster_whisper','onnxruntime':'onnxruntime','pypinyin':'pypinyin'}
names = sys.argv[1:]
out = {}
for n in names:
    try:
        importlib.import_module(mods.get(n, n))
        try: ver = md.version(n)
        except Exception: ver = 'ok'
        out[n] = {'ok': True, 'version': ver}
    except Exception as e:
        out[n] = {'ok': False, 'error': f'{type(e).__name__}: {e}'[:200]}
print('WHALE_VERIFY_JSON=' + json.dumps({'ok': all(v['ok'] for v in out.values()), 'modules': out}, ensure_ascii=False))
"""
    names = [r["name"] for r in reqs]
    try:
        r = subprocess.run([str(venv_py), "-c", code, *names], capture_output=True, text=True, timeout=120, encoding="utf-8", errors="replace")
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"{type(exc).__name__}: {exc}", "modules": {}}
    line = next((ln for ln in (r.stdout or "").splitlines() if ln.startswith("WHALE_VERIFY_JSON=")), "")
    if not line:
        return {"ok": False, "error": (r.stderr or r.stdout or "没有验证输出")[-400:], "modules": {}}
    try:
        return json.loads(line.split("=", 1)[1])
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": str(exc), "modules": {}}


# --------------------------------------------------------------------------- assets
def _sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        while True:
            chunk = f.read(1024 * 1024)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _expected_frames(manifest_data: dict[str, Any], assets_dir: Path) -> tuple[int, int, list[str]]:
    """按 assets/manifest.json 校验（防缺失/半截素材）。返回 (应有帧数, 实际找到帧数, 示例缺失)。"""
    tracks = manifest_data.get("tracks") or []
    missing: list[str] = []
    found = 0
    total = 0
    for t in tracks:
        tid, cat = str(t.get("id")), str(t.get("category"))
        pattern = str(t.get("framePattern") or "assets/{category}/{id}/{id}_{index:02d}.png")
        try:
            n = int(t.get("frames") or 0)
        except Exception:
            n = 0
        total += n
        for i in range(n):
            rel = pattern.format(category=cat, id=tid, index=i)
            # manifest 里的路径形如 assets/<category>/<id>/<file>，实际目录由调用方指定
            if rel.startswith("assets/"):
                rel = rel[len("assets/"):]
            p = assets_dir / rel
            if p.is_file() and p.stat().st_size > 0:
                found += 1
            elif len(missing) < 5:
                missing.append(f"{cat}/{tid}/{p.name}")
    return total, found, missing


def verify_assets_dir(assets_dir: Path, manifest: dict[str, Any], *, check_frames: bool = True) -> dict[str, Any]:
    asset = asset_entry(manifest)
    pack_file = assets_dir / ".pack.json"
    pack = read_json(pack_file)
    if not isinstance(pack, dict):
        return {"ok": False, "error": "缺少 .pack.json（素材包未安装或不是由安装器解压的）"}
    if str(asset.get("sha256")) not in ("", "TO_BE_FILLED") and pack.get("sha256") != asset.get("sha256"):
        return {"ok": False, "error": f"素材包版本/校验不符（已装 {str(pack.get('sha256'))[:12]}…，清单要求 {str(asset.get('sha256'))[:12]}…）"}
    if str(pack.get("version")) != str(asset.get("version")):
        return {"ok": False, "error": f"素材包版本不符（已装 {pack.get('version')}，清单要求 {asset.get('version')}）"}
    pm = read_json(assets_dir / "manifest.json")
    if not isinstance(pm, dict) or not isinstance(pm.get("tracks"), list):
        return {"ok": False, "error": "素材包里缺少有效的 manifest.json"}
    tracks = len(pm.get("tracks") or [])
    frames_declared = int((pm.get("spec") or {}).get("totalFrames") or sum(int(t.get("frames") or 0) for t in pm.get("tracks") or []))
    if frames_declared != int(asset.get("frames") or frames_declared) or tracks != int(asset.get("tracks") or tracks):
        return {"ok": False, "error": f"素材包轨道/帧数不符（manifest: {tracks}轨/{frames_declared}帧，清单: {asset.get('tracks')}轨/{asset.get('frames')}帧）"}
    if check_frames:
        total, found, missing = _expected_frames(pm, assets_dir)
        if found != total:
            return {"ok": False, "error": f"素材帧不完整：找到 {found}/{total}，例如缺少 {', '.join(missing[:3])}"}
        return {"ok": True, "tracks": tracks, "frames": found, "sha256": pack.get("sha256"), "version": pack.get("version")}
    return {"ok": True, "tracks": tracks, "frames": frames_declared, "sha256": pack.get("sha256"), "version": pack.get("version")}


def _safe_extract_tar(archive: Path, dest: Path, *, max_file_bytes: int = 4 * 1024 * 1024 * 1024, max_total_bytes: int = 8 * 1024 * 1024 * 1024, max_members: int = 20000) -> None:
    """只允许普通文件与目录，拒绝绝对路径/穿越/链接/设备文件，并限制总大小与数量。"""
    dest.mkdir(parents=True, exist_ok=False)
    total = 0
    count = 0
    seen: set[str] = set()
    with tarfile.open(archive, "r:*") as tf:
        for m in tf.getmembers():
            count += 1
            if count > max_members:
                raise RuntimeError(f"素材压缩包条目过多（>{max_members}），已拒绝解压")
            name = m.name.replace("\\", "/")
            if name.startswith("./"):
                name = name[2:]
            if not name or name in (".", "./"):
                continue
            parts = [p for p in name.split("/") if p]
            if name.startswith("/") or any(p in ("..", "") for p in parts) or any(":" in p for p in parts):
                raise RuntimeError(f"素材压缩包含非法路径：{m.name[:120]}")
            # 只允许顶部 manifest.json 或指定分类目录
            if parts[0] != "manifest.json" and parts[0] not in ASSET_CATEGORIES:
                raise RuntimeError(f"素材压缩包含未知顶层内容：{parts[0][:80]}")
            if not (m.isfile() or m.isdir()):
                raise RuntimeError(f"素材压缩包含链接/特殊文件，已拒绝：{m.name[:120]}")
            if m.size < 0 or m.size > max_file_bytes:
                raise RuntimeError(f"素材压缩包含异常大小的文件：{m.name[:80]}")
            target = dest.joinpath(*parts)
            if m.isdir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            total += m.size
            if total > max_total_bytes:
                raise RuntimeError("素材压缩包解压后过大，已中止（磁盘保护）")
            if name in seen:
                raise RuntimeError(f"素材压缩包含重复文件：{name[:100]}")
            seen.add(name)
            target.parent.mkdir(parents=True, exist_ok=True)
            src = tf.extractfile(m)
            if src is None:
                raise RuntimeError(f"无法读取压缩包内文件：{name[:100]}")
            with target.open("wb") as out:
                shutil.copyfileobj(src, out, length=1024 * 1024)


def ensure_assets(manifest: dict[str, Any], asset_state_prev: dict[str, Any] | None, *, progress_base: int = 80) -> dict[str, Any]:
    asset = asset_entry(manifest)
    sha_expected = str(asset.get("sha256") or "")
    if not (len(sha_expected) == 64 and all(c in "0123456789abcdef" for c in sha_expected)) or int(asset.get("size") or 0) <= 0:
        raise RuntimeError("素材包清单未固定（sha256/size 缺失）；拒绝下载未校验的素材")
    assets_dir = HOME / "assets"
    cur = verify_assets_dir(assets_dir, manifest)
    if cur.get("ok"):
        progress("assets", progress_base + 15, f"动画素材包已是清单要求的 v{asset.get('version')}，跳过下载")
        return {**cur, "dir": str(assets_dir), "reused": True}
    DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)
    archive_name = str(asset["url"]).rsplit("/", 1)[-1]
    part = DOWNLOADS_DIR / (archive_name + ".part")
    final = DOWNLOADS_DIR / archive_name
    expected_size = int(asset["size"])
    progress("assets", progress_base, f"下载动画素材包 {archive_name}（约 {expected_size / 1024 / 1024:.0f} MB，来自 GitHub Release）…")
    req = urllib.request.Request(str(asset["url"]), headers={"User-Agent": "WhalePet-Setup/1.0 (+https://github.com/MengXingXiaoMing/dsh-whale-pet)"})
    h = hashlib.sha256()
    got = 0
    t0 = time.time()
    last = 0.0
    try:
        with urllib.request.urlopen(req, timeout=45) as resp, part.open("wb") as out:
            clen = resp.headers.get("Content-Length")
            if clen and clen.isdigit() and int(clen) > expected_size * 1.02 + 1024:
                raise RuntimeError(f"服务器返回文件大小 {clen} 与清单 {expected_size} 不符，已取消")
            while True:
                chunk = resp.read(1024 * 1024)
                if not chunk:
                    break
                got += len(chunk)
                if got > expected_size * 1.02 + 1024:
                    raise RuntimeError("下载内容超过清单大小，已中止")
                out.write(chunk)
                h.update(chunk)
                now = time.time()
                if now - last >= 1.0:
                    last = now
                    pct = progress_base + min(38, int(38 * got / max(1, expected_size)))
                    speed = got / max(0.1, now - t0) / 1024 / 1024
                    progress("assets", pct, f"下载动画素材包… {got / 1024 / 1024:.1f}/{expected_size / 1024 / 1024:.1f} MB（{speed:.1f} MB/s）")
        if got != expected_size:
            raise RuntimeError(f"下载大小不符：收到 {got} 字节，清单要求 {expected_size} 字节（已保留旧版本，不会使用半截文件）")
        sha_got = h.hexdigest()
        if sha_got != sha_expected:
            raise RuntimeError(f"SHA-256 校验失败：收到 {sha_got[:16]}…，清单要求 {sha_expected[:16]}…（文件已丢弃）")
        os.replace(part, final)
    except Exception:
        try:
            part.unlink(missing_ok=True)
        except Exception:
            pass
        raise
    progress("assets", progress_base + 40, "校验通过，安全解压动画素材包…")
    stage = HOME / f"assets.stage-{secrets.token_hex(4)}"
    backup = HOME / "assets.prev"
    old_pack = read_json(assets_dir / ".pack.json") if assets_dir.exists() else None
    try:
        _safe_extract_tar(final, stage)
        # 解压结构应为 manifest.json + A_core...；写成 .pack.json 再整体验证
        write_json(stage / ".pack.json", {"schemaVersion": 1, "id": "animation-pack", "version": str(asset.get("version")), "sha256": sha_got, "size": got, "source": str(asset.get("url")), "installedAt": _now(), "fromArchive": archive_name})
        mv = read_json(stage / "manifest.json")
        if not isinstance(mv, dict):
            raise RuntimeError("素材包缺少 manifest.json")
        # 在解压暂存目录里校验全部帧与清单（不碰旧素材）
        okv = verify_assets_dir(stage, manifest)
        if not okv.get("ok"):
            raise RuntimeError("素材包解压后校验失败：" + str(okv.get("error")))
        # 原子替换（保留上一版用于回滚）
        if assets_dir.exists():
            if backup.exists():
                shutil.rmtree(backup, ignore_errors=True)
            os.replace(assets_dir, backup)
        os.replace(stage, assets_dir)
    except Exception:
        shutil.rmtree(stage, ignore_errors=True)
        raise
    finally:
        pass
    try:
        final.unlink(missing_ok=True)
    except Exception:
        pass
    prev_meta = dict(old_pack) if isinstance(old_pack, dict) else None
    if prev_meta is not None:
        prev_meta["dir"] = str(backup)
    return {"ok": True, "sha256": sha_got, "version": str(asset.get("version")), "dir": str(assets_dir), "tracks": int(asset.get("tracks") or 0), "frames": int(asset.get("frames") or 0), "size": got, "source": str(asset.get("url")), "reused": False, "previousAssets": prev_meta}


# --------------------------------------------------------------------------- commands
def _log_tail(path: Path, n: int = 14) -> str:
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
        return "\n".join(lines[-n:])
    except Exception:
        return "（日志不可读）"


def cmd_install(args: argparse.Namespace) -> int:
    global quiet_mode
    quiet_mode = bool(getattr(args, "auto", False))
    manifest = load_manifest()
    want_voice = bool(getattr(args, "with_voice", False))
    want_assets = not bool(getattr(args, "no_assets", False))
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    lock = STATE_DIR / "install.lock"
    try:
        if lock.exists():
            age = _now() - lock.stat().st_mtime
            if age > 3600:
                lock.unlink(missing_ok=True)
            else:
                print("另一个鲸鲸安装进程正在运行，请稍候再试。", flush=True)
                return 3
        fd = os.open(str(lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        os.write(fd, json.dumps({"pid": os.getpid(), "startedAt": _now()}).encode())
        os.close(fd)
    except FileExistsError:
        print("另一个鲸鲸安装进程正在运行，请稍候再试。", flush=True)
        return 3
    try:
        progress("preflight", 2, "正在做安装前自检…")
        pf = preflight(manifest, want_voice=want_voice, want_assets=want_assets, check_network=True)
        if not pf["ok"]:
            progress("blocked", 0, "自检未通过，没有安装任何东西（没有改动旧版本和系统）。", failed=pf["failed"])
            if quiet_mode:
                write_json(STATE_DIR / "last-error.json", {"at": _iso(), "stage": "preflight", "message": "自检未通过", "checks": [c for c in pf["checks"] if c["status"] == "fail"]})
            print_preflight(pf)
            return 2
        run_id = "v-" + time.strftime("%Y%m%d-%H%M%S") + "-" + secrets.token_hex(2)
        log_path = LOG_DIR / f"install-{run_id}.log"
        state_before = setup_state()
        reqs = _requirements(manifest, want_voice)
        venv_dir = VENVS_DIR / run_id
        progress("venv", 5, f"创建隔离虚拟环境 {venv_dir}（不碰系统 Python）…", runId=run_id)
        rc = _run_logged([sys.executable, "-m", "venv", str(venv_dir)], log_path, {"PIP_REQUIRE_VIRTUALENV": "1"}, 180, "venv", 5, 15, "创建独立虚拟环境")
        if rc != 0:
            raise RuntimeError(f"创建虚拟环境失败（退出码 {rc}）：\n{_log_tail(log_path)}")
        venv_py = _venv_python(venv_dir)
        if not venv_py.is_file():
            raise RuntimeError("虚拟环境创建后没有找到 Python 解释器")
        req_lines = [f"{r['name']}{r.get('spec', '')}" for r in reqs]
        req_file = LOG_DIR / f"requirements-{run_id}.txt"
        req_file.write_text("\n".join(req_lines) + "\n", encoding="utf-8")
        index_url = str((manifest.get("python") or {}).get("indexUrl") or "https://pypi.org/simple")
        env_extra = {"PIP_REQUIRE_VIRTUALENV": "1", "PIP_NO_INPUT": "1", "PIP_DISABLE_PIP_VERSION_CHECK": "1", "PIP_NO_COLOR": "1"}
        # 自带的旧 pip（例如 Python 3.12 的 23.2.1）解析现代 PyQt6 依赖会卡在回溯；
        # 先在隔离 venv 里升级 pip 自身（仍是官方预编译 wheel），再装依赖。
        try:
            pv = subprocess.run([str(venv_py), "-m", "pip", "--version"], capture_output=True, text=True, timeout=20, encoding="utf-8", errors="replace")
            m = re.search(r"\bpip\s+(\d+)\.(\d+)", (pv.stdout or "") + (pv.stderr or ""))
            needs_upgrade = bool(m and (int(m.group(1)) < 24))
        except Exception:
            needs_upgrade = True
        if needs_upgrade:
            progress("pip", 15, "隔离环境自带的 pip 较旧，先升级 venv 内的 pip（不改系统）…", runId=run_id)
            rc = _run_logged([str(venv_py), "-m", "pip", "install", "--disable-pip-version-check", "--no-cache-dir", "--no-input", "--only-binary=:all:", "--timeout", "30", "--retries", "2", "--progress-bar", "off", "--index-url", index_url, "--upgrade", "pip"], log_path, env_extra, 240, "pip-upgrade", 15, 18, "升级隔离环境里的 pip")
            if rc != 0:
                raise RuntimeError(f"升级独立虚拟环境里的 pip 失败（退出码 {rc}），尚未改动任何系统环境或旧版本。\n{_log_tail(log_path)}")
        cmd = [str(venv_py), "-m", "pip", "install", "--disable-pip-version-check", "--no-cache-dir", "--no-input", "--only-binary=:all:", "--timeout", "30", "--retries", "2", "--progress-bar", "off", "--index-url", index_url, "-r", str(req_file)]
        progress("pip", 16, f"安装 {len(reqs)} 个预编译依赖（仅官方 PyPI wheel，不运行源码构建脚本）…", runId=run_id)
        rc = _run_logged(cmd, log_path, env_extra, 1500, "pip", 16, 72, "下载并安装预编译 Python 依赖")
        if rc != 0:
            hint = ""
            if rc == 124:
                hint = "\n（下载超时：可检查网络后再次运行安装；旧版本没有被改动。）"
            raise RuntimeError(f"pip 安装失败（退出码 {rc}）。为保证安全不会回退到源码编译，也不会装进系统 Python。{hint}\n日志末尾：\n{_log_tail(log_path)}")
        progress("verify", 73, "验证新环境里的模块能否导入…", runId=run_id)
        ver = _verify_interpreter(venv_py, reqs, log_path)
        if not ver.get("ok"):
            bad = {k: v for k, v in (ver.get("modules") or {}).items() if not v.get("ok")}
            raise RuntimeError("新环境模块自检失败：" + (json.dumps(bad, ensure_ascii=False)[:500] if bad else str(ver.get("error"))[:500]))
        packages = {k: v.get("version") for k, v in (ver.get("modules") or {}).items() if v.get("ok")}
        extras = ["voice"] if want_voice else []
        new_active = {"venvId": run_id, "venvDir": str(venv_dir), "venvPython": str(venv_py), "basePython": sys.executable, "pythonVersion": sys.version.split()[0], "extras": extras, "packages": packages, "verified": True, "installedAt": _now(), "logFile": str(log_path)}
        assets_result = None
        if want_assets:
            assets_result = ensure_assets(manifest, state_before.get("assets"), progress_base=80)
        # 提交（原子写）
        progress("commit", 96, "写入安装状态（保留旧版本以便回滚）…", runId=run_id)
        st = setup_state()
        prev_active = st.get("active") if isinstance(st.get("active"), dict) else None
        if prev_active:
            st["previous"] = prev_active
        st["active"] = new_active
        st["packageVersion"] = package_version()
        st["status"] = "ready"
        st["updatedAt"] = _iso()
        st["lastRunId"] = run_id
        st["lastError"] = None
        if assets_result and assets_result.get("ok"):
            st["assets"] = {k: assets_result.get(k) for k in ("version", "sha256", "dir", "tracks", "frames", "size", "source")}
            st["assets"]["verified"] = True
            st["assets"]["installedAt"] = _now()
            if assets_result.get("previousAssets"):
                st["previousAssets"] = assets_result["previousAssets"]
        st["history"] = (list(st.get("history") or []) + [{"at": _iso(), "action": "install", "venvId": run_id, "extras": extras, "assetsVersion": (st.get("assets") or {}).get("version"), "packageVersion": package_version()}])[-12:]
        write_json(SETUP_FILE, st)
        # 清理：只保留当前与上一版 venv
        keep = {run_id}
        if isinstance(st.get("previous"), dict):
            keep.add(str(st["previous"].get("venvId") or ""))
        try:
            for d in VENVS_DIR.iterdir():
                if d.is_dir() and d.name not in keep:
                    shutil.rmtree(d, ignore_errors=True)
        except Exception:
            pass
        progress("done", 100, f"安装完成！核心环境 {run_id}，素材包 {'已就绪' if (st.get('assets') or {}).get('verified') else '未安装'}。", runId=run_id)
        if quiet_mode:
            print(f"whale install done: {run_id} assets={(st.get('assets') or {}).get('version')} extras={extras}", flush=True)
        return 0
    except Exception as exc:  # noqa: BLE001
        msg = str(exc)
        try:
            write_json(STATE_DIR / "last-error.json", {"at": _iso(), "stage": "install", "message": msg[:2000]})
            cur = setup_state()
            cur["lastError"] = {"at": _iso(), "message": msg[:1000]}
            # 保留旧的 active/previous/assets，不破坏上一版可用状态
            write_json(SETUP_FILE, cur)
        except Exception:
            pass
        progress("error", 0, "安装失败，已保留上一版（如有）：" + msg.splitlines()[0][:220])
        print("安装失败（旧版本与用户数据均未改动）：\n" + msg[:2600], flush=True)
        return 1
    finally:
        try:
            lock.unlink(missing_ok=True)
        except Exception:
            pass


def cmd_status(_args: argparse.Namespace) -> int:
    manifest = load_manifest()
    st = setup_state()
    act = st.get("active") if isinstance(st.get("active"), dict) else None
    prog = read_json(PROGRESS_FILE, {})
    assets = verify_assets_dir(HOME / "assets", manifest) if (HOME / "assets").exists() else {"ok": False, "error": "未安装"}
    ready = bool(act and act.get("verified") and Path(str(act.get("venvPython") or "")).is_file() and assets.get("ok"))
    out = {"ok": ready, "home": str(HOME), "packageVersion": package_version(), "active": act, "previous": st.get("previous"), "assets": assets, "progress": prog, "lastError": st.get("lastError"), "stateFile": str(SETUP_FILE)}
    if getattr(_args, "json", False):
        print(json.dumps(out, ensure_ascii=False, indent=2))
    else:
        print(f"鲸鲸运行环境状态：{'✓ 就绪' if ready else '未就绪'}（数据目录：{HOME}）")
        if act:
            print(f"  环境：{act.get('venvId')} · Python {act.get('pythonVersion')} · 额外组件：{', '.join(act.get('extras') or []) or '无'} · 已装包 {len(act.get('packages') or {})} 个")
        if assets.get("ok"):
            print(f"  动画素材：v{assets.get('version')} · {assets.get('tracks')} 轨 / {assets.get('frames')} 帧 · SHA-256 校验通过")
        else:
            print(f"  动画素材：未就绪（{assets.get('error')}）")
        if prog:
            print(f"  最近进度：[{prog.get('phase')}] {prog.get('percent')}% · {prog.get('message')}")
        if st.get("lastError"):
            print(f"  上次错误：{str(st['lastError'].get('message'))[:240]}")
        if not ready:
            print("  下一步：运行 `node installer/cli.mjs doctor` 查看自检，或 `node installer/cli.mjs install` 安装。")
    return 0 if ready else 1


def cmd_verify(_args: argparse.Namespace) -> int:
    manifest = load_manifest()
    st = setup_state()
    act = st.get("active") if isinstance(st.get("active"), dict) else None
    if not act:
        print("还没有安装环境。")
        return 2
    venv_py = Path(str(act.get("venvPython") or ""))
    if not venv_py.is_file():
        print(f"✗ 找不到当前环境的 Python：{venv_py}")
        return 2
    reqs = _requirements(manifest, "voice" in (act.get("extras") or []))
    ver = _verify_interpreter(venv_py, reqs, LOG_DIR / "verify.log")
    assets = verify_assets_dir(HOME / "assets", manifest)
    ok = bool(ver.get("ok") and assets.get("ok"))
    if getattr(_args, "json", False):
        print(json.dumps({"ok": ok, "modules": ver, "assets": assets}, ensure_ascii=False, indent=2))
    else:
        print(f"运行环境自检：{'✓ 通过' if ok else '✗ 未通过'}")
        for k, v in (ver.get("modules") or {}).items():
            print(f"  {'✓' if v.get('ok') else '✗'} {k} {v.get('version') or v.get('error') or ''}")
        print(f"  素材包：{'✓ ' + str(assets.get('tracks')) + '轨/' + str(assets.get('frames')) + '帧' if assets.get('ok') else '✗ ' + str(assets.get('error'))}")
    return 0 if ok else 1


def cmd_rollback(_args: argparse.Namespace) -> int:
    st = setup_state()
    prev = st.get("previous")
    if not isinstance(prev, dict) or not prev.get("venvPython") or not Path(str(prev.get("venvPython"))).is_file():
        print("没有可回滚的上一版运行环境（只保留最近一版）。")
        return 2
    cur = st.get("active")
    st["active"], st["previous"] = prev, cur
    # 如果存在上一版素材，也一并换回
    assets_dir = HOME / "assets"
    asset_prev = HOME / "assets.prev"
    if asset_prev.is_dir():
        tmp = HOME / f"assets.rbk-{secrets.token_hex(3)}"
        if assets_dir.exists():
            os.replace(assets_dir, tmp)
        os.replace(asset_prev, assets_dir)
        if tmp.exists():
            os.replace(tmp, asset_prev)
        if isinstance(st.get("previousAssets"), dict):
            cur_a = st.get("assets")
            st["assets"] = st.get("previousAssets")
            st["previousAssets"] = cur_a
    st["updatedAt"] = _iso()
    st["history"] = (list(st.get("history") or []) + [{"at": _iso(), "action": "rollback", "active": st["active"].get("venvId") if isinstance(st.get("active"), dict) else None}])[-12:]
    st["lastError"] = None
    write_json(SETUP_FILE, st)
    print(f"已回滚到上一版环境：{st['active'].get('venvId')}。用户数据未受影响；如需重启桌宠请重新加载插件或重启 DSH。")
    return 0


def cmd_preflight(args: argparse.Namespace) -> int:
    manifest = load_manifest()
    res = preflight(manifest, want_voice=bool(args.with_voice), want_assets=not bool(args.no_assets), check_network=bool(args.check_network))
    if getattr(args, "json", False):
        print(json.dumps(res, ensure_ascii=False, indent=2))
    else:
        print_preflight(res)
    return 0 if res["ok"] else 2


def cmd_config_info(_args: argparse.Namespace) -> int:
    manifest = load_manifest()
    py = manifest.get("python") or {}
    print(f"数据目录：{HOME}")
    print("核心 Python 依赖：")
    for r in py.get("core") or []:
        print(f"  - {r['name']}{r.get('spec', '')}：{r.get('why', '')}（PyPI: {r.get('source')}；上游: {r.get('upstream')}）")
    for name, items in (py.get("extras") or {}).items():
        print(f"可选扩展 [{name}]：")
        for r in items or []:
            print(f"  - {r['name']}{r.get('spec', '')}：{r.get('why', '')}（PyPI: {r.get('source')}；上游: {r.get('upstream')}）")
    print("GitHub 素材依赖：")
    for d in manifest.get("githubDependencies") or []:
        print(f"  - {d.get('id')} v{d.get('version')}：{d.get('url')}（{d.get('size')} 字节，sha256 {d.get('sha256')}）")
    print("提醒：")
    for line in py.get("optionalNotes") or []:
        print("  - " + line)
    return 0


quiet_mode = False


def main(argv: list[str] | None = None) -> int:
    global HOME, STATE_DIR, LOG_DIR, DOWNLOADS_DIR, VENVS_DIR, SETUP_FILE, PROGRESS_FILE
    ap = argparse.ArgumentParser(prog="whale_setup.py", description="鲸鲸（dsh-whale-pet）自检与安全安装器")
    ap.add_argument("--home", default="", help="覆盖数据目录（等价于环境变量 WHALE_PET_HOME）")
    sub = ap.add_subparsers(dest="cmd")
    p_inst = sub.add_parser("install", help="先自检，通过后安装独立 venv + 可选的动画素材包")
    p_inst.add_argument("--with-voice", action="store_true", help="同时安装可选语音扩展（faster-whisper / onnxruntime / pypinyin）")
    p_inst.add_argument("--no-assets", action="store_true", help="暂不下载动画素材包")
    p_inst.add_argument("--auto", action="store_true", help="自动模式（少输出）")
    sub.add_parser("preflight", help="只做自检，不安装任何东西").add_argument("--with-voice", action="store_true")
    sub.choices["preflight"].add_argument("--no-assets", action="store_true")
    sub.choices["preflight"].add_argument("--check-network", action="store_true")
    sub.choices["preflight"].add_argument("--json", action="store_true")
    sub.add_parser("status", help="查看安装状态").add_argument("--json", action="store_true")
    sub.add_parser("verify", help="验证当前环境模块与素材包").add_argument("--json", action="store_true")
    sub.add_parser("rollback", help="回滚到上一版运行环境/素材")
    sub.add_parser("config-info", help="列出依赖来源链接（不改任何东西）")
    args = ap.parse_args(argv)
    home_arg = str(getattr(args, "home", "") or "").strip()
    if not home_arg and len(argv or sys.argv[1:]) >= 2 and sys.argv[1] == "--home":
        home_arg = sys.argv[2]
    if home_arg:
        os.environ["WHALE_PET_HOME"] = home_arg
    HOME = default_home()
    STATE_DIR = HOME / "state"
    LOG_DIR = HOME / "logs"
    DOWNLOADS_DIR = HOME / "downloads"
    VENVS_DIR = HOME / "venvs"
    SETUP_FILE = STATE_DIR / "setup.json"
    PROGRESS_FILE = STATE_DIR / "progress.json"
    cmd = args.cmd or "status"
    if cmd == "preflight":
        return cmd_preflight(args)
    if cmd == "install":
        return cmd_install(args)
    if cmd == "status":
        return cmd_status(args)
    if cmd == "verify":
        return cmd_verify(args)
    if cmd == "rollback":
        return cmd_rollback(args)
    if cmd == "config-info":
        return cmd_config_info(args)
    ap.print_help()
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
