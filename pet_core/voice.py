"""鲸鲸的声音：Edge 神经语音合成 + 缓存 + Qt 异步播放。

默认可选几种音色和轻柔的语速/音高微调；配置保存在 runtime/voice_config.json。
合成在后台线程完成，不卡桌宠动画；断网或合成失败时静默退回文字，不影响回复。
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import re
import shutil
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from PyQt6.QtCore import QObject, QUrl, pyqtSignal
from PyQt6.QtMultimedia import QAudioOutput, QMediaPlayer

log = logging.getLogger("whale_pet.voice")

# 顺序即菜单顺序；第一个是推荐默认。
PRESETS: dict[str, dict[str, str]] = {
    "warm": {
        "label": "推荐 · 温暖微甜（晓晓·轻柔提亮）",
        "voice": "zh-CN-XiaoxiaoNeural",
        "rate": "-3%",
        "pitch": "+10Hz",
        "volume": "+0%",
        "desc": "和 promo 旁白同一基础音色；语速略放慢、音调轻提，温柔自然又带一点小女生的软。",
    },
    "cute": {
        "label": "可爱微甜（晓晓·软糯提亮）",
        "voice": "zh-CN-XiaoxiaoNeural",
        "rate": "-4%",
        "pitch": "+18Hz",
        "volume": "+0%",
        "desc": "保留晓晓的自然底子，音调再提一点、语速略慢，更软更甜又不容易腻。",
    },
    "promo": {
        "label": "原声旁白 · 晓晓（promo 旁白完全同款）",
        "voice": "zh-CN-XiaoxiaoNeural",
        "rate": "+0%",
        "pitch": "+0Hz",
        "volume": "+0%",
        "desc": "实测与 promo/narr/c0.mp3 基频 255.3Hz、时长 4.464s 完全一致；最沉稳自然。",
    },
    "soft_cute": {
        "label": "软萌 · 晓伊（活泼偏甜）",
        "voice": "zh-CN-XiaoyiNeural",
        "rate": "-4%",
        "pitch": "+8Hz",
        "volume": "+0%",
        "desc": "更年轻活泼的卡通感声线，语速略慢；偏二次元小女孩，可能比旁白更幼。",
    },
    "lively": {
        "label": "元气 · 晓伊（原始活泼）",
        "voice": "zh-CN-XiaoyiNeural",
        "rate": "+0%",
        "pitch": "+0Hz",
        "volume": "+0%",
        "desc": "原汁原味的活泼卡通少女音，清晰轻快。",
    },
    "bright": {
        "label": "明亮 · 晓晓（稍快一点）",
        "voice": "zh-CN-XiaoxiaoNeural",
        "rate": "+4%",
        "pitch": "+5Hz",
        "volume": "+0%",
        "desc": "比原声稍明亮利落，适合报进度和干活时。",
    },
    "dafeiyu_clever": {
        "label": "大肥鱼 · 机灵少女（BreezeBlue 官方原声）",
        "engine": "breeze",
        "voice_id": "voc_u3nxkd5578wc",
        "voice": "",
        "rate": "+0%",
        "pitch": "+0Hz",
        "volume": "+0%",
        "desc": "视频同款：BreezeBlue 官方『大肥鱼（机灵版）』清亮甜软、带点奶气的机灵少女音。",
    },
}
PREVIEW_TEXT = "主人主人～我是鲸鲸呀！现在的声音，你喜不喜欢呀？"
LOCAL_PREVIEW_TEXT = "主人主人～我是鲸鲸呀！你看我现在可不可爱呀？"
LOCAL_PREVIEW_BASES = {
    "zh-CN-XiaoxiaoNeural": "preview_base_xiaoxiao.mp3",
    "zh-CN-XiaoyiNeural": "preview_base_xiaoyi.mp3",
}

_EMOJI_RE = re.compile(
    "[\U0001F000-\U0001FAFF\u2600-\u27BF\ufe0f\u200d]+"
)


def clean_for_speech(text: str) -> str:
    """把回复整理成适合朗读的纯文字：去掉 Markdown 符号、链接、路径噪音与记忆标记。"""
    s = str(text or "")
    s = re.sub(r"\[记忆\][^\n]*", "", s)
    s = re.sub(r"```.*?```", " ", s, flags=re.S)
    s = re.sub(r"`([^`]*)`", r"\1", s)
    s = re.sub(r"!\[[^\]]*\]\([^)]*\)", "", s)
    s = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", s)
    s = re.sub(r"https?://\S+", "", s)
    s = re.sub(r"^\s*#{1,4}\s*", "", s, flags=re.M)
    s = re.sub(r"^\s*(?:[-*•]|\d+[.)、])\s+", "", s, flags=re.M)
    s = s.replace("**", "").replace("__", "").replace("~~", "").replace("|", "，")
    s = _EMOJI_RE.sub("", s)
    s = re.sub(r"[ \t]+", " ", s)
    s = re.sub(r"\n{2,}", "。", s)
    s = re.sub(r"\n", "，", s)
    s = re.sub(r"[，,。]{3,}", "。", s)
    s = s.strip(" ，,。；;：:")
    if len(s) > 520:
        cut = s[:520]
        # 尽量在句末截断，别在词中间断掉
        m = list(re.finditer(r"[。！？!?；;…]", cut))
        s = cut[: m[-1].end()] if m else cut + "…"
    if s and s[-1] not in "。！？!?…～~":
        s += "。"
    return s


def _hard_split_piece(piece: str, max_chars: int) -> list[str]:
    """把超长无标点片段切成 <= max_chars 的几段，优先在空格/软标点处切。"""
    out: list[str] = []
    rest = piece.strip()
    while len(rest) > max_chars:
        cut = max_chars
        window = rest[:max_chars]
        for sep in (" ", "，", ",", "、", "：", ":", "；", ";"):
            pos = window.rfind(sep)
            if pos >= max(4, max_chars // 2):
                cut = pos + 1
                break
        out.append(rest[:cut].strip())
        rest = rest[cut:].strip()
    if rest:
        out.append(rest)
    return [x for x in out if x]


def split_speech_text(text: str, max_chars: int = 56, first_max: int = 28) -> list[str]:
    """把朗读文本拆成适合并行合成的短句块（保持原文顺序与全部文字）。

    第一块更短（默认优先 ≤28 字并在逗号等软停顿处切），这样它最先合成完、
    第一声能尽快出来；其余块同时并行合成并在后台排队依次播放。只改变分块，
    不改文字：所有块拼回去与原文完全一致（仅去掉块首尾空白）。
    """
    raw = str(text or "").strip()
    if not raw:
        return []
    # Split after sentence terminators while keeping the punctuation attached.
    sentences = [s.strip() for s in re.split(r"(?<=[。！？!?；;…])", raw) if s.strip()]
    if not sentences:
        sentences = [raw]
    pieces: list[str] = []
    for sent in sentences:
        # Prefer natural clauses at commas/顿号/colons; merge tiny clauses up to max_chars.
        clauses = [c for c in re.split(r"(?<=[，,、：:])", sent) if c]
        cur = ""
        for cl in clauses:
            if len(cl) > max_chars:
                if cur:
                    pieces.append(cur)
                    cur = ""
                pieces.extend(_hard_split_piece(cl, max_chars))
            elif cur and len(cur) + len(cl) > max_chars:
                pieces.append(cur)
                cur = cl
            else:
                cur += cl
        if cur:
            pieces.append(cur)
    pieces = [p.strip() for p in pieces if p.strip()]
    if pieces and len(pieces[0]) > first_max + 4:
        head = pieces[0]
        cut = first_max
        for sep in ("，", "、", ",", "：", ":", "；", ";", " "):
            pos = head.rfind(sep, 0, first_max)
            if pos >= max(4, first_max // 2):
                cut = pos + 1
                break
        first = head[:cut].strip()
        rest = head[cut:].strip()
        pieces = ([first] if first else []) + ([rest] if rest else []) + pieces[1:]
    return pieces


_CLAUSE_TOKEN_RE = re.compile(r"[^，,、：:。！？!?；;…]+[，,、：:。！？!?；;…]*|[，,、：:。！？!?；;…]+")
_SENTENCE_END_CHARS = "。！？!?；;…"


def _token_ends_sentence(token: str) -> bool:
    t = token.rstrip()
    return bool(t) and t[-1] in _SENTENCE_END_CHARS


def _split_long_sentence_at_clauses(sentence: str, clause_max: int = 64) -> list[str]:
    """超长句（超过整句上限）才按逗号等子句切开，尽量保持每个分句完整。"""
    tokens = [t.strip() for t in _CLAUSE_TOKEN_RE.findall(sentence) if t.strip()] or [sentence.strip()]
    out: list[str] = []
    cur = ""
    for tok in tokens:
        if len(tok) > clause_max:
            if cur:
                out.append(cur)
                cur = ""
            out.extend(_hard_split_piece(tok, clause_max))
        elif cur and len(cur) + len(tok) > clause_max:
            out.append(cur)
            cur = tok
        else:
            cur += tok
    if cur:
        out.append(cur)
    return [c.strip() for c in out if c.strip()]


def split_speech_text_adaptive(
    text: str,
    *,
    first_max: int = 16,
    second_max: int = 32,
    tail_max: int = 120,
    tail_clause_max: int = 64,
) -> list[str]:
    """本地神经语音的自适应分块：前面按逗号小块抢第一声，后面按整句保持语气。

    用户等待只在开头最值钱：
    - 第 1 块：尽量只取开头第一个逗号/顿号/冒号小句（短、合成熟得快），
      若特别短再并上下一小句，仍不超过 first_max；
    - 第 2 块：再取一两个小句（≤ second_max），保证前两块播放时后面有充裕合成时间；
    - 尾部：按“整句”合并（到句号/问号/叹号/分号），整句 ≤ tail_max 不拆逗号，
      这样 Piper 能保留一句话里的连读和语气；只有超长句（> tail_max）才按
      逗号子句切成 ≤ tail_clause_max。相邻整句也会尽量并到 tail_max，减少播放器
      换块次数（换块本身会带来几十毫秒缝隙）。
    只改变分块，不改变文字和顺序；块首尾空白可能被去掉。
    """
    raw = str(text or "").strip()
    if not raw:
        return []
    if len(raw) <= first_max:
        return [raw]
    tokens = [t.strip() for t in _CLAUSE_TOKEN_RE.findall(raw) if t.strip()]
    if not tokens:
        return [raw]
    # 无标点的超长片段先硬切，保证第一声不会卡在一大段文本上。
    expanded: list[str] = []
    for tok in tokens:
        # 只有特别长的无标点小句才硬切；普通小句（哪怕 30~40 字）保留完整，
        # 避免把中文词从中间劈开或破坏语调，本地合成本来就很快。
        if len(tok) > 48:
            expanded.extend(_hard_split_piece(tok, 24))
        else:
            expanded.append(tok)
    tokens = expanded
    pos = 0
    # ---- 第 1 块：最短的自然起头
    first = tokens[pos]
    pos += 1
    while (
        len(first) < 6
        and pos < len(tokens)
        and len(first) + len(tokens[pos]) <= first_max
    ):
        first += tokens[pos]
        pos += 1
    chunks = [first]
    # ---- 第 2 块：短启动缓冲
    if pos < len(tokens):
        second = tokens[pos]
        pos += 1
        while pos < len(tokens):
            nxt = tokens[pos]
            if _token_ends_sentence(second) and len(second) >= 8:
                break
            if len(second) >= 28:
                break
            if len(second) + len(nxt) > second_max:
                break
            second += nxt
            pos += 1
            if _token_ends_sentence(second) and len(second) >= 8:
                break
        chunks.append(second)
    # ---- 尾部：按整句成块，时间充裕时让模型把整句语气一次合成完
    rest = tokens[pos:]
    if rest:
        sentences: list[str] = []
        cur_sent = ""
        for tok in rest:
            cur_sent += tok
            if _token_ends_sentence(cur_sent):
                sentences.append(cur_sent)
                cur_sent = ""
        if cur_sent:
            sentences.append(cur_sent)
        tail: list[str] = []
        carry = ""
        for sent in sentences:
            if len(sent) > tail_max:
                if carry:
                    tail.append(carry)
                    carry = ""
                tail.extend(_split_long_sentence_at_clauses(sent, tail_clause_max))
            elif carry and len(carry) + len(sent) > tail_max:
                tail.append(carry)
                carry = sent
            else:
                carry += sent
        if carry:
            tail.append(carry)
        chunks.extend(tail)
    return [c.strip() for c in chunks if c.strip()]


def speech_chunks_for(text: str, engine: str | None = None) -> list[str]:
    """按当前语音引擎选择分块：本地 Piper 用自适应前后策略，云端 Edge 保持旧策略。"""
    if str(engine or "") == "piper":
        return split_speech_text_adaptive(text)
    return split_speech_text(text)


class VoiceService(QObject):
    statusChanged = pyqtSignal(str)
    configChanged = pyqtSignal()
    # (clean_text, forced)：真正开始一次朗读/合成时发出，供活动日志记录“她刚才说了什么”。
    spoken = pyqtSignal(str, bool)
    _playRequested = pyqtSignal(str, int)

    def __init__(self, base_dir: Path, config: dict[str, Any] | None = None, parent: QObject | None = None):
        super().__init__(parent)
        self.base_dir = Path(base_dir).resolve()
        self.config = (config or {}).get("voice", {}) if isinstance(config, dict) else {}
        self.cache_dir = self.base_dir / "runtime" / "voice_cache"
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.state_path = self.base_dir / "runtime" / "voice_config.json"
        self.enabled = bool(self.config.get("enabled", True))
        self.preset = str(self.config.get("preset") or "warm")
        if self.preset not in PRESETS and self.preset != "custom":
            self.preset = "warm"
        self._overrides: dict[str, str] = {}
        self._audio_volume = float(self.config.get("volume", 0.92))
        self.engine_mode = str(self.config.get("engineMode") or "neural")
        if self.engine_mode not in ("neural", "local"):
            self.engine_mode = "neural"
        self._load_state()
        self._token = 0
        self._lock = threading.Lock()
        self._cache: dict[str, Path] = {}
        self._last_text = ""
        self._speaking = False
        self._stream_active = False
        self._tts_active = False  # 从开始合成到最后一个字播完都为 True（供语音唤醒等待她说完再开麦）
        self._media_ready = True
        self._chunk_finish = threading.Event()
        self._piper_voice: Any = None
        self._piper_lock = threading.Lock()
        self.player = QMediaPlayer(self)
        self.audio = QAudioOutput(self)
        self.audio.setVolume(self._audio_volume)
        self.player.setAudioOutput(self.audio)
        self.player.mediaStatusChanged.connect(self._on_media_status)
        self.player.errorOccurred.connect(self._on_player_error)
        self._playRequested.connect(self._on_play_requested)
        if self.engine_mode == "local":
            self._spawn_piper_prewarm()

    # ------------------------------------------------------------ config/state
    def _load_state(self) -> None:
        try:
            data = json.loads(self.state_path.read_text(encoding="utf-8-sig"))
            if isinstance(data, dict):
                if "enabled" in data:
                    self.enabled = bool(data["enabled"])
                if str(data.get("preset") or "") in PRESETS or str(data.get("preset") or "") == "custom":
                    self.preset = str(data["preset"])
                if isinstance(data.get("audioVolume"), (int, float)):
                    self._audio_volume = max(0.0, min(1.0, float(data["audioVolume"])))
                if isinstance(data.get("overrides"), dict):
                    self._overrides = {str(k): str(v) for k, v in data["overrides"].items() if isinstance(v, (str, int, float))}
                if str(data.get("engineMode") or "") in ("neural", "local"):
                    self.engine_mode = str(data["engineMode"])
        except Exception:
            pass

    def _save_state(self) -> None:
        try:
            self.state_path.write_text(
                json.dumps({"enabled": self.enabled, "preset": self.preset, "overrides": self._overrides, "audioVolume": round(self._audio_volume, 3), "engineMode": self.engine_mode}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
        except Exception:
            log.debug("save voice state failed", exc_info=True)

    def current_spec(self) -> dict[str, str]:
        spec = dict(PRESETS.get(self.preset, PRESETS["warm"]))
        if self.preset not in PRESETS and self.preset != "custom":
            self.preset = "warm"
        for key in ("voice", "rate", "pitch", "volume"):
            if key in self._overrides and self._overrides[key]:
                spec[key] = self._overrides[key]
        if self.engine_mode == "local":
            return {
                "engine": "piper",
                "voice": "piper-xiaoya",
                "voice_id": "piper-xiaoya",
                "label": "⚡ 本地神经 · 小雅（秒回）",
                "rate": spec.get("rate", "+0%"),
                "pitch": "+0Hz",
                "volume": "+0%",
            }
        return spec

    def preset_label(self) -> str:
        if self.engine_mode == "local":
            return "⚡ 本地神经 · 小雅（秒回）"
        if self.preset == "custom":
            sp = self.current_spec()
            base = "晓伊" if "Xiaoyi" in sp.get("voice", "") else "晓晓"
            return f"自定义 · {base} {sp.get('rate', '')} {sp.get('pitch', '')}"
        return str(PRESETS.get(self.preset, PRESETS["warm"]).get("label", self.preset))

    def set_enabled(self, enabled: bool) -> None:
        self.enabled = bool(enabled)
        if not self.enabled:
            self.stop()
            self.statusChanged.emit("语音：已关闭")
        else:
            self.statusChanged.emit("语音：已开启")
        self._save_state()
        self.configChanged.emit()

    def set_preset(self, name: str) -> bool:
        if name not in PRESETS:
            return False
        self.preset = name
        self._overrides.clear()
        self.engine_mode = "neural"
        self._save_state()
        self.statusChanged.emit("音色：" + str(PRESETS[name]["label"]))
        self.configChanged.emit()
        return True

    def set_engine_mode(self, mode: str) -> bool:
        mode = "local" if str(mode).lower() == "local" else "neural"
        if mode == self.engine_mode:
            return False
        self.stop()
        self.engine_mode = mode
        self._save_state()
        if mode == "local":
            self._spawn_piper_prewarm()
        self.statusChanged.emit("已切换：本地神经语音（秒回）" if mode == "local" else "已切回晓晓神经音色")
        self.configChanged.emit()
        return True

    def _spawn_piper_prewarm(self) -> None:
        if self._piper_voice is not None:
            return
        def _load() -> None:
            try:
                voice = self._ensure_piper_voice()
                # PiperVoice.load() 只加载声学模型；中文 g2pW 音素化器在第一次
                # 合成时才懒加载（约3秒）。这里顺手合成一个短词把它也预热掉，
                # 否则用户切到本地语音后的第一句话仍要等3秒。
                import tempfile
                import wave
                with self._piper_lock:
                    with tempfile.TemporaryDirectory() as td:
                        with wave.open(str(Path(td) / "warm.wav"), "wb") as wf:
                            voice.synthesize_wav("你好呀。", wf)
                log.info("local neural voice prewarmed")
            except Exception as exc:  # noqa: BLE001
                log.info("piper prewarm skipped: %s", exc)
        threading.Thread(target=_load, name="whale-tts-piper-prewarm", daemon=True).start()

    def _ensure_piper_voice(self) -> Any:
        if self._piper_voice is not None:
            return self._piper_voice
        with self._piper_lock:
            if self._piper_voice is not None:
                return self._piper_voice
            model = self.base_dir / "runtime" / "models" / "piper" / "zh_CN-xiao_ya-medium.onnx"
            if not model.exists():
                raise RuntimeError("PIPER_MODEL_MISSING")
            os.environ.setdefault("HF_HOME", str(self.base_dir / "runtime" / "hf_cache"))
            os.environ.setdefault("HF_HUB_OFFLINE", "1")
            try:
                from piper_tts import PiperVoice  # type: ignore
            except Exception:
                from piper import PiperVoice  # type: ignore
            self._piper_voice = PiperVoice.load(str(model))
            return self._piper_voice

    def set_override(self, key: str, value: str | None) -> None:
        """可选的细调：voice / rate / pitch / volume；value=None 清除覆盖。"""
        if key not in ("voice", "rate", "pitch", "volume"):
            return
        if value is None or str(value).strip() == "":
            self._overrides.pop(key, None)
        else:
            self._overrides[key] = str(value).strip()
        self._save_state()
        self.configChanged.emit()

    def set_audio_volume(self, value: float) -> None:
        self._audio_volume = max(0.0, min(1.0, float(value)))
        self.audio.setVolume(self._audio_volume)
        self._save_state()
        self.configChanged.emit()

    @staticmethod
    def make_spec(voice: str, pitch_hz: int, rate_pct: int) -> dict[str, str]:
        if voice not in ("zh-CN-XiaoxiaoNeural", "zh-CN-XiaoyiNeural"):
            voice = "zh-CN-XiaoxiaoNeural"
        pitch_hz = max(-30, min(50, int(pitch_hz)))
        rate_pct = max(-25, min(25, int(rate_pct)))
        return {
            "voice": voice,
            "rate": f"{rate_pct:+d}%",
            "pitch": f"{pitch_hz:+d}Hz",
            "volume": "+0%",
        }

    def save_candidate(self, voice: str, pitch_hz: int, rate_pct: int, audio_volume: float) -> dict[str, str]:
        """调音台点“保存并使用”：把参数写成自定义覆盖并立即生效。"""
        spec = self.make_spec(voice, pitch_hz, rate_pct)
        self._overrides.update({"voice": spec["voice"], "rate": spec["rate"], "pitch": spec["pitch"], "volume": "+0%"})
        self.preset = "custom"
        self.set_audio_volume(audio_volume)
        self._save_state()
        self.configChanged.emit()
        return spec

    # --------------------------------------------------------------- synthesis
    def _cache_path(self, text: str, spec: dict[str, str]) -> Path:
        raw = "|".join([spec.get("engine", "edge"), spec.get("voice_id", spec.get("voice", "")), spec.get("voice", ""), spec.get("rate", ""), spec.get("pitch", ""), spec.get("volume", ""), text])
        key = hashlib.sha1(raw.encode("utf-8")).hexdigest()[:20]
        ext = ".wav" if spec.get("engine") in ("sapi", "piper") else ".mp3"
        return self.cache_dir / f"{key}{ext}"

    # ----------------------------------------------------- BreezeBlue official
    def _breeze_key_path(self) -> Path:
        return self.base_dir / "runtime" / "breeze_api_key.txt"

    def breeze_key(self) -> str:
        key = (self._overrides.get("breeze_key") or "").strip()
        if key:
            return key
        env_key = str(__import__("os").environ.get("BREEZE_API_KEY") or "").strip()
        if env_key:
            return env_key
        try:
            p = self._breeze_key_path()
            if p.exists():
                return p.read_text(encoding="utf-8-sig").strip()
        except Exception:
            pass
        return ""

    def has_breeze_key(self) -> bool:
        return len(self.breeze_key()) >= 8

    def set_breeze_key(self, key: str) -> None:
        key = "".join(ch for ch in str(key or "").strip() if 32 < ord(ch) < 127)
        p = self._breeze_key_path()
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(key + "\n", encoding="utf-8")

    def _synthesize_breeze(self, text: str, spec: dict[str, str], path: Path) -> None:
        import requests

        key = self.breeze_key()
        if not key:
            raise RuntimeError("BREEZE_NO_KEY")
        url = f"https://api.breeze.blue/v1/text-to-speech/{spec['voice_id']}?output_format=mp3"
        r = requests.post(
            url,
            headers={"xi-api-key": key, "content-type": "application/json"},
            json={"text": text, "language_code": "zh"},
            timeout=90,
        )
        if r.status_code != 200 or len(r.content) < 800:
            detail = ""
            try:
                j = r.json()
                detail = str(j.get("detail") or j.get("message") or j.get("error") or "")[:120]
            except Exception:
                detail = r.text[:120]
            raise RuntimeError(f"BREEZE_HTTP_{r.status_code}: {detail}")
        tmp = path.with_suffix(".tmp.mp3")
        tmp.write_bytes(r.content)
        tmp.replace(path)

    def _synthesize(self, text: str, spec: dict[str, str], path: Path) -> None:
        if spec.get("engine") == "breeze":
            self._synthesize_breeze(text, spec, path)
            return
        if spec.get("engine") == "sapi":
            self._synthesize_sapi(text, spec, path)
            return
        if spec.get("engine") == "piper":
            self._synthesize_piper(text, spec, path)
            return
        import edge_tts  # 延迟导入：没装依赖也不影响桌宠启动

        async def _go() -> None:
            comm = edge_tts.Communicate(
                text,
                spec["voice"],
                rate=spec.get("rate") or "+0%",
                pitch=spec.get("pitch") or "+0Hz",
                volume=spec.get("volume") or "+0%",
            )
            tmp = path.with_suffix(".tmp.mp3")
            await comm.save(str(tmp))
            if tmp.stat().st_size < 800:
                raise RuntimeError("edge-tts returned empty audio")
            tmp.replace(path)

        asyncio.run(_go())

    def _synthesize_piper(self, text: str, spec: dict[str, str], path: Path) -> None:
        """本地神经语音（Piper / VITS 中文小雅）：离线、无网络首包延迟。"""
        voice = self._ensure_piper_voice()
        m = re.search(r"([+-]?\d+)", str(spec.get("rate") or "+0%"))
        pct = max(-25, min(25, int(m.group(1)) if m else 0))
        tmp = path.with_suffix(".tmp.wav")
        try:
            tmp.unlink(missing_ok=True)
        except Exception:
            pass
        with self._piper_lock:
            try:
                old_scale = getattr(voice.config, "length_scale", 1.0)
                if hasattr(voice.config, "length_scale"):
                    voice.config.length_scale = float(old_scale) / (1.0 + pct / 100.0)
                import wave
                with wave.open(str(tmp), "wb") as wf:
                    voice.synthesize_wav(text, wf)
            finally:
                try:
                    if hasattr(voice.config, "length_scale"):
                        voice.config.length_scale = old_scale
                except Exception:
                    pass
        if not tmp.exists() or tmp.stat().st_size < 2000:
            raise RuntimeError("piper returned empty audio")
        try:
            tmp.replace(path)
        except PermissionError:
            # 目标正被播放器占用时（同文本重合成很少见），若已有有效文件就直接复用。
            try:
                if path.exists() and path.stat().st_size > 2000:
                    tmp.unlink(missing_ok=True)
                    return
            except Exception:
                pass
            raise

    def _synthesize_sapi(self, text: str, spec: dict[str, str], path: Path) -> None:
        """极速本地语音：Windows 自带 SAPI COM 中文女声（实测约 0.4 秒出整句）。"""
        if os.name != "nt":
            raise RuntimeError("SAPI_ONLY_WINDOWS")
        m = re.search(r"([+-]?\d+)", str(spec.get("rate") or "+0%"))
        pct = int(m.group(1)) if m else 0
        sapi_rate = max(-10, min(10, int(round(pct / 10.0))))
        tmp = path.with_suffix(".tmp.wav")
        try:
            tmp.unlink()
        except Exception:
            pass
        env = os.environ.copy()
        env["WHALE_TTS_TEXT"] = text
        env["WHALE_TTS_OUT"] = str(path.resolve())
        env["WHALE_TTS_RATE"] = str(sapi_rate)
        # venv 的 Qt/启动器上下文里直接拉起的 SAPI COM 会报 0x80045040；改用基础
        # Python（非 venv）作中转：base python -> powershell SAPI COM，实测约 0.7s。
        worker = self.base_dir / "tools" / "sapi_tts_worker.py"
        base_exe = getattr(sys, "_base_executable", None)
        if base_exe and Path(base_exe).exists() and worker.exists():
            cmd = [str(base_exe), str(worker)]
        else:
            exe = shutil.which("pwsh") or shutil.which("powershell")
            if not exe:
                cand = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
                if cand.exists():
                    exe = str(cand)
            if not exe:
                raise RuntimeError("SAPI_NO_POWERSHELL")
            cmd = [exe, "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File", str(self.base_dir / "assets" / "voice" / "sapi_synth.ps1")]
        kwargs: dict[str, Any] = {}
        if os.name == "nt":
            kwargs["creationflags"] = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        try:
            path.unlink(missing_ok=True)
        except Exception:
            pass
        proc = subprocess.run(
            cmd,
            env=env,
            timeout=20,
            capture_output=True,
            **kwargs,
        )
        if proc.returncode != 0 or not path.exists() or path.stat().st_size < 2000:
            detail = ""
            try:
                detail = (proc.stderr or b"").decode("mbcs", "replace").strip()[:160]
            except Exception:
                pass
            raise RuntimeError(f"sapi failed: {detail or 'empty audio'}")

    def _speak_with_spec(self, text: str, spec: dict[str, str], *, force: bool = False) -> bool:
        """force=True 用于面板试听、菜单试听与单条消息“朗读”：即使关闭自动朗读也会响一次。"""
        if not force and not self.enabled:
            return False
        clean = clean_for_speech(text)
        if not clean:
            return False
        if spec.get("engine") == "breeze" and not self.has_breeze_key():
            self.statusChanged.emit("大肥鱼官方声线需要 BreezeBlue API Key：在调音台点「大肥鱼·机灵」粘贴一次即可")
            return False
        chunks = speech_chunks_for(clean, spec.get("engine"))
        if not chunks:
            return False
        paths = [self._cache_path(chunk, spec) for chunk in chunks]
        play_paths = list(paths)
        cached: list[bool] = []
        ack_dir = self.base_dir / "assets" / "voice" / "acks"
        for idx, p in enumerate(paths):
            if p.exists() and p.stat().st_size > 800:
                cached.append(True)
                continue
            pre = ack_dir / p.name
            if pre.exists() and pre.stat().st_size > 800:
                play_paths[idx] = pre
                cached.append(True)
            else:
                cached.append(False)
        missing = [i for i, ok in enumerate(cached) if not ok]
        self._last_text = clean
        try:
            self.spoken.emit(clean, bool(force))
        except Exception:
            pass
        self.stop()  # 同时递增 token，取消上一句还在合成/播放的任务
        with self._lock:
            self._token += 1
            token = self._token
        self._tts_active = True
        # 单个短句且已缓存：直接播放，和以前完全一样。
        if len(chunks) == 1 and not missing:
            self._play(play_paths[0])
            return True
        if missing:
            self.statusChanged.emit("正在生成声音…")

        def _work() -> None:
            pool: ThreadPoolExecutor | None = None
            try:
                t0 = time.time()
                futures: dict[int, Any] = {}
                if missing:
                    # 多个分块同时合成；第一块最短并最先提交，先出第一声，
                    # 后面的块在后台并行合成、按原文顺序无缝排队播放。
                    pool = ThreadPoolExecutor(
                        max_workers=min(4, len(missing)),
                        thread_name_prefix="whale-tts-chunk",
                    )
                    for idx in missing:
                        futures[idx] = pool.submit(
                            self._synthesize_chunk_resilient, chunks[idx], spec, paths[idx]
                        )
                if not self._is_current(token):
                    return
                self._stream_active = True
                first_logged = False
                for idx, (chunk, path) in enumerate(zip(chunks, paths)):
                    fut = futures.get(idx)
                    if fut is not None:
                        fut.result()
                        self._cache[chunk] = path
                    if not self._is_current(token):
                        return
                    self._chunk_finish.clear()
                    if not first_logged:
                        log.info(
                            "voice stream first chunk ready %.2fs (chunks=%d, synthesized=%d, first_chars=%d)",
                            time.time() - t0, len(chunks), len(missing), len(chunk),
                        )
                        first_logged = True
                    self._playRequested.emit(str(play_paths[idx]), token)
                    # 等这一块真正播完，再播下一块（多块共享同一个 QMediaPlayer）。
                    while not self._chunk_finish.wait(0.1):
                        if not self._is_current(token):
                            return
                    if not self._is_current(token):
                        return
                log.info(
                    "voice stream done %.2fs (chunks=%d, synthesized=%d, chars=%d)",
                    time.time() - t0, len(chunks), len(missing), len(clean),
                )
                self._stream_active = False
                if self._is_current(token):
                    self._speaking = False
                    self._tts_active = False
                    self.statusChanged.emit("语音：待机")
            except Exception as exc:  # noqa: BLE001
                self._stream_active = False
                try:
                    self.player.stop()
                except Exception:
                    pass
                self._speaking = False
                if self._is_current(token):
                    self._tts_active = False
                    self._handle_tts_error(exc, force)
            finally:
                if pool is not None:
                    pool.shutdown(wait=False, cancel_futures=True)

        threading.Thread(target=_work, name="whale-tts", daemon=True).start()
        return True

    def _is_current(self, token: int) -> bool:
        with self._lock:
            return token == self._token

    def _synthesize_chunk_resilient(self, text: str, spec: dict[str, str], path: Path) -> None:
        """单块合成；Edge 偶发网络抖动时自动重试一次，避免整段语音失败。"""
        last_exc: Exception | None = None
        for attempt in range(2):
            try:
                self._synthesize(text, spec, path)
                return
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
                msg = str(exc)
                if msg.startswith("BREEZE_NO_KEY") or msg.startswith("BREEZE_HTTP_4"):
                    break
                if attempt == 0:
                    time.sleep(0.35)
        assert last_exc is not None
        raise last_exc

    def _handle_tts_error(self, exc: Exception, force: bool) -> None:
        log.warning("TTS unavailable: %s", exc)
        msg = str(exc)
        if msg.startswith("BREEZE_NO_KEY"):
            self.statusChanged.emit("需要 BreezeBlue API Key：在调音台点「大肥鱼·机灵」粘贴一次即可")
        elif msg.startswith("BREEZE_HTTP_401") or msg.startswith("BREEZE_HTTP_403"):
            self.statusChanged.emit("BreezeBlue API Key 无效或已过期，请重新粘贴一次")
        elif msg.startswith("BREEZE_HTTP_"):
            self.statusChanged.emit("大肥鱼官方声线暂时不可用：" + msg[12:80])
        elif msg.startswith("BREEZE_") or "Connection" in msg or "timed out" in msg or "Timeout" in msg:
            self.statusChanged.emit("大肥鱼官方声线连接失败，请检查网络（或今日免费积分是否用完）")
        else:
            self.statusChanged.emit("试听生成失败（请检查网络后重试）" if force else "语音合成暂时不可用，已用文字回复")

    def speak(self, text: str, *, force: bool = False) -> bool:
        """自动回复默认遵守 enabled；force=True 为手动点读/试听。"""
        return self._speak_with_spec(text, self.current_spec(), force=force)

    @property
    def speaking(self) -> bool:
        """是否仍在合成或播放语音（含多分块流式播放）。"""
        return bool(self._tts_active or self._speaking or self._stream_active)

    def preview_candidate(self, text: str, voice: str, pitch_hz: int, rate_pct: int) -> bool:
        """调音台试听候选参数（未保存也会按这组参数合成，不改变已保存设置）。"""
        spec = self.make_spec(voice, pitch_hz, rate_pct)
        return self._speak_with_spec(text or PREVIEW_TEXT, spec, force=True)

    def preview(self) -> None:
        # 试听即使在静音状态也响一次
        self._speak_with_spec(PREVIEW_TEXT, self.current_spec(), force=True)

    def local_preview(self, voice: str, pitch_hz: int, rate_pct: int, text: str | None = None) -> bool:
        """拖动滑杆的即时变声试听：用本地已合成的晓晓/晓伊神经底样，经重采样变调
        并保持时长，再由 atempo 调语速。约 0.1–0.3 秒出结果，不依赖当时的网络。
        仅对标准试听句生效；正式回复与保存后的自定义语音仍由 Edge 神经 TTS 按同参数合成。"""
        clean = str(text or LOCAL_PREVIEW_TEXT).strip()
        if clean != LOCAL_PREVIEW_TEXT:
            return False
        voice = voice if voice in LOCAL_PREVIEW_BASES else "zh-CN-XiaoxiaoNeural"
        base = self.base_dir / "assets" / "voice" / LOCAL_PREVIEW_BASES[voice]
        if not base.exists():
            return False
        pitch_hz = max(-20, min(50, int(pitch_hz)))
        rate_pct = max(-20, min(20, int(rate_pct)))
        factor = 1.0 + pitch_hz / 135.0
        rate_factor = 1.0 + rate_pct / 100.0
        tempo = 1.0 / (factor * rate_factor)
        tempo = max(0.5, min(2.0, tempo))
        sr = max(8000, int(round(24000 * factor)))
        key = hashlib.sha1(f"{voice}|{pitch_hz}|{rate_pct}|instant-v1".encode()).hexdigest()[:14]
        out = self.cache_dir / f"instant_{key}.wav"
        self.stop()
        with self._lock:
            self._token += 1
            token = self._token
        if out.exists() and out.stat().st_size > 2000:
            self._play(out)
            return True
        self.statusChanged.emit("正在本地即时变声…")

        def _work() -> None:
            try:
                tmp = out.with_suffix(".tmp.wav")
                flt = f"asetrate={sr},aresample=24000,atempo={tempo:.5f}"
                subprocess.run(
                    ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(base), "-filter:a", flt,
                     "-ac", "1", "-ar", "24000", "-c:a", "pcm_s16le", str(tmp)],
                    check=True, timeout=10,
                    creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
                )
                tmp.replace(out)
                with self._lock:
                    if token != self._token:
                        return
                self._play(out)
            except Exception as exc:  # noqa: BLE001
                log.warning("instant preview failed: %s", exc)
                # 本地滤镜万一不可用，退回云端精确合成
                with self._lock:
                    if token != self._token:
                        return
                self.preview_candidate(clean, voice, pitch_hz, rate_pct)

        threading.Thread(target=_work, name="whale-tts-instant", daemon=True).start()
        return True

    def _play(self, path: Path) -> None:
        try:
            self.player.stop()
            self.player.setSource(QUrl.fromLocalFile(str(path.resolve())))
            self.player.play()
            self._speaking = True
            self.statusChanged.emit("鲸鲸正在说话…")
            self._prune_cache()
        except Exception:
            log.exception("play failed")
            self._tts_active = False

    def _on_play_requested(self, path_str: str, token: int) -> None:
        """主线程槽：只播放仍属于当前语音任务的块。"""
        if not self._is_current(token):
            return
        log.info(
            "voice play chunk %s token=%s text=%s",
            Path(path_str).name,
            token,
            (self._last_text or "")[:18],
        )
        # 切源期间旧媒体的残留 NoMedia / EndOfMedia 不能当成本块播完。
        self._media_ready = False
        self._play(Path(path_str))

    def stop(self) -> None:
        with self._lock:
            self._token += 1
        self._stream_active = False
        self._media_ready = True
        self._chunk_finish.set()
        try:
            self.player.stop()
        except Exception:
            pass
        self._speaking = False
        self._tts_active = False
        self.statusChanged.emit("语音：待机")

    def shutdown(self) -> None:
        with self._lock:
            self._token += 1
        self.stop()

    def _on_media_status(self, status) -> None:
        st = QMediaPlayer.MediaStatus
        if status in (st.LoadedMedia, st.BufferedMedia, st.BufferingMedia):
            self._media_ready = True
            return
        if status == st.EndOfMedia:
            if self._stream_active and not self._media_ready:
                return  # 旧媒体的残留结束事件
            if self._stream_active:
                self._chunk_finish.set()
            else:
                self._chunk_finish.set()
                self._speaking = False
                self._tts_active = False
                self.statusChanged.emit("语音：待机")
        elif status == st.InvalidMedia:
            self._chunk_finish.set()
            if not self._stream_active:
                self._speaking = False
                self._tts_active = False
                self.statusChanged.emit("语音：待机")
        # NoMedia 通常来自 stop()/setSource() 的切换过程；stop() 自己会复位状态，
        # 这里忽略它，避免把刚开始播放的新块误判为已经结束。

    def _on_player_error(self, *args) -> None:
        self._speaking = False
        self._tts_active = False
        self._chunk_finish.set()
        log.warning("audio playback error: %s", args)
        self.statusChanged.emit("扬声器暂时没声音（请检查输出设备）")

    def _prune_cache(self) -> None:
        try:
            files = sorted(list(self.cache_dir.glob("*.mp3")) + list(self.cache_dir.glob("*.wav")), key=lambda p: p.stat().st_mtime, reverse=True)
            for old in files[200:]:
                old.unlink(missing_ok=True)
        except Exception:
            pass
