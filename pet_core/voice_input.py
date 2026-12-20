"""鲸鲸的耳朵：不呆板的本地语音输入。

- 采集：Qt Multimedia QAudioSource（默认输入设备，16kHz 单声道 Int16）。
- 端窗：Silero VAD v6 流式神经网络逐帧（32ms）判断人声概率，不靠固定音量阈值：
  音乐、键盘、环境噪声不会因为“有声音”就被当成说话；说话时背景有音乐也能在
  停顿处自然停下。带走 320ms 预卷、1 秒收尾容忍、最长 18 秒保护。
- 识别：本地 faster-whisper small（int8 CPU），带桌宠领域提示词 + 噪声/音乐下的
  防幻觉过滤，文字只在本机处理，不上传录音。
- 界面：VoiceInputController 负责后台加载/识别与生命周期，不阻塞 Qt 主线程。
"""
from __future__ import annotations

import logging
import os
import queue
import re
import threading
import time
from collections import deque
from pathlib import Path
from typing import Any

import numpy as np
from PyQt6.QtCore import QObject, pyqtSignal

log = logging.getLogger("whale_pet.voice_input")

SAMPLE_RATE = 16000
FRAME_SAMPLES = 512          # Silero v6: 512 samples = 32 ms @ 16k
FRAME_MS = FRAME_SAMPLES / SAMPLE_RATE * 1000.0
VAD_CONTEXT = 64
MODEL_PROMPT = (
    "以下是主人和桌面宠物鲸鲸的日常普通话对话。请写简体中文，逐字记录，"
    "带上自然的逗号、问号、句号和顿号。常用词：鲸鲸、小身体、机器狗、书桌、客厅、"
    "插座、灯光、空调、语音、记住这里、走到这里来。"
)
PUNCTUATION_PROMPT = "以下是普通话的日常对话。请写简体中文，逐字记录，并加上自然的逗号、问号、句号和顿号。"
_DEFAULT_PROMPT = object()

_TRAD_MAP = str.maketrans({
    "現": "现", "這": "这", "裡": "里", "麼": "么", "說": "说", "聽": "听",
    "幫": "帮", "開": "开", "關": "关", "燈": "灯", "書": "书", "記": "记",
    "憶": "忆", "對": "对", "嗎": "吗", "還": "还", "會": "会", "請": "请",
    "讓": "让", "來": "来", "話": "话", "點": "点", "腦": "脑",
    "電": "电", "機": "机", "號": "号", "調": "调", "聲": "声", "音": "音",
    "愛": "爱", "們": "们", "個": "个", "為": "为", "與": "与", "無": "无",
    "過": "过", "沒": "没", "這": "这", "裡": "里", "爲": "为", "給": "给",
    "歐": "欧", "鯨": "鲸", "鷗": "鸥", "靜": "静", "輕": "轻", "喚": "唤",
    "倆": "俩", "嗎": "吗", "麼": "么", "為": "为", "開": "开", "關": "关",
    "謝": "谢", "別": "别", "還": "还", "後": "后", "時": "时", "間": "间", "問": "问",
    "題": "题", "氣": "气", "溫": "温", "門": "门", "車": "车", "魚": "鱼", "龍": "龙",
    "貓": "猫", "頭": "头", "臉": "脸", "認": "认", "識": "识", "覺": "觉", "應": "应",
    "該": "该", "會": "会", "講": "讲", "誰": "谁", "邊": "边", "兒": "儿", "樣": "样",
    "結": "结", "見": "见", "畫": "画", "圖": "图", "歡": "欢", "學": "学", "習": "习",
    "練": "练", "環": "环", "衛": "卫", "廚": "厨", "簾": "帘", "發": "发", "蘋": "苹",
    "視": "视", "頻": "频", "鏡": "镜", "說": "说", "請": "请", "讓": "让", "對": "对",
    "還": "还", "這": "这", "裡": "里", "來": "来", "給": "给", "們": "们", "個": "个",
    "奧": "奥", "喔": "哦",
    "並": "并", "變": "变", "優": "优", "夠": "够", "讓": "让", "後": "后", "嗎": "吗",
})

_HALLUCINATION_RE = re.compile(
    r"(请不吝点赞|请不吝賜讚|点赞.{0,4}订阅|订阅.{0,4}转发|打赏|明镜与点点|"
    r"明鏡與點點|字幕由|字幕志愿者|谢谢观看|谢谢聆听|感谢观看|Amara\.org|"
    r"版权归|版權歸|未经许可|未經許可不|请关注我的频道|MBC|SBS)"
)


