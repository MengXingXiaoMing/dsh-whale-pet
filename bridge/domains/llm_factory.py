"""LLM factory domain adapter for the prepared LlamaFactory checkout.

LlamaFactory is an optional local integration. Long-running LlamaFactory
commands use the Python given by WHALE_LLAMA_PYTHON (or the current
interpreter by default) that already has the training stack installed.
Nothing inside LlamaFactory is edited.
"""
from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.request
from pathlib import Path
from typing import Any

from common import (
    LLAMA_PYTHON,
    LLAMAFACTORY,
    ROOT,
    RUNTIME,
    BridgeError,
    clip,
    now_iso,
    read_job,
    read_json,
    redact,
    spawn_job,
    tail_file,
    write_json_atomic,
)

ALLOWED_CONFIG_SUFFIXES = {".yaml", ".yml"}
ENV_CACHE = RUNTIME / "llm_env_cache.json"


def _check_python() -> None:
    if not LLAMA_PYTHON.exists():
        raise BridgeError("llama_python_missing", f"找不到 LlamaFactory 训练环境 Python：{LLAMA_PYTHON}")
    if not LLAMAFACTORY.exists():
        raise BridgeError("llamafactory_missing", f"找不到 LlamaFactory 源码目录：{LLAMAFACTORY}")


def _resolve_config(value: str) -> Path:
    if not value or not isinstance(value, str):
        raise BridgeError("missing_parameter", "该操作需要 config（示例或训练/导出配置文件的路径）")
    raw = Path(value)
    candidate = raw if raw.is_absolute() else LLAMAFACTORY / raw
    try:
        resolved = candidate.resolve()
        resolved.relative_to(LLAMAFACTORY.resolve())
    except Exception as exc:
        raise BridgeError("invalid_path", "config 必须位于 LlamaFactory 目录内（例如 examples/train_lora/…）") from exc
    if resolved.suffix.lower() not in ALLOWED_CONFIG_SUFFIXES:
        raise BridgeError("invalid_config", "config 必须是 .yaml / .yml 文件")
    if not resolved.is_file():
        raise BridgeError("config_not_found", f"找不到配置文件：{value}")
    return resolved


def _parse_yaml(path: Path) -> dict[str, Any]:
    try:
        import yaml  # type: ignore
    except Exception as exc:  # pragma: no cover
        raise BridgeError("yaml_missing", f"缺少 PyYAML：{exc}") from exc
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8-sig"))
    except Exception as exc:  # noqa: BLE001
        raise BridgeError("invalid_config", f"配置文件解析失败：{exc}") from exc
    if not isinstance(data, dict):
        raise BridgeError("invalid_config", "配置文件不是 YAML 映射")
    return data


