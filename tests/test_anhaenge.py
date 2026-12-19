"""Tests fuer 0.29.0: Anhaenge (PDF, Word ...) an Nachrichten der Lehrkraft an Teams, an Antworten im Verlauf und an
neuen Anfragen des Teams. Eine Datei fuer alle Teams einer Sendung, Download nur im eigenen Projekt, interne Notizen
nicht fuers Team."""
import base64
import os
import shutil
import tempfile
import unittest
from unittest import mock

from app import anfragen, anhaenge, db, extras, konten, projekte
from app.projekte import ProjektFehler

PDF = base64.b64encode(b"%PDF-1.4 Werkstattordnung").decode()


class Anhaenge(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.mkdtemp()
        self.con = db.oeffnen(self.ordner)
        uhr = mock.patch.object(db, "jetzt", side_effect=lambda: "2026-12-14T10:00:00")
        uhr.start()
        self.addCleanup(uhr.stop)
        with db.transaktion(self.con):
            gob = konten.anlegen(self.con, "gob", "Matthias Göbel", "admin", "geheim123", vorlaeufig=False)
        self.gob = self.con.execute("SELECT * FROM lehrkraft WHERE id = ?", (gob["id"],)).fetchone()
        leute = [{"vorname": "Lena", "nachname": "Schmitt"}]
        self.a = projekte.anlegen(self.con, "gob", "Klimaanlage", "BSMT 22b", "2026-10-26", "2027-01-04", [gob["id"]], leute)
        self.b = projekte.anlegen(self.con, "gob", "Hubtisch", "BSMT 22b", "2026-10-26", "2027-01-04", [gob["id"]], leute)
        self.c = projekte.anlegen(self.con, "gob", "Roboter", "BSMT 22a", "2026-10-26", "2027-01-04", [gob["id"]], leute)

    def tearDown(self):
        self.con.close()
        shutil.rmtree(self.ordner, ignore_errors=True)

    def datei(self, name="Werkstattordnung.pdf", inhalt=PDF):
        return anhaenge.schreiben(self.ordner, {"dateiname": name, "inhalt": inhalt})

    def test_nachricht_an_teams_mit_einer_datei_fuer_alle(self):
        r = anfragen.mitteilung_senden(self.con, self.gob, {"art": "wichtig", "titel": "Werkstatt", "text": "Bitte lesen.",
                                                           "projekt_ids": [self.a, self.b], "anhang": self.datei()})
        va = anfragen.vorgang(self.con, self.a, r["anfrage_ids"][0])
        vb = anfragen.vorgang(self.con, self.b, r["anfrage_ids"][1])
        aa = [n["anhang"] for n in va["verlauf"] if n["anhang"]]
        ab = [n["anhang"] for n in vb["verlauf"] if n["anhang"]]
        self.assertEqual((aa[0]["dateiname"], aa[0]["art"], aa[0]["groesse"]), ("Werkstattordnung.pdf", "PDF", 25))
        self.assertEqual(aa[0]["id"], ab[0]["id"])   # eine Datei, zwei Teams
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM anhang").fetchone()[0], 1)
        pfad, typ, name = anhaenge.datei(self.con, self.ordner, self.a, aa[0]["id"], team=True)
        with open(pfad, "rb") as f:
            self.assertEqual((typ, name, f.read(5)), ("application/pdf", "Werkstattordnung.pdf", b"%PDF-"))
        anhaenge.datei(self.con, self.ordner, self.b, aa[0]["id"], team=True)
        with self.assertRaises(ProjektFehler):   # Roboter hat die Nachricht nicht bekommen
            anhaenge.datei(self.con, self.ordner, self.c, aa[0]["id"], team=True)

    def test_antwort_nur_mit_datei_und_interne_notiz(self):
        anfragen.anlegen(self.con, self.a, {"art": "rueckfrage", "titel": "Dürfen wir 24 V nehmen?"})
        aid = anfragen.vorgaenge_team(self.con, self.a)[0]["id"]
        anfragen.nachricht(self.con, self.a, aid, "team", {"text": "", "anhang": self.datei("Schaltplan.pdf")})
        anfragen.nachricht(self.con, self.a, aid, "lehrkraft", {"text": "Notiz", "intern": True, "anhang": self.datei("Bewertung.pdf")},
                           self.gob)
        v = anfragen.vorgang(self.con, self.a, aid, konto=self.gob)
        team_anhang, intern_anhang = [n["anhang"] for n in v["verlauf"] if n["anhang"]]
        self.assertEqual(team_anhang["dateiname"], "Schaltplan.pdf")
        anhaenge.datei(self.con, self.ordner, self.a, intern_anhang["id"])   # Lehrkraft darf
        with self.assertRaises(ProjektFehler):
            anhaenge.datei(self.con, self.ordner, self.a, intern_anhang["id"], team=True)
        self.assertEqual(anfragen.vorgaenge_team(self.con, self.a)[0]["letzte"]["text"], "Anhang")
        with self.assertRaises(ProjektFehler):   # ohne Text und ohne Anhang geht nichts
            anfragen.nachricht(self.con, self.a, aid, "team", {"text": " "})

    def test_neue_anfrage_mit_datei(self):
        anfragen.anlegen(self.con, self.a, {"art": "abnahme", "titel": "Verdrahtung prüfen", "anhang": self.datei("Plan.pdf")})
        aid = anfragen.vorgaenge_team(self.con, self.a)[0]["id"]
        v = anfragen.vorgang(self.con, self.a, aid)
        self.assertEqual(v["anhang"]["dateiname"], "Plan.pdf")
        anhaenge.datei(self.con, self.ordner, self.a, v["anhang"]["id"], team=True)

    def test_dateien_pruefen(self):
        with self.assertRaises(ProjektFehler):
            self.datei("Virus.exe")
        with self.assertRaises(ProjektFehler):   # Inhalt passt nicht zur Endung
            self.datei("Bericht.docx", PDF)
        with self.assertRaises(ProjektFehler):
            self.datei("leer.pdf", "")
        info = self.datei("../../etc/Ordnung.pdf")
        self.assertEqual(info["dateiname"], "Ordnung.pdf")
        self.assertTrue(os.path.exists(info["pfad"]))
        anhaenge.verwerfen(info)
        self.assertFalse(os.path.exists(info["pfad"]))

    def test_projekt_loeschen_laesst_geteilte_datei_stehen(self):
        info = self.datei()
        r = anfragen.mitteilung_senden(self.con, self.gob, {"art": "hinweis", "titel": "Werkstatt", "text": "Info",
                                                           "projekt_ids": [self.a, self.b], "anhang": info})
        privat = self.datei("Nur Klima.pdf")
        anfragen.nachricht(self.con, self.a, r["anfrage_ids"][0], "lehrkraft", {"text": "dazu", "anhang": privat}, self.gob)
        projekte.archivieren(self.con, "gob", self.a, True)
        extras.loeschen(self.con, self.a, self.ordner, "gob", "Klimaanlage")
        self.assertTrue(os.path.exists(info["pfad"]))      # Hubtisch hat sie noch
        self.assertFalse(os.path.exists(privat["pfad"]))   # nur bei Klimaanlage: weg
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM anhang").fetchone()[0], 1)


if __name__ == "__main__":
    unittest.main()
