"""鲸鲸的小身体客户端：读取她此刻看到的画面、遥测，并温柔地陪她动一动。

LAN HTTP to the robot dog's body_server (same endpoints the whale_robot_dog
bridge uses). Kept dependency-light so the PyQt "她的小身体" panel can poll
frames smoothly without spawning a bridge subprocess for every frame.
"""
from __future__ import annotations

import io
import json
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from PIL import Image
import numpy as np

BASE_DIR = Path(__file__).resolve().parent.parent
DEFAULT_HOST = "192.168.31.193"
DEFAULT_PORT = 9000


def load_dog_endpoint(base_dir: Path | str | None = None) -> tuple[str, int]:
    """Read only robot_dog.host/port from DigitalLife config (never credentials)."""
    base = Path(base_dir) if base_dir else BASE_DIR
    host, port = DEFAULT_HOST, DEFAULT_PORT
    cfg_path = base.parent / "DigitalLife" / "config.yaml"
    try:
        import yaml  # type: ignore
        raw = yaml.safe_load(cfg_path.read_text(encoding="utf-8-sig")) or {}
        dog = raw.get("robot_dog", {}) or {}
        host = str(dog.get("host") or host).strip() or host
        port = int(dog.get("port") or port)
    except Exception:
        pass
    return host, port


class DogUnreachable(RuntimeError):
    pass


