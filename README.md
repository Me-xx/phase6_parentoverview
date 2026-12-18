# phase6 Parent Overview (Home Assistant Custom Integration)

Zeigt den **Lernfortschritt aller Mitglieder** eines phase6-Kontos (lernen.phase-6.de) in Home
Assistant an — als Eltern-Übersicht über die phase6-Familiengruppe.

## Funktionen

- Config Flow: nur E-Mail + Passwort des phase6-Eltern-Accounts (Credentials liegen verschlüsselt
  im HA-Config-Entry). **Kein Mitgliedsname nötig** — alle Mitglieder werden automatisch erkannt.
- Mitglieder werden über die stabile `userId` identifiziert (nie über den Anzeigenamen), auch
  wenn sich dieser ändert (z. B. `Haag Matteo` → `Matteo`). Bestehende Einträge mit festem Namen
  werden beim Start einmalig auf `member_id` migriert.
- Poll alle 10 min: `GET /server.integration/familySubjectsData` +
  `GET /server.integration/userPoints?userId=<id>` (browserfrei, reines aiohttp — Login-Kette
  über Keycloak/session.phase-6.de, siehe `phase6_api.py`).
- **Pro Mitglied eine Entity pro Metrik** (Slug aus dem Anzeigenamen, z. B. `matteo`):
  - `sensor.phase6_<slug>_vokabeln_heute` — LEARNED_TODAY (Attribute: due_today, points,
    card_counts, subjects)
  - `sensor.phase6_<slug>_heute_zu_lernen` — SHOULD_PRACTICE_TODAY (heute fällig)
  - `sensor.phase6_<slug>_punkte_gesamt` — Punkte (Gamification; Hinweis: als Eltern-Account
    liefert die API nur die eigenen Punkte, `userId` wird serverseitig ignoriert)
  - `sensor.phase6_<slug>_morgen_faellig`, `..._neu_zu_lernen`, `..._in_uebung`,
    `..._aktiv_nicht_gelernt`, `..._bibliothek_gesamt`, `..._letzte_phase`
    (jeweils Summe aller `cardCounts` über die Subjects des Mitglieds)
- Neue Mitglieder erscheinen automatisch; entfernte werden beim Neuladen aus der
  Entity-Registry entfernt. Fehlt ein Mitglied in einer einzelnen API-Antwort, werden nur
  dessen Entitäten `unavailable` (Warning im Log, kein Totalausfall).

## API-Struktur (live verifiziert 2026-12-14)

`GET /server.integration/familySubjectsData` →
`{"subjects": [[memberRecord{"userId","name","groupId",...}, {"subjects": [[{"id","ownerId"},
{"subjectContent": {...}, "subjectMetadata": {...}, "groupedCardCount": {"cardCounts":
{"LEARNED_TODAY": {"cardCount": 43}, "SHOULD_PRACTICE_TODAY": {...}, ...}}}]]}], ...],
"groupsData": {...}}`

Wichtig: `subjects[i][0]` ist der Mitglied-Datensatz, `subjects[i][1].subjects` dessen Subjects.
Die `ownerId` am Subject ist nur der Verlag (`klett`/`buchner`/`phase6`), nicht das Mitglied.

## Installation

### HACS (empfohlen)
1. Repo `Me-xx/phase6_parentoverview` in HACS als benutzerdefiniertes Repository
   (Kategorie „Integration") hinzufügen.
2. Integration „phase6 Parent Overview" installieren, HA neu starten.
3. Einstellungen → Geräte & Dienste → Integration hinzufügen → „phase6", E-Mail + Passwort
   des phase6-Eltern-Accounts eingeben.

### Manuell
`custom_components/phase6/` nach `/config/custom_components/phase6/` kopieren, HA neu starten,
Integration über die UI hinzufügen.

## Hinweise

- Read-only gegen die phase6-API (nur GET/POST-Lesezugriffe), keine Schreiboperationen.
- Keine Credentials in Dateien/Logs/Commits.
- „Punkte heute" lässt sich in HA über einen 00:00-Helper + Template-Sensor als Delta bauen
  (siehe Diskussion im Projekt), die API selbst liefert kein Punkte-heute-Feld.
