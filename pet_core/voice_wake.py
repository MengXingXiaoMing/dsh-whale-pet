"""鲸鲸的常驻耳朵：像小爱同学一样喊「欧鲸鲸」就能唤醒并自然对话。

结构分两层：
1. `WakeConversationMachine`：纯逻辑状态机（无 Qt / 无音频 / 无模型，方便单测）
   - standby：常驻等唤醒词；听到「欧鲸鲸」→ wake；「欧鲸鲸，帮我…」→ 直接 wake + 任务
   - conversation（task）：唤醒应答后等主人发布任务；超时（默认 7s）或说「算了/取消/没事了」
     就取消回到 standby；听到任务 → command（进入 busy）
   - conversation（followup）：完成一轮任务并说完话后，自动再等几秒让主人接着聊，
     不用重复喊唤醒词；超时则安静回到 standby
   - busy / manual / off：不识别，丢弃麦克风帧，避免听到她自己的 TTS 或处理中杂音
2. `VoiceWakeController(QObject)`：常驻麦克风采集 + Silero VAD 断句 + 本地 faster-whisper
   识别（与手动语音输入共用同一个本地模型），发出 wakeDetected / commandHeard /
   cancelled / stateChanged / notice 信号；音频只在本机处理。
"""
from __future__ import annotations

import json
import logging
import math
import os
import queue
import re
import threading
import time
from difflib import SequenceMatcher
from functools import lru_cache
from pathlib import Path
from typing import Any

import numpy as np
from PyQt6.QtCore import QObject, pyqtSignal

from pet_core.voice_input import (
    FRAME_SAMPLES,
    PUNCTUATION_PROMPT,
    SAMPLE_RATE,
    SpeechEndpointDetector,
    StreamingSileroVad,
    VoiceInputEngine,
    _resample,
    join_transcript,
    looks_unfinished,
    restore_punctuation,
)
from pet_core.hearing import append_hearing_event, is_trivial_hearing_text

log = logging.getLogger("whale_pet.voice_wake")

try:
    from pypinyin import Style as _PinyinStyle, lazy_pinyin as _lazy_pinyin
except Exception:  # pragma: no cover - 缺库时退回下面的汉字集合匹配
    _PinyinStyle = None
    _lazy_pinyin = None

# 拼音拟合参数：目标「欧鲸鲸」= ou + jing + jing。
# 真实 ASR 把生僻专名识别成的都是句首“欧/哦/噢/奥…”+ 两个声母为 j 的音节：
#   ing/in/un（晶/京/静/精/金/津/君/俊…）；第二个音节还常见 ie（姐/杰/洁/解…）。
_WAKE_PINYIN_PREFIXES = {"ou", "o", "ao"}
_WAKE_TAIL_FIRST_FINALS = {"ing", "in", "un"}
_WAKE_TAIL_SECOND_FINALS = {"ing", "in", "un", "ie"}
_LEADING_FILLER_PINYIN = {"n", "ng", "en", "m", "a", "ai", "ei", "wei", "hei", "ha", "hai", "yo", "e", "wu", "na", "ge", "nei", "le"}
_FINAL_SIM = {"ing": 1.0, "in": 0.93, "un": 0.84, "ie": 0.82}

# 呼名匹配：句首的“欧/鸥/哦/噢/呕/藕/偶（可带小/喊/喂等垫音）+ 两个 jing/jin/jun/jie 音节的字”。
# 不再用有限的固定别名表：实测远端/小声时 Whisper 会把“欧鲸鲸”识别成
# 欧晶晶/欧君姐/欧俊俊/欧津津/哦静静/欧金金…，按音节集合 + 句首约束能覆盖这些真实变体，
# 同时仍然拒绝单独“鲸鲸/鲸鲸鲸”、句中提到鲸鲸、以及“轻轻/青青/清清/卿卿”等。
_WAKE_PREFIXES: tuple[str, ...] = tuple(sorted({
    "小欧", "小鸥", "小哦", "小噢", "小呕", "小藕", "小偶",
    "欧", "鸥", "哦", "噢", "呕", "藕", "偶", "奥",
}, key=len, reverse=True))
_WAKE_FIRST_CHARS = set(
    "鲸晶京精菁婧睛景璟静淨净靖境敬镜劲金津君俊军均钧筠峻骏菌锦紧谨近斤今巾襟仅尽进晋禁兢经惊径竟靓儆憬泾旌"
    "晶璟菁婧靜鏡勁錦謹進經驚徑競靚鯨"
)
_WAKE_SECOND_CHARS = _WAKE_FIRST_CHARS | set("姐结洁杰接捷睫解借戒届界介价芥接節潔傑")

_LEADING_CALL_FILLERS = ("嗯嗯", "嗯", "啊", "哎", "诶", "喂", "嘿", "那个")
_WAKE_SYLLABLES = _WAKE_FIRST_CHARS | _WAKE_SECOND_CHARS | set("欧鸥哦噢呕藕偶")
_FOLLOWUP_STARTERS = (
    "那", "还有", "再", "然后", "接着", "不过", "可是", "但是", "为什么", "为啥", "怎么", "咋",
    "能不能", "可不可以", "帮我", "请", "请你", "给我", "告诉我", "说说", "说一下", "讲讲",
    "讲个", "说个", "唱首", "放首", "换个", "再来", "再说", "顺便", "对了", "等等",
    "把", "打开", "关闭", "关掉", "查一下", "看看", "取消", "继续", "停下", "停一下", "别说了",
)

_COUNTED_ADDRESS = (
    "在不在呀", "在不在", "在吗", "在嘛", "在么", "你在不在", "你在吗",
    "你好呀", "你好啊", "你好", "哈喽", "嗨喽", "嗨嗨", "喂喂", "喂",
    "嗨", "嘿", "哎", "诶", "嗯嗯", "嗯", "啊", "呀", "哦", "噢", "那个",
)
_WAKE_ONLY_REMAINDERS = {
    "在不在", "在吗", "在嘛", "在么", "你在不在", "你在吗", "你好", "你好呀", "你好啊",
    "嗨", "哈喽", "喂", "在干嘛", "你在干嘛", "在干什么", "你在干什么", "在不在呀",
}
_ADDRESS_PREFIXES = tuple(sorted({
    "在不在呀", "在不在", "在吗", "在嘛", "在么", "你好呀", "你好啊", "你好",
    "哈喽", "嗨喽", "嗨嗨", "喂喂", "喂", "嗨", "嘿", "哎", "诶", "嗯嗯", "嗯",
    "啊", "呀", "哦", "噢", "那个", "请问一下", "请问",
}, key=len, reverse=True))

