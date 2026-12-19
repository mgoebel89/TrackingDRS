"""Schutz der Schuelerdaten: Kein Update darf eingetragene Ergebnisse loeschen oder veraendern.

Datenbank-Pruefung: Eine eingefrorene Datenbank (tests/daten/schuelerdaten_v<N>.sql, Schema-Version N) wird angelegt.
Danach laeuft alles, was ein Update im Container ausfuehrt: die spaeteren Migrationen und der Start des Dienstes. Jede
Zeile, die vorher da war, muss danach noch da sein, mit denselben Werten in allen Spalten, die sie vorher hatte. Neue
Tabellen, Spalten und Zeilen sind erlaubt. Die Dateien im Ordner bilder/ muessen unveraendert bleiben.

Migrations-Pruefung: Neue Migrationen (ab der juengsten eingefrorenen Version) duerfen in Tabellen mit Schuelerdaten nicht
loeschen, ueberschreiben, umbenennen oder Spalten entfernen. Ausnahmen nur in ERLAUBTE_EINGRIFFE mit Begruendung (z. B. eine
neue Spalte aus alten Werten fuellen); auch dann muss die Datenbank-Pruefung gruen bleiben.

Schlaegt etwas fehl: nicht den Test oder die eingefrorene Datei anpassen, sondern die Aenderung so bauen, dass sie nur
ergaenzt (neue Spalte/Tabelle, alte Daten bleiben stehen und lesbar). Jede neue Tabelle muss hier eingeordnet werden.
"""
import collections
import hashlib
import os
import pathlib
import re
import shutil
import tempfile
import unittest
from unittest import mock

from app import db, konten, termine

DATEN = pathlib.Path(__file__).resolve().parent / "daten"
EINGEFROREN = sorted(DATEN.glob("schuelerdaten_v*.sql"), key=lambda p: int(re.search(r"_v(\d+)", p.name).group(1)))

# Alles, was Teams eintragen oder was ihre Arbeit festhaelt (Verlauf, eingefrorene Staende): nie loeschen, nie aendern.
SCHUELERDATEN = {
    "projekt", "mitglied", "phase", "aufgabe", "zelle", "problem", "meilenstein", "version", "besprechung", "tafel",
    "eintrag", "anfrage", "nachricht", "bestellliste", "position", "datei", "hilfe", "buchung", "ereignis",
    "postit_antwort",   # Antworten der Lehrkraft am Post-it: Teil des Gespraechs mit dem Team, haengt nur an
    "sondertermin",     # Online-Besprechungen (0.27.0): Termine des Teams wie buchung, abgesagt heisst aktiv = 0
    "anhang",           # Anhaenge an Anfragen (0.29.0): Dateien von Team und Lehrkraft im Gespraech, haengt nur an
}
# Daten der Lehrkraefte und des Systems. Auch hier gilt: nur ergaenzen. Ausnahmen in ERLAUBT_VERAENDERT mit Grund.
LEHRKRAFT_UND_SYSTEM = {
    "einstellung", "lehrkraft", "abgemeldet", "projekt_lehrkraft", "projektzeit", "projekttag", "bestellfenster", "ausfall",
    "ferien", "kalender_abo", "kalender_termin", "vorlage", "gelesen", "notiz", "lehrernotiz", "lehrernotiz_gelesen",
    "besprechungsfrei", "dokument", "projekt_dokument", "projekt_tag", "lastenheft", "vertrautes_geraet",
    "warnung_erledigt",   # Warnung der Woche von der Lehrkraft ausgeblendet (0.29.0), haengt nur an
}
# Tabelle -> Grund. Nur Tabellen aus LEHRKRAFT_UND_SYSTEM. Deren Zeilen duerfen sich beim Update aendern.
ERLAUBT_VERAENDERT = {}
# (Migrationsnummer ab 1, Tabelle) -> Grund. Fuer Eingriffe, die keine vorhandenen Werte anfassen (Datenbank-Pruefung!).
ERLAUBTE_EINGRIFFE = {}

EINGRIFFE = [
    re.compile(r"\bDELETE\s+FROM\s+\"?(\w+)", re.I),
    re.compile(r"\bUPDATE\s+(?:OR\s+\w+\s+)?\"?(\w+)\"?\s+SET\b", re.I),
    re.compile(r"\bDROP\s+TABLE\s+(?:IF\s+EXISTS\s+)?\"?(\w+)", re.I),
    re.compile(r"\bALTER\s+TABLE\s+\"?(\w+)\"?\s+(?:DROP|RENAME)\b", re.I),
    re.compile(r"\b(?:INSERT\s+OR\s+)?REPLACE\s+INTO\s+\"?(\w+)", re.I),
    re.compile(r"\bCREATE\s+(?:TEMP\w*\s+)?TRIGGER\b.*?\bON\s+\"?(\w+)", re.I | re.S),
]