def normalize_transcript(text: str) -> str:
    """清理 Whisper 输出：繁转简常用字、去 CJK 间多余空格、过滤音乐幻觉。"""
    s = str(text or "").translate(_TRAD_MAP)
    s = re.sub(r"\s+", " ", s).strip()
    # Whisper 对中文常插入词间空格，去掉中文相邻处的空格。
    s = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", s)
    s = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[，。！？、；：,.!?])", "", s)
    for a, b in ((",", "，"), ("!", "！"), ("?", "？"), (";", "；"), (":", "：")):
        s = re.sub(rf"(?<=[\u4e00-\u9fff]){re.escape(a)}|{re.escape(a)}(?=[\u4e00-\u9fff])", b, s)
    s = s.strip(" ，,、；;：:")
    if not s:
        return ""
    if _HALLUCINATION_RE.search(s):
        # 整句只是背景音乐/歌词导致的幻觉时丢弃；若前面确实有正常指令，只保留前面的部分。
        m = _HALLUCINATION_RE.search(s)
        head = s[: m.start()].strip(" ，,、；;：:。.!！?？")
        if len(head) >= 4:
            s = head
        else:
            return ""
    # 完全重复的单字/短语（音乐长音常诱发“啊啊啊啊…”或复读）
    compact = re.sub(r"[，。！？,.!?\s]", "", s)
    if len(compact) >= 8 and len(set(compact[:16])) <= 2:
        return ""
    if len(s) < 1:
        return ""
    return s


_SENTENCE_END = "。！？!?.…"
_TRAILING_PUNCT_RE = re.compile(r"[。．.!！?？，,、；;：:…—\-~\s]+$")
_LEADING_MARKER_RE = re.compile(
    r"^(嗯嗯|嗯|啊|哎|诶|哦|噢|喂|对了|其实|不过|但是|所以|然后|请问一下|请问|说实话|老实说)"
    r"(?![呢吗吧啊呀啦了的，。！？!?、；;：:…\s])"
)
_MID_CONNECTOR_RE = re.compile(
    r"(?<=[\u4e00-\u9fff])(但是|不过|所以|因为|然后|而且|并且|还有|另外|同时|此外|其实|可是|只是|结果|于是|否则|尤其是|特别是|比如说|比如|你懂|你知道|你明白|你觉得|你认为|你猜)"
    r"(?![呢吗吧啊呀啦的，。！？!?、；;：:…\s])"
)
_QUESTION_START_RE = re.compile(
    r"^(为什么|为啥|怎么|怎样|如何|什么|啥|哪个|哪里|哪儿|谁|几时|几点|几个|几天|几次|多少|多久|多大|多长|多远|"
    r"是不是|能不能|可不可以|要不要|有没有|对不对|好不好|行不行|该不该|值不值|咋)"
)
_QUESTION_TAIL_RE = re.compile(r"(?<![什怎这那多要])(吗|嘛|么|呢)$")
_QUESTION_WORD_RE = re.compile(
    r"(怎么样|怎么|怎样|为什么|为啥|什么|啥|哪个|哪里|哪儿|谁|几点|几时|几个|几天|几次|多少|多久|多大|多长|多远|"
    r"是不是|能不能|可不可以|要不要|有没有|对不对|好不好|行不行|该不该|值不值|如何|咋)"
)
_UNFINISHED_SUFFIXES = (
    "然后", "但是", "不过", "因为", "所以", "就是", "而且", "还有", "另外", "比如", "比如说",
    "如果", "要是", "虽然", "或者", "并且", "以及", "接着", "结果", "于是", "否则", "比方说",
    "我想说", "我想问", "请问", "帮我", "麻烦你", "对了", "其实",
)


def _is_cjk(ch: str) -> bool:
    return "\u4e00" <= ch <= "\u9fff"


