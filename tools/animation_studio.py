#!/usr/bin/env python
"""Local Animation Studio for 鲸鲸: gallery + transition designer.

Serves docs/studio on http://127.0.0.1:8791 and reads/writes the same
runtime/transitions.json that the live desktop pet hot-reloads.
"""
from __future__ import annotations

import argparse
import json
import mimetypes
import os
import sys
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from pet_core.transitions import load_policy, normalize_policy, save_policy  # noqa: E402

STUDIO_DIR = ROOT / "docs" / "studio"
MANIFEST_PATH = ROOT / "assets" / "manifest.json"
POLICY_PATH = ROOT / "runtime" / "transitions.json"

GESTURE_IDS = {"thinking", "working_type", "working_tool", "working_browser", "writing", "waiting_input"}

TRACK_LABELS: dict[str, str] = {
    "idle_breathe": "待机呼吸",
    "idle_blink": "轻轻眨眼",
    "sleep_breathe": "安睡呼吸",
    "sleep_zzz": "睡梦 Zzz",
    "thinking": "托腮思考",
    "working_type": "敲键盘打字",
    "working_tool": "举工具忙碌",
    "working_browser": "浏览小窗口",
    "writing": "认真写字",
    "waiting_input": "交叠双手等待",
    "celebrate": "完成庆祝",
    "error_curl": "出错蜷缩",
    "hover": "悬停歪头",
    "poke": "被戳一下",
    "double_click": "双击开心跳",
    "drag_start": "被拎起（旧带手素材）",
    "drag_hold": "无手悬浮拖拽",
    "drop": "放下落地",
    "right_click": "右键疑惑",
    "ignore_long": "被冷落了",
    "wake": "醒来",
    "swim_cycle": "划水",
    "blow_bubbles": "吐泡泡",
    "spin": "转圈（旧·已停用随机）",
    "belly_up": "翻肚皮",
    "peek_mouse": "偷看鼠标",
    "stretch": "伸懒腰",
    "scratch": "挠挠",
    "yawn": "打哈欠",
    "talk_to_self": "自言自语",
    "look_around": "左右看看",
    "chase_tail": "追尾巴（已停用随机）",
    "splash": "水花",
    "bounce_happy": "开心弹跳",
    "dance_spin": "转圈舞（旧·已停用随机）",
    "jump_high": "高高跳起",
    "tail_wag": "摇尾巴",
    "nod_yes": "点头",
    "shake_head": "摇头",
    "bow_thanks": "鞠躬道谢",
    "sing_song": "哼歌",
    "sigh": "叹气",
    "ear_twitch": "耳朵抖动",
    "giggle": "捂嘴偷笑",
    "drowsy": "犯困点头",
    "wave_hello": "挥手打招呼",
    "happy": "开心",
    "sleepy": "困倦",
    "angry": "生气",
    "surprised": "惊讶",
    "confused": "困惑",
    "proud": "得意",
    "sad": "难过",
    "excited": "兴奋",
    "shy": "害羞",
    "teary": "泪眼",
    "love": "喜欢",
    "dizzy": "晕乎乎",
    "wink": "眨眼卖萌",
    "appear": "登场",
    "disappear": "退场",
    "transition": "转身过渡（旧素材）",
    "rain": "雨天",
    "night": "夜晚",
    "hot": "炎热",
    "cold": "寒冷",
}

CATEGORY_META = {
    "A_core": {"name": "核心循环", "tag": "A", "hint": "呼吸、眨眼、睡眠"},
    "B_session": {"name": "会话状态", "tag": "B", "hint": "跟 DSH 会话动作同步"},
    "C_interaction": {"name": "交互响应", "tag": "C", "hint": "点击、悬停、拖拽"},
    "D_autonomous": {"name": "自主行为", "tag": "D", "hint": "空闲时的小动作"},
    "E_emotion": {"name": "情绪表演", "tag": "E", "hint": "整轨情绪替换"},
    "F_transition": {"name": "过渡", "tag": "F", "hint": "登场、退场与旧转场"},
    "G_environment": {"name": "环境反应", "tag": "G", "hint": "HA 传感器触发"},
}

CATEGORY_ORDER = ["A_core", "B_session", "C_interaction", "D_autonomous", "E_emotion", "F_transition", "G_environment"]