BILDER = {   # Dateien, auf die die eingefrorenen Daten verweisen (eintrag.bild, anfrage.bild, nachricht.bild, datei.name)
    "a1a2a3a4a5a6a7a8a9a0a1a2.jpg": b"\xff\xd8\xff\xe0 Auftrag mit Bild",
    "b1b2b3b4b5b6b7b8b9b0b1b2.jpg": b"\xff\xd8\xff\xe0 Ausleihe",
    "c1c2c3c4c5c6c7c8c9c0c1c2.png": b"\x89PNG\r\n\x1a\n Nachricht",
    "d1d2d3d4d5d6d7d8d9d0d1d2.pdf": b"%PDF-1.4 Mindmap",
    "e1e2e3e4e5e6e7e8e9e0e1e2.jpg": b"\xff\xd8\xff\xe0 Foto",
    "f1f2f3f4f5f6f7f8f9f0f1f2.png": b"\x89PNG\r\n\x1a\n verworfenes Foto",
}


def version_von(pfad):
    return int(re.search(r"_v(\d+)", pfad.name).group(1))


def anlegen(ordner, pfad):
    """Datenordner mit der eingefrorenen Datenbank auf genau deren Schema-Version (spaetere Migrationen fehlen noch)."""
    n = version_von(pfad)
    con = db.verbinden(os.path.join(ordner, "trackingdrs.sqlite"))
    try:
        with mock.patch.object(db, "MIGRATIONEN", db.MIGRATIONEN[:n]):
            db.migrieren(con)
        con.executescript(pfad.read_text(encoding="utf-8"))
        con.execute("PRAGMA foreign_keys = ON")
        assert con.execute("PRAGMA user_version").fetchone()[0] == n
        assert not con.execute("PRAGMA foreign_key_check").fetchall()
    finally:
        con.close()
    os.makedirs(os.path.join(ordner, "bilder"), exist_ok=True)
    for name, inhalt in BILDER.items():
        with open(os.path.join(ordner, "bilder", name), "wb") as f:
            f.write(inhalt)


def stand(ordner):
    """{tabelle: (spalten, Zeilen als Zaehler)} und {datei: Pruefsumme}."""
    con = db.verbinden(os.path.join(ordner, "trackingdrs.sqlite"))
    try:
        tabellen = {}
        for (name,) in con.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"):
            spalten = [z[1] for z in con.execute('PRAGMA table_info("%s")' % name)]
            zeilen = collections.Counter(tuple(z) for z in con.execute('SELECT * FROM "%s"' % name))
            tabellen[name] = (spalten, zeilen)
    finally:
        con.close()
    ordner_bilder = os.path.join(ordner, "bilder")
    dateien = {}
    if os.path.isdir(ordner_bilder):
        for name in os.listdir(ordner_bilder):
            with open(os.path.join(ordner_bilder, name), "rb") as f:
                dateien[name] = hashlib.sha256(f.read()).hexdigest()
    return tabellen, dateien


def update_ausfuehren(ordner):
    """Was im Container nach einem Update laeuft: trackingdrs-update migriert (db.oeffnen), der Dienst startet
    (Einrichtungscode, Takt mit den Versionen zum Buchungsschluss). Der Kalender-Abruf braucht Netz und bleibt aussen vor."""
    con = db.oeffnen(ordner)
    try:
        konten.einrichtungscode(con)
        termine.faellige_versionen(con)
    finally:
        con.close()


