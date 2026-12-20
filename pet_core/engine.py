"""Whale-pet animation state machine + priority queue.

Four layers are represented here:
  * event sources: host_state (DSH events), user interaction methods,
    environment dict (HA sensors), and timers via BehaviourScheduler;
  * animation state machine: one base track with priorities, interruptibility
    and a priority queue for one-shot requests;
  * a speech bubble layer (text only, never a second sprite);
  * (asset layer lives in Manifest). The PyQt app renders the snapshot this
    engine returns. Emotion tracks (E_emotion) are complete full-body frame
    sequences, so a host emotion temporarily replaces the base track instead
    of being painted on top of it (two full sprites would show double edges).
"""
from __future__ import annotations

import random
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from .manifest import Manifest, Track
from .scheduler import BehaviourScheduler, SchedulerDecision
from .transitions import effective_effect, find_rule, load_policy, normalize_policy

HOST_PERSISTENT = {"thinking", "working_type", "working_tool", "working_browser", "writing", "waiting_input"}
HOST_ONE_SHOT = {"celebrate", "error_curl"}
HOST_TRACKS = HOST_PERSISTENT | HOST_ONE_SHOT
TRANSITION_TARGETS = {"thinking", "working_type", "working_tool", "working_browser", "writing"}
GESTURE_LOOP_IDS = {"thinking", "working_type", "working_tool", "working_browser", "writing", "waiting_input"}
EMOTIONS = {"happy", "sleepy", "angry", "surprised", "confused", "proud", "sad",
            "excited", "shy", "teary", "love", "dizzy", "wink"}
IDLE_BASE = "idle_breathe"

START_BUBBLES = {
    "talk_to_self": "好像有点无聊，自己玩一会儿…",
    "yawn": "哈啊——",
    "stretch": "伸个懒腰～",
    "scratch": "挠挠头…",
    "blow_bubbles": "咕噜咕噜…",
    "poke": "噗！别戳啦～",
    "double_click": "好开心！",
    "right_click": "怎么啦？",
    "drag_start": "诶诶，要带我去哪？",
    "drop": "呼，落地啦～",
    "celebrate": "任务完成 ✨",
    "error_curl": "呜…出错了",
    "swim_cycle": "去那边看看～",
    "splash": "噗通！",
    "bounce_happy": "蹦蹦跳跳～",
    "dance_spin": "转圈圈♪",
    "jump_high": "跳一个！",
    "tail_wag": "尾巴摇起来啦～",
    "nod_yes": "嗯嗯！",
    "shake_head": "才不是呢…",
    "bow_thanks": "谢谢主人～",
    "sing_song": "啦啦啦♪",
    "sigh": "唉…",
    "ear_twitch": "嗯？有动静！",
    "giggle": "噗嗤…好可爱呀～",
    "drowsy": "唔…有点困了…",
    "wave_hello": "主人看这里～挥手手！",
    "eat_rice": "香喷喷的大白米饭～开动啦！",
    "play_ball": "拍球球玩～好开心！",
    "nap_sleep": "吃饱了…午睡一会儿…",
}
START_EMOTIONS = {
    "poke": "surprised",
    "double_click": "happy",
    "drag_start": "surprised",
    "drop": "surprised",
    "right_click": "confused",
    "celebrate": "happy",
    "error_curl": "angry",
    "wake": "surprised",
    "blow_bubbles": "happy",
    "swim_cycle": "wink",
    "spin": "dizzy",
    "chase_tail": "dizzy",
    "belly_up": "sleepy",
    "stretch": "sleepy",
    "yawn": "sleepy",
    "talk_to_self": "wink",
    "splash": "surprised",
    "bounce_happy": "happy",
    "dance_spin": "love",
    "jump_high": "excited",
    "tail_wag": "love",
    "nod_yes": "proud",
    "shake_head": "confused",
    "bow_thanks": "shy",
    "sing_song": "happy",
    "sigh": "teary",
    "ear_twitch": "surprised",
    "giggle": "happy",
    "drowsy": "sleepy",
    "wave_hello": "excited",
    "eat_rice": "happy",
    "play_ball": "excited",
    "nap_sleep": "sleepy",
}
LOCAL_EMOTION_FORCE = {"poke", "double_click", "drag_start", "drop", "right_click"}


@dataclass
class PendingRequest:
    track_id: str
    priority: int
    source: str
    created_at: float
    expires_at: float
    order: int
    one_cycle: bool = False
    force: bool = False


@dataclass
class Candidate:
    track_id: str
    priority: int
    source: str
    kind: str  # pending | host | drag_hold | idle | fallback
    one_cycle: bool = False
    force: bool = False
    decision: SchedulerDecision | None = None
    request: PendingRequest | None = None
    tie_rank: int = 9
    created_at: float = 0.0
    order: int = 0
    routine_next: tuple[str, ...] = ()


@dataclass
class FrameSnapshot:
    base_track: Track
    base_frame: int
    overlay_track: Track | None
    overlay_frame: int | None
    bubble: str | None
    sleeping: bool
    state: str
    overlay_state: str | None = None
    base_source: str = ""
    base_elapsed: float = 0.0
    pending_requests: int = 0
    emotion: str | None = None
    base_phase: str = ""