def environment_text() -> str:
    _check_python()
    cached = read_json(ENV_CACHE, {})
    if isinstance(cached, dict) and cached.get("checkedAt", 0) and time.time() - float(cached["checkedAt"]) < 3600:
        return clip(cached["text"])
    script = r"""
import json, platform
info = {"python": platform.python_version()}
try:
    import torch
    info["torch"] = torch.__version__
    info["cuda"] = bool(torch.cuda.is_available())
    info["gpu"] = torch.cuda.get_device_name(0) if torch.cuda.is_available() else None
except Exception as exc:
    info["torch_error"] = str(exc)
try:
    import importlib.metadata as md
    info["llamafactory"] = md.version("llamafactory")
except Exception:
    try:
        import llamafactory
        info["llamafactory"] = getattr(llamafactory, "__version__", "unknown")
    except Exception as exc:
        info["llamafactory_error"] = str(exc)
for mod in ("peft", "transformers", "trl"):
    try:
        import importlib.metadata as md
        info[mod] = md.version(mod)
    except Exception:
        pass
print(json.dumps(info, ensure_ascii=False))
"""
    try:
        proc = subprocess.run(
            [str(LLAMA_PYTHON), "-c", script],
            cwd=str(LLAMAFACTORY),
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=45,
            env={**os.environ, "PYTHONUTF8": "1", "PYTHONIOENCODING": "utf-8"},
        )
    except Exception as exc:  # noqa: BLE001
        raise BridgeError("env_probe_failed", f"探测 LlamaFactory 环境失败：{exc}") from exc
    lines = [line for line in (proc.stdout or "").strip().splitlines() if line.strip()]
    info: dict[str, Any] = {}
    if lines:
        try:
            info = json.loads(lines[-1])
        except Exception:
            info = {}
    examples = sorted(str(p.relative_to(LLAMAFACTORY)) for p in (LLAMAFACTORY / "examples").rglob("*.yaml"))[:200]
    text_lines = [
        f"LlamaFactory 目录：{LLAMAFACTORY}",
        f"训练环境 Python：{LLAMA_PYTHON}",
        f"venv（桌宠/bridge）：{ROOT.parent / 'venv' / 'Scripts' / 'python.exe'}（无 peft/llamafactory，不用于训练）",
        f"探测结果：{json.dumps(info, ensure_ascii=False)}",
        f"示例配置：{len(examples)} 个（examples/inference、examples/train_lora 等），可用 list_examples 查看",
        "支持动作：train / export / eval / api / webui / webchat / chat / job_status / stop_job / validate_config / list_examples / environment",
        "注意：train 会真实消耗 GPU 与时间，必须已获用户批准（由 DSH 审批确认）；本工具不会修改 LlamaFactory 源码。",
    ]
    if proc.returncode not in (0, None):
        text_lines.append(f"环境探测返回码：{proc.returncode}；stderr：{clip(proc.stderr or '', 500)}")
    text = "\n".join(text_lines)
    write_json_atomic(ENV_CACHE, {"checkedAt": time.time(), "text": text})
    return clip(text)


def list_examples_text(query: str = "") -> str:
    if not LLAMAFACTORY.exists():
        raise BridgeError("llamafactory_missing", f"找不到 LlamaFactory 目录：{LLAMAFACTORY}")
    examples_dir = LLAMAFACTORY / "examples"
    found: list[str] = []
    for path in examples_dir.rglob("*") if examples_dir.exists() else []:
        if path.suffix.lower() not in ALLOWED_CONFIG_SUFFIXES:
            continue
        try:
            rel = str(path.relative_to(LLAMAFACTORY))
        except ValueError:
            continue
        if query.lower() in rel.lower():
            found.append(rel)
    found.sort()
    if not found:
        return f"没有匹配「{query}」的示例配置"
    lines = [f"匹配到 {len(found)} 个配置（最多展示 80 个）："]
    lines.extend(found[:80])
    if len(found) > 80:
        lines.append(f"… 还有 {len(found) - 80} 个，请用 query 缩小范围")
    return clip("\n".join(lines))


def validate_config_text(config: str) -> str:
    path = _resolve_config(config)
    data = _parse_yaml(path)
    keys = list(data.keys())
    interesting = {
        key: data.get(key)
        for key in (
            "model_name_or_path",
            "adapter_name_or_path",
            "stage",
            "do_train",
            "do_eval",
            "finetuning_type",
            "template",
            "dataset",
            "eval_dataset",
            "output_dir",
            "export_dir",
            "export_device",
            "quantization_bit",
            "lora_target",
            "per_device_train_batch_size",
            "learning_rate",
            "num_train_epochs",
            "max_samples",
            "cutoff_len",
            "api_port",
            "api_host",
        )
        if key in data
    }
    return clip(
        f"配置文件：{path}\n"
        f"顶层字段（{len(keys)}）：{', '.join(keys)}\n"
        f"关键字段：\n{json.dumps(redact(interesting), ensure_ascii=False, indent=2)}"
    )


