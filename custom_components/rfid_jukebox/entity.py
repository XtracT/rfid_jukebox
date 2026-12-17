"""Base entity for RFID Jukebox."""
from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity import Entity

from . import RFIDJukebox
from .const import DOMAIN


class JukeboxEntity(Entity):
    """An entity that belongs to one jukebox."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, jukebox: RFIDJukebox, key: str, name: str, icon: str) -> None:
        """Initialize the entity, with IDs unique to its jukebox."""
        entry = jukebox.entry
        self._jukebox = jukebox
        self._attr_name = name
        self._attr_icon = icon
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=f"RFID Jukebox {entry.title}",
            entry_type=DeviceEntryType.SERVICE,
        )

    async def async_added_to_hass(self) -> None:
        """Refresh when the jukebox scans another tag."""
        self.async_on_remove(self._jukebox.async_add_listener(self.async_write_ha_state))
