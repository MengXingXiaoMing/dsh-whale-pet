#!/usr/bin/env python
"""Whale-pet bridge CLI.

Protocol used by the DSH host plugin:
    python bridge/server.py <domain> <action>
    stdin : one JSON object with action parameters
    stdout: exactly one JSON line
            {"ok": true, "result": "<human/model readable text>"}
        or  {"ok": false, "error": {"code": "...", "message": "..."}}

All status/debug output is redirected to stderr so a stray print in a domain
module can never corrupt the protocol.  Credentials are never returned.
"""
from __future__ import annotations

import json
import sys
import traceback
from typing import Any

# Make `python bridge/server.py` resolve sibling modules regardless of cwd.
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BRIDGE_DIR = Path(__file__).resolve().parent
if str(BRIDGE_DIR) not in sys.path:
    sys.path.insert(0, str(BRIDGE_DIR))
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from common import BridgeError  # noqa: E402

REAL_STDOUT = sys.stdout
# Any accidental `print()` in domain code goes to stderr.
sys.stdout = sys.stderr

# The host always speaks UTF-8, even on a GBK Windows console.
try:
    sys.stdin.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # pragma: no cover - older / embedded streams
    pass
try:
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:  # pragma: no cover
    pass


def _write_out(text: str) -> None:
    buffer = getattr(REAL_STDOUT, "buffer", None)
    if buffer is not None:
        buffer.write(text.encode("utf-8"))
        buffer.flush()
    else:  # pragma: no cover
        REAL_STDOUT.write(text)
        REAL_STDOUT.flush()

from domains import asset_pipeline as asset_domain  # noqa: E402
from domains import homeassistant as ha_domain  # noqa: E402
from domains import llm_factory as llm_domain  # noqa: E402
from domains import robot_dog as dog_domain  # noqa: E402
from domains import walle as walle_domain  # noqa: E402
from domains import pet_window as pet_window_domain  # noqa: E402
from domains import eyes as eyes_domain  # noqa: E402
from domains import watchman as watchman_domain  # noqa: E402
from domains import login as login_domain  # noqa: E402
from domains import life as life_domain  # noqa: E402


HELP = """whale-pet bridge 动作列表
llm_factory: environment | list_examples | validate_config | train | export | eval | api | webui | webchat | chat | job_status | stop_job
home_assistant: summary | list_devices | get_state | turn_on | turn_off | toggle | set_brightness | set_temperature | set_fan_speed | call_service | smart_control | ensure_running | environment
robot_dog: health | status | battery | detect | photo | move | turn | rotate | stop | action | reset | press | scan_and_face | speak | ensure_server
walle: ask
asset_pipeline: status | plan | prompts | begin_batch | import_frame | verify_track | qc_track | reset_track | atlas
pet_window: status | open | open_chat | hide | set_always_on_top | toggle_always_on_top
    eyes: status | look | ask | listen | journal | set_enabled | refresh
    watchman: status | check | set_enabled | toggle | set_proactive
    login: status | report_login_needed | mark_logged_in | watch_site | set_enabled | toggle | set_proactive
    screen: status | look | ask | set_enabled | set_proactive
    modes: status | set | set_enabled | add_timer | cancel_timer | snooze_focus
    play: status | plans | exercise_start | exercise_complete | draw_start | draw_hint | draw_guess | quiz_start | quiz_answer
    diary: status | today | list | get | write | weekly | recall
    growth: status | remember | forget | learn_skill | reflect | reflections
    creator: status | stickers | comic | radio
    room: status | feed | pet | checkin | buy | equip | unequip | toggle_item
    pocket: status | pairing | set_enabled | toggle
    minutes: status | start | note | stop | list | get
环境变量：WHALE_PET_PYTHON / WHALE_LLAMA_PYTHON / WHALE_WORKSPACE 均可覆盖默认路径。
"""


