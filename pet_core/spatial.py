"""鲸鲸小身体的空间记忆与自身位置记忆（纯本地、可测试、诚实的估算）。

现实约束：XGO 小身体没有轮式里程计、激光雷达或视觉 SLAM。它能可靠读到的只有
IMU 姿态（roll/pitch/yaw），转角可用 IMU 闭环；平移只能按「速度 × 时长 × 标定系数」
估算步速/距离。因此这里是**相对地标 + 自身位置估计**，不是精确 SLAM：
- 坐标系：原点=建立地图/重置位置时小身体所在处，x 轴=当时朝向的正前方，y 轴=左手边；
- heading 相对地图原点朝向（正=左转），以 IMU yaw 变化为准；
- 平移距离为标定估算，会随地面/打滑/电量漂移；导航只适合室内短距离、通道畅通时使用。
所有数据保存在 runtime/spatial_memory.json，附带留影到 runtime/spatial_photos/。
"""
from __future__ import annotations

import json
import math
import re
import threading
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

DEFAULT_SETTINGS: dict[str, Any] = {
    # 速度参数 10 × 1 秒 ≈ 0.12m 的标称步速（同一机器人同地面下用于往返一致性；
    # 不是卷尺实测值，可通过 runtime/spatial_memory.json 的 settings.meters_per_speed_sec 校准）。
    "meters_per_speed_sec": 0.012,
    "goto_speed": 10.0,
    "min_battery_pct": 18.0,
    "max_route_distance_m": 3.0,
    "max_step_duration_s": 2.2,
    "arrive_tolerance_m": 0.08,
}

_LOCK = threading.RLock()


def wrap180(angle: float) -> float:
    """Normalize angle to (-180, 180]."""
    a = (float(angle) + 180.0) % 360.0 - 180.0
    return 180.0 if a == -180.0 else a


def _norm_name(name: str) -> str:
    s = str(name or "").strip().lower()
    s = re.sub(r"^(请|帮我|麻烦|带我去|领我去|走到|到|去|往|从)+", "", s)
    s = re.sub(r"(那边|那儿|一趟|一下|吧|呢|呀|啊|。|！|!|？|\?)+$", "", s)
    s = re.sub(r"[\s，,。.!！?？「」『』\"'“”‘’]", "", s)
    return s


def _clean_place_name(name: str) -> str:
    s = str(name or "").strip()
    s = re.sub(r"^(请|帮我|麻烦)?(把)?(这里|这个地方|这个位置)?(叫做?|命名为|记为|记作|叫)\s*", "", s)
    s = re.sub(r"^(叫做?|命名为|叫)\s*", "", s)
    s = re.sub(r"[\s，,。.!！?？「」『』\"'“”‘’]+$", "", s)
    s = s.strip("「」『』\"'“”‘’ ")
    return s[:24] or "无名地点"


