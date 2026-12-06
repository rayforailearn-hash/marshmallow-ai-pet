"""Accessory Wardrobe (N1) & Daily Companion Quests (N2) tab for StatusPanel."""

from __future__ import annotations

from typing import Any

from PySide6.QtCore import QSignalBlocker
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from ai_pet.core.event_bus import (
    AccessoriesUpdatedPayload,
    AccessoryItemView,
    DailyQuestItemView,
    DailyQuestsPayload,
    EventBus,
    EventName,
    ToggleAccessoryPayload,
    normalize_language,
)
from ai_pet.ui.style_helpers import translate_text

_WARDROBE_TAB_I18N: dict[str, dict[str, str]] = {
    "zh_TW": {
        "wardrobe_title": "🎀 棉花糖配飾衣櫥",
        "wardrobe_subtitle": "雙皮膚通用！隨等級、性格徽章與連續陪伴解鎖，點擊即穿戴／卸下。",
        "acc_equipped": "已穿戴 ✓",
        "acc_wear": "點擊穿戴",
        "acc_locked_prefix": "🔒 ",
        "quests_title": "🎯 每日陪伴小任務",
        "quests_progress": "今日進度 {done} / {total}",
        "quests_claim_ready": "🎁 領取今日滿分獎勵 (+{xp} XP ・ 心情補滿)",
        "quests_claim_pending": "完成全部 3 項今日任務即可領取 +{xp} XP 與滿分心情",
        "quests_claim_done": "🎉 今日滿分獎勵已領取！明天再來陪伴棉花糖",
    },
    "en": {
        "wardrobe_title": "🎀 Marshmallow Wardrobe",
        "wardrobe_subtitle": "Works on both skins! Unlock via levels, trait badges & streaks.",
        "acc_equipped": "Equipped ✓",
        "acc_wear": "Click to wear",
        "acc_locked_prefix": "🔒 ",
        "quests_title": "🎯 Daily Companion Quests",
        "quests_progress": "Today {done} / {total}",
        "quests_claim_ready": "🎁 Claim Daily Bonus (+{xp} XP ・ Full Mood)",
        "quests_claim_pending": "Complete all 3 quests to claim +{xp} XP & full mood",
        "quests_claim_done": "🎉 Daily bonus claimed! See you tomorrow",
    },
}


