"""Shared mapping edits and library search, with no network or physical readers."""
import asyncio
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock, Mock, patch

import pytest
import yaml
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from custom_components.rfid_jukebox import (
    MAPPING_STORE, RFIDJukebox, async_map_tag, async_setup, async_update_mapping,
)
from custom_components.rfid_jukebox.button import MapTagButton, SearchButton
from custom_components.rfid_jukebox.helpers import MediaType, TagMapping
from custom_components.rfid_jukebox.select import LibraryResult, MediaTypeSelect
from custom_components.rfid_jukebox.sensor import ActiveMapping, ActiveTag
from custom_components.rfid_jukebox.switch import MappingEnabled
from custom_components.rfid_jukebox.text import MediaNameText, SearchQuery

pytestmark = pytest.mark.asyncio


async def readers(tmp_path):
    hass = Mock(data={}, async_add_executor_job=asyncio.to_thread)
    hass.services.async_call = AsyncMock()
    hass.states.get.return_value.state = "idle"
    path = tmp_path / "tags.yaml"
    hass.config.path.return_value = str(path)
    await async_setup(hass, {})
    store = hass.data[MAPPING_STORE]
    boxes = []
    for key in ("a", "b"):
        entry = NS(entry_id=key, title=key, options={}, async_on_unload=Mock(),
                   data={"tag_sensor": f"sensor.{key}", "media_player": f"media_player.{key}"})
        box = RFIDJukebox(hass, entry)
        with patch("custom_components.rfid_jukebox.async_track_state_change_event"):
            box.async_start()
        boxes.append(box)
    return hass, store, path, *boxes


async def scan(box, tag):
    await box.async_tag_changed_handler(NS(data={"new_state": NS(state=tag)}))


async def test_shared_edit_and_unload(tmp_path):
    hass, store, path, a, b = await readers(tmp_path)
    path.write_text("X: Old\nY: Other\n")
    await store.async_load()
    await scan(a, "X")
    await scan(b, "X")
    refresh = Mock()
    b.async_add_listener(refresh)
    await async_map_tag(hass, "X", TagMapping(MediaType.PLAYLIST, "New"))
    refresh.assert_called_once()
    assert a.draft.name == b.draft.name == ActiveMapping(b).native_value == "New"
    assert hass.services.async_call.await_count == 2
    b.draft.name = "unsaved"
    await async_update_mapping(hass, "Y", False)
    assert b.draft.name == "unsaved" and a.draft.name == "New"
    b.entry.async_on_unload.call_args_list[0].args[0]()
    await async_update_mapping(hass, "X", None)
    refresh.assert_called_once()
    assert ActiveMapping(a).native_value == "Unmapped"


async def test_disable_enable_and_delete(tmp_path):
    hass, store, path, a, b = await readers(tmp_path)
    path.write_text("X: {name: Book, type: audiobook, extra: keep}\nY: Legacy\n")
    await store.async_load()
    await scan(a, "X")
    switch = MappingEnabled(a)
    switch.hass = hass
    assert switch.available and switch.is_on and ActiveTag(a).native_value == "X"
    await switch.async_turn_off()
    assert not switch.is_on and ActiveMapping(a).native_value == "Disabled"
    await async_map_tag(hass, "X", TagMapping(MediaType.AUDIOBOOK, "New book"))
    assert not switch.is_on
    hass.states.get.return_value.state = "playing"
    await scan(b, "X")
    await scan(b, "Unknown")
    assert ActiveTag(b).native_value is None
    assert hass.services.async_call.await_count == 1
    await switch.async_turn_on()
    await scan(b, "X")
    assert hass.services.async_call.await_count == 2
    assert yaml.safe_load(path.read_text())["X"]["extra"] == "keep"
    actions = {c.args[1]: c for c in hass.services.async_register.call_args_list}
    for action, data in [("set_mapping_enabled", {"tag_id": "X", "enabled": False}),
                         ("unmap_tag", {"tag_id": "X"})]:
        call = actions[action]
        await call.args[2](NS(data=call.kwargs["schema"](data)))
    assert not switch.available
    assert yaml.safe_load(path.read_text()) == {"Y": "Legacy"}


async def test_bad_edits_preserve_disk_and_memory(tmp_path):
    hass, store, path, a, _ = await readers(tmp_path)
    await async_map_tag(hass, "X", TagMapping(name="Original"))
    await scan(a, "X")
    with pytest.raises(ServiceValidationError):
        await async_map_tag(hass, "X", TagMapping(name="   "))
    with pytest.raises(HomeAssistantError):
        await async_update_mapping(hass, "missing", None)
    assert yaml.safe_load(path.read_text())["X"]["name"] == "Original"
    path.write_text("bad: [")
    for edit in (False, None, TagMapping(name="Lost")):
        with pytest.raises(HomeAssistantError):
            await async_update_mapping(hass, "X", edit)
    assert path.read_text() == "bad: ["
    assert a.draft.name == store.get("X").name == "Original"


