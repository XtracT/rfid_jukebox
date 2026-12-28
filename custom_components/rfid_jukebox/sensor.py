"""Sensor platform for RFID Jukebox."""
from __future__ import annotations

from homeassistant.components.sensor import SensorEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import JukeboxConfigEntry, RFIDJukebox
from .entity import JukeboxEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: JukeboxConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the sensor platform from a config entry."""
    async_add_entities([ActiveTag(entry.runtime_data), ActiveMapping(entry.runtime_data)])


class ActiveTag(JukeboxEntity, SensorEntity):
    """UID currently on the reader."""

    def __init__(self, box: RFIDJukebox) -> None:
        super().__init__(box, "active_tag", "Active RFID tag", "mdi:tag")

    @property
    def native_value(self) -> str | None:
        return self._jukebox.active_tag


class ActiveMapping(JukeboxEntity, SensorEntity):
    """Saved media for the present tag, independent of draft edits."""

    def __init__(self, box: RFIDJukebox) -> None:
        super().__init__(box, "active_mapping", "Active mapping", "mdi:music")

    @property
    def native_value(self) -> str | None:
        if not self._jukebox.active_tag:
            return None
        mapping = self._jukebox.saved_mapping
        if not mapping:
            return "Unmapped"
        return mapping.name[:255] if mapping.enabled else "Disabled"

    @property
    def extra_state_attributes(self) -> dict:
        mapping = self._jukebox.saved_mapping
        return mapping.as_dict() if self._jukebox.active_tag and mapping else {}
