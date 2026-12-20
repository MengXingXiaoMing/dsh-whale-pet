"""Per-pair transition policy shared by the pet engine, renderer and studio UI.

Modes
-----
cut       immediate hard cut (no blend, no wait)
dissolve  cross-dissolve old frame -> new track; durationMs controls the blend
wait      keep the old clip until its neutral hold / loop boundary, then cut
clip      play a chosen bridge clip once, then enter the target track
config    legacy fallback: dissolve when animation.crossfadeMs > 0, else cut

The policy lives in runtime/transitions.json and is hot-reloaded by the pet.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
from typing import Any

VALID_MODES = ("cut", "dissolve", "wait", "clip", "config")

DEFAULT_POLICY: dict[str, Any] = {
    "schemaVersion": 1,
    "default": {
        "mode": "cut",
        "durationMs": 0,
        "delayMs": 0,
        "bridge": "",
    },
    "gesture": {
        "waitForNeutral": True,
        "neutralStartMs": 450,
        "neutralEndMs": 550,
    },
    "rules": [],
}


def _clamp(value: Any, lo: float, hi: float, fallback: float) -> float:
    try:
        num = float(value)
    except (TypeError, ValueError):
        return fallback
    if num != num:  # NaN
        return fallback
    return max(lo, min(hi, num))


def _normalize_effect(raw: Any, base: dict[str, Any] | None = None) -> dict[str, Any]:
    base = base or {}
    raw = raw if isinstance(raw, dict) else {}
    mode = raw.get("mode", base.get("mode", "cut"))
    if mode not in VALID_MODES:
        mode = base.get("mode", "cut")
    if mode not in VALID_MODES:
        mode = "cut"
    duration = _clamp(
        raw.get("durationMs", base.get("durationMs", 0)),
        0,
        1500,
        0 if mode != "dissolve" else 220,
    )
    if mode == "dissolve" and duration <= 0:
        duration = 220
    delay = _clamp(raw.get("delayMs", base.get("delayMs", 0)), 0, 3000, 0)
    bridge = raw.get("bridge", base.get("bridge", ""))
    if not isinstance(bridge, str):
        bridge = ""
    bridge = bridge.strip()[:64]
    if mode == "clip" and not bridge:
        bridge = "transition"
    return {
        "mode": mode,
        "durationMs": int(round(duration)),
        "delayMs": int(round(delay)),
        "bridge": bridge,
    }


def normalize_policy(raw: Any) -> dict[str, Any]:
    """Return a safe, complete policy; unknown fields are dropped."""
    out = copy.deepcopy(DEFAULT_POLICY)
    if not isinstance(raw, dict):
        return out
    out["default"] = _normalize_effect(raw.get("default"), DEFAULT_POLICY["default"])
    gesture = raw.get("gesture")
    if isinstance(gesture, dict):
        out["gesture"]["waitForNeutral"] = bool(
            gesture.get("waitForNeutral", out["gesture"]["waitForNeutral"])
        )
        start = _clamp(gesture.get("neutralStartMs", 450), 0, 2000, 450)
        end = _clamp(gesture.get("neutralEndMs", 550), 0, 2000, 550)
        out["gesture"]["neutralStartMs"] = int(round(start))
        out["gesture"]["neutralEndMs"] = int(round(end))
    rules: list[dict[str, Any]] = []
    seen: set[tuple[str, str]] = set()
    for item in raw.get("rules", []) if isinstance(raw.get("rules"), list) else []:
        if not isinstance(item, dict):
            continue
        frm = item.get("from", "*")
        to = item.get("to", "*")
        if not isinstance(frm, str) or not isinstance(to, str):
            continue
        frm = frm.strip()[:64] or "*"
        to = to.strip()[:64] or "*"
        if (frm, to) in seen:
            continue
        seen.add((frm, to))
        effect = _normalize_effect(item, out["default"])
        rules.append(
            {
                "id": str(item.get("id") or f"{frm}__{to}")[:120],
                "from": frm,
                "to": to,
                "enabled": bool(item.get("enabled", True)),
                **effect,
            }
        )
    out["rules"] = rules
    return out


def load_policy(path: str | os.PathLike[str] | None) -> dict[str, Any]:
    if not path:
        return normalize_policy(DEFAULT_POLICY)
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        raw = DEFAULT_POLICY
    return normalize_policy(raw)


def save_policy(path: str | os.PathLike[str], policy: Any) -> dict[str, Any]:
    normalized = normalize_policy(policy)
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(target.suffix + ".tmp")
    tmp.write_text(json.dumps(normalized, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, target)
    return normalized


def find_rule(policy: dict[str, Any], frm: str, to: str) -> dict[str, Any] | None:
    """Most specific enabled rule: exact pair > from-* / *-to > *-* > none."""
    best: dict[str, Any] | None = None
    best_score = -1
    for rule in policy.get("rules", []):
        if not rule.get("enabled", True):
            continue
        rf, rt = rule.get("from", "*"), rule.get("to", "*")
        if rf not in (frm, "*") or rt not in (to, "*"):
            continue
        score = (2 if rf == frm else 0) + (1 if rt == to else 0)
        # Later definitions win ties so the newest rule in the list can override.
        if score >= best_score:
            best, best_score = rule, score
    return best


def effective_effect(
    policy: dict[str, Any],
    frm: str,
    to: str,
    anim_cfg: dict[str, Any] | None = None,
) -> dict[str, Any]:
    rule = find_rule(policy, frm, to)
    base = rule if rule is not None else policy.get("default", DEFAULT_POLICY["default"])
    effect = _normalize_effect(base, policy.get("default", DEFAULT_POLICY["default"]))
    if effect["mode"] == "config":
        anim_cfg = anim_cfg or {}
        legacy_ms = _clamp(anim_cfg.get("crossfadeMs", 0), 0, 1500, 0)
        if legacy_ms > 0:
            effect["mode"] = "dissolve"
            effect["durationMs"] = int(round(legacy_ms))
        else:
            effect["mode"] = "cut"
            effect["durationMs"] = 0
    effect["matchedRule"] = rule is not None
    return effect