def build_state() -> dict[str, Any]:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    tracks: list[dict[str, Any]] = []
    for raw in manifest.get("tracks", []):
        tid = str(raw.get("id"))
        video = raw.get("video") or {}
        phases = raw.get("phases") if isinstance(raw.get("phases"), dict) else None
        is_phased = bool(phases and phases.get("mode") == "enter_loop_outro")
        phase_meta: list[dict[str, Any]] = []
        if is_phased:
            for key, label in (("enter", "开始"), ("loop", "循环中"), ("outro", "结束")):
                seg = phases.get(key) or {}
                pf = int(seg.get("frames") or 0)
                phase_meta.append({
                    "key": key,
                    "label": label,
                    "start": int(seg.get("start") or 0),
                    "frames": pf,
                    "sec": round(pf / float(raw.get("fps") or 24), 3),
                })
        frames = int(raw.get("frames") or len(raw.get("framePaths") or []))
        fps = int(raw.get("fps") or 24)
        flags: list[str] = []
        if tid in GESTURE_IDS:
            flags.append("三段式手势")
        if tid in ("spin", "dance_spin", "chase_tail"):
            flags.append("随机已停用")
        if tid == "drag_start":
            flags.append("旧素材·默认不播")
        if tid == "transition":
            flags.append("不再自动插入")
        if tid == "drag_hold":
            flags.append("三段式 · 无手悬浮")
        tracks.append(
            {
                "id": tid,
                "label": TRACK_LABELS.get(tid, tid),
                "category": raw.get("category"),
                "categoryName": raw.get("categoryName"),
                "description": raw.get("description") or "",
                "frames": frames,
                "fps": fps,
                "duration": round(frames / float(fps), 3),
                "loop": bool(raw.get("loop")),
                "priority": raw.get("priority", 0),
                "interruptible": bool(raw.get("interruptible", True)),
                "isGesture": tid in GESTURE_IDS,
                "isPhased": is_phased,
                "phases": phase_meta if is_phased else None,
                "phaseRaw": phases if is_phased else None,
                "flags": flags,
                "poster": f"/studio/webp/{tid}.webp",
                "frameUrlPattern": f"/assets/{raw.get('category')}/{tid}/{tid}_{{index:02d}}.png",
                "loopFrames": video.get("loopFrames"),
                "playDurationSec": video.get("playDurationSec"),
            }
        )
    order = {tid: i for i, tid in enumerate([t["id"] for t in tracks])}
    tracks.sort(key=lambda t: (CATEGORY_ORDER.index(t["category"]) if t["category"] in CATEGORY_ORDER else 99, order[t["id"]]))
    tracks_by_cat = {c: [t for t in tracks if t["category"] == c] for c in CATEGORY_ORDER}
    return {
        "summary": {
            "totalTracks": manifest.get("spec", {}).get("totalTracks", len(tracks)),
            "totalFrames": manifest.get("spec", {}).get("totalFrames", sum(t["frames"] for t in tracks)),
            "fps": manifest.get("spec", {}).get("fpsDefault", 24),
            "generatedAt": manifest.get("spec", {}).get("generatedAt"),
        },
        "categories": [
            {"id": c, **CATEGORY_META[c], "count": len(tracks_by_cat[c]), "frames": sum(t["frames"] for t in tracks_by_cat[c])}
            for c in CATEGORY_ORDER
        ],
        "tracks": tracks,
        "policy": load_policy(POLICY_PATH),
        "policyMeta": {
            "path": "runtime/transitions.json",
            "updatedAt": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(POLICY_PATH.stat().st_mtime)) if POLICY_PATH.exists() else "",
        },
        "defaults": {"gestureIds": sorted(GESTURE_IDS), "bridgeSuggestions": ["transition", "wake", "appear", "disappear"]},
    }


class StudioHandler(BaseHTTPRequestHandler):
    server_version = "WhaleStudio/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:  # quieter console
        sys.stderr.write("[studio] %s - %s\n" % (self.address_string(), fmt % args))

    def _send_json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def _send_file(self, path: Path, cache: str = "no-cache") -> None:
        try:
            resolved = path.resolve()
            resolved.relative_to(ROOT.resolve())
        except (OSError, ValueError):
            self.send_error(403)
            return
        if not resolved.is_file():
            self.send_error(404)
            return
        ctype = mimetypes.guess_type(str(resolved))[0] or "application/octet-stream"
        if resolved.suffix == ".js":
            ctype = "application/javascript; charset=utf-8"
        if resolved.suffix == ".css":
            ctype = "text/css; charset=utf-8"
        if resolved.suffix == ".html":
            ctype = "text/html; charset=utf-8"
        if resolved.suffix == ".webp":
            ctype = "image/webp"
        data = resolved.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        path = urllib.parse.unquote(parsed.path)
        if path in ("/", "/index.html"):
            return self._send_file(STUDIO_DIR / "index.html")
        if path == "/api/state" or path == "/api/policy":
            state = build_state()
            if path == "/api/policy":
                return self._send_json({"policy": state["policy"], "policyMeta": state["policyMeta"]})
            return self._send_json(state)
        if path.startswith("/studio/"):
            return self._send_file(STUDIO_DIR / path[len("/studio/"):], cache="no-cache")
        if path.startswith("/assets/"):
            return self._send_file(ROOT / path.lstrip("/"), cache="public, max-age=3600")
        if path == "/favicon.ico":
            self.send_response(204)
            self.end_headers()
            return
        self.send_error(404)

    def do_POST(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path != "/api/policy":
            self.send_error(404)
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 200_000:
                raise ValueError("invalid body size")
            raw = json.loads(self.rfile.read(length).decode("utf-8"))
            policy = save_policy(POLICY_PATH, raw)
            self._send_json(
                {
                    "ok": True,
                    "policy": policy,
                    "policyMeta": {
                        "path": "runtime/transitions.json",
                        "updatedAt": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(POLICY_PATH.stat().st_mtime)),
                    },
                }
            )
        except Exception as exc:  # noqa: BLE001
            self._send_json({"ok": False, "error": str(exc)}, status=400)


def main() -> int:
    parser = argparse.ArgumentParser(description="Whale pet animation studio")
    parser.add_argument("--port", type=int, default=int(os.environ.get("WHALE_STUDIO_PORT", "8791")))
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), StudioHandler)
    print(f"Whale Animation Studio: http://{args.host}:{args.port}/", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


if __name__ == "__main__":
    sys.exit(main())