def _question_like(text: str) -> bool:
    core = text.strip(" ，,、；;：:…—-~")
    if not core:
        return False
    # 只看最后一个分句是不是问句，避免“我是一个什么样的人，然后…”被误判成问号
    last_clause = re.split(r"[，,。！？!?；;：:、\n]", core)[-1].strip()
    if not last_clause:
        return False
    if _QUESTION_TAIL_RE.search(last_clause):
        return True
    # 去掉开头常见的语气/连接词再判断是否以疑问词开头
    stripped = re.sub(r"^(嗯嗯|嗯|啊|哎|诶|哦|噢|那个|请问|其实|不过|但是|所以|然后)[，,]?", "", last_clause)
    if _QUESTION_START_RE.match(stripped):
        return True
    if re.search(r"(你知道|你觉得|你认为|你懂|你明白|你说|你看看|你猜).*(吗|呢|吧)$", stripped):
        return True
    for m in _QUESTION_WORD_RE.finditer(last_clause):
        prefix = last_clause[max(0, m.start() - 6):m.start()]
        if re.search(r"(不知道|不明白|不懂|不晓得|没明白|不管|无论|没有|没)$", prefix):
            continue
        return True
    return False


def _insert_comma_before(s: str, pattern: re.Pattern[str]) -> str:
    def repl(m: re.Match[str]) -> str:
        start = m.start()
        prev = s[start - 1] if start > 0 else ""
        if not prev or prev in "，,。.!！?？、；;：:…— \t\r\n":
            return m.group(0)
        return "，" + m.group(0)
    return pattern.sub(repl, s)


def restore_punctuation(text: str) -> str:
    """给 Whisper 输出的中文补上自然的逗号、问号、句号（不改变原词，尽量克制）。

    Whisper small 对中文短句经常整段不加标点；先按口语停顿线索（句首语气词、连接词、
    句尾疑问语气）插入逗号/问号/句号。已经带标点的文本保持原样，只整理中文之间的半角标点。
    """
    s = str(text or "").strip()
    if not s or not any(_is_cjk(ch) for ch in s):
        return s
    # 与 normalize_transcript 一致：中文相邻处的半角标点转全角
    for a, b in ((",", "，"), ("!", "！"), ("?", "？"), (";", "；"), (":", "：")):
        s = re.sub(rf"(?<=[\u4e00-\u9fff]){re.escape(a)}|{re.escape(a)}(?=[\u4e00-\u9fff])", b, s)
    s = re.sub(r"(?<=[\u4e00-\u9fff])\s+(?=[\u4e00-\u9fff])", "", s)
    s = s.strip()
    if not s:
        return ""
    # 只有一个字/一个英文词的短应答不加句号（如“对”“好”“A”）
    compact_all = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", s)
    if len(compact_all) <= 1:
        return s
    # 句首语气词/连接词后加逗号
    m = _LEADING_MARKER_RE.match(s)
    if m:
        rest = s[m.end():]
        if rest:
            s = m.group(1) + "，" + rest
    # 句中的转折/因果/顺承连接词前加逗号
    s = _insert_comma_before(s, _MID_CONNECTOR_RE)
    # 常见话头后加逗号
    s = re.sub(r"(?<![，,。！？!?；;：:、…—])(我想问一下|我想知道|我想说|说实话|老实说|总之|反正|换句话说|也就是说|举个例子|顺便说一下|顺便说一句|其实|首先|其次)(?=[\u4e00-\u9fffA-Za-z0-9])", lambda m: m.group(0) + "，", s)
    s = re.sub(r"，{2,}", "，", s)
    # 句末标点
    if s[-1] in "，,、；;：:":
        s = s[:-1] + ("？" if _question_like(s[:-1]) else "。")
    elif s[-1] not in _SENTENCE_END:
        s += "？" if _question_like(s) else "。"
    return s


def looks_unfinished(text: str) -> bool:
    """判断一句话是否明显还没说完（停顿在连接词/话头后面，适合继续竖起耳朵听）。"""
    s = str(text or "").strip()
    if not s:
        return False
    if s[-1] in "，,、；;：:—-…":
        return True
    compact = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "", s)
    if not compact:
        return False
    return any(compact.endswith(cue) for cue in _UNFINISHED_SUFFIXES)


def join_transcript(carry: str, new_text: str) -> str:
    """把思考停顿前后说出的两段话自然接成一句。"""
    a = str(carry or "").strip()
    b = str(new_text or "").strip()
    if not a:
        return b
    if not b:
        return a
    a = _TRAILING_PUNCT_RE.sub("", a).rstrip("，,、；;：:—-~ ")
    if not a:
        return b
    if any(a.endswith(cue) for cue in _UNFINISHED_SUFFIXES):
        sep = ""
    elif a[-1].isascii() and a[-1].isalnum() and b[0].isascii() and b[0].isalnum():
        sep = ""
    else:
        sep = "，"
    return a + sep + b


