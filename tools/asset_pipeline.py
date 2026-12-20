#!/usr/bin/env python
"""鲸鲸素材产线：manifest 状态、计划、提示词、单帧导入、质检、atlas。

设计成可断点续传、可离线试跑的产线：
  * 官方帧位于 assets/<category>/<track>/<track>_<index:02d>.png
  * 未完成的轨道继续使用 assets/_bootstrap/ 中已生成的占位帧
  * 每帧导入后可 verify（技术检查）→ qc（含风格一致性）→ done
  * 第一条通过质检的轨道会成为风格锚点 assets/reference.png
真实即梦网页生成不在这里执行（由 Agent 按浏览器规则操作）；本工具负责
素材目标清单、提示词、导入、质检和打包，所有步骤都可单测和断点续跑。
"""
from __future__ import annotations

import argparse
import base64
import io
import json
import math
import os
import shutil
import sys
import time
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

try:
    from PIL import Image
except Exception as exc:  # pragma: no cover
    Image = None  # type: ignore
    _PIL_ERROR = exc
else:
    _PIL_ERROR = None

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MANIFEST = ROOT / "assets" / "manifest.json"
TARGET_SIZE = (256, 256)
STYLE_THRESHOLD = 95.0
ATLAS_COLS = 8
MAX_ATTEMPTS = 3


def _now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def _require_pil() -> None:
    if Image is None:
        raise RuntimeError(f"Pillow 不可用：{_PIL_ERROR}")


def manifest_path(root: Path) -> Path:
    return root / "assets" / "manifest.json"


def load_manifest(root: Path = ROOT) -> dict[str, Any]:
    path = manifest_path(root)
    if not path.exists():
        raise FileNotFoundError(f"找不到 manifest：{path}")
    return json.loads(path.read_text(encoding="utf-8-sig"))


def save_manifest(manifest: dict[str, Any], root: Path = ROOT) -> None:
    manifest["updatedAt"] = _now_iso()
    path = manifest_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + f".tmp.{os.getpid()}")
    tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def _tracks(manifest: dict[str, Any]) -> list[dict[str, Any]]:
    return list(manifest.get("tracks") or [])


def _get_track(manifest: dict[str, Any], track_id: str) -> dict[str, Any]:
    for track in _tracks(manifest):
        if track.get("id") == track_id:
            return track
    raise KeyError(f"未知轨道：{track_id}")


def _frame_rel(track: dict[str, Any], index: int, official: bool = True) -> str:
    key = "framePattern" if official else "bootstrapPattern"
    pattern = track.get(key)
    if not pattern:
        sub = "A_core" if official else "_bootstrap/A_core"
        pattern = f"assets/{sub}/{{id}}/{{id}}_{{index:02d}}.png" if False else None
    if pattern:
        return pattern.format(
            category=track["category"],
            id=track["id"],
            index=index,
            frame=index,
        )
    prefix = "assets" if official else "assets/_bootstrap"
    return f"{prefix}/{track['category']}/{track['id']}/{track['id']}_{index:02d}.png"


def frame_path(track: dict[str, Any], index: int, root: Path = ROOT, official: bool = True) -> Path:
    return root / _frame_rel(track, index, official=official)


def track_frames(track: dict[str, Any], root: Path = ROOT, official: bool = False) -> list[Path]:
    if official:
        return [frame_path(track, i, root, True) for i in range(int(track["frames"]))]
    frames = [frame_path(track, i, root, True) for i in range(int(track["frames"]))]
    if all(p.exists() for p in frames):
        return frames
    boot = [frame_path(track, i, root, False) for i in range(int(track["frames"]))]
    if all(p.exists() for p in boot):
        return boot
    # 部分帧缺失时，逐帧回退，便于调试
    return [frames[i] if frames[i].exists() else boot[i] for i in range(len(frames))]


def active_frame_source(track: dict[str, Any], root: Path = ROOT) -> str:
    if track.get("status") == "done":
        return "official"
    official = [frame_path(track, i, root, True) for i in range(int(track["frames"]))]
    if all(p.exists() for p in official):
        return "official"
    return "bootstrap"


