"""Asset pipeline domain adapter (delegates to tools/asset_pipeline.py)."""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from common import ROOT, BridgeError, clip

import sys

TOOLS_DIR = ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

import asset_pipeline as pipeline  # noqa: E402

GROUND_RULES = (
    "真实即梦网页生成必须遵守：一次只跑一个生成任务、不开多标签并行；"
    "下载路径必须在 whale-pet/assets/ 内；登录/授权/付费弹窗立刻停下报告用户；"
    "批量前必须再次确认积分预算与批次范围。"
)


def _load() -> dict[str, Any]:
    try:
        return pipeline.load_manifest(ROOT)
    except Exception as exc:  # noqa: BLE001
        raise BridgeError("manifest_missing", f"无法读取素材 manifest：{exc}") from exc


def dispatch(action: str, payload: dict[str, Any]) -> str:
    try:
        if action == "status":
            manifest = _load()
            tracks = manifest.get("tracks") or []
            info = {
                "tracks": len(tracks),
                "frames": sum(int(t.get("frames") or 0) for t in tracks),
                "status": pipeline.status_counts(manifest),
                "referenceLocked": bool((manifest.get("reference") or {}).get("locked")),
                "activeBatch": manifest.get("activeBatch"),
                "root": str(ROOT),
            }
            return clip(json.dumps(info, ensure_ascii=False, indent=2))
        if action == "plan":
            limit = int(payload.get("limit") or 0)
            items = pipeline.plan(_load(), limit)
            return clip(json.dumps(items, ensure_ascii=False, indent=2))
        if action == "prompts":
            ids = payload.get("trackIds") or []
            items = pipeline.prompts_for(_load(), ids)
            return clip(json.dumps(items, ensure_ascii=False, indent=2))
        if action == "begin_batch":
            ids = payload.get("trackIds") or []
            force = bool(payload.get("force", False))
            manifest = _load()
            result = pipeline.begin_batch(manifest, ids, root=ROOT, force=force)
            text = json.dumps(result, ensure_ascii=False, indent=2)
            return clip(text + "\n\n" + GROUND_RULES, 14000)
        if action == "import_frame":
            manifest = _load()
            track_id = str(payload.get("trackId") or "")
            frame_index = int(payload.get("frameIndex", -1))
            source = str(payload.get("source") or "")
            remove_key = bool(payload.get("removeKey", False))
            result = pipeline.import_frame(manifest, track_id, frame_index, source, root=ROOT, remove_key=remove_key)
            return clip(
                json.dumps(result, ensure_ascii=False, indent=2)
                + "\n下一步：对整条轨道运行 verify_track，再 qc_track。"
            )
        if action == "verify_track":
            manifest = _load()
            track_id = str(payload.get("trackId") or "")
            result = pipeline.verify_track(manifest, track_id, root=ROOT)
            return clip(json.dumps(result, ensure_ascii=False, indent=2))
        if action == "qc_track":
            manifest = _load()
            track_id = str(payload.get("trackId") or "")
            result = pipeline.qc_track(manifest, track_id, root=ROOT)
            return clip(json.dumps(result, ensure_ascii=False, indent=2))
        if action == "reset_track":
            manifest = _load()
            track_id = str(payload.get("trackId") or "")
            result = pipeline.reset_track(manifest, track_id, root=ROOT)
            return clip(json.dumps(result, ensure_ascii=False, indent=2))
        if action == "atlas":
            manifest = _load()
            result = pipeline.build_atlas(manifest, root=ROOT)
            return clip(json.dumps(result, ensure_ascii=False, indent=2))
        raise BridgeError("unknown_action", f"素材管线不支持动作：{action}")
    except BridgeError:
        raise
    except KeyError as exc:
        raise BridgeError("unknown_track", str(exc)) from exc
    except Exception as exc:  # noqa: BLE001
        raise BridgeError("asset_pipeline_error", str(exc)) from exc
