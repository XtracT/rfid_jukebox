"""The RFID Jukebox integration."""
from __future__ import annotations

import asyncio
from collections.abc import Callable
import logging
import re

import voluptuous as vol

from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    STATE_PAUSED,
    STATE_PLAYING,
    STATE_UNAVAILABLE,
    STATE_UNKNOWN,
    Platform,
)
from homeassistant.core import (
    Event,
    EventStateChangedData,
    HomeAssistant,
    ServiceCall,
    callback,
)
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.event import async_track_state_change_event
from homeassistant.helpers.typing import ConfigType
from homeassistant.util.hass_dict import HassKey

from .const import (
    CONF_MA_FILESYSTEM,
    CONF_MEDIA_PLAYER,
    CONF_TAG_SENSOR,
    DEFAULT_MAPPING_FILE_PATH,
    DOMAIN,
    MediaType,
)
from .helpers import MappingStore, TagMapping, get_config
from .library import LibrarySearch

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [Platform.BUTTON, Platform.SELECT, Platform.TEXT, Platform.SENSOR, Platform.SWITCH]
NO_TAG_STATES = {"", "none", STATE_UNKNOWN}

CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)
MAP_TAG_SCHEMA = vol.Schema(
    {
        vol.Required("tag_id"): cv.string,
        vol.Optional("media_type", default=MediaType.PLAYLIST): vol.Coerce(MediaType),
        vol.Required("media_name"): cv.string,
        vol.Optional("media_id"): cv.string,
        vol.Optional("alias"): cv.string,
        vol.Optional("shuffle"): cv.boolean,
        vol.Optional("repeat"): vol.In(["off", "all"]),
    }
)

# One store for all owls, so they share tags and never overwrite each other's
MAPPING_STORE: HassKey[MappingStore] = HassKey(DOMAIN)

type JukeboxConfigEntry = ConfigEntry[RFIDJukebox]


def playlist_media_id(name: str) -> str:
    """Resolve explicit Spotify playlist references without searching by title."""
    name = name.strip()
    match = re.fullmatch(
        r"(?:https://open[.]spotify[.]com/(?:intl-[a-zA-Z-]+/)?playlist/|spotify:playlist:)"
        r"([a-zA-Z0-9]{22})/?(?:[?#].*)?",
        name,
    )
    return f"spotify://playlist/{match[1]}" if match else name


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Set up what all jukeboxes share."""
    hass.data[MAPPING_STORE] = MappingStore(
        hass, hass.config.path(DEFAULT_MAPPING_FILE_PATH)
    )

    async def async_handle_map_tag(call: ServiceCall) -> None:
        await async_map_tag(
            hass,
            call.data["tag_id"],
            TagMapping(
                call.data["media_type"],
                call.data["media_name"],
                call.data.get("alias", ""),
                call.data.get("media_id", ""),
                shuffle=call.data.get("shuffle"),
                repeat=call.data.get("repeat"),
            ),
        )

    async def async_change(call: ServiceCall) -> None:
        await async_update_mapping(hass, call.data["tag_id"], call.data.get("enabled"))

    tag_schema = vol.Schema({vol.Required("tag_id"): cv.string})
    hass.services.async_register(DOMAIN, "unmap_tag", async_change, schema=tag_schema)
    hass.services.async_register(
        DOMAIN, "set_mapping_enabled", async_change,
        schema=tag_schema.extend({vol.Required("enabled"): cv.boolean}),
    )
    hass.services.async_register(
        DOMAIN, "map_tag", async_handle_map_tag, schema=MAP_TAG_SCHEMA
    )
    return True


async def async_migrate_entry(hass: HomeAssistant, entry: JukeboxConfigEntry) -> bool:
    """Preserve existing entity IDs when moving to per-jukebox unique IDs."""
    if entry.version != 1:
        return False
    if entry.minor_version < 2:
        registry = er.async_get(hass)
        legacy = {
            f"{DOMAIN}_{key}": f"{entry.entry_id}_{key}"
            for key in ("map_tag_button", "media_type", "media_name_to_map", "alias")
        }

        @callback
        def migrate(entity: er.RegistryEntry) -> dict[str, str] | None:
            uid = legacy.get(entity.unique_id)
            if entity.platform != DOMAIN or not uid:
                return None
            if registry.async_get_entity_id(entity.domain, DOMAIN, uid):
                return None
            return {"new_unique_id": uid}

        await er.async_migrate_entries(hass, entry.entry_id, migrate)
        hass.config_entries.async_update_entry(entry, minor_version=2)
    return True


async def async_setup_entry(hass: HomeAssistant, entry: JukeboxConfigEntry) -> bool:
    """Set up one jukebox."""
    # Reloading an entry also picks up manual edits to the mapping file
    await hass.data[MAPPING_STORE].async_load()

    jukebox = RFIDJukebox(hass, entry)
    entry.runtime_data = jukebox
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    jukebox.async_start()

    entry.async_on_unload(entry.add_update_listener(update_listener))
    return True


async def async_unload_entry(hass: HomeAssistant, entry: JukeboxConfigEntry) -> bool:
    """Unload a config entry."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)


