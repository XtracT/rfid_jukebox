"""Playback contracts for RFID Jukebox, including issue #4."""
import asyncio
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
import yaml
from homeassistant.exceptions import HomeAssistantError

from custom_components.rfid_jukebox import MAPPING_STORE, RFIDJukebox, async_setup

PLAYLIST = "37i9dQZF1DXcBWIGoYBM5M"
PLAYER = "media_player.test"


@pytest.fixture
def box(tmp_path):
    hass = Mock(data={}, async_add_executor_job=asyncio.to_thread)
    hass.config.path.return_value = str(tmp_path / "rfid_mappings.yaml")
    hass.config_entries.async_entries.return_value = []
    hass.services.async_call = AsyncMock()
    hass.states.get.return_value.state = "idle"
    entry = SimpleNamespace(options={}, data={"tag_sensor": "sensor.tag", "media_player": PLAYER, "ma_filesystem": "local"})
    return RFIDJukebox(hass, entry)


async def seed(box, mappings):
    Path(box.hass.config.path()).write_text(yaml.safe_dump(mappings))
    await async_setup(box.hass, {})
    await box.hass.data[MAPPING_STORE].async_load()


async def scan(box, tag):
    await box.async_tag_changed_handler(
        SimpleNamespace(data={"new_state": SimpleNamespace(state=tag)})
    )


def calls(box):
    return [c.args for c in box.hass.services.async_call.await_args_list]


@pytest.mark.asyncio
@pytest.mark.parametrize(("name", "expected"), [
    ("  Rock Werchter #RW22 ", "Rock Werchter #RW22"),
    ("20 Nederlandse kinderliedjes", "20 Nederlandse kinderliedjes"),
    (f"https://open.spotify.com/playlist/{PLAYLIST}?si=123", f"spotify://playlist/{PLAYLIST}"),
    (f"https://open.spotify.com/intl-de/playlist/{PLAYLIST}/", f"spotify://playlist/{PLAYLIST}"),
    (f"spotify:playlist:{PLAYLIST}", f"spotify://playlist/{PLAYLIST}"),
    (f"spotify://playlist/{PLAYLIST}", f"spotify://playlist/{PLAYLIST}"),
    ("library://playlist/7", "library://playlist/7"),
    ("https://example.org/playlist/7", "https://example.org/playlist/7"),
])
async def test_exact_playlist_selection(box, name, expected):
    await seed(box, {"A": {"type": "playlist", "name": name}})
    await scan(box, "A")
    assert calls(box) == [("music_assistant", "play_media", {
        "entity_id": PLAYER, "media_type": "playlist", "media_id": expected,
    })]
    assert box.hass.data[MAPPING_STORE].get("A").name == name


@pytest.mark.asyncio
async def test_pause_resume_switch_and_legacy_restart(box):
    await seed(box, {"A": "Legacy", "B": {"type": "folder", "name": "/books/kids"}})
    await scan(box, "A")
    box.hass.states.get.return_value.state = "playing"
    await scan(box, "unavailable")
    assert box.last_tag == "A"
    await scan(box, "Unknown")
    box.hass.states.get.return_value.state = "paused"
    await scan(box, "A")
    box.hass.states.get.return_value.state = "idle"
    await scan(box, "A")
    await scan(box, "B")
    assert [c[1] for c in calls(box)] == [
        "play_media", "media_pause", "media_play", "play_media", "play_media"
    ]
    assert calls(box)[-1][2]["media_id"] == "local://folder/books/kids"


@pytest.mark.asyncio
async def test_failed_switch_retries_instead_of_resuming_previous_playlist(box):
    await seed(box, {"A": "First", "B": {"type": "playlist", "name": "Second"}})
    await scan(box, "A")
    box.hass.states.get.return_value.state = "paused"
    box.hass.services.async_call.side_effect = [HomeAssistantError("not found"), None]
    await scan(box, "B")
    await scan(box, "B")
    assert [c[2]["media_id"] for c in calls(box)] == ["First", "Second", "Second"]


@pytest.mark.asyncio
async def test_unmapped_tag_does_not_control_other_audio(box):
    box.hass.states.get.return_value.state = "playing"
    await seed(box, {})
    await scan(box, "Unknown")
    box.hass.states.get.return_value.state = "paused"
    await scan(box, "X")
    assert not calls(box)


@pytest.mark.asyncio
async def test_switch_while_paused_and_ignore_wifi_disconnect(box):
    await seed(box, {
        "A": {"name": "First", "type": "playlist"},
        "B": {"name": f"spotify:playlist:{PLAYLIST}", "type": "playlist"},
    })
    await scan(box, "A")
    box.hass.states.get.return_value.state = "paused"
    await scan(box, "B")
    await scan(box, "unavailable")
    assert box.current_tag == box.last_tag == "B"
    assert [c[2]["media_id"] for c in calls(box)] == ["First", f"spotify://playlist/{PLAYLIST}"]


@pytest.mark.asyncio
async def test_missing_filesystem_cannot_resume_another_queue(box):
    box.ma_filesystem = None
    await seed(box, {"F": {"name": "books", "type": "folder"}})
    box.hass.states.get.return_value.state = "paused"
    await scan(box, "F")
    await scan(box, "F")
    assert not calls(box)


@pytest.mark.asyncio
async def test_mapping_service_round_trip(box, tmp_path):
    await async_setup(box.hass, {})
    registered = box.hass.services.async_register.call_args
    assert registered.args[:2] == ("rfid_jukebox", "map_tag")
    data = registered.kwargs["schema"]({
        "tag_id": "04-AA-BB-CC-DD-EE-FF", "media_name": "Music #1", "alias": "My tag",
    })
    await registered.args[2](SimpleNamespace(data=data))
    assert yaml.safe_load((tmp_path / "rfid_mappings.yaml").read_text()) == {
        "04-AA-BB-CC-DD-EE-FF": {"name": "Music #1", "type": "playlist", "alias": "My tag"}
    }


@pytest.mark.asyncio
async def test_folder_uri_without_default_filesystem(box):
    box.ma_filesystem = None
    uri = "local://folder/books"
    await seed(box, {"F": {"name": uri, "type": "folder"}})
    await scan(box, "F")
    assert calls(box)[0][2]["media_id"] == uri