class SpatialMemory:
    def __init__(self, base_dir: Path | str, path: Path | None = None):
        self.base_dir = Path(base_dir).resolve()
        self.path = Path(path) if path else (self.base_dir / "runtime" / "spatial_memory.json")
        self.photo_dir = self.base_dir / "runtime" / "spatial_photos"

    # ------------------------------------------------------------- persistence
    def _default(self) -> dict[str, Any]:
        return {
            "schemaVersion": 1,
            "updatedAt": time.time(),
            "settings": dict(DEFAULT_SETTINGS),
            "anchor": {"yaw": None, "createdAt": None},
            "pose": {"x": 0.0, "y": 0.0, "heading": 0.0, "yaw": None, "at": "", "updatedAt": None},
            "places": [],
            "trail": [],
        }

    def _load(self) -> dict[str, Any]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8-sig"))
            if not isinstance(raw, dict):
                return self._default()
        except Exception:
            return self._default()
        data = self._default()
        data.update({k: v for k, v in raw.items() if k in data})
        if not isinstance(data.get("settings"), dict):
            data["settings"] = {}
        merged = dict(DEFAULT_SETTINGS)
        merged.update({k: v for k, v in data["settings"].items() if isinstance(v, (int, float))})
        data["settings"] = merged
        if not isinstance(data.get("anchor"), dict):
            data["anchor"] = {"yaw": None, "createdAt": None}
        if not isinstance(data.get("pose"), dict):
            data["pose"] = self._default()["pose"]
        for key, val in self._default()["pose"].items():
            data["pose"].setdefault(key, val)
        if not isinstance(data.get("places"), list):
            data["places"] = []
        if not isinstance(data.get("trail"), list):
            data["trail"] = []
        return data

    def _save(self, data: dict[str, Any]) -> None:
        data["updatedAt"] = time.time()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.path)

    # ---------------------------------------------------------------- anchor/pose
    def _ensure_anchor(self, data: dict[str, Any], yaw_now: float | None) -> None:
        anchor = data.setdefault("anchor", {"yaw": None, "createdAt": None})
        if anchor.get("yaw") is None:
            anchor["yaw"] = float(yaw_now) if yaw_now is not None else 0.0
            anchor["createdAt"] = time.time()

    def pose_snapshot(self) -> dict[str, Any]:
        with _LOCK:
            data = self._load()
            return dict(data["pose"])

    def settings(self) -> dict[str, Any]:
        with _LOCK:
            return dict(self._load()["settings"])

    def anchor_yaw(self) -> float | None:
        with _LOCK:
            y = self._load()["anchor"].get("yaw")
            return None if y is None else float(y)

    def reset_position(self, yaw_now: float, *, keep_places: bool = True) -> dict[str, Any]:
        """把「当前这里、当前朝向」重新定为地图原点 (0,0,0)，并同步旋转已有地标坐标。"""
        with _LOCK:
            data = self._load()
            old = data["pose"]
            old_heading = wrap180(float(old.get("heading") or 0.0))
            ox, oy = float(old.get("x") or 0.0), float(old.get("y") or 0.0)
            rad = math.radians(old_heading)
            c, s = math.cos(rad), math.sin(rad)
            if not keep_places:
                data["places"] = []
            else:
                for p in data["places"]:
                    dx = float(p.get("x") or 0.0) - ox
                    dy = float(p.get("y") or 0.0) - oy
                    # rotate into frame whose +x is current heading
                    p["x"] = round(dx * c + dy * s, 4)
                    p["y"] = round(-dx * s + dy * c, 4)
                    p["heading"] = round(wrap180(float(p.get("heading") or 0.0) - old_heading), 2)
                    p["updatedAt"] = time.time()
            data["anchor"] = {"yaw": float(yaw_now), "createdAt": time.time()}
            data["pose"] = {"x": 0.0, "y": 0.0, "heading": 0.0, "yaw": float(yaw_now), "at": "", "updatedAt": time.time()}
            data["trail"] = []
            self._save(data)
            return dict(data["pose"])

    def sync_yaw(self, yaw_now: float) -> dict[str, Any]:
        """Use measured IMU yaw to refresh heading (keeps x/y estimate)."""
        with _LOCK:
            data = self._load()
            self._ensure_anchor(data, yaw_now)
            anchor = float(data["anchor"]["yaw"])
            data["pose"]["yaw"] = float(yaw_now)
            data["pose"]["heading"] = round(wrap180(float(yaw_now) - anchor), 2)
            data["pose"]["updatedAt"] = time.time()
            self._save(data)
            return dict(data["pose"])

    def _append_trail(self, data: dict[str, Any], **entry: Any) -> None:
        trail = data.setdefault("trail", [])
        pose = data["pose"]
        item = {"t": time.time(), "x": round(float(pose["x"]), 4), "y": round(float(pose["y"]), 4), "heading": round(float(pose["heading"]), 2)}
        item.update(entry)
        trail.append(item)
        data["trail"] = trail[-60:]

    def record_move(
        self,
        direction: str,
        speed: float,
        duration: float,
        *,
        yaw_before: float | None = None,
        yaw_after: float | None = None,
    ) -> dict[str, Any]:
        """Integrate one commanded move into the estimated self position."""
        direction = str(direction or "forward").lower()
        if direction not in ("forward", "back", "left", "right", "x", "y"):
            return self.pose_snapshot()
        with _LOCK:
            data = self._load()
            self._ensure_anchor(data, yaw_before if yaw_before is not None else yaw_after)
            anchor = float(data["anchor"]["yaw"])
            pose = data["pose"]
            hb = parse_angle(yaw_before)
            ha = parse_angle(yaw_after)
            if hb is not None and ha is not None:
                h_mid = wrap180(((hb - anchor) + wrap180(ha - anchor)) / 2.0)
            else:
                h_mid = float(pose.get("heading") or 0.0)
            speed_f = abs(float(speed or 0.0))
            dur_f = max(0.0, float(duration or 0.0))
            factor = float(data["settings"].get("meters_per_speed_sec", DEFAULT_SETTINGS["meters_per_speed_sec"]))
            dist = speed_f * dur_f * factor
            rad = math.radians(h_mid)
            if direction in ("forward", "back", "x"):
                sign = -1.0 if direction == "back" else 1.0
                if direction == "x":
                    sign = 1.0 if float(speed or 0.0) >= 0 else -1.0
                dx = sign * dist * math.cos(rad)
                dy = sign * dist * math.sin(rad)
            else:  # left/right strafe or raw y
                sign = 1.0 if (direction == "left" or (direction == "y" and float(speed or 0.0) >= 0)) else -1.0
                dx = -sign * dist * math.sin(rad)
                dy = sign * dist * math.cos(rad)
            pose["x"] = round(float(pose.get("x") or 0.0) + dx, 4)
            pose["y"] = round(float(pose.get("y") or 0.0) + dy, 4)
            if ha is not None:
                pose["yaw"] = ha
                pose["heading"] = round(wrap180(ha - anchor), 2)
            pose["updatedAt"] = time.time()
            if dist > 0.004:
                pose["at"] = ""
            self._append_trail(data, kind="move", direction=direction, speed=speed_f, duration=dur_f, dist_est=round(dist, 4))
            self._save(data)
            return dict(pose)

    def record_rotate(
        self,
        angle: float = 0.0,
        *,
        yaw_before: float | None = None,
        yaw_after: float | None = None,
    ) -> dict[str, Any]:
        """Record a rotation; prefer actual IMU yaw change over commanded angle."""
        with _LOCK:
            data = self._load()
            self._ensure_anchor(data, yaw_before if yaw_before is not None else yaw_after)
            anchor = float(data["anchor"]["yaw"])
            pose = data["pose"]
            hb = parse_angle(yaw_before)
            ha = parse_angle(yaw_after)
            if hb is not None and ha is not None:
                delta = wrap180(ha - hb)
                pose["yaw"] = ha
                pose["heading"] = round(wrap180(ha - anchor), 2)
            else:
                delta = float(angle or 0.0)
                pose["heading"] = round(wrap180(float(pose.get("heading") or 0.0) + delta), 2)
                if pose.get("yaw") is not None:
                    pose["yaw"] = round(float(pose["yaw"]) + delta, 2)
            pose["updatedAt"] = time.time()
            if abs(delta) > 2.0:
                pose["at"] = ""
            self._append_trail(data, kind="rotate", angle=round(delta, 2))
            self._save(data)
            return dict(pose)

    # ------------------------------------------------------------------- places
    def remember_place(
        self,
        name: str,
        *,
        yaw_now: float | None = None,
        aliases: list[str] | None = None,
        note: str = "",
        photo: str = "",
    ) -> dict[str, Any]:
        clean = _clean_place_name(name)
        with _LOCK:
            data = self._load()
            now = time.time()
            if yaw_now is not None:
                self._ensure_anchor(data, yaw_now)
                anchor = float(data["anchor"]["yaw"])
                data["pose"]["yaw"] = float(yaw_now)
                data["pose"]["heading"] = round(wrap180(float(yaw_now) - anchor), 2)
            pose = data["pose"]
            alias_list = []
            for a in list(aliases or []) + [clean]:
                a_s = str(a or "").strip()
                if a_s and a_s != clean and a_s not in alias_list:
                    alias_list.append(a_s[:24])
            existing = self._find_in(data, clean)
            if existing is not None:
                existing.update({
                    "name": clean,
                    "aliases": list(dict.fromkeys((existing.get("aliases") or []) + alias_list)),
                    "x": round(float(pose.get("x") or 0.0), 4),
                    "y": round(float(pose.get("y") or 0.0), 4),
                    "heading": round(float(pose.get("heading") or 0.0), 2),
                    "note": note or existing.get("note", ""),
                    "photo": photo or existing.get("photo", ""),
                    "updatedAt": now,
                })
                place = existing
            else:
                base_id = re.sub(r"[^a-z0-9]+", "-", clean.lower()).strip("-")[:24] or f"place-{len(data['places']) + 1}"
                pid = base_id
                n = 2
                while any(p.get("id") == pid for p in data["places"]):
                    pid = f"{base_id}-{n}"
                    n += 1
                place = {
                    "id": pid,
                    "name": clean,
                    "aliases": alias_list,
                    "x": round(float(pose.get("x") or 0.0), 4),
                    "y": round(float(pose.get("y") or 0.0), 4),
                    "heading": round(float(pose.get("heading") or 0.0), 2),
                    "note": note,
                    "photo": photo,
                    "createdAt": now,
                    "updatedAt": now,
                }
                data["places"].append(place)
            pose["at"] = clean
            pose["updatedAt"] = now
            self._append_trail(data, kind="remember", place=clean)
            self._save(data)
            return dict(place)

    def _find_in(self, data: dict[str, Any], query: str) -> dict[str, Any] | None:
        q = _norm_name(query)
        if not q:
            return None
        best = None
        best_score = 0
        for p in data.get("places", []):
            names = [p.get("name", "")] + list(p.get("aliases") or [])
            for nm in names:
                n = _norm_name(nm)
                if not n:
                    continue
                score = 0
                if n == q:
                    score = 100
                elif q in n or n in q:
                    score = 60 + min(len(n), len(q))
                if score > best_score:
                    best, best_score = p, score
        return best

    def find_place(self, name: str) -> dict[str, Any] | None:
        with _LOCK:
            data = self._load()
            p = self._find_in(data, name)
            return dict(p) if p is not None else None

    def list_places(self, yaw_now: float | None = None) -> list[dict[str, Any]]:
        with _LOCK:
            data = self._load()
            pose = data["pose"]
            heading = wrap180(float(pose.get("heading") or 0.0))
            if yaw_now is not None and data["anchor"].get("yaw") is not None:
                heading = wrap180(float(yaw_now) - float(data["anchor"]["yaw"]))
            cx, cy = float(pose.get("x") or 0.0), float(pose.get("y") or 0.0)
            out = []
            for p in data.get("places", []):
                dx = float(p.get("x") or 0.0) - cx
                dy = float(p.get("y") or 0.0) - cy
                dist = math.hypot(dx, dy)
                bearing_abs = math.degrees(math.atan2(dy, dx))
                rel = wrap180(bearing_abs - heading)
                item = dict(p)
                item["distance_m"] = round(dist, 3)
                item["bearing_rel_deg"] = round(rel, 1)
                item["direction_hint"] = relative_hint(rel)
                out.append(item)
            out.sort(key=lambda x: (x.get("distance_m", 0.0), x.get("name", "")))
            return out

    def forget_place(self, name: str) -> bool:
        with _LOCK:
            data = self._load()
            p = self._find_in(data, name)
            if p is None:
                return False
            data["places"] = [x for x in data["places"] if x.get("id") != p.get("id")]
            if data["pose"].get("at") == p.get("name"):
                data["pose"]["at"] = ""
            self._save(data)
            return True

    def mark_arrived(self, name: str) -> None:
        with _LOCK:
            data = self._load()
            p = self._find_in(data, name)
            if p is not None:
                data["pose"]["at"] = p.get("name", name)
                data["pose"]["updatedAt"] = time.time()
                self._save(data)

    def nearest(self, yaw_now: float | None = None) -> dict[str, Any] | None:
        places = self.list_places(yaw_now)
        return places[0] if places else None

    # ------------------------------------------------------------------ reports
    def where(self, yaw_now: float | None = None) -> dict[str, Any]:
        with _LOCK:
            data = self._load()
            if yaw_now is not None and data["anchor"].get("yaw") is not None:
                heading = wrap180(float(yaw_now) - float(data["anchor"]["yaw"]))
                pose = dict(data["pose"])
                pose["yaw"] = float(yaw_now)
                pose["heading"] = round(heading, 2)
            else:
                pose = dict(data["pose"])
            places = self.list_places(yaw_now)
            at = str(pose.get("at") or "")
            at_place = None
            if at:
                for p in places:
                    if p.get("name") == at:
                        at_place = p
                        break
                if at_place is not None and float(at_place.get("distance_m") or 0.0) > 0.30:
                    at_place = None
            return {
                "pose": pose,
                "at": at_place.get("name") if at_place else "",
                "nearest": places[0] if places else None,
                "places_count": len(places),
                "settings": dict(data["settings"]),
            }

    def describe_where(self, yaw_now: float | None = None) -> str:
        info = self.where(yaw_now)
        pose = info["pose"]
        heading = float(pose.get("heading") or 0.0)
        x, y = float(pose.get("x") or 0.0), float(pose.get("y") or 0.0)
        turn_word = "正前" if abs(heading) < 8 else ("朝左偏" if heading > 0 else "朝右偏")
        orient = "正朝地图原点方向" if abs(heading) < 8 else f"{turn_word} {abs(heading):.0f}°"
        lines = [f"我的位置（按步速估算）：x={x:+.2f}m，y={y:+.2f}m；朝向 {heading:+.1f}°（{orient}）"]
        if info.get("at"):
            lines.append(f"我现在在「{info['at']}」。")
        else:
            nearest = info.get("nearest")
            if nearest:
                lines.append(f"我现在没有停在任何已记住的地点；离「{nearest['name']}」约 {nearest['distance_m']:.2f}m（{nearest['direction_hint']}）。")
            else:
                lines.append("我还没记过任何地点。在某个地方说「记住这里叫书桌」我就会记下来。")
        places = self.list_places(yaw_now)
        if places:
            lines.append("已记住的地点：" + "、".join(f"{p['name']}（{p['distance_m']:.2f}m {p['direction_hint']}）" for p in places))
        lines.append("备注：位置靠 IMU 转角和步速估算，没有轮式里程计/激光雷达，走多了会累积误差；被抱起来移动后位置就不准了，需要重新定位。")
        return "\n".join(lines)

    def describe_places(self, yaw_now: float | None = None) -> str:
        places = self.list_places(yaw_now)
        if not places:
            return "还没有记住任何地点。把小身体带到想去的地方，再说「记住这里叫书桌」就可以啦。"
        out = ["我记住的这些地方（按估算距离排序）："]
        for p in places:
            note = f"；备注：{p['note']}" if p.get("note") else ""
            aliases = f"（也叫 {'、'.join(p.get('aliases') or [])}）" if p.get("aliases") else ""
            out.append(f"- {p['name']}{aliases}：距我现在约 {p['distance_m']:.2f}m，{p['direction_hint']}{note}")
        out.append("让我「去书桌」我就会按记忆慢慢过去（需要电量≥阈值且用审批确认）。目前位置是估算，误差会累积。")
        return "\n".join(out)


