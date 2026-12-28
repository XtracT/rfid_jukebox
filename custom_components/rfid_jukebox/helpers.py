"""Helper functions for the RFID Jukebox integration."""
from __future__ import annotations

import asyncio
from collections.abc import Callable, Mapping
from dataclasses import dataclass
import logging
from typing import Any

import yaml

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.util.file import WriteError, write_utf8_file_atomic

from .const import MediaType

_LOGGER = logging.getLogger(__name__)


def get_config(entry: ConfigEntry) -> Mapping[str, Any]:
    """Return the active settings: edited options win over the initial setup."""
    return entry.options or entry.data


@dataclass(slots=True)
class TagMapping:
    """What a tag plays."""

    type: MediaType = MediaType.FOLDER
    name: str = ""
    alias: str = ""
    media_id: str = ""
    enabled: bool = True
    shuffle: bool | None = None
    repeat: str | None = None

    @classmethod
    def from_raw(cls, tag_id: str, raw: object) -> TagMapping:
        """Build from a YAML value, including the old `tag: playlist name` format."""
        if not isinstance(raw, dict):
            return cls(MediaType.PLAYLIST, str(raw or ""), tag_id)
        raw_type = raw.get("type")
        repeat = raw.get("repeat")
        if repeat is False:  # YAML also parses unquoted off as false.
            repeat = "off"
        return cls(
            MediaType(raw_type) if raw_type in MediaType else MediaType.PLAYLIST,
            str(raw.get("name") or ""),
            str(raw.get("alias") or tag_id),
            str(raw.get("media_id") or "").strip(),
            raw.get("enabled", True) is not False,
            raw.get("shuffle") if isinstance(raw.get("shuffle"), bool) else None,
            repeat if repeat in ("all", "off") else None,
        )

    @property
    def is_uri(self) -> bool:
        """A Music Assistant URI (e.g. `audible--abc://audiobook/123`) picks the exact source."""
        return "://" in (self.media_id or self.name)

    def as_dict(self) -> dict[str, Any]:
        """Return the YAML representation."""
        data: dict[str, Any] = {"type": self.type.value, "name": self.name, "alias": self.alias}
        if self.media_id:
            data["media_id"] = self.media_id
        if not self.enabled:
            data["enabled"] = False
        if self.shuffle is not None:
            data["shuffle"] = self.shuffle
        if self.repeat is not None:
            data["repeat"] = self.repeat
        return data


class MappingStore:
    """Tag mappings shared by all jukeboxes, backed by one YAML file."""

    def __init__(self, hass: HomeAssistant, file_path: str) -> None:
        """Initialize the store."""
        self._hass = hass
        self._file_path = file_path
        self._lock = asyncio.Lock()
        self._mappings: dict[str, object] = {}

        self._listeners: set[Callable[[str], None]] = set()

    def subscribe(self, listener: Callable[[str], None]) -> Callable[[], None]:
        """Register a reader until its config entry unloads."""
        self._listeners.add(listener)
        return lambda: self._listeners.discard(listener)

    def _publish(self, updated: dict[str, object]) -> None:
        previous, self._mappings = self._mappings, updated
        for tag in previous.keys() | updated.keys():
            if previous.get(tag) != updated.get(tag):
                for listener in tuple(self._listeners):
                    listener(tag)

    def get(self, tag_id: str) -> TagMapping | None:
        """Return the mapping of a tag, if any."""
        if tag_id not in self._mappings:
            return None
        return TagMapping.from_raw(tag_id, self._mappings[tag_id])

    async def async_load(self) -> None:
        """Reload the mappings, keeping the current ones if the file is invalid."""
        async with self._lock:
            try:
                updated = await self._hass.async_add_executor_job(self._read)
            except (OSError, ValueError, yaml.YAMLError) as err:
                _LOGGER.error("Error reading mapping file %s: %s", self._file_path, err)
                return
            self._publish(updated)

    async def async_set(self, tag_id: str, mapping: TagMapping | bool | None) -> bool:
        """Save, toggle (bool) or remove (None) a mapping under the same lock."""
        async with self._lock:
            try:
                updated = await self._hass.async_add_executor_job(
                    self._write, tag_id, mapping
                )
            except (OSError, ValueError, WriteError, yaml.YAMLError) as err:
                # Never overwrite a file we could not read: it may hold other tags
                _LOGGER.error("Tag %s not saved to %s: %s", tag_id, self._file_path, err)
                return False
            self._publish(updated)
        return True

    def _read(self) -> dict[str, object]:
        try:
            with open(self._file_path, encoding="utf-8") as file:
                content = yaml.safe_load(file)
        except FileNotFoundError:
            return {}
        if content is None:
            return {}
        if not isinstance(content, dict):
            raise ValueError("expected a list of `tag: mapping` entries")
        return {str(tag_id): raw for tag_id, raw in content.items()}

    def _write(self, tag_id: str, mapping: TagMapping | bool | None) -> dict[str, object]:
        mappings = self._read()
        if not isinstance(mapping, TagMapping) and tag_id not in mappings:
            raise ValueError("Unknown tag")
        previous = mappings.get(tag_id)
        if mapping is None:
            del mappings[tag_id]
        else:
            toggle = isinstance(mapping, bool)
            if isinstance(mapping, bool):
                enabled = mapping
                mapping = TagMapping.from_raw(tag_id, previous)
                mapping.enabled = enabled
            extra = dict(previous) if isinstance(previous, dict) else {}
            for key in ("media_id", "enabled", "shuffle", "repeat"):
                extra.pop(key, None)
            data = {**extra, **mapping.as_dict()}
            # A normal save must never silently re-enable a disabled figure.
            if not toggle and isinstance(previous, dict) and previous.get("enabled") is False:
                data["enabled"] = False
            mappings[tag_id] = data
        write_utf8_file_atomic(
            self._file_path,
            yaml.safe_dump(mappings, default_flow_style=False, allow_unicode=True),
        )
        return mappings
