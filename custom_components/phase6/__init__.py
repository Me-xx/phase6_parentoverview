"""phase6-Integration: Sensoren pro Mitglied, komplett in HAOS (VM 100).

Alle Mitglieder des phase6-Kontos werden dynamisch erkannt (stabile member_id statt
festem Namen). Bestehende Config-Einträge mit member_name werden beim Start einmalig
auf member_id migriert.
"""

from __future__ import annotations

import logging

from homeassistant.config_entries import ConfigEntry, ConfigEntryNotReady
from homeassistant.core import HomeAssistant

from .const import CONF_MEMBER_ID, CONF_MEMBER_NAME, DOMAIN
from .coordinator import Phase6Coordinator
from .phase6_api import Phase6AuthError

_LOGGER = logging.getLogger(__name__)

PLATFORMS = ["sensor"]


async def async_setup_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    coordinator = Phase6Coordinator(
        hass, entry,
        legacy_member_name=entry.data.get(CONF_MEMBER_NAME),
    )

    try:
        await coordinator.async_config_entry_first_refresh()
    except Phase6AuthError as exc:
        # Login fehlgeschlagen (z. B. Passwort geändert) -> Retry mit Backoff
        raise ConfigEntryNotReady(f"phase6-Login fehlgeschlagen: {exc}") from exc

    # Einmalige Migration: fester Mitgliedsname -> stabile member_id im Config-Entry
    if CONF_MEMBER_NAME in entry.data and CONF_MEMBER_ID not in entry.data \
            and coordinator.legacy_member_id:
        hass.config_entries.async_update_entry(
            entry, data={**entry.data, CONF_MEMBER_ID: coordinator.legacy_member_id})
        _LOGGER.info("phase6 Config-Entry migriert: %r -> member_id %s",
                     entry.data[CONF_MEMBER_NAME], coordinator.legacy_member_id)
    elif CONF_MEMBER_NAME in entry.data and not coordinator.legacy_member_id:
        _LOGGER.warning("phase6 Migration offen: Mitglied %r nicht in der API-Liste %s — "
                        "nächster Versuch beim nächsten Start",
                        entry.data[CONF_MEMBER_NAME],
                        (coordinator.data or {}).get("available_member_names", []))

    hass.data.setdefault(DOMAIN, {})[entry.entry_id] = coordinator

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: ConfigEntry) -> bool:
    unload_ok = await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
    if unload_ok:
        hass.data[DOMAIN].pop(entry.entry_id)
    return unload_ok
