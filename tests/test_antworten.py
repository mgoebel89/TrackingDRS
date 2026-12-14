"""Tests fuer 0.25.0: kurze Antwort der Lehrkraft am Post-it (je Lehrkraft eine, aenderbar, auch an Problemen und im
Sheet) und Rueckfrage aus einem Post-it (Team und Lehrkraft), erledigter Vorgang klaert das Post-it."""
import json
import shutil
import tempfile
import unittest
from unittest import mock

from app import anfragen, besprechung, db, konten, projekte, sheet, tafel, termine
from app.projekte import ProjektFehler


class Antworten(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.mkdtemp()
        self.con = db.oeffnen(self.ordner)
        self.zeit = "2026-11-02T10:00:00"
        uhr = mock.patch.object(db, "jetzt", side_effect=lambda: self.zeit)
        uhr.start()
        self.addCleanup(uhr.stop)
        with db.transaktion(self.con):
            gob = konten.anlegen(self.con, "gob", "Matthias Göbel", "admin", "geheim123", vorlaeufig=False)
        self.konto = self.con.execute("SELECT * FROM lehrkraft WHERE id = ?", (gob["id"],)).fetchone()
        leute = [{"vorname": "Lena", "nachname": "Schmitt"}]
        self.pid = projekte.anlegen(self.con, "gob", "Klimaanlage", "BSMT 22b", "2026-10-26", "2027-01-04", [gob["id"]], leute)
        self.con.execute("UPDATE projekt SET erstellt = '2026-10-01T08:00:00'")
        regel = termine.regel_anlegen(self.con, gob, {
            "klasse": "BSMT 22b", "wochentag": 1, "rhythmus": "jede", "von": "08:00", "bis": "11:15", "fenster_von": "08:30",
            "fenster_bis": "10:00", "laenge": 15, "schluss_tage": 1, "schluss_zeit": "18:00",
            "gueltig_von": "2026-08-01", "gueltig_bis": "2027-07-31"})
        termine.buchen(self.con, self.pid, "team", "Team", regel, "2026-11-03", "08:45")
        self.woche = "2026-11-02"
        s = sheet.lesen(self.con, self.pid)
        self.lena = s["mitglieder"][0]["id"]
        self.phase = s["phasen"][1]["id"]

    def tearDown(self):
        self.con.close()
        shutil.rmtree(self.ordner, ignore_errors=True)

    def team(self, **d):
        return besprechung.aendern(self.con, self.pid, "team", "Team", dict(d, woche=self.woche))

    def lehrkraft(self, wer="gob", **d):
        return besprechung.aendern(self.con, self.pid, "lehrkraft", wer, dict(d, woche=self.woche))

    def board(self, **d):
        return tafel.aendern(self.con, self.pid, "gob", dict(d, woche=self.woche))

    def zettel(self):
        return {z["key"]: z for z in tafel.lesen(self.con, self.pid)["postits"]}

    def test_antwort_je_lehrkraft(self):
        eid = self.team(aktion="eintrag_neu", art="frage", text="24 V?")["eintrag_id"]
        self.board(aktion="antwort", key="e%d" % eid, text="Ja, **24 V** ist freigegeben.")
        self.zeit = "2026-11-02T10:05:00"
        self.lehrkraft(wer="rot", aktion="antwort", key="e%d" % eid, text="Sicherung nicht vergessen.")
        self.assertEqual([(a["wer"], a["text"]) for a in self.zettel()["e%d" % eid]["antworten"]],
                         [("GOB", "Ja, **24 V** ist freigegeben."), ("ROT", "Sicherung nicht vergessen.")])
        # aendern: es bleibt eine je Lehrkraft, der alte Text steht im Verlauf
        self.zeit = "2026-11-02T10:10:00"
        self.board(aktion="antwort", key="e%d" % eid, text="Ja, 24 V.")
        antw = self.zettel()["e%d" % eid]["antworten"]
        self.assertEqual([(a["wer"], a["text"]) for a in antw], [("ROT", "Sicherung nicht vergessen."), ("GOB", "Ja, 24 V.")])
        e = [x for x in besprechung.lesen(self.con, self.pid)["eintraege"] if x["id"] == eid][0]   # auch das Team sieht sie
        self.assertEqual(len(e["antworten"]), 2)
        verlauf = [json.loads(x["daten"]) for x in self.con.execute("SELECT daten FROM ereignis WHERE art = 'postit_antwort' ORDER BY id")]
        self.assertEqual(verlauf[-1]["text_alt"], "Ja, **24 V** ist freigegeben.")
        # zuruecknehmen mit leerem Text; das Team kann hier nicht schreiben
        self.lehrkraft(wer="rot", aktion="antwort", key="e%d" % eid, text="")
        self.assertEqual([a["wer"] for a in self.zettel()["e%d" % eid]["antworten"]], ["GOB"])
        with self.assertRaises(ProjektFehler):
            self.team(aktion="antwort", key="e%d" % eid, text="Danke")
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM postit_antwort").fetchone()[0], 4)   # nichts geloescht

    def test_antwort_am_problem_auch_im_sheet(self):
        aid = sheet.aendern(self.con, self.pid, "team", "Team", {"aktion": "aufgabe_neu", "phase_id": self.phase, "titel": "Lüfter",
                                                                  "verantwortlich_id": self.lena})["aufgabe_id"]
        sheet.aendern(self.con, self.pid, "team", "Team", {"aktion": "ampel", "aufgabe_id": aid, "woche": self.woche, "ampel": "r",
                                                           "problem": "zu laut", "massnahme": "anderen suchen", "verantwortlich_id": self.lena})
        self.board(aktion="antwort", aufgabe_id=aid, text="Schaut euch Noctua an.")
        p = [z for z in self.zettel().values() if z["art"] == "problem"][0]
        self.assertEqual([a["text"] for a in p["antworten"]], ["Schaut euch Noctua an."])
        a = sheet.lesen(self.con, self.pid)["phasen"][1]["aufgaben"][0]
        self.assertEqual([(x["wer"], x["text"]) for x in a["antworten"]], [("GOB", "Schaut euch Noctua an.")])
        self.assertIn("postit_antwort", [v["art"] for v in sheet.aufgabe_verlauf(self.con, self.pid, aid)])
        z = besprechung.lesen(self.con, self.pid, lehrkraft=True)["zusammenfassung"]["probleme"][0]
        self.assertEqual(len(z["antworten"]), 1)
        # Rueckfrage aus dem Problem-Post-it
        vid = self.board(aktion="anfrage", aufgabe_id=aid, titel="Welche Lüfter habt ihr verglichen?", text="Bitte Liste schicken.")["anfrage_id"]
        p = [z for z in self.zettel().values() if z["art"] == "problem"][0]
        self.assertEqual((p["anfrage"]["id"], p["anfrage"]["stand"]), (vid, "bearbeitung"))
        self.assertEqual(anfragen.vorgang(self.con, self.pid, vid)["aufgabe_id"], aid)

    def test_lehrkraft_fragt_aus_dem_post_it(self):
        eid = self.team(aktion="eintrag_neu", art="frage", text="Reicht ein **3-A**-Netzteil?")["eintrag_id"]
        vid = self.board(aktion="anfrage", key="e%d" % eid, text="Wie viel Strom ziehen die Lüfter?")["anfrage_id"]
        v = anfragen.vorgang(self.con, self.pid, vid, konto=self.konto)
        self.assertEqual((v["titel"], v["angelegt_von"], v["stand"], v["zustaendig"]["kuerzel"], v["herkunft"]),
                         ("Reicht ein 3-A-Netzteil?", "GOB", "bearbeitung", "GOB", "e%d" % eid))
        self.assertEqual([n["text"] for n in v["verlauf"] if n["art"] == "nachricht"], ["Wie viel Strom ziehen die Lüfter?"])
        self.assertEqual(anfragen.team_zaehler(self.con, self.pid)["ungelesen"], 1)   # fuer das Team neu
        self.assertEqual(self.zettel()["e%d" % eid]["anfrage"]["id"], vid)
        with self.assertRaises(ProjektFehler):   # nur eine laufende Anfrage je Post-it
            self.board(aktion="anfrage", key="e%d" % eid, text="noch eine")
        with self.assertRaises(ProjektFehler):   # die Lehrkraft muss etwas fragen
            self.board(aktion="anfrage", key="e%d" % eid, text="")
        anfragen.nachricht(self.con, self.pid, vid, "team", {"text": "Je 0,8 A."})
        anfragen.bearbeiten(self.con, self.pid, self.konto, {"anfrage_id": vid, "aktion": "status", "status": "beantwortet"})
        e = self.con.execute("SELECT * FROM eintrag WHERE id = ?", (eid,)).fetchone()
        self.assertTrue(e["erledigt"])   # Post-it geklaert
        self.assertTrue(self.zettel()["e%d" % eid]["erledigt"])
        # erledigt: eine neue Anfrage geht wieder
        self.board(aktion="anfrage", key="e%d" % eid, text="Und das Netzteil?")

    def test_team_fragt_aus_dem_post_it(self):
        idee = self.team(aktion="eintrag_neu", art="idee", text="2 Lüfter parallel")["eintrag_id"]
        vid = self.team(aktion="anfrage", key="e%d" % idee, text="Geht das mit einem Netzteil?")["anfrage_id"]
        v = anfragen.vorgang(self.con, self.pid, vid)
        self.assertEqual((v["titel"], v["text"], v["angelegt_von"], v["stand"]), ("2 Lüfter parallel", "Geht das mit einem Netzteil?", None, "offen"))
        anfragen.bearbeiten(self.con, self.pid, self.konto, {"anfrage_id": vid, "aktion": "stand", "stand": "erledigt"})
        self.assertTrue(self.con.execute("SELECT erledigt FROM eintrag WHERE id = ?", (idee,)).fetchone()[0])
        # zurueckgezogen klaert nichts, Auftraege bleiben bei erledigter Anfrage offen
        frage = self.team(aktion="eintrag_neu", art="frage", text="Gehäuse aus PLA?")["eintrag_id"]
        vid2 = self.team(aktion="anfrage", key="e%d" % frage)["anfrage_id"]
        anfragen.team_aendern(self.con, self.pid, {"anfrage_id": vid2, "aktion": "zurueckziehen"})
        self.assertIsNone(self.con.execute("SELECT erledigt FROM eintrag WHERE id = ?", (frage,)).fetchone()[0])
        auftrag = self.lehrkraft(aktion="eintrag_neu", art="auftrag", text="Datenblatt", frist="2026-11-10")["eintrag_id"]
        vid3 = self.team(aktion="anfrage", key="e%d" % auftrag, titel="Welches Datenblatt?")["anfrage_id"]
        anfragen.bearbeiten(self.con, self.pid, self.konto, {"anfrage_id": vid3, "aktion": "status", "status": "beantwortet"})
        self.assertIsNone(self.con.execute("SELECT erledigt FROM eintrag WHERE id = ?", (auftrag,)).fetchone()[0])
        self.assertEqual([e["anfrage"]["stand"] for e in besprechung.lesen(self.con, self.pid)["eintraege"] if e["id"] == auftrag], ["erledigt"])


if __name__ == "__main__":
    unittest.main()
