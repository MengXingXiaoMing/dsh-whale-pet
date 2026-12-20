"""Home Assistant domain adapter (direct REST, no imports of DigitalLife).

Why not import DigitalLife/tools/home_assistant.py?  Importing it pulls in its
logger, which prints to stdout (breaking the single-JSON bridge protocol) and
writes log files into the prepared project.  Instead this adapter reads the same
config.yaml and calls the same REST API with urllib; only `ensure_running`
delegates to the prepared implementation (it knows how to start Home Assistant),
in a child process whose stdout is kept clean.
"""
from __future__ import annotations

import json
import re
import socket
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any

from common import (
    DIGITAL_LIFE,
    LLAMA_PYTHON,
    RUNTIME,
    BridgeError,
    clip,
    load_digital_life_config,
)

DEFAULT_TIMEOUT = 10.0


class HomeAssistantClient:
    def __init__(self, cfg: dict[str, Any] | None = None):
        self.cfg = cfg if cfg is not None else load_digital_life_config()
        ha = self.cfg.get("home_assistant", {}) or {}
        self.url = str(ha.get("url", "http://localhost:8123")).rstrip("/")
        self.refresh_token = str(ha.get("refresh_token", "") or "")
        self.auto_start = bool(ha.get("auto_start", True))
        self.enabled = bool(ha.get("enabled", True))
        self._access_token: str | None = None

    # ------------------------------------------------------------ transport
    def _base(self) -> str:
        return self.url

    def is_reachable(self) -> bool:
        try:
            parsed = urllib.parse.urlparse(self.url)
            host = parsed.hostname or "localhost"
            port = parsed.port or (443 if parsed.scheme == "https" else 8123)
            with socket.create_connection((host, port), timeout=1.5):
                return True
        except OSError:
            return False

    def _get_token(self, force: bool = False) -> str:
        if self._access_token and not force:
            return self._access_token
        if not self.refresh_token:
            raise BridgeError("ha_auth", "Home Assistant 未配置 refresh_token，无法访问")
        data = urllib.parse.urlencode(
            {
                "grant_type": "refresh_token",
                "client_id": f"{self.url}/",
                "refresh_token": self.refresh_token,
            }
        ).encode()
        req = urllib.request.Request(
            f"{self.url}/auth/token",
            data=data,
            method="POST",
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        try:
            with urllib.request.urlopen(req, timeout=DEFAULT_TIMEOUT) as resp:
                result = json.loads(resp.read().decode("utf-8"))
            token = result.get("access_token")
            if not token:
                raise BridgeError("ha_auth", "Home Assistant 刷新 token 未返回 access_token")
            self._access_token = str(token)
            return self._access_token
        except urllib.error.HTTPError as exc:
            raise BridgeError("ha_auth", f"Home Assistant token 刷新失败：HTTP {exc.code}") from exc
        except BridgeError:
            raise
        except Exception as exc:  # noqa: BLE001
            raise BridgeError("ha_unreachable", f"Home Assistant 连接失败：{exc}") from exc

    def _request(self, method: str, path: str, data: Any = None, timeout: float = DEFAULT_TIMEOUT) -> Any:
        if not self.is_reachable():
            raise BridgeError(
                "ha_unreachable",
                f"Home Assistant 未运行（{self.url}）。可先调用 action=ensure_running（需要批准）。",
            )
        body = json.dumps(data).encode("utf-8") if data is not None else None
        last_error: str = ""
        for attempt in range(2):
            token = self._get_token(force=attempt > 0)
            req = urllib.request.Request(
                f"{self.url}{path}",
                data=body,
                method=method,
                headers={
                    "Authorization": f"Bearer {token}",
                    "Content-Type": "application/json",
                },
            )
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    raw = resp.read().decode("utf-8")
                    return json.loads(raw) if raw else None
            except urllib.error.HTTPError as exc:
                detail = ""
                try:
                    detail = exc.read().decode("utf-8", "replace")[:300]
                except Exception:
                    detail = ""
                last_error = f"HTTP {exc.code} {detail}".strip()
                if exc.code == 401 and attempt == 0:
                    continue
                raise BridgeError("ha_api", f"Home Assistant API 错误：{last_error}") from exc
            except Exception as exc:  # noqa: BLE001
                raise BridgeError("ha_unreachable", f"Home Assistant 请求失败：{exc}") from exc
        raise BridgeError("ha_api", f"Home Assistant API 错误：{last_error}")

    def states(self) -> list[dict[str, Any]]:
        result = self._request("GET", "/api/states")
        return result if isinstance(result, list) else []

    def camera_entities(self) -> list[dict[str, Any]]:
        """Home Assistant 里可读取画面的 camera.* 实体（只读）。"""
        out: list[dict[str, Any]] = []
        for s in self.states():
            ent = str(s.get("entity_id") or "")
            if not ent.startswith("camera."):
                continue
            attrs = s.get("attributes") if isinstance(s.get("attributes"), dict) else {}
            out.append({
                "entity_id": ent,
                "name": str(attrs.get("friendly_name") or ent),
                "state": str(s.get("state") or ""),
            })
        return out

    def camera_image(self, entity_id: str, timeout: float = 15.0) -> bytes:
        """读取 HA camera 实体的一帧 JPEG（/api/camera_proxy/<entity_id>）。"""
        entity_id = str(entity_id or "").strip()
        if not entity_id.startswith("camera."):
            raise BridgeError("invalid_parameter", "camera_image 需要 camera.* 实体")
        if not self.is_reachable():
            raise BridgeError("ha_unreachable", f"Home Assistant 未运行（{self.url}）")
        last: Exception | None = None
        for attempt in range(2):
            token = self._get_token(force=attempt > 0)
            req = urllib.request.Request(
                f"{self.url}/api/camera_proxy/{entity_id}",
                headers={"Authorization": f"Bearer {token}", "Cache-Control": "no-store"},
            )
            try:
                with urllib.request.urlopen(req, timeout=timeout) as resp:
                    raw = resp.read()
                if raw:
                    return raw
                last = BridgeError("camera_empty", f"{entity_id} 没有返回画面")
            except urllib.error.HTTPError as exc:
                if exc.code == 401 and attempt == 0:
                    continue
                last = BridgeError("camera_http", f"{entity_id} 画面接口返回 HTTP {exc.code}")
            except Exception as exc:  # noqa: BLE001
                last = BridgeError("camera_unreachable", f"{entity_id} 读取失败：{exc}")
        raise last or BridgeError("camera_failed", f"{entity_id} 没有返回画面")

    # ------------------------------------------------------------ read-only
    def summary_text(self) -> str:
        states = self.states()
        by_domain: dict[str, list[dict[str, Any]]] = {}
        for item in states:
            eid = str(item.get("entity_id", ""))
            domain = eid.split(".", 1)[0] if "." in eid else "other"
            by_domain.setdefault(domain, []).append(item)
        lines = [f"Home Assistant 在线：{self.url}", f"实体总数：{len(states)}"]
        for domain in sorted(by_domain):
            lines.append(f"- {domain}: {len(by_domain[domain])} 个")
        interesting = ("light", "switch", "fan", "climate", "cover", "media_player", "lock", "vacuum", "weather")
        for domain in interesting:
            items = by_domain.get(domain, [])
            if not items:
                continue
            lines.append(f"[{domain}]")
            for item in items[:12]:
                attrs = item.get("attributes", {}) or {}
                name = attrs.get("friendly_name", item.get("entity_id"))
                lines.append(f"  {item.get('entity_id')} | {name} | {item.get('state')}")
            if len(items) > 12:
                lines.append(f"  … 还有 {len(items) - 12} 个")
        return clip("\n".join(lines))

    def list_devices_text(self, domain: str | None = None, limit: int = 80) -> str:
        states = self.states()
        if domain:
            states = [s for s in states if str(s.get("entity_id", "")).startswith(f"{domain}.")]
        if not states:
            return f"没有找到设备（domain={domain or '全部'}）"
        lines = []
        for item in states[: max(1, min(limit, 200))]:
            attrs = item.get("attributes", {}) or {}
            lines.append(
                f"{item.get('entity_id')} | {attrs.get('friendly_name', '')} | {item.get('state')}"
                f" | {attrs.get('unit_of_measurement', '')}".rstrip(" |")
            )
        if len(states) > limit:
            lines.append(f"… 还有 {len(states) - limit} 个实体（已限制 {limit}）")
        return clip("\n".join(lines))

    def _find(self, entity_id: str | None, keyword: str | None = None) -> dict[str, Any]:
        states = self.states()
        if entity_id:
            for item in states:
                if item.get("entity_id") == entity_id:
                    return item
            raise BridgeError("ha_entity_not_found", f"找不到实体 {entity_id}")
        if keyword:
            matches = []
            for item in states:
                attrs = item.get("attributes", {}) or {}
                if keyword.lower() in str(item.get("entity_id", "")).lower() or keyword.lower() in str(
                    attrs.get("friendly_name", "")
                ).lower():
                    matches.append(item)
            if len(matches) == 1:
                return matches[0]
            if not matches:
                raise BridgeError("ha_entity_not_found", f"没有匹配「{keyword}」的实体")
            # 自然说法如“插座3/空调/风扇”常同时匹配指示灯、保护模式、按钮等
            # 多个实体。优先挑主控开关/主控设备（名字里是“开关”、非指示灯/保护/
            # 倒计时等附属项），避免把用户的“打开插座3”误判成只显示或歧义。
            def _is_main(it: dict[str, Any]) -> bool:
                eid = str(it.get("entity_id", ""))
                dom = eid.split(".", 1)[0]
                if dom not in ("switch", "light", "fan", "climate", "media_player", "cover"):
                    return False
                name = str((it.get("attributes", {}) or {}).get("friendly_name", ""))
                noisy = ("指示灯", "倒计时", "勿扰", "保护", "提醒", "物理控制锁", "循环任务", "状态", "模式", "亮度", "提示音", "静音", "限制", "功率", "充电", "故障", "次数")
                if any(w in name for w in noisy):
                    return False
                return name.rstrip().endswith("开关")
            main = [m for m in matches if _is_main(m)]
            if len(main) == 1:
                return main[0]
            names = ", ".join(str(m.get("entity_id")) for m in matches[:8])
            raise BridgeError("ha_entity_ambiguous", f"「{keyword}」匹配到多个实体：{names}")
        raise BridgeError("missing_parameter", "需要 entityId（或 target 关键字）")

    def get_state_text(self, entity_id: str) -> str:
        try:
            item = self._find(entity_id)
        except BridgeError as exc:
            if exc.code != "ha_entity_not_found":
                raise
            # 也允许直接用自然名（如“插座3”）查状态
            item = self._find(None, entity_id)
        attrs = item.get("attributes", {}) or {}
        return clip(
            f"{item.get('entity_id')} | {attrs.get('friendly_name', '')}\n"
            f"state: {item.get('state')}\n"
            f"last_changed: {item.get('last_changed')}\n"
            f"attributes: {json.dumps(attrs, ensure_ascii=False)}"
        )

    # ------------------------------------------------------------ actions
    def _service(self, domain: str, service: str, payload: dict[str, Any]) -> str:
        result = self._request("POST", f"/api/services/{domain}/{service}", payload)
        changed = result if isinstance(result, list) else []
        return f"已调用 {domain}.{service}，影响 {len(changed)} 个实体"

    def turn_on(self, entity_id: str, **extra: Any) -> str:
        eid = self._resolve_target_id(entity_id)
        body = {"entity_id": eid, **extra}
        return self._service("homeassistant", "turn_on", body)

    def turn_off(self, entity_id: str) -> str:
        return self._service("homeassistant", "turn_off", {"entity_id": self._resolve_target_id(entity_id)})

    def toggle(self, entity_id: str) -> str:
        return self._service("homeassistant", "toggle", {"entity_id": self._resolve_target_id(entity_id)})

    def _resolve_target_id(self, entity_id: str) -> str:
        """接受实体 id 或自然名；自然名只解析到唯一主控设备。"""
        eid = str(entity_id or "").strip()
        try:
            return str(self._find(eid).get("entity_id"))
        except BridgeError as exc:
            if exc.code != "ha_entity_not_found":
                raise
            return str(self._find(None, eid).get("entity_id"))

    def set_brightness(self, entity_id: str, brightness: int) -> str:
        if not 0 <= int(brightness) <= 255:
            raise BridgeError("invalid_parameter", "brightness 必须在 0..255")
        return self._service("light", "turn_on", {"entity_id": entity_id, "brightness": int(brightness)})

    def set_temperature(self, entity_id: str, temperature: float) -> str:
        return self._service("climate", "set_temperature", {"entity_id": entity_id, "temperature": float(temperature)})

    def set_fan_speed(self, entity_id: str, speed: int) -> str:
        if not 0 <= int(speed) <= 100:
            raise BridgeError("invalid_parameter", "fanSpeed(百分比) 必须在 0..100")
        return self._service("fan", "set_percentage", {"entity_id": entity_id, "percentage": int(speed)})

    def call_service(self, domain: str, service: str, entity_id: str = "", data: dict[str, Any] | None = None) -> str:
        if not domain or not service:
            raise BridgeError("missing_parameter", "需要 domain 和 service")
        body: dict[str, Any] = dict(data or {})
        if entity_id:
            body["entity_id"] = entity_id
        return self._service(domain, service, body)

    def smart_control_text(self, action: str, target: str, value: Any = None) -> str:
        item = self._find(None, target)
        entity_id = str(item.get("entity_id"))
        act = str(action or "").lower()
        if act in ("on", "turn_on", "打开", "开"):
            return f"{entity_id}: " + self.turn_on(entity_id)
        if act in ("off", "turn_off", "关闭", "关"):
            return f"{entity_id}: " + self.turn_off(entity_id)
        if act in ("toggle", "切换"):
            return f"{entity_id}: " + self.toggle(entity_id)
        if act in ("brightness", "亮度"):
            return f"{entity_id}: " + self.set_brightness(entity_id, int(float(value)))
        if act in ("temperature", "temp", "温度"):
            return f"{entity_id}: " + self.set_temperature(entity_id, float(value))
        if act in ("fan_speed", "speed", "风速"):
            return f"{entity_id}: " + self.set_fan_speed(entity_id, int(float(value)))
        raise BridgeError("invalid_parameter", f"不支持 smart_control 动作 {action}（可用 on/off/toggle/brightness/temperature/fan_speed）")

    def environment_info(self) -> dict[str, Any]:
        """Derive home environment data for the pet's G tracks and prompts.

        Important: only genuine room sensors / climate return temperatures are
        treated as room temperature.  Plug, switch and computer diagnostic
        temperatures are listed separately and never averaged into 室温 nor used
        to trigger the 'hot'/'cold' reactions.  With no room sensor the room
        temperature/humidity are None and hot/cold are False (unknown).
        """
        states = self.states()
        weather_states: list[str] = []
        room_sensor_temps: list[float] = []
        room_sensor_humids: list[float] = []
        climate_temps: list[float] = []
        temperature_entities: list[str] = []
        climate_entities: list[str] = []
        humidity_entities: list[str] = []
        device_temperatures: list[dict[str, Any]] = []
        outdoor_temps: list[float] = []
        device_re = re.compile(
            r"(设备温度|机身|内部温度|芯片|主板|cpu|gpu|硬盘|disk|nvme|电池|battery|电源|适配器|插头|插座|开关|电脑|主机|路由器|router|机箱|模组|保护温度|核心温度|board|soc|phone|手机|平板|摄像头|摄像机|设定|目标|最高|最低|target|setpoint|冰箱|fridge|热水|water|烤箱|oven|洗衣机|洗碗机|打印机|投影|电视|音箱|门锁|净水|nas|ups|服务器)"
        )
        room_re = re.compile(
            r"(室温|室内|房间|客厅|卧室|书房|厨房|阳台|儿童房|老人房|餐厅|卫生间|洗手间|温度计|温湿度|环境温度|回风|room|indoor|living|bedroom|office|kitchen|study|ambient)"
        )

        def _number(value: Any) -> float | None:
            if value is None:
                return None
            text = str(value).strip()
            if text.lower() in ("", "unknown", "unavailable", "none", "null"):
                return None
            try:
                n = float(text)
            except (TypeError, ValueError):
                return None
            return n if n == n and abs(n) != float("inf") else None

        for item in states:
            eid = str(item.get("entity_id", ""))
            attrs = item.get("attributes", {}) or {}
            state = str(item.get("state", "")).lower()
            friendly = str(attrs.get("friendly_name") or "")
            label = f"{eid} {friendly}"
            domain = eid.split(".", 1)[0]
            unit = str(attrs.get("unit_of_measurement", "")).strip()
            device_class = str(attrs.get("device_class") or "").lower()
            unavailable = state in ("unknown", "unavailable") or str(item.get("state", "")).strip() == ""
            if eid.startswith("weather."):
                weather_states.append(state)
                wtemp = _number(attrs.get("temperature"))
                if wtemp is not None and -60 <= wtemp <= 70:
                    outdoor_temps.append(wtemp)
                continue
            if domain == "sensor":
                if device_class == "temperature" or unit in ("°C", "℃", "°F", "℉"):
                    raw = _number(item.get("state"))
                    if raw is None:
                        continue
                    value = (raw - 32.0) * 5.0 / 9.0 if unit in ("°F", "℉") else raw
                    if not (-30 <= value <= 100):
                        continue
                    if device_re.search(label):
                        device_temperatures.append({
                            "entity_id": eid, "name": friendly or eid, "value": round(value, 1), "unit": "°C",
                        })
                        continue
                    # Accept dedicated temperature sensors (room/indoor or generic
                    # device_class=temperature that is not a device diagnostic).
                    if device_class == "temperature" or room_re.search(label):
                        room_sensor_temps.append(value)
                        temperature_entities.append(friendly or eid)
                    continue
                if device_class == "humidity" or (unit == "%" and ("湿度" in label or "humidity" in label.lower())):
                    raw = _number(item.get("state"))
                    if raw is None or not (0 <= raw <= 100):
                        continue
                    if device_re.search(label):
                        continue
                    room_sensor_humids.append(raw)
                    humidity_entities.append(friendly or eid)
                    continue
            if domain == "climate" and not unavailable:
                cur = _number(attrs.get("current_temperature"))
                if cur is not None and -30 <= cur <= 60:
                    climate_temps.append(cur)
                    climate_entities.append(friendly or eid)
        if room_sensor_temps:
            room_temperature = round(sum(room_sensor_temps) / len(room_sensor_temps), 1)
            temperature_source: str | None = "room_sensor"
        elif climate_temps:
            room_temperature = round(sum(climate_temps) / len(climate_temps), 1)
            temperature_source = "climate"
            temperature_entities = climate_entities
        else:
            room_temperature = None
            temperature_source = None
        room_humidity = round(sum(room_sensor_humids) / len(room_sensor_humids), 1) if room_sensor_humids else None
        humidity_source = "humidity_sensor" if room_humidity is not None else None
        rain = any(
            token in state
            for state in weather_states
            for token in ("rain", "pour", "lightning", "hail", "snowy-rain")
        )
        hot = bool(room_temperature is not None and room_temperature >= 28.0)
        cold = bool(room_temperature is not None and room_temperature <= 12.0)
        hour = time.localtime().tm_hour
        night = hour >= 22 or hour < 7
        return {
            "rain": rain,
            "hot": hot,
            "cold": cold,
            "night": night,
            "temperature": room_temperature,
            "humidity": room_humidity,
            "temperatureSource": temperature_source,
            "humiditySource": humidity_source,
            "temperatureAvailable": room_temperature is not None,
            "humidityAvailable": room_humidity is not None,
            "temperatureEntities": temperature_entities[:8],
            "humidityEntities": humidity_entities[:8],
            "deviceTemperatures": device_temperatures[:12],
            "outdoorTemperature": round(sum(outdoor_temps) / len(outdoor_temps), 1) if outdoor_temps else None,
            "weather": weather_states[:5],
            "hour": hour,
            "updatedAt": int(time.time() * 1000),
            "source": "home_assistant",
        }

    def environment_text(self) -> str:
        return json.dumps(self.environment_info(), ensure_ascii=False)

    def ensure_running_text(self) -> str:
        if self.is_reachable():
            return f"Home Assistant 已在线：{self.url}"
        script = r"""
import json, sys
real_stdout = sys.stdout
sys.stdout = sys.stderr
sys.path.insert(0, sys.argv[1])
cfg = json.loads(sys.stdin.read())
try:
    from tools.home_assistant import HomeAssistant
    ok = bool(HomeAssistant(cfg).ensure_running(timeout=90))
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
                timeout=120,
                cwd=str(RUNTIME),
            )
        except Exception as exc:  # noqa: BLE001
            raise BridgeError("ha_start_failed", f"尝试启动 Home Assistant 失败：{exc}") from exc
        lines = [line for line in (proc.stdout or "").strip().splitlines() if line.strip()]
        payload: dict[str, Any] = {}
        if lines:
            try:
                payload = json.loads(lines[-1])
            except Exception:
                payload = {}
        if payload.get("ok"):
            return "Home Assistant 启动完成，已可连接"
        detail = payload.get("error") or (proc.stderr or "").strip().splitlines()[-1:] or ""
        if isinstance(detail, list):
            detail = detail[0] if detail else ""
        raise BridgeError(
            "ha_start_failed",
            f"Home Assistant 自动启动未成功（原有 DigitalLife ensure_running 返回失败）。{clip(str(detail), 300)}",
        )


def main(cfg: dict[str, Any] | None = None) -> dict[str, Any]:
    return cfg or {}