def _resample(pcm: np.ndarray, src_rate: int, dst_rate: int = SAMPLE_RATE) -> np.ndarray:
    if src_rate == dst_rate or len(pcm) == 0:
        return pcm.astype(np.float32, copy=False)
    ratio = dst_rate / float(src_rate)
    n_out = max(1, int(round(len(pcm) * ratio)))
    x_old = np.linspace(0.0, len(pcm) - 1.0, num=len(pcm), dtype=np.float32) if len(pcm) > 1 else np.zeros(1, np.float32)
    x_new = np.linspace(0.0, len(pcm) - 1.0, num=n_out, dtype=np.float32)
    if len(pcm) == 1:
        return np.full(n_out, float(pcm[0]), dtype=np.float32)
    return np.interp(x_new, x_old, pcm).astype(np.float32)


def normalize_asr_level(pcm: np.ndarray) -> np.ndarray:
    """对小音量/离得远的麦克风录音做温和自动增益（不改变正常音量的录音）。

    只提升 RMS 低于约 -23 dBFS 的声音，最大 10 倍，并留 peak 余量避免削波。
    """
    x = np.asarray(pcm, dtype=np.float32).reshape(-1)
    if x.size == 0:
        return x
    x = x - float(np.mean(x))
    rms = float(np.sqrt(np.mean(x * x)))
    if rms < 1e-5:
        return x.astype(np.float32)
    target = 0.07
    if rms < target:
        gain = min(10.0, target / rms)
        peak = float(np.max(np.abs(x)))
        if peak > 1e-6:
            gain = min(gain, 0.95 / peak)
        if gain > 1.0:
            x = np.clip(x * gain, -1.0, 1.0)
    return x.astype(np.float32)


class StreamingSileroVad:
    """Stateful Silero VAD v6 ONNX: each call consumes exactly 512 samples @16k."""

    def __init__(self, model_path: str | os.PathLike | None = None):
        import onnxruntime as ort
        from faster_whisper.utils import get_assets_path

        path = str(model_path) if model_path else os.path.join(get_assets_path(), "silero_vad_v6.onnx")
        opts = ort.SessionOptions()
        opts.inter_op_num_threads = 1
        opts.intra_op_num_threads = 1
        opts.enable_cpu_mem_arena = False
        opts.log_severity_level = 4
        self.session = ort.InferenceSession(path, providers=["CPUExecutionProvider"], sess_options=opts)
        self.reset()

    def reset(self) -> None:
        self._h = np.zeros((1, 1, 128), dtype=np.float32)
        self._c = np.zeros((1, 1, 128), dtype=np.float32)
        self._context = np.zeros(VAD_CONTEXT, dtype=np.float32)

    def prob(self, frame: np.ndarray) -> float:
        x = np.asarray(frame, dtype=np.float32).reshape(-1)
        if len(x) != FRAME_SAMPLES:
            raise ValueError(f"VAD frame must be {FRAME_SAMPLES} samples, got {len(x)}")
        inp = np.concatenate([self._context, x]).reshape(1, FRAME_SAMPLES + VAD_CONTEXT).astype(np.float32)
        out, self._h, self._c = self.session.run(None, {"input": inp, "h": self._h, "c": self._c})
        self._context = x[-VAD_CONTEXT:].copy()
        return float(np.asarray(out).reshape(-1)[0])


