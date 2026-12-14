"""Tests fuer 0.26.0: Nachrichten der Lehrkraft an Teams (Hinweis, Frage an euch, Wichtig). Je Team ein eigener Vorgang,
Stand je Team fuer die Lehrkraft, Balken auf der Startseite des Teams bis zur Bestaetigung."""
import shutil
import tempfile
import unittest
from unittest import mock

from app import anfragen, db, konten, projekte
from app.projekte import ProjektFehler


class Mitteilungen(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.mkdtemp()
        self.con = db.oeffnen(self.ordner)
        self.zeit = "2026-12-14T10:00:00"
        uhr = mock.patch.object(db, "jetzt", side_effect=lambda: self.zeit)
        uhr.start()
        self.addCleanup(uhr.stop)
        with db.transaktion(self.con):
            gob = konten.anlegen(self.con, "gob", "Matthias Göbel", "admin", "geheim123", vorlaeufig=False)
            rot = konten.anlegen(self.con, "rot", "Anna Roth", "lehrkraft", "geheim123", vorlaeufig=False)
        self.gob = self.con.execute("SELECT * FROM lehrkraft WHERE id = ?", (gob["id"],)).fetchone()
        self.rot = self.con.execute("SELECT * FROM lehrkraft WHERE id = ?", (rot["id"],)).fetchone()
        leute = [{"vorname": "Lena", "nachname": "Schmitt"}]
        self.a = projekte.anlegen(self.con, "gob", "Klimaanlage", "BSMT 22b", "2026-10-26", "2027-01-04", [gob["id"]], leute)
        self.b = projekte.anlegen(self.con, "gob", "Hubtisch", "BSMT 22b", "2026-10-26", "2027-01-04", [gob["id"]], leute)
        self.c = projekte.anlegen(self.con, "gob", "Roboter", "BSMT 22a", "2026-10-26", "2027-01-04", [rot["id"]], leute)

    def tearDown(self):
        self.con.close()
        shutil.rmtree(self.ordner, ignore_errors=True)

    def senden(self, art, ids, titel="Werkstatt", text="Morgen ist die Werkstatt zu."):
        return anfragen.mitteilung_senden(self.con, self.gob, {"art": art, "titel": titel, "text": text, "projekt_ids": ids})

    def test_senden_je_team_ein_vorgang(self):
        self.assertEqual([p["titel"] for p in anfragen.empfaenger(self.con, self.gob)], ["Hubtisch", "Klimaanlage"])
        r = self.senden("hinweis", [self.a, self.b])
        self.assertEqual(len(r["anfrage_ids"]), 2)
        v = anfragen.vorgang(self.con, self.a, r["anfrage_ids"][0], konto=self.gob)
        self.assertEqual((v["mitteilung"], v["stand"], v["zustaendig"]["kuerzel"], v["angelegt_von"]), ("hinweis", "bearbeitung", "GOB", "GOB"))
        self.assertEqual([n["text"] for n in v["verlauf"] if n["art"] == "nachricht"], ["Morgen ist die Werkstatt zu."])
        self.assertEqual([(g["projekt"], g["zustand"]) for g in v["gesendet_an"]], [("Klimaanlage", "offen"), ("Hubtisch", "offen")])
        # beim Team: oben auf der Startseite und als neue Antwort gezaehlt; das andere Team hat seinen eigenen Vorgang
        z = anfragen.team_zaehler(self.con, self.a)
        self.assertEqual((z["ungelesen"], [m["titel"] for m in z["mitteilungen"]]), (1, ["Werkstatt"]))
        self.assertEqual(z["mitteilungen"][0]["von"], "GOB")
        self.assertEqual(len(anfragen.vorgaenge_team(self.con, self.b)), 1)
        self.assertEqual(anfragen.zaehler(self.con, self.gob)["ungelesen"], 0)   # eigene Nachricht: nichts Neues fuer GOB

    def test_nur_eigene_teams_und_pflichtangaben(self):
        with self.assertRaises(ProjektFehler):
            self.senden("hinweis", [self.a, self.c])   # Roboter betreut GOB nicht
        with self.assertRaises(ProjektFehler):
            self.senden("hinweis", [])
        with self.assertRaises(ProjektFehler):
            self.senden("bunt", [self.a])
        with self.assertRaises(ProjektFehler):
            self.senden("frage", [self.a], text="")
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM anfrage").fetchone()[0], 0)

    def test_hinweis_und_wichtig_bestaetigen(self):
        h = self.senden("hinweis", [self.a])["anfrage_ids"][0]
        w = self.senden("wichtig", [self.a], titel="Schutzbrille")["anfrage_ids"][0]
        self.assertEqual([m["art"] for m in anfragen.team_zaehler(self.con, self.a)["mitteilungen"]], ["wichtig", "hinweis"])
        anfragen.vorgang(self.con, self.a, h)   # Team oeffnet den Hinweis: geoeffnet, aber noch nicht gelesen bestaetigt
        self.assertEqual(anfragen.vorgang(self.con, self.a, h, konto=self.gob)["gesendet_an"][0]["zustand"], "geoeffnet")
        self.zeit = "2026-12-14T10:05:00"
        anfragen.team_aendern(self.con, self.a, {"anfrage_id": h, "aktion": "bestaetigen"})
        anfragen.team_aendern(self.con, self.a, {"anfrage_id": w, "aktion": "bestaetigen"})
        anfragen.team_aendern(self.con, self.a, {"anfrage_id": w, "aktion": "bestaetigen"})   # zweimal schadet nicht
        self.assertEqual(anfragen.team_zaehler(self.con, self.a)["mitteilungen"], [])
        v = anfragen.vorgang(self.con, self.a, w, konto=self.gob)
        self.assertEqual((v["stand"], v["bestaetigt"], v["gesendet_an"][0]["zustand"]), ("erledigt", "2026-12-14T10:05:00", "gelesen"))
        self.assertEqual(anfragen.zaehler(self.con, self.gob)["ungelesen"], 0)   # Bestaetigen meldet nichts
        arten = [e["art"] for e in self.con.execute("SELECT art FROM ereignis WHERE projekt_id = ? ORDER BY id", (self.a,))]
        self.assertEqual(arten.count("mitteilung_bestaetigt"), 2)

    def test_frage_nur_mit_antwort(self):
        f = self.senden("frage", [self.a, self.b], titel="Wer fehlt morgen?", text="Bitte kurz melden.")["anfrage_ids"]
        with self.assertRaises(ProjektFehler):
            anfragen.team_aendern(self.con, self.a, {"anfrage_id": f[0], "aktion": "bestaetigen"})
        anfragen.nachricht(self.con, self.a, f[0], "team", {"text": "Niemand."})
        self.assertEqual(anfragen.team_zaehler(self.con, self.a)["mitteilungen"], [])
        self.assertEqual(len(anfragen.team_zaehler(self.con, self.b)["mitteilungen"]), 1)
        self.assertEqual(anfragen.zaehler(self.con, self.gob)["ungelesen"], 1)   # Antwort ist neu fuer GOB
        v = anfragen.vorgang(self.con, self.a, f[0], konto=self.gob)
        self.assertEqual(v["stand"], "bearbeitung")   # die Lehrkraft kann weiter antworten
        self.assertEqual([g["zustand"] for g in v["gesendet_an"]], ["beantwortet", "offen"])
        # erledigt die Lehrkraft eine Frage ohne Antwort, verschwindet der Balken auch beim anderen Team
        anfragen.bearbeiten(self.con, self.b, self.gob, {"anfrage_id": f[1], "aktion": "stand", "stand": "erledigt"})
        self.assertEqual(anfragen.team_zaehler(self.con, self.b)["mitteilungen"], [])

    def test_andere_lehrkraft_sieht_nur_ihre_teams(self):
        with db.transaktion(self.con):
            self.con.execute("INSERT INTO projekt_lehrkraft (projekt_id, lehrkraft_id) VALUES (?, ?)", (self.a, self.rot["id"]))
        aid = self.senden("hinweis", [self.a, self.b])["anfrage_ids"][0]
        v = anfragen.vorgang(self.con, self.a, aid, konto=self.rot)
        self.assertEqual([g["projekt"] for g in v["gesendet_an"]], ["Klimaanlage"])


if __name__ == "__main__":
    unittest.main()
