"""Config flow for RFID Jukebox."""
from __future__ import annotations

from collections.abc import Mapping
from typing import Any

import voluptuous as vol

from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector

from .const import CONF_MA_FILESYSTEM, CONF_MEDIA_PLAYER, CONF_TAG_SENSOR, DOMAIN
from .helpers import get_config

SETTINGS_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_TAG_SENSOR): selector.EntitySelector(
            selector.EntitySelectorConfig(domain=["sensor", "input_text"]),
        ),
        vol.Required(CONF_MEDIA_PLAYER): selector.EntitySelector(
            selector.EntitySelectorConfig(domain="media_player"),
        ),
        vol.Optional(CONF_MA_FILESYSTEM): str,
    }
)


def sensor_in_use(hass: HomeAssistant, sensor: str, exclude: str | None = None) -> bool:
    """Check active settings, including sensors changed through options."""
    return any(
        entry.entry_id != exclude and get_config(entry)[CONF_TAG_SENSOR] == sensor
        for entry in hass.config_entries.async_entries(DOMAIN)
    )


class RFIDJukeboxConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for RFID Jukebox."""

    VERSION = 1
    MINOR_VERSION = 2

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Set up one jukebox. Run it again for each extra one."""
        if user_input is not None:
            # A sensor in two entries would play each tag twice
            if sensor_in_use(self.hass, user_input[CONF_TAG_SENSOR]):
                return self.async_abort(reason="already_configured")
            player = self.hass.states.get(user_input[CONF_MEDIA_PLAYER])
            title = player.name if player else user_input[CONF_MEDIA_PLAYER]
            return self.async_create_entry(title=title, data=user_input)

        return self.async_show_form(step_id="user", data_schema=SETTINGS_SCHEMA)

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Get the options flow for this handler."""
        return RFIDJukeboxOptionsFlowHandler()


class RFIDJukeboxOptionsFlowHandler(OptionsFlow):
    """Handle an options flow for RFID Jukebox."""

    async def async_step_init(
        self, user_input: Mapping[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Manage the options."""
        if user_input is not None:
            if sensor_in_use(self.hass, user_input[CONF_TAG_SENSOR], self.config_entry.entry_id):
                return self.async_abort(reason="already_configured")
            return self.async_create_entry(data=user_input)

        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(
                SETTINGS_SCHEMA, get_config(self.config_entry)
            ),
        )