class SpeechEndpointDetector:
    """Endpointing around a speech-probability model (no rigid loudness gate)."""

    def __init__(
        self,
        vad: Any,
        *,
        start_threshold: float = 0.55,
        end_threshold: float = 0.30,
        start_frames: int = 2,
        end_silence_ms: int = 950,
        pre_roll_ms: int = 320,
        tail_pad_ms: int = 220,
        min_speech_ms: int = 250,
        max_speech_s: float = 18.0,
    ):
        self.vad = vad
        self.start_threshold = float(start_threshold)
        self.end_threshold = float(end_threshold)
        self.start_frames = int(start_frames)
        self.end_silence_frames = max(1, int(round(end_silence_ms / FRAME_MS)))
        self.tail_pad_frames = max(1, int(round(tail_pad_ms / FRAME_MS)))
        self.min_speech_frames = max(1, int(round(min_speech_ms / FRAME_MS)))
        self.max_frames = max(1, int(round(max_speech_s * 1000.0 / FRAME_MS)))
        self.pre_roll: deque[np.ndarray] = deque(maxlen=max(1, int(round(pre_roll_ms / FRAME_MS))))
        self.triggered = False
        self._consecutive = 0
        self._frames: list[np.ndarray] = []
        self._silence = 0
        self.done = False
        self.utterance: np.ndarray | None = None

    def _finish_utterance(self, trim_silence: bool = True) -> np.ndarray | None:
        frames = list(self._frames)
        if not frames:
            return None
        if trim_silence and self._silence > self.tail_pad_frames:
            keep = len(frames) - (self._silence - self.tail_pad_frames)
            frames = frames[: max(0, keep)]
        if len(frames) < self.min_speech_frames:
            return None
        return np.concatenate(frames).astype(np.float32)

    def feed(self, frame: np.ndarray) -> dict[str, Any]:
        if self.done:
            return {"state": "done", "done": True, "prob": 0.0, "utterance": self.utterance}
        x = np.asarray(frame, dtype=np.float32).reshape(-1)
        p = float(self.vad.prob(x))
        if not self.triggered:
            self.pre_roll.append(x.copy())
            if p >= self.start_threshold:
                self._consecutive += 1
            else:
                self._consecutive = 0
            if self._consecutive >= self.start_frames:
                self.triggered = True
                self._frames = list(self.pre_roll)
                self._silence = 0
                return {"state": "speech_start", "done": False, "prob": p, "utterance": None,
                        "speaking": sum(1 for _ in self._frames) / (1000.0 / FRAME_MS)}
            return {"state": "silence", "done": False, "prob": p, "utterance": None}
        self._frames.append(x.copy())
        if p < self.end_threshold:
            self._silence += 1
        else:
            self._silence = 0
        if self._silence >= self.end_silence_frames or len(self._frames) >= self.max_frames:
            self.done = True
            self.utterance = self._finish_utterance(trim_silence=True)
            return {"state": "done", "done": True, "prob": p, "utterance": self.utterance}
        return {"state": "speech", "done": False, "prob": p, "utterance": None}

    def finish(self) -> np.ndarray | None:
        """Manual end (user tapped mic again): keep all captured speech frames."""
        if self.done:
            return self.utterance
        self.done = True
        if self.triggered:
            self.utterance = self._finish_utterance(trim_silence=True)
        return self.utterance


