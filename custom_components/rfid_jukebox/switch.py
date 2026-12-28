"""Switch platform for RFID Jukebox."""
from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import JukeboxConfigEntry, RFIDJukebox, async_update_mapping
from .entity import JukeboxEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: JukeboxConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the switch platform from a config entry."""
    async_add_entities([MappingEnabled(entry.runtime_data)])


class MappingEnabled(JukeboxEntity, SwitchEntity):
    """Toggle the saved mapping globally, without saving draft edits."""

    def __init__(self, box: RFIDJukebox) -> None:
        super().__init__(box, "mapping_enabled", "Mapping enabled", "mdi:tag-check")

    @property
    def available(self) -> bool:
        return bool(self._jukebox.active_tag and self._jukebox.saved_mapping)

    @property
    def is_on(self) -> bool | None:
        mapping = self._jukebox.saved_mapping
        return mapping.enabled if mapping else None

    async def async_turn_on(self, **kwargs: Any) -> None:
        await async_update_mapping(self.hass, self._jukebox.active_tag, True)

    async def async_turn_off(self, **kwargs: Any) -> None:
        await async_update_mapping(self.hass, self._jukebox.active_tag, False)
