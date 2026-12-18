"""Sensoren pro phase6-Mitglied: Lernfortschritt heute.

Neu auftauchende Mitglieder bekommen automatisch Entities (sensor.phase6_<slug>_vokabeln_heute);
beim Neuladen werden Registry-Einträge von Mitgliedern, die nicht mehr in der API-Liste stehen,
sauber entfernt. Das migrierte Bestandmitglied behält seine alten unique_ids (Verlauf bleibt).
"""

from __future__ import annotations

from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CARD_COUNT_SENSORS, DOMAIN, SENSOR_NAME_DUE, SENSOR_NAME_LEARNED, SENSOR_NAME_POINTS

_SUFFIX_LEARNED = "learned_today"
_SUFFIX_DUE = "due_today"
_SUFFIX_POINTS = "points"


async def async_setup_entry(hass: HomeAssistant, entry, async_add_entities) -> None:
    coordinator = hass.data[DOMAIN][entry.entry_id]

    def members_now() -> dict:
        return (coordinator.data or {}).get("members", {})

    def unique_ids_for(member_id: str) -> dict[str, str]:
        # migriertes Bestandmitglied: alte unique_id behalten, damit der Verlauf nicht verloren geht
        if member_id == coordinator.legacy_member_id:
            base = f"{entry.entry_id}"
        else:
            base = f"{entry.entry_id}_{member_id}"
        uids = {_SUFFIX_LEARNED: f"{base}_{_SUFFIX_LEARNED}",
                _SUFFIX_DUE: f"{base}_{_SUFFIX_DUE}",
                _SUFFIX_POINTS: f"{base}_{_SUFFIX_POINTS}"}
        for key, _name, _icon, _unit in CARD_COUNT_SENSORS:
            uids[key.lower()] = f"{base}_{key.lower()}"
        return uids

    # Registry aufräumen: Entities von Mitgliedern, die nicht mehr in der API-Liste stehen
    registry = er.async_get(hass)
    valid_uids = {uid for mid in members_now() for uid in unique_ids_for(mid).values()}
    for entity_entry in er.async_entries_for_config_entry(registry, entry.entry_id):
        if entity_entry.unique_id.startswith(f"{entry.entry_id}_") \
                and entity_entry.unique_id not in valid_uids:
            registry.async_remove(entity_entry.entity_id)

    entities: dict[str, list] = {}

    @callback
    def _add_new_members() -> None:
        new = []
        for mid, m in members_now().items():
            if mid in entities or m.get("missing"):
                continue
            uids = unique_ids_for(mid)
            member_entities = [
                Phase6LearnedSensor(coordinator, entry, mid, uids[_SUFFIX_LEARNED]),
                Phase6DueSensor(coordinator, entry, mid, uids[_SUFFIX_DUE]),
                Phase6PointsSensor(coordinator, entry, mid, uids[_SUFFIX_POINTS]),
            ]
            for key, name, icon, unit in CARD_COUNT_SENSORS:
                member_entities.append(
                    Phase6CardCountSensor(coordinator, entry, mid, uids[key.lower()],
                                         key, name, icon, unit))
            entities[mid] = member_entities
            new.extend(member_entities)
        if new:
            async_add_entities(new)

    _add_new_members()
    # Mitglieder, die später (wieder) in der API auftauchen, automatisch nachführen
    entry.async_on_unload(coordinator.async_add_listener(_add_new_members))


class _MemberEntityMixin:
    def __init__(self, coordinator, entry, member_id: str, unique_id: str):
        self.member_id = member_id
        self._attr_unique_id = unique_id
        name = (coordinator.data or {}).get("members", {}).get(member_id, {}).get("member") \
            or coordinator.known_members.get(member_id) or member_id
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id, member_id)},
            name=f"phase6 {name}",
            manufacturer="phase-6.de",
        )

    @property
    def member_data(self) -> dict:
        return (self.coordinator.data or {}).get("members", {}).get(self.member_id, {})

    @property
    def available(self) -> bool:
        # fehlendes Mitglied in einer API-Antwort -> unavailable statt Zombie-ERROR
        return super().available and not self.member_data.get("missing", False)