_CANCEL_CORES = {
    "算了", "算", "算了罢", "取消", "取消掉", "取消任务", "取消吧", "不用", "不用了", "不用啦",
    "不要了", "不要", "不用麻烦了", "不用麻烦", "没事", "没事了", "没事啦", "没有", "没有了",
    "没任务", "没任务了", "没有任务", "不听了", "不说了", "不发布了", "不发了", "不发布",
    "不做了", "不弄了", "不做任务", "不需要了", "不用任务了", "不用做了", "没别的了",
    "先不做了", "先不发了", "不发布任务", "不用了谢谢", "取消谢谢", "不用谢谢",
    "算了谢谢", "不了", "不要", "不弄了", "没什么", "没事情了", "没事情", "没事干",
    "停下", "停", "停一下", "安静", "别说了", "闭嘴",
}
_GOODBYE_CORES = {
    "谢谢", "谢谢你", "谢啦", "谢了", "多谢", "拜拜", "再见", "晚安", "回头见", "下次见",
    "知道了", "明白了", "懂了", "好的", "好", "好了", "行", "可以", "可以了", "行了", "嗯好",
    "好的好的", "ok", "okay", "就到这", "就到这里", "先这样", "结束", "结束吧",
}
_POLITE_PREFIXES = ("谢谢你", "谢谢", "嗯嗯", "嗯", "哦", "噢", "哎", "诶", "好的吧", "好吧", "好的", "好", "那", "那就", "就先", "先", "行了", "行")
_TRAIL_PARTICLES_RE = re.compile(r"(?:吧|啦|呀|啊|哦|哈|呢|嘛|喔)+$")


def compact_text(text: str) -> str:
    """去掉空白、标点和装饰符号，只留中英文数字用于唤醒/结束语匹配。"""
    return re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", str(text or "")).lower()


def _strip_address_prefix(compact: str) -> str:
    changed = True
    while changed and compact:
        changed = False
        for pre in _ADDRESS_PREFIXES:
            if compact.startswith(pre) and len(compact) > len(pre):
                compact = compact[len(pre):]
                changed = True
                break
    return compact


@lru_cache(maxsize=8192)
def pinyin_of_char(ch: str) -> str:
    """单字无声调拼音（如 鲸→jing、哦→o、奥→ao）。缺 pypinyin 时返回空串走汉字集合兜底。"""
    if _lazy_pinyin is None:
        return ""
    try:
        out = _lazy_pinyin(str(ch), style=_PinyinStyle.NORMAL, errors=lambda x: str(x).lower())
        return str(out[0]).lower() if out else ""
    except Exception:
        return ""


def _split_pinyin(py: str) -> tuple[str, str]:
    py = str(py or "").lower()
    for ini in ("zh", "ch", "sh"):
        if py.startswith(ini):
            return ini, py[len(ini):]
    if py and py[0] in "bpmfdtnlgkhjqxrzcsyw":
        return py[0], py[1:]
    return "", py


def _match_wake_prefix_pinyin(compact: str) -> tuple[bool, int, float]:
    """在句首用拼音拟合「欧鲸鲸」：可选垫音 + 可选“小” + ou/o/ao + j(in/ing/un) + j(in/ing/un/ie)。

    返回 (是否命中, 消耗的汉字数, 拟合分数 0~1)。
    """
    n = len(compact)
    if n < 3:
        return False, 0, 0.0
    i = 0
    # 句首口头垫音（嗯/啊/哎/诶/喂/嘿/那个…），至少给呼名留够3个字
    while i < n - 3 and pinyin_of_char(compact[i]) in _LEADING_FILLER_PINYIN:
        i += 1
    # “小欧鲸鲸”里的“小”
    if i < n - 3 and pinyin_of_char(compact[i]) == "xiao":
        i += 1
    if i + 2 >= n:
        return False, 0, 0.0
    p_prefix = pinyin_of_char(compact[i])
    if p_prefix not in _WAKE_PINYIN_PREFIXES:
        return False, 0, 0.0
    p1 = pinyin_of_char(compact[i + 1])
    p2 = pinyin_of_char(compact[i + 2])
    ini1, fin1 = _split_pinyin(p1)
    ini2, fin2 = _split_pinyin(p2)
    if ini1 != "j" or fin1 not in _WAKE_TAIL_FIRST_FINALS:
        return False, 0, 0.0
    if ini2 != "j" or fin2 not in _WAKE_TAIL_SECOND_FINALS:
        return False, 0, 0.0
    prefix_score = 1.0 if p_prefix == "ou" else (0.94 if p_prefix == "o" else 0.88)
    score = round((prefix_score + _FINAL_SIM.get(fin1, 0.8) + _FINAL_SIM.get(fin2, 0.8)) / 3.0, 3)
    return True, i + 3, score


def wake_fit_score(text: str) -> float:
    """给“这句话开头有多像在叫欧鲸鲸”的拼音拟合分（0=不像，1=完全吻合）。用于调试/测试。"""
    compact = compact_text(text)
    if not compact:
        return 0.0
    if _lazy_pinyin is not None:
        ok, _, score = _match_wake_prefix_pinyin(compact)
        return score if ok else 0.0
    ok, _ = _extract_wake_word_by_chars(compact, probe_only=True)
    return 0.85 if ok else 0.0


def _extract_wake_word_by_chars(compact: str, *, probe_only: bool = False) -> tuple[Any, ...]:
    """pypinyin 不可用时的兜底（旧的汉字集合规则）。"""
    stem = compact
    changed = True
    while changed and stem:
        changed = False
        for filler in _LEADING_CALL_FILLERS:
            if stem.startswith(filler) and len(stem) > len(filler):
                stem = stem[len(filler):]
                changed = True
                break
    prefix = ""
    for p in _WAKE_PREFIXES:
        if stem.startswith(p):
            prefix = p
            break
    if not prefix:
        return (False, False) if probe_only else (False, "")
    idx = len(prefix)
    if len(stem) < idx + 2 or stem[idx] not in _WAKE_FIRST_CHARS or stem[idx + 1] not in _WAKE_SECOND_CHARS:
        return (False, False) if probe_only else (False, "")
    if probe_only:
        return True, True
    remainder = stem[idx + 2:]
    if not remainder:
        return True, ""
    cleaned = _strip_address_prefix(remainder)
    if not cleaned or cleaned in _WAKE_ONLY_REMAINDERS or _is_pure_interjection(cleaned) or (len(cleaned) <= 4 and all(ch in _WAKE_SYLLABLES for ch in cleaned)):
        return True, ""
    return True, cleaned


