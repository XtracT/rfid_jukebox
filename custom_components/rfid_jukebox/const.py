"""Constants for the RFID Jukebox integration."""
from enum import StrEnum

DOMAIN = "rfid_jukebox"

# Configuration keys
CONF_TAG_SENSOR = "tag_sensor"
CONF_MEDIA_PLAYER = "media_player"
CONF_MA_FILESYSTEM = "ma_filesystem"

# Shared by every jukebox, relative to the HA config directory
DEFAULT_MAPPING_FILE_PATH = "rfid_mappings.yaml"


class MediaType(StrEnum):
    """Media types a tag can be mapped to."""

    PLAYLIST = "playlist"
    FOLDER = "folder"
    ALBUM = "album"
    AUDIOBOOK = "audiobook"
