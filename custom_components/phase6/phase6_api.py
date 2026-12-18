"""phase6-API, komplett browserfrei (nur aiohttp — läuft in HA Core ohne Playwright).

Login-Kette (entspricht dem Web-App-Flow):

  1. GET  session.phase-6.de/session/oauth/authorize?redirectUri=... -> Keycloak-Loginformular
  2. POST credentials an die Form-Action -> 302 -> session.phase-6.de/session/oauth/callback
  3. GET  callback -> 302 -> lernen.phase-6.de/v2/?session-id=<sid>  (Cookie JOSSO_SESSIONID)
  4. GET  /server.integration/jossoInfo mit X-JAUTHTOKEN=<sid> -> {p6pSessionToken, ...}
  5. API-Calls mit X-JAUTHTOKEN=<p6pSessionToken>, X-LBTOKEN=<email>, X-CLIENTID=<uuid>

Read-only: es werden nur GET/POST-Lesezugriffe auf subjectsCombined/familySubjectsData/cardList
 gemacht, keine CRUD-Operationen.

Mitglieder werden über die stabile userId identifiziert (nie über den Anzeigenamen);
 die Anzeigenamen dienen nur der Anzeige und für die einmalige Migration bestehender
 Config-Einträge (siehe match_member).
"""

from __future__ import annotations

import logging
import re
import unicodedata
import uuid
from typing import Any

import aiohttp

from .const import BASE_URL, REDIRECT_URI, SESSION_AUTHORIZE

_LOGGER = logging.getLogger(__name__)

_FORM_ACTION = re.compile(r'<form[^>]*action="([^"]+)"')


class Phase6AuthError(Exception):
    """Login fehlgeschlagen (z. B. Passwort geändert)."""


class Phase6ApiError(Exception):
    """API-Fehler / abgelaufene Session."""


class MemberNotFound(Exception):
    """Familienmitglied nicht in der phase6-Familiengruppe (nur Migration/Config-Flow)."""


async def async_login(session: aiohttp.ClientSession, email: str, password: str) -> dict:
    """Browserfreier Login; liefert {'p6pSessionToken', 'jossoSessionId', 'email', 'userDnsId'}."""
    authorize = f"{SESSION_AUTHORIZE}?redirectUri={REDIRECT_URI}"
    async with session.get(authorize, allow_redirects=True) as r:
        html = await r.text()
        if r.status != 200:
            raise Phase6AuthError(f"authorize HTTP {r.status}")
    m = _FORM_ACTION.search(html)
    if not m:
        raise Phase6AuthError("Keycloak-Loginformular nicht gefunden")
    action = m.group(1).replace("&amp;", "&")
    async with session.post(action, data={"username": email, "password": password,
                                         "credentialId": ""}, allow_redirects=False) as r:
        if r.status not in (302, 303):
            # Keycloak meldet Fehllogin mit 200 + Fehlerseite
            body = await r.text()
            if "Invalid username or password" in body or "kc-feedback-text" in body:
                raise Phase6AuthError("Login abgelehnt — E-Mail/Passwort prüfen")
            raise Phase6AuthError(f"Login POST HTTP {r.status}")
        callback_url = r.headers.get("Location", "")
    if not callback_url:
        raise Phase6AuthError("Kein Redirect nach Login")
    async with session.get(callback_url, allow_redirects=False) as r:
        if r.status not in (302, 303):
            raise Phase6AuthError(f"Callback HTTP {r.status}")
        loc = r.headers.get("Location", "")
    if "session-id=" not in loc:
        raise Phase6AuthError("Kein session-id im Redirect")
    session_id = loc.split("session-id=")[1].split("&")[0]

    headers = {"X-JAUTHTOKEN": session_id, "X-LBTOKEN": email.lower(),
               "X-CLIENTID": str(uuid.uuid4()), "accept": "application/json"}
    async with session.get(f"{BASE_URL}/server.integration/jossoInfo", headers=headers) as r:
        data = await r.json()
    if data.get("httpCode") != 200:
        raise Phase6AuthError(f"jossoInfo httpCode={data.get('httpCode')}")
    user = data.get("replyContent") or {}
    if not user.get("p6pSessionToken"):
        raise Phase6AuthError("jossoInfo lieferte keinen p6pSessionToken")
    return {
        "p6pSessionToken": user["p6pSessionToken"],
        "jossoSessionId": user.get("jossoSessionId", session_id),
        "email": user.get("email") or email,
        "userDnsId": user.get("userDnsId"),
    }


def api_headers(auth: dict) -> dict:
    return {
        "X-JAUTHTOKEN": auth.get("p6pSessionToken", ""),
        "X-LBTOKEN": (auth.get("email") or "").lower(),
        "X-CLIENTID": str(uuid.uuid4()),
        "accept": "application/json",
        "content-type": "application/json",
    }


async def async_api_get(session: aiohttp.ClientSession, auth: dict, path: str) -> Any:
    url = BASE_URL + path
    async with session.get(url, headers=api_headers(auth)) as r:
        if r.status in (401, 403):
            raise Phase6ApiError("unauthorized")
        data = await r.json(content_type=None)
    if data.get("httpCode") != 200:
        raise Phase6ApiError(f"httpCode={data.get('httpCode')}")
    return data.get("replyContent")


async def async_family_subjects(session: aiohttp.ClientSession, auth: dict) -> dict:
    """Vollständige Antwort der phase6-API: Mitgliederliste + Subjects aller Mitglieder."""
    return await async_api_get(session, auth, "/server.integration/familySubjectsData") or {}


