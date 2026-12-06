"""Nurturing stats engine, cooldowns, offline decay, leveling, and personality traits.

This module is strictly headless and must NEVER import PySide6 or any GUI library.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date, datetime, timedelta
import json
import logging
import math
from typing import Any

from ai_pet.core.event_bus import (
    AccessoriesUpdatedPayload,
    AccessoryItemView,
    DailyQuestItemView,
    DailyQuestsPayload,
    DailySummaryPayload,
    EventBus,
    EventName,
    FeedPetPayload,
    LevelUpPayload,
    PetPettedPayload,
    PomodoroPayload,
    ShowReplyPayload,
    StatsUpdatedPayload,
    ToggleAccessoryPayload,
    extract_language_payload,
    normalize_language,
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
_SETTING_DAILY_QUEST_CLAIMED = "nurturing.daily_quest_claimed_date"
_DAILY_QUEST_REWARD_XP = 30
_DAILY_QUEST_REWARD_AFFINITY = 5


@dataclass(frozen=True, slots=True)
class AccessorySpec:
    """Static definition of an unlockable Marshmallow wearable accessory."""

    id: str
    slot: str
    name_zh: str
    name_en: str
    unlock_hint_zh: str
    unlock_hint_en: str


ACCESSORY_CATALOG: tuple[AccessorySpec, ...] = (
    AccessorySpec(
        id="stardust_halo",
        slot="aura",
        name_zh="✨ 暖光星塵光環",
        name_en="✨ Warm Stardust Halo",
        unlock_hint_zh="Lv.2 或 學者 ≥ 3 解鎖",
        unlock_hint_en="Unlock at Lv.2 or Scholar ≥ 3",
    ),
    AccessorySpec(
        id="music_notes",
        slot="companion",
        name_zh="🎵 漂浮小音符",
        name_en="🎵 Floating Music Notes",
        unlock_hint_zh="Lv.3 或 極客 ≥ 3 解鎖",
        unlock_hint_en="Unlock at Lv.3 or Coder ≥ 3",
    ),
    AccessorySpec(
        id="clover",
        slot="head",
        name_zh="🍀 四葉草髮夾",
        name_en="🍀 Clover Clip",
        unlock_hint_zh="連續陪伴 ≥ 3 天或親密度 ≥ 15 解鎖",
        unlock_hint_en="Unlock at 3d Streak or Affinity ≥ 15",
    ),
    AccessorySpec(
        id="cloud_cushion",
        slot="base",
        name_zh="☁️ 軟綿雲朵坐墊",
        name_en="☁️ Fluffy Cloud Cushion",
        unlock_hint_zh="Lv.4 或 效率控 ≥ 3 解鎖",
        unlock_hint_en="Unlock at Lv.4 or Organizer ≥ 3",
    ),
    AccessorySpec(
        id="crown",
        slot="head",
        name_zh="👑 迷你皇冠",
        name_en="👑 Mini Crown",
        unlock_hint_zh="Lv.5 或 親密度 ≥ 50 解鎖",
        unlock_hint_en="Unlock at Lv.5 or Affinity ≥ 50",
    ),
)

_ACCESSORY_BY_ID: dict[str, AccessorySpec] = {spec.id: spec for spec in ACCESSORY_CATALOG}

# Backward-compatible migration map for v0.4.0-v0.4.2 saved accessory IDs
LEGACY_ACCESSORY_ALIASES: dict[str, str] = {
    "glasses": "stardust_halo",
    "headphones": "music_notes",
    "scarf": "cloud_cushion",
}


def normalize_accessory_id(accessory_id: str) -> str:
    """Normalize an accessory ID, transparently migrating legacy v0.4.0-v0.4.2 IDs."""
    key = str(accessory_id).strip().lower()
    return LEGACY_ACCESSORY_ALIASES.get(key, key)


def is_accessory_unlocked(
    accessory_id: str,
    profile: PetProfile,
    *,
    streak_days: int = 0,
) -> bool:
    """Check whether `accessory_id` has met its progression unlock condition."""
    key = normalize_accessory_id(accessory_id)
    level = max(1, int(profile.level))
    if key == "stardust_halo":
        return level >= 2 or profile.trait_scholar >= 3
    if key == "music_notes":
        return level >= 3 or profile.trait_coder >= 3
    if key == "clover":
        return streak_days >= 3 or profile.affinity >= 15
    if key == "cloud_cushion":
        return level >= 4 or profile.trait_organizer >= 3
    if key == "crown":
        return level >= 5 or profile.affinity >= 50
    return False


def parse_accessories_json(raw: str | None) -> list[str]:
    """Safely parse persisted `active_accessories_json` keeping valid, slot-unique IDs."""
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return []
    if not isinstance(parsed, list):
        return []

    seen_ids: set[str] = set()
    used_slots: set[str] = set()
    result: list[str] = []
    for entry in parsed:
        acc_id = normalize_accessory_id(str(entry))
        spec = _ACCESSORY_BY_ID.get(acc_id)
        if spec is None or acc_id in seen_ids or spec.slot in used_slots:
            continue
        seen_ids.add(acc_id)
        used_slots.add(spec.slot)
        result.append(acc_id)
    return result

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
    return int(math.floor(100.0 * (float(max(1, level)) ** 1.3)))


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


def elapsed_seconds(start: datetime, end: datetime) -> float:
    """Compute `(end - start).total_seconds()` safely even across naive/aware datetimes."""
    if (start.tzinfo is None) == (end.tzinfo is None):
        return (end - start).total_seconds()
    norm_start = (
        start.astimezone().replace(tzinfo=None) if start.tzinfo is not None else start
    )
    norm_end = end.astimezone().replace(tzinfo=None) if end.tzinfo is not None else end
    return (norm_end - norm_start).total_seconds()


_elapsed_seconds = elapsed_seconds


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
        self._claimed_quest_dates: set[str] = set()
        if self._settings_repo is not None:
            saved_claim = self._settings_repo.get(_SETTING_DAILY_QUEST_CLAIMED)
            if saved_claim:
                self._claimed_quest_dates.add(saved_claim.strip())
        self._language: str = "zh_TW"
        self._pomodoro_active: bool = False

    @property
    def pomodoro_active(self) -> bool:
        """Whether an active Pomodoro focus session currently locks petting/feeding."""
        return self._pomodoro_active

    def set_pomodoro_active(self, active: bool) -> bool:
        """Enable or disable Pomodoro focus lock on petting/feeding interactions."""
        self._pomodoro_active = bool(active)
        return self._pomodoro_active

    def set_language(self, language: str) -> str:
        """Switch built-in petting/feeding bubble replies between `'zh_TW'` and `'en'`."""
        self._language = normalize_language(language)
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
        summary = await self.emit_daily_summary()
        await self.emit_daily_quests()
        await self.emit_accessories(streak_days=summary.streak_days)

    def _apply_decay_steps(
        self,
        ticks: int,
        *,
        next_last_tick_at: datetime,
        event_type: str,
        detail: str,
    ) -> tuple[int, int]:
        """Apply `ticks` natural decay steps with floor protection, persist, and log."""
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
        self._profile.last_tick_at = next_last_tick_at
        self._profile_repo.save(self._profile)

        energy_delta = self._profile.energy - old_energy
        mood_delta = self._profile.mood - old_mood
        if energy_delta != 0 or mood_delta != 0:
            self._activity_repo.add(
                event_type=event_type,
                detail=detail,
                xp_delta=0,
                mood_delta=mood_delta,
                energy_delta=energy_delta,
            )
        return energy_delta, mood_delta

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

        self._apply_decay_steps(
            ticks,
            next_last_tick_at=self._profile.last_tick_at
            + timedelta(seconds=ticks * _DECAY_TICK_SECONDS),
            event_type="offline_decay",
            detail=f"ticks={ticks}",
        )
        return self._profile

    async def apply_decay_tick(self, now: datetime | None = None) -> PetProfile:
        """Apply one 30-minute online natural decay tick with floor protection."""
        ref_now = now if now is not None else _now()
        energy_delta, mood_delta = self._apply_decay_steps(
            1,
            next_last_tick_at=ref_now,
            event_type="decay_tick",
            detail="periodic_30m",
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
        if self._pomodoro_active:
            logger.debug("Ignoring pet() while Pomodoro focus mode is active")
            return False, self._profile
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
        if self._pomodoro_active:
            logger.debug("Ignoring feed() while Pomodoro focus mode is active")
            return False, self._profile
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

    # ------------------------------------------------------------------
    # N1: Accessory Wardrobe (`active_accessories_json`)
    # ------------------------------------------------------------------

    def get_active_accessories(self) -> tuple[str, ...]:
        """Return currently equipped valid accessory IDs from `pet_profile`."""
        return tuple(parse_accessories_json(self._profile.active_accessories_json))

    def compute_accessories(
        self,
        today: date | None = None,
        *,
        streak_days: int | None = None,
    ) -> AccessoriesUpdatedPayload:
        """Build full wardrobe snapshot with live unlock & equip status."""
        resolved_streak = (
            streak_days
            if streak_days is not None
            else self._activity_repo.get_daily_summary(today=today).streak_days
        )
        equipped_list = parse_accessories_json(self._profile.active_accessories_json)
        equipped_set = set(equipped_list)

        views: list[AccessoryItemView] = []
        valid_active: list[str] = []
        for spec in ACCESSORY_CATALOG:
            unlocked = is_accessory_unlocked(
                spec.id,
                self._profile,
                streak_days=resolved_streak,
            )
            equipped = spec.id in equipped_set
            if equipped:
                valid_active.append(spec.id)
            views.append(
                AccessoryItemView(
                    id=spec.id,
                    slot=spec.slot,
                    name_zh=spec.name_zh,
                    name_en=spec.name_en,
                    unlock_hint_zh=spec.unlock_hint_zh,
                    unlock_hint_en=spec.unlock_hint_en,
                    unlocked=unlocked,
                    equipped=equipped,
                )
            )
        return AccessoriesUpdatedPayload(
            items=tuple(views),
            active_ids=tuple(valid_active),
        )

    async def emit_accessories(
        self,
        today: date | None = None,
        *,
        streak_days: int | None = None,
    ) -> AccessoriesUpdatedPayload:
        """Publish the current wardrobe catalog and active accessories on EventBus."""
        payload = self.compute_accessories(today=today, streak_days=streak_days)
        await self._event_bus.publish(EventName.ACCESSORIES_UPDATED, payload)
        return payload

    async def toggle_accessory(
        self,
        accessory_id: str,
        *,
        today: date | None = None,
    ) -> tuple[bool, AccessoriesUpdatedPayload]:
        """Equip or unequip an unlocked accessory, replacing any item in the same slot."""
        key = normalize_accessory_id(accessory_id)
        spec = _ACCESSORY_BY_ID.get(key)
        if spec is None:
            return False, self.compute_accessories(today=today)

        current = parse_accessories_json(self._profile.active_accessories_json)
        if key in current:
            updated = [item for item in current if item != key]
            self._profile.active_accessories_json = json.dumps(updated)
            self._profile_repo.save(self._profile)
            payload = await self.emit_accessories(today=today)
            return True, payload

        summary = self._activity_repo.get_daily_summary(today=today)
        if not is_accessory_unlocked(key, self._profile, streak_days=summary.streak_days):
            payload = await self.emit_accessories(today=today)
            return False, payload

        # Replace any previously equipped accessory occupying the same visual slot
        updated = [
            item
            for item in current
            if _ACCESSORY_BY_ID[item].slot != spec.slot
        ]
        updated.append(key)
        self._profile.active_accessories_json = json.dumps(updated)
        self._profile_repo.save(self._profile)
        payload = await self.emit_accessories(today=today)
        return True, payload

    # ------------------------------------------------------------------
    # N2: Daily Companion Quests + Completion Bonus
    # ------------------------------------------------------------------

    def _is_daily_quest_claimed(self, date_str: str) -> bool:
        if date_str in self._claimed_quest_dates:
            return True
        if self._settings_repo is not None:
            saved = self._settings_repo.get(_SETTING_DAILY_QUEST_CLAIMED)
            if saved and saved.strip() == date_str:
                self._claimed_quest_dates.add(date_str)
                return True
        return False

    def compute_daily_quests(self, today: date | None = None) -> DailyQuestsPayload:
        """Compute today's 3 zero-stress daily companion quests from `activity_logs`."""
        ref_today = today if today is not None else _now().date()
        date_str = ref_today.isoformat()
        counts = self._activity_repo.get_today_event_counts(today=ref_today)

        care_count = counts.get("pet", 0) + counts.get("feed", 0)
        focus_count = counts.get("pomodoro", 0) + counts.get("todo_done", 0)
        chat_count = counts.get("ai_chat", 0) + counts.get("tool_use", 0)

        items = (
            DailyQuestItemView(
                quest_id="care",
                title_zh="摸摸頭或餵棉花糖吃點心 1 次",
                title_en="Pet or feed Marshmallow once",
                progress=min(1, care_count),
                target=1,
                completed=care_count >= 1,
            ),
            DailyQuestItemView(
                quest_id="focus",
                title_zh="完成 1 顆番茄鐘或 1 項待辦事項",
                title_en="Complete 1 Pomodoro or 1 Todo",
                progress=min(1, focus_count),
                target=1,
                completed=focus_count >= 1,
            ),
            DailyQuestItemView(
                quest_id="chat",
                title_zh="與棉花糖聊天或提問 1 次",
                title_en="Chat or ask Marshmallow once",
                progress=min(1, chat_count),
                target=1,
                completed=chat_count >= 1,
            ),
        )
        all_done = all(item.completed for item in items)
        claimed = self._is_daily_quest_claimed(date_str)
        return DailyQuestsPayload(
            date_str=date_str,
            items=items,
            all_completed=all_done,
            reward_claimed=claimed,
            reward_xp=_DAILY_QUEST_REWARD_XP,
        )

    async def emit_daily_quests(self, today: date | None = None) -> DailyQuestsPayload:
        """Publish today's daily quests progress snapshot on EventBus."""
        payload = self.compute_daily_quests(today=today)
        await self._event_bus.publish(EventName.DAILY_QUESTS_UPDATED, payload)
        return payload

    async def record_todo_completed(self, title: str = "") -> None:
        """Record a completed todo for today's Daily Quests and streak activity."""
        self._activity_repo.add(
            event_type="todo_done",
            detail=title.strip()[:120],
            xp_delta=0,
            mood_delta=0,
            energy_delta=0,
        )
        summary = await self.emit_daily_summary()
        await self.emit_daily_quests()
        await self.emit_accessories(streak_days=summary.streak_days)

    async def claim_daily_quest_reward(
        self,
        today: date | None = None,
    ) -> tuple[bool, DailyQuestsPayload]:
        """Claim the daily bonus (+30 XP, mood refill to 100, +5 affinity) once per day."""
        snapshot = self.compute_daily_quests(today=today)
        if not snapshot.all_completed or snapshot.reward_claimed:
            await self._event_bus.publish(EventName.DAILY_QUESTS_UPDATED, snapshot)
            return False, snapshot

        self._claimed_quest_dates.add(snapshot.date_str)
        if self._settings_repo is not None:
            try:
                self._settings_repo.set(_SETTING_DAILY_QUEST_CLAIMED, snapshot.date_str)
            except Exception:
                logger.debug("Failed persisting daily quest claim date", exc_info=True)

        mood_needed = max(0, 100 - self._profile.mood)
        leveled_up, xp_delta, mood_delta, energy_delta = self._apply_deltas_and_persist(
            event_type="daily_quest_reward",
            detail=snapshot.date_str,
            energy_delta=0,
            mood_delta=mood_needed,
            xp_delta=_DAILY_QUEST_REWARD_XP,
            affinity_delta=_DAILY_QUEST_REWARD_AFFINITY,
        )
        await self._publish_progression_events(
            leveled_up=leveled_up,
            xp_delta=xp_delta,
            mood_delta=mood_delta,
            energy_delta=energy_delta,
        )
        updated_quests = await self.emit_daily_quests(today=today)

        reward_reply = (
            f"Woohoo! All 3 daily companion quests done—{self._profile.name} gained +{xp_delta} XP and full mood!"
            if self._language == "en"
            else f"太棒啦！今日 3 項陪伴任務全部達標，{self._profile.name}獲得 +{xp_delta} XP、心情滿滿滿！"
        )
        await self._event_bus.publish(
            EventName.SHOW_REPLY,
            ShowReplyPayload(
                reply=reward_reply,
                emotion="excited",
                action="cheer",
                xp_delta=xp_delta,
            ),
        )
        return True, updated_quests

    def register_handlers(self) -> list[Callable[[], None]]:
        """Subscribe nurturing handlers on EventBus and return unsubscribe callbacks."""

        async def _on_pet_petted(payload: Any) -> None:
            intensity = payload.intensity if isinstance(payload, PetPettedPayload) else 1.0
            await self.pet(intensity=intensity)

        async def _on_feed_pet(payload: Any) -> None:
            snack = payload.snack if isinstance(payload, FeedPetPayload) else "cookie"
            await self.feed(snack=snack)

        async def _on_pomodoro_started(_payload: Any) -> None:
            self._pomodoro_active = True

        async def _on_pomodoro_completed(payload: Any) -> None:
            self._pomodoro_active = False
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

        def _on_todos_updated(payload: Any) -> None:
            if not hasattr(payload, "items"):
                return
            items = getattr(payload, "items", ())
            self._pomodoro_active = any(
                getattr(item, "kind", "") == "pomodoro"
                and getattr(item, "status", "") == "pending"
                for item in items
            )

        async def _on_open_status_panel(_payload: Any) -> None:
            await self.emit_stats()
            summary = await self.emit_daily_summary()
            await self.emit_daily_quests()
            await self.emit_accessories(streak_days=summary.streak_days)

        async def _on_toggle_accessory(payload: Any) -> None:
            if isinstance(payload, ToggleAccessoryPayload):
                acc_id = payload.accessory_id
            elif isinstance(payload, str):
                acc_id = payload
            elif hasattr(payload, "accessory_id"):
                acc_id = str(getattr(payload, "accessory_id", ""))
            else:
                return
            await self.toggle_accessory(acc_id)

        async def _on_claim_daily_quest_reward(_payload: Any) -> None:
            await self.claim_daily_quest_reward()

        def _on_language_changed(payload: Any) -> None:
            lang = extract_language_payload(payload)
            if lang is not None:
                self.set_language(lang)

        return [
            self._event_bus.subscribe(EventName.PET_PETTED, _on_pet_petted),
            self._event_bus.subscribe(EventName.FEED_PET, _on_feed_pet),
            self._event_bus.subscribe(EventName.POMODORO_STARTED, _on_pomodoro_started),
            self._event_bus.subscribe(EventName.POMODORO_COMPLETED, _on_pomodoro_completed),
            self._event_bus.subscribe(EventName.TODOS_UPDATED, _on_todos_updated),
            self._event_bus.subscribe(EventName.OPEN_STATUS_PANEL, _on_open_status_panel),
            self._event_bus.subscribe(EventName.TOGGLE_ACCESSORY, _on_toggle_accessory),
            self._event_bus.subscribe(
                EventName.CLAIM_DAILY_QUEST_REWARD, _on_claim_daily_quest_reward
            ),
            self._event_bus.subscribe(EventName.LANGUAGE_CHANGED, _on_language_changed),
        ]


__all__ = [
    "ACCESSORY_CATALOG",
    "AccessorySpec",
    "LEGACY_ACCESSORY_ALIASES",
    "NurturingEngine",
    "compute_milestones",
    "elapsed_seconds",
    "is_accessory_unlocked",
    "normalize_accessory_id",
    "parse_accessories_json",
    "xp_for_next_level",
]