def parse_angle(value: Any) -> float | None:
    try:
        if value is None or value == "":
            return None
        return float(value)
    except Exception:
        return None


def relative_hint(rel_deg: float) -> str:
    a = wrap180(rel_deg)
    aa = abs(a)
    if aa < 18:
        return "在正前方"
    if aa > 162:
        return "在正后方"
    side = "左" if a > 0 else "右"
    if aa < 75:
        return f"在{side}前方"
    if aa < 112:
        return f"在{side}侧"
    return f"在{side}后方"


def remember_place_snapshot(memory: SpatialMemory, frame_getter: Callable[[], bytes] | None) -> str:
    """Save a reference frame for a place; returns relative path or ''."""
    if frame_getter is None:
        return ""
    try:
        raw = frame_getter()
        if not raw or len(raw) < 800:
            return ""
        memory.photo_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = memory.photo_dir / f"place_{stamp}.jpg"
        n = 2
        while path.exists():
            path = memory.photo_dir / f"place_{stamp}_{n}.jpg"
            n += 1
        path.write_bytes(raw)
        try:
            return str(path.relative_to(memory.base_dir))
        except Exception:
            return str(path)
    except Exception:
        return ""


def plan_move_duration(distance_m: float, settings: dict[str, Any]) -> tuple[float, float, float]:
    """Return (speed, duration_s, nominal_distance_m) for a forward leg."""
    speed = float(settings.get("goto_speed", DEFAULT_SETTINGS["goto_speed"]))
    factor = float(settings.get("meters_per_speed_sec", DEFAULT_SETTINGS["meters_per_speed_sec"]))
    max_dur = float(settings.get("max_step_duration_s", DEFAULT_SETTINGS["max_step_duration_s"]))
    duration = min(max(0.22, distance_m / max(1e-6, speed * factor)), max_dur)
    return speed, round(duration, 2), speed * duration * factor


