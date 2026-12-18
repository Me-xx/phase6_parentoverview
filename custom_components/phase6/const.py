"""Konstanten für die phase6-Integration."""

DOMAIN = "phase6"

# CONF_MEMBER_NAME bleibt nur für die einmalige Migration bestehender Config-Einträge
# (fest startet Name -> stabile member_id); im Config Flow gibt es das Feld nicht mehr.
CONF_MEMBER_NAME = "member_name"
CONF_MEMBER_ID = "member_id"

DEFAULT_SCAN_INTERVAL_MIN = 10

BASE_URL = "https://lernen.phase-6.de"
SESSION_AUTHORIZE = "https://session.phase-6.de/session/oauth/authorize"
REDIRECT_URI = "https://lernen.phase-6.de/v2/"

# Entity-Namensschema pro Mitglied: sensor.phase6_<mitglied_slug>_vokabeln_heute
# (Slug aus dem Anzeigenamen, siehe phase6_api.member_slug)
SENSOR_NAME_LEARNED = "Vokabeln heute"
SENSOR_NAME_DUE = "Heute zu lernen"
SENSOR_NAME_POINTS = "Punkte gesamt"

# Pro Mitglied eine eigene Entity pro cardCounts-Key aus groupedCardCount
# (Summe über alle Subjects des Mitglieds). LEARNED_TODAY und SHOULD_PRACTICE_TODAY
# haben eigene Sensoren (Phase6LearnedSensor / Phase6DueSensor).
# (key, Anzeigename, Icon, Unit)
CARD_COUNT_SENSORS = [
    ("SHOULD_PRACTICE_TOMORROW", "Morgen fällig", "mdi:calendar-arrow-right", "Vokabeln"),
    ("LEARN_NEW", "Neu zu lernen", "mdi:new-box", "Vokabeln"),
    ("PRACTICE", "In Übung", "mdi:repeat", "Vokabeln"),
    ("ACTIVE_NOT_LEARNED", "Aktiv, nicht gelernt", "mdi:alert-circle-outline", "Vokabeln"),
    ("LIBRARY", "Bibliothek gesamt", "mdi:bookshelf", "Vokabeln"),
    ("LAST_PHASE", "Letzte Phase", "mdi:flag-checkered", "Vokabeln"),
]
