"""Text platform for RFID Jukebox."""
from __future__ import annotations

from homeassistant.components.text import TextEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import JukeboxConfigEntry, RFIDJukebox
from .entity import JukeboxEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: JukeboxConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the text platform from a config entry."""
    async_add_entities([MediaNameText(entry.runtime_data), AliasText(entry.runtime_data), SearchQuery(entry.runtime_data)])


class MediaNameText(JukeboxEntity, TextEntity):
    """Name of the media to map."""

    def __init__(self, jukebox: RFIDJukebox) -> None:
        """Initialize the text entity."""
        super().__init__(jukebox, "media_name_to_map", "Media name to map", "mdi:music-box")

    @property
    def native_value(self) -> str:
        """Return the media name."""
        return self._jukebox.draft.name

    async def async_set_value(self, value: str) -> None:
        """Change the media name."""
        if self._jukebox.draft.name != value:
            self._jukebox.draft.name = value
            self._jukebox.draft.media_id = ""
            self._jukebox.library.reset()
            self._jukebox.notify()


class AliasText(JukeboxEntity, TextEntity):
    """Friendly name of the tag."""

    def __init__(self, jukebox: RFIDJukebox) -> None:
        """Initialize the text entity."""
        super().__init__(jukebox, "alias", "Alias", "mdi:label")

    @property
    def native_value(self) -> str:
        """Return the alias."""
        return self._jukebox.draft.alias

    async def async_set_value(self, value: str) -> None:
        """Change the alias."""
        self._jukebox.draft.alias = value
        self.async_write_ha_state()


class SearchQuery(JukeboxEntity, TextEntity):
    """Optional library filter."""

    def __init__(self, box: RFIDJukebox) -> None:
        super().__init__(box, "library_query", "Library search", "mdi:magnify")

    @property
    def native_value(self) -> str:
        return self._jukebox.library.query

    async def async_set_value(self, value: str) -> None:
        self._jukebox.library.query = value
        self._jukebox.library.reset()
        self._jukebox.notify()