class DogClient:
    """Blocking client; call from a worker thread (UI must not block on LAN)."""

    def __init__(self, base_dir: Path | str | None = None, host: str | None = None, port: int | None = None):
        self.base_dir = Path(base_dir) if base_dir else BASE_DIR
        cfg_host, cfg_port = load_dog_endpoint(self.base_dir)
        self.host = host or cfg_host
        self.port = int(port or cfg_port)
        self.base_url = f"http://{self.host}:{self.port}"

    # ------------------------------------------------------------ transport
    def _get(self, path: str, timeout: float = 1.8) -> bytes:
        req = urllib.request.Request(self.base_url + path, headers={"Cache-Control": "no-store"})
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read()
        except Exception as exc:  # noqa: BLE001
            raise DogUnreachable(str(exc)) from exc

    def status(self, timeout: float = 1.8) -> dict[str, Any]:
        raw = self._get("/status", timeout=timeout)
        data = json.loads(raw.decode("utf-8", errors="replace"))
        if not isinstance(data, dict):
            raise DogUnreachable("invalid /status payload")
        if data.get("error"):
            raise DogUnreachable(str(data.get("error")))
        return data

    def detect(self, timeout: float = 2.2) -> dict[str, Any]:
        raw = self._get("/detect_local", timeout=timeout)
        data = json.loads(raw.decode("utf-8", errors="replace"))
        return data if isinstance(data, dict) else {"found": False}

    def frame(self, timeout: float = 1.8) -> bytes:
        raw = self._get("/frame", timeout=timeout)
        if not raw:
            raise DogUnreachable("empty camera frame")
        return raw

    def command(self, payload: dict[str, Any], timeout: float = 12.0) -> dict[str, Any]:
        req = urllib.request.Request(
            self.base_url + "/cmd",
            data=json.dumps(payload).encode("utf-8"),
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                data = json.loads(resp.read().decode("utf-8", errors="replace"))
        except urllib.error.HTTPError as exc:
            raise DogUnreachable(f"HTTP {exc.code}") from exc
        except Exception as exc:  # noqa: BLE001
            raise DogUnreachable(str(exc)) from exc
        if not isinstance(data, dict) or not data.get("ok"):
            result = data.get("result") if isinstance(data, dict) else data
            raise RuntimeError(str(result or "command failed"))
        return data

    # ------------------------------------------------------------ body actions
    def stop(self) -> str:
        data = self.command({"action": "stop"}, timeout=4.0)
        return str(data.get("result") or "已停止")

    def move(self, direction: str, speed: float = 10.0, duration: float = 0.3) -> str:
        mapping = {"forward": ("x", 1), "back": ("x", -1), "left": ("y", 1), "right": ("y", -1)}
        if direction not in mapping:
            raise ValueError("direction must be forward/back/left/right")
        axis, sign = mapping[direction]
        payload: dict[str, Any] = {"action": "move", "direction": axis, "speed": sign * abs(float(speed)), "duration": float(duration)}
        y_before = self._safe_yaw()
        data = self.command(payload, timeout=max(5.0, float(duration) + 4.0))
        try:
            from pet_core.spatial import SpatialMemory
            SpatialMemory(self.base_dir).record_move(direction, abs(float(speed)), float(duration), yaw_before=y_before, yaw_after=self._safe_yaw())
        except Exception as exc:  # noqa: BLE001
            log.debug("spatial move record skipped: %s", exc)
        return str(data.get("result") or "已移动")

    def rotate(self, angle: int) -> str:
        y_before = self._safe_yaw()
        data = self.command({"action": "rotate", "angle": int(angle)}, timeout=15.0)
        try:
            from pet_core.spatial import SpatialMemory
            SpatialMemory(self.base_dir).record_rotate(float(angle), yaw_before=y_before, yaw_after=self._safe_yaw())
        except Exception as exc:  # noqa: BLE001
            log.debug("spatial rotate record skipped: %s", exc)
        return str(data.get("result") or f"已旋转 {angle} 度")

    def _safe_yaw(self) -> float | None:
        try:
            st = self.status()
            return float(st.get("yaw")) if st.get("yaw") is not None else None
        except Exception:
            return None

    def speak(self, text: str) -> str:
        text = (text or "").strip()[:300]
        if not text:
            raise ValueError("empty text")
        data = self.command({"action": "speak", "text": text}, timeout=6.0)
        return str(data.get("result") or "已播报")

    def save_photo(self, raw: bytes, *, folder: Path | None = None) -> Path:
        folder = folder or (self.base_dir / "runtime" / "body_gallery")
        folder.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        final = folder / f"body_{stamp}.jpg"
        n = 2
        while final.exists():
            final = folder / f"body_{stamp}_{n}.jpg"
            n += 1
        final.write_bytes(raw)
        return final


def enhance_preview(raw_jpeg: bytes) -> bytes:
    """Gentle local low-light lift for the human preview.

    The robot camera is often in a dim room (mean luminance < 60/255). We do NOT
    alter the saved raw frame or pretend this is color-calibrated: a soft gamma
    lift + very mild luminance stretch makes what she is looking at readable in
    the cockpit while keeping the real camera's colors. Returns JPEG bytes.
    """
    im = Image.open(io.BytesIO(raw_jpeg)).convert("RGB")
    arr = np.asarray(im, dtype=np.float32) / 255.0
    lum = arr @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
    mean_lum = float(lum.mean())
    if mean_lum >= 0.30:
        # Bright enough already; only a tiny contrast polish.
        out = arr
    else:
        gamma = 0.50 if mean_lum < 0.22 else 0.64
        lifted = np.clip((arr ** gamma) * 1.16, 0.0, 1.0)
        # Gentle luminance-only contrast around its 2nd..98th percentile.
        l2 = lifted @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
        lo, hi = np.percentile(l2, 1.5), np.percentile(l2, 98.5)
        if hi - lo > 0.15:
            gain = 0.94 / max(0.25, hi - lo)
            lnew = np.clip((l2 - lo) * gain + 0.04, 0.0, 1.0)
            ratio = (lnew + 1e-4) / (l2 + 1e-4)
            ratio = np.clip(ratio, 0.55, 1.9)
            lifted = np.clip(lifted * ratio[..., None], 0.0, 1.0)
        # Mild saturation restore after the stretch.
        l3 = lifted @ np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
        out = np.clip(l3[..., None] + (lifted - l3[..., None]) * 1.04, 0.0, 1.0)
    res = Image.fromarray((out * 255.0 + 0.5).astype(np.uint8), "RGB")
    buf = io.BytesIO()
    res.save(buf, format="JPEG", quality=88)
    return buf.getvalue()
