"""Priority-based behavior and animation finite state machine (BehaviorFSM).

This module is strictly headless and must NEVER import PySide6 or any GUI library.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import datetime, time
from enum import StrEnum
import logging
from typing import Any

from ai_pet.core.event_bus import (
    AlertPayload,
    DndChangedPayload,
    EventBus,
    EventName,
    RequestStatePayload,
    RoamStepPayload,
    StateChangedPayload,
    StatsUpdatedPayload,
    TodosUpdatedPayload,
)

logger = logging.getLogger(__name__)


class PetState(StrEnum):
    """Core behavioral states of the desktop pet (SDD §4.1)."""

    IDLE = "idle"
    WALK = "walk"
    SLEEPING = "sleeping"
    STUDYING = "studying"
    HAPPY = "happy"
    EATING = "eating"
    THINKING = "thinking"
    WORKING = "working"
    SPEAKING = "speaking"
    ALERT = "alert"
    DRAGGING = "dragging"


STATE_PRIORITY: dict[PetState, int] = {
    PetState.DRAGGING: 100,
    PetState.ALERT: 80,
    PetState.WORKING: 60,
    PetState.THINKING: 60,
    PetState.SPEAKING: 40,
    PetState.HAPPY: 40,
    PetState.EATING: 40,
    PetState.STUDYING: 25,
    PetState.SLEEPING: 20,
    PetState.WALK: 10,
    PetState.IDLE: 0,
}

_SAME_TIER_TRANSITIONS: frozenset[tuple[PetState, PetState]] = frozenset(
    {
        (PetState.THINKING, PetState.WORKING),
        (PetState.WORKING, PetState.THINKING),
        (PetState.SPEAKING, PetState.HAPPY),
        (PetState.HAPPY, PetState.SPEAKING),
        (PetState.EATING, PetState.HAPPY),
        (PetState.HAPPY, PetState.EATING),
        (PetState.EATING, PetState.SPEAKING),
        (PetState.SPEAKING, PetState.EATING),
        (PetState.IDLE, PetState.WALK),
        (PetState.WALK, PetState.IDLE),
    }
)


def _parse_hhmm(value: str) -> time:
    parts = value.strip().split(":")
    if len(parts) != 2:
        raise ValueError(f"Expected HH:MM time string, got {value!r}")
    hour, minute = int(parts[0]), int(parts[1])
    return time(hour=hour, minute=minute)


def is_time_in_quiet_hours(
    quiet_hours: Sequence[str],
    now: datetime | None = None,
) -> bool:
    """Return True if `now` (or current local time) falls within `[start, end)` quiet hours."""
    if len(quiet_hours) != 2:
        return False
    quiet_start = _parse_hhmm(quiet_hours[0])
    quiet_end = _parse_hhmm(quiet_hours[1])
    if quiet_start == quiet_end:
        return False
    ref = now if now is not None else datetime.now()
    current_t = ref.time()
    if quiet_start < quiet_end:
        return quiet_start <= current_t < quiet_end
    # Cross-midnight range (e.g. 23:30 .. 07:00)
    return current_t >= quiet_start or current_t < quiet_end


class BehaviorFSM:
    """Priority finite state machine governing Shiba behavior and animations."""

    _ROAM_SPEED_PX_PER_S: float = 60.0

    def __init__(
        self,
        event_bus: EventBus,
        *,
        enable_roaming: bool = True,
        quiet_hours: tuple[str, str] | Sequence[str] = ("00:30", "07:30"),
        roam_interval_s: float = 12.0,
        walk_duration_s: float = 4.0,
        happy_duration_s: float = 3.0,
        eating_duration_s: float = 3.5,
    ) -> None:
        if len(quiet_hours) != 2:
            raise ValueError("quiet_hours must contain exactly 2 [start, end] HH:MM entries")

        self._event_bus = event_bus
        self._state: PetState = PetState.IDLE
        self._is_tired: bool = False
        self._enable_roaming: bool = enable_roaming
        self._quiet_start: time = _parse_hhmm(quiet_hours[0])
        self._quiet_end: time = _parse_hhmm(quiet_hours[1])
        self._quiet_hours: tuple[str, str] = (str(quiet_hours[0]), str(quiet_hours[1]))
        self._roam_interval_s: float = max(0.1, float(roam_interval_s))
        self._walk_duration_s: float = max(0.1, float(walk_duration_s))
        self._happy_duration_s: float = max(0.1, float(happy_duration_s))
        self._eating_duration_s: float = max(0.1, float(eating_duration_s))

        self._state_remaining_s: float | None = None
        self._roam_elapsed_s: float = 0.0
        self._roam_px_remainder: float = 0.0
        self._facing_right: bool = True
        self._dnd_enabled: bool = False
        self._studying_active: bool = False
        self._last_now: datetime | None = None

    def reconfigure(
        self,
        *,
        enable_roaming: bool | None = None,
        quiet_hours: tuple[str, str] | Sequence[str] | None = None,
    ) -> None:
        """Apply updated roaming and quiet_hours settings at runtime."""
        if enable_roaming is not None:
            self._enable_roaming = bool(enable_roaming)
        if quiet_hours is not None and len(quiet_hours) == 2:
            self._quiet_start = _parse_hhmm(quiet_hours[0])
            self._quiet_end = _parse_hhmm(quiet_hours[1])
            self._quiet_hours = (str(quiet_hours[0]), str(quiet_hours[1]))

    @property
    def state(self) -> PetState:
        return self._state

    @property
    def is_tired(self) -> bool:
        return self._is_tired

    @property
    def dnd_enabled(self) -> bool:
        return self._dnd_enabled

    @property
    def studying_active(self) -> bool:
        """Whether an active Pomodoro session keeps Marshmallow in STUDYING baseline."""
        return self._studying_active

    @property
    def facing_right(self) -> bool:
        return self._facing_right

    @property
    def effective_visual_state(self) -> str:
        if self._is_tired and self._state in (PetState.IDLE, PetState.WALK):
            return "tired"
        return self._state.value

    def is_in_quiet_hours(self, now: datetime | None = None) -> bool:
        """Return True if `now` (or current local time) falls within quiet_hours."""
        return is_time_in_quiet_hours(self._quiet_hours, now=now)

    def can_transition(self, target: PetState, *, force: bool = False) -> bool:
        """Check whether transitioning from current state to `target` is permitted.

        1. `force=True` -> always True.
        2. `target == current` -> True (refreshes duration if applicable).
        3. `current == DRAGGING` -> False (must call `release_state(PetState.DRAGGING)`).
        4. Same-tier transitions allowed: THINKING <-> WORKING, SPEAKING <-> HAPPY <-> EATING, IDLE <-> WALK.
        5. Otherwise allowed iff `STATE_PRIORITY[target] > STATE_PRIORITY[current]`.
        """
        target_state = PetState(target)
        if force:
            return True
        if target_state == self._state:
            return True
        if self._state == PetState.DRAGGING:
            return False
        if (self._state, target_state) in _SAME_TIER_TRANSITIONS:
            return True
        return STATE_PRIORITY[target_state] > STATE_PRIORITY[self._state]

    def _default_duration_for(self, target: PetState) -> float | None:
        if target == PetState.HAPPY:
            return self._happy_duration_s
        if target == PetState.EATING:
            return self._eating_duration_s
        if target == PetState.WALK:
            return self._walk_duration_s
        return None

    async def request_state(
        self,
        target: PetState,
        *,
        reason: str = "",
        duration_s: float | None = None,
        force: bool = False,
    ) -> bool:
        """Attempt state transition. Emits EventName.STATE_CHANGED on state change.

        Defaults `duration_s` to `happy_duration_s` (3.0s) when entering HAPPY if omitted.
        Ignores `duration_s` when `target` is DRAGGING (must be released explicitly).
        """
        target_state = PetState(target)
        if not self.can_transition(target_state, force=force):
            return False

        if target_state == PetState.DRAGGING:
            resolved_duration: float | None = None
        else:
            resolved_duration = (
                duration_s if duration_s is not None else self._default_duration_for(target_state)
            )
            if resolved_duration is not None:
                resolved_duration = max(0.0, float(resolved_duration))

        if target_state == self._state:
            if target_state == PetState.DRAGGING:
                self._state_remaining_s = None
            elif resolved_duration is not None:
                self._state_remaining_s = resolved_duration
            return True

        previous = self._state
        self._state = target_state
        self._state_remaining_s = resolved_duration
        self._roam_elapsed_s = 0.0
        self._roam_px_remainder = 0.0

        await self._event_bus.publish(
            EventName.STATE_CHANGED,
            StateChangedPayload(
                previous_state=previous.value,
                current_state=target_state.value,
                reason=reason,
                effective_visual_state=self.effective_visual_state,
                is_tired=self._is_tired,
            ),
        )
        return True

    def _resolve_rest_state(self, ref_now: datetime | None = None) -> PetState:
        """Determine the resting baseline state: STUDYING (Pomodoro) > SLEEPING (quiet_hours) > IDLE."""
        if self._studying_active:
            return PetState.STUDYING
        if self.is_in_quiet_hours(ref_now):
            return PetState.SLEEPING
        return PetState.IDLE

    async def set_studying_active(
        self,
        active: bool,
        *,
        reason: str = "pomodoro",
        now: datetime | None = None,
    ) -> None:
        """Enable or disable Pomodoro study baseline without interrupting higher-priority states."""
        next_active = bool(active)
        self._studying_active = next_active
        if next_active:
            if self._state in (PetState.IDLE, PetState.WALK, PetState.SLEEPING):
                await self.request_state(PetState.STUDYING, reason=reason, duration_s=None)
        else:
            if self._state == PetState.STUDYING:
                await self.release_state(PetState.STUDYING, reason=reason, now=now)

    async def release_state(
        self,
        expected_state: PetState,
        *,
        reason: str = "released",
        now: datetime | None = None,
    ) -> bool:
        """Release active state (e.g., DRAGGING or ALERT) if `state == expected_state`.

        Transitions to STUDYING (if Pomodoro active), SLEEPING (if quiet_hours), or IDLE.
        """
        expected = PetState(expected_state)
        if self._state != expected:
            return False

        ref_now = now if now is not None else self._last_now
        if expected == PetState.SLEEPING:
            fallback = PetState.STUDYING if self._studying_active else PetState.IDLE
        elif expected == PetState.STUDYING:
            fallback = PetState.SLEEPING if self.is_in_quiet_hours(ref_now) else PetState.IDLE
        else:
            fallback = self._resolve_rest_state(ref_now)

        return await self.request_state(fallback, reason=reason, force=True)

    async def set_tired(self, tired: bool) -> None:
        """Set tired visual flag; emits STATE_CHANGED if effective_visual_state changes."""
        prev_visual = self.effective_visual_state
        self._is_tired = bool(tired)
        new_visual = self.effective_visual_state
        if new_visual != prev_visual:
            await self._event_bus.publish(
                EventName.STATE_CHANGED,
                StateChangedPayload(
                    previous_state=self._state.value,
                    current_state=self._state.value,
                    reason="tired_changed",
                    effective_visual_state=new_visual,
                    is_tired=self._is_tired,
                ),
            )

    async def set_dnd(self, enabled: bool) -> None:
        """Update Do-Not-Disturb flag on the FSM."""
        self._dnd_enabled = bool(enabled)

    async def tick(self, dt_s: float, *, now: datetime | None = None) -> None:
        """Advance state timers and autonomous behavior:

        1. Decrement timed state duration (HAPPY / WALK / timed ALERT, never DRAGGING);
           on expiry -> SLEEPING (if in quiet_hours) else IDLE.
        2. Check quiet_hours: if inside quiet hours and state in (IDLE, WALK), transition to SLEEPING.
        3. If enable_roaming and state == IDLE: accumulate roam timer; on roam_interval_s
           transition to WALK for walk_duration_s.
        4. If state == WALK: emit EventName.ROAM_STEP(dx=..., dy=0, facing_right=...).
        """
        dt = max(0.0, float(dt_s))
        if now is not None:
            self._last_now = now
        ref_now = now if now is not None else datetime.now()

        expired_this_tick = False
        # 1. Timed state expiration (DRAGGING never auto-expires)
        if (
            self._state != PetState.DRAGGING
            and self._state_remaining_s is not None
            and dt > 0.0
        ):
            self._state_remaining_s -= dt
            if self._state_remaining_s <= 0.0:
                expired_state = self._state
                self._state_remaining_s = None
                expired_this_tick = True
                if expired_state == PetState.WALK:
                    # Flip direction after completing a walk bout so the pet roams back and forth.
                    self._facing_right = not self._facing_right
                fallback = self._resolve_rest_state(ref_now)
                fallback_reason = (
                    "pomodoro_studying"
                    if fallback == PetState.STUDYING
                    else ("quiet_hours" if fallback == PetState.SLEEPING else "duration_expired")
                )
                await self.request_state(
                    fallback,
                    reason=fallback_reason,
                    force=True,
                )

        # 2. Active Pomodoro baseline or quiet-hours sleep trigger
        if self._studying_active and self._state in (PetState.IDLE, PetState.WALK, PetState.SLEEPING):
            await self.request_state(PetState.STUDYING, reason="pomodoro_studying", duration_s=None)
        elif self.is_in_quiet_hours(ref_now) and self._state in (PetState.IDLE, PetState.WALK):
            await self.request_state(PetState.SLEEPING, reason="quiet_hours")

        # 3. Autonomous roaming timer
        entered_walk_this_tick = False
        if (
            self._enable_roaming
            and self._state == PetState.IDLE
            and dt > 0.0
            and not expired_this_tick
        ):
            self._roam_elapsed_s += dt
            if self._roam_elapsed_s >= self._roam_interval_s:
                self._roam_elapsed_s = 0.0
                entered_walk_this_tick = await self.request_state(
                    PetState.WALK,
                    reason="roam",
                    duration_s=self._walk_duration_s,
                )

        # 4. Roaming movement step emission
        if self._state == PetState.WALK and dt > 0.0 and not entered_walk_this_tick:
            distance = self._ROAM_SPEED_PX_PER_S * dt + self._roam_px_remainder
            step_px = int(distance)
            self._roam_px_remainder = distance - step_px
            if step_px > 0:
                dx = step_px if self._facing_right else -step_px
                await self._event_bus.publish(
                    EventName.ROAM_STEP,
                    RoamStepPayload(dx=dx, dy=0, facing_right=self._facing_right),
                )

    def register_handlers(self) -> list[Callable[[], None]]:
        """Subscribe FSM event handlers on the EventBus and return unsubscribe callbacks."""

        async def _on_request_state(payload: Any) -> None:
            if not isinstance(payload, RequestStatePayload):
                logger.warning("Ignoring invalid REQUEST_STATE payload: %r", payload)
                return
            try:
                target = PetState(payload.state)
            except ValueError:
                logger.warning("Ignoring unknown requested state: %r", payload.state)
                return
            await self.request_state(
                target,
                reason=payload.reason,
                duration_s=payload.duration_s,
                force=payload.force,
            )

        async def _on_drag_started(_payload: Any) -> None:
            await self.request_state(PetState.DRAGGING, reason="drag_started")

        async def _on_drag_ended(_payload: Any) -> None:
            await self.release_state(PetState.DRAGGING, reason="drag_ended")

        async def _on_pet_petted(_payload: Any) -> None:
            if self._studying_active:
                logger.debug("Ignoring PET_PETTED while Pomodoro focus mode is active")
                return
            await self.request_state(PetState.HAPPY, reason="pet_petted")

        async def _on_feed_pet(_payload: Any) -> None:
            if self._studying_active:
                logger.debug("Ignoring FEED_PET while Pomodoro focus mode is active")
                return
            await self.request_state(PetState.EATING, reason="feed_pet", duration_s=3.5)

        async def _on_nap_requested(_payload: Any) -> None:
            await self.request_state(PetState.SLEEPING, reason="nap_requested")

        async def _on_wake_requested(_payload: Any) -> None:
            await self.release_state(PetState.SLEEPING, reason="wake_requested")

        async def _on_alert(payload: Any) -> None:
            if self._dnd_enabled:
                logger.debug("Suppressing ALERT transition due to active DND mode")
                return
            source = payload.source if isinstance(payload, AlertPayload) else str(getattr(payload, "source", ""))
            if self._studying_active and source != "pomodoro":
                logger.debug("Suppressing non-pomodoro ALERT (%s) during active Pomodoro", source)
                return
            duration_s = payload.duration_s if isinstance(payload, AlertPayload) else 8.0
            await self.request_state(PetState.ALERT, reason="alert", duration_s=duration_s)

        async def _on_alert_dismissed(_payload: Any) -> None:
            await self.release_state(PetState.ALERT, reason="alert_dismissed")

        async def _on_dnd_changed(payload: Any) -> None:
            if isinstance(payload, DndChangedPayload):
                await self.set_dnd(payload.enabled)

        async def _on_stats_updated(payload: Any) -> None:
            if isinstance(payload, StatsUpdatedPayload):
                await self.set_tired(payload.energy < 20)

        async def _on_show_reply(_payload: Any) -> None:
            if self._state in (PetState.THINKING, PetState.WORKING):
                await self.request_state(
                    PetState.SPEAKING,
                    reason="show_reply",
                    duration_s=3.5,
                    force=True,
                )

        async def _on_pomodoro_started(_payload: Any) -> None:
            await self.set_studying_active(True, reason="pomodoro_started")

        async def _on_pomodoro_completed(_payload: Any) -> None:
            await self.set_studying_active(False, reason="pomodoro_completed")

        async def _on_todos_updated(payload: Any) -> None:
            if isinstance(payload, TodosUpdatedPayload):
                items = payload.items
            elif hasattr(payload, "items"):
                items = getattr(payload, "items", ())
            else:
                return
            has_pending_pomodoro = any(
                getattr(item, "kind", "") == "pomodoro"
                and getattr(item, "status", "") == "pending"
                for item in items
            )
            if has_pending_pomodoro != self._studying_active:
                await self.set_studying_active(
                    has_pending_pomodoro,
                    reason="pomodoro_sync",
                )

        return [
            self._event_bus.subscribe(EventName.REQUEST_STATE, _on_request_state),
            self._event_bus.subscribe(EventName.DRAG_STARTED, _on_drag_started),
            self._event_bus.subscribe(EventName.DRAG_ENDED, _on_drag_ended),
            self._event_bus.subscribe(EventName.PET_PETTED, _on_pet_petted),
            self._event_bus.subscribe(EventName.FEED_PET, _on_feed_pet),
            self._event_bus.subscribe(EventName.NAP_REQUESTED, _on_nap_requested),
            self._event_bus.subscribe(EventName.WAKE_REQUESTED, _on_wake_requested),
            self._event_bus.subscribe(EventName.ALERT, _on_alert),
            self._event_bus.subscribe(EventName.ALERT_DISMISSED, _on_alert_dismissed),
            self._event_bus.subscribe(EventName.DND_CHANGED, _on_dnd_changed),
            self._event_bus.subscribe(EventName.STATS_UPDATED, _on_stats_updated),
            self._event_bus.subscribe(EventName.SHOW_REPLY, _on_show_reply),
            self._event_bus.subscribe(EventName.POMODORO_STARTED, _on_pomodoro_started),
            self._event_bus.subscribe(EventName.POMODORO_COMPLETED, _on_pomodoro_completed),
            self._event_bus.subscribe(EventName.TODOS_UPDATED, _on_todos_updated),
        ]


__all__ = [
    "BehaviorFSM",
    "PetState",
    "STATE_PRIORITY",
    "is_time_in_quiet_hours",
]