class WardrobeQuestsTabWidget(QWidget):
    """Wardrobe accessory toggles and daily companion quests card tab."""

    def __init__(
        self,
        event_bus: EventBus,
        *,
        language: str = "zh_TW",
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._event_bus = event_bus
        self._cleaned_up = False
        self._language = normalize_language(language)
        self._last_accessories = AccessoriesUpdatedPayload()
        self._last_daily_quests = DailyQuestsPayload()
        self._accessory_buttons: dict[str, QPushButton] = {}
        self._daily_quest_labels: list[QLabel] = []

        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(10)

        # Card 1: Accessory Wardrobe
        wardrobe_card = QFrame(self)
        wardrobe_card.setObjectName("sectionCard")
        wardrobe_vbox = QVBoxLayout(wardrobe_card)
        wardrobe_vbox.setContentsMargins(12, 10, 12, 10)
        wardrobe_vbox.setSpacing(8)

        self._wardrobe_title_label = QLabel("", wardrobe_card)
        self._wardrobe_title_label.setObjectName("sectionTitle")
        wardrobe_vbox.addWidget(self._wardrobe_title_label)

        self._wardrobe_subtitle_label = QLabel("", wardrobe_card)
        self._wardrobe_subtitle_label.setObjectName("wardrobeSubtitle")
        self._wardrobe_subtitle_label.setWordWrap(True)
        wardrobe_vbox.addWidget(self._wardrobe_subtitle_label)

        self._wardrobe_grid = QGridLayout()
        self._wardrobe_grid.setContentsMargins(0, 0, 0, 0)
        self._wardrobe_grid.setHorizontalSpacing(8)
        self._wardrobe_grid.setVerticalSpacing(8)
        self._wardrobe_grid.setColumnStretch(0, 1)
        self._wardrobe_grid.setColumnStretch(1, 1)
        wardrobe_vbox.addLayout(self._wardrobe_grid)

        layout.addWidget(wardrobe_card)

        # Card 2: Daily Companion Quests
        quests_card = QFrame(self)
        quests_card.setObjectName("sectionCard")
        quests_vbox = QVBoxLayout(quests_card)
        quests_vbox.setContentsMargins(12, 10, 12, 10)
        quests_vbox.setSpacing(8)

        quests_header = QHBoxLayout()
        quests_header.setContentsMargins(0, 0, 0, 0)
        quests_header.setSpacing(6)

        self._quests_title_label = QLabel("", quests_card)
        self._quests_title_label.setObjectName("sectionTitle")
        quests_header.addWidget(self._quests_title_label)
        quests_header.addStretch(1)

        self._quests_progress_badge = QLabel("", quests_card)
        self._quests_progress_badge.setObjectName("questProgressBadge")
        quests_header.addWidget(self._quests_progress_badge)

        quests_vbox.addLayout(quests_header)

        self._quests_rows_layout = QVBoxLayout()
        self._quests_rows_layout.setContentsMargins(0, 0, 0, 0)
        self._quests_rows_layout.setSpacing(6)
        quests_vbox.addLayout(self._quests_rows_layout)

        self._claim_quest_reward_button = QPushButton("", quests_card)
        self._claim_quest_reward_button.setObjectName("questRewardButton")
        self._claim_quest_reward_button.setEnabled(False)
        self._claim_quest_reward_button.clicked.connect(self._on_claim_reward_clicked)
        quests_vbox.addWidget(self._claim_quest_reward_button)

        layout.addWidget(quests_card)
        layout.addStretch(1)

        self._apply_language()

    @property
    def last_accessories(self) -> AccessoriesUpdatedPayload:
        return self._last_accessories

    @property
    def last_daily_quests(self) -> DailyQuestsPayload:
        return self._last_daily_quests

    @property
    def accessory_buttons(self) -> dict[str, QPushButton]:
        return dict(self._accessory_buttons)

    @property
    def daily_quest_labels(self) -> tuple[QLabel, ...]:
        return tuple(self._daily_quest_labels)

    @property
    def claim_quest_reward_button(self) -> QPushButton:
        return self._claim_quest_reward_button

    def _t(self, key: str, **kwargs: Any) -> str:
        return translate_text(_WARDROBE_TAB_I18N, self._language, key, **kwargs)

    def set_language(self, language: str) -> None:
        self._language = normalize_language(language)
        if not self._cleaned_up:
            self._apply_language()

    def _apply_language(self) -> None:
        self._wardrobe_title_label.setText(self._t("wardrobe_title"))
        self._wardrobe_subtitle_label.setText(self._t("wardrobe_subtitle"))
        self._quests_title_label.setText(self._t("quests_title"))
        self._render_accessories()
        self._render_daily_quests()

    def refresh_accessories(self, payload: AccessoriesUpdatedPayload | Any) -> None:
        if self._cleaned_up:
            return
        if isinstance(payload, AccessoriesUpdatedPayload):
            self._last_accessories = payload
        elif isinstance(payload, dict):
            raw_items = payload.get("items", ())
            parsed_items = tuple(
                item
                if isinstance(item, AccessoryItemView)
                else AccessoryItemView(
                    id=str(item.get("id", "")),
                    slot=str(item.get("slot", "")),
                    name_zh=str(item.get("name_zh", "")),
                    name_en=str(item.get("name_en", "")),
                    unlock_hint_zh=str(item.get("unlock_hint_zh", "")),
                    unlock_hint_en=str(item.get("unlock_hint_en", "")),
                    unlocked=bool(item.get("unlocked", False)),
                    equipped=bool(item.get("equipped", False)),
                )
                for item in raw_items
            )
            self._last_accessories = AccessoriesUpdatedPayload(
                items=parsed_items,
                active_ids=tuple(str(x) for x in payload.get("active_ids", ())),
            )
        else:
            self._last_accessories = AccessoriesUpdatedPayload(
                items=tuple(getattr(payload, "items", ())),
                active_ids=tuple(getattr(payload, "active_ids", ())),
            )
        self._render_accessories()

    def refresh_daily_quests(self, payload: DailyQuestsPayload | Any) -> None:
        if self._cleaned_up:
            return
        if isinstance(payload, DailyQuestsPayload):
            self._last_daily_quests = payload
        elif isinstance(payload, dict):
            raw_items = payload.get("items", ())
            parsed_items = tuple(
                item
                if isinstance(item, DailyQuestItemView)
                else DailyQuestItemView(
                    quest_id=str(item.get("quest_id", "")),
                    title_zh=str(item.get("title_zh", "")),
                    title_en=str(item.get("title_en", "")),
                    progress=int(item.get("progress", 0)),
                    target=int(item.get("target", 1)),
                    completed=bool(item.get("completed", False)),
                )
                for item in raw_items
            )
            self._last_daily_quests = DailyQuestsPayload(
                date_str=str(payload.get("date_str", "")),
                items=parsed_items,
                all_completed=bool(payload.get("all_completed", False)),
                reward_claimed=bool(payload.get("reward_claimed", False)),
                reward_xp=int(payload.get("reward_xp", 30)),
            )
        else:
            self._last_daily_quests = DailyQuestsPayload(
                date_str=str(getattr(payload, "date_str", "")),
                items=tuple(getattr(payload, "items", ())),
                all_completed=bool(getattr(payload, "all_completed", False)),
                reward_claimed=bool(getattr(payload, "reward_claimed", False)),
                reward_xp=int(getattr(payload, "reward_xp", 30)),
            )
        self._render_daily_quests()

    def _render_accessories(self) -> None:
        items = self._last_accessories.items
        existing_ids = list(self._accessory_buttons.keys())
        incoming_ids = [item.id for item in items]
        if existing_ids != incoming_ids:
            for btn in self._accessory_buttons.values():
                self._wardrobe_grid.removeWidget(btn)
                btn.deleteLater()
            self._accessory_buttons.clear()
            for idx, item in enumerate(items):
                btn = QPushButton(self)
                btn.setObjectName("accessoryButton")
                btn.setCheckable(True)
                btn.clicked.connect(
                    lambda _checked=False, acc_id=item.id: self._on_accessory_clicked(acc_id)
                )
                row, col = divmod(idx, 2)
                self._wardrobe_grid.addWidget(btn, row, col)
                self._accessory_buttons[item.id] = btn

        for item in items:
            btn = self._accessory_buttons.get(item.id)
            if btn is None:
                continue
            name = item.name_en if self._language == "en" else item.name_zh
            hint = item.unlock_hint_en if self._language == "en" else item.unlock_hint_zh
            blocker = QSignalBlocker(btn)
            try:
                if item.unlocked:
                    btn.setEnabled(True)
                    btn.setChecked(item.equipped)
                    status_tag = self._t("acc_equipped") if item.equipped else self._t("acc_wear")
                    btn.setText(f"{name}\n{status_tag}")
                    btn.setToolTip(f"{name} — {status_tag}")
                else:
                    btn.setEnabled(False)
                    btn.setChecked(False)
                    btn.setText(f"{name}\n{self._t('acc_locked_prefix')}{hint}")
                    btn.setToolTip(hint)
            finally:
                del blocker

    def _render_daily_quests(self) -> None:
        quests = self._last_daily_quests
        items = quests.items
        done_count = sum(1 for item in items if item.completed)
        total_count = max(len(items), 3)
        self._quests_progress_badge.setText(
            self._t("quests_progress", done=done_count, total=total_count)
        )

        while len(self._daily_quest_labels) > len(items):
            lbl = self._daily_quest_labels.pop()
            self._quests_rows_layout.removeWidget(lbl)
            lbl.deleteLater()
        while len(self._daily_quest_labels) < len(items):
            lbl = QLabel("", self)
            lbl.setObjectName("questRowLabel")
            lbl.setWordWrap(True)
            self._quests_rows_layout.addWidget(lbl)
            self._daily_quest_labels.append(lbl)

        for lbl, item in zip(self._daily_quest_labels, items, strict=True):
            title = item.title_en if self._language == "en" else item.title_zh
            icon = "✅" if item.completed else "⬜"
            lbl.setText(f"{icon}  {title}  ({item.progress}/{item.target})")
            lbl.setProperty("completed", "true" if item.completed else "false")
            lbl.style().unpolish(lbl)
            lbl.style().polish(lbl)

        reward_xp = max(1, int(quests.reward_xp or 30))
        if quests.reward_claimed:
            self._claim_quest_reward_button.setEnabled(False)
            self._claim_quest_reward_button.setText(self._t("quests_claim_done"))
        elif quests.all_completed:
            self._claim_quest_reward_button.setEnabled(True)
            self._claim_quest_reward_button.setText(
                self._t("quests_claim_ready", xp=reward_xp)
            )
        else:
            self._claim_quest_reward_button.setEnabled(False)
            self._claim_quest_reward_button.setText(
                self._t("quests_claim_pending", xp=reward_xp)
            )

    def cleanup(self) -> None:
        self._cleaned_up = True

    def _on_accessory_clicked(self, accessory_id: str) -> None:
        if self._cleaned_up or not accessory_id:
            return
        self._event_bus.emit_nowait(
            EventName.TOGGLE_ACCESSORY,
            ToggleAccessoryPayload(accessory_id=accessory_id),
        )

    def _on_claim_reward_clicked(self) -> None:
        if not self._cleaned_up:
            self._event_bus.emit_nowait(EventName.CLAIM_DAILY_QUEST_REWARD, None)


__all__ = ["WardrobeQuestsTabWidget"]