async def test_library_selection_and_manual_override(tmp_path):
    hass, store, path, a, b = await readers(tmp_path)
    await scan(a, "X")
    await MediaTypeSelect(a).async_select_option("audiobook")
    await SearchQuery(a).async_set_value("Story")
    hass.services.async_call.return_value = {"items": [
        {"name": "Story", "uri": f"library://audiobook/{i}"} for i in (1, 2)
    ]}
    with patch("custom_components.rfid_jukebox.library.er.async_get") as registry:
        registry.return_value.async_get.return_value = NS(
            platform="music_assistant", config_entry_id="server"
        )
        await SearchButton(a).async_press()
    hass.services.async_call.assert_awaited_once_with(
        "music_assistant", "get_library",
        {"config_entry_id": "server", "search": "Story", "media_type": "audiobook", "limit": 25},
        blocking=True, return_response=True,
    )
    results = LibraryResult(a)
    assert results.options == ["Story", "Story (2)"]
    await results.async_select_option("Story (2)")
    assert not path.exists()
    button = MapTagButton(a)
    button.hass = hass
    await button.async_press()
    await store.async_load()
    await scan(b, "X")
    assert ActiveMapping(b).native_value == "Story"
    assert hass.services.async_call.await_args.args[2]["media_id"] == "library://audiobook/2"
    text = MediaNameText(a)
    await text.async_set_value("Another story")
    await button.async_press()
    assert "media_id" not in yaml.safe_load(path.read_text())["X"]


async def test_late_search_ignored(tmp_path):
    hass, _, _, a, _ = await readers(tmp_path)
    await scan(a, "X")
    with pytest.raises(ServiceValidationError):
        await a.library.search()
    await MediaTypeSelect(a).async_select_option("playlist")

    async def delayed(*args, **kwargs):
        await scan(a, "Y")
        return {"items": [{"name": "Late", "uri": "library://playlist/7"}]}

    hass.services.async_call.side_effect = delayed
    with patch.object(a.library, "_entry_id", return_value="server"):
        await a.library.search()
    assert not a.library.results and not a.draft.name


async def test_preferences_saved_and_reset(tmp_path):
    from custom_components.rfid_jukebox.select import RepeatSelect, ShuffleSelect

    hass, store, path, a, b = await readers(tmp_path)
    path.write_text("X: Music\n")
    await store.async_load()
    for box in (a, b):
        await scan(box, "X")
    shuffle, repeat = ShuffleSelect(a), RepeatSelect(a)
    assert shuffle.current_option == repeat.current_option == "Default"
    await shuffle.async_select_option("On")
    await repeat.async_select_option("All")
    assert store.get("X").shuffle is None
    button = MapTagButton(a)
    button.hass = hass
    await button.async_press()
    assert ShuffleSelect(b).current_option == "On"
    assert RepeatSelect(b).current_option == "All"
    await async_update_mapping(hass, "X", False)
    await async_update_mapping(hass, "X", True)
    await store.async_load()
    assert store.get("X").shuffle is True
    assert store.get("X").repeat == "all"
    await shuffle.async_select_option("Default")
    await repeat.async_select_option("Default")
    await button.async_press()
    assert not {"shuffle", "repeat"} & yaml.safe_load(path.read_text())["X"].keys()
    assert hass.services.async_call.await_count == 2


async def test_playlist_to_book_and_resume(tmp_path):
    hass, store, path, a, b = await readers(tmp_path)
    path.write_text("X: {name: Music, shuffle: true, repeat: all}\nY: {name: Book, type: audiobook}\n")
    await store.async_load()
    await scan(a, "X")
    await scan(b, "Y")
    hass.states.get.return_value.state = "playing"
    await scan(a, "Unknown")
    hass.states.get.return_value.state = "paused"
    await scan(a, "X")
    await scan(a, "Y")
    await scan(a, "X-missing")
    await scan(a, "Y")
    calls = [c.args for c in hass.services.async_call.await_args_list]
    assert [c[1] for c in calls] == [
        "play_media", "repeat_set", "play_media", "media_pause", "media_play",
        "play_media", "repeat_set", "play_media",
    ]
    assert calls[0][2]["shuffle"] is True
    assert calls[1][2] == {"entity_id": "media_player.a", "repeat": "all"}
    assert "shuffle" not in calls[2][2]
    assert calls[5][2]["shuffle"] is False
    assert calls[6][2] == {"entity_id": "media_player.a", "repeat": "off"}
    assert "shuffle" not in calls[7][2]


async def test_explicit_off_and_unsupported_repeat(tmp_path):
    hass, store, _, a, _ = await readers(tmp_path)
    service = hass.services.async_register.call_args
    data = service.kwargs["schema"]({
        "tag_id": "X", "media_name": "Book", "media_type": "audiobook",
        "shuffle": False, "repeat": "off",
    })
    await service.args[2](NS(data=data))
    await store.async_load()
    hass.services.async_call.side_effect = [None, HomeAssistantError("unsupported")]
    await scan(a, "X")
    assert a.current_tag == "X"
    calls = hass.services.async_call.await_args_list
    assert calls[0].args[2]["shuffle"] is False
    assert calls[1].args[2]["repeat"] == "off"


async def test_legacy_shuffle_and_failed_playback(tmp_path):
    import voluptuous as vol

    hass, _, _, a, _ = await readers(tmp_path)
    await async_map_tag(hass, "X", TagMapping(MediaType.PLAYLIST, "Music", shuffle=True))
    hass.services.async_call.side_effect = [
        vol.Invalid("unsupported", path=["shuffle"]), None, None,
        HomeAssistantError("not found"),
    ]
    await scan(a, "X")
    assert a.current_tag == "X"
    await scan(a, "X")
    assert a.current_tag is None
    calls = hass.services.async_call.await_args_list
    assert "shuffle" not in calls[1].args[2]
    assert calls[2].args == ("media_player", "shuffle_set", {
        "entity_id": "media_player.a", "shuffle": True,
    })
    assert len(calls) == 4
