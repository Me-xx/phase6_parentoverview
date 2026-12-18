"""DataUpdateCoordinator: pollt phase6 (alle 10 min) für ALLE Mitglieder des Kontos.

Mitglieder werden dynamisch aus der API gelesen und über die stabile member_id
(userId) identifiziert — nie über den Anzeigenamen. Ein fehlendes Mitglied in einer
einzelnen API-Antwort wirft keinen Fehler mehr, sondern setzt nur dessen Entitäten
auf unavailable (Warning mit den tatsächlich verfügbaren Namen).
"""

from __future__ import annotations

import logging
from datetime import timedelta

import aiohttp

from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator

from .const import CONF_MEMBER_ID, DOMAIN
from .phase6_api import (Phase6ApiError, Phase6AuthError, async_family_subjects,
                        async_login, async_user_points, group_subjects_by_member,
                        match_member, member_slug, parse_family_subjects)

_LOGGER = logging.getLogger(__name__)


class Phase6Coordinator(DataUpdateCoordinator):

    def __init__(self, hass: HomeAssistant, entry, legacy_member_name: str | None = None):

        super().__init__(hass, _LOGGER, name=DOMAIN,
                         update_interval=timedelta(minutes=10))

        self.entry = entry
        # nur für die einmalige Migration eines bestehenden Config-Eintrags
        self.legacy_member_name = legacy_member_name
        self.legacy_member_id: str | None = entry.data.get(CONF_MEMBER_ID)
        self.auth: dict | None = None
        self.known_members: dict[str, str] = {}    # member_id -> Anzeigename (über Runs hinweg)
        self._members_logged: bool = False  # Diagnose-Log nur einmal pro HA-Start

    async def _async_login(self, session: aiohttp.ClientSession):
        email = self.entry.data["email"]
        password = self.entry.data["password"]
        attempts = 0
        last: Exception | None = None
        while attempts < 2:
            attempts += 1
            try:
                self.auth = await async_login(session, email, password)
                return
            except Phase6AuthError as exc:
                last = exc
                _LOGGER.warning("phase6 Login-Versuch %d/2 fehlgeschlagen: %s", attempts, exc)
        raise Phase6AuthError(f"Login nach {attempts} Versuchen fehlgeschlagen "
                               f"(evtl. Passwort geändert): {last}")

    async def _async_fetch(self) -> tuple[list[dict], dict[str, list[dict]], dict[str, int]]:
        """Login + familySubjectsData + Punkte pro Mitglied (mit Re-Login bei Ablauf)."""
        timeout = aiohttp.ClientTimeout(total=90)
        async with aiohttp.ClientSession(timeout=timeout) as session:
            if self.auth is None:
                await self._async_login(session)
            try:
                fam = await async_family_subjects(session, self.auth)
            except Phase6ApiError:
                _LOGGER.info("Session abgelaufen — Re-Login")
                self.auth = None
                await self._async_login(session)
                fam = await async_family_subjects(session, self.auth)
            members, subjects = parse_family_subjects(fam)
            grouped = group_subjects_by_member(members, subjects)
            points: dict[str, int] = {}
            for m in members:
                try:
                    p = await async_user_points(session, self.auth, str(m["id"]))
                    points[str(m["id"])] = int((p or {}).get("totalPoints") or 0)
                except Phase6ApiError as exc:
                    _LOGGER.warning("Punkte für Mitglied %s nicht abrufbar: %s",
                                    m.get("name"), exc)
                    points[str(m["id"])] = 0
        return members, grouped, points

    async def _async_update_data(self) -> dict:
        members, grouped, points = await self._async_fetch()

        available_names = [m.get("name") for m in members]
        if not self._members_logged:
            # Diagnose einmal pro HA-Start: erkannte Mitglieder mit ID + Anzeigename
            _LOGGER.info("phase6 Mitglieder erkannt: %s",
                         [(m.get("id"), m.get("name")) for m in members])
            self._members_logged = True

        # einmalige Migration: fester Name aus altem Config-Eintrag -> stabile ID
        if self.legacy_member_name and not self.legacy_member_id:
            m = match_member(members, self.legacy_member_name)
            if m is not None:
                self.legacy_member_id = str(m["id"])
                _LOGGER.info("Migration: Mitglied %r -> member_id %s",
                             self.legacy_member_name, self.legacy_member_id)
            else:
                _LOGGER.warning("Migration: Mitglied %r nicht in der API-Liste %s gefunden",
                                self.legacy_member_name, available_names)

        result_members: dict[str, dict] = {}
        for m in members:
            mid = str(m["id"])
            self.known_members[mid] = m.get("name")
            subs = grouped.get(mid, [])
            learned = sum(int(s.get("learned_today") or 0) for s in subs)
            due = sum(int(s.get("should_practice_today") or 0) for s in subs)
            card_counts = {}
            for s in subs:
                for k, v in (s.get("card_counts") or {}).items():
                    card_counts[k] = card_counts.get(k, 0) + int(v or 0)
            result_members[mid] = {
                "member_id": mid,
                "member": m.get("name"),
                "slug": member_slug(m.get("name")),
                "subjects": [{"name": s["name"], "learned_today": s["learned_today"],
                              "should_practice_today": s.get("should_practice_today", 0)}
                             for s in subs],
                "learned_today": learned,
                "due_today": due,
                "card_counts": card_counts,
                "points": points.get(mid, 0),
                "missing": False,
            }

        # bekannte Mitglieder, die in dieser API-Antwort fehlen: nicht werfen,
        # sondern nur deren Entitäten auf unavailable setzen + Warning loggen
        for mid, name in self.known_members.items():
            if mid not in result_members:
                result_members[mid] = {
                    "member_id": mid, "member": name, "slug": member_slug(name),
                    "subjects": [], "learned_today": 0, "due_today": 0,
                    "card_counts": {}, "points": 0, "missing": True,
                }
                _LOGGER.warning("phase6: Mitglied %r (id %s) fehlt in der API-Antwort — "
                                "Entitäten auf unavailable; verfügbare Mitglieder: %s",
                                name, mid, available_names)

        return {"members": result_members, "available_member_names": available_names}
