"""Read-only WALL-E sub-agent adapter.

WALL-E (瓦力) is DigitalLife's desktop-tutor persona.  The whale pet is allowed
to call that persona as a sub-capability, but must not mutate any DigitalLife
file or write conversation memory.  This module therefore only reads the
prepared config/identity/fixed-memory files and sends one HTTP request using
the configured model endpoint.
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from common import DIGITAL_LIFE, BridgeError, clip, load_digital_life_config

IDENTITY_FILE = DIGITAL_LIFE / "data" / "identity.json"
FIXED_MEMORY_FILE = DIGITAL_LIFE / "data" / "fixed_memory.json"
MAX_FIXED_MEMORY_CHARS = 3500


def _read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8-sig"))
    except Exception:
        return default


def _system_prompt() -> str:
    cfg = load_digital_life_config()
    prompt_cfg = cfg.get("prompt") or {}
    identity = _read_json(IDENTITY_FILE, {})
    fixed = _read_json(FIXED_MEMORY_FILE, {})
    if isinstance(fixed, dict):
        fixed_text = (
            fixed.get("content")
            or fixed.get("memory")
            or json.dumps(fixed, ensure_ascii=False)
        )
    else:
        fixed_text = str(fixed)
    ai_name = identity.get("ai_name") or identity.get("name") or "瓦力"
    ai_persona = identity.get("persona") or identity.get("description") or ""
    prefix = prompt_cfg.get("system_prefix") or "桌面导师"
    parts = [
        f"你是 {ai_name}（WALL-E），由鲸鲸桌宠调用的只读子能力。",
        f"人设：{ai_persona}" if ai_persona else "",
        f"基础规则：{prefix}",
        "限制：你不调用任何工具、不读写文件、不执行命令、不修改任何项目；回答保持简短直接（中文，必要时分点）。",
        "如果问题缺少上下文或你无法确定，请明确说明，不要编造工具执行结果。",
    ]
    if fixed_text:
        parts.append("固定记忆（只读参考）：\n" + str(fixed_text)[:MAX_FIXED_MEMORY_CHARS])
    return "\n\n".join(part for part in parts if part)


def _api_endpoint(base_url: str) -> str:
    base = (base_url or "https://api.deepseek.com/v1").rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    return base + "/chat/completions"


def ask(question: str, context: str = "") -> str:
    question = (question or "").strip()
    if not question:
        raise BridgeError("missing_question", "ask_question 需要 question（要问瓦力子能力的问题）")
    cfg = load_digital_life_config()
    api_cfg = cfg.get("api") or {}
    api_key = api_cfg.get("api_key") or ""
    if not api_key:
        raise BridgeError("walle_missing_key", "DigitalLife 配置缺少 api.api_key")
    model = api_cfg.get("model") or "deepseek-chat"
    user_text = question
    if context and str(context).strip():
        user_text = f"背景：{str(context).strip()[:2000]}\n\n问题：{question}"
    payload = {
        "model": model,
        "messages": [
            {"role": "system", "content": _system_prompt()},
            {"role": "user", "content": user_text},
        ],
        "temperature": 0.7,
        "max_tokens": 800,
        "stream": False,
    }
    request = urllib.request.Request(
        _api_endpoint(api_cfg.get("base_url", "")),
        data=json.dumps(payload).encode("utf-8"),
        headers={
            "Content-Type": "application/json",
            "Authorization": f"Bearer {api_key}",
        },
        method="POST",
    )
    try:
        with urllib.request.urlopen(request, timeout=60) as response:
            raw = response.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")[:400]
        raise BridgeError("walle_api", f"瓦力子能力接口返回 {exc.code}：{clip(body, 400)}") from exc
    except urllib.error.URLError as exc:
        raise BridgeError("walle_api", f"无法连接瓦力子能力接口：{exc.reason}") from exc
    try:
        data = json.loads(raw)
        content = data["choices"][0]["message"]["content"]
    except Exception as exc:  # noqa: BLE001
        raise BridgeError("walle_api", f"瓦力子能力返回格式异常：{clip(raw, 300)}") from exc
    content = (content or "").strip()
    if not content:
        raise BridgeError("walle_empty", "瓦力子能力返回了空内容")
    return content


def ask_text(question: str, context: str = "") -> str:
    return clip("瓦力（只读子能力）回答：\n" + ask(question, context))
