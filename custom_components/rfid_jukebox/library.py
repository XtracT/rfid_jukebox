"""Optional Music Assistant library lookup for a single reader."""
from __future__ import annotations

from typing import TYPE_CHECKING

from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import entity_registry as er

from .const import MediaType

if TYPE_CHECKING:
    from . import RFIDJukebox


class LibrarySearch:
    """Keep results local and discard late responses after a tag or type change."""

    def __init__(self, box: RFIDJukebox) -> None:
        self.box = box
        self.query = ""
        self.results: dict[str, tuple[str, str]] = {}
        self.selected: str | None = None
        self._generation = 0

    def reset(self) -> None:
        self._generation += 1
        self.results.clear()
        self.selected = None

    def choose(self, label: str) -> None:
        if label not in self.results:
            raise ServiceValidationError("Search again and choose a current result.")
        self.selected = label
        self.box.draft.name, self.box.draft.media_id = self.results[label]
        self.box.notify()

    def _entry_id(self) -> str:
        hass = self.box.hass
        player = er.async_get(hass).async_get(self.box.media_player)
        if player and player.platform == "music_assistant" and player.config_entry_id:
            return player.config_entry_id
        entries = hass.config_entries.async_entries("music_assistant")
        if len(entries) == 1:
            return entries[0].entry_id
        raise ServiceValidationError("Choose a Music Assistant player for this jukebox.")

    async def search(self) -> None:
        kind = self.box.draft.type
        if kind == MediaType.FOLDER:
            raise ServiceValidationError("Enter folder paths manually.")
        data = {"config_entry_id": self._entry_id(), "media_type": kind.value, "limit": 25}
        if query := self.query.strip():
            data["search"] = query
        self.reset()
        self.box.notify()
        generation = self._generation
        response = await self.box.hass.services.async_call(
            "music_assistant", "get_library", data, blocking=True, return_response=True
        )
        if generation != self._generation:
            return
        for item in (response or {}).get("items") or []:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or "").strip()
            uri = str(item.get("uri") or "").strip()
            if not name or not uri:
                continue
            label = name[:240]
            number = 1
            while label in self.results:
                number += 1
                label = f"{name[:240]} ({number})"
            self.results[label] = name, uri
        self.box.notify()
        if not self.results:
            raise ServiceValidationError("No matching library items found.")
