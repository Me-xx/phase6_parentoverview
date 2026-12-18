"""Config-Flow: Credentials werden im HA-Config-Entry gespeichert (at rest verschlüsselt).

Es gibt kein Pflichtfeld „Mitgliedsname" mehr — alle Mitglieder des phase6-Kontos werden
beim Einrichten und bei jedem Neuladen dynamisch aus der API gelesen (stabile member_id).
"""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol

from homeassistant import config_entries
from homeassistant.const import CONF_EMAIL, CONF_PASSWORD

from .const import DOMAIN

_LOGGER = logging.getLogger(__name__)

STEP_USER_SCHEMA = vol.Schema({
    vol.Required(CONF_EMAIL): str,
    vol.Required(CONF_PASSWORD): str,
})


class Phase6ConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """Nimmt die Zugangsdaten entgegen und speichert sie im Config-Entry.

    Netzwerk-Validierung bewusst NICHT im Flow (der Flow darf nicht blockieren):
    das Login wird in async_setup_entry geprüft, Fehlschlag -> ConfigEntryNotReady.
    """

    VERSION = 1
    MINOR_VERSION = 2

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> Any:
        errors: dict[str, str] = {}
        if user_input is not None:
            if not user_input.get(CONF_EMAIL) or not user_input.get(CONF_PASSWORD):
                errors["base"] = "invalid_auth"
            else:
                await self.async_set_unique_id(user_input[CONF_EMAIL].lower())
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"phase6 ({user_input[CONF_EMAIL]})",
                    data=user_input,
                )
        return self.async_show_form(step_id="user", data_schema=STEP_USER_SCHEMA, errors=errors)
