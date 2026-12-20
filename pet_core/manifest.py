"""Manifest access and frame path resolution (official frames over bootstrap)."""
from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
DEFAULT_MANIFEST = ROOT / "assets" / "manifest.json"


@dataclass
class Track:
    id: str
    category: str
    category_name: str = ""
    frames: int = 1
    fps: int = 8
    loop: bool = False
    priority: int = 0
    interruptible: bool = True
    overlay: bool = False
    trigger: str = ""
    route: str = "image_sequence"
    status: str = "pending"
    source: str | None = None
    description: str = ""
    frame_paths: list[str] = field(default_factory=list)
    frame_source: str = "bootstrap"
    phases: dict[str, Any] | None = None
    video: dict[str, Any] = field(default_factory=dict)

    @property
    def duration(self) -> float:
        return self.frames / float(self.fps or 8)

    @property
    def is_one_shot(self) -> bool:
        return not self.loop

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "category": self.category,
            "frames": self.frames,
            "fps": self.fps,
            "loop": self.loop,
            "priority": self.priority,
            "interruptible": self.interruptible,
            "overlay": self.overlay,
            "status": self.status,
            "frameSource": self.frame_source,
        }


class Manifest:
    def __init__(self, manifest: dict[str, Any], root: Path | None = None):
        self.root = Path(root) if root else ROOT
        self.data = manifest
        self.spec: dict[str, Any] = manifest.get("spec", {})
        self.character: dict[str, Any] = manifest.get("character", {})
        self.tracks: dict[str, Track] = {}
        for raw in manifest.get("tracks", []):
            track = Track(
                id=raw["id"],
                category=raw["category"],
                category_name=raw.get("categoryName", ""),
                frames=int(raw.get("frames", 1)),
                fps=int(raw.get("fps", 8)),
                loop=bool(raw.get("loop", False)),
                priority=int(raw.get("priority", 0)),
                interruptible=bool(raw.get("interruptible", True)),
                overlay=bool(raw.get("overlay", False)),
                trigger=raw.get("trigger", ""),
                route=raw.get("route", "image_sequence"),
                status=raw.get("status", "pending"),
                source=raw.get("source"),
                description=raw.get("description", ""),
                frame_paths=self._resolve_frames(raw),
                frame_source=self._resolve_source(raw),
                phases=raw.get("phases") if isinstance(raw.get("phases"), dict) else None,
                video=raw.get("video") if isinstance(raw.get("video"), dict) else {},
            )
            self.tracks[track.id] = track

    @classmethod
    def load(cls, path: str | Path | None = None, root: Path | None = None) -> "Manifest":
        manifest_path = Path(path) if path else DEFAULT_MANIFEST
        data = json.loads(manifest_path.read_text(encoding="utf-8"))
        return cls(data, root=root or manifest_path.parent.parent)

    def _official_dir(self, raw: dict[str, Any]) -> Path:
        return self.root / "assets" / raw["category"] / raw["id"]

    def _bootstrap_dir(self, raw: dict[str, Any]) -> Path:
        return self.root / "assets" / "_bootstrap" / raw["category"] / raw["id"]

    def _resolve_frames(self, raw: dict[str, Any]) -> list[str]:
        frames = int(raw.get("frames", 1))
        official = self._official_dir(raw)
        bootstrap = self._bootstrap_dir(raw)
        official_files = [official / f"{raw['id']}_{i:02d}.png" for i in range(frames)]
        bootstrap_files = [bootstrap / f"{raw['id']}_{i:02d}.png" for i in range(frames)]
        # Official frames win only when the whole track is marked done and all
        # files exist; a partially replaced track keeps using bootstrap so the
        # animation never mixes two styles mid-cycle.
        if raw.get("status") == "done" and all(p.exists() for p in official_files):
            return [str(p) for p in official_files]
        if all(p.exists() for p in bootstrap_files):
            return [str(p) for p in bootstrap_files]
        existing = [str(p) for p in official_files if p.exists()] or [str(p) for p in bootstrap_files if p.exists()]
        return existing

    def _resolve_source(self, raw: dict[str, Any]) -> str:
        official = self._official_dir(raw)
        frames = int(raw.get("frames", 1))
        files = [official / f"{raw['id']}_{i:02d}.png" for i in range(frames)]
        if raw.get("status") == "done" and all(p.exists() for p in files):
            return "official"
        return "bootstrap"

    def get(self, track_id: str) -> Track:
        return self.tracks[track_id]

    def has(self, track_id: str) -> bool:
        return track_id in self.tracks

    def by_trigger(self, trigger: str) -> list[Track]:
        return [t for t in self.tracks.values() if t.trigger == trigger]

    def by_category(self, category: str) -> list[Track]:
        return [t for t in self.tracks.values() if t.category == category]