class VoiceInputEngine:
    """Local faster-whisper transcription; model loaded lazily once per process."""

    def __init__(self, base_dir: Path | str, *, cpu_threads: int = 4, prefer: str = "small"):
        self.base_dir = Path(base_dir).resolve()
        self.cpu_threads = int(cpu_threads)
        self.prefer = prefer
        self._model: Any = None
        self._model_lock = threading.Lock()
        self._infer_lock = threading.Lock()
        self.load_error = ""

    def model_dir(self) -> Path | None:
        for name in (("faster-whisper-small", "faster-whisper-base") if self.prefer == "small" else ("faster-whisper-base", "faster-whisper-small")):
            d = self.base_dir / "runtime" / "models" / name
            if (d / "model.bin").exists() and (d / "model.bin").stat().st_size > 20_000_000 and (d / "config.json").exists():
                return d
        return None

    @property
    def available(self) -> bool:
        return self.model_dir() is not None

    def load_model(self) -> Any:
        if self._model is not None:
            return self._model
        with self._model_lock:
            if self._model is not None:
                return self._model
            d = self.model_dir()
            if d is None:
                raise RuntimeError("语音识别模型还没准备好（runtime/models 里缺少 faster-whisper 模型）")
            from faster_whisper import WhisperModel
            self._model = WhisperModel(str(d), device="cpu", compute_type="int8", cpu_threads=self.cpu_threads, local_files_only=True)
            log.info("voice input model loaded: %s", d.name)
            return self._model

    def transcribe(self, audio: np.ndarray | bytes, sample_rate: int = SAMPLE_RATE, *, beam_size: int = 5,
                   initial_prompt: Any = _DEFAULT_PROMPT, return_meta: bool = False, hotwords: str | None = None) -> Any:
        """audio: float32 mono [-1,1] or int16 PCM bytes. Returns cleaned text or ''.

        唤醒常驻监听应传 initial_prompt=None：带“鲸鲸/唤醒词”的提示词会诱导 Whisper 在
        主人自言自语或含糊短音上幻觉出唤醒词；return_meta=True 时返回置信度等元数据供门控。
        """
        def _empty() -> Any:
            return {"text": "", "avgLogprob": -9.0, "maxNoSpeechProb": 1.0, "durationSec": 0.0} if return_meta else ""

        if isinstance(audio, (bytes, bytearray, memoryview)):
            pcm = np.frombuffer(bytes(audio), dtype=np.int16).astype(np.float32) / 32768.0
        else:
            pcm = np.asarray(audio, dtype=np.float32).reshape(-1)
            if pcm.size and float(np.max(np.abs(pcm))) > 1.5:
                pcm = pcm / 32768.0
        if sample_rate != SAMPLE_RATE:
            pcm = _resample(pcm, int(sample_rate), SAMPLE_RATE)
        if pcm.size < int(0.12 * SAMPLE_RATE):
            return _empty()
        # Remove DC offset; whisper feature extractor expects [-1, 1]. 对远/小声说话做温和增益。
        pcm = normalize_asr_level(np.clip(pcm - float(np.mean(pcm)), -1.0, 1.0).astype(np.float32))
        model = self.load_model()
        parts: list[str] = []
        logprobs: list[float] = []
        no_speeches: list[float] = []
        # 同一个本地模型被手动语音输入和后台唤醒共用；推理期间串行，避免并发调用 ONNX 模型。
        with self._infer_lock:
            prompt = MODEL_PROMPT if initial_prompt is _DEFAULT_PROMPT else initial_prompt
            kwargs: dict[str, Any] = dict(
                language="zh",
                task="transcribe",
                beam_size=max(1, int(beam_size)),
                temperature=0.0,
                condition_on_previous_text=False,
                vad_filter=True,
                vad_parameters={"threshold": 0.45, "min_silence_duration_ms": 350, "speech_pad_ms": 160},
                no_speech_threshold=0.65,
                log_prob_threshold=-1.0,
                compression_ratio_threshold=2.4,
                without_timestamps=True,
            )
            if prompt:
                kwargs["initial_prompt"] = prompt
            if hotwords:
                kwargs["hotwords"] = str(hotwords)
            segs, info = model.transcribe(pcm, **kwargs)
            for seg in segs:
                t = str(getattr(seg, "text", "") or "").strip()
                if not t:
                    continue
                try:
                    if getattr(seg, "avg_logprob", None) is not None:
                        logprobs.append(float(seg.avg_logprob))
                    if getattr(seg, "no_speech_prob", None) is not None:
                        no_speeches.append(float(seg.no_speech_prob))
                    if float(getattr(seg, "no_speech_prob", 0.0)) > 0.80 and float(getattr(seg, "avg_logprob", 0.0)) < -0.9:
                        continue
                except Exception:
                    pass
                parts.append(t)
        text = normalize_transcript(" ".join(parts))
        if text:
            text = restore_punctuation(text)
        if not return_meta:
            return text
        return {
            "text": text,
            "avgLogprob": round(sum(logprobs) / len(logprobs), 3) if logprobs else -9.0,
            "maxNoSpeechProb": round(max(no_speeches), 3) if no_speeches else 1.0,
            "durationSec": round(float(pcm.size) / SAMPLE_RATE, 2),
        }