async def update_listener(hass: HomeAssistant, entry: JukeboxConfigEntry) -> None:
    """Handle options update."""
    await hass.config_entries.async_reload(entry.entry_id)


async def async_map_tag(hass: HomeAssistant, tag_id: str | None, mapping: TagMapping) -> None:
    """Map a tag to a media item for all jukeboxes."""
    if not mapping.name.strip():
        raise ServiceValidationError("Enter a media name before saving.")
    mapping.alias = mapping.alias or tag_id or ""
    mapping.media_id = mapping.media_id.strip()
    await async_update_mapping(hass, tag_id, mapping)


async def async_update_mapping(
    hass: HomeAssistant, tag_id: str | None, change: TagMapping | bool | None
) -> None:
    """Apply one shared edit, surfacing validation and storage failures in HA."""
    if not tag_id or tag_id.strip().lower() in NO_TAG_STATES | {STATE_UNAVAILABLE}:
        raise ServiceValidationError("Scan a tag or specify its UID first.")
    if not await hass.data[MAPPING_STORE].async_set(tag_id, change):
        raise HomeAssistantError("Could not update the tag. Check the UID and mapping file.")


class RFIDJukebox:
    """One owl: a tag sensor paired with a media player."""

    def __init__(self, hass: HomeAssistant, entry: JukeboxConfigEntry) -> None:
        """Initialize the RFID Jukebox."""
        self.hass = hass
        self.entry = entry
        config = get_config(entry)
        self.tag_sensor: str = config[CONF_TAG_SENSOR]
        self.media_player: str = config[CONF_MEDIA_PLAYER]
        self.ma_filesystem: str | None = config.get(CONF_MA_FILESYSTEM)
        self.last_tag: str | None = None
        self._scan_lock = asyncio.Lock()
        self._shuffle_on = False
        self._repeat_all = False
        self.active_tag: str | None = None
        self.current_tag: str | None = None
        # What the mapping controls show in the UI
        self.draft = TagMapping()
        self.library = LibrarySearch(self)
        self._listeners: set[Callable[[], None]] = set()

    @callback
    def async_start(self) -> None:
        """Start listening to the tag sensor."""
        self.entry.async_on_unload(
            self.hass.data[MAPPING_STORE].subscribe(self.async_mapping_changed)
        )
        self.entry.async_on_unload(
            async_track_state_change_event(
                self.hass, self.tag_sensor, self.async_tag_changed_handler
            )
        )

    @callback
    def async_add_listener(self, listener: Callable[[], None]) -> Callable[[], None]:
        """Call the listener when the draft changes. Returns the unsubscribe function."""
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)

    @callback
    def notify(self) -> None:
        """Refresh only this reader's entities."""
        for listener in tuple(self._listeners):
            listener()

    @property
    def saved_mapping(self) -> TagMapping | None:
        return self.hass.data[MAPPING_STORE].get(self.last_tag) if self.last_tag else None

    @callback
    def async_mapping_changed(self, tag_id: str) -> None:
        """Make the next scan of this tag start its media from the beginning."""
        if self.current_tag == tag_id:
            self.current_tag = None
        if tag_id == self.last_tag:
            self.draft = self.saved_mapping or TagMapping()
            self.library.reset()
            self.notify()

    async def async_tag_changed_handler(self, event: Event[EventStateChangedData]) -> None:
        """Handle state changes for the RFID tag sensor."""
        # Keep a slow repeat command from reaching the next figure's queue.
        async with self._scan_lock:
            await self._handle_scan(event)

    async def _handle_scan(self, event: Event[EventStateChangedData]) -> None:
        new_state = event.data["new_state"]
        # An offline owl tells us nothing about the tag
        if new_state is None or new_state.state == STATE_UNAVAILABLE:
            return

        tag = new_state.state
        _LOGGER.debug("%s changed to: %s", self.tag_sensor, tag)

        if tag.lower() in NO_TAG_STATES:
            self.active_tag = None
            self.library.reset()
            self.notify()
            # current_tag is kept, so the same tag can resume later
            if self.current_tag and self._player_state == STATE_PLAYING:
                await self._async_call_player("media_pause")
            return

        self.active_tag = tag
        mapping = self.hass.data[MAPPING_STORE].get(tag)
        if tag != self.last_tag:
            self.last_tag = tag
            self.draft = mapping or TagMapping()
            self.library.reset()
        self.notify()

        # An unknown tag must never resume or pause unrelated audio.
        if mapping and not mapping.enabled:
            self.current_tag = None
            return
        if mapping is None or not mapping.name.strip():
            self.current_tag = None
            _LOGGER.warning("No media mapped for tag: %s", tag)
            return

        is_same_tag = tag == self.current_tag
        if is_same_tag and self._player_state == STATE_PAUSED:
            await self._async_call_player("media_play")
        elif is_same_tag and self._player_state == STATE_PLAYING:
            # E.g. the owl lost Wi-Fi for a second: don't restart the story
            return
        else:
            self.current_tag = tag
            if not await self._async_play(mapping) and self.current_tag == tag:
                self.current_tag = None

    @property
    def _player_state(self) -> str | None:
        state = self.hass.states.get(self.media_player)
        return state.state if state else None

    async def _async_play(self, mapping: TagMapping) -> bool:
        """Start a mapped media from the beginning."""
        media_id = (mapping.media_id or mapping.name).strip()
        if mapping.type is MediaType.PLAYLIST:
            media_id = playlist_media_id(media_id)
        elif mapping.type is MediaType.FOLDER and not mapping.is_uri:
            if not self.ma_filesystem:
                _LOGGER.error("Music Assistant filesystem ID is not configured.")
                return False
            # Music Assistant expects "<filesystem>://folder/<path>"
            path = media_id.replace("\\", "/").lstrip("/")
            media_id = f"{self.ma_filesystem}://folder/{path}"

        _LOGGER.info("Playing %s '%s' on %s", mapping.type, media_id, self.media_player)
        # Default leaves an untouched player alone. Clear overrides this reader
        # enabled so the next book does not inherit a playlist's settings.
        shuffle = mapping.shuffle
        if shuffle is None and self._shuffle_on:
            shuffle = False
        repeat = mapping.repeat or ("off" if self._repeat_all else None)
        data = {
            "entity_id": self.media_player,
            "media_id": media_id,
            "media_type": mapping.type.value,
        }
        if shuffle is not None:
            data["shuffle"] = shuffle
        try:
            try:
                await self.hass.services.async_call(
                    "music_assistant", "play_media", data, blocking=True
                )
            except vol.Invalid as err:
                # Earlier action schemas can reject shuffle before dispatch.
                if shuffle is None or "shuffle" not in err.path:
                    raise
                await self.hass.services.async_call(
                    "music_assistant", "play_media",
                    {k: v for k, v in data.items() if k != "shuffle"}, blocking=True,
                )
                shuffle = await self._set_shuffle(shuffle)
        except (HomeAssistantError, vol.Invalid) as err:
            _LOGGER.error(
                "Error playing %s '%s': %s. Check that it exists in Music Assistant.",
                mapping.type,
                media_id,
                err,
            )

            return False
        if shuffle is not None:
            self._shuffle_on = shuffle
        if repeat is not None:
            try:
                await self.hass.services.async_call(
                    "media_player", "repeat_set",
                    {"entity_id": self.media_player, "repeat": repeat}, blocking=True,
                )
            except (HomeAssistantError, vol.Invalid) as err:
                _LOGGER.warning("Cannot set repeat on %s: %s", self.media_player, err)
            else:
                self._repeat_all = repeat == "all"
        return True

    async def _set_shuffle(self, shuffle: bool) -> bool | None:
        """Best effort for older Music Assistant versions."""
        try:
            await self.hass.services.async_call(
                "media_player", "shuffle_set",
                {"entity_id": self.media_player, "shuffle": shuffle}, blocking=True,
            )
        except (HomeAssistantError, vol.Invalid) as err:
            _LOGGER.warning("Cannot set shuffle on %s: %s", self.media_player, err)
            return None
        return shuffle

    async def _async_call_player(self, service: str) -> None:
        """Call a media_player service on this owl's player."""
        await self.hass.services.async_call(
            "media_player", service, {"entity_id": self.media_player}, blocking=True
        )
