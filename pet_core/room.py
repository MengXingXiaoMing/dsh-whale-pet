"""鲸鲸的小屋：电子宠物养成（小鱼干、亲密度、等级、装饰、每日签到）。

只保存轻量状态（JSON），不包含任何训练/模型内容。网页/手机端通过 /api/room/* 或 /api/pocket/room 访问；
玩伴服务（一起动一动/你画我猜/英语角）完成后会调 reward() 给小屋发小鱼干。
"""
from __future__ import annotations

import json
import logging
import os
import random
import threading
import time
from pathlib import Path
from typing import Any

log = logging.getLogger("whale_pet.room")

DEFAULT_ROOM: dict[str, Any] = {"enabled": True, "startCoins": 12, "maxMood": 100}

ITEM_CATALOG: list[dict[str, Any]] = [
    {"id": "star_lamp", "name": "小海星台灯", "price": 0, "desc": "暖黄色的光，像海底的小太阳", "zone": "desk"},
    {"id": "plush_whale", "name": "鲸鱼抱枕", "price": 0, "desc": "软乎乎的，鲸鲸最喜欢抱着它", "zone": "bed"},
    {"id": "shell_plant", "name": "贝壳小盆栽", "price": 10, "desc": "一株会随海风轻轻摇的绿芽", "zone": "window"},
    {"id": "fairy_lights", "name": "星星串灯", "price": 14, "desc": "一闪一闪，像把星星挂进了屋里", "zone": "wall"},
    {"id": "tea_set", "name": "鲸鲸下午茶", "price": 16, "desc": "一杯热可可配小饼干，暖暖的", "zone": "desk"},
    {"id": "record_player", "name": "唱片机", "price": 22, "desc": "会转的小唱片，放海浪和鲸歌", "zone": "shelf"},
    {"id": "bookshelf", "name": "小书架", "price": 24, "desc": "摆着主人送的第一本书", "zone": "wall"},
    {"id": "cat_cushion", "name": "猫猫坐垫", "price": 18, "desc": "鲸鲸说它有点像隔壁的小猫", "zone": "floor"},
    {"id": "rain_curtain", "name": "雨滴窗帘", "price": 20, "desc": "下雨天会跟着真实天气亮起来", "zone": "window"},
    {"id": "treasure_chest", "name": "宝藏小箱子", "price": 30, "desc": "里面装着你们一起攒下的小鱼干和回忆", "zone": "floor"},
]
ITEM_BY_ID = {i["id"]: i for i in ITEM_CATALOG}

MOOD_LABELS = [(85, "超级开心"), (65, "开心"), (45, "还不错"), (25, "有点想主人"), (0, "蔫蔫的")]


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return None


def _write_json_atomic(path: Path, data: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}.{threading.get_ident()}")
    tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
    os.replace(tmp, path)


def _clamp(v: Any, lo: float, hi: float, default: float) -> float:
    try:
        x = float(v)
    except Exception:
        return default
    return max(lo, min(hi, x))


def _level_from_exp(exp: int) -> dict[str, Any]:
    exp = max(0, int(exp))
    level = 1
    need = 10
    remaining = exp
    while remaining >= need and level < 99:
        remaining -= need
        level += 1
        need = int(round(need * 1.35)) + 2
    return {"level": level, "levelExp": remaining, "nextLevelExp": need, "progress": round(remaining / max(1, need), 3)}