def abweichungen(vorher, nachher):
    """Liste der Verstoesse: was vorher da war und jetzt fehlt oder anders ist."""
    (tab_vorher, dat_vorher), (tab_nachher, dat_nachher) = vorher, nachher
    fehler = []
    for name, (spalten, zeilen) in sorted(tab_vorher.items()):
        if name in ERLAUBT_VERAENDERT:
            continue
        if name not in tab_nachher:
            fehler.append("Tabelle %s fehlt nach dem Update (%d Zeilen)" % (name, sum(zeilen.values())))
            continue
        spalten_neu, _ = tab_nachher[name]
        weg = [s for s in spalten if s not in spalten_neu]
        if weg:
            fehler.append("Tabelle %s: Spalten fehlen nach dem Update: %s" % (name, ", ".join(weg)))
            continue
        con_zeilen = tab_nachher[name][1]
        index = [spalten_neu.index(s) for s in spalten]
        jetzt = collections.Counter(tuple(z[i] for i in index) for z in con_zeilen.elements())
        verloren = zeilen - jetzt
        if verloren:
            beispiele = "; ".join(repr(dict(zip(spalten, z))) for z in list(verloren)[:2])
            fehler.append("Tabelle %s: %d Zeile(n) geloescht oder veraendert, z. B. %s"
                          % (name, sum(verloren.values()), beispiele[:400]))
    for name, pruefsumme in sorted(dat_vorher.items()):
        if name not in dat_nachher:
            fehler.append("Datei bilder/%s fehlt nach dem Update" % name)
        elif dat_nachher[name] != pruefsumme:
            fehler.append("Datei bilder/%s wurde veraendert" % name)
    return fehler


def eingriffe(ab):
    """Eingriffe in Tabellen mit Schuelerdaten in den Migrationen ab Nummer `ab` (ab 1 gezaehlt)."""
    funde = []
    for nummer, eintrag in enumerate(db.MIGRATIONEN, start=1):
        if nummer < ab:
            continue
        sql = eintrag[1] if isinstance(eintrag, tuple) else eintrag
        sql = re.sub(r"--[^\n]*", "", sql)
        for muster in EINGRIFFE:
            for treffer in muster.finditer(sql):
                tabelle = treffer.group(1).lower()
                if tabelle in SCHUELERDATEN and (nummer, tabelle) not in ERLAUBTE_EINGRIFFE:
                    funde.append("Migration %d: %s" % (nummer, " ".join(treffer.group(0).split())[:80]))
    return funde


class Schuelerdaten(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.ordner, True)

    def test_eingefrorene_daten_vorhanden(self):
        self.assertTrue(EINGEFROREN, "tests/daten/schuelerdaten_v*.sql fehlt")
        for pfad in EINGEFROREN:
            self.assertLessEqual(version_von(pfad), len(db.MIGRATIONEN), pfad.name)

    def test_jede_tabelle_eingeordnet(self):
        self.assertFalse(SCHUELERDATEN & LEHRKRAFT_UND_SYSTEM)
        self.assertLessEqual(set(ERLAUBT_VERAENDERT), LEHRKRAFT_UND_SYSTEM,
                             "Tabellen mit Schuelerdaten duerfen sich beim Update nie aendern")
        con = db.oeffnen(self.ordner)
        try:
            tabellen = {n for (n,) in con.execute(
                "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")}
        finally:
            con.close()
        self.assertEqual(tabellen - SCHUELERDATEN - LEHRKRAFT_UND_SYSTEM, set(),
                         "Neue Tabelle: in SCHUELERDATEN oder LEHRKRAFT_UND_SYSTEM eintragen")

    def test_eingefrorene_daten_decken_alle_tabellen_ab(self):
        for pfad in EINGEFROREN:
            with self.subTest(datei=pfad.name):
                ordner = tempfile.mkdtemp(dir=self.ordner)
                anlegen(ordner, pfad)
                leer = sorted(n for n, (_, zeilen) in stand(ordner)[0].items() if not zeilen)
                self.assertEqual(leer, [], "Tabellen ohne Beispielzeilen in %s" % pfad.name)

    def test_update_laesst_alles_stehen(self):
        for pfad in EINGEFROREN:
            with self.subTest(datei=pfad.name):
                ordner = tempfile.mkdtemp(dir=self.ordner)
                anlegen(ordner, pfad)
                vorher = stand(ordner)
                update_ausfuehren(ordner)
                update_ausfuehren(ordner)   # zweiter Start: nichts darf "nachtraeglich" aufgeraeumt werden
                self.assertEqual(abweichungen(vorher, stand(ordner)), [])

    def test_neue_migrationen_greifen_nicht_ein(self):
        ab = max(version_von(p) for p in EINGEFROREN) + 1
        self.assertEqual(eingriffe(ab), [],
                         "Migration greift in Schuelerdaten ein. Nur ergaenzen, oder mit Grund in ERLAUBTE_EINGRIFFE")