def _launch(action: str, argv: list[str], cwd: Path, env: dict[str, str] | None = None) -> str:
    job_id = spawn_job(action, argv, cwd, env)
    return (
        f"已启动后台任务 {job_id}（{action}）。\n"
        f"日志/状态：{RUNTIME / 'jobs' / (job_id + '.log')}、{RUNTIME / 'jobs' / (job_id + '.json')}\n"
        "请用 job_status(jobId) 查询，不要重复启动同一任务。"
    )


def _config_or_widget(action: str, config: str) -> str:
    _check_python()
    path = _resolve_config(config)
    data = _parse_yaml(path)
    if action == "eval" and not (data.get("do_eval") or data.get("eval_dataset")):
        raise BridgeError(
            "invalid_config",
            "此评测配置缺少 do_eval 或 eval_dataset；请指定包含评测数据/开关的配置（LlamaFactory CLI 没有独立 eval 子命令）。",
        )
    argv = [str(LLAMA_PYTHON), "-m", "llamafactory.cli", action, str(path)]
    return _launch(action, argv, LLAMAFACTORY)


def start_train(config: str) -> str:
    return _config_or_widget("train", config)


def start_export(config: str) -> str:
    return _config_or_widget("export", config)


def start_eval(config: str) -> str:
    return _config_or_widget("eval", config)


def start_chat(config: str) -> str:
    return _config_or_widget("chat", config)


def start_webchat(config: str) -> str:
    return _config_or_widget("webchat", config)


def start_api(port: int | None = None) -> str:
    _check_python()
    selected = int(port) if port not in (None, "") else 8000
    if not 1 <= selected <= 65535:
        raise BridgeError("invalid_parameter", "port 必须在 1..65535")
    env = {"API_HOST": "127.0.0.1", "API_PORT": str(selected)}
    argv = [str(LLAMA_PYTHON), "src/api.py"]
    return _launch("api", argv, LLAMAFACTORY, env)


def start_webui() -> str:
    _check_python()
    argv = [str(LLAMA_PYTHON), "src/webui.py"]
    return _launch("webui", argv, LLAMAFACTORY)


def job_status_text(job_id: str | None = None) -> str:
    if not job_id:
        jobs = sorted((RUNTIME / "jobs").glob("*.json")) if (RUNTIME / "jobs").exists() else []
        jobs = [p for p in jobs if not p.name.endswith(".spec.json")]
        lines = [f"最近任务（{min(len(jobs), 15)}/{len(jobs)}）："]
        for path in jobs[-15:]:
            data = read_json(path, {}) or {}
            lines.append(
                f"{data.get('id')} | {data.get('action')} | {data.get('status')} | pid={data.get('pid')} | "
                f"exit={data.get('exitCode')} | {data.get('startedAt')}"
            )
        if not jobs:
            lines.append("（暂无任务）")
        return clip("\n".join(lines))
    job = read_job(job_id)
    log_path = Path(job.get("logPath") or (RUNTIME / "jobs" / f"{job_id}.log"))
    return clip(
        f"任务 {job.get('id')}（{job.get('action')}）状态：{job.get('status')}\n"
        f"pid={job.get('pid')} exitCode={job.get('exitCode')} startedAt={job.get('startedAt')} finishedAt={job.get('finishedAt')}\n"
        f"cwd={job.get('cwd')}\n"
        f"最后日志：\n{tail_file(log_path, 3000) or '（暂无日志）'}"
    )


def stop_job_text(job_id: str) -> str:
    job = read_job(job_id)
    pid = job.get("pid")
    if job.get("status") not in ("running", "starting") or not pid:
        return f"任务 {job_id} 当前状态为 {job.get('status')}，无需停止"
    if os.name == "nt":
        proc = subprocess.run(
            ["taskkill", "/PID", str(int(pid)), "/T", "/F"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
        )
    else:
        proc = subprocess.run(["kill", "-TERM", str(int(pid))], capture_output=True, text=True)
    return (
        f"已请求停止任务 {job_id}（pid={pid}），返回码 {proc.returncode}。"
        f"任务状态随后由 job_status 更新。{clip((proc.stderr or proc.stdout or '').strip(), 200)}"
    )