class PetEngine:
    def __init__(self, manifest: Manifest, config: dict[str, Any], rng: random.Random | None = None):
        self.manifest = manifest
        self.config = config
        self.anim = config.get("animation", {})
        raw_transitions = self.anim.get("transitionsFile")
        self._transition_path: Path | None = None
        if raw_transitions:
            candidate = Path(str(raw_transitions))
            self._transition_path = candidate if candidate.is_absolute() else (manifest.root / candidate)
        self._transition_policy = load_policy(self._transition_path)
        if self._transition_path is None:
            # Headless/unit configs without a studio policy file keep the
            # legacy finishGestureBeforeSwitch toggle.
            self._transition_policy["gesture"]["waitForNeutral"] = bool(
                self.anim.get("finishGestureBeforeSwitch", True)
            )
        self._transition_mtime_ns: int | None = None
        self._transition_wait: dict[str, Any] | None = None
        self.scheduler = BehaviourScheduler(manifest, config, rng)
        self.current_id: str | None = None
        self.current_started: float = 0.0
        self.current_source: str = ""
        self.current_one_cycle: bool = False
        self.current_phase: str | None = None
        self.current_phase_started: float = 0.0
        self._loop_exit_wait: dict[str, Any] | None = None
        self.pending: list[PendingRequest] = []
        self._order = 0
        self.dragging = False
        # Drag choreography bridge (animation frames still come from the real
        # drag_hold enter/loop/outro frame sets; this only remaps which
        # direction/position of those clips plays during special handovers):
        #   recoil        loop frame k -> nearest loop boundary, then outro
        #   reverse_enter enter frame k -> 0 (released while being lifted)
        #   rebound       outro frame k -> 0 (caught in mid-air while landing)
        self._drag_bridge: dict[str, Any] | None = None
        # Cute multi-step idle routines (e.g. bubbles -> giggle -> bounce):
        # remaining track ids started one after another while idle.
        self._activity_queue: list[str] = []
        self._drag_skip_loop_after_enter: bool = False
        self.sleeping = False
        self._idle_since: float | None = None
        self._last_user_activity_at: float = -1e9
        self._pointer_until: float = -1e9
        self._last_host_track = "idle"
        self._suppressed_host: set[str] = set()
        self._last_host_emotion_key: Any = None
        self._last_host_bubble_key: Any = None
        self._bubble_text: str | None = None
        self._bubble_until: float = 0.0
        # 主动交互总开关关闭时，自己玩/动作自带的嘀咕气泡也不显示；不影响宿主会话气泡与用户请求。
        self.autonomous_bubbles_enabled: bool = True
        # Optional observer used by pet_app to persist every bubble into the activity ledger.
        self.on_bubble: Any = None
        self._last_bubble_emit: tuple[str, float] = ("", 0.0)
        self._emotion_track: str | None = None
        self._emotion_started: float = 0.0
        self._emotion_until: float = 0.0
        self._blink_started: float | None = None
        self._disappearing = False
        self._started = False
        self._final_snapshot: dict[str, Any] | None = None

    # ------------------------------------------------------------------ helpers
    def reload_transition_policy(self, force: bool = False) -> None:
        if self._transition_path is None:
            return
        try:
            mtime = self._transition_path.stat().st_mtime_ns
        except OSError:
            mtime = None
        if not force and mtime == self._transition_mtime_ns and mtime is not None:
            return
        self._transition_mtime_ns = mtime
        self._transition_policy = load_policy(self._transition_path)

    def set_transition_policy(self, raw: dict[str, Any]) -> None:
        """Hot-set a normalized policy (used by tests and optional tooling)."""
        self._transition_policy = normalize_policy(raw)

    def get_transition_effect(self, frm: str, to: str) -> dict[str, Any]:
        self.reload_transition_policy()
        return effective_effect(self._transition_policy, frm, to, self.anim)

    @property
    def emotion_duration(self) -> float:
        return float(self.anim.get("emotionDurationMs", 2200)) / 1000.0

    @property
    def bubble_duration(self) -> float:
        return float(self.anim.get("bubbleDurationMs", 4500)) / 1000.0

    def _reset_idle(self, now: float) -> None:
        self._idle_since = now
        self._last_user_activity_at = now
        self.scheduler.reset_idle_clock(now)

    def _enqueue(
        self,
        track_id: str,
        now: float,
        *,
        source: str,
        priority: int | None = None,
        ttl: float = 3.5,
        one_cycle: bool = False,
        force: bool = False,
    ) -> PendingRequest | None:
        if not self.manifest.has(track_id):
            return None
        track = self.manifest.get(track_id)
        # de-duplicate the same pending one-shot; keep the earlier request but
        # refresh its lifetime so a burst of clicks does not queue forever.
        if not force:
            for req in self.pending:
                if req.track_id == track_id:
                    req.expires_at = max(req.expires_at, now + ttl)
                    return req
        self._order += 1
        req = PendingRequest(
            track_id=track_id,
            priority=track.priority if priority is None else priority,
            source=source,
            created_at=now,
            expires_at=now + ttl,
            order=self._order,
            one_cycle=one_cycle,
            force=force,
        )
        self.pending.append(req)
        return req

    def set_bubble(self, text: str, now: float, duration: float | None = None, *, force: bool = False, source: str = "") -> None:
        text = (text or "").strip()
        if not text:
            return
        if not force and self._bubble_text and now < self._bubble_until:
            return
        self._bubble_text = text[:220]
        self._bubble_until = now + (self.bubble_duration if duration is None else duration)
        cb = getattr(self, "on_bubble", None)
        if callable(cb):
            last_text, last_at = getattr(self, "_last_bubble_emit", ("", 0.0))
            if text != last_text or abs(now - last_at) >= 2.0:
                self._last_bubble_emit = (text, now)
                try:
                    cb(text, {"source": source or self.current_source or "pet", "track": self.current_id or "", "emotion": self._emotion_track or "", "force": bool(force)})
                except Exception:
                    pass

    def _maybe_local_bubble(self, track_id: str, now: float, *, force: bool) -> None:
        if not getattr(self, "autonomous_bubbles_enabled", True):
            return
        text = START_BUBBLES.get(track_id)
        if text:
            self.set_bubble(text, now, force=force, source=f"autonomous:{track_id}")

    def _trigger_emotion(self, emotion: str | None, now: float, *, force: bool = False) -> None:
        if not emotion or emotion not in EMOTIONS or not self.manifest.has(emotion):
            return
        if not force and self._emotion_track and now < self._emotion_until:
            return
        self._emotion_track = emotion
        self._emotion_started = now
        # Emotion clips are natural-speed whole performances (120 frames /
        # 5s). Keep the configured minimum duration, but never cut a
        # longer full-body clip off mid-expression; play its complete arc so
        # the final frame returns to the neutral stance before the base track
        # resumes.
        emo = self.manifest.get(emotion)
        natural_sec = float(emo.duration) if emo is not None else 0.0
        self._emotion_until = now + max(self.emotion_duration, natural_sec)

    def _frame_index(self, track: Track, elapsed: float, *, loop: bool | None = None) -> int:
        if loop is None:
            loop = track.loop
        frames = max(1, track.frames)
        idx = int(max(0.0, elapsed) * max(1, track.fps))
        if loop:
            return idx % frames
        return min(frames - 1, idx)

    # ----------------------------------------------------------- lifecycle/user
    def on_start(self, now: float) -> None:
        """Queue the F appear transition (plugin start)."""
        self._started = True
        self._reset_idle(now)
        self._enqueue("appear", now, source="system", priority=self.manifest.get("appear").priority, ttl=8.0, force=True)

    def request_disappear(self, now: float) -> None:
        self._disappearing = True
        self._enqueue("disappear", now, source="system", priority=self.manifest.get("disappear").priority, ttl=8.0, force=True)

    def _wake(self, now: float, then_track: str | None = None) -> None:
        """Sleeping -> wake first (uninterruptible), then the user action."""
        self.sleeping = False
        self._reset_idle(now)
        self._drag_skip_loop_after_enter = False
        if then_track:
            # wake is now a full natural 5s track; keep the queued gesture
            # alive long enough to play right after wake finishes.
            self._enqueue(then_track, now, source="user", ttl=12.0)
        # Force wake even though sleep is interruptible: user interaction is
        # the wake trigger.  Pending user actions follow after wake finishes.
        self._start_track("wake", now, source="user")

    def on_hover(self, now: float) -> None:
        if self.dragging:
            return
        if self.sleeping or self.current_id in ("sleep_breathe",):
            self._wake(now, "hover")
            return
        self._reset_idle(now)
        self._enqueue("hover", now, source="user", ttl=1.4)

    def on_poke(self, now: float) -> None:
        if self.dragging:
            return
        if self.sleeping or self.current_id in ("sleep_breathe",):
            self._wake(now, "poke")
            return
        self._reset_idle(now)
        self._enqueue("poke", now, source="user", ttl=4.0)

    def on_double_click(self, now: float) -> None:
        if self.dragging:
            return
        if self.sleeping or self.current_id in ("sleep_breathe",):
            self._wake(now, "double_click")
            return
        self._reset_idle(now)
        self._enqueue("double_click", now, source="user", ttl=4.0)

    def on_right_click(self, now: float) -> None:
        if self.dragging:
            return
        if self.sleeping or self.current_id in ("sleep_breathe",):
            self._wake(now, "right_click")
            return
        self._reset_idle(now)
        self._enqueue("right_click", now, source="user", ttl=2.0)

    def on_feed(self, now: float) -> None:
        """Right-click 投喂大白饭: directly play the new eat_rice animation."""
        if self.dragging or not self.manifest.has("eat_rice"):
            return
        self.sleeping = False
        self._reset_idle(now)
        self._enqueue("eat_rice", now, source="user", ttl=6.0)

    def on_drag_start(self, now: float) -> None:
        # Dragging is a direct interaction with the person at the screen; never
        # show a third-person hand grabbing the pet. Switch straight into the
        # hand-free floating `drag_hold` loop. (The legacy hand clip is only
        # used when animation.useDragStartClip is explicitly enabled.)
        self.sleeping = False
        self._reset_idle(now)
        if self.anim.get("useDragStartClip", False):
            self.dragging = True
            self._enqueue("drag_start", now, source="user", ttl=4.5)
            return
        if not self.manifest.has("drag_hold"):
            self.dragging = True
            return
        track = self.manifest.get("drag_hold")
        segs = self._phase_segments(track)
        fps = float(track.fps or 24)

        # ---- Case A: re-grab while a drag_hold sequence is still on screen ----
        if self.current_id == "drag_hold" and segs is not None:
            bridge = self._drag_bridge
            if bridge is not None:
                kind = bridge.get("kind")
                if kind == "forward_land":
                    # Caught during the forward-only quick landing approach:
                    # cancel it and continue from the very same real frame.
                    j = self._drag_bridge_local(now)
                    span = int(bridge.get("enter_span", 0))
                    start_local = int(bridge.get("start_local", 0))
                    self.dragging = True
                    self._drag_bridge = None
                    if j < span:
                        local = start_local + j
                        self.current_phase = "enter"
                    else:
                        local = (j - span) % max(1, int(segs["loop"]["frames"]))
                        self.current_phase = "loop"
                    self.current_phase_started = now - local / fps
                    return
                if kind == "reverse_enter":
                    # Caught while falling back to the ground: cancel the fall
                    # and continue the lift from the very same real frame.
                    local = self._drag_bridge_local(now)
                    self.dragging = True
                    self._drag_bridge = None
                    self.current_phase = "enter"
                    self.current_phase_started = now - max(0, local) / fps
                    return
                if kind == "recoil":
                    # Caught while gliding back to the loop boundary: cancel
                    # landing and resume the float loop from that same frame.
                    local = self._drag_bridge_local(now) % max(1, int(segs["loop"]["frames"]))
                    self.dragging = True
                    self._drag_bridge = None
                    self.current_phase = "loop"
                    self.current_phase_started = now - local / fps
                    return
                if kind == "rebound":
                    # Already bouncing back up into the float loop.
                    self.dragging = True
                    return
            phase = self.current_phase
            if phase in ("enter", "loop"):
                self.dragging = True
                return
            if phase == "outro":
                elapsed = max(0.0, now - self.current_phase_started)
                local = int(elapsed * fps + 1e-6)
                outro_frames = int(segs["outro"]["frames"])
                air_frames = int(max(0, min(outro_frames - 1, int(self.anim.get("dragAirCatchFrames", 10)))))
                if local <= air_frames:
                    # Caught in mid-air before touching down: continue FORWARD
                    # from the float handoff (next frames include the gentle
                    # forward dissolve back into open-arm floating). Never
                    # reverse the landing clip.
                    self.dragging = True
                    handoff = self._drag_loop_handoff(track, segs)
                    self._drag_bridge = None
                    self.current_phase = "loop"
                    self.current_phase_started = now - handoff / fps
                    return
                # Already landed (or practically on the ground): lift again
                # through the natural enter phase from frame 0.
                self.dragging = True
                self._start_track("drag_hold", now, source="user")
                return
            self.dragging = True
            return

        # ---- Case B: fresh pickup from idle / any other state ----
        self.dragging = True
        self._drag_bridge = None
        self._start_track("drag_hold", now, source="user")

    def on_drag_end(self, now: float) -> None:
        if not self.dragging:
            return
        self.dragging = False
        self._reset_idle(now)
        drag_track = self.manifest.get("drag_hold") if self.manifest.has("drag_hold") else None
        if self.current_id == "drag_hold" and drag_track is not None and self._phase_segments(drag_track):
            # The landing is the outro phase of drag_hold itself; let
            # _check_current_finished play lift -> float loop -> landing.
            if self._drag_bridge is not None:
                # Already in an animated handover (recoil / reverse lift /
                # rebound). Its completion checks self.dragging and chooses
                # outro vs loop accordingly.
                return
            phase = self.current_phase
            segs = self._phase_segments(drag_track)
            fps = float(drag_track.fps or 24)
            if phase == "enter":
                # Natural forward finish: keep playing the remaining REAL lift
                # frames at their original 24fps speed; when enter completes,
                # _advance_phases hands over straight to the landing outro
                # (raw f47 -> raw f48 are consecutive original frames). No
                # fast-forward, no skipped frames, no reverse frames.
                self._drag_bridge = None
                self._drag_skip_loop_after_enter = True
                return
            if phase == "loop":
                self._start_drag_recoil(now)
                return
            # phase == "outro": already landing; ignore duplicate release.
            return
        self._enqueue("drop", now, source="user", ttl=4.5)

    def on_mouse_move(self, now: float) -> None:
        self._pointer_until = now + float(self.anim.get("peekMouseWindowMs", 900)) / 1000.0

    def on_escape_hatch(self, now: float) -> None:
        """Forget queued one-shot requests (used when hiding/reloading)."""
        self.pending.clear()

    # ------------------------------------------------------------ host runtime
    def _sanitize_host(self, state: dict[str, Any] | None, now: float) -> dict[str, Any]:
        defaults = {
            "hostTrack": "idle",
            "sessionActive": False,
            "userTyping": False,
            "bubble": "",
            "bubbleSeq": None,
            "emotion": "",
            "emotionSeq": None,
            "revision": None,
            "stale": False,
        }
        if not isinstance(state, dict):
            return defaults
        heartbeat = state.get("heartbeat", state.get("updatedAt"))
        stale = False
        if heartbeat is not None:
            if not isinstance(heartbeat, (int, float)) or heartbeat <= 0:
                stale = True
            else:
                hb = float(heartbeat) / 1000.0 if heartbeat > 1e12 else float(heartbeat)
                if now - hb > float(self.config.get("host", {}).get("heartbeatStaleMs", 12000)) / 1000.0:
                    stale = True
        track = state.get("hostTrack", "idle")
        if track not in self.manifest.tracks or track not in HOST_TRACKS:
            if track not in ("idle",):
                track = "idle"
        if stale:
            return {**defaults, "stale": True}
        return {
            "hostTrack": track or "idle",
            "sessionActive": bool(state.get("sessionActive", False)),
            "userTyping": bool(state.get("userTyping", False)),
            "bubble": str(state.get("bubble") or "")[:220],
            "bubbleSeq": state.get("bubbleSeq", state.get("revision")),
            "emotion": str(state.get("emotion") or ""),
            "emotionSeq": state.get("emotionSeq", state.get("revision")),
            "revision": state.get("revision"),
            "stale": False,
        }

    @staticmethod
    def _host_field_key(host: dict[str, Any], seq_field: str, text_field: str) -> Any:
        """Stable identity for an overlay field update.

        The key is qualified so an explicit ``bubbleSeq=1`` never collides with
        the fallback revision value ``1`` from an earlier state file.
        """
        seq = host.get(seq_field)
        if seq is not None:
            return ("seq", seq)
        text = host.get(text_field)
        if text:
            return ("text", text)
        revision = host.get("revision")
        if revision is not None:
            return ("rev", revision)
        return ("none", None)

    def _apply_host_fields(self, host: dict[str, Any], now: float) -> None:
        if host.get("stale"):
            return
        emotion_key = self._host_field_key(host, "emotionSeq", "emotion")
        if emotion_key != self._last_host_emotion_key:
            self._last_host_emotion_key = emotion_key
            emotion = host.get("emotion", "")
            if emotion:
                self._trigger_emotion(emotion, now, force=True)
            else:
                self._emotion_track = None
                self._emotion_until = 0.0
        bubble_key = self._host_field_key(host, "bubbleSeq", "bubble")
        if bubble_key != self._last_host_bubble_key:
            self._last_host_bubble_key = bubble_key
            bubble = host.get("bubble", "")
            if bubble:
                self.set_bubble(bubble, now, force=True, source="host")
            else:
                self._bubble_text = None
                self._bubble_until = 0.0

    # ----------------------------------------------------------- state machine
    def _current_track(self) -> Track | None:
        if not self.current_id:
            return None
        return self.manifest.get(self.current_id)

    # --------------------------------------------------------- phased playback
    def _phase_segments(self, track: Track) -> dict[str, dict[str, float | int]] | None:
        """Return normalized enter/loop/outro frames for phased tracks."""
        phases = track.phases
        if not isinstance(phases, dict) or phases.get("mode") != "enter_loop_outro":
            return None
        fps = float(track.fps or 24)
        segments: dict[str, dict[str, float | int]] = {}
        for name in ("enter", "loop", "outro"):
            info = phases.get(name) if isinstance(phases.get(name), dict) else {}
            start = max(0, int(info.get("start", 0)))
            frames = max(0, int(info.get("frames", 0)))
            frames = min(frames, max(0, track.frames - start))
            segments[name] = {"start": start, "frames": frames, "duration": frames / fps}
        if int(segments["loop"]["frames"]) <= 0:
            return None
        return segments

    def _begin_outro(self, now: float) -> None:
        self.current_phase = "outro"
        self.current_phase_started = now
        self._loop_exit_wait = None
        self._drag_bridge = None

    def _advance_phases(self, now: float, track: Track) -> None:
        segs = self._phase_segments(track)
        if not segs:
            return
        if track.id == "drag_hold" and self._drag_bridge is not None:
            # Special drag handover owns the frame/hand-off until it finishes.
            return
        if self.current_phase is None:
            self.current_phase = "enter" if int(segs["enter"]["frames"]) > 0 else "loop"
            self.current_phase_started = now
        if self.current_phase == "enter":
            enter_dur = float(segs["enter"]["duration"])
            elapsed = max(0.0, now - self.current_phase_started)
            if enter_dur <= 0.0 or elapsed >= enter_dur - 1e-9:
                if track.id == "drag_hold" and self._drag_skip_loop_after_enter and not self.dragging:
                    self.current_phase = "outro"
                    self.current_phase_started = now
                    self._drag_skip_loop_after_enter = False
                    self._drag_bridge = None
                    self._loop_exit_wait = None
                    return
                overflow = max(0.0, elapsed - enter_dur)
                self.current_phase = "loop"
                self.current_phase_started = now - overflow
                self._loop_exit_wait = None
                self._drag_skip_loop_after_enter = False

    # ------------------------------------------------------- drag choreography
    def _drag_bridge_local(self, now: float) -> int:
        """Current integer frame inside the active drag bridge clip."""
        bridge = self._drag_bridge
        if not bridge:
            return 0
        duration = max(1e-6, float(bridge.get("duration", 0.0)))
        p = max(0.0, min(1.0, (now - float(bridge.get("started", now))) / duration))
        kind = bridge.get("kind")
        if kind == "forward_land":
            # Forward-only quick approach: linear forward progress through the
            # remaining lift frames and float frames toward the handoff pose.
            return int(round(p * float(bridge.get("total", 0))))
        if kind in ("rebound", "reverse_enter", "recoil"):
            eased = p
        else:
            # Smooth ease-in-out spreads any skipped frames evenly instead of
            # front-loading a 6-frame jump on the first release tick.
            eased = p * p * (3.0 - 2.0 * p)
        local = float(bridge.get("from", 0)) + (float(bridge.get("to", 0)) - float(bridge.get("from", 0))) * eased
        return int(round(local))

    def _start_drag_recoil(self, now: float) -> None:
        """Released during the floating loop: ride the REAL loop frames to the
        loop's landing-handoff frame along the shortest cycle direction, then
        play the landing outro. For the raw ping-pong drag loop, the handoff
        frame is source f91 and outro frame 0 is the consecutive source f92,
        so landing continues the raw footage without any pose teleport."""
        track = self.manifest.get("drag_hold") if self.manifest.has("drag_hold") else None
        segs = self._phase_segments(track) if track is not None else None
        if track is None or not segs:
            self.current_phase = "outro"
            self.current_phase_started = now
            self._drag_bridge = None
            return
        if isinstance(track.video, dict) and track.video.get("releaseMode") == "immediate_outro":
            # v7: the holding loop stays in the landing-anchor pose (calm
            # hover), so releasing can hand over IMMEDIATELY to the real
            # generated landing animation — no waiting for a loop boundary,
            # no fast-forward, no reverse, no cross-dissolve.
            self.current_phase = "outro"
            self.current_phase_started = now
            self._drag_bridge = None
            return
        fps = float(track.fps or 24)
        loop_frames = max(1, int(segs["loop"]["frames"]))
        elapsed = max(0.0, now - self.current_phase_started)
        k = int(elapsed * fps + 1e-6) % loop_frames
        handoff = self._drag_loop_handoff(track, segs)
        # Already on the handoff frame: the very next real frame is outro 0.
        if k == handoff:
            self.current_phase = "outro"
            self.current_phase_started = now
            self._drag_bridge = None
            return
        # ALWAYS move forward around the loop to the landing handoff frame,
        # at the animation's original playback speed: every frame is shown,
        # in order, for one tick — never fast-forwarded or skipped.
        forward = (handoff - k) % loop_frames
        target, distance = k + forward, forward
        speed = max(0.25, float(self.anim.get("dragSeekSpeed", 1.0)))
        duration = distance / (fps * speed)
        # current_phase becomes "outro" immediately (the landing intent), while
        # _phased_frame renders the recoil frames until the bridge completes.
        self.current_phase = "outro"
        self.current_phase_started = now
        self._drag_bridge = {
            "kind": "recoil",
            "from": int(k),
            "to": int(target),
            "started": now,
            "duration": duration,
        }

    def _drag_loop_handoff(self, track: Track, segs: dict[str, Any]) -> int:
        """Local loop frame whose pose precedes outro frame 0 (defaults to 0
        for the older crossfaded phased clips)."""
        loop_frames = max(1, int(segs["loop"]["frames"]))
        raw_value = (track.video or {}).get("loopHandoffFrame", 0) if isinstance(track.video, dict) else 0
        try:
            handoff = int(raw_value)
        except (TypeError, ValueError):
            handoff = 0
        return max(0, min(loop_frames - 1, handoff))

    def _advance_drag_bridge(self, now: float) -> bool:
        """Advance a drag handover bridge. Returns True only when an early
        released enter-fall has finished and the drag_hold track should end."""
        if self.current_id != "drag_hold" or self._drag_bridge is None:
            return False
        bridge = self._drag_bridge
        if now - float(bridge.get("started", now)) < float(bridge.get("duration", 0.0)) - 1e-9:
            return False
        kind = bridge.get("kind")
        self._drag_bridge = None
        if kind == "forward_land":
            if self.dragging:
                track = self.manifest.get("drag_hold") if self.manifest.has("drag_hold") else None
                segs = self._phase_segments(track) if track is not None else None
                if track is not None and segs:
                    handoff = self._drag_loop_handoff(track, segs)
                    fps = float(track.fps or 24)
                    self.current_phase = "loop"
                    self.current_phase_started = now - handoff / fps
                else:
                    self.current_phase = "enter"
                    self.current_phase_started = now
                return False
            # Journey ended on the float handoff frame (raw f91); the next
            # displayed frame is natural outro frame 0 (raw f92), forward-only.
            self.current_phase = "outro"
            self.current_phase_started = now
            return False
        if kind == "reverse_enter":
            if self.dragging:
                # Defensive: on_drag_start normally cancels this bridge; if the
                # flag was set without cancelling, continue lifting from 0.
                self.current_phase = "enter"
                self.current_phase_started = now
                return False
            self.current_phase = "outro"
            return True  # caller finishes drag_hold as an early gentle drop
        if kind == "recoil":
            if self.dragging:
                self.current_phase = "loop"
                self.current_phase_started = now
            else:
                self.current_phase = "outro"
                self.current_phase_started = now
            return False
        if kind == "rebound":
            if self.dragging:
                self.current_phase = "loop"
                track = self.manifest.get("drag_hold") if self.manifest.has("drag_hold") else None
                segs = self._phase_segments(track) if track is not None else None
                if track is not None and segs:
                    # Rebound ends at outro frame 0 (source f92); resume the
                    # raw ping-pong loop at its handoff frame (source f91),
                    # one real movie frame earlier, then sway back naturally.
                    handoff = self._drag_loop_handoff(track, segs)
                    fps = float(track.fps or 24)
                    self.current_phase_started = now - handoff / fps
                else:
                    self.current_phase_started = now
            else:
                # Re-grabbed then released again during the bounce: land from
                # the loop boundary pose (outro frame 0).
                self.current_phase = "outro"
                self.current_phase_started = now
            return False
        return False

    def _loop_boundary_reached(self, now: float, segs: dict[str, dict[str, float | int]], key: tuple[str, str]) -> bool:
        """Wait for the current loop cycle to wrap so loop -> outro is seamless."""
        dur = max(0.05, float(segs["loop"]["duration"]))
        fps = float(self.manifest.get(self.current_id or IDLE_BASE).fps or 24)
        elapsed = max(0.0, now - self.current_phase_started)
        cycles = int(elapsed // dur)
        rem = dur - (elapsed % dur)
        if self._loop_exit_wait is None or self._loop_exit_wait.get("key") != key:
            self._loop_exit_wait = {"key": key, "cycle": cycles}
        if rem <= (1.0 / fps + 0.012) or cycles > int(self._loop_exit_wait.get("cycle", cycles)):
            return True
        return False

    def _phased_frame(self, track: Track, segs: dict[str, dict[str, float | int]], now: float) -> int:
        if self.current_source == "bridge" and self.current_one_cycle:
            # A phased clip used as a custom bridge plays straight through
            # enter -> loop -> outro once, then hands over to the target.
            fps = float(track.fps or 24)
            elapsed = max(0.0, now - self.current_started)
            return max(0, min(track.frames - 1, int(elapsed * fps)))
        if track.id == "drag_hold" and self._drag_bridge is not None:
            bridge = self._drag_bridge
            kind = bridge.get("kind")
            local = self._drag_bridge_local(now)
            if kind == "forward_land":
                span = max(1, int(bridge.get("enter_span", 1)))
                start_local = int(bridge.get("start_local", 0))
                if local < span:
                    frames = max(1, int(segs["enter"]["frames"]))
                    return int(segs["enter"]["start"]) + max(0, min(frames - 1, start_local + local))
                loop_frames = max(1, int(segs["loop"]["frames"]))
                return int(segs["loop"]["start"]) + ((local - span) % loop_frames)
            if kind == "recoil":
                frames = max(1, int(segs["loop"]["frames"]))
                return int(segs["loop"]["start"]) + (local % frames)
            if kind == "reverse_enter":
                frames = max(1, int(segs["enter"]["frames"]))
                return int(segs["enter"]["start"]) + max(0, min(frames - 1, local))
            if kind == "rebound":
                frames = max(1, int(segs["outro"]["frames"]))
                return int(segs["outro"]["start"]) + max(0, min(frames - 1, local))
        phase = self.current_phase if self.current_phase in segs else "loop"
        info = segs[phase]
        start = int(info["start"])
        frames = int(info["frames"])
        fps = float(track.fps or 24)
        elapsed = max(0.0, now - self.current_phase_started)
        if phase == "loop":
            local = int(elapsed * fps + 1e-6) % frames
        else:
            local = min(frames - 1, int(elapsed * fps + 1e-6))
        return max(0, min(track.frames - 1, start + local))

    def _check_current_finished(
        self,
        now: float,
        host: dict[str, Any],
        environment: dict[str, Any] | None,
    ) -> tuple[str | None, str]:
        if not self.current_id:
            return None, ""
        track = self.manifest.get(self.current_id)
        elapsed = now - self.current_started
        segs = self._phase_segments(track)
        phase = self.current_phase if segs else None
        if self.current_id == "drag_hold":
            if segs:
                if self._drag_bridge is not None:
                    # A release/re-grab handover is still playing real
                    # drag_hold frames; completion is handled by
                    # _advance_drag_bridge in update().
                    return None, ""
                if phase == "outro":
                    if now - self.current_phase_started >= float(segs["outro"]["duration"]) - 1e-6:
                        return self.current_id, "drag_released"
                    return None, ""
                if phase == "enter":
                    # Release during enter is handled in on_drag_end (either a
                    # reverse-enter soft settle or letting the last few lift
                    # frames finish, followed immediately by the outro).
                    return None, ""
                if phase == "loop":
                    if not self.dragging:
                        self._start_drag_recoil(now)
                    return None, ""
                return None, ""
            if not self.dragging:
                return self.current_id, "drag_released"
            return None, ""
        if track.category == "G_environment":
            env_id = self.scheduler.environment_track(environment, now)
            if env_id != self.current_id:
                return self.current_id, "env_changed"
        if (
            self.current_source == "host"
            and self.current_id in HOST_PERSISTENT
            and host.get("hostTrack") != self.current_id
        ):
            target = host.get("hostTrack")
            if target not in self.manifest.tracks:
                target = IDLE_BASE
            effect = self.get_transition_effect(self.current_id, str(target))
            mode = effect["mode"]
            if segs:
                if self._is_natural_exit(effect):
                    target_track = self.manifest.get(str(target))
                    both_phased_host = (
                        self.current_id in HOST_PERSISTENT
                        and str(target) in HOST_PERSISTENT
                        and target_track is not None
                        and self._phase_segments(target_track) is not None
                    )
                    if mode == "wait":
                        # Explicit studio "wait" rule: preserve the classical
                        # loop-boundary exit for users who asked for it.
                        if phase == "enter":
                            return None, ""
                        if phase == "outro":
                            if now - self.current_phase_started >= float(segs["outro"]["duration"]) - 1e-6:
                                return self.current_id, "host_changed"
                            return None, ""
                        if self._loop_boundary_reached(now, segs, (self.current_id, str(target))):
                            self._begin_outro(now)
                        return None, ""
                    if both_phased_host:
                        # thinking/working_*/writing are frequent DSH states.
                        # Waiting up to a full 3.5-4s loop + 1.5s outro made the
                        # pet show stale gestures. Switch now; the app's 150ms
                        # premultiplied handover blends old loop pose into the
                        # new track's aligned enter frames.
                        return self.current_id, "host_changed"
                    # Default natural exit for idle / non-phased targets: start
                    # the outro immediately (no multi-second loop-boundary
                    # wait); the renderer blends loop->outro and outro->next.
                    if phase == "outro":
                        if now - self.current_phase_started >= float(segs["outro"]["duration"]) - 1e-6:
                            return self.current_id, "host_changed"
                        return None, ""
                    self._begin_outro(now)
                    return None, ""
                if mode == "clip" or int(effect.get("delayMs", 0)) > 0:
                    return None, ""
                return self.current_id, "host_changed"
            if effect["mode"] == "clip" or int(effect.get("delayMs", 0)) > 0:
                # Bridge clips and delays need the old track still alive; let
                # _apply_winner orchestrate them.
                return None, ""
            if not self._should_wait_host(self.current_id, str(target)) or self._gesture_switch_safe(now, track):
                return self.current_id, "host_changed"
            return None, ""
        if (
            self.current_source == "host"
            and self.current_id in HOST_PERSISTENT
            and host.get("hostTrack") == self.current_id
        ):
            self._loop_exit_wait = None
        effective_loop = track.loop and not self.current_one_cycle
        if effective_loop:
            return None, ""
        if elapsed >= track.duration - 1e-6:
            return self.current_id, "finished"
        return None, ""

    def _should_wait_host(self, frm: str, to: str) -> bool:
        rule = find_rule(self._transition_policy, frm, to)
        if rule is not None:
            return rule.get("mode") == "wait"
        gesture = self._transition_policy.get("gesture", {})
        return bool(gesture.get("waitForNeutral", True)) and frm in GESTURE_LOOP_IDS

    def _is_natural_exit(self, effect: dict[str, Any]) -> bool:
        """Whether a phased track should play its own outro before handing over."""
        mode = effect.get("mode", "cut")
        if mode == "wait":
            return True
        gesture = self._transition_policy.get("gesture", {})
        return (
            bool(gesture.get("waitForNeutral", True))
            and not effect.get("matchedRule")
            and mode == "cut"
        )

    def _gesture_switch_safe(self, now: float, track) -> bool:
        """True while a neutral-bookended gesture loop is parked in its neutral
        opening or closing hold. Switching there is a pose-continuous cut."""
        if self.current_id not in GESTURE_LOOP_IDS or not track.loop:
            return True
        dur = max(0.1, float(track.duration))
        phase = max(0.0, now - self.current_started) % dur
        gesture = self._transition_policy.get("gesture", {})
        start_sec = max(0.0, float(gesture.get("neutralStartMs", 450))) / 1000.0
        end_sec = max(0.0, float(gesture.get("neutralEndMs", 550))) / 1000.0
        return phase <= start_sec or phase >= dur - end_sec

    def _transition_wait_safe(self, now: float, track) -> bool:
        if self.current_id in GESTURE_LOOP_IDS and track.loop:
            return self._gesture_switch_safe(now, track)
        dur = max(0.1, float(track.duration))
        elapsed = max(0.0, now - self.current_started)
        if track.loop:
            phase = elapsed % dur
            return phase <= 0.35 or phase >= dur - 0.35
        return elapsed >= dur - 1e-3

    def _finish_current(self, now: float, track_id: str, reason: str) -> None:
        was = self.current_id
        if was != track_id:
            return
        self.current_id = None
        self.current_source = ""
        self.current_one_cycle = False
        self.current_phase = None
        self.current_phase_started = 0.0
        self._loop_exit_wait = None
        self._transition_wait = None
        self._drag_bridge = None
        if track_id == "celebrate" and reason == "finished":
            # celebrate -> splash (success chain), then back to idle/scheduler
            self._enqueue("splash", now, source="post_celebrate", priority=2, ttl=2.5, one_cycle=True)
            self._maybe_local_bubble("splash", now, force=False)
        if track_id in HOST_ONE_SHOT and reason == "finished" and self._last_host_track == track_id:
            self._suppressed_host.add(track_id)
        if track_id == "sleep_breathe" and reason in ("host_changed", "env_changed"):
            pass
        if track_id == "nap_sleep" and reason == "finished":
            # She fell asleep during the nap: stay in breathing sleep until a
            # user interaction / host activity wakes her.
            self.sleeping = True
        if track_id == "wake" and reason == "finished":
            # The wake animation is now a full natural 5s track; finishing it
            # counts as fresh awake time so queued user gestures play instead
            # of immediately falling back asleep at the old 1.5s threshold.
            self._reset_idle(now)

    def _pick_activity_chain(self, now: float) -> list[str] | None:
        """Pick a curated multi-gesture idle routine when one fits the time of
        day. Each step is a real existing animation track; routines make the
        pet feel like she has little hobbies (bubbles, singing, stretching,
        dozing off...) instead of isolated random poses."""
        chance = float(self.anim.get("activityRoutineChance", 0.55))
        if chance <= 0 or self.scheduler.rng.random() > chance:
            return None
        chains = self.anim.get("activityChains") or []
        if not isinstance(chains, list):
            return None
        night = self.scheduler.is_night(now, self.anim)
        feasible: list[list[str]] = []
        for chain in chains:
            if not isinstance(chain, dict):
                continue
            if chain.get("night") is True and not night:
                continue
            if chain.get("day") is True and night:
                continue
            tracks = [str(t) for t in (chain.get("tracks") or []) if self.manifest.has(str(t))]
            if len(tracks) >= 1:
                feasible.append(tracks)
        if not feasible:
            return None
        return list(self.scheduler.rng.choice(feasible))

    def _build_candidates(
        self,
        now: float,
        host: dict[str, Any],
        environment: dict[str, Any] | None,
        host_busy: bool,
    ) -> list[Candidate]:
        candidates: list[Candidate] = []
        host_track = host.get("hostTrack", "idle")

        # 1) queued user/system one-shots (priority queue)
        self.pending = [r for r in self.pending if r.expires_at > now]
        for req in self.pending:
            if req.track_id == "drag_start" and not self.dragging:
                continue
            if req.track_id == "drop" and self.dragging:
                continue
            candidates.append(Candidate(
                track_id=req.track_id,
                priority=req.priority,
                source=req.source,
                kind="pending",
                one_cycle=req.one_cycle,
                force=req.force,
                request=req,
                tie_rank=0,
                created_at=req.created_at,
                order=req.order,
            ))

        # 2) active drag hold (loop tied to the pointer being down)
        if self.dragging and not any(r.track_id == "drag_start" for r in self.pending):
            if self.current_id != "drag_start":
                track = self.manifest.get("drag_hold")
                candidates.append(Candidate(
                    track_id="drag_hold",
                    priority=track.priority,
                    source="user",
                    kind="drag_hold",
                    one_cycle=False,
                    tie_rank=2,
                    created_at=now,
                ))

        # 3) host session state
        if host_track in HOST_TRACKS and host_track not in self._suppressed_host and self.manifest.has(host_track):
            track = self.manifest.get(host_track)
            candidates.append(Candidate(
                track_id=host_track,
                priority=track.priority,
                source="host",
                kind="host",
                one_cycle=False,
                tie_rank=1,
                created_at=now,
            ))

        # 4) idle fallback / autonomous scheduler
        idle_decision: SchedulerDecision | None = None
        if not host_busy:
            env_id = self.scheduler.environment_track(environment, now)
            idle_decision = self.scheduler.next_decision(
                now,
                idle_elapsed=now - (self._idle_since if self._idle_since is not None else now),
                sleeping=self.sleeping,
                environment_track=env_id,
                pointer_moving=now <= self._pointer_until,
            )
            routine_head = self._activity_queue[0] if self._activity_queue else None
            if routine_head and idle_decision.kind not in ("environment",) and self.manifest.has(routine_head):
                # Continue an active routine from the previous track.
                rtrack = self.manifest.get(routine_head)
                routine_decision = SchedulerDecision("autonomous", routine_head, "routine_followup")
                candidates.append(Candidate(
                    track_id=routine_head,
                    priority=rtrack.priority,
                    source="autonomous",
                    kind="idle",
                    one_cycle=True,
                    decision=routine_decision,
                    tie_rank=2,
                    created_at=now,
                    routine_next=tuple(self._activity_queue[1:]),
                ))
            elif idle_decision.kind == "autonomous" and routine_head is None:
                # Sometimes replace a single random gesture with a curated
                # little routine so idle feels like a character living her day.
                chain = self._pick_activity_chain(now)
                if chain:
                    first = chain[0]
                    ctrack = self.manifest.get(first)
                    cdecision = SchedulerDecision("autonomous", first, "routine")
                    candidates.append(Candidate(
                        track_id=first,
                        priority=ctrack.priority,
                        source="autonomous",
                        kind="idle",
                        one_cycle=True,
                        decision=cdecision,
                        tie_rank=2,
                        created_at=now,
                        routine_next=tuple(chain[1:]),
                    ))
                elif idle_decision.track_id and self.manifest.has(idle_decision.track_id):
                    track = self.manifest.get(idle_decision.track_id)
                    candidates.append(Candidate(
                        track_id=idle_decision.track_id,
                        priority=track.priority,
                        source=idle_decision.kind,
                        kind="idle",
                        one_cycle=True,
                        decision=idle_decision,
                        tie_rank=3,
                        created_at=now,
                    ))
            elif idle_decision.track_id and self.manifest.has(idle_decision.track_id):
                track = self.manifest.get(idle_decision.track_id)
                candidates.append(Candidate(
                    track_id=idle_decision.track_id,
                    priority=track.priority,
                    source=idle_decision.kind,
                    kind="idle",
                    one_cycle=idle_decision.kind in ("autonomous", "peek"),
                    decision=idle_decision,
                    tie_rank=3,
                    created_at=now,
                ))
        # 5) default idle fallback (also covers a busy host without a host track)
        if self.manifest.has(IDLE_BASE) and not any(c.track_id == IDLE_BASE for c in candidates):
            track = self.manifest.get(IDLE_BASE)
            candidates.append(Candidate(
                track_id=IDLE_BASE,
                priority=track.priority,
                source="fallback",
                kind="fallback",
                one_cycle=False,
                tie_rank=4,
                created_at=now,
            ))

        candidates.sort(key=lambda c: (-c.priority, c.tie_rank, c.created_at, c.order))
        return candidates

    def _start_track(
        self,
        track_id: str,
        now: float,
        *,
        source: str,
        one_cycle: bool = False,
        decision: SchedulerDecision | None = None,
        request: PendingRequest | None = None,
        routine_next: tuple[str, ...] = (),
    ) -> None:
        track = self.manifest.get(track_id)
        if request is not None and request in self.pending:
            self.pending.remove(request)
        self.current_id = track_id
        self.current_started = now
        self.current_source = source
        self.current_one_cycle = one_cycle
        self._activity_queue = [rid for rid in routine_next if self.manifest.has(rid)]
        segs = self._phase_segments(track)
        if segs:
            self.current_phase = "enter" if int(segs["enter"]["frames"]) > 0 else "loop"
            self.current_phase_started = now
        else:
            self.current_phase = None
            self.current_phase_started = now
        self._loop_exit_wait = None
        self._transition_wait = None
        self._drag_bridge = None
        if track_id == "sleep_breathe":
            self.sleeping = True
        elif source in ("host", "user") and track_id != "sleep_breathe":
            self.sleeping = False
        if decision is not None:
            self.scheduler.consume_decision(now, decision)
        # Local action tracks already contain their own expression in every
        # frame. Never overlay a second full-body emotion sprite on top of
        # them; emotions are only driven by the host (see _apply_host_fields)
        # or by a later reaction, and always replace the base track as a
        # complete sequence.
        self._maybe_local_bubble(track_id, now, force=source == "user")
        if track_id == "appear":
            self._maybe_local_bubble("appear", now, force=False)

    def _apply_winner(self, best: Candidate | None, now: float) -> None:
        if best is None:
            return
        current_track = self._current_track()
        if current_track is None:
            self._start_track(
                best.track_id,
                now,
                source=best.source,
                one_cycle=best.one_cycle,
                decision=best.decision,
                request=best.request,
                routine_next=best.routine_next,
            )
            return
        if best.track_id == self.current_id:
            return
        if self.current_source == "bridge":
            # A custom bridge clip (transition/wave/etc.) plays once to its end;
            # the latest candidate wins on the tick after it finishes.
            return
        if best.force:
            self._start_track(
                best.track_id,
                now,
                source=best.source,
                one_cycle=best.one_cycle,
                decision=best.decision,
                request=best.request,
                routine_next=best.routine_next,
            )
            return
        if not current_track.interruptible:
            return
        should_switch = best.priority > current_track.priority
        if not should_switch and best.kind == "host" and self.current_source == "host":
            # host state is authoritative for its own track, even when the old
            # and new host tracks share a priority (thinking -> writing).
            if self.current_id in HOST_PERSISTENT and best.track_id != self.current_id:
                should_switch = True
        if (
            not should_switch
            and self.current_source == "host"
            and self.current_id in HOST_PERSISTENT
            and best.track_id != self.current_id
        ):
            # A host session may also hand over to idle / environment / a
            # user request through a custom bridge or delay rule.
            effect_early = self.get_transition_effect(self.current_id, best.track_id)
            if effect_early["mode"] == "clip" or int(effect_early.get("delayMs", 0)) > 0:
                should_switch = True
        if not should_switch and best.kind == "drag_hold":
            should_switch = best.priority > current_track.priority
        if not should_switch:
            return
        frm = self.current_id or ""
        effect = self.get_transition_effect(frm, best.track_id)
        mode = effect["mode"]
        phase_segs = self._phase_segments(current_track)
        if phase_segs is not None and best.kind == "host" and self._is_natural_exit(effect):
            # A phased host track finishes its own outro naturally; the
            # pending host state wins on the tick after it finishes.
            target_track = self.manifest.get(best.track_id)
            both_phased_host = (
                best.track_id in HOST_PERSISTENT
                and target_track is not None
                and self._phase_segments(target_track) is not None
                and effect.get("mode") != "wait"
            )
            if not both_phased_host:
                return
        if best.kind == "pending" and best.source == "user":
            # Direct user interactions never wait for loops, delays or bridges.
            self._start_track(
                best.track_id,
                now,
                source=best.source,
                one_cycle=best.one_cycle,
                decision=best.decision,
                request=best.request,
                routine_next=best.routine_next,
            )
            return
        if (
            phase_segs is None
            and
            self.current_source == "host"
            and frm in GESTURE_LOOP_IDS
            and self._should_wait_host(frm, best.track_id)
            and not self._gesture_switch_safe(now, current_track)
        ):
            # Default natural handover: let the running raise-hand / typing /
            # writing gesture finish back at its neutral stance first.
            return
        key = (frm, best.track_id)
        if self._transition_wait is None or self._transition_wait.get("key") != key:
            self._transition_wait = {"key": key, "since": now}
        if mode == "wait" and not self._transition_wait_safe(now, current_track):
            return
        delay = max(0.0, float(effect.get("delayMs", 0))) / 1000.0
        if delay > 0 and now - float(self._transition_wait.get("since", now)) < delay:
            return
        if mode == "clip":
            bridge = str(effect.get("bridge") or "")
            if bridge and bridge not in (frm, best.track_id) and self.manifest.has(bridge):
                self._start_track(bridge, now, source="bridge", one_cycle=True)
                return
        self._start_track(
            best.track_id,
            now,
            source=best.source,
            one_cycle=best.one_cycle,
            decision=best.decision,
            request=best.request,
            routine_next=best.routine_next,
        )

    def _overlay(self, now: float, base_id: str) -> tuple[Track | None, int | None, str | None]:
        """Retained for API compatibility: there is no full-sprite overlay layer.

        Expression, blinking and sleeping effects are baked into the complete
        frame sequences themselves.  Returning None guarantees the renderer
        never stacks two independent full-body sprites (the old double-edge
        artifact).
        """
        return None, None, None

    # ----------------------------------------------------------------- update
    def update(
        self,
        now: float,
        host_state: dict[str, Any] | None = None,
        environment: dict[str, Any] | None = None,
    ) -> FrameSnapshot:
        self.reload_transition_policy()
        if self._idle_since is None:
            self._idle_since = now
            self.scheduler.reset_idle_clock(now)

        host = self._sanitize_host(host_state, now)
        host_track = host["hostTrack"]
        if not self._started and self.current_id is None and not host.get("stale"):
            # first update without explicit on_start: do not force an appear
            # transition in headless/unit usage; just mark started.
            self._started = True

        if host_track != self._last_host_track:
            self._last_host_track = host_track
            self._suppressed_host.clear()
            if (
                not self._disappearing
                and self.anim.get("transitionOnSwitch", False)
                and host_track in TRANSITION_TARGETS
                and self.manifest.has("transition")
            ):
                self._enqueue(
                    "transition",
                    now,
                    source="system",
                    priority=self.manifest.get("transition").priority,
                    ttl=1.8,
                )

        self._apply_host_fields(host, now)

        host_busy = bool(
            host.get("sessionActive")
            or (host.get("userTyping") and self.anim.get("typingSuppress", True))
            or host_track in {"thinking", "working_type", "working_tool", "working_browser", "writing", "waiting_input", "celebrate", "error_curl"}
        )
        if host_busy:
            self._reset_idle(now)
            self.sleeping = False

        if self.current_id:
            self._advance_phases(now, self.manifest.get(self.current_id))
            if self._advance_drag_bridge(now):
                # Early released lift finished falling back to the start pose.
                self._finish_current(now, "drag_hold", "drag_dropped_early")
            else:
                finished_id, reason = self._check_current_finished(now, host, environment)
                if finished_id:
                    self._finish_current(now, finished_id, reason)

        candidates = self._build_candidates(now, host, environment, host_busy)
        best = candidates[0] if candidates else None
        self._apply_winner(best, now)

        # Fallback: guarantee a base track exists even if the manifest is odd.
        if self.current_id is None:
            if self.manifest.has(IDLE_BASE):
                self.current_id = IDLE_BASE
                self.current_started = now
                self.current_source = "fallback"
                self.current_one_cycle = False
            else:
                first = next(iter(self.manifest.tracks.values()))
                self.current_id = first.id
                self.current_started = now
                self.current_source = "fallback"

        base_track = self.manifest.get(self.current_id)
        base_elapsed = now - self.current_started
        base_source = self.current_source
        base_segs = self._phase_segments(base_track)
        base_phase = (self.current_phase or "loop") if base_segs else ""
        if base_segs:
            base_frame = self._phased_frame(base_track, base_segs, now)
        else:
            base_frame = self._frame_index(
                base_track,
                base_elapsed,
                loop=base_track.loop and not self.current_one_cycle,
            )
        overlay_track, overlay_frame, overlay_state = self._overlay(now, base_track.id)

        # E_emotion tracks are full-body performance sequences (16 frames):
        # while an emotion is active it replaces the base slot for one cycle,
        # then the underlying state machine (which kept running) resumes.
        if self._emotion_track:
            if now < self._emotion_until:
                emo = self.manifest.get(self._emotion_track)
                if emo is not None:
                    base_track = emo
                    base_elapsed = now - self._emotion_started
                    base_source = "emotion"
                    base_phase = ""
                    base_frame = self._frame_index(emo, base_elapsed, loop=False)
                    overlay_track, overlay_frame, overlay_state = None, None, None
            else:
                self._emotion_track = None
                self._emotion_until = 0.0

        if self._bubble_text and now >= self._bubble_until:
            self._bubble_text = None
            self._bubble_until = 0.0

        return FrameSnapshot(
            base_track=base_track,
            base_frame=base_frame,
            overlay_track=overlay_track,
            overlay_frame=overlay_frame,
            bubble=self._bubble_text,
            sleeping=self.sleeping,
            state=base_track.id,
            overlay_state=overlay_state,
            base_source=base_source,
            base_elapsed=base_elapsed,
            pending_requests=len(self.pending),
            emotion=self._emotion_track,
            base_phase=base_phase,
        )

    # ---------------------------------------------------------- debug helpers
    def debug_state(self, now: float) -> dict[str, Any]:
        return {
            "current": self.current_id,
            "source": self.current_source,
            "phase": self.current_phase,
            "elapsed": round(now - self.current_started, 3) if self.current_id else 0.0,
            "sleeping": self.sleeping,
            "dragging": self.dragging,
            "dragBridge": self._drag_bridge.get("kind") if self._drag_bridge else None,
            "pending": [r.track_id for r in self.pending],
            "bubble": self._bubble_text,
            "emotion": self._emotion_track,
            "nextAutonomousAt": self.scheduler.next_autonomous_at,
            "idleElapsed": round(now - (self._idle_since if self._idle_since is not None else now), 3),
        }