def status_counts(manifest: dict[str, Any]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for track in _tracks(manifest):
        status = str(track.get("status") or "pending")
        counts[status] = counts.get(status, 0) + 1
    return counts


def _order_key(manifest: dict[str, Any]):
    order = (manifest.get("pipeline") or {}).get("priorityOrder") or []
    ranks = {name: i for i, name in enumerate(order)}

    def key(track: dict[str, Any]):
        return (
            ranks.get(track.get("category"), 99),
            int(track.get("frames") or 0),
            track.get("id") or "",
        )

    return key


def plan(manifest: dict[str, Any], limit: int = 0) -> list[dict[str, Any]]:
    """Return tracks that still need official art, ordered by pipeline priority."""
    items: list[dict[str, Any]] = []
    for track in sorted(_tracks(manifest), key=_order_key(manifest)):
        status = str(track.get("status") or "pending")
        attempts = int(track.get("failedAttempts") or 0)
        if status == "done":
            continue
        if status == "failed" and attempts >= MAX_ATTEMPTS:
            continue
        if status == "generating":
            reason = "active batch"
        elif status == "importing":
            reason = f"部分帧已导入 ({attempts + 0} 次尝试)"
        elif status == "failed":
            reason = f"retry {attempts}/{MAX_ATTEMPTS - 1}"
        elif status in ("placeholder", "pending"):
            reason = "missing" if status == "pending" else "placeholder"
        else:
            reason = status
        items.append(
            {
                "id": track.get("id"),
                "category": track.get("category"),
                "frames": track.get("frames"),
                "route": track.get("route"),
                "status": status,
                "failedAttempts": attempts,
                "reason": reason,
            }
        )
    return items[:limit] if limit else items


def track_prompt(track: dict[str, Any]) -> str:
    return str(track.get("prompt") or "").strip()


def track_video_prompt(track: dict[str, Any]) -> str:
    return str(track.get("videoPrompt") or "").strip()


def prompts_for(manifest: dict[str, Any], track_ids: list[str] | None = None) -> list[dict[str, Any]]:
    wanted = set(track_ids or [])
    out: list[dict[str, Any]] = []
    for track in sorted(_tracks(manifest), key=_order_key(manifest)):
        if wanted and track.get("id") not in wanted:
            continue
        if not wanted and track.get("status") == "done":
            continue
        out.append(
            {
                "id": track.get("id"),
                "category": track.get("category"),
                "frames": track.get("frames"),
                "fps": track.get("fps"),
                "route": track.get("route"),
                "status": track.get("status"),
                "prompt": track_prompt(track),
                "videoPrompt": track_video_prompt(track),
                "seed": track.get("seed"),
                "reference": track.get("reference"),
            }
        )
    return out


def _load_source_image(source: str, root: Path) -> "Image.Image":
    _require_pil()
    text = (source or "").strip()
    if not text:
        raise ValueError("缺少 source（文件路径、http(s) 链接或 data URL）")
    raw: bytes
    if text.startswith("data:"):
        try:
            header, payload = text.split(",", 1)
            if ";base64" in header:
                raw = base64.b64decode(payload)
            else:
                raw = urllib.request.unquote_to_bytes(payload)
        except Exception as exc:
            raise ValueError(f"data URL 解析失败：{exc}") from exc
    elif text.startswith("http://") or text.startswith("https://"):
        req = urllib.request.Request(text, headers={"User-Agent": "whale-pet-asset-pipeline/1.0"})
        with urllib.request.urlopen(req, timeout=60) as resp:
            raw = resp.read(40 * 1024 * 1024)
    else:
        path = Path(text)
        if not path.is_absolute():
            path = root / path
        if not path.exists():
            raise FileNotFoundError(f"找不到源图片：{source}")
        raw = path.read_bytes()
    try:
        img = Image.open(io.BytesIO(raw))
        img.load()
    except Exception as exc:
        raise ValueError(f"无法解码图片：{exc}") from exc
    return img


def _key_out_green(img: "Image.Image") -> "Image.Image":
    """Remove a chroma-key green/blue background into alpha when JPEG-like."""
    rgba = img.convert("RGBA")
    pixels = rgba.load()
    w, h = rgba.size
    for y in range(h):
        for x in range(w):
            r, g, b, a = pixels[x, y]
            if a == 0:
                continue
            # 纯绿幕 #00FF00 / 纯蓝幕 #0000FF 的近似色
            if g > 140 and g > r * 1.5 and g > b * 1.5:
                pixels[x, y] = (r, g, b, 0)
            elif b > 140 and b > r * 1.5 and b > g * 1.5 and g < 120:
                pixels[x, y] = (r, g, b, 0)
    return rgba


def _normalize_rgba(img: "Image.Image", remove_key: bool = False) -> "Image.Image":
    _require_pil()
    if remove_key:
        img = _key_out_green(img)
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
    else:
        rgba = img.convert("RGBA")
    # 保持比例，居中放到 256×256 透明画布（若本来就接近 256 就直接缩放）
    rgba.thumbnail(TARGET_SIZE, Image.Resampling.LANCZOS)
    canvas = Image.new("RGBA", TARGET_SIZE, (0, 0, 0, 0))
    x = (TARGET_SIZE[0] - rgba.width) // 2
    y = (TARGET_SIZE[1] - rgba.height) // 2
    canvas.alpha_composite(rgba, (x, y))
    return canvas


def import_frame(
    manifest: dict[str, Any],
    track_id: str,
    frame_index: int,
    source: str,
    *,
    root: Path = ROOT,
    remove_key: bool = False,
) -> dict[str, Any]:
    track = _get_track(manifest, track_id)
    frames = int(track["frames"])
    if frame_index < 0 or frame_index >= frames:
        raise ValueError(f"frameIndex 超出范围 0..{frames - 1}")
    img = _load_source_image(source, root)
    normalized = _normalize_rgba(img, remove_key=remove_key)
    dest = frame_path(track, frame_index, root, official=True)
    dest.parent.mkdir(parents=True, exist_ok=True)
    normalized.save(dest, format="PNG")
    track["status"] = "importing"
    track["source"] = "official"
    track["updatedAt"] = _now_iso()
    save_manifest(manifest, root)
    return {
        "trackId": track_id,
        "frameIndex": frame_index,
        "saved": str(dest.relative_to(root)),
        "size": list(normalized.size),
        "status": track["status"],
    }


def _opaque_pixels(img: "Image.Image", limit: int = 400) -> list[tuple[int, int, int]]:
    rgba = img.convert("RGBA")
    w, h = rgba.size
    pixels = rgba.load()
    out: list[tuple[int, int, int]] = []
    step_x = max(1, w // 24)
    step_y = max(1, h // 24)
    for y in range(0, h, step_y):
        for x in range(0, w, step_x):
            r, g, b, a = pixels[x, y]
            if a >= 128:
                out.append((r, g, b))
            if len(out) >= limit:
                return out
    return out


def _style_image(manifest: dict[str, Any], root: Path) -> "Image.Image | None":
    ref_rel = ((manifest.get("reference") or {}).get("path")) or "assets/reference.png"
    candidates = [
        root / ref_rel,
        root / ((manifest.get("reference") or {}).get("bootstrapPath") or "assets/_bootstrap/reference.png"),
    ]
    for path in candidates:
        if path.exists():
            try:
                return Image.open(path).convert("RGBA")
            except Exception:
                continue
    return None


def style_distance(img: "Image.Image", ref: "Image.Image") -> float:
    a = _opaque_pixels(img, 200)
    b = _opaque_pixels(ref, 200)
    if not a or not b:
        return 999.0
    total = 0.0
    for r, g, b_ in a:
        total += min(
            math.sqrt((r - rr) ** 2 + (g - gg) ** 2 + (b_ - bb) ** 2)
            for rr, gg, bb in b
        )
    return total / len(a)


def verify_track(manifest: dict[str, Any], track_id: str, *, root: Path = ROOT) -> dict[str, Any]:
    _require_pil()
    track = _get_track(manifest, track_id)
    frames = int(track["frames"])
    problems: list[str] = []
    ref = _style_image(manifest, root)
    if ref is None:
        problems.append("缺少风格参考图 reference.png")
    max_dist = 0.0
    for index in range(frames):
        path = frame_path(track, index, root, official=True)
        if not path.exists():
            problems.append(f"缺少帧 {index:02d}: {path.relative_to(root)}")
            continue
        try:
            with Image.open(path) as img:
                img.load()
                if img.size != TARGET_SIZE:
                    problems.append(f"帧 {index:02d} 尺寸 {img.size} != {TARGET_SIZE}")
                if img.mode != "RGBA":
                    problems.append(f"帧 {index:02d} 模式 {img.mode} != RGBA")
                if img.format != "PNG":
                    problems.append(f"帧 {index:02d} 格式 {img.format} != PNG")
                alpha = img.getchannel("A")
                if alpha.getbbox() is None:
                    problems.append(f"帧 {index:02d} 完全透明")
                if ref is not None:
                    dist = style_distance(img, ref)
                    max_dist = max(max_dist, dist)
                    if dist > STYLE_THRESHOLD:
                        problems.append(f"帧 {index:02d} 与参考图风格距离 {dist:.1f} > {STYLE_THRESHOLD}")
        except Exception as exc:  # noqa: BLE001
            problems.append(f"帧 {index:02d} 无法读取：{exc}")
    return {
        "trackId": track_id,
        "ok": not problems,
        "frames": frames,
        "maxStyleDistance": round(max_dist, 2),
        "problems": problems,
    }


def qc_track(manifest: dict[str, Any], track_id: str, *, root: Path = ROOT) -> dict[str, Any]:
    _require_pil()
    track = _get_track(manifest, track_id)
    result = verify_track(manifest, track_id, root=root)
    if result["ok"]:
        track["status"] = "done"
        track["source"] = "official"
        track["failedAttempts"] = 0
        track["qcAt"] = _now_iso()
        track["updatedAt"] = _now_iso()
        ref_meta = manifest.setdefault("reference", {})
        ref_path = root / (ref_meta.get("path") or "assets/reference.png")
        if not ref_meta.get("locked") and not ref_path.exists():
            first = frame_path(track, 0, root, official=True)
            if first.exists():
                ref_path.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(first, ref_path)
                ref_meta["locked"] = True
                ref_meta["lockedTrack"] = track_id
                ref_meta["lockedAt"] = _now_iso()
                result["lockedReference"] = str(ref_path.relative_to(root))
        save_manifest(manifest, root)
        result["status"] = "done"
    else:
        attempts = int(track.get("failedAttempts") or 0) + 1
        track["failedAttempts"] = attempts
        track["status"] = "failed"
        track["lastErrors"] = result["problems"][:20]
        track["updatedAt"] = _now_iso()
        save_manifest(manifest, root)
        result["status"] = "failed"
        result["attempt"] = attempts
    return result


def reset_track(manifest: dict[str, Any], track_id: str, *, root: Path = ROOT) -> dict[str, Any]:
    track = _get_track(manifest, track_id)
    track["failedAttempts"] = 0
    has_boot = all(frame_path(track, i, root, official=False).exists() for i in range(int(track["frames"])))
    has_official = all(frame_path(track, i, root, official=True).exists() for i in range(int(track["frames"])))
    track["status"] = "placeholder" if has_boot and not has_official else ("importing" if has_official else "pending")
    track["source"] = "official" if has_official else ("bootstrap" if has_boot else "none")
    track.pop("lastErrors", None)
    track["updatedAt"] = _now_iso()
    save_manifest(manifest, root)
    return {"trackId": track_id, "status": track["status"]}


def begin_batch(
    manifest: dict[str, Any],
    track_ids: list[str],
    *,
    root: Path = ROOT,
    force: bool = False,
    now: float | None = None,
) -> dict[str, Any]:
    now = time.time() if now is None else now
    tracks = manifest.setdefault("tracks", [])
    known = {t.get("id") for t in tracks}
    ids = list(dict.fromkeys(track_ids))
    if not ids:
        raise ValueError("trackIds 不能为空")
    unknown = [i for i in ids if i not in known]
    if unknown:
        raise ValueError(f"未知轨道：{', '.join(unknown)}")
    if len(ids) > 8:
        raise ValueError("每批最多 8 个轨道（推荐 5–8，防止即梦风控）")
    active = manifest.get("activeBatch") or {}
    if not force:
        if active.get("trackIds"):
            running = [t.get("id") for t in tracks if t.get("status") == "generating"]
            pending_ids = [i for i in active.get("trackIds", []) if i not in {
                tt.get("id") for tt in tracks if tt.get("status") == "done"
            }]
            if pending_ids:
                raise ValueError(
                    f"上一批尚未完成：{', '.join(pending_ids)}；完成后先 qc_track，或 force=true 重开批次"
                )
        gap = int((manifest.get("pipeline") or {}).get("batchGapSeconds") or 30)
        last_at = float(active.get("createdAtEpoch") or 0)
        if last_at and now - last_at < gap:
            raise ValueError(f"批间冷却中：还需要等待 {gap - int(now - last_at)} 秒")
    for track in tracks:
        if track.get("id") in ids:
            track["status"] = "generating"
            track["updatedAt"] = _now_iso()
    manifest["activeBatch"] = {
        "id": time.strftime("batch_%Y%m%d_%H%M%S", time.localtime(now)),
        "trackIds": ids,
        "createdAt": _now_iso(),
        "createdAtEpoch": now,
        "gapSeconds": int((manifest.get("pipeline") or {}).get("batchGapSeconds") or 30),
    }
    save_manifest(manifest, root)
    selected = [t for t in tracks if t.get("id") in ids]
    return {
        "batchId": manifest["activeBatch"]["id"],
        "trackIds": ids,
        "gapSeconds": manifest["activeBatch"]["gapSeconds"],
        "prompts": [
            {
                "id": t.get("id"),
                "route": t.get("route"),
                "frames": t.get("frames"),
                "prompt": track_prompt(t),
                "videoPrompt": track_video_prompt(t),
                "seed": t.get("seed"),
            }
            for t in selected
        ],
    }


def build_atlas(manifest: dict[str, Any], *, root: Path = ROOT, include_bootstrap: bool = False) -> dict[str, Any]:
    _require_pil()
    tracks = _tracks(manifest)
    cols = ATLAS_COLS
    cell_w, cell_h = 256, 256
    rows = max(1, math.ceil(len(tracks) / cols))
    atlas = Image.new("RGBA", (cols * cell_w, rows * cell_h), (0, 0, 0, 0))
    cells: list[dict[str, Any]] = []
    for index, track in enumerate(tracks):
        row, col = divmod(index, cols)
        x, y = col * cell_w, row * cell_h
        frames = list(range(int(track["frames"])))
        use_official = all(frame_path(track, i, root, True).exists() for i in frames)
        use_bootstrap = all(frame_path(track, i, root, False).exists() for i in frames)
        source = "official" if use_official else ("bootstrap" if use_bootstrap else "missing")
        frame_paths = []
        for i in frames:
            if source == "official":
                frame_paths.append(frame_path(track, i, root, True))
            elif source == "bootstrap":
                frame_paths.append(frame_path(track, i, root, False))
        cells.append(
            {
                "track": track.get("id"),
                "category": track.get("category"),
                "frame": 0,
                "x": x,
                "y": y,
                "w": cell_w,
                "h": cell_h,
                "source": source,
            }
        )
        if frame_paths:
            try:
                with Image.open(frame_paths[0]) as img:
                    atlas.alpha_composite(img.convert("RGBA"), (x, y))
            except Exception:
                pass
    out_dir = root / "atlas"
    out_dir.mkdir(parents=True, exist_ok=True)
    png_path = out_dir / "whale_atlas.png"
    json_path = out_dir / "whale_atlas.json"
    atlas.save(png_path, format="PNG")
    meta = {
        "meta": {
            "character": (manifest.get("character") or {}).get("name", "鲸鲸"),
            "source": "mixed" if any(c["source"] == "official" for c in cells) else "bootstrap",
            "cols": cols,
            "rows": rows,
            "cells": len(cells),
            "cellSize": [cell_w, cell_h],
            "imageSize": [cols * cell_w, rows * cell_h],
            "generatedAt": _now_iso(),
        },
        "tracks": cells,
    }
    json_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return {
        "png": str(png_path.relative_to(root)),
        "json": str(json_path.relative_to(root)),
        "cols": cols,
        "rows": rows,
        "cells": len(cells),
        "source": meta["meta"]["source"],
    }


def _print(obj: Any) -> None:
    if isinstance(obj, str):
        print(obj)
    else:
        print(json.dumps(obj, ensure_ascii=False, indent=2))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="鲸鲸素材管线（离线产线工具）")
    parser.add_argument("--root", default=str(ROOT), help="工程根目录（默认 whale-pet）")
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("status", help="显示 manifest 状态与缺失统计")

    p_plan = sub.add_parser("plan", help="按优先级列出待补轨道")
    p_plan.add_argument("--limit", type=int, default=0)

    p_prompts = sub.add_parser("prompts", help="输出轨道提示词")
    p_prompts.add_argument("--ids", nargs="*")
    p_prompts.add_argument("--all", action="store_true")

    p_import = sub.add_parser("import-frame", help="导入一帧并规范为 256×256 RGBA")
    p_import.add_argument("--track", required=True)
    p_import.add_argument("--index", type=int, required=True)
    p_import.add_argument("--source", required=True)
    p_import.add_argument("--remove-key", action="store_true")

    p_verify = sub.add_parser("verify", help="技术+风格检查单轨（只读）")
    p_verify.add_argument("--track", required=True)

    p_qc = sub.add_parser("qc", help="质检并标记 done/failed")
    p_qc.add_argument("--track", required=True)

    p_reset = sub.add_parser("reset", help="重置单轨失败计数与状态")
    p_reset.add_argument("--track", required=True)

    p_batch = sub.add_parser("begin-batch", help="标记一批轨道为 generating")
    p_batch.add_argument("--ids", nargs="+", required=True)
    p_batch.add_argument("--force", action="store_true")

    p_atlas = sub.add_parser("atlas", help="打包 whale_atlas.png + whale_atlas.json")
    p_atlas.add_argument("--include-bootstrap", action="store_true")

    sub.add_parser("demo", help="在临时沙盒中跑通单轨道 idle_breathe 闭环")

    args = parser.parse_args(argv)
    root = Path(args.root).resolve()
    try:
        if args.cmd == "demo":
            return _demo(root)
        manifest = load_manifest(root)
        if args.cmd == "status":
            _print(
                {
                    "root": str(root),
                    "tracks": len(_tracks(manifest)),
                    "frames": sum(int(t.get("frames") or 0) for t in _tracks(manifest)),
                    "status": status_counts(manifest),
                    "referenceLocked": bool((manifest.get("reference") or {}).get("locked")),
                    "activeBatch": manifest.get("activeBatch"),
                }
            )
        elif args.cmd == "plan":
            _print(plan(manifest, args.limit))
        elif args.cmd == "prompts":
            ids = None if args.all else args.ids
            _print(prompts_for(manifest, ids))
        elif args.cmd == "import-frame":
            _print(import_frame(manifest, args.track, args.index, args.source, root=root, remove_key=args.remove_key))
        elif args.cmd == "verify":
            _print(verify_track(manifest, args.track, root=root))
        elif args.cmd == "qc":
            _print(qc_track(manifest, args.track, root=root))
        elif args.cmd == "reset":
            _print(reset_track(manifest, args.track, root=root))
        elif args.cmd == "begin-batch":
            _print(begin_batch(manifest, args.ids, root=root, force=args.force))
        elif args.cmd == "atlas":
            _print(build_atlas(manifest, root=root, include_bootstrap=args.include_bootstrap))
        return 0
    except Exception as exc:  # noqa: BLE001
        _print({"ok": False, "error": str(exc)})
        return 1


def _demo(root: Path) -> int:
    """Closed-loop demo in a throwaway copy of the real manifest/assets."""
    import tempfile

    _require_pil()
    if not manifest_path(root).exists():
        _print({"ok": False, "error": f"找不到 manifest：{manifest_path(root)}"})
        return 1
    with tempfile.TemporaryDirectory(prefix="whale_pipeline_demo_") as tmp:
        sandbox = Path(tmp)
        shutil.copytree(root / "assets" / "_bootstrap", sandbox / "assets" / "_bootstrap")
        shutil.copyfile(manifest_path(root), manifest_path(sandbox))
        manifest = load_manifest(sandbox)
        track = _get_track(manifest, "idle_breathe")
        # 只让 idle_breathe 走官方链路，其他保持 placeholder
        for t in _tracks(manifest):
            if t.get("category") == "B_session":
                break
        # 导入官方首帧（源用 bootstrap 首帧模拟下载到的图片）
        src = frame_path(track, 0, sandbox, official=False)
        first = import_frame(manifest, "idle_breathe", 0, str(src), root=sandbox)
        for index in range(1, int(track["frames"])):
            import_frame(
                manifest,
                "idle_breathe",
                index,
                str(frame_path(track, index, sandbox, official=False)),
                root=sandbox,
            )
        qc = qc_track(manifest, "idle_breathe", root=sandbox)
        result = {
            "ok": bool(qc.get("ok")),
            "sandbox": str(sandbox),
            "firstFrame": first,
            "qc": qc,
            "files": sorted(str(p.relative_to(sandbox)) for p in (sandbox / "assets").rglob("idle_breathe_*.png"))[:3],
            "referenceCreated": (sandbox / "assets" / "reference.png").exists(),
            "atlas": build_atlas(manifest, root=sandbox) if qc.get("ok") else None,
        }
        _print(result)
        return 0 if qc.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