def extract_wake_word(text: str) -> tuple[bool, str]:
    """返回 (是否喊了唤醒词, 唤醒词后面的话/清理后的请求)。

    用**拼音**在句首拟合目标「欧鲸鲸」(ou jing jing)，不要求 ASR 恰好写出某几个汉字：
      可选垫音(嗯/啊/喂/那个…) + 可选“小” + 前缀(ou/o/ao) + 两个声母为 j 的音节
      （第一个韵母 ing/in/un，第二个 ing/in/un/ie）。
    实测能覆盖 欧晶晶/欧京京/欧静静/欧金金/欧精精/欧津津/欧君姐/欧俊俊/哦静静 等真实变体；
    仍然只认句首呼名，拒绝单独“鲸鲸/鲸鲸鲸”、句中提到鲸鲸、以及“轻轻(qing)”“今天(jin tian)”等。
    """
    compact = compact_text(text)
    if not compact:
        return False, ""
    if _lazy_pinyin is None:
        return _extract_wake_word_by_chars(compact, probe_only=False)
    ok, consumed, _score = _match_wake_prefix_pinyin(compact)
    if not ok:
        return False, ""
    tail_py = pinyin_of_char(compact[consumed - 1])
    remainder = compact[consumed:]
    # “欧鲸鲸鲸”这种拖长/重复尾音：最多吃掉两个与第二音节相同的重复字
    extra = 0
    while remainder and len(remainder) > 1 and extra < 2 and pinyin_of_char(remainder[0]) == tail_py:
        remainder = remainder[1:]
        extra += 1
    if remainder and len(remainder) <= 2 and all(pinyin_of_char(ch) == tail_py for ch in remainder):
        return True, ""
    if not remainder:
        return True, ""
    cleaned = _strip_address_prefix(remainder)
    if not cleaned or cleaned in _WAKE_ONLY_REMAINDERS or _is_pure_interjection(cleaned):
        return True, ""
    return True, cleaned


def _compact_with_map(text: str) -> tuple[str, list[int]]:
    chars: list[str] = []
    idx: list[int] = []
    for i, ch in enumerate(str(text or "")):
        if ("0" <= ch <= "9") or ("A" <= ch <= "Z") or ("a" <= ch <= "z") or ("\u4e00" <= ch <= "\u9fff"):
            chars.append(ch.lower())
            idx.append(i)
    return "".join(chars), idx


def extract_wake_word_text(text: str) -> tuple[bool, str]:
    """和 extract_wake_word 同样的呼名匹配，但返回保留原标点/大小写的后续原话。

    例：“欧鲸鲸，帮我看看现在几点？然后告诉我天气。” ->
    (True, "帮我看看现在几点？然后告诉我天气。”)（原样保留中间的逗号/问号，供聊天和记录使用）。
    """
    raw = str(text or "").strip()
    found, cleaned = extract_wake_word(raw)
    if not found:
        return False, ""
    if not cleaned:
        return True, ""
    compact, idx = _compact_with_map(raw)
    start = len(compact) - len(cleaned)
    if not compact or start < 0 or start >= len(idx):
        return True, cleaned
    tail = raw[idx[start]:].strip()
    # 去掉紧跟呼名/垫音后的分隔标点和空白，不动正文里的标点
    tail = tail.lstrip(" \t\r\n，,、；;：:。.!！?？…—")
    if not tail:
        return True, ""
    tail = re.sub(r"\s+", " ", tail)
    return True, tail


def is_followup_addressed(text: str) -> bool:
    """追问窗口里没有喊名字时，只接“明显对着鲸鲸说的追问/请求”，不把自言自语、陈述句当命令。"""
    compact = compact_text(text)
    if not compact:
        return False
    stem = compact
    for filler in ("嗯嗯", "嗯", "啊", "哎", "诶", "哦", "噢", "那个"):
        if stem.startswith(filler) and len(stem) > len(filler):
            stem = stem[len(filler):]
            break
    for pre in _FOLLOWUP_STARTERS:
        if stem.startswith(pre):
            return True
    # 自然的追问/请求（不必死背固定开头）：疑问词、请求/思考引导语出现在句中
    if re.search(r"(为什么|为啥|怎么|怎样|如何|什么|啥|哪个|哪里|哪儿|谁|几时|几点|多少|多久|"
                 r"是不是|能不能|可不可以|要不要|有没有|对不对|好不好|行不行|该不该|值不值)", stem):
        return True
    if re.search(r"(想一想|想想|你觉得|你说说|你说|你帮我|帮我|请你|麻烦你|告诉我|教我|陪我|"
                 r"可以吗|行吗|好不好|试试看|试试|看一下|看看|查一下|继续|再来|换个|别停|不要停)", stem):
        return True
    # “后天呢 / 真的吗 / 然后呢”这类省略主语的短追问
    if stem.endswith(("呢", "吗", "么")) and len(stem) <= 20 and any(k in stem for k in ("后天", "明天", "今天", "刚才", "真的", "然后", "还有", "另外", "这个", "那个", "为什么", "怎么", "是不是", "对不对")):
        return True
    return False


def _is_pure_interjection(compact: str) -> bool:
    if not compact:
        return True
    return all(ch in "嗯啊哦噢呃额唔喂哎诶呀哈嗨呢吗吧嘛喔" for ch in compact)


def classify_conversation_end(text: str) -> str | None:
    """判断是否是结束语音对话的话；返回 'cancel' / 'goodbye' / None。"""
    compact = compact_text(text)
    if not compact or len(compact) > 14:
        return None
    composed = _composition_end(compact)
    if composed is not None:
        return composed
    # 先尝试原样（去掉语气尾音、礼貌前缀）匹配
    for candidate in _candidate_cores(compact):
        if candidate in _CANCEL_CORES:
            return "cancel"
        if candidate in _GOODBYE_CORES:
            return "goodbye"
    return None


def _composition_end(compact: str) -> str | None:
    """“算了，不用了”“好的谢谢”这类由多个礼貌短句拼起来的结束语，整句必须能完全拆成短语才判定。"""
    tokens = sorted(
        set(_CANCEL_CORES) | set(_GOODBYE_CORES) | set(_POLITE_PREFIXES) | {"的", "了", "吧", "啦", "呀", "啊", "哦", "哈", "呢", "嘛"},
        key=len, reverse=True,
    )
    i = 0
    kinds: set[str] = set()
    while i < len(compact):
        for tok in tokens:
            if compact.startswith(tok, i):
                if tok in _CANCEL_CORES:
                    kinds.add("cancel")
                elif tok in _GOODBYE_CORES:
                    kinds.add("goodbye")
                i += len(tok)
                break
        else:
            return None
    if "cancel" in kinds and "goodbye" in kinds:
        # “谢谢你，没事了”偏告别；“好的谢谢算了/算了不用了”偏取消
        explicit_cancel = any(w in compact for w in ("算了", "取消", "不用", "不要", "不发", "不做", "不弄", "不听", "不说", "不发布"))
        if "谢谢" in compact and not explicit_cancel:
            return "goodbye"
        return "cancel"
    if "cancel" in kinds:
        return "cancel"
    if "goodbye" in kinds:
        return "goodbye"
    return None


