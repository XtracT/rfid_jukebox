"""Helper functions for the RFID Jukebox integration."""
from __future__ import annotations

import asyncio
from collections.abc import Mapping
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

    @classmethod
    def from_raw(cls, tag_id: str, raw: object) -> TagMapping:
        """Build from a YAML value, including the old `tag: playlist name` format."""
        if not isinstance(raw, dict):
            return cls(MediaType.PLAYLIST, str(raw or ""), tag_id)
        raw_type = raw.get("type")
        return cls(
            MediaType(raw_type) if raw_type in MediaType else MediaType.PLAYLIST,
            str(raw.get("name") or ""),
            str(raw.get("alias") or tag_id),
        )

    @property
    def is_uri(self) -> bool:
        """A Music Assistant URI (e.g. `audible--abc://audiobook/123`) picks the exact source."""
        return "://" in self.name

    def as_dict(self) -> dict[str, str]:
        """Return the YAML representation."""
        return {"type": self.type.value, "name": self.name, "alias": self.alias}


class MappingStore:
    """Tag mappings shared by all jukeboxes, backed by one YAML file."""

    def __init__(self, hass: HomeAssistant, file_path: str) -> None:
        """Initialize the store."""
        self._hass = hass
        self._file_path = file_path
        self._lock = asyncio.Lock()
        self._mappings: dict[str, object] = {}

    def get(self, tag_id: str) -> TagMapping | None:
        """Return the mapping of a tag, if any."""
        if tag_id not in self._mappings:
            return None
        return TagMapping.from_raw(tag_id, self._mappings[tag_id])

    async def async_load(self) -> None:
        """Reload the mappings, keeping the current ones if the file is invalid."""
        async with self._lock:
            try:
                self._mappings = await self._hass.async_add_executor_job(self._read)
            except (OSError, ValueError, yaml.YAMLError) as err:
                _LOGGER.error("Error reading mapping file %s: %s", self._file_path, err)

    async def async_set(self, tag_id: str, mapping: TagMapping) -> bool:
        """Save one mapping on top of the file's current content."""
        async with self._lock:
            try:
                self._mappings = await self._hass.async_add_executor_job(
                    self._write, tag_id, mapping
                )
            except (OSError, ValueError, WriteError, yaml.YAMLError) as err:
                # Never overwrite a file we could not read: it may hold other tags
                _LOGGER.error("Tag %s not saved to %s: %s", tag_id, self._file_path, err)
                return False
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

    def _write(self, tag_id: str, mapping: TagMapping) -> dict[str, object]:
        mappings = {**self._read(), tag_id: mapping.as_dict()}
        write_utf8_file_atomic(
            self._file_path,
            yaml.safe_dump(mappings, default_flow_style=False, allow_unicode=True),
        )
        return mappings