def navigate_to(
    memory: SpatialMemory,
    target_name: str,
    *,
    status_fn: Callable[[], dict[str, Any]],
    rotate_fn: Callable[[float], Any],
    move_fn: Callable[[str, float, float], Any],
    stop_fn: Callable[[], Any] | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    max_corrections: int = 2,
) -> dict[str, Any]:
    """Navigate to a remembered place using IMU-closed-loop turns + estimated forward legs.

    Real safety: refuses low battery, long routes, or unknown destinations. Returns a
    structured result; never claims precise SLAM arrival — reports estimated residual.
    """
    settings = memory.settings()
    target = memory.find_place(target_name)
    if target is None:
        places = memory.list_places()
        names = "、".join(p["name"] for p in places[:10])
        hint = f"已记住：{names}" if names else "还没有记住任何地点，先带我到一个地方说「记住这里叫书桌」。"
        return {"ok": False, "error": f"没有找到叫「{target_name}」的地方。{hint}"}
    try:
        st = status_fn() or {}
    except Exception as exc:  # noqa: BLE001
        return {"ok": False, "error": f"无法读取小身体状态：{exc}"}
    battery = st.get("battery")
    min_batt = float(settings.get("min_battery_pct", DEFAULT_SETTINGS["min_battery_pct"]))
    if battery is not None and float(battery) < min_batt:
        return {"ok": False, "error": f"小身体电量只有 {battery}%，低于导航安全阈值 {min_batt:.0f}%，先给它充电再让我走哦～"}
    yaw0 = parse_angle(st.get("yaw"))
    if yaw0 is None:
        return {"ok": False, "error": "读不到小身体的 IMU 朝向（yaw），为了安全先不移动。"}
    memory.sync_yaw(yaw0)
    anchor = memory.anchor_yaw()
    if anchor is None:
        memory.sync_yaw(yaw0)
        anchor = memory.anchor_yaw() or yaw0
    pose = memory.pose_snapshot()
    start_pose = dict(pose)
    dx0 = float(target["x"]) - float(pose.get("x") or 0.0)
    dy0 = float(target["y"]) - float(pose.get("y") or 0.0)
    route_dist = math.hypot(dx0, dy0)
    max_route = float(settings.get("max_route_distance_m", DEFAULT_SETTINGS["max_route_distance_m"]))
    if route_dist > max_route:
        return {"ok": False, "error": f"按记忆估算「{target['name']}」离我现在约 {route_dist:.2f}m，超过短距离导航上限 {max_route:.1f}m。我不敢盲走这么远，靠近一点或分几次走更稳妥。"}
    tol = float(settings.get("arrive_tolerance_m", DEFAULT_SETTINGS["arrive_tolerance_m"]))
    actions: list[str] = []
    yaw = yaw0
    moves = 0
    turns = 0
    last_error = ""
    try:
        for _round in range(max(1, int(max_corrections))):
            pose = memory.pose_snapshot()
            dx = float(target["x"]) - float(pose.get("x") or 0.0)
            dy = float(target["y"]) - float(pose.get("y") or 0.0)
            dist = math.hypot(dx, dy)
            if dist <= tol:
                break
            desired_heading = math.degrees(math.atan2(dy, dx))
            cur_heading = wrap180(yaw - anchor)
            delta = wrap180(desired_heading - cur_heading)
            if abs(delta) > 7.0:
                # IMU 闭环原地转向（xgolib rotate_by）；单次最多 180°
                delta_cmd = wrap180(delta)
                actions.append(f"原地转 {delta_cmd:+.1f}°")
                rotate_fn(round(delta_cmd, 1))
                turns += 1
                sleep_fn(0.3)
                st2 = status_fn() or {}
                yaw2 = parse_angle(st2.get("yaw"))
                yaw = yaw2 if yaw2 is not None else yaw
                memory.record_rotate(delta_cmd)
                if yaw2 is not None:
                    memory.sync_yaw(yaw)
            pose = memory.pose_snapshot()
            dx = float(target["x"]) - float(pose.get("x") or 0.0)
            dy = float(target["y"]) - float(pose.get("y") or 0.0)
            dist = math.hypot(dx, dy)
            if dist <= tol:
                break
            speed, duration, nominal = plan_move_duration(dist, settings)
            actions.append(f"前进 {nominal:.2f}m（速度 {speed:.0f}，{duration:.2f}s，估算）")
            yb = yaw
            move_fn("forward", speed, duration)
            moves += 1
            sleep_fn(0.3)
            st3 = status_fn() or {}
            ya = parse_angle(st3.get("yaw"))
            yaw = ya if ya is not None else yb
            memory.record_move("forward", speed, duration, yaw_before=yb, yaw_after=yaw)
        # orient as remembered at destination
        pose = memory.pose_snapshot()
        final_dist = math.hypot(float(target["x"]) - float(pose.get("x") or 0.0), float(target["y"]) - float(pose.get("y") or 0.0))
        target_heading = float(target.get("heading") or 0.0)
        cur_heading = wrap180(yaw - anchor)
        dtheta = wrap180(target_heading - cur_heading)
        if final_dist <= max(tol * 1.8, 0.14) and abs(dtheta) > 9.0:
            actions.append(f"转身 {dtheta:+.1f}°朝向记忆中的方向")
            rotate_fn(round(dtheta, 1))
            turns += 1
            sleep_fn(0.3)
            st4 = status_fn() or {}
            ya = parse_angle(st4.get("yaw"))
            if ya is not None:
                yaw = ya
                memory.sync_yaw(yaw)
        pose = memory.pose_snapshot()
        final_dist = math.hypot(float(target["x"]) - float(pose.get("x") or 0.0), float(target["y"]) - float(pose.get("y") or 0.0))
        arrived = final_dist <= max(tol * 1.8, 0.14)
        if arrived:
            memory.mark_arrived(target["name"])
        summary = {
            "ok": arrived,
            "arrived": arrived,
            "target": target["name"],
            "planned_distance_m": round(route_dist, 3),
            "estimated_remaining_m": round(final_dist, 3),
            "moves": moves,
            "turns": turns,
            "actions": actions,
            "pose": pose,
            "battery": battery,
            "note": "按步速估算到达，不是激光/SLAM 精确定位；误差会累积。",
        }
        if not arrived:
            summary["error"] = f"我按估算朝「{target['name']}」走了 {moves} 步，但估算还差约 {final_dist:.2f}m；可能打滑或地面阻力不同，我先停下来不乱走了。"
        return summary
    except Exception as exc:  # noqa: BLE001
        last_error = str(exc)
        try:
            if stop_fn is not None:
                stop_fn()
        except Exception:
            pass
        return {"ok": False, "error": f"走到一半出了点状况，已尝试停下：{last_error}", "actions": actions, "moves": moves, "turns": turns}