def _candidate_cores(compact: str) -> list[str]:
    out: list[str] = []
    core = _TRAIL_PARTICLES_RE.sub("", compact)
    out.append(core)
    cur = core
    changed = True
    while changed and cur:
        changed = False
        for pre in _POLITE_PREFIXES:
            if cur.startswith(pre) and len(cur) > len(pre):
                cur = cur[len(pre):]
                changed = True
                break
        cur2 = _TRAIL_PARTICLES_RE.sub("", cur)
        if cur2:
            out.append(cur2)
    # 也允许带“了/的”等尾字的核心（如“不用了”“好的”）
    for base in list(out):
        if base + "了" not in out:
            out.append(base + "了")
        if base in ("好", "行", "知道", "明白", "可以") and base + "的" not in out:
            out.append(base + "的")
    return out


def is_noise_utterance(text: str) -> bool:
    compact = compact_text(text)
    if not compact:
        return True
    if len(compact) <= 2 and _is_pure_interjection(compact):
        return True
    if len(compact) <= 1 and compact in "哈呵嘿嘻是是对嗯啊":
        return True
    return False


class WakeConversationMachine:
    """线程安全的语音唤醒/多轮对话状态机。"""

    def __init__(self, *, prompt_timeout: float = 20.0, followup_timeout: float = 60.0, reply_wait_timeout: float = 60.0, enabled: bool = True):
        self.prompt_timeout = float(prompt_timeout)
        self.followup_timeout = float(followup_timeout)
        self.reply_wait_timeout = float(reply_wait_timeout)
        self.enabled = bool(enabled)
        self._lock = threading.RLock()
        self.stage = "off"
        self.deadline: float | None = None
        self.kind = ""

    def start(self) -> str:
        with self._lock:
            self.stage = "standby" if self.enabled else "off"
            self.deadline = None
            self.kind = ""
            return self.stage

    def stop(self) -> str:
        with self._lock:
            self.stage = "off"
            self.deadline = None
            self.kind = ""
            return self.stage

    def suspend_processing(self) -> str:
        with self._lock:
            if self.stage != "off":
                self.stage = "busy"
                self.deadline = None
                self.kind = ""
            return self.stage

    def suspend_manual(self) -> str:
        with self._lock:
            if self.stage != "off":
                self.stage = "manual"
                self.deadline = None
                self.kind = ""
            return self.stage

    def begin_command_window(self, timeout: float | None = None, now: float | None = None) -> str:
        with self._lock:
            if self.stage != "off":
                self.stage = "conversation"
                self.kind = "task"
                self.deadline = float(now if now is not None else time.time()) + float(timeout if timeout is not None else self.prompt_timeout)
            return self.stage

    def resume_followup(self, timeout: float | None = None, now: float | None = None) -> str:
        with self._lock:
            if self.stage != "off":
                self.stage = "conversation"
                self.kind = "followup"
                self.deadline = float(now if now is not None else time.time()) + float(timeout if timeout is not None else self.followup_timeout)
            return self.stage

    def begin_reply_window(self, timeout: float | None = None, now: float | None = None) -> str:
        """她在等你回答（提问/等回复）：即使任务还在进行(busy)，也自动竖耳朵听你的回答。

        kind="reply" 的窗口里不要求再喊唤醒词，任何有内容的回答（包括“对/好/用电脑就好了”）
        都作为这句话的回答；超时前没说话就安静结束，不会把静音/半句话转成文字。
        """
        with self._lock:
            if self.stage != "off":
                self.stage = "conversation"
                self.kind = "reply"
                self.deadline = float(now if now is not None else time.time()) + float(timeout if timeout is not None else self.reply_wait_timeout)
            return self.stage

    def extend_window(self, seconds: float = 20.0, now: float | None = None) -> None:
        """主人一句话还没说完时，给对话/等回答窗口续一点思考时间。"""
        with self._lock:
            if self.stage == "conversation":
                self.deadline = max(self.deadline or 0.0, float(now if now is not None else time.time()) + float(seconds))

    def resume_standby(self) -> str:
        with self._lock:
            if self.stage != "off":
                self.stage = "standby"
                self.kind = ""
                self.deadline = None
            return self.stage

    def tick(self, now: float | None = None) -> tuple[str, str] | None:
        with self._lock:
            if self.stage == "conversation" and self.deadline is not None and (now if now is not None else time.time()) >= self.deadline:
                if self.kind == "followup":
                    reason = "followup_timeout"
                elif self.kind == "reply":
                    reason = "reply_timeout"
                else:
                    reason = "timeout"
                self.stage = "standby"
                self.kind = ""
                self.deadline = None
                return ("cancelled", reason)
        return None

    def handle_transcript(self, text: str, now: float | None = None) -> list[tuple[str, str]]:
        """喂入一条识别文本，返回事件列表 [(event, payload)]：
        wake / command / cancelled（timeout/cancel/goodbye）。"""
        raw = str(text or "").strip()
        with self._lock:
            if not raw or self.stage in ("off", "busy", "manual"):
                return []
            if self.stage == "standby":
                found, remainder = extract_wake_word(raw)
                if not found:
                    return []
                if remainder:
                    _ok, preserved = extract_wake_word_text(raw)
                    wake_rem = preserved or remainder
                    end = classify_conversation_end(wake_rem)
                    if end:
                        return [("cancelled", end)]
                    self.stage = "busy"
                    self.deadline = None
                    self.kind = ""
                    return [("wake", wake_rem)]
                self.stage = "busy"
                self.deadline = None
                self.kind = ""
                return [("wake", "")]
            if self.stage == "conversation":
                found, remainder = extract_wake_word(raw)
                if found:
                    if remainder:
                        if self.kind == "reply":
                            _ok, preserved = extract_wake_word_text(raw)
                            answer = preserved or remainder
                            self.stage = "busy"
                            self.deadline = None
                            self.kind = ""
                            return [("command", answer)]
                        _ok, preserved = extract_wake_word_text(raw)
                        cmd = preserved or remainder
                        end = classify_conversation_end(cmd)
                        if end:
                            self.stage = "standby"
                            self.deadline = None
                            self.kind = ""
                            return [("cancelled", end)]
                        self.stage = "busy"
                        self.deadline = None
                        self.kind = ""
                        return [("command", cmd)]
                    if self.kind == "reply":
                        # 等回答时只喊了一声名字/没带内容：继续安静等你说完
                        return []
                    self.stage = "busy"
                    self.deadline = None
                    self.kind = ""
                    return [("wake", "")]
                if self.kind == "reply":
                    # 专门等你的回答：不再按“自言自语过滤”或固定的追问开头来卡你；
                    # 只要不是纯语气/乱码，就等你说完再整句转成文字送出去。
                    if not compact_text(raw) or _is_pure_interjection(compact_text(raw)):
                        return []
                    self.stage = "busy"
                    self.deadline = None
                    self.kind = ""
                    return [("command", " ".join(raw.split()))]
                end = classify_conversation_end(raw)
                if end:
                    self.stage = "standby"
                    self.deadline = None
                    self.kind = ""
                    return [("cancelled", end)]
                if is_noise_utterance(raw):
                    return []
                # 追问窗口（刚回答完）只接明显对着她说的追问/请求；主人随口自言自语、陈述句不接。
                # 主动叫醒后的任务窗口（kind == "task"）仍然接任意有内容的请求。
                if self.kind == "followup" and not is_followup_addressed(raw):
                    return []
                self.stage = "busy"
                self.deadline = None
                self.kind = ""
                # 保留原话里的逗号/问号/句号等标点（只用于匹配的 compact_text 才去标点）
                return [("command", " ".join(raw.split()))]
            return []


