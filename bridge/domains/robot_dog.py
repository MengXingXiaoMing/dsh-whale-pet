"""Robot-dog domain adapter (direct HTTP to body_server, no DigitalLife import).

Motion commands are gated by approval in the DSH host plugin before they reach
this adapter.  `ensure_server` reuses the prepared RobotDog.ensure_server (SSH
sync + start) in a child process whose stdout is kept clean.
"""
from __future__ import annotations

import json
import re
import sys
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from common import (
    DIGITAL_LIFE,
    LLAMA_PYTHON,
    RUNTIME,
    BridgeError,
    clip,
    load_digital_life_config,
)
if str(RUNTIME.parent) not in sys.path:
    sys.path.insert(0, str(RUNTIME.parent))
from pet_core.spatial import SpatialMemory, navigate_to, remember_place_snapshot  # noqa: E402


def re_split_aliases(text: str) -> list[str]:
    return [x for x in re.split(r"[、,，/|]+", str(text or "")) if x.strip()]


class RobotDogClient:
    def __init__(self, cfg: dict[str, Any] | None = None):
        self.cfg = cfg if cfg is not None else load_digital_life_config()
        dog = self.cfg.get("robot_dog", {}) or {}
        self.enabled = bool(dog.get("enabled", True))
        self.host = str(dog.get("host", "192.168.31.193"))
        self.port = int(dog.get("port", 9000) or 9000)
        self.timeout = float(dog.get("timeout", 15) or 15)
        self.base_url = f"http://{self.host}:{self.port}"
        self.spatial = SpatialMemory(RUNTIME.parent)

    # ------------------------------------------------------------ transport
    def _get_json(self, path: str, timeout: float = 5.0) -> Any:
        try:
            with urllib.request.urlopen(self.base_url + path, timeout=timeout) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise BridgeError("dog_http", f"机器狗接口 {path} 返回 HTTP {exc.code}") from exc
        except Exception as exc:  # noqa: BLE001
            raise BridgeError(
                "dog_unreachable",
                f"机器狗服务未在线（{self.base_url}）。可先调用 action=ensure_server（需要批准）。",
            ) from exc

    def _post_cmd(self, payload: dict[str, Any], timeout: float = 25.0) -> str:
        try:
            req = urllib.request.Request(
                self.base_url + "/cmd",
                data=json.dumps(payload).encode("utf-8"),
                method="POST",
                headers={"Content-Type": "application/json"},
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            raise BridgeError("dog_http", f"机器狗 /cmd 返回 HTTP {exc.code}") from exc
        except Exception as exc:  # noqa: BLE001
            raise BridgeError(
                "dog_unreachable",
                f"无法连接机器狗服务 {self.base_url}（{exc}）。可先调用 ensure_server。",
            ) from exc
        if isinstance(data, dict) and data.get("ok"):
            return str(data.get("result", "ok"))
        result = data.get("result") if isinstance(data, dict) else data
        raise BridgeError("dog_command_failed", f"机器狗命令失败：{result or '未知错误'}")

    def health(self) -> dict[str, Any]:
        data = self._get_json("/health", timeout=2.0)
        return data if isinstance(data, dict) else {"ok": True}

    def status_text(self) -> str:
        data = self._get_json("/status", timeout=3.0)
        if not isinstance(data, dict):
            return f"机器狗状态：{data}"
        if "error" in data:
            raise BridgeError("dog_error", f"机器狗返回错误：{data['error']}")
        return (
            f"机器狗在线：{self.base_url}\n"
            f"固件: {data.get('firmware')}\n"
            f"电量: {data.get('battery')}%\n"
            f"姿态 roll={data.get('roll')} pitch={data.get('pitch')} yaw={data.get('yaw')}"
        )

    def battery_text(self) -> str:
        data = self._get_json("/battery", timeout=3.0)
        value = data.get("battery") if isinstance(data, dict) else data
        return f"机器狗电量：{value}%"

    def detect_text(self) -> str:
        data = self._get_json("/detect_local", timeout=4.0)
        return clip(json.dumps(data, ensure_ascii=False))

    def _frame_bytes(self) -> bytes:
        with urllib.request.urlopen(self.base_url + "/frame", timeout=5.0) as resp:
            return resp.read()

    def photo_text(self) -> str:
        try:
            with urllib.request.urlopen(self.base_url + "/frame", timeout=4.0) as resp:
                raw = resp.read()
        except Exception as exc:  # noqa: BLE001
            raise BridgeError("dog_unreachable", f"读取机器狗摄像头失败：{exc}") from exc
        if not raw:
            raise BridgeError("dog_no_frame", "机器狗没有返回画面")
        RUNTIME.mkdir(parents=True, exist_ok=True)
        out = RUNTIME / "robot_dog_camera.jpg"
        out.write_bytes(raw)
        return f"机器狗画面已保存：{out}（{len(raw)} 字节）"

    # ------------------------------------------------------------ commands
    def _yaw_now(self) -> float | None:
        try:
            data = self._get_json("/status", timeout=3.0)
            if isinstance(data, dict) and data.get("yaw") is not None:
                return float(data["yaw"])
        except Exception:
            pass
        return None

    def move_text(self, direction: str, speed: float = 15.0, duration: float | None = None) -> str:
        if direction not in ("x", "y", "z", "forward", "back", "left", "right"):
            raise BridgeError("invalid_parameter", "direction 可为 x/y/z 或 forward/back/left/right")
        mapping = {"forward": ("x", 1), "back": ("x", -1), "left": ("y", 1), "right": ("y", -1)}
        if direction in mapping:
            axis, sign = mapping[direction]
            payload: dict[str, Any] = {"action": "move", "direction": axis, "speed": sign * abs(float(speed))}
        else:
            payload = {"action": "move", "direction": direction, "speed": float(speed)}
        if duration is not None:
            payload["duration"] = float(duration)
        yb = self._yaw_now() if (duration is not None and direction != "z") else None
        result = self._post_cmd(payload)
        if duration is not None and direction != "z":
            try:
                ya = self._yaw_now()
                if direction in mapping:
                    self.spatial.record_move(direction, abs(float(speed)), float(duration), yaw_before=yb, yaw_after=ya)
                elif direction in ("x", "y"):
                    self.spatial.record_move(direction, float(speed), float(duration), yaw_before=yb, yaw_after=ya)
            except Exception:
                pass
        return result

    def turn_text(self, speed: float = 15.0, duration: float | None = None) -> str:
        payload: dict[str, Any] = {"action": "turn", "speed": float(speed)}
        if duration is not None:
            payload["duration"] = float(duration)
        yb = self._yaw_now() if duration is not None else None
        result = self._post_cmd(payload, timeout=25.0)
        if duration is not None:
            try:
                self.spatial.record_rotate(0.0, yaw_before=yb, yaw_after=self._yaw_now())
            except Exception:
                pass
        return result

    def rotate_text(self, angle: float) -> str:
        yb = self._yaw_now()
        result = self._post_cmd({"action": "rotate", "angle": int(angle)}, timeout=30.0)
        try:
            self.spatial.record_rotate(float(angle), yaw_before=yb, yaw_after=self._yaw_now())
        except Exception:
            pass
        return result

    def stop_text(self) -> str:
        return self._post_cmd({"action": "stop"}, timeout=10.0)

    def action_text(self, action_id: int) -> str:
        return self._post_cmd({"action": "action", "action_id": int(action_id)}, timeout=60.0)

    def reset_text(self) -> str:
        return self._post_cmd({"action": "reset"}, timeout=30.0)

    def press_text(self) -> str:
        return self._post_cmd({"action": "press"}, timeout=15.0)

    def scan_and_face_text(self, timeout: float = 25.0) -> str:
        return self._post_cmd({"action": "scan_local"}, timeout=float(timeout))

    def speak_text(self, text: str) -> str:
        text = (text or "").strip()
        if not text:
            raise BridgeError("invalid_parameter", "speak 需要非空 text")
        if len(text) > 300:
            text = text[:300]
        return self._post_cmd({"action": "speak", "text": text}, timeout=120.0)

    # ------------------------------------------------------- spatial memory
    def spatial_where_text(self) -> str:
        try:
            st = self._get_json("/status", timeout=4.0)
            yaw = st.get("yaw") if isinstance(st, dict) else None
            extra = ""
            if isinstance(st, dict):
                extra = f"\n电量 {st.get('battery')}% · 姿态 roll={st.get('roll')} pitch={st.get('pitch')} yaw={yaw}"
        except Exception:
            yaw = None
            extra = ""
        return self.spatial.describe_where(yaw) + extra

    def spatial_places_text(self) -> str:
        yaw = self._yaw_now()
        return self.spatial.describe_places(yaw)

    def spatial_remember_text(self, name: str, *, aliases: Any = None, note: str = "", snapshot: bool = True) -> str:
        clean = str(name or "").strip()
        if not clean:
            raise BridgeError("invalid_parameter", "remember_place 需要 place（例如：书桌）")
        yaw = self._yaw_now()
        alias_list: list[str] = []
        if isinstance(aliases, str):
            alias_list = [a.strip() for a in re_split_aliases(aliases) if a.strip()]
        elif isinstance(aliases, (list, tuple)):
            alias_list = [str(a).strip() for a in aliases if str(a).strip()]
        photo = ""
        if snapshot:
            photo = remember_place_snapshot(self.spatial, self._frame_bytes)
        place = self.spatial.remember_place(clean, yaw_now=yaw, aliases=alias_list, note=str(note or "").strip(), photo=photo)
        return (
            f"记住啦：「{place['name']}」就在这里（估算位置 x={place['x']:+.2f}m，y={place['y']:+.2f}m，朝向 {place['heading']:+.1f}°）。"
            + (f" 已留下现场照片 {place['photo']} 作为视觉线索。" if place.get("photo") else "")
            + f" 以后说「去{place['name']}」我就按记忆慢慢过去（位置是步速估算，会有累积误差）。"
        )

    def spatial_forget_text(self, name: str) -> str:
        if self.spatial.forget_place(name):
            return f"已经把「{name}」从空间记忆里忘掉啦。"
        return f"我的空间记忆里没有找到「{name}」。"

    def spatial_reset_text(self) -> str:
        st = self._get_json("/status", timeout=4.0)
        yaw = float(st.get("yaw") or 0.0)
        self.spatial.reset_position(yaw)
        return "好，我把现在这里、现在朝向重新定为位置原点 (0,0,0)；已有地点的坐标也一起换算好了。被抱起来移动过之后用这个最合适。"

    def spatial_goto_text(self, name: str) -> str:
        clean = str(name or "").strip()
        if not clean:
            raise BridgeError("invalid_parameter", "goto_place 需要 place（要去的已记住地点名）")

        def status_fn() -> dict[str, Any]:
            data = self._get_json("/status", timeout=4.0)
            return data if isinstance(data, dict) else {}

        def rotate_fn(angle: float) -> Any:
            return self._post_cmd({"action": "rotate", "angle": int(round(angle))}, timeout=30.0)

        def move_fn(direction: str, speed: float, duration: float) -> Any:
            return self._post_cmd(
                {"action": "move", "direction": "x", "speed": float(speed), "duration": float(duration)},
                timeout=max(8.0, float(duration) + 6.0),
            )

        def stop_fn() -> Any:
            return self._post_cmd({"action": "stop"}, timeout=6.0)

        res = navigate_to(
            self.spatial,
            clean,
            status_fn=status_fn,
            rotate_fn=rotate_fn,
            move_fn=move_fn,
            stop_fn=stop_fn,
        )
        if not res.get("ok"):
            msg = str(res.get("error") or "没有到达")
            actions = res.get("actions") or []
            if actions:
                msg += "\n已经做的动作：" + "；".join(actions)
            raise BridgeError("navigate_failed", msg)
        acts = "；".join(res.get("actions") or []) or "原地不用动，我已经在记忆中的位置附近啦"
        return (
            f"到啦～我按空间记忆走到「{res['target']}」了。\n"
            f"做过：{acts}。\n"
            f"计划路程约 {res['planned_distance_m']:.2f}m，估算剩余偏差约 {res['estimated_remaining_m']:.2f}m；当前电量 {res.get('battery')}%。\n"
            "提醒：位置和距离是按步速估算、转角靠 IMU 闭环，不是激光/SLAM 精确定位，误差会累积。"
        )

    # ------------------------------------------------------------ ensure
    def ensure_server_text(self) -> str:
        try:
            self.health()
            return f"机器狗服务已在线：{self.base_url}"
        except BridgeError:
            pass
        script = r"""
import json, sys
real_stdout = sys.stdout
sys.stdout = sys.stderr
sys.path.insert(0, sys.argv[1])
cfg = json.loads(sys.stdin.read())
try:
    from tools.robot_dog import RobotDog
    ok = bool(RobotDog(cfg).ensure_server())
except Exception as exc:
    print(json.dumps({"ok": False, "error": str(exc)}), file=real_stdout)
    raise SystemExit(0)
print(json.dumps({"ok": ok}), file=real_stdout)
"""
        try:
            proc = subprocess.run(
                [str(LLAMA_PYTHON), "-c", script, str(DIGITAL_LIFE)],
                input=json.dumps(self.cfg),
                text=True,
                encoding="utf-8",
                capture_output=True,
                timeout=180,
                cwd=str(RUNTIME),
            )
        except Exception as exc:  # noqa: BLE001
            raise BridgeError("dog_start_failed", f"尝试拉起机器狗服务失败：{exc}") from exc
        lines = [line for line in (proc.stdout or "").strip().splitlines() if line.strip()]
        payload: dict[str, Any] = {}
        if lines:
            try:
                payload = json.loads(lines[-1])
            except Exception:
                payload = {}
        if payload.get("ok"):
            return f"机器狗服务已就绪：{self.base_url}"
        detail = payload.get("error") or (proc.stderr or "").strip()
        raise BridgeError(
            "dog_start_failed",
            f"机器狗服务未能拉起（原 DigitalLife RobotDog.ensure_server 返回失败）。{clip(str(detail), 300)}",
        )
