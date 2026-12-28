"""Select platform for RFID Jukebox."""
from __future__ import annotations

from homeassistant.components.select import SelectEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from . import JukeboxConfigEntry, RFIDJukebox
from .const import MediaType
from .entity import JukeboxEntity


async def async_setup_entry(
    hass: HomeAssistant,
    entry: JukeboxConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up the select platform from a config entry."""
    box = entry.runtime_data
    async_add_entities([
        MediaTypeSelect(box), LibraryResult(box), ShuffleSelect(box), RepeatSelect(box)
    ])


class MediaTypeSelect(JukeboxEntity, SelectEntity):
    """Type of the media to map."""

    _attr_options = [media_type.value for media_type in MediaType]

    def __init__(self, jukebox: RFIDJukebox) -> None:
        """Initialize the select entity."""
        super().__init__(jukebox, "media_type", "Media type", "mdi:music-box-outline")

    @property
    def current_option(self) -> str:
        """Return the media type."""
        return self._jukebox.draft.type.value

    async def async_select_option(self, option: str) -> None:
        """Change the media type."""
        if self._jukebox.draft.type != option:
            self._jukebox.draft.type = MediaType(option)
            self._jukebox.draft.media_id = ""
            self._jukebox.library.reset()
            self._jukebox.notify()


class LibraryResult(JukeboxEntity, SelectEntity):
    """Choose a result without writing the mapping until explicitly saved."""

    def __init__(self, box: RFIDJukebox) -> None:
        super().__init__(box, "library_result", "Library result", "mdi:playlist-music")

    @property
    def options(self) -> list[str]:
        return list(self._jukebox.library.results)

    @property
    def available(self) -> bool:
        return bool(self._jukebox.library.results)

    @property
    def current_option(self) -> str | None:
        return self._jukebox.library.selected

    async def async_select_option(self, option: str) -> None:
        self._jukebox.library.choose(option)


class ShuffleSelect(JukeboxEntity, SelectEntity):
    """Edit the scanned figure's draft without changing a running queue."""

    _attr_options = ["Default", "On", "Off"]

    def __init__(self, box: RFIDJukebox) -> None:
        super().__init__(box, "shuffle", "Shuffle", "mdi:shuffle")

    @property
    def current_option(self) -> str:
        return {None: "Default", True: "On", False: "Off"}[self._jukebox.draft.shuffle]

    async def async_select_option(self, option: str) -> None:
        self._jukebox.draft.shuffle = {"Default": None, "On": True, "Off": False}[option]
        self._jukebox.notify()


class RepeatSelect(JukeboxEntity, SelectEntity):
    """Repeat the queue as a whole, if requested."""

    _attr_options = ["Default", "Off", "All"]

    def __init__(self, box: RFIDJukebox) -> None:
        super().__init__(box, "repeat", "Repeat", "mdi:repeat")

    @property
    def current_option(self) -> str:
        return (self._jukebox.draft.repeat or "default").capitalize()

    async def async_select_option(self, option: str) -> None:
        self._jukebox.draft.repeat = None if option == "Default" else option.lower()
        self._jukebox.notify()