async def async_user_points(session: aiohttp.ClientSession, auth: dict, user_id: str) -> dict:
    """Punkte (Gamification) eines Mitglieds: GET userPoints?userId=... -> {totalPoints, pointsActions}."""
    return await async_api_get(session, auth,
                               f"/server.integration/userPoints?userId={user_id}") or {}


def normalize_name(name: str | None) -> str:
    """Whitespace kollabieren + casefold — für robustes Namens-Matching."""
    return " ".join((name or "").split()).casefold()


def match_member(members: list[dict], name: str) -> dict | None:
    """Robustes Namens-Matching (nur Migration): exakt -> case-insensitive -> normalisiert
    -> Substring in beide Richtungen (z. B. alt 'Haag Matteo' vs. neu 'Matteo')."""
    if not name:
        return None
    for m in members:
        if (m.get("name") or "") == name:
            return m
    for m in members:
        if (m.get("name") or "").casefold() == name.casefold():
            return m
    norm = normalize_name(name)
    for m in members:
        if normalize_name(m.get("name")) == norm:
            return m
    for m in members:
        cand = normalize_name(m.get("name"))
        if cand and (cand in norm or norm in cand):
            return m
    return None


def member_slug(name: str | None) -> str:
    """Anzeigename -> Entity-Slug: klein, Umlaute/Sonderzeichen normalisiert.

    'Haag Matteo' -> 'haag_matteo', 'Atréju Ha ag' -> 'atreju_ha_ag'
    """
    n = unicodedata.normalize("NFKD", name or "")
    n = n.encode("ascii", "ignore").decode("ascii")
    n = re.sub(r"[^a-z0-9]+", "_", n.lower()).strip("_")
    return n or "mitglied"


def _is_member_record(o: Any) -> bool:
    return isinstance(o, dict) and bool(o.get("userId")) and bool(o.get("name"))


def parse_family_subjects(data: dict) -> tuple[list[dict], list[dict]]:
    """(members, subjects) aus familySubjectsData. subjects mit learned_today (LEARNED_TODAY).

    Mitglieder carry their stable id as 'id' (from userId) — never rely on 'name'.
    Jedes Subject bekommt 'memberId', sobald die API es einem Mitglied zuordnet.

    Tatsaechliche Struktur (live verifiziert 2026-12-14):
        {"subjects": [[memberRecord, {"subjects": [subject, ...]}], ...], "groupsData": {...}}
    """
    members: list[dict] = []
    subjects: list[dict] = []
    seen_member_ids: set = set()

    def add_member(o: dict) -> str:
        mid = str(o["userId"])
        if mid not in seen_member_ids:
            seen_member_ids.add(mid)
            members.append({"id": mid, "userId": o.get("userId"),
                            "name": o.get("name"), "groupId": o.get("groupId")})
        return mid

    def walk(o: Any, member_id: str | None = None):
        if isinstance(o, dict):
            if "subjectContent" in o and "subjectMetadata" in o:
                sc = o.get("subjectContent") or {}
                sm = o.get("subjectMetadata") or {}
                counts = (o.get("groupedCardCount") or {}).get("cardCounts") or {}
                subjects.append({
                    "id": (sm.get("subjectIdToOwner") or {}).get("id") or o.get("id"),
                    "ownerId": (sm.get("subjectIdToOwner") or {}).get("ownerId")
                               or sm.get("ownerId") or o.get("ownerId"),
                    "memberId": member_id,
                    "name": sc.get("name"),
                    "primaryLang": sc.get("primaryLang"),
                    "secondaryLang": sc.get("secondaryLang"),
                    "learned_today": (counts.get("LEARNED_TODAY") or {}).get("cardCount", 0),
                    "should_practice_today": (counts.get("SHOULD_PRACTICE_TODAY") or {}).get("cardCount", 0),
                    "card_counts": {k: (v or {}).get("cardCount", 0) for k, v in counts.items()},
                    "last_practiced": sm.get("lastPracticedDate"),
                })
                return
            if _is_member_record(o):
                add_member(o)
            for v in o.values():
                walk(v, member_id)
        elif isinstance(o, list):
            # pro Mitglied: [memberRecord, {"subjects": [subject, ...]}]
            if len(o) >= 2 and _is_member_record(o[0]) and isinstance(o[1], dict) \
                    and isinstance(o[1].get("subjects"), list):
                mid = add_member(o[0])
                for s in o[1]["subjects"]:
                    walk(s, mid)
                for v in o[2:]:
                    walk(v, mid)
            else:
                for v in o:
                    walk(v, member_id)

    walk(data)
    return members, subjects


def group_subjects_by_member(members: list[dict], subjects: list[dict]) -> dict[str, list[dict]]:
    """Subjects pro Mitglied (member_id -> subjects).

    Priorität: memberId aus der API-Struktur -> ownerId (falls sie eine userId ist)
    -> bei nur einem Mitglied alle übrigen Subjects diesem zuordnen.
    """
    grouped: dict[str, list[dict]] = {str(m["id"]): [] for m in members}
    unmatched: list[dict] = []
    for s in subjects:
        mid = s.get("memberId")
        owner = s.get("ownerId")
        if mid is not None and str(mid) in grouped:
            grouped[str(mid)].append(s)
        elif owner is not None and str(owner) in grouped:
            grouped[str(owner)].append(s)
        else:
            unmatched.append(s)
    if unmatched and len(members) == 1:
        grouped[str(members[0]["id"])].extend(unmatched)
    return grouped
