"""Configuration loader for whale-pet (runtime/config.json with defaults)."""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_CONFIG_PATH = ROOT / "runtime" / "config.json"

DEFAULT_CONFIG: dict[str, Any] = {
    "schemaVersion": 1,
    "host": {
        "heartbeatStaleMs": 12000,
        "stateFile": "runtime/state.json",
        "environmentFile": "runtime/environment.json",
    },
    "pet": {
        "spriteSize": 220,
        "windowWidth": 320,
        "windowHeight": 360,
        "alwaysOnTop": True,
        "autostart": True,
        "clickThrough": False,
        "startPosition": {"x": None, "y": None},
        # 桌宠进程防卡死：LRU 帧缓存上限、心跳过期阈值、僵死后重启冷却（毫秒）。
        "pixmapCacheSize": 96,
        "heartbeatStaleMs": 15000,
        "restartCooldownMs": 5000,
    },
    "animation": {
        "autonomousIntervalMinSec": 8,
        "autonomousIntervalMaxSec": 30,
        "sleepAfterIdleSec": 120,
        "nightSleepAfterIdleSec": 75,
        "ignoreLongAfterSec": 60,
        "blinkIntervalMinSec": 4,
        "blinkIntervalMaxSec": 9,
        "emotionDurationMs": 2200,
        "bubbleDurationMs": 4500,
        # Cross-dissolve looks like ghosting on posed clips, so it is off by
        # default; continuity comes from neutral-bookended clips instead.
        "crossfadeMs": 0,
        "peekMouseCooldownSec": 6.0,
        "peekMouseWindowMs": 900,
        "environmentStaleSec": 1800,
        # The old `transition` clip is a turn-around that read as random
        # spinning on every host state change. Never insert it implicitly.
        "transitionOnSwitch": False,
        # Gesture loops start and end in the same relaxed neutral pose. Let a
        # running gesture finish before switching to another host state so
        # thinking -> typing -> writing reads like one continuous character.
        "finishGestureBeforeSwitch": True,
        "nightStartHour": 22,
        "nightEndHour": 7,
        "typingSuppress": True,
        "autonomousWeights": {
            "swim_cycle": 1.2,
            "blow_bubbles": 1.2,
            "spin": 0.0,
            "belly_up": 0.8,
            "stretch": 0.8,
            "scratch": 0.7,
            "yawn": 0.8,
            "talk_to_self": 1.0,
            "look_around": 1.2,
            "chase_tail": 0.0,
            "splash": 1.0,
            "bounce_happy": 1.0,
            "dance_spin": 0.0,
            "jump_high": 0.8,
            "tail_wag": 1.2,
            "nod_yes": 0.9,
            "shake_head": 0.7,
            "bow_thanks": 0.7,
            "sing_song": 0.9,
            "sigh": 0.8,
            "ear_twitch": 1.4,
            "giggle": 1.0,
            "drowsy": 0.6,
            "wave_hello": 0.9,
            "eat_rice": 1.2,
            "play_ball": 1.1,
            "nap_sleep": 0.7,
            "peek_mouse": 0.0,
        },
        "nightWeights": {
            "yawn": 2.4,
            "swim_cycle": 0.5,
            "spin": 0.0,
            "chase_tail": 0.0,
            "belly_up": 0.6,
            "stretch": 0.7,
            "talk_to_self": 0.5,
            "look_around": 0.7,
            "splash": 0.5,
            "blow_bubbles": 0.6,
            "scratch": 0.6,
            "ear_twitch": 0.8,
            "giggle": 0.5,
            "drowsy": 2.2,
            "wave_hello": 0.5,
            "bounce_happy": 0.5,
            "dance_spin": 0.0,
            "jump_high": 0.3,
            "tail_wag": 0.6,
            "nod_yes": 0.5,
            "shake_head": 0.4,
            "bow_thanks": 0.4,
            "sing_song": 0.4,
            "sigh": 1.4,
            "eat_rice": 0.4,
            "play_ball": 0.3,
            "nap_sleep": 1.6,
        },
        # Curated little routines for idle time: instead of only isolated
        # random gestures, sometimes she plays through a short cute sequence
        # using existing real animation tracks (each step plays once).
        "activityRoutineChance": 0.55,
        "activityChains": [
            {"name": "泡泡小剧场", "tracks": ["blow_bubbles", "giggle", "bounce_happy"]},
            {"name": "犯困三连", "tracks": ["stretch", "yawn", "drowsy"]},
            {"name": "哼歌摇尾巴", "tracks": ["sing_song", "tail_wag", "giggle"]},
            {"name": "东张西望", "tracks": ["look_around", "ear_twitch", "wave_hello"]},
            {"name": "摸鱼时间", "tracks": ["sigh", "talk_to_self", "scratch"]},
            {"name": "卖个萌", "tracks": ["nod_yes", "bow_thanks", "giggle"]},
            {"name": "饭后玩耍", "tracks": ["splash", "bounce_happy", "blow_bubbles"]},
            {"name": "睡前慢摇", "tracks": ["tail_wag", "stretch", "yawn"], "night": True},
            {"name": "晚安安静", "tracks": ["look_around", "drowsy"], "night": True},
            {"name": "干饭时光", "tracks": ["eat_rice", "giggle", "tail_wag"]},
            {"name": "玩球时间", "tracks": ["play_ball", "bounce_happy", "giggle"]},
            {"name": "饭困午睡", "tracks": ["nap_sleep"]},
        ],
    },
    "bubble": {"maxLines": 3, "fontPointSize": 10, "maxWidth": 250},
    "voiceWake": {
        "enabled": True,
        "promptTimeoutSec": 20.0,
        "followupTimeoutSec": 60.0,
        "replyWaitSec": 60.0,
        "endSilenceMs": 2200,
        "replyEndSilenceMs": 2600,
        "maxSpeechSec": 45.0,
        "note": "常驻语音唤醒：说「欧鲸鲸」答应并进入多轮自然语音对话；提问/回复后自动继续听你说完（replyWaitSec 默认为你保留 60 秒思考时间，只有说完停顿 endSilenceMs 后才转文字）；一直没说话就安静回到待命，不会把沉默当成文字。可在托盘或桌宠右键菜单关闭。",
    },
    "voiceInput": {
        "endSilenceMs": 2200,
        "noSpeechTimeoutSec": 25.0,
        "maxSpeechSec": 45.0,
        "continuationWaitSec": 15.0,
        "note": "手动/自动回答时的语音输入：说完后多停顿一会儿才转文字（默认 2.2 秒，允许思考停顿）；话停在“然后/因为…”等没说完处会自动继续听并合并成一句。",
    },
    "proactive": {
        "enabled": True,
        "quietHours": {
            "enabled": True,
            "start": "23:00",
            "end": "07:30",
        },
        "note": "主动交互总开关：关闭后她不再主动说话、冒泡或播报值班员/模式/计时器/感官提醒，你睡觉时不会被打搅；你直接对她说的话、语音唤醒和手动操作仍正常回应。另可开启『夜间自动安静』（默认 23:00–07:30）：总开关开着也会在夜间自动静音，到点自动恢复。状态优先保存在 runtime/proactive_config.json，可在托盘/右键菜单、小书桌或口袋鲸鲸的开关切换。",
    },
    "eyes": {
        "enabled": True,
        "observeIntervalSec": 90,
        "minChangeIntervalSec": 45,
        "staticRefreshSec": 900,
        "freshForDialogueSec": 25,
        "proactive": True,
        "proactiveCooldownSec": 180,
        "keepFrames": 80,
        "cameras": {"local_webcam": True, "robot_dog": True, "home_assistant": True},
        "vision": {"model": "kimi-k2.6", "temperature": 0.6, "thinking": "disabled", "maxTokens": 650, "timeoutSec": 50},
        "hearing": {"enabled": True, "windowSec": 6.0, "recentTtlSec": 600, "keepRecent": 8, "proactiveLoud": True, "loudCooldownSec": 90},
        "note": "鲸鲸的感官：所有她能控制的摄像头（本机摄像头、机器狗小身体、HA camera 实体）都是她的眼睛，常驻观察理解并记住画面；常驻麦克风感知环境声与背景人声（本地转写、不保存原始录音）；可在托盘/右键菜单一起开关。",
    },
    "watchman": {
        "enabled": True,
        "proactive": True,
        "pollIntervalSec": 1.5,
        "notifyJobs": True,
        "notifyDshTurns": True,
        "dshVoiceEnabled": True,
        "minDshTurnSec": 12.0,
        "maxRecentEvents": 40,
        "journalMaxEntries": 300,
        "note": "鲸鲸的任务值班员：盯着后台训练/导出等长任务、即梦批次和 DSH 长会话，结束后主动冒泡/语音汇报，忙时排队补报。dshVoiceEnabled 是独立的『DSH 任务完成语音播报』开关（默认开）：开启时即使自动朗读关着也会朗读 DSH 任务完成播报；关闭时只冒泡不朗读；仍遵守主动交互总开关与夜间自动安静。状态保存在 runtime/task_voice_config.json。",
    },
    "loginGuard": {
        "enabled": True,
        "proactive": True,
        "ensurePersistCookies": True,
        "pollIntervalSec": 1.2,
        "cooldownSec": 900,
        "maxRecentEvents": 30,
        "watchSites": {
            "jimeng.jianying.com": "即梦AI",
            "www.pixellab.ai": "PixelLab",
            "open.feishu.cn": "飞书开放平台",
        },
        "note": "登录小管家（轻量安全版）：确保 DSH 浏览器登录态持久化并在需要重新登录/人机验证时提醒；绝不保存密码、验证码或 Cookie 内容，不自动登录。",
    },
    "theme": {
        "fontFamily": "Microsoft YaHei UI",
        "fallbackFontFamily": "Segoe UI",
        "ink": "#182440",
        "deepBlue": "#586AB0",
        "cyan": "#98AAE8",
        "foam": "#F2F7FF",
        "coral": "#F7B5C8",
        "sun": "#FFD166",
        "muted": "#6E7EA8",
        "radius": 14,
        "spacing": 8,
    },
}


def deep_merge(base: dict, override: dict) -> dict:
    """Recursively merge override into base; non-dict values replace."""
    out = copy.deepcopy(base)
    for key, value in (override or {}).items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = deep_merge(out[key], value)
        else:
            out[key] = copy.deepcopy(value)
    return out


def load_config(
    path: str | os.PathLike | None = None,
    base_dir: str | os.PathLike | None = None,
) -> dict[str, Any]:
    """Load runtime/config.json if present, merged over defaults.

    ``base_dir`` lets callers pass a relative config path and have it resolved
    against the whale-pet directory.  Relative runtime file paths inside the
    config are resolved by the consumer against the same base directory.
    """
    if path:
        cfg_path = Path(path)
        if base_dir is not None and not cfg_path.is_absolute():
            cfg_path = Path(base_dir) / cfg_path
    else:
        env_path = os.environ.get("WHALE_PET_CONFIG")
        cfg_path = Path(env_path) if env_path else Path(base_dir) / "runtime" / "config.json" if base_dir is not None else DEFAULT_CONFIG_PATH
    user: dict[str, Any] = {}
    if cfg_path.exists():
        try:
            user = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
        except Exception:
            user = {}
    return deep_merge(DEFAULT_CONFIG, user)