class RoomService:
    def __init__(self, base_dir: Path | str, config: dict[str, Any] | None = None, *, clock: Any | None = None, rng: random.Random | None = None):
        self.base_dir = Path(base_dir).resolve()
        self.runtime = self.base_dir / "runtime"
        self.dir = self.runtime / "room"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.state_path = self.dir / "state.json"
        if config is None:
            config = _read_json(self.runtime / "config.json") or {}
        rcfg = config.get("room") if isinstance(config, dict) else None
        self.cfg = dict(DEFAULT_ROOM)
        if isinstance(rcfg, dict):
            self.cfg.update(rcfg)
        self.enabled = bool(self.cfg.get("enabled", True))
        self.start_coins = int(_clamp(self.cfg.get("startCoins", 12), 0, 10000, 12))
        self.max_mood = int(_clamp(self.cfg.get("maxMood", 100), 20, 100, 100))
        self._clock = clock or time.time
        self.rng = rng or random.Random()
        self._lock = threading.RLock()
        self._state = self._load_or_init()

    def _today(self) -> str:
        return time.strftime("%Y-%m-%d", time.localtime(self._clock()))

    def _default_state(self) -> dict[str, Any]:
        now = self._clock()
        return {
            "schemaVersion": 1,
            "coins": self.start_coins,
            "lifetimeCoins": self.start_coins,
            "exp": 0,
            "affinity": 1,
            "mood": 72,
            "owned": ["star_lamp", "plush_whale"],
            "equipped": ["star_lamp", "plush_whale"],
            "lastCheckinDate": "",
            "streak": 0,
            "lastFedAt": 0.0,
            "lastPetAt": 0.0,
            "createdAt": now,
            "updatedAt": now,
            "stats": {"fed": 0, "petted": 0, "checkins": 0, "coinsEarned": 0, "itemsBought": 0, "rewards": 0},
            "recent": [],
        }

    def _load_or_init(self) -> dict[str, Any]:
        data = _read_json(self.state_path)
        default = self._default_state()
        if not isinstance(data, dict):
            st = default
        else:
            st = {**default, **data}
            st["stats"] = {**default["stats"], **(data.get("stats") if isinstance(data.get("stats"), dict) else {})}
            if not isinstance(st.get("owned"), list):
                st["owned"] = list(default["owned"])
            owned = [str(x) for x in st["owned"] if str(x) in ITEM_BY_ID]
            for d in default["owned"]:
                if d not in owned:
                    owned.append(d)
            st["owned"] = owned
            if not isinstance(st.get("equipped"), list):
                st["equipped"] = list(default["equipped"])
            st["equipped"] = [str(x) for x in st["equipped"] if str(x) in owned]
            if not isinstance(st.get("recent"), list):
                st["recent"] = []
        try:
            _write_json_atomic(self.state_path, st)
        except Exception:
            pass
        return st

    def _persist(self) -> None:
        with self._lock:
            self._state["updatedAt"] = self._clock()
            data = json.loads(json.dumps(self._state, ensure_ascii=False))
        try:
            _write_json_atomic(self.state_path, data)
        except Exception:
            log.debug("persist room state failed", exc_info=True)

    def _log_recent_locked(self, text: str) -> None:
        now = self._clock()
        self._state["recent"].append({"at": now, "text": text[:120]})
        self._state["recent"] = self._state["recent"][-30:]

    def _mood_drift_locked(self, now: float) -> None:
        """长时间没人陪，心情会慢慢降一点；但不会掉光，也不会道德绑架主人。"""
        last = float(self._state.get("lastTickAt") or self._state.get("updatedAt") or now)
        hours = max(0.0, (now - last) / 3600.0)
        if hours >= 1.0 and now - last < 7 * 86400:
            drop = min(18.0, hours * 1.2)
            self._state["mood"] = max(35.0, float(self._state.get("mood", 72)) - drop)
        self._state["lastTickAt"] = now

    def _mood_label(self, mood: float) -> str:
        for threshold, label in MOOD_LABELS:
            if mood >= threshold:
                return label
        return MOOD_LABELS[-1][1]

    def _view_locked(self) -> dict[str, Any]:
        now = self._clock()
        self._mood_drift_locked(now)
        st = self._state
        level = _level_from_exp(int(st.get("exp", 0)))
        items = []
        for item in ITEM_CATALOG:
            items.append({**item, "owned": item["id"] in st["owned"], "equipped": item["id"] in st["equipped"]})
        today = self._today()
        can_checkin = st.get("lastCheckinDate") != today
        return {
            "ok": True, "enabled": self.enabled, "updatedAt": now,
            "coins": int(st["coins"]), "lifetimeCoins": int(st.get("lifetimeCoins", st["coins"])),
            "exp": int(st.get("exp", 0)), **level,
            "affinity": int(st.get("affinity", 1)),
            "mood": round(float(st.get("mood", 72)), 1), "moodLabel": self._mood_label(float(st.get("mood", 72))),
            "owned": list(st["owned"]), "equipped": list(st["equipped"]),
            "items": items, "canCheckin": can_checkin, "streak": int(st.get("streak", 0)),
            "stats": dict(st.get("stats", {})), "recent": list(st.get("recent", []))[-15:],
            "rules": {"feedCost": 2, "feedMood": 8, "petMood": 4, "petAffinity": 1, "checkinCoins": 5, "exerciseCoins": 3, "drawGuessCoins": 2, "quizCoins": 1},
        }

    def state(self) -> dict[str, Any]:
        with self._lock:
            v = self._view_locked()
            return v

    def status(self) -> dict[str, Any]:
        with self._lock:
            self._mood_drift_locked(self._clock())
            return self._view_locked()

    def _add_exp_locked(self, amount: int, reason: str) -> None:
        st = self._state
        before = _level_from_exp(int(st.get("exp", 0)))["level"]
        st["exp"] = int(st.get("exp", 0)) + max(0, int(amount))
        after = _level_from_exp(int(st["exp"]))["level"]
        if after > before:
            st["affinity"] = min(99, int(st.get("affinity", 1)) + 1)
            self._log_recent_locked(f"长大啦！鲸鲸升到 Lv.{after} 了～（{reason}）")

    def reward(self, kind: str, amount: int, reason: str) -> dict[str, Any]:
        """玩伴/活动奖励：发小鱼干 + 经验 + 心情变好。"""
        amount = max(0, min(100, int(amount or 0)))
        with self._lock:
            now = self._clock()
            self._mood_drift_locked(now)
            st = self._state
            st["coins"] = int(st.get("coins", 0)) + amount
            st["lifetimeCoins"] = int(st.get("lifetimeCoins", 0)) + amount
            st["mood"] = min(self.max_mood, float(st.get("mood", 72)) + 3 + amount)
            self._add_exp_locked(amount * 2, reason)
            st["stats"]["coinsEarned"] = int(st["stats"].get("coinsEarned", 0)) + amount
            st["stats"]["rewards"] = int(st["stats"].get("rewards", 0)) + 1
            self._log_recent_locked(f"获得 {amount} 条小鱼干：{reason}")
            self._persist()
            return {"ok": True, "coins": int(st["coins"]), "exp": int(st["exp"]), "mood": round(float(st["mood"]), 1)}

    def perform(self, action: str, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        p = payload if isinstance(payload, dict) else {}
        act = str(action or "").strip().lower()
        now = self._clock()
        with self._lock:
            self._mood_drift_locked(now)
            st = self._state
            if not self.enabled:
                return {"ok": False, "error": "room_disabled", "message": "鲸鲸的小屋暂时关闭啦～"}
            if act in ("state", "status", "refresh"):
                return self._view_locked()
            if act in ("checkin", "check_in", "sign"):
                today = self._today()
                if st.get("lastCheckinDate") == today:
                    return {"ok": False, "error": "already_checked_in", "message": "今天已经签到过啦，明天再来找鲸鲸玩吧～", "state": self._view_locked()}
                yesterday = time.strftime("%Y-%m-%d", time.localtime(now - 86400))
                st["streak"] = int(st.get("streak", 0)) + 1 if st.get("lastCheckinDate") == yesterday else 1
                st["lastCheckinDate"] = today
                st["stats"]["checkins"] = int(st["stats"].get("checkins", 0)) + 1
                bonus = 2 if int(st["streak"]) >= 7 and int(st["streak"]) % 7 == 0 else 0
                gain = 5 + bonus
                st["coins"] = int(st.get("coins", 0)) + gain
                st["lifetimeCoins"] = int(st.get("lifetimeCoins", 0)) + gain
                st["stats"]["coinsEarned"] = int(st["stats"].get("coinsEarned", 0)) + gain
                st["mood"] = min(self.max_mood, float(st.get("mood", 72)) + 5)
                self._add_exp_locked(4, "每日签到")
                self._log_recent_locked(f"每日签到：+{gain} 小鱼干（连续 {st['streak']} 天）")
                self._persist()
                msg = f"签到成功！获得 {gain} 条小鱼干～连续签到 {st['streak']} 天啦" + ("，还有连续奖励！" if bonus else "。")
                return {"ok": True, "message": msg, "gain": gain, "state": self._view_locked()}
            if act in ("feed", "snack"):
                cost = 2
                if int(st.get("coins", 0)) < cost:
                    return {"ok": False, "error": "not_enough_coins", "message": "小鱼干不够啦～完成任务、签到或和鲸鲸玩一玩就能赚到哦～", "state": self._view_locked()}
                st["coins"] = int(st["coins"]) - cost
                st["lastFedAt"] = now
                st["stats"]["fed"] = int(st["stats"].get("fed", 0)) + 1
                st["mood"] = min(self.max_mood, float(st.get("mood", 72)) + 8)
                self._add_exp_locked(3, "投喂小鱼干")
                self._log_recent_locked("主人投喂了一条小鱼干，鲸鲸开心地摇尾巴～（-2 小鱼干）")
                self._persist()
                msg = self.rng.choice(["啊呜～小鱼干好香！谢谢主人～", "喵呜……不对，是鲸呜！小鱼干最喜欢啦～", "谢谢主人的小鱼干！鲸鲸活力满满～"])
                return {"ok": True, "message": msg, "state": self._view_locked()}
            if act in ("pet", "摸摸"):
                st["lastPetAt"] = now
                st["stats"]["petted"] = int(st["stats"].get("petted", 0)) + 1
                st["mood"] = min(self.max_mood, float(st.get("mood", 72)) + 4)
                st["affinity"] = min(99, int(st.get("affinity", 1)) + 1)
                self._add_exp_locked(1, "被主人摸摸头")
                self._log_recent_locked("主人摸了摸鲸鲸的头，她眯起眼睛蹭了蹭～")
                self._persist()
                msg = self.rng.choice(["嘿嘿，被主人摸摸头啦～最喜欢主人了！", "咕噜咕噜～再摸一下嘛～", "蹭蹭主人～今天也要开开心心的！"])
                return {"ok": True, "message": msg, "state": self._view_locked()}
            if act in ("buy", "purchase"):
                item_id = str(p.get("item") or p.get("itemId") or "").strip()
                item = ITEM_BY_ID.get(item_id)
                if not item:
                    return {"ok": False, "error": "unknown_item", "message": "没有这件装饰哦～"}
                if item_id in st["owned"]:
                    return {"ok": False, "error": "already_owned", "message": "这件装饰已经在小屋里啦～", "state": self._view_locked()}
                price = int(item["price"])
                if int(st.get("coins", 0)) < price:
                    return {"ok": False, "error": "not_enough_coins", "message": f"小鱼干还差 {price - int(st.get('coins', 0))} 条～再和鲸鲸玩一玩吧！", "state": self._view_locked()}
                st["coins"] = int(st["coins"]) - price
                st["owned"].append(item_id)
                st["stats"]["itemsBought"] = int(st["stats"].get("itemsBought", 0)) + 1
                self._log_recent_locked(f"小屋添置了新家具：{item['name']}（-{price} 小鱼干）")
                self._persist()
                return {"ok": True, "message": f"买到「{item['name']}」啦！已经放进小屋，点一下就能摆出来～", "state": self._view_locked()}
            if act in ("equip", "unequip", "toggle_item"):
                item_id = str(p.get("item") or p.get("itemId") or "").strip()
                item = ITEM_BY_ID.get(item_id)
                if not item:
                    return {"ok": False, "error": "unknown_item", "message": "没有这件装饰哦～"}
                if item_id not in st["owned"]:
                    return {"ok": False, "error": "not_owned", "message": "还没有这件装饰呢，先去商店看看吧～", "state": self._view_locked()}
                if act == "equip" or (act == "toggle_item" and item_id not in st["equipped"]):
                    if item_id not in st["equipped"]:
                        st["equipped"].append(item_id)
                    msg = f"把「{item['name']}」摆出来啦～"
                else:
                    st["equipped"] = [x for x in st["equipped"] if x != item_id]
                    msg = f"把「{item['name']}」收起来啦～"
                self._persist()
                return {"ok": True, "message": msg, "state": self._view_locked()}
            if act in ("rename",):
                # 暂不支持改名，保留占位错误避免静默成功
                return {"ok": False, "error": "unsupported", "message": "鲸鲸就叫鲸鲸呀～"}
            return {"ok": False, "error": "unknown_action", "message": "小屋不支持这个动作哦（可用：checkin/feed/pet/buy/toggle_item）"}


def format_room_text(st: dict[str, Any]) -> str:
    if not isinstance(st, dict):
        return "鲸鲸的小屋还没有状态。"
    return (
        f"【鲸鲸的小屋】Lv.{st.get('level')}（经验 {st.get('levelExp')}/{st.get('nextLevelExp')}）｜小鱼干 {st.get('coins')} 条｜亲密度 {st.get('affinity')}｜心情 {st.get('moodLabel')}（{st.get('mood')}）\n"
        f"已拥有装饰：{'、'.join(i['name'] for i in st.get('items', []) if i.get('owned')) or '无'}；摆出来：{'、'.join(i['name'] for i in st.get('items', []) if i.get('equipped')) or '无'}\n"
        f"每日签到：{'可以签到' if st.get('canCheckin') else '今天已签到'}（连续 {st.get('streak', 0)} 天）；累计被投喂 {st.get('stats', {}).get('fed', 0)} 次、被摸头 {st.get('stats', {}).get('petted', 0)} 次。\n"
        "打开「鲸鲸的小屋」页面（托盘/右键菜单或 /hub/#room）即可投喂、摸头、签到、买装饰。完成任务、和鲸鲸动一动/画画/英语角能赚小鱼干。"
    )