class VoiceInputController(QObject):
    """Qt-side microphone capture + worker-thread endpointing/transcription."""

    stateChanged = pyqtSignal(str, str)   # state, human message
    transcriptReady = pyqtSignal(str)
    notice = pyqtSignal(str)
    _done = pyqtSignal(int, str, str)      # generation, text, notice

    def __init__(self, base_dir: Path | str, parent: QObject | None = None, *, config: dict[str, Any] | None = None):
        super().__init__(parent)
        self.base_dir = Path(base_dir).resolve()
        vcfg = (config or {}).get("voiceInput") if isinstance(config, dict) else None
        if not isinstance(vcfg, dict):
            vcfg = {}
        self.end_silence_ms = max(800, int(vcfg.get("endSilenceMs", 2200) or 2200))
        self.no_speech_timeout = max(5.0, float(vcfg.get("noSpeechTimeoutSec", 25.0) or 25.0))
        self.max_speech_s = max(10.0, float(vcfg.get("maxSpeechSec", 45.0) or 45.0))
        self.continuation_wait_s = max(3.0, float(vcfg.get("continuationWaitSec", 15.0) or 15.0))
        self.engine = VoiceInputEngine(self.base_dir)
        self._state = "idle"
        self._generation = 0
        self._audio: Any = None
        self._io: Any = None
        self._thread: threading.Thread | None = None
        self._queue: queue.Queue[bytes] = queue.Queue()
        self._cancel = threading.Event()
        self._finish = threading.Event()
        self._wait_timeout_s = self.no_speech_timeout
        self._end_silence_ms = self.end_silence_ms
        self._quiet_timeout = False
        self._capture_rate = SAMPLE_RATE
        self._done.connect(self._on_done)

    @property
    def state(self) -> str:
        return self._state

    @property
    def active(self) -> bool:
        return self._state != "idle"

    def prewarm(self) -> None:
        """Load the local model in the background so the first mic tap is snappy."""
        if self.engine._model is not None or not self.engine.available:
            return

        def _load() -> None:
            try:
                self.engine.load_model()
            except Exception as exc:  # noqa: BLE001
                log.info("voice input prewarm skipped: %s", exc)

        threading.Thread(target=_load, name="whale-voice-input-prewarm", daemon=True).start()

    def _emit_state(self, state: str, message: str) -> None:
        self._state = state
        self.stateChanged.emit(state, message)

    def start(self, *, wait_timeout_s: float | None = None, end_silence_ms: int | None = None, quiet_timeout: bool = False) -> bool:
        if self._state != "idle":
            return False
        if not self.engine.available:
            self.notice.emit("语音识别模型还没安装好，暂时用打字和我说话吧～")
            return False
        from PyQt6.QtMultimedia import QAudioFormat, QAudioSource, QMediaDevices

        device = QMediaDevices.defaultAudioInput()
        if device is None or device.isNull():
            self.notice.emit("没有找到麦克风，检查一下电脑的输入设备设置吧～")
            return False
        fmt = QAudioFormat()
        fmt.setSampleRate(SAMPLE_RATE)
        fmt.setChannelCount(1)
        fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
        if not device.isFormatSupported(fmt):
            # Fallback: preferred format; worker resamples to 16k.
            fmt = device.preferredFormat()
            try:
                if fmt.sampleFormat() not in (QAudioFormat.SampleFormat.Int16,):
                    fmt.setSampleFormat(QAudioFormat.SampleFormat.Int16)
            except Exception:
                pass
            fmt.setChannelCount(1)
        self._capture_rate = int(fmt.sampleRate() or SAMPLE_RATE)
        self._generation += 1
        gen = self._generation
        self._wait_timeout_s = max(3.0, float(wait_timeout_s)) if wait_timeout_s is not None else self.no_speech_timeout
        self._end_silence_ms = max(800, int(end_silence_ms)) if end_silence_ms is not None else self.end_silence_ms
        self._quiet_timeout = bool(quiet_timeout)
        self._queue = queue.Queue()
        self._cancel.clear()
        self._finish.clear()
        self._state = "preparing"
        self.stateChanged.emit("preparing", "正在竖起耳朵…")
        try:
            self._audio = QAudioSource(device, fmt, self)
            self._audio.setBufferSize(max(3200, int(self._capture_rate * 0.12) * 2))
            self._io = self._audio.start()
            if self._io is None:
                self._cleanup_audio()
                self._state = "idle"
                self.notice.emit("麦克风没能打开，检查一下输入设备吧～")
                self.stateChanged.emit("idle", "")
                return False
            self._io.readyRead.connect(self._on_audio_ready)

            def _run() -> None:
                self._worker(gen)
            self._thread = threading.Thread(target=_run, name="whale-voice-input", daemon=True)
            self._thread.start()
            return True
        except Exception as exc:  # noqa: BLE001
            log.warning("voice input start failed: %s", exc)
            self._cleanup_audio()
            self._state = "idle"
            self.notice.emit("麦克风打开失败，检查一下系统输入设备吧～")
            self.stateChanged.emit("idle", "")
            return False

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

    def finish(self) -> None:
        """User tapped mic again while listening: stop and transcribe what was said."""
        if self._state == "listening":
            self._finish.set()

    def toggle(self) -> None:
        if self._state == "idle":
            self.start()
        elif self._state == "listening":
            self.finish()
        else:
            self.cancel()

    def cancel(self) -> None:
        if self._state == "idle":
            return
        self._cancel.set()
        self._finish.set()
        self.notice.emit("好，我先不听了～")

    def shutdown(self) -> None:
        try:
            self._cancel.set()
            self._finish.set()
        except Exception:
            pass
        self._cleanup_audio()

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

    def _on_done(self, gen: int, text: str, notice: str) -> None:
        if gen != self._generation:
            return
        self._cleanup_audio()
        self._state = "idle"
        self.stateChanged.emit("idle", "")
        if notice:
            self.notice.emit(notice)
        if text:
            self.transcriptReady.emit(text)

    def _worker(self, gen: int) -> None:
        state = {"text": "", "notice": ""}
        try:
            self.engine.load_model()
            if self._cancel.is_set():
                return
            from faster_whisper.vad import get_vad_model  # noqa: F401  # ensure asset present
            vad = StreamingSileroVad()
            self._emit_state("listening", "我在听呢：你慢慢想、慢慢说，说完停顿一下我再发出去～")
            carry = ""
            max_rounds = 4
            for round_no in range(max_rounds):
                try:
                    vad.reset()
                except Exception:
                    pass
                detector = SpeechEndpointDetector(
                    vad,
                    start_threshold=0.40,
                    end_threshold=0.22,
                    start_frames=2,
                    end_silence_ms=self._end_silence_ms,
                    pre_roll_ms=420,
                    tail_pad_ms=260,
                    min_speech_ms=180,
                    max_speech_s=self.max_speech_s,
                )
                wait_limit = self._wait_timeout_s if round_no == 0 else self.continuation_wait_s
                if round_no > 0:
                    self._emit_state("listening", "嗯，我还在听，你慢慢想、接着说完～")
                listen_started = time.time()
                pending = np.zeros(0, dtype=np.float32)
                finished_audio = None
                timed_out = False
                while True:
                    if self._cancel.is_set():
                        return
                    try:
                        chunk = self._queue.get(timeout=0.05)
                    except queue.Empty:
                        if self._finish.is_set():
                            finished_audio = detector.finish()
                            break
                        if not detector.triggered and time.time() - listen_started > wait_limit:
                            timed_out = True
                            break
                        continue
                    if self._capture_rate == SAMPLE_RATE:
                        samples = np.frombuffer(chunk[: len(chunk) // 2 * 2], dtype=np.int16).astype(np.float32) / 32768.0
                    else:
                        raw = np.frombuffer(chunk[: len(chunk) // 2 * 2], dtype=np.int16).astype(np.float32) / 32768.0
                        samples = _resample(raw, self._capture_rate, SAMPLE_RATE)
                    if samples.size:
                        pending = np.concatenate([pending, samples]) if pending.size else samples
                    while pending.size >= FRAME_SAMPLES:
                        frame = pending[:FRAME_SAMPLES]
                        pending = pending[FRAME_SAMPLES:]
                        res = detector.feed(frame)
                        if res.get("done"):
                            finished_audio = res.get("utterance")
                            break
                        if self._finish.is_set():
                            finished_audio = detector.finish()
                            break
                    if finished_audio is not None or detector.done:
                        break
                    if self._finish.is_set():
                        finished_audio = detector.finish()
                        break
                    if not detector.triggered and time.time() - listen_started > wait_limit:
                        timed_out = True
                        break
                if self._cancel.is_set():
                    return
                if timed_out and not detector.triggered:
                    if carry:
                        state["text"] = restore_punctuation(carry)
                        return
                    if not self._quiet_timeout:
                        state["notice"] = "没听到你说话呀，准备好了再点一下麦克风～"
                    return
                if finished_audio is None or len(finished_audio) < int(0.20 * SAMPLE_RATE):
                    if carry:
                        state["text"] = restore_punctuation(carry)
                        return
                    state["notice"] = "没听到清晰的话，再说一次吧～"
                    return
                self._emit_state("processing", "正在认真听清你刚才的话…")
                t0 = time.time()
                text = self.engine.transcribe(finished_audio.astype(np.float32))
                log.info("voice input transcribed %.2fs audio -> %r (%.2fs)%s", len(finished_audio) / SAMPLE_RATE, text, time.time() - t0, f" [continuation {round_no}]" if round_no else "")
                if self._cancel.is_set():
                    return
                if not text:
                    if carry:
                        state["text"] = restore_punctuation(carry)
                        return
                    state["notice"] = "刚才背景声有点杂，我没听清，再说一次好吗？"
                    return
                combined = join_transcript(carry, text) if carry else text
                if looks_unfinished(combined) and not self._finish.is_set() and round_no + 1 < max_rounds:
                    carry = combined
                    # 先别急着把半句话发出去：回到倾听，等你思考完接着说完
                    self._emit_state("listening", "嗯，你接着说，我在听～")
                    continue
                state["text"] = restore_punctuation(combined)
                return
        except Exception as exc:  # noqa: BLE001
            log.warning("voice input failed: %s", exc)
            state["notice"] = "耳朵刚才走神了，再说一次试试？"
        finally:
            try:
                self._done.emit(gen, state["text"], state["notice"])
            except Exception:
                pass
