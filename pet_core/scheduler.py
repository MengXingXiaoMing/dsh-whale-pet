"""Autonomous-behaviour scheduler.

Chooses weighted D-category behaviours, sleep transitions, ignore_long and
mouse peek.  The engine owns the priority queue and only asks the scheduler
when the pet is free to choose a new idle base track.
"""
from __future__ import annotations

import random
import time
from dataclasses import dataclass
from typing import Any

from .manifest import Manifest

ENV_PRIORITY = ("rain", "cold", "hot", "night")


@dataclass
class SchedulerDecision:
    kind: str  # environment | sleep | ignore_long | peek | autonomous | idle
    track_id: str | None
    reason: str = ""


class BehaviourScheduler:
    def __init__(self, manifest: Manifest, config: dict[str, Any], rng: random.Random | None = None):
        self.manifest = manifest
        self.cfg = config
        self.anim = config.get("animation", {})
        self.rng = rng or random.Random()
        self.next_autonomous_at: float | None = None
        self.last_autonomous_id: str | None = None
        self.last_ignore_at: float = -1e9
        self.last_peek_at: float = -1e9
        self.next_blink_at: float | None = None
        self.idle_started_at: float | None = None

    # ---------------- idle clock ----------------
    def reset_idle_clock(self, now: float) -> None:
        self.idle_started_at = now
        self.next_autonomous_at = now + self._interval()
        self.next_blink_at = now + self._blink_interval()
        self.last_ignore_at = now

    def _interval(self) -> float:
        lo = float(self.anim.get("autonomousIntervalMinSec", 8))
        hi = float(self.anim.get("autonomousIntervalMaxSec", 30))
        if hi < lo:
            hi = lo
        return self.rng.uniform(lo, hi)

    def _blink_interval(self) -> float:
        lo = float(self.anim.get("blinkIntervalMinSec", 4))
        hi = float(self.anim.get("blinkIntervalMaxSec", 9))
        if hi < lo:
            hi = lo
        return self.rng.uniform(lo, hi)

    @staticmethod
    def is_night(now: float, anim: dict[str, Any]) -> bool:
        hour = time.localtime(now).tm_hour
        start = int(anim.get("nightStartHour", 22))
        end = int(anim.get("nightEndHour", 7))
        if start == end:
            return False
        if start < end:
            return start <= hour < end
        return hour >= start or hour < end

    # ---------------- environment ----------------
    def environment_track(self, env: dict[str, Any] | None, now: float) -> str | None:
        if not env:
            return None
        updated = env.get("updatedAt")
        if isinstance(updated, (int, float)) and updated > 0:
            updated_sec = updated / 1000.0 if updated > 1e12 else float(updated)
            if now - updated_sec > float(self.anim.get("environmentStaleSec", 1800)):
                return None
        for key in ENV_PRIORITY:
            value = env.get(key)
            if value is True or (isinstance(value, (int, float)) and value > 0):
                track_id = key
                track = self.manifest.tracks.get(track_id)
                if track and track.category == "G_environment":
                    return track_id
        return None

    # ---------------- main idle decision ----------------
    def next_decision(
        self,
        now: float,
        *,
        idle_elapsed: float,
        sleeping: bool,
        environment_track: str | None = None,
        pointer_moving: bool = False,
    ) -> SchedulerDecision:
        """Return the idle base track the pet should be in, without side effects
        on the current animation."""
        if environment_track and environment_track in self.manifest.tracks:
            return SchedulerDecision("environment", environment_track, "environment")
        if sleeping:
            return SchedulerDecision("sleep", "sleep_breathe", "sleeping")

        night = self.is_night(now, self.anim)
        sleep_after = float(self.anim.get("nightSleepAfterIdleSec" if night else "sleepAfterIdleSec", 120))
        if idle_elapsed >= sleep_after:
            return SchedulerDecision("sleep", "sleep_breathe", "idle_timeout")

        ignore_after = float(self.anim.get("ignoreLongAfterSec", 60))
        if idle_elapsed >= ignore_after and now - self.last_ignore_at >= ignore_after:
            # consume here only when the engine adopts it; engine calls
            # consume_ignore_long() after adopting.  The guard prevents
            # repeated selection in the same tick.
            return SchedulerDecision("ignore_long", "ignore_long", "no_interaction_long")

        peek_window = float(self.anim.get("peekMouseWindowMs", 900)) / 1000.0
        peek_cd = float(self.anim.get("peekMouseCooldownSec", 2.5))
        if (
            pointer_moving
            and now - self.last_peek_at >= peek_cd
            and self.manifest.has("peek_mouse")
        ):
            return SchedulerDecision("peek", "peek_mouse", "mouse_move")

        if self.next_autonomous_at is None:
            self.next_autonomous_at = now + self._interval()
        if now >= self.next_autonomous_at:
            track_id = self.choose_weighted(now, exclude=self.last_autonomous_id)
            if track_id:
                return SchedulerDecision("autonomous", track_id, "idle_random")
            self.next_autonomous_at = now + self._interval()

        return SchedulerDecision("idle", "idle_breathe", "default_idle")

    def consume_decision(self, now: float, decision: SchedulerDecision) -> None:
        """Record timers after the engine actually starts the chosen track."""
        if decision.kind == "autonomous" and decision.track_id:
            self.last_autonomous_id = decision.track_id
            self.next_autonomous_at = now + self._interval()
            self.last_peek_at = now if decision.track_id == "peek_mouse" else self.last_peek_at
        elif decision.kind == "peek":
            self.last_peek_at = now
            self.last_autonomous_id = "peek_mouse"
        elif decision.kind == "ignore_long":
            self.last_ignore_at = now
        elif decision.kind == "environment":
            self.last_autonomous_id = decision.track_id

    # ---------------- weights ----------------
    def _weights(self, now: float) -> dict[str, float]:
        base = dict(self.anim.get("autonomousWeights", {}))
        if self.is_night(now, self.anim):
            night = self.anim.get("nightWeights", {})
            for track in self.manifest.by_category("D_autonomous"):
                if track.id == "peek_mouse" or track.overlay:
                    continue
                base[track.id] = float(night.get(track.id, float(base.get(track.id, 1.0)) * 0.65))
        return base

    def choose_weighted(self, now: float, exclude: str | None = None) -> str | None:
        candidates: list[tuple[str, float]] = []
        for track in self.manifest.by_category("D_autonomous"):
            if track.id == "peek_mouse" or track.id == exclude:
                continue
            weight = float(self._weights(now).get(track.id, 1.0))
            if weight > 0 and not track.overlay:
                candidates.append((track.id, weight))
        if not candidates and exclude:
            # all candidates but the just-finished one were excluded: retry
            return self.choose_weighted(now, exclude=None)
        if not candidates:
            return None
        total = sum(w for _, w in candidates)
        r = self.rng.uniform(0, total)
        acc = 0.0
        for track_id, weight in candidates:
            acc += weight
            if r <= acc:
                return track_id
        return candidates[-1][0]

    # ---------------- overlays ----------------
    def blink_due(self, now: float) -> bool:
        if self.next_blink_at is None:
            self.next_blink_at = now + self._blink_interval()
            return False
        return now >= self.next_blink_at

    def consume_blink(self, now: float) -> None:
        self.next_blink_at = now + self._blink_interval()

    def reset_blink(self, now: float) -> None:
        self.next_blink_at = now + self._blink_interval()
