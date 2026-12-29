"""Button platform for RFID Jukebox."""
from __future__ import annotations

from dataclasses import replace

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import JukeboxConfigEntry, RFIDJukebox, async_map_tag
from .entity import JukeboxEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: JukeboxConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the button platform from a config entry."""
    async_add_entities([MapTagButton(entry.runtime_data), SearchButton(entry.runtime_data)])


class MapTagButton(JukeboxEntity, ButtonEntity):
    """Saves the mapping shown in the UI for the last scanned tag."""

    def __init__(self, jukebox: RFIDJukebox) -> None:
        """Initialize the button entity."""
        super().__init__(jukebox, "map_tag_button", "Map scanned tag to media", "mdi:tag-plus")

    async def async_press(self) -> None:
        """Handle the button press."""
        await async_map_tag(self.hass, self._jukebox.last_tag, replace(self._jukebox.draft))


class SearchButton(JukeboxEntity, ButtonEntity):
    """Search the configured player's library on request."""

    def __init__(self, box: RFIDJukebox) -> None:
        super().__init__(box, "search_library", "Search Music Assistant", "mdi:magnify")

    async def async_press(self) -> None:
        await self._jukebox.library.search()
