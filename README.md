# 🎵 Owlbox: A DIY RFID Jukebox

<p align="center">
  <img src="docs/owlbox.png" alt="Jukebox" width="320">
</p>

The Owlbox is a simple, kid-proof jukebox powered by an ESP32, a PN532 RFID reader, and a pair of speakers. This project uses **ESPHome** for the device firmware, **Music Assistant** for playback, and **Home Assistant** for orchestration and a user-friendly interface.

---

## ✨ Features

-   **Tap-to-Play:** Present an RFID tag to start playing a Music Assistant folder, playlist, album or audiobook.
-   **Auto-Pause:** Remove the tag, and the music pauses.
-   **Smart Resume:** Present the same tag to resume, or a new tag to play new media.
-   **Tactile Controls:** A rotary encoder controls volume, and buttons handle previous/next track.
-   **Parental Mute:** A Home Assistant mute button ensures quiet time.
-   **Fully Scriptable:** Controllable from Home Assistant for endless automation possibilities.
-   **Wi-Fi Speaker:** Can also be used as a standard Wi-Fi speaker.

---

## 🧱 Hardware & Assembly

For detailed hardware, assembly, and 3D printing instructions, please see the **[Hardware Manual](docs/manual.md)**.

The core components are:
-   [Louder-ESP32S3](https://sonocotta.com/louder-esp32/)
-   PN532 RFID reader (SPI recommended)
-   Rotary encoder (e.g., Keyestudio 040)
-   2× momentary buttons
-   Passive speakers + 5V/3A power supply
-   [3D-printed enclosure](https://makerworld.com/en/models/1914879)

---

## 🚀 Software Setup Guide

### Prerequisites

This integration requires [HACS (Home Assistant Community Store)](https://hacs.xyz/docs/setup/download) to be installed in your Home Assistant instance.

### Step 1: Flash the ESPHome Firmware

1.  Use the provided `esphome/jukebox.yaml` file.
2.  Adjust the pin configuration in the YAML to match your wiring.
3.  Set `wifi_ssid`, `wifi_password` and `esphome_ap_password` in ESPHome Secrets. Generate a unique, random 20-character alphanumeric password for the recovery hotspot. Keep it separate from the home Wi-Fi password and out of Git.
4.  Compile and flash with ESPHome 2026.11.0 or later. This configuration targets the 16 MB Louder ESP32-S3. Check flash size before using it on a different board.

#### Network setup and recovery

The player uses DHCP. When upgrading from a static address, reserve the device’s Wi-Fi MAC on the router first if you need to keep its address. Check the router lease after reboot. The RFID integration uses Home Assistant entity IDs.

If Wi-Fi fails for 90 seconds, connect to the device name followed by ` Recovery` (default `rfid-jukebox Recovery`). Use the recovery password and open http://192.168.4.1/ if the portal does not appear. Select the new network and enter its password. Update ESPHome Secrets too so a future USB flash keeps the new network.

### Step 2: Install the RFID Jukebox Integration

1.  **Add the Custom Repository in HACS:**
    *   In Home Assistant, go to **HACS > Integrations**.
    *   Click the three-dot menu and select **Custom repositories**.
    *   **Repository:** `https://github.com/XtracT/rfid_jukebox`
    *   **Category:** `Integration`
    *   Click **Add**.
2.  **Install the Integration:**
    *   Find the **RFID Jukebox** integration in HACS and click **Install**.
3.  **Restart Home Assistant** to load the integration.

### Step 3: Configure the Integration

1.  Go to **Settings > Devices & Services**.
2.  Click **Add Integration** and search for **RFID Jukebox**.
3.  In the configuration window, select the following entities:
    *   **RFID Tag Sensor**: The sensor created by ESPHome that reports the RFID tag UID (e.g., `sensor.rfid_jukebox_tag`).
    *   **Music Assistant Player**: The media player entity for your jukebox (e.g., `media_player.jukebox_*`).
    *   **Music Assistant Filesystem ID**: The ID for your Music Assistant music source (e.g., `filesystem_local--tkx9ahNv`).
        *   **Tip**: To find this, set up a "local disk" music provider in Music Assistant. Then, go to **Browse > Filesystem** in the Music Assistant UI. The ID will be at the top of the page or in the URL.

**More than one jukebox?** Add the integration once per jukebox, each with its own tag sensor and player. They all share the same tag mappings.

### Step 4: Map RFID Tags to Media

1.  Scan an RFID tag on the jukebox you want to use.
2.  On that jukebox’s Home Assistant device page, choose `playlist`, `folder`, `album` or `audiobook`.
3.  Enter the name of the media (e.g., "Kids Party Time" or "audiobooks/stories_for_kids").
4.  Optionally, enter a friendly alias for the tag (e.g., "Snoopy").
5.  Press the **Map scanned tag to media** button to save the mapping.

---

### Shuffle and repeat per figure

Scan the figure, choose **Shuffle** and **Repeat**, then press **Map scanned tag to media**.
The choices apply on the next fresh start. Resuming a paused figure keeps its queue.

| Control | Choices |
| --- | --- |
| Shuffle | Default, On (random order), Off (original order) |
| Repeat | Default, All (loop the whole queue), Off (stop at the end) |

**Default** leaves the player alone unless this reader turned the option on for a
previous figure during the current integration session. In that case it switches
the option off. Choose **Off** explicitly for a book that should always play in order,
even after a restart. Both settings are optional and shared with the figure.

For the `rfid_jukebox.map_tag` action, use `shuffle: true` or `shuffle: false`
and `repeat: "all"` or `repeat: "off"`. Omit a setting for Default.

### Find a library item

Scan a figure and select a playlist, album or audiobook. Enter a title in **Library search**
and press **Search Music Assistant**. Leave the search blank to browse up to 25 items.
Choose a **Library result**, then press **Map scanned tag to media** to save.
Search alone never changes a mapping or starts playback.

The saved `name` is the display title. The optional `media_id` stores the exact Music
Assistant URI. Editing the name or media type manually clears the selected URI.
Existing names, Spotify links and manual folder paths keep working without a search.

### Manage shared figures

**Active RFID tag** shows the UID while the figure is present. **Active mapping**
shows its saved title, Disabled or Unmapped. Removing the figure clears both sensors.
The editing controls retain the last scanned tag. Saving a change updates every
reader displaying that tag, replacing any unsaved edits for the same tag.

- Turn **Mapping enabled** off to ignore future scans on all jukeboxes. Turn it back
  on to restore playback. This switch leaves the current audio alone.
- For automations, call `rfid_jukebox.set_mapping_enabled` with `tag_id` and `enabled`.
- To permanently remove a mapping from every reader, open **Developer Tools → Actions**,
  choose `rfid_jukebox.unmap_tag` and enter the exact `tag_id`. This leaves the media
  itself in Music Assistant.

### Spotify playlists

Select `playlist` and paste the full Spotify playlist share link into **Media Name**.
You can also use `spotify:playlist:<id>` or `spotify://playlist/<id>`.
The integration sends the exact playlist ID to Music Assistant. Existing playlist
names still work. If two playlists have similar names, use the link to select one.

If the logs show an unmapped tag, check that its UID matches the mapping exactly
and reload the integration after manual edits to `rfid_mappings.yaml`.
Spotify must be available to the configured Music Assistant player.

## ⚙️ Advanced Details

### How It Works

1.  **ESPHome** detects an RFID tag and publishes its UID to a `text_sensor` in Home Assistant.
2.  The **RFID Jukebox integration** maintains a mapping of tag UIDs to media files or playlists.
3.  When a known tag is detected, the integration calls the appropriate **Music Assistant** service to start playback on the jukebox.

### Mute Functionality

The firmware includes a software-based mute feature, perfect for controlling playback times. When muted, the volume is set to 0%, and the rotary encoder is disabled. This can be controlled via a Home Assistant automation (e.g., mute from 8 PM to 8 AM).

### Mapping File

Tag mappings are stored in `rfid_mappings.yaml` in your Home Assistant configuration directory. You can edit this file manually for advanced configuration. Reload the integration to apply manual edits.

```yaml
"01:23:45:67:89:AB":
  alias: "Kids' Party Mix"
  type: "playlist"
  name: "Kids Party Time"
"CD:EF:01:23:45:67":
  alias: "Bedtime Stories"
  type: "folder"
  name: "audiobooks/stories_for_kids"
```

Types: `playlist`, `album`, `audiobook` (looked up by name) and `folder` (a path in the local files provider set in the integration). To pick an exact item from a specific source, use its Music Assistant URI as the name, e.g. `audible--abc123://audiobook/B0XXXXXXX`.

---

## 🗺️ Roadmap

-   Improve reliability and startup behavior.
-   Test with **snapclient**.

---

## Collaborators

- [Petter Hoem Sletsjøe (@petterhs)](https://github.com/petterhs/rfid_jukebox/commit/4e44530) developed the library search, mapping controls and shared update notifications that inspired this integration’s implementation.
- [Isabelle Barrette (@isaaaaaaaaaa)](https://github.com/isaaaaaaaaaa) added shared RFID mappings for multiple jukeboxes, album and audiobook playback, and Music Assistant URI support. Her [shuffle implementation](https://github.com/isaaaaaaaaaa/rfid_jukebox/commit/da73c7c) inspired per-figure shuffle.
- [@Dza-byte](https://github.com/Dza-byte) added the GPIO configuration for the rotary encoder button in [#1](https://github.com/XtracT/rfid_jukebox/pull/1).
- [@jmta](https://github.com/jmta) updated the integration settings for newer Home Assistant versions in [#3](https://github.com/XtracT/rfid_jukebox/pull/3).
- [@DieterKoblenz](https://github.com/DieterKoblenz) reported the Spotify playlist issue and [@jtweaver](https://github.com/jtweaver) shared the playlist ID workaround in [#4](https://github.com/XtracT/rfid_jukebox/issues/4).

## 🤝 Contributing

PRs and issues are welcome! Feel free to add support for other boards, improve documentation, or enhance playback reliability.

---

## 🙏 Acknowledgements

-   [Phoniebox](https://phoniebox.de/index-en.html)
-   [ESPHome](https://esphome.io/)
-   [Music Assistant](https://music-assistant.io/)
-   Sonocotta’s Louder-ESP32S3 & TAS5805M component