class Phase6LearnedSensor(_MemberEntityMixin, CoordinatorEntity, SensorEntity):

    _attr_has_entity_name = True
    _attr_name = SENSOR_NAME_LEARNED
    _attr_icon = "mdi:school"
    # numerisch deklarieren, sonst rendert die Historie Balken statt Linie
    _attr_state_class = SensorStateClass.TOTAL
    _attr_native_unit_of_measurement = "Vokabeln"

    def __init__(self, coordinator, entry, member_id: str, unique_id: str):
        CoordinatorEntity.__init__(self, coordinator)
        _MemberEntityMixin.__init__(self, coordinator, entry, member_id, unique_id)

    @property
    def native_value(self) -> int:
        return int(self.member_data.get("learned_today") or 0)

    @property
    def extra_state_attributes(self) -> dict:
        d = self.member_data
        return {
            "member": d.get("member"),
            "member_id": d.get("member_id"),
            "learned_today": d.get("learned_today", 0),
            "due_today": d.get("due_today", 0),
            "points": d.get("points", 0),
            "card_counts": d.get("card_counts", {}),
            "subjects": d.get("subjects", []),
        }


class Phase6DueSensor(_MemberEntityMixin, CoordinatorEntity, SensorEntity):
    """SHOULD_PRACTICE_TODAY-Summe pro Mitglied — die heute anstehenden/fälligen Vokabeln."""

    _attr_has_entity_name = True
    _attr_name = SENSOR_NAME_DUE
    _attr_icon = "mdi:playlist-check"
    _attr_state_class = SensorStateClass.MEASUREMENT
    _attr_native_unit_of_measurement = "Vokabeln"

    def __init__(self, coordinator, entry, member_id: str, unique_id: str):
        CoordinatorEntity.__init__(self, coordinator)
        _MemberEntityMixin.__init__(self, coordinator, entry, member_id, unique_id)

    @property
    def native_value(self) -> int:
        return int(self.member_data.get("due_today") or 0)

    @property
    def extra_state_attributes(self) -> dict:
        return {
            "member": self.member_data.get("member"),
            "member_id": self.member_data.get("member_id"),
            "subjects": self.member_data.get("subjects", []),
        }


class Phase6PointsSensor(_MemberEntityMixin, CoordinatorEntity, SensorEntity):
    """Punkte (Gamification) des Mitglieds — GET /server.integration/userPoints?userId=..."""

    _attr_has_entity_name = True
    _attr_name = SENSOR_NAME_POINTS
    _attr_icon = "mdi:star-circle-outline"
    _attr_state_class = SensorStateClass.TOTAL
    _attr_native_unit_of_measurement = "Punkte"

    def __init__(self, coordinator, entry, member_id: str, unique_id: str):
        CoordinatorEntity.__init__(self, coordinator)
        _MemberEntityMixin.__init__(self, coordinator, entry, member_id, unique_id)

    @property
    def native_value(self) -> int:
        return int(self.member_data.get("points") or 0)

    @property
    def extra_state_attributes(self) -> dict:
        return {
            "member": self.member_data.get("member"),
            "member_id": self.member_data.get("member_id"),
        }


class Phase6CardCountSensor(_MemberEntityMixin, CoordinatorEntity, SensorEntity):
    """Generischer Sensor für einen cardCounts-Key (Summe über alle Subjects des Mitglieds)."""

    _attr_has_entity_name = True
    _attr_state_class = SensorStateClass.MEASUREMENT

    def __init__(self, coordinator, entry, member_id: str, unique_id: str,
                 count_key: str, name: str, icon: str, unit: str):
        CoordinatorEntity.__init__(self, coordinator)
        _MemberEntityMixin.__init__(self, coordinator, entry, member_id, unique_id)
        self.count_key = count_key
        self._attr_name = name
        self._attr_icon = icon
        self._attr_native_unit_of_measurement = unit

    @property
    def native_value(self) -> int:
        return int((self.member_data.get("card_counts") or {}).get(self.count_key, 0))

    @property
    def extra_state_attributes(self) -> dict:
        return {
            "member": self.member_data.get("member"),
            "member_id": self.member_data.get("member_id"),
            "card_count_key": self.count_key,
            "subjects": self.member_data.get("subjects", []),
        }
