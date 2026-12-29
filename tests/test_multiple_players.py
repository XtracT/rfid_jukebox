"""Regression tests for the optional multi-player branch."""
import asyncio
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock

import pytest
from homeassistant.config_entries import ConfigEntryState
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.core import HomeAssistant
from custom_components.rfid_jukebox import (
    DOMAIN, MAPPING_STORE, RFIDJukebox, async_map_tag, async_migrate_entry,
)
from custom_components.rfid_jukebox.helpers import MappingStore, TagMapping, MediaType
from custom_components.rfid_jukebox.config_flow import sensor_in_use


@pytest.mark.asyncio
async def test_migration_preserves_dashboard_ids(tmp_path):
    hass = HomeAssistant(str(tmp_path))
    hass.config_entries = Mock(async_wait_initialized=AsyncMock(), async_entries=Mock(return_value=[]))
    dr.async_setup(hass)
    await dr.async_load(hass, load_empty=True)
    await er.async_load(hass, load_empty=True)
    registry = er.async_get(hass)
    entry = NS(entry_id="owl", version=1, minor_version=1,
               disabled_by=None, pref_disable_new_entities=False)
    old = {}
    for domain, key in [("select", "media_type"), ("text", "alias"),
                        ("text", "media_name_to_map"), ("button", "map_tag_button")]:
        old[key] = registry.async_get_or_create(
            domain, DOMAIN, f"{DOMAIN}_{key}", config_entry=entry
        ).entity_id
    assert await async_migrate_entry(hass, entry)
    for key, entity_id in old.items():
        assert registry.async_get(entity_id).unique_id == f"owl_{key}"
    hass.config_entries.async_update_entry.assert_called_once_with(entry, minor_version=2)


@pytest.mark.asyncio
async def test_shared_library_separate_players(tmp_path):
    hass = Mock(data={}, async_add_executor_job=asyncio.to_thread)
    hass.services.async_call = AsyncMock()
    path = tmp_path / "tags.yaml"
    store = hass.data[MAPPING_STORE] = MappingStore(hass, str(path))
    entries = [NS(entry_id=k, options={}, state=ConfigEntryState.LOADED,
                  data={"tag_sensor": f"sensor.{k}", "media_player": f"media_player.{k}"})
               for k in ("a", "b")]
    hass.config_entries.async_entries.return_value = entries
    for entry in entries:
        entry.runtime_data = RFIDJukebox(hass, entry)
    entries[0].options = dict(entries[0].data, tag_sensor="sensor.new")
    assert sensor_in_use(hass, "sensor.new", "b")
    assert not sensor_in_use(hass, "sensor.a")
    assert not sensor_in_use(hass, "sensor.new", "a")
    await asyncio.gather(
        async_map_tag(hass, "X", TagMapping(MediaType.AUDIOBOOK, "library://audiobook/1")),
        async_map_tag(hass, "Y", TagMapping(MediaType.ALBUM, "Album")),
    )
    await store.async_load()
    for entry, tag in zip(entries, "XY"):
        await entry.runtime_data.async_tag_changed_handler(NS(data={"new_state": NS(state=tag)}))
    assert [c.args[2] for c in hass.services.async_call.await_args_list] == [
        dict(entity_id="media_player.a", media_type="audiobook", media_id="library://audiobook/1"),
        dict(entity_id="media_player.b", media_type="album", media_id="Album"),
    ]
    path.write_text("invalid: [")
    assert not await store.async_set("Z", TagMapping())
    assert path.read_text() == "invalid: ["
    assert store.get("Y").name == "Album"
