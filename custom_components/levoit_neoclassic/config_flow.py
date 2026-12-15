"""Config flow: reuse the VeSync integration's account, or sign in."""

from __future__ import annotations

from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import NeoClassicClient, VeSyncApiError, VeSyncAuthError
from .const import (
    CONF_POLL_INTERVAL,
    CONF_SOURCE_ENTRY,
    DEFAULT_POLL_INTERVAL,
    DOMAIN,
    MIN_POLL_INTERVAL,
)

VESYNC_DOMAIN = "vesync"


class NeoClassicConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a VeSync account that has NeoClassic 450S humidifiers."""

    VERSION = 1

    def _vesync_entries(self) -> dict[str, ConfigEntry]:
        return {
            entry.entry_id: entry
            for entry in self.hass.config_entries.async_entries(VESYNC_DOMAIN)
            if entry.data.get(CONF_USERNAME) and entry.data.get(CONF_PASSWORD)
        }

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if self._vesync_entries():
            return self.async_show_menu(step_id="user", menu_options=["existing", "credentials"])
        return await self.async_step_credentials()

    async def async_step_existing(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Share the login of the VeSync integration already set up."""
        entries = self._vesync_entries()
        errors: dict[str, str] = {}
        if user_input is not None:
            source = entries.get(user_input[CONF_SOURCE_ENTRY])
            if source is None:
                errors["base"] = "unknown_entry"
            else:
                username = source.data[CONF_USERNAME]
                errors = await self._validate(username, source.data[CONF_PASSWORD])
                if not errors:
                    await self.async_set_unique_id(username.strip().lower())
                    self._abort_if_unique_id_configured()
                    return self.async_create_entry(
                        title=f"NeoClassic ({username})",
                        data={CONF_SOURCE_ENTRY: source.entry_id},
                    )
        return self.async_show_form(
            step_id="existing",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_SOURCE_ENTRY, default=next(iter(entries), None)): vol.In(
                        {entry_id: entry.title for entry_id, entry in entries.items()}
                    )
                }
            ),
            errors=errors,
        )

    async def async_step_credentials(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Sign in with a VeSync email and password."""
        errors: dict[str, str] = {}
        if user_input is not None:
            username = user_input[CONF_USERNAME].strip()
            errors = await self._validate(username, user_input[CONF_PASSWORD])
            if not errors:
                await self.async_set_unique_id(username.lower())
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"NeoClassic ({username})",
                    data={CONF_USERNAME: username, CONF_PASSWORD: user_input[CONF_PASSWORD]},
                )
        return self.async_show_form(
            step_id="credentials",
            data_schema=vol.Schema(
                {vol.Required(CONF_USERNAME): str, vol.Required(CONF_PASSWORD): str}
            ),
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Enter new credentials (stored on this entry from now on)."""
        errors: dict[str, str] = {}
        if user_input is not None:
            username = user_input[CONF_USERNAME].strip()
            errors = await self._validate(username, user_input[CONF_PASSWORD])
            if not errors:
                await self.async_set_unique_id(username.lower())
                self._abort_if_unique_id_mismatch(reason="wrong_account")
                return self.async_update_reload_and_abort(
                    self._get_reauth_entry(),
                    data={CONF_USERNAME: username, CONF_PASSWORD: user_input[CONF_PASSWORD]},
                )
        return self.async_show_form(
            step_id="reauth_confirm",
            data_schema=vol.Schema(
                {vol.Required(CONF_USERNAME): str, vol.Required(CONF_PASSWORD): str}
            ),
            errors=errors,
        )

    async def _validate(self, username: str, password: str) -> dict[str, str]:
        client = NeoClassicClient(
            async_get_clientsession(self.hass), username, password, self.hass.config.time_zone
        )
        try:
            await client.login()
            devices = await client.get_devices()
        except VeSyncAuthError:
            return {"base": "invalid_auth"}
        except VeSyncApiError:
            return {"base": "cannot_connect"}
        if not devices:
            return {"base": "no_devices"}
        return {}

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return NeoClassicOptionsFlow()


class NeoClassicOptionsFlow(OptionsFlow):
    """Polling interval."""

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        if user_input is not None:
            return self.async_create_entry(data=user_input)
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(
                        CONF_POLL_INTERVAL,
                        default=self.config_entry.options.get(
                            CONF_POLL_INTERVAL, DEFAULT_POLL_INTERVAL
                        ),
                    ): vol.All(vol.Coerce(int), vol.Range(min=MIN_POLL_INTERVAL, max=900))
                }
            ),
        )