class VoiceWakeController(QObject):
    """常驻唤醒耳朵：持续听 → 听到唤醒词/命令/取消 → 发 Qt 信号给桌宠主程序。"""

    wakeDetected = pyqtSignal(str)       # "" 纯唤醒；非空表示“欧鲸鲸 + 直接说的请求/任务”
    commandHeard = pyqtSignal(str)       # 唤醒后/追问时说出的请求
    cancelled = pyqtSignal(str)          # timeout / cancel / goodbye / followup_timeout
    stateChanged = pyqtSignal(str, str)  # state, human hint
    notice = pyqtSignal(str)
    _failed = pyqtSignal(str)

    def __init__(self, base_dir: Path | str, engine: VoiceInputEngine, config: dict[str, Any] | None = None, parent: QObject | None = None):
        super().__init__(parent)
        self.base_dir = Path(base_dir).resolve()
        self.engine = engine
        wake_cfg = (config or {}).get("voiceWake", {}) if isinstance(config, dict) else {}
        if not isinstance(wake_cfg, dict):
            wake_cfg = {}
        self.prompt_timeout = float(wake_cfg.get("promptTimeoutSec", 20.0) or 20.0)
        # 新配置 replyWaitSec 专门控制“回复后/等她回答时”的耐心等待（默认 60s）。
        # 老配置没有这个键时也给足时间，避免旧版 9s 默认值把正在思考的主人切断。
        reply_wait = wake_cfg.get("replyWaitSec")
        if reply_wait is None:
            reply_wait = max(60.0, float(wake_cfg.get("followupTimeoutSec", 60.0) or 60.0))
        self.reply_wait_timeout = float(reply_wait or 60.0)
        self.followup_timeout = self.reply_wait_timeout
        self.end_silence_ms = max(800, int(wake_cfg.get("endSilenceMs", 2200) or 2200))
        self.reply_end_silence_ms = max(self.end_silence_ms, int(wake_cfg.get("replyEndSilenceMs", 2600) or 2600))
        self.max_speech_s = max(20.0, float(wake_cfg.get("maxSpeechSec", 45.0) or 45.0))
        self.config_path = self.base_dir / "runtime" / "voice_wake_config.json"
        self.status_path = self.base_dir / "runtime" / "voice_wake_state.json"
        default_enabled = bool(wake_cfg.get("enabled", True))
        self.enabled = default_enabled
        try:
            saved = json.loads(self.config_path.read_text(encoding="utf-8-sig"))
            if isinstance(saved, dict) and "enabled" in saved:
                self.enabled = bool(saved["enabled"])
        except Exception:
            pass
        self.machine = WakeConversationMachine(
            prompt_timeout=self.prompt_timeout, followup_timeout=self.followup_timeout,
            reply_wait_timeout=self.reply_wait_timeout, enabled=self.enabled
        )
        self._lock = threading.RLock()
        self._running = False
        self._generation = 0
        self._audio: Any = None
        self._io: Any = None
        self._thread: threading.Thread | None = None
        self._queue: queue.Queue[bytes] = queue.Queue()
        self._cancel = threading.Event()
        self._flush = True
        self._echo_muted = False  # 桌宠自己正在 TTS/播放语音时临时闭嘴，防止听到自己把唤醒词又说一遍
        self._capture_rate = SAMPLE_RATE
        self._state = "off"
        self._last_text = ""
        self._last_event = ""
        self._last_error = ""
        self._recent_spoken: list[tuple[float, str]] = []
        self._hearing_allowed_cache = True
        self._hearing_allowed_at = 0.0
        self._last_loud_report = 0.0
        self._failed.connect(self._on_worker_failed)
        self._write_status()

    # ---------------------------------------------------------------- status
    @property
    def stage(self) -> str:
        return self.machine.stage

    @property
    def state(self) -> str:
        return self._state

    @property
    def capturing(self) -> bool:
        return bool(self._running)

    def _emit_state(self, state: str, message: str) -> None:
        self._state = state
        try:
            self.stateChanged.emit(state, message)
        except Exception:
            pass
        self._write_status()

    def _write_status(self, event: str | None = None, text: str | None = None) -> None:
        try:
            with self._lock:
                if event is not None:
                    self._last_event = event
                if text is not None:
                    self._last_text = str(text)
                data = {
                    "enabled": bool(self.enabled),
                    "running": bool(self._running),
                    "state": self._state,
                    "stage": self.machine.stage,
                    "kind": self.machine.kind,
                    "deadlineInSec": round(max(0.0, (self.machine.deadline or 0.0) - time.time()), 1) if self.machine.deadline else None,
                    "lastEvent": self._last_event,
                    "lastTranscript": self._last_text,
                    "error": self._last_error,
                    "updatedAt": time.time(),
                }
                path = self.status_path
                path.parent.mkdir(parents=True, exist_ok=True)
                tmp = path.with_name(f"{path.name}.tmp.{os.getpid()}.{threading.get_ident()}")
                tmp.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")
                os.replace(tmp, path)
        except Exception:
            pass

    def _save_enabled(self) -> None:
        try:
            self.config_path.parent.mkdir(parents=True, exist_ok=True)
            self.config_path.write_text(json.dumps({"enabled": bool(self.enabled)}, ensure_ascii=False, indent=2), encoding="utf-8")
        except Exception:
            log.debug("save wake config failed", exc_info=True)

    # ------------------------------------------------------------- lifecycle
    def start(self) -> bool:
        with self._lock:
            if self._running:
                return True
            if not self.enabled:
                return False
            if not self.engine.available:
                self._last_error = "local_asr_model_missing"
                self.notice.emit("语音唤醒需要本地语音识别模型，暂时没找到模型文件")
                self._emit_state("off", "")
                return False
            from PyQt6.QtMultimedia import QAudioFormat, QAudioSource, QMediaDevices

            device = QMediaDevices.defaultAudioInput()
            if device is None or device.isNull():
                self._last_error = "no_microphone"
                self.notice.emit("没有找到麦克风，语音唤醒暂时没打开")
                self._emit_state("off", "")
                return False
            fmt = QAudioFormat()
            fmt.setSampleRate(SAMPLE_RATE)
            fmt.setChannelCount(1)
            fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            if not device.isFormatSupported(fmt):
                fmt = device.preferredFormat()
                try:
                    fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
                except Exception:
                    pass
                fmt.setChannelCount(1)
            self._capture_rate = int(fmt.sampleRate() or SAMPLE_RATE)
            self._generation += 1
            gen = self._generation
            self._queue = queue.Queue()
            self._cancel.clear()
            self._flush = True
            try:
                self._audio = QAudioSource(device, fmt, self)
                self._audio.setBufferSize(max(3200, int(self._capture_rate * 0.12) * 2))
                self._io = self._audio.start()
                if self._io is None:
                    self._cleanup_audio()
                    self._last_error = "audio_start_failed"
                    self.notice.emit("麦克风没能打开，语音唤醒暂时没开启")
                    self._emit_state("off", "")
                    return False
                self._io.readyRead.connect(self._on_audio_ready)
                self._running = True
                self._last_error = ""
                self.machine.enabled = True
                self.machine.start()
                self._thread = threading.Thread(target=self._worker, args=(gen,), name="whale-voice-wake", daemon=True)
                self._thread.start()
                log.info("voice wake listening: capture_rate=%s timeout=%.1f/%.1f", self._capture_rate, self.prompt_timeout, self.followup_timeout)
                self._emit_state("standby", "语音唤醒待命中：说「欧鲸鲸」就能叫我～")
                return True
            except Exception as exc:  # noqa: BLE001
                log.warning("voice wake start failed: %s", exc)
                self._cleanup_audio()
                self._running = False
                self._last_error = str(exc)
                self.machine.stop()
                self.notice.emit("语音唤醒启动失败，检查一下麦克风设置吧")
                self._emit_state("off", "")
                return False

    def stop(self) -> None:
        with self._lock:
            self._generation += 1
            self._running = False
            self._cancel.set()
            self.machine.stop()
            self._cleanup_audio()
        self._emit_state("off", "")

    def shutdown(self) -> None:
        self.stop()
        try:
            self.wakeDetected.disconnect()
        except Exception:
            pass

    def set_enabled(self, enabled: bool) -> bool:
        self.enabled = bool(enabled)
        self._save_enabled()
        if self.enabled:
            ok = self.start()
            if not ok:
                self._write_status()
            return ok
        self.stop()
        return True

    def _cleanup_audio(self) -> None:
        try:
            if self._io is not None:
                try:
                    self._io.readyRead.disconnect(self._on_audio_ready)
                except Exception:
                    pass
            if self._audio is not None:
                try:
                    self._audio.stop()
                except Exception:
                    pass
                try:
                    self._audio.deleteLater()
                except Exception:
                    pass
        finally:
            self._io = None
            self._audio = None

    def _on_audio_ready(self) -> None:
        try:
            io = self._io
            if io is None:
                return
            data = bytes(io.readAll())
            if data:
                self._queue.put(data)
        except Exception:
            pass

    def _on_worker_failed(self, message: str) -> None:
        log.warning("voice wake worker failed: %s", message)
        self._last_error = message
        self.notice.emit("语音唤醒暂时不可用，稍后再试试吧")
        self.stop()

    # ------------------------------------------------------ control from UI
    def suspend_processing(self) -> None:
        self.machine.suspend_processing()
        self._flush = True
        if self._running and self.machine.stage != "off":
            self._emit_state("busy", "正在处理…")

    def set_voice_guard(self, active: bool) -> None:
        """TTS/播放语音期间丢弃麦克风帧，避免她自己的声音（尤其唤醒词/取消话术）触发自己。"""
        active = bool(active)
        with self._lock:
            if active != self._echo_muted:
                self._echo_muted = active
                self._flush = True

    def suspend_for_manual(self) -> None:
        if self.machine.stage in ("standby", "conversation"):
            self.machine.suspend_manual()
            self._flush = True
            if self._running:
                self._emit_state("manual", "")

    def begin_command_window(self, timeout: float | None = None) -> None:
        self.machine.begin_command_window(timeout if timeout is not None else self.prompt_timeout)
        self._flush = True
        if self.machine.stage == "conversation":
            self._emit_state("listening", "我在听呢，直接告诉我要做什么就好～")
        else:
            self._write_status()

    def resume_followup(self, timeout: float | None = None) -> None:
        self.machine.resume_followup(timeout if timeout is not None else self.followup_timeout)
        self._flush = True
        if self.machine.stage == "conversation":
            self._emit_state("listening", "我还在听，你可以接着说～")
        else:
            self._write_status()

    def begin_reply_window(self, timeout: float | None = None) -> None:
        """她明确提出等你回复：自动开启回答窗口（不需要喊唤醒词）。"""
        self.machine.begin_reply_window(timeout if timeout is not None else self.reply_wait_timeout)
        self._flush = True
        if self.machine.stage == "conversation":
            self._emit_state("listening", "我在听你的回答，你慢慢想，说完会自动停下～")
        else:
            self._write_status()

    def resume_standby(self) -> None:
        self.machine.resume_standby()
        self._flush = True
        if self._running and self.machine.stage == "standby":
            self._emit_state("standby", "语音唤醒待命中：说「欧鲸鲸」就能叫我～")
        else:
            self._write_status()

    def simulate_transcript(self, text: str) -> None:
        """调试/测试用：把一句文字当作本地识别结果喂进同一状态机（不绕过任何交互逻辑）。"""
        self._handle_transcript(str(text or ""), None)

    def note_spoken(self, text: str) -> None:
        """登记她刚说出口的话（TTS 文本），用于识别并丢弃延迟回声/自己声音的残留转录。"""
        compact = compact_text(text)
        if len(compact) < 4:
            return
        now = time.time()
        with self._lock:
            self._recent_spoken = [(t, s) for t, s in self._recent_spoken if now - t < 35.0 and s]
            self._recent_spoken.append((now, compact))
            self._recent_spoken = self._recent_spoken[-16:]

    def _is_echo_of_spoken_locked(self, text: str) -> bool:
        compact = compact_text(text)
        if len(compact) < 4:
            return False
        now = time.time()
        self._recent_spoken = [(t, s) for t, s in self._recent_spoken if now - t < 35.0 and s]
        for _, spoken in self._recent_spoken:
            if compact == spoken:
                return True
            if len(compact) >= 5 and (compact in spoken or spoken in compact):
                return True
            if len(compact) >= 6 and spoken:
                m = SequenceMatcher(None, compact, spoken, autojunk=False).find_longest_match(0, len(compact), 0, len(spoken))
                if m.size >= max(6, int(len(compact) * 0.72)):
                    return True
        return False

    @staticmethod
    def _meta_acceptable(text: str, meta: dict[str, Any], stage: str, kind: str = "") -> bool:
        try:
            lp = float(meta.get("avgLogprob", -9.0))
            ns = float(meta.get("maxNoSpeechProb", 1.0))
            dur = float(meta.get("durationSec", 0.0))
        except Exception:
            return True
        found, remainder = extract_wake_word(text)
        if stage == "conversation" and kind == "reply":
            # 等回答时“对/好/插座3”这类短回答可能不到 0.4 秒，置信度门槛放宽一点
            return lp >= -1.6 and ns <= 0.88 and dur >= 0.12
        if stage == "standby":
            if not found:
                return True  # 不是唤醒词，状态机本来就不会响应
            if remainder:
                return lp >= -1.25 and ns <= 0.75 and dur >= 0.55
            return lp >= -1.15 and ns <= 0.70 and dur >= 0.42
        if stage == "conversation":
            if found and not remainder:
                return lp >= -1.15 and ns <= 0.70 and dur >= 0.42
            return lp >= -1.25 and ns <= 0.75 and dur >= 0.40
        return True

    # -------------------------------------------------- worker & state glue
    def _new_detector(self, vad: StreamingSileroVad) -> SpeechEndpointDetector:
        try:
            vad.reset()
        except Exception:
            pass
        stage = self.machine.stage
        kind = self.machine.kind
        if stage == "conversation" and kind == "reply":
            end_silence_ms = self.reply_end_silence_ms
            max_speech_s = self.max_speech_s
        elif stage == "conversation":
            end_silence_ms = self.end_silence_ms
            max_speech_s = self.max_speech_s
        else:
            end_silence_ms = 800
            max_speech_s = 20.0
        return SpeechEndpointDetector(
            vad,
            # 更灵敏的远端/小声说话捕捉：低门槛触发 + 更长预卷/尾部，避免轻声呼名被裁掉。
            start_threshold=0.38,
            end_threshold=0.20,
            start_frames=2,
            # 常驻待命时快速断句；进入对话/等回答后多等一会儿，允许主人思考停顿
            end_silence_ms=end_silence_ms,
            pre_roll_ms=450,
            tail_pad_ms=260,
            min_speech_ms=160,
            max_speech_s=max_speech_s,
        )

    def _ambient_hearing_allowed(self) -> bool:
        """环境听觉复用常驻耳朵的麦克风；感官常驻观察关闭时不采集/不保存环境声。"""
        now = time.time()
        if now - self._hearing_allowed_at < 3.0:
            return self._hearing_allowed_cache
        allowed = True
        try:
            prefs_path = self.base_dir / "runtime" / "eyes" / "prefs.json"
            if prefs_path.exists():
                prefs = json.loads(prefs_path.read_text(encoding="utf-8-sig"))
                if isinstance(prefs, dict) and prefs.get("enabled") is False:
                    allowed = False
            if allowed:
                cfg_path = self.base_dir / "runtime" / "config.json"
                if cfg_path.exists():
                    cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
                    eyes_cfg = cfg.get("eyes") if isinstance(cfg, dict) else None
                    hcfg = eyes_cfg.get("hearing") if isinstance(eyes_cfg, dict) else None
                    if isinstance(hcfg, dict) and hcfg.get("enabled") is False:
                        allowed = False
        except Exception:
            pass
        self._hearing_allowed_cache = allowed
        self._hearing_allowed_at = now
        return allowed

    def _handle_transcript(self, text: str, meta: dict[str, Any] | None = None) -> list[tuple[str, str]] | None:
        """返回状态机事件列表；被回声/低置信度过滤时返回 None（不算一次有效人声输入）。"""
        text = str(text or "").strip()
        if not text:
            return None
        with self._lock:
            reply_window = bool(self.machine.stage == "conversation" and self.machine.kind == "reply")
            # 等主人回答时，正确答案常常就来自她刚念出的问题/选项（例如“用电脑就好了”），
            # 不能把主人的回答误判成她自己的回声；TTS 播放期间的物理回声已由 echo guard 丢弃。
            if not reply_window and self._is_echo_of_spoken_locked(text):
                log.info("wake asr ignored (echo of her own recent speech): %r", text)
                return None
        stage = self.machine.stage
        kind_now = self.machine.kind
        if meta is not None and not self._meta_acceptable(text, meta, stage, kind_now):
            log.info("wake asr ignored (low confidence, meta=%s): %r", {k: meta.get(k) for k in ("avgLogprob", "maxNoSpeechProb", "durationSec")}, text)
            return None
        now = time.time()
        events = self.machine.handle_transcript(text, now)
        for ev, payload in events:
            if ev == "wake":
                self._emit_state("busy", "听到啦～")
                self._write_status(event="wake", text=text)
                self.wakeDetected.emit(payload)
            elif ev == "command":
                self._emit_state("busy", "任务收到啦～")
                self._write_status(event="command", text=text)
                self.commandHeard.emit(payload)
            elif ev == "cancelled":
                self._emit_state("standby", "语音唤醒待命中：说「欧鲸鲸」就能叫我～")
                self._write_status(event="cancelled:" + payload, text=text)
                self.cancelled.emit(payload)
        return events

    def _worker(self, gen: int) -> None:
        try:
            self.engine.load_model()
            if self._cancel.is_set() or gen != self._generation:
                return
            from faster_whisper.vad import get_vad_model  # noqa: F401  # ensure asset present

            vad = StreamingSileroVad()
            detector = self._new_detector(vad)
            pending = np.zeros(0, dtype=np.float32)
            last_stage = self.machine.stage
            last_echo = False
            carry_text = ""
            lvl_sum_sq = 0.0
            lvl_samples = 0
            lvl_peak = 0.0
            while not self._cancel.is_set() and gen == self._generation:
                # 1) timeout checks (wake-only no task / follow-up silence)
                # 如果上一段话停在“然后/因为…”这类没说完的地方，到点前把它当作完整一句交出去，别丢话。
                if (carry_text and self.machine.stage == "conversation"
                        and self.machine.deadline is not None and time.time() >= self.machine.deadline):
                    pending_text = carry_text
                    carry_text = ""
                    events = self._handle_transcript(pending_text, None)
                    last_stage = self.machine.stage
                ev = self.machine.tick(time.time())
                if ev is not None:
                    self._handle_timeout(ev[1])
                stage = self.machine.stage
                echo = bool(self._echo_muted)
                # 2) reset capture pipeline on stage transition / explicit flush
                if self._flush or stage != last_stage or echo != last_echo:
                    self._flush = False
                    try:
                        while True:
                            self._queue.get_nowait()
                    except queue.Empty:
                        pass
                    pending = np.zeros(0, dtype=np.float32)
                    detector = self._new_detector(vad)
                    carry_text = ""
                    last_stage = stage
                    last_echo = echo
                    lvl_sum_sq = 0.0
                    lvl_samples = 0
                    lvl_peak = 0.0
                # 3) don't listen while she is processing / speaking / manual mic / off
                if stage in ("off", "busy", "manual") or echo:
                    try:
                        self._queue.get(timeout=0.05)
                    except queue.Empty:
                        pass
                    continue
                # 4) consume a chunk of audio (standby or conversation)
                try:
                    chunk = self._queue.get(timeout=0.05)
                except queue.Empty:
                    continue
                if self._flush:
                    continue
                if self._capture_rate == SAMPLE_RATE:
                    samples = np.frombuffer(chunk[: len(chunk) // 2 * 2], dtype=np.int16).astype(np.float32) / 32768.0
                else:
                    raw = np.frombuffer(chunk[: len(chunk) // 2 * 2], dtype=np.int16).astype(np.float32) / 32768.0
                    samples = _resample(raw, self._capture_rate, SAMPLE_RATE)
                # 环境听觉：复用同一条常驻麦克风流，统计每约 6 秒的音量，并识别非常响的瞬时冲击声。
                if samples.size and self._ambient_hearing_allowed():
                    sq = float(np.dot(samples, samples))
                    pk = float(np.max(np.abs(samples)))
                    lvl_sum_sq += sq
                    lvl_samples += int(samples.size)
                    lvl_peak = max(lvl_peak, pk)
                    now_s = time.time()
                    chunk_rms = math.sqrt(sq / samples.size)
                    if chunk_rms >= 0.11 and pk >= 0.45 and now_s - self._last_loud_report >= 5.0:
                        self._last_loud_report = now_s
                        append_hearing_event(self.base_dir, {
                            "type": "loud_sound", "createdAt": now_s, "rms": round(chunk_rms, 4), "peak": round(pk, 3),
                        })
                    if lvl_samples >= int(SAMPLE_RATE * 6.0):
                        append_hearing_event(self.base_dir, {
                            "type": "level", "createdAt": now_s, "windowSec": round(lvl_samples / SAMPLE_RATE, 2),
                            "rms": round(math.sqrt(lvl_sum_sq / lvl_samples), 5), "peak": round(lvl_peak, 4),
                        })
                        lvl_sum_sq = 0.0
                        lvl_samples = 0
                        lvl_peak = 0.0
                if samples.size:
                    pending = np.concatenate([pending, samples]) if pending.size else samples
                while pending.size >= FRAME_SAMPLES:
                    if self._flush or self.machine.stage in ("off", "busy", "manual"):
                        break
                    frame = pending[:FRAME_SAMPLES]
                    pending = pending[FRAME_SAMPLES:]
                    stage_now = self.machine.stage
                    res = detector.feed(frame)
                    if res.get("done"):
                        utt = res.get("utterance")
                        detector = self._new_detector(vad)
                        if utt is not None and len(utt) >= int(0.20 * SAMPLE_RATE):
                            t0 = time.time()
                            try:
                                utt_f = utt.astype(np.float32)
                                in_peak = float(np.max(np.abs(utt_f))) if utt_f.size else 0.0
                                in_rms = float(np.sqrt(np.mean(utt_f * utt_f))) if utt_f.size else 0.0
                                # 常驻待命不带任何含“鲸鲸/唤醒词”的提示词，避免 Whisper 把自言自语/杂音幻觉成唤醒词；
                                # 已经进入对话/等回答后只给中性标点提示，帮助模型加逗号问号，不再提唤醒词。
                                meta = self.engine.transcribe(
                                    utt_f,
                                    beam_size=5,
                                    initial_prompt=None if stage_now == "standby" else PUNCTUATION_PROMPT,
                                    return_meta=True,
                                )
                                if not isinstance(meta, dict):
                                    meta = {"text": str(meta or ""), "avgLogprob": -9.0, "maxNoSpeechProb": 1.0, "durationSec": 0.0}
                                text = str(meta.get("text") or "")
                            except Exception as exc:  # noqa: BLE001
                                log.warning("wake transcribe failed: %s", exc)
                                text = ""
                                meta = None
                            if self._cancel.is_set():
                                return
                            if text:
                                log.info(
                                    "wake asr [%s] %.2fs lp=%s ns=%s dur=%s rms=%.4f peak=%.3f -> %r",
                                    stage_now, time.time() - t0,
                                    (meta or {}).get("avgLogprob"), (meta or {}).get("maxNoSpeechProb"), (meta or {}).get("durationSec"),
                                    in_rms, in_peak, text,
                                )
                                held_for_continuation = False
                                if stage_now == "conversation" and self.machine.stage == stage_now:
                                    combined = join_transcript(carry_text, text) if carry_text else text
                                    if looks_unfinished(combined) and self.machine.kind in ("task", "followup", "reply"):
                                        # 话停在“然后/因为/但是…”等明显没说完的位置：先不急着送出去，
                                        # 再给主人一点思考时间，接着说完后把两段合成一句。
                                        carry_text = combined
                                        held_for_continuation = True
                                        try:
                                            self.machine.extend_window(min(20.0, max(10.0, self.reply_wait_timeout)))
                                        except Exception:
                                            pass
                                        log.info("wake asr unfinished, keep listening: %r", combined)
                                        self._emit_state("listening", "嗯，你慢慢想、接着说，我在听～")
                                    else:
                                        text = restore_punctuation(combined)
                                        carry_text = ""
                                # 只有在识别期间状态没被主线程改变时才喂状态机
                                if held_for_continuation:
                                    events = None
                                elif self.machine.stage == stage_now:
                                    events = self._handle_transcript(text, meta)
                                    last_stage = self.machine.stage
                                else:
                                    events = None
                                if not held_for_continuation:
                                    carry_text = ""
                                if not held_for_continuation and events is not None and self._ambient_hearing_allowed():
                                    directed = bool(events)
                                    keep = True
                                    if not directed:
                                        try:
                                            avg_lp = float((meta or {}).get("avgLogprob", 0.0) or 0.0)
                                        except Exception:
                                            avg_lp = 0.0
                                        if is_trivial_hearing_text(text) or (len(compact_text(text)) <= 4 and avg_lp < -1.1):
                                            keep = False
                                    if keep:
                                        append_hearing_event(self.base_dir, {
                                            "type": "utterance", "createdAt": time.time(), "text": text,
                                            "durationSec": (meta or {}).get("durationSec") or round(len(utt_f) / SAMPLE_RATE, 2),
                                            "rms": round(in_rms, 4), "peak": round(in_peak, 3),
                                            "avgLogprob": (meta or {}).get("avgLogprob"), "stage": stage_now,
                                            "directed": directed,
                                        })
                        break
                if self._flush or self.machine.stage != last_stage:
                    continue
        except Exception as exc:  # noqa: BLE001
            if not self._cancel.is_set():
                log.exception("voice wake worker crashed: %s", exc)
                try:
                    self._failed.emit(str(exc))
                except Exception:
                    pass

    def _handle_timeout(self, reason: str) -> None:
        self._emit_state("standby", "语音唤醒待命中：说「欧鲸鲸」就能叫我～")
        self._write_status(event="cancelled:" + reason)
        self.cancelled.emit(reason)