class Waechter(unittest.TestCase):
    """Die Pruefungen schlagen wirklich an: absichtliche Verstoesse als zusaetzliche Migration."""

    def setUp(self):
        self.ordner = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.ordner, True)
        self.pfad = EINGEFROREN[-1]
        self.neu = len(db.MIGRATIONEN) + 1   # Nummer der absichtlich falschen Migration, nach allen echten

    def mit_migration(self, sql, ohne_fk=False):
        anlegen(self.ordner, self.pfad)
        vorher = stand(self.ordner)
        eintrag = (db.OHNE_FK, sql) if ohne_fk else sql
        with mock.patch.object(db, "MIGRATIONEN", db.MIGRATIONEN + [eintrag]):
            update_ausfuehren(self.ordner)
            funde = eingriffe(self.neu)
        return abweichungen(vorher, stand(self.ordner)), funde

    def test_loeschen(self):
        fehler, funde = self.mit_migration("DELETE FROM problem WHERE ampel = 'r'")
        self.assertTrue(any("problem" in f and "1 Zeile" in f for f in fehler), fehler)
        self.assertTrue(funde)

    def test_ueberschreiben(self):
        fehler, funde = self.mit_migration("UPDATE zelle SET ampel = 'g' WHERE ampel = 'y'")
        self.assertTrue(any(f.startswith("Tabelle zelle") for f in fehler), fehler)
        self.assertTrue(funde)

    def test_tabelle_weg(self):
        fehler, funde = self.mit_migration("DROP TABLE tafel")
        self.assertIn("Tabelle tafel fehlt nach dem Update (1 Zeilen)", fehler)
        self.assertTrue(funde)

    def test_spalte_weg(self):
        fehler, funde = self.mit_migration("ALTER TABLE hilfe DROP COLUMN wer")
        self.assertIn("Tabelle hilfe: Spalten fehlen nach dem Update: wer", fehler)
        self.assertTrue(funde)

    def test_lehrkraftdaten_auch_geschuetzt(self):
        fehler, funde = self.mit_migration("DELETE FROM lehrernotiz WHERE dringend = 1")
        self.assertTrue(any(f.startswith("Tabelle lehrernotiz") for f in fehler), fehler)
        self.assertFalse(funde)   # die Migrations-Pruefung achtet nur auf Schuelerdaten, die Datenbank-Pruefung auf alles

    def test_ergaenzen_ist_erlaubt(self):
        fehler, funde = self.mit_migration("""
            ALTER TABLE aufgabe ADD COLUMN farbe TEXT;
            CREATE TABLE neu (id INTEGER PRIMARY KEY, text TEXT);
            INSERT INTO neu (text) SELECT titel FROM aufgabe""")
        self.assertEqual((fehler, funde), ([], []))

    def test_neuaufbau_mit_allen_daten_ist_erlaubt(self):
        """Tabelle neu aufbauen (z. B. fuer einen neuen CHECK) ist ok, wenn alles uebernommen wird und der Eingriff
        begruendet in ERLAUBTE_EINGRIFFE steht."""
        sql = """
            CREATE TABLE meilenstein_neu (id INTEGER PRIMARY KEY, projekt_id INTEGER NOT NULL REFERENCES projekt(id)
                ON DELETE CASCADE, woche TEXT NOT NULL, titel TEXT NOT NULL, verworfen INTEGER NOT NULL DEFAULT 0,
                erstellt TEXT NOT NULL, farbe TEXT);
            INSERT INTO meilenstein_neu (id, projekt_id, woche, titel, verworfen, erstellt)
                SELECT id, projekt_id, woche, titel, verworfen, erstellt FROM meilenstein;
            DROP TABLE meilenstein;
            ALTER TABLE meilenstein_neu RENAME TO meilenstein"""
        with mock.patch.dict(ERLAUBTE_EINGRIFFE, {(self.neu, "meilenstein"): "Neuaufbau, alles uebernommen"}):
            fehler, funde = self.mit_migration(sql, ohne_fk=True)
        self.assertEqual((fehler, funde), ([], []))

    def test_datei_weg(self):
        anlegen(self.ordner, self.pfad)
        vorher = stand(self.ordner)
        os.remove(os.path.join(self.ordner, "bilder", "e1e2e3e4e5e6e7e8e9e0e1e2.jpg"))
        self.assertEqual(abweichungen(vorher, stand(self.ordner)),
                         ["Datei bilder/e1e2e3e4e5e6e7e8e9e0e1e2.jpg fehlt nach dem Update"])


if __name__ == "__main__":
    unittest.main()