def _s(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return str(value)


def dispatch_llm_factory(action: str, p: dict[str, Any]) -> str:
    if action == "environment":
        return llm_domain.environment_text()
    if action == "list_examples":
        return llm_domain.list_examples_text(_s(p.get("query")))
    if action == "validate_config":
        return llm_domain.validate_config_text(_s(p.get("config")))
    if action == "train":
        return llm_domain.start_train(_s(p.get("config")))
    if action == "export":
        return llm_domain.start_export(_s(p.get("config")))
    if action == "eval":
        return llm_domain.start_eval(_s(p.get("config")))
    if action == "chat":
        return llm_domain.start_chat(_s(p.get("config")))
    if action == "webchat":
        return llm_domain.start_webchat(_s(p.get("config")))
    if action == "api":
        return llm_domain.start_api(p.get("port"))
    if action == "webui":
        return llm_domain.start_webui()
    if action == "job_status":
        return llm_domain.job_status_text(_s(p.get("jobId")) or None)
    if action == "stop_job":
        return llm_domain.stop_job_text(_s(p.get("jobId")))
    raise BridgeError("unknown_action", f"llm_factory 不支持动作：{action}")


def dispatch_home_assistant(action: str, p: dict[str, Any]) -> str:
    client = ha_domain.HomeAssistantClient()
    if action == "summary":
        return client.summary_text()
    if action == "list_devices":
        return client.list_devices_text(_s(p.get("domain")) or None, int(p.get("limit") or 80))
    if action == "get_state":
        return client.get_state_text(_s(p.get("entityId")) or _s(p.get("keyword")))
    if action == "turn_on":
        return client.turn_on(_s(p.get("entityId")), **(p.get("extra") or {}))
    if action == "turn_off":
        return client.turn_off(_s(p.get("entityId")))
    if action == "toggle":
        return client.toggle(_s(p.get("entityId")))
    if action == "set_brightness":
        return client.set_brightness(_s(p.get("entityId")), int(p.get("brightness")))
    if action == "set_temperature":
        return client.set_temperature(_s(p.get("entityId")), float(p.get("temperature")))
    if action == "set_fan_speed":
        return client.set_fan_speed(_s(p.get("entityId")), int(p.get("speed")))
    if action == "call_service":
        return client.call_service(_s(p.get("domain")), _s(p.get("service")), _s(p.get("entityId")), p.get("data") or {})
    if action == "smart_control":
        return client.smart_control_text(_s(p.get("command")) or _s(p.get("action")), _s(p.get("target")) or _s(p.get("entityId")), p.get("value"))
    if action == "ensure_running":
        return client.ensure_running_text()
    if action == "environment":
        return client.environment_text()
    raise BridgeError("unknown_action", f"home_assistant 不支持动作：{action}")


def dispatch_robot_dog(action: str, p: dict[str, Any]) -> str:
    client = dog_domain.RobotDogClient()
    if action == "health":
        return client.health()
    if action == "status":
        return client.status_text()
    if action == "battery":
        return client.battery_text()
    if action == "detect":
        return client.detect_text()
    if action == "photo":
        return client.photo_text()
    if action == "ensure_server":
        return client.ensure_server_text()
    if action == "move":
        raw_dir = _s(p.get("direction")) or "forward"
        # 兼容旧工具 schema（若宿主仍缓存旧 action 列表）：move 也接受空间记忆指令。
        if raw_dir in ("where", "我在哪", "位置"):
            return client.spatial_where_text()
        if raw_dir in ("places", "地点", "地方"):
            return client.spatial_places_text()
        if raw_dir.startswith("goto:") or raw_dir.startswith("去:"):
            return client.spatial_goto_text(raw_dir.split(":", 1)[1])
        if raw_dir.startswith("remember:") or raw_dir.startswith("记住:"):
            return client.spatial_remember_text(raw_dir.split(":", 1)[1], note=_s(p.get("text")), snapshot=True)
        if raw_dir.startswith("forget:"):
            return client.spatial_forget_text(raw_dir.split(":", 1)[1])
        if raw_dir in ("reset_position", "重新定位"):
            return client.spatial_reset_text()
        return client.move_text(
            raw_dir,
            speed=float(p.get("speed", 15)),
            duration=p.get("duration"),
        )
    if action == "turn":
        return client.turn_text(speed=float(p.get("speed", 15)), duration=p.get("duration"))
    if action == "rotate":
        return client.rotate_text(float(p.get("angle", 90)))
    if action == "stop":
        return client.stop_text()
    if action == "action":
        return client.action_text(int(p.get("actionId", p.get("action_id", 0))))
    if action == "reset":
        return client.reset_text()
    if action == "press":
        return client.press_text()
    if action == "scan_and_face":
        return client.scan_and_face_text(float(p.get("timeout", 25)))
    if action == "speak":
        return client.speak_text(_s(p.get("text")))
    if action == "where":
        return client.spatial_where_text()
    if action == "places":
        return client.spatial_places_text()
    if action == "remember_place":
        return client.spatial_remember_text(
            _s(p.get("place")) or _s(p.get("name")) or _s(p.get("direction")),
            aliases=p.get("aliases"),
            note=_s(p.get("note")) or _s(p.get("text")),
            snapshot=bool(p.get("snapshot", True)),
        )
    if action == "forget_place":
        return client.spatial_forget_text(_s(p.get("place")) or _s(p.get("name")))
    if action == "reset_position":
        return client.spatial_reset_text()
    if action == "goto_place":
        return client.spatial_goto_text(_s(p.get("place")) or _s(p.get("name")) or _s(p.get("direction")))
    raise BridgeError("unknown_action", f"robot_dog 不支持动作：{action}")


def dispatch_walle(action: str, p: dict[str, Any]) -> str:
    if action == "ask":
        return walle_domain.ask_text(_s(p.get("question")), _s(p.get("context")))
    raise BridgeError("unknown_action", f"walle 不支持动作：{action}")


def dispatch_asset_pipeline(action: str, p: dict[str, Any]) -> str:
    return asset_domain.dispatch(action, p)


def dispatch_pet_window(action: str, p: dict[str, Any]) -> str:
    return pet_window_domain.dispatch(action, p)

def dispatch_eyes(action: str, p: dict[str, Any]) -> str:
    return eyes_domain.dispatch(action, p)


def dispatch_watchman(action: str, p: dict[str, Any]) -> str:
    return watchman_domain.dispatch(action, p)


def dispatch_login(action: str, p: dict[str, Any]) -> str:
    return login_domain.dispatch(action, p)


def dispatch_screen(action: str, p: dict[str, Any]) -> str:
    return life_domain.dispatch("screen", action, p)


def dispatch_modes(action: str, p: dict[str, Any]) -> str:
    return life_domain.dispatch("modes", action, p)


def dispatch_play(action: str, p: dict[str, Any]) -> str:
    return life_domain.dispatch("play", action, p)


def dispatch_diary(action: str, p: dict[str, Any]) -> str:
    return life_domain.dispatch("diary", action, p)


def dispatch_growth(action: str, p: dict[str, Any]) -> str:
    return life_domain.dispatch("growth", action, p)


def dispatch_creator(action: str, p: dict[str, Any]) -> str:
    return life_domain.dispatch("creator", action, p)


def dispatch_room(action: str, p: dict[str, Any]) -> str:
    return life_domain.dispatch("room", action, p)


def dispatch_pocket(action: str, p: dict[str, Any]) -> str:
    return life_domain.dispatch("pocket", action, p)


def dispatch_minutes(action: str, p: dict[str, Any]) -> str:
    return life_domain.dispatch("minutes", action, p)


DISPATCH = {
    "llm_factory": dispatch_llm_factory,
    "home_assistant": dispatch_home_assistant,
    "robot_dog": dispatch_robot_dog,
    "walle": dispatch_walle,
    "asset_pipeline": dispatch_asset_pipeline,
    "pet_window": dispatch_pet_window,
    "eyes": dispatch_eyes,
    "watchman": dispatch_watchman,
    "login": dispatch_login,
    "screen": dispatch_screen,
    "modes": dispatch_modes,
    "play": dispatch_play,
    "diary": dispatch_diary,
    "growth": dispatch_growth,
    "creator": dispatch_creator,
    "room": dispatch_room,
    "pocket": dispatch_pocket,
    "minutes": dispatch_minutes,
}


def _emit(result: dict, result_file: str | None) -> None:
    text = json.dumps(result, ensure_ascii=False)
    if result_file:
        Path(result_file).write_text(text, encoding="utf-8")
    else:
        _write_out(text + "\n")


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    payload_file = None
    result_file = None
    positional: list[str] = []
    index = 0
    while index < len(argv):
        item = argv[index]
        if item == "--payload-file" and index + 1 < len(argv):
            payload_file = argv[index + 1]
            index += 2
            continue
        if item == "--result-file" and index + 1 < len(argv):
            result_file = argv[index + 1]
            index += 2
            continue
        positional.append(item)
        index += 1
    argv = positional
    if not argv or argv[0] in ("-h", "--help", "help"):
        _write_out(HELP)
        return 0
    if len(argv) < 2:
        _write_out(HELP)
        return 2
    domain, action = argv[0], argv[1]
    if payload_file:
        try:
            raw = Path(payload_file).read_text(encoding="utf-8-sig")
        except Exception as exc:  # noqa: BLE001
            _emit({"ok": False, "error": {"code": "payload_unreadable", "message": f"读取载荷文件失败：{exc}"}}, result_file)
            return 0
    else:
        raw = sys.stdin.read() if not sys.stdin.isatty() else ""
    try:
        payload = json.loads(raw) if raw.strip() else {}
    except Exception as exc:  # noqa: BLE001
        result = {"ok": False, "error": {"code": "invalid_json", "message": f"stdin 不是合法 JSON：{exc}"}}
        _emit(result, result_file)
        return 0
    if not isinstance(payload, dict):
        payload = {}
    try:
        handler = DISPATCH.get(domain)
        if handler is None:
            raise BridgeError("unknown_domain", f"未知 domain：{domain}（可选：{', '.join(DISPATCH)}）")
        result = {"ok": True, "result": handler(action, payload)}
    except BridgeError as exc:
        result = {"ok": False, "error": {"code": exc.code, "message": exc.message}}
    except Exception as exc:  # noqa: BLE001
        traceback.print_exc(file=sys.stderr)
        result = {"ok": False, "error": {"code": "server_error", "message": f"{type(exc).__name__}: {exc}"}}
    _emit(result, result_file)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
