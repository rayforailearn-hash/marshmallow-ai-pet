"""Nurturing stats engine, cooldowns, offline decay, leveling, and personality traits.

This module is strictly headless and must NEVER import PySide6 or any GUI library.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from datetime import date, datetime, timedelta
import logging
import math
from typing import Any

from ai_pet.core.event_bus import (
    DailySummaryPayload,
    EventBus,
    EventName,
    FeedPetPayload,
    LanguageChangedPayload,
    LevelUpPayload,
    PetPettedPayload,
    PomodoroPayload,
    ShowReplyPayload,
    StatsUpdatedPayload,
)
from ai_pet.storage.repositories import (
    ActivityLogRepository,
    PetProfile,
    PetProfileRepository,
    SettingsRepository,
)

logger = logging.getLogger(__name__)

_DECAY_TICK_SECONDS = 1800.0
_DECAY_ENERGY_STEP = 2
_DECAY_MOOD_STEP = 1
_DECAY_ENERGY_FLOOR = 20
_DECAY_MOOD_FLOOR = 30
_SETTING_LAST_PET_AT = "nurturing.last_pet_at"
_SETTING_LAST_FEED_AT = "nurturing.last_feed_at"

_SNACK_LABELS: dict[str, str] = {
    "cookie": "香酥小餅乾",
    "biscuit": "小餅乾",
    "bone": "小骨頭餅乾",
    "treat": "肉乾點心",
    "puffs": "小泡芙點心",
    "fish": "小魚乾",
}
_SNACK_LABELS_EN: dict[str, str] = {
    "cookie": "crispy cookie",
    "biscuit": "biscuit",
    "bone": "bone biscuit",
    "treat": "tasty treat",
    "puffs": "cream puffs",
    "fish": "dried fish snack",
}


def xp_for_next_level(level: int) -> int:
    """XP threshold required to advance from `level` to `level + 1` (SDD §4.2)."""
    return math.floor(100 * (max(1, level) ** 1.3))


def compute_milestones(profile: PetProfile) -> tuple[str, str, tuple[str, ...]]:
    """Compute bilingual milestone title and earned trait/affinity badges for `profile`."""
    level = max(1, int(profile.level))
    if level >= 12:
        title_zh, title_en = "傳說棉花糖大師", "Legendary Marshmallow Master"
    elif level >= 8:
        title_zh, title_en = "全能毛球小幫手", "All-Round Fluffy Pro"
    elif level >= 5:
        title_zh, title_en = "貼心書桌守護者", "Loyal Desk Guardian"
    elif level >= 3:
        title_zh, title_en = "桌邊元氣跟班", "Cheerful Desk Buddy"
    else:
        title_zh, title_en = "軟綿小奶球", "Fluffy Cloud Pup"

    badges: list[str] = []
    if profile.trait_coder >= 3:
        badges.append("coder")
    if profile.trait_scholar >= 3:
        badges.append("scholar")
    if profile.trait_organizer >= 3:
        badges.append("organizer")
    if profile.affinity >= 30:
        badges.append("affinity")
    if level >= 5:
        badges.append("veteran")

    return title_zh, title_en, tuple(badges)


def _now() -> datetime:
    return datetime.now()


def _clamp(value: int, low: int = 0, high: int = 100) -> int:
    return max(low, min(high, int(value)))


def _elapsed_seconds(start: datetime, end: datetime) -> float:
    """Compute `(end - start).total_seconds()` safely even across naive/aware datetimes."""
    if (start.tzinfo is None) == (end.tzinfo is None):
        return (end - start).total_seconds()
    norm_start = (
        start.astimezone().replace(tzinfo=None) if start.tzinfo is not None else start
    )
    norm_end = end.astimezone().replace(tzinfo=None) if end.tzinfo is not None else end
    return (norm_end - norm_start).total_seconds()


def _compute_total_xp(level: int, current_xp: int) -> int:
    prior_xp = sum(xp_for_next_level(lv) for lv in range(1, max(1, level)))
    return prior_xp + max(0, current_xp)


class NurturingEngine:
    """Manages Shiba stats (energy, mood, affinity, level, XP, traits) and persistence."""

    def __init__(
        self,
        profile_repo: PetProfileRepository,
        activity_repo: ActivityLogRepository,
        event_bus: EventBus,
        *,
        pet_name: str = "棉花糖",
        species: str = "pomeranian",
        pet_cooldown_s: float = 180.0,
        feed_cooldown_s: float = 1800.0,
        settings_repo: SettingsRepository | None = None,
    ) -> None:
        self._profile_repo = profile_repo
        self._activity_repo = activity_repo
        self._event_bus = event_bus
        self._settings_repo = settings_repo
        self._pet_cooldown_s = max(0.0, float(pet_cooldown_s))
        self._feed_cooldown_s = max(0.0, float(feed_cooldown_s))
        self._profile: PetProfile = self._profile_repo.get_or_create(
            name=pet_name,
            species=species,
        )
        if self._profile.species != species:
            self._profile.species = species
            self._profile.name = pet_name
            self._profile_repo.save(self._profile)
        elif pet_name.strip() and self._profile.name != pet_name.strip():
            self._profile.name = pet_name.strip()
            self._profile_repo.save(self._profile)
        self._last_pet_at: datetime | None = self._load_saved_timestamp(_SETTING_LAST_PET_AT)
        self._last_feed_at: datetime | None = self._load_saved_timestamp(_SETTING_LAST_FEED_AT)
        self._language: str = "zh_TW"

    def set_language(self, language: str) -> str:
        """Switch built-in petting/feeding bubble replies between `'zh_TW'` and `'en'`."""
        self._language = "en" if str(language or "").strip().lower().startswith("en") else "zh_TW"
        return self._language

    def _load_saved_timestamp(self, key: str) -> datetime | None:
        if self._settings_repo is None:
            return None
        raw = self._settings_repo.get(key)
        if not raw:
            return None
        try:
            return datetime.fromisoformat(raw)
        except ValueError:
            logger.debug("Ignoring invalid persisted timestamp for %s: %r", key, raw)
            return None

    def _save_timestamp(self, key: str, value: datetime) -> None:
        if self._settings_repo is None:
            return
        try:
            self._settings_repo.set(key, value.isoformat())
        except Exception:
            logger.debug("Failed persisting cooldown timestamp %s", key, exc_info=True)

    def sync_profile_identity(
        self,
        name: str,
        species: str | None = None,
    ) -> PetProfile:
        """Synchronize updated pet name / species into SQLite and in-memory profile."""
        changed = False
        cleaned_name = name.strip()
        if cleaned_name and self._profile.name != cleaned_name:
            self._profile.name = cleaned_name
            changed = True
        if species is not None:
            cleaned_species = species.strip()
            if cleaned_species and self._profile.species != cleaned_species:
                self._profile.species = cleaned_species
                changed = True
        if changed:
            self._profile_repo.save(self._profile)
        return self._profile

    @property
    def profile(self) -> PetProfile:
        """Current in-memory PetProfile synchronized with SQLite."""
        return self._profile

    def _apply_deltas_and_persist(
        self,
        *,
        event_type: str,
        detail: str = "",
        energy_delta: int = 0,
        mood_delta: int = 0,
        xp_delta: int = 0,
        affinity_delta: int = 0,
        traits: Sequence[str] = (),
        organizer_bonus: int = 0,
    ) -> tuple[bool, int, int, int]:
        """Apply stat deltas, clamp bounds, resolve level-ups, save DB, and log activity.

        Returns `(leveled_up, actual_xp_delta, actual_mood_delta, actual_energy_delta)`.
        """
        old_energy = self._profile.energy
        old_mood = self._profile.mood
        old_level = self._profile.level

        self._profile.energy = _clamp(old_energy + energy_delta, 0, 100)
        self._profile.mood = _clamp(old_mood + mood_delta, 0, 100)
        self._profile.affinity = max(0, self._profile.affinity + affinity_delta)
        actual_xp = max(0, int(xp_delta))
        self._profile.xp = max(0, self._profile.xp + actual_xp)

        for raw_trait in traits:
            trait = str(raw_trait).strip().lower()
            if trait == "coder":
                self._profile.trait_coder += 1
            elif trait == "scholar":
                self._profile.trait_scholar += 1
            elif trait == "organizer":
                self._profile.trait_organizer += 1

        if organizer_bonus > 0:
            self._profile.trait_organizer += int(organizer_bonus)

        leveled_up = False
        while self._profile.xp >= xp_for_next_level(self._profile.level):
            self._profile.xp -= xp_for_next_level(self._profile.level)
            self._profile.level += 1
            leveled_up = True

        actual_energy_delta = self._profile.energy - old_energy
        actual_mood_delta = self._profile.mood - old_mood

        self._profile_repo.save(self._profile)
        self._activity_repo.add(
            event_type=event_type,
            detail=detail,
            xp_delta=actual_xp,
            mood_delta=actual_mood_delta,
            energy_delta=actual_energy_delta,
        )
        if leveled_up:
            self._activity_repo.add(
                event_type="level_up",
                detail=f"Lv.{old_level}->Lv.{self._profile.level}",
                xp_delta=0,
                mood_delta=0,
                energy_delta=0,
            )

        return leveled_up, actual_xp, actual_mood_delta, actual_energy_delta

    async def _publish_progression_events(
        self,
        *,
        leveled_up: bool,
        xp_delta: int,
        mood_delta: int,
        energy_delta: int,
    ) -> None:
        if leveled_up:
            await self._event_bus.publish(
                EventName.LEVEL_UP,
                LevelUpPayload(
                    new_level=self._profile.level,
                    total_xp=_compute_total_xp(self._profile.level, self._profile.xp),
                ),
            )
        await self.emit_stats(
            leveled_up=leveled_up,
            xp_delta=xp_delta,
            mood_delta=mood_delta,
            energy_delta=energy_delta,
        )
        await self.emit_daily_summary()

    def apply_offline_decay(self, now: datetime | None = None) -> PetProfile:
        """Apply elapsed 30-minute decay ticks since `last_tick_at` with floor protection.

        Every 30 minutes: energy `-2`, mood `-1`.
        Floor protection: decay never pushes energy below 20 or mood below 30
        (and never artificially raises values that are already below those floors).
        """
        ref_now = now if now is not None else _now()
        elapsed_s = _elapsed_seconds(self._profile.last_tick_at, ref_now)
        ticks = int(elapsed_s // _DECAY_TICK_SECONDS)
        if ticks <= 0:
            return self._profile

        old_energy = self._profile.energy
        old_mood = self._profile.mood

        energy_floor = min(old_energy, _DECAY_ENERGY_FLOOR)
        mood_floor = min(old_mood, _DECAY_MOOD_FLOOR)

        self._profile.energy = _clamp(
            max(energy_floor, old_energy - _DECAY_ENERGY_STEP * ticks),
            0,
            100,
        )
        self._profile.mood = _clamp(
            max(mood_floor, old_mood - _DECAY_MOOD_STEP * ticks),
            0,
            100,
        )
        self._profile.last_tick_at = self._profile.last_tick_at + timedelta(
            seconds=ticks * _DECAY_TICK_SECONDS
        )
        self._profile_repo.save(self._profile)

        energy_delta = self._profile.energy - old_energy
        mood_delta = self._profile.mood - old_mood
        if energy_delta != 0 or mood_delta != 0:
            self._activity_repo.add(
                event_type="offline_decay",
                detail=f"ticks={ticks}",
                xp_delta=0,
                mood_delta=mood_delta,
                energy_delta=energy_delta,
            )

        return self._profile

    async def apply_decay_tick(self, now: datetime | None = None) -> PetProfile:
        """Apply one 30-minute online natural decay tick with floor protection."""
        ref_now = now if now is not None else _now()
        old_energy = self._profile.energy
        old_mood = self._profile.mood

        energy_floor = min(old_energy, _DECAY_ENERGY_FLOOR)
        mood_floor = min(old_mood, _DECAY_MOOD_FLOOR)

        self._profile.energy = _clamp(
            max(energy_floor, old_energy - _DECAY_ENERGY_STEP),
            0,
            100,
        )
        self._profile.mood = _clamp(
            max(mood_floor, old_mood - _DECAY_MOOD_STEP),
            0,
            100,
        )
        self._profile.last_tick_at = ref_now
        self._profile_repo.save(self._profile)

        energy_delta = self._profile.energy - old_energy
        mood_delta = self._profile.mood - old_mood
        if energy_delta != 0 or mood_delta != 0:
            self._activity_repo.add(
                event_type="decay_tick",
                detail="periodic_30m",
                xp_delta=0,
                mood_delta=mood_delta,
                energy_delta=energy_delta,
            )

        await self.emit_stats(
            leveled_up=False,
            xp_delta=0,
            mood_delta=mood_delta,
            energy_delta=energy_delta,
        )
        return self._profile

    async def pet(
        self,
        intensity: float = 1.0,
        *,
        now: datetime | None = None,
    ) -> tuple[bool, PetProfile]:
        """Pet the Shiba (3-minute cooldown). Ready -> mood +8, xp +5, affinity +2."""
        ref_now = now if now is not None else _now()
        if (
            self._last_pet_at is not None
            and _elapsed_seconds(self._last_pet_at, ref_now) < self._pet_cooldown_s
        ):
            cooldown_msg = (
                f"Hehe~ {self._profile.name} is still savoring those head pats! Pet me again in a little bit!"
                if self._language == "en"
                else f"呼呼～剛剛才被摸過頭呢，{self._profile.name}還在回味中，過一下再摸摸我吧！"
            )
            await self._event_bus.publish(
                EventName.SHOW_REPLY,
                ShowReplyPayload(
                    reply=cooldown_msg,
                    emotion="happy",
                    action="nod",
                    xp_delta=0,
                ),
            )
            return False, self._profile

        self._last_pet_at = ref_now
        self._save_timestamp(_SETTING_LAST_PET_AT, ref_now)
        leveled_up, xp_delta, mood_delta, energy_delta = self._apply_deltas_and_persist(
            event_type="pet",
            detail=f"intensity={float(intensity):.2f}",
            energy_delta=0,
            mood_delta=8,
            xp_delta=5,
            affinity_delta=2,
        )
        await self._publish_progression_events(
            leveled_up=leveled_up,
            xp_delta=xp_delta,
            mood_delta=mood_delta,
            energy_delta=energy_delta,
        )
        if leveled_up:
            reply_text = (
                f"Yay! Those head pats feel amazing—{self._profile.name} leveled up to Lv.{self._profile.level}!"
                if self._language == "en"
                else f"耶！被主人摸摸頭好幸福，{self._profile.name}升級到 Lv.{self._profile.level} 啦！"
            )
            emotion = "excited"
            action = "cheer"
        else:
            reply_text = (
                f"Hehe~ So cozy! {self._profile.name} loves your head pats!"
                if self._language == "en"
                else f"呼呼～好舒服！{self._profile.name}最喜歡主人摸摸頭了！"
            )
            emotion = "happy"
            action = "bounce"

        await self._event_bus.publish(
            EventName.SHOW_REPLY,
            ShowReplyPayload(
                reply=reply_text,
                emotion=emotion,
                action=action,
                xp_delta=xp_delta,
            ),
        )
        return True, self._profile

    async def feed(
        self,
        snack: str = "cookie",
        *,
        now: datetime | None = None,
    ) -> tuple[bool, PetProfile]:
        """Feed the pet a snack (30-minute cooldown). Ready -> energy +25, mood +10, xp +5, affinity +3."""
        ref_now = now if now is not None else _now()
        if (
            self._last_feed_at is not None
            and _elapsed_seconds(self._last_feed_at, ref_now) < self._feed_cooldown_s
        ):
            full_msg = (
                f"Hehe~ {self._profile.name}'s tummy is still full! Let's have snacks later!"
                if self._language == "en"
                else f"呼呼～{self._profile.name}小肚子還飽飽的，晚點再吃點心吧！"
            )
            await self._event_bus.publish(
                EventName.SHOW_REPLY,
                ShowReplyPayload(
                    reply=full_msg,
                    emotion="neutral",
                    action="none",
                    xp_delta=0,
                ),
            )
            return False, self._profile

        self._last_feed_at = ref_now
        self._save_timestamp(_SETTING_LAST_FEED_AT, ref_now)
        snack_key = str(snack).strip() or "cookie"
        snack_map = _SNACK_LABELS_EN if self._language == "en" else _SNACK_LABELS
        snack_label = snack_map.get(snack_key.lower(), snack_key)
        leveled_up, xp_delta, mood_delta, energy_delta = self._apply_deltas_and_persist(
            event_type="feed",
            detail=f"snack={snack_key}",
            energy_delta=25,
            mood_delta=10,
            xp_delta=5,
            affinity_delta=3,
        )
        await self._publish_progression_events(
            leveled_up=leveled_up,
            xp_delta=xp_delta,
            mood_delta=mood_delta,
            energy_delta=energy_delta,
        )
        if leveled_up:
            reply_text = (
                f"Crunch crunch~ That {snack_label} was delicious! {self._profile.name} leveled up to Lv.{self._profile.level}!"
                if self._language == "en"
                else f"喀滋喀滋～{snack_label}超好吃！{self._profile.name}元氣滿滿升級到 Lv.{self._profile.level} 啦！"
            )
            emotion = "excited"
        else:
            reply_text = (
                f"Crunch crunch~ Thank you for the {snack_label}! {self._profile.name} feels so energized!"
                if self._language == "en"
                else f"喀滋喀滋～謝謝主人的{snack_label}！{self._profile.name}體力恢復好多喔！"
            )
            emotion = "happy"

        await self._event_bus.publish(
            EventName.SHOW_REPLY,
            ShowReplyPayload(
                reply=reply_text,
                emotion=emotion,
                action="eat",
                xp_delta=xp_delta,
            ),
        )
        return True, self._profile

    async def apply_ai_chat_reward(self, detail: str = "chat") -> tuple[PetProfile, int]:
        """Apply nurturing changes for a normal AI chat turn (energy -2, mood +2, xp +8, affinity +2)."""
        leveled_up, xp_delta, mood_delta, energy_delta = self._apply_deltas_and_persist(
            event_type="ai_chat",
            detail=detail,
            energy_delta=-2,
            mood_delta=2,
            xp_delta=8,
            affinity_delta=2,
        )
        await self._publish_progression_events(
            leveled_up=leveled_up,
            xp_delta=xp_delta,
            mood_delta=mood_delta,
            energy_delta=energy_delta,
        )
        return self._profile, xp_delta

    async def apply_tool_reward(
        self,
        traits: Sequence[str] = (),
        detail: str = "tool_use",
    ) -> tuple[PetProfile, int]:
        """Apply nurturing reward for local tool usage (energy -4, mood +3, xp +15, affinity +3)."""
        leveled_up, xp_delta, mood_delta, energy_delta = self._apply_deltas_and_persist(
            event_type="tool_use",
            detail=detail,
            energy_delta=-4,
            mood_delta=3,
            xp_delta=15,
            affinity_delta=3,
            traits=traits,
        )
        await self._publish_progression_events(
            leveled_up=leveled_up,
            xp_delta=xp_delta,
            mood_delta=mood_delta,
            energy_delta=energy_delta,
        )
        return self._profile, xp_delta

    async def apply_pomodoro_reward(
        self,
        duration_minutes: int = 25,
        title: str = "",
    ) -> tuple[PetProfile, int]:
        """Apply focus reward for completing a Pomodoro timer."""
        minutes = max(1, int(duration_minutes))
        if minutes >= 25:
            energy_gain = 10
            mood_gain = 15
            xp_gain = 40
            affinity_gain = 8
            organizer_bonus = 2
        else:
            xp_gain = max(10, minutes)
            ratio = max(0.2, min(1.0, minutes / 25.0))
            energy_gain = max(2, round(10 * ratio))
            mood_gain = max(3, round(15 * ratio))
            affinity_gain = max(2, round(8 * ratio))
            organizer_bonus = 1

        detail = f"{minutes}m:{title.strip()}" if title.strip() else f"{minutes}m"
        leveled_up, xp_delta, mood_delta, energy_delta = self._apply_deltas_and_persist(
            event_type="pomodoro",
            detail=detail,
            energy_delta=energy_gain,
            mood_delta=mood_gain,
            xp_delta=xp_gain,
            affinity_delta=affinity_gain,
            organizer_bonus=organizer_bonus,
        )
        await self._publish_progression_events(
            leveled_up=leveled_up,
            xp_delta=xp_delta,
            mood_delta=mood_delta,
            energy_delta=energy_delta,
        )
        return self._profile, xp_delta

    async def emit_stats(
        self,
        leveled_up: bool = False,
        xp_delta: int = 0,
        mood_delta: int = 0,
        energy_delta: int = 0,
    ) -> None:
        """Publish the latest pet stats snapshot on EventBus."""
        p = self._profile
        title_zh, title_en, badges = compute_milestones(p)
        await self._event_bus.publish(
            EventName.STATS_UPDATED,
            StatsUpdatedPayload(
                level=p.level,
                xp=p.xp,
                xp_next=xp_for_next_level(p.level),
                energy=p.energy,
                mood=p.mood,
                affinity=p.affinity,
                trait_coder=p.trait_coder,
                trait_scholar=p.trait_scholar,
                trait_organizer=p.trait_organizer,
                leveled_up=leveled_up,
                xp_delta=xp_delta,
                mood_delta=mood_delta,
                energy_delta=energy_delta,
                title_zh=title_zh,
                title_en=title_en,
                badges=badges,
            ),
        )

    async def emit_daily_summary(self, today: date | None = None) -> DailySummaryPayload:
        """Compute and publish today's companion metrics and streak on EventBus."""
        summary = self._activity_repo.get_daily_summary(today=today)
        payload = DailySummaryPayload(
            date_str=summary.date_str,
            today_focus_minutes=summary.today_focus_minutes,
            today_pomodoros=summary.today_pomodoros,
            today_interactions=summary.today_interactions,
            streak_days=summary.streak_days,
        )
        await self._event_bus.publish(EventName.DAILY_SUMMARY_UPDATED, payload)
        return payload

    def register_handlers(self) -> list[Callable[[], None]]:
        """Subscribe nurturing handlers on EventBus and return unsubscribe callbacks."""

        async def _on_pet_petted(payload: Any) -> None:
            intensity = payload.intensity if isinstance(payload, PetPettedPayload) else 1.0
            await self.pet(intensity=intensity)

        async def _on_feed_pet(payload: Any) -> None:
            snack = payload.snack if isinstance(payload, FeedPetPayload) else "cookie"
            await self.feed(snack=snack)

        async def _on_pomodoro_completed(payload: Any) -> None:
            if isinstance(payload, PomodoroPayload):
                duration = payload.duration_minutes
                title = payload.title
            else:
                duration = 25
                title = ""
            _profile, xp_delta = await self.apply_pomodoro_reward(
                duration_minutes=duration,
                title=title,
            )
            label = f"「{title}」" if title else ""
            en_label = f' "{title}"' if title else ""
            done_reply = (
                f"Yay! Completed {duration}-minute Pomodoro{en_label}! Awesome focus—time to stretch!"
                if self._language == "en"
                else f"耶！完成 {duration} 分鐘番茄鐘{label}，主人超棒的！起來伸個懶腰吧！"
            )
            await self._event_bus.publish(
                EventName.SHOW_REPLY,
                ShowReplyPayload(
                    reply=done_reply,
                    emotion="proud",
                    action="cheer",
                    xp_delta=xp_delta,
                ),
            )

        async def _on_open_status_panel(_payload: Any) -> None:
            await self.emit_stats()
            await self.emit_daily_summary()

        def _on_language_changed(payload: Any) -> None:
            if isinstance(payload, LanguageChangedPayload):
                self.set_language(payload.language)
            elif isinstance(payload, str):
                self.set_language(payload)
            elif hasattr(payload, "language"):
                self.set_language(str(getattr(payload, "language", "zh_TW")))

        return [
            self._event_bus.subscribe(EventName.PET_PETTED, _on_pet_petted),
            self._event_bus.subscribe(EventName.FEED_PET, _on_feed_pet),
            self._event_bus.subscribe(EventName.POMODORO_COMPLETED, _on_pomodoro_completed),
            self._event_bus.subscribe(EventName.OPEN_STATUS_PANEL, _on_open_status_panel),
            self._event_bus.subscribe(EventName.LANGUAGE_CHANGED, _on_language_changed),
        ]


__all__ = [
    "NurturingEngine",
    "compute_milestones",
    "xp_for_next_level",
]
