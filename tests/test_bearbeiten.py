"""Tests fuer 0.24.0: Post-its bearbeiten (Lehrkraft alles, Team eigene offene Fragen bis zur Besprechung), Abhakliste
auf dem Post-it, Problem-Post-its aendern das Sheet (neue Zeile, die alte bleibt) und Meilenstein-Titel auch im Sheet."""
import json
import shutil
import tempfile
import unittest
from unittest import mock

from app import besprechung, db, konten, projekte, sheet, tafel, termine
from app.projekte import ProjektFehler


class Bearbeiten(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.mkdtemp()
        self.con = db.oeffnen(self.ordner)
        self.zeit = "2026-11-02T10:00:00"
        uhr = mock.patch.object(db, "jetzt", side_effect=lambda: self.zeit)
        uhr.start()
        self.addCleanup(uhr.stop)
        with db.transaktion(self.con):
            self.gob = konten.anlegen(self.con, "gob", "Matthias Göbel", "admin", "geheim123", vorlaeufig=False)
        leute = [{"vorname": "Lena", "nachname": "Schmitt"}, {"vorname": "Ben", "nachname": "Weber"}]
        self.pid = projekte.anlegen(self.con, "gob", "Klimaanlage", "BSMT 22b", "2026-10-26", "2027-01-04", [self.gob["id"]], leute)
        self.con.execute("UPDATE projekt SET erstellt = '2026-10-01T08:00:00'")
        regel = termine.regel_anlegen(self.con, self.gob, {
            "klasse": "BSMT 22b", "wochentag": 1, "rhythmus": "jede", "von": "08:00", "bis": "11:15", "fenster_von": "08:30",
            "fenster_bis": "10:00", "laenge": 15, "schluss_tage": 1, "schluss_zeit": "18:00",
            "gueltig_von": "2026-08-01", "gueltig_bis": "2027-07-31"})
        termine.buchen(self.con, self.pid, "team", "Team", regel, "2026-11-03", "08:45")
        self.woche = "2026-11-02"
        s = sheet.lesen(self.con, self.pid)
        self.lena, self.ben = [m["id"] for m in s["mitglieder"]]
        self.phase = s["phasen"][1]["id"]

    def tearDown(self):
        self.con.close()
        shutil.rmtree(self.ordner, ignore_errors=True)

    def team(self, **d):
        return besprechung.aendern(self.con, self.pid, "team", "Team", dict(d, woche=self.woche))

    def lehrkraft(self, **d):
        return besprechung.aendern(self.con, self.pid, "lehrkraft", "gob", dict(d, woche=self.woche))

    def board(self, **d):
        return tafel.aendern(self.con, self.pid, "gob", dict(d, woche=self.woche))

    def eintrag(self, eid):
        return self.con.execute("SELECT * FROM eintrag WHERE id = ?", (eid,)).fetchone()

    def ereignisse(self, art):
        return [json.loads(e["daten"]) for e in self.con.execute("SELECT daten FROM ereignis WHERE art = ? ORDER BY id", (art,))]

    def test_lehrkraft_aendert_post_it_des_teams(self):
        eid = self.team(aktion="eintrag_neu", art="frage", text="24 V?")["eintrag_id"]
        self.board(aktion="eintrag_aendern", key="e%d" % eid, text="Reicht **24 V** für beide Lüfter?")
        self.assertEqual(self.eintrag(eid)["text"], "Reicht **24 V** für beide Lüfter?")
        self.assertEqual(self.eintrag(eid)["wer_art"], "team")   # bleibt das Post-it des Teams
        e = self.ereignisse("eintrag_geaendert")[-1]
        self.assertEqual((e["text_alt"], e["eintragsart"]), ("24 V?", "frage"))
        # unveraendert: kein neues Ereignis
        self.board(aktion="eintrag_aendern", key="e%d" % eid, text="Reicht **24 V** für beide Lüfter?")
        self.assertEqual(len(self.ereignisse("eintrag_geaendert")), 1)
        with self.assertRaises(ProjektFehler):
            self.board(aktion="eintrag_aendern", key="e%d" % eid, text="  ")
        with self.assertRaises(ProjektFehler):
            self.board(aktion="eintrag_aendern", key="pabc", text="x")

    def test_auftrag_frist_und_verantwortlich(self):
        eid = self.lehrkraft(aktion="eintrag_neu", art="auftrag", text="Datenblatt suchen", frist="2026-11-10")["eintrag_id"]
        self.board(aktion="eintrag_aendern", key="e%d" % eid, text="Datenblatt suchen", frist="2026-11-17", verantwortlich_id=self.ben)
        e = self.eintrag(eid)
        self.assertEqual((e["frist"], e["verantwortlich_id"]), ("2026-11-17", self.ben))
        d = self.ereignisse("eintrag_geaendert")[-1]
        self.assertEqual((d["frist_alt"], d["verantwortlich"], d["verantwortlich_alt"]), ("2026-11-10", "BW", None))
        z = {x["key"]: x for x in tafel.lesen(self.con, self.pid)["postits"]}["e%d" % eid]
        self.assertEqual((z["verantwortlich"], z["verantwortlich_id"]), ("BW", self.ben))
        with self.assertRaises(ProjektFehler):
            self.board(aktion="eintrag_aendern", key="e%d" % eid, text="x", frist="")
        # das Team darf Auftraege nicht umschreiben (nur Punkte abhaken)
        with self.assertRaises(ProjektFehler):
            self.team(aktion="eintrag_aendern", eintrag_id=eid, text="anders")

    def test_team_aendert_eigene_fragen_bis_zur_besprechung(self):
        eid = self.team(aktion="eintrag_neu", art="frage", text="24 V?")["eintrag_id"]
        self.assertTrue([e for e in besprechung.lesen(self.con, self.pid)["eintraege"] if e["id"] == eid][0]["aenderbar"])
        self.team(aktion="eintrag_aendern", eintrag_id=eid, text="24 V oder 12 V?")
        self.assertEqual(self.eintrag(eid)["text"], "24 V oder 12 V?")
        self.assertEqual(self.ereignisse("eintrag_geaendert")[-1]["text_alt"], "24 V?")
        # Auftrag-Felder ignoriert das Team
        self.team(aktion="eintrag_aendern", eintrag_id=eid, text="24 V oder 12 V?", frist="2026-12-01")
        self.assertIsNone(self.eintrag(eid)["frist"])
        lehrer = self.lehrkraft(aktion="eintrag_neu", art="frage", text="Wer misst?")["eintrag_id"]
        with self.assertRaises(ProjektFehler):
            self.team(aktion="eintrag_aendern", eintrag_id=lehrer, text="x")
        self.zeit = "2026-11-03T09:00:00"
        self.lehrkraft(aktion="abschliessen")
        self.assertFalse([e for e in besprechung.lesen(self.con, self.pid)["eintraege"] if e["id"] == eid][0]["aenderbar"])
        with self.assertRaises(ProjektFehler):
            besprechung.aendern(self.con, self.pid, "team", "Team", {"aktion": "eintrag_aendern", "eintrag_id": eid, "text": "y"})

    def test_abhakliste_auf_dem_post_it(self):
        eid = self.lehrkraft(aktion="eintrag_neu", art="auftrag", text="Vorbereiten:\n- [ ] Maße\n- [ ] Datenblatt",
                             frist="2026-11-10")["eintrag_id"]
        self.board(aktion="haken", key="e%d" % eid, nr=1, an=True)
        self.assertEqual(self.eintrag(eid)["text"], "Vorbereiten:\n- [ ] Maße\n- [x] Datenblatt")
        self.assertEqual(self.ereignisse("eintrag_haken")[-1], {"eintrag_id": eid, "eintragsart": "auftrag", "punkt": "Datenblatt", "an": True})
        self.team(aktion="haken", eintrag_id=eid, nr=0, an=True)   # Auftraege hakt auch das Team ab
        self.team(aktion="haken", eintrag_id=eid, nr=1, an=False)
        self.assertEqual(self.eintrag(eid)["text"], "Vorbereiten:\n- [x] Maße\n- [ ] Datenblatt")
        with self.assertRaises(ProjektFehler):
            self.team(aktion="haken", eintrag_id=eid, nr=5, an=True)
        ab = self.lehrkraft(aktion="eintrag_neu", art="absprache", text="- [ ] Netzteil")["eintrag_id"]
        with self.assertRaises(ProjektFehler):
            self.team(aktion="haken", eintrag_id=ab, nr=0, an=True)

    def test_meilenstein_titel_auch_im_sheet(self):
        self.board(aktion="postit", zone="meilensteine", text="**Konstruktion** fertig", meilenstein_woche="2026-11-23", x=1100, y=700)
        e = self.con.execute("SELECT * FROM eintrag WHERE art = 'meilenstein'").fetchone()
        self.assertEqual(e["text"], "Konstruktion fertig")
        self.assertTrue(e["meilenstein_id"])
        self.board(aktion="eintrag_aendern", key="e%d" % e["id"], text="Konstruktion *abgenommen*")
        self.assertEqual(self.eintrag(e["id"])["text"], "Konstruktion abgenommen")
        ms = sheet.lesen(self.con, self.pid)["meilensteine"]
        self.assertEqual([m["titel"] for m in ms], ["Konstruktion abgenommen"])
        self.assertEqual(self.ereignisse("meilenstein_geaendert")[-1]["titel_alt"], "Konstruktion fertig")
        # Eintraege von vor 0.24.0 ohne Verweis finden ihren Meilenstein ueber Titel und Woche
        self.con.execute("UPDATE eintrag SET meilenstein_id = NULL")
        self.board(aktion="eintrag_aendern", key="e%d" % e["id"], text="Konstruktion fertig")
        self.assertEqual([m["titel"] for m in sheet.lesen(self.con, self.pid)["meilensteine"]], ["Konstruktion fertig"])
        self.assertEqual(self.eintrag(e["id"])["meilenstein_id"], ms[0]["id"])

    def test_problem_post_it_aendert_das_sheet(self):
        aid = sheet.aendern(self.con, self.pid, "team", "Team", {"aktion": "aufgabe_neu", "phase_id": self.phase, "titel": "Lüfter",
                                                                  "verantwortlich_id": self.lena})["aufgabe_id"]
        sheet.aendern(self.con, self.pid, "team", "Team", {"aktion": "ampel", "aufgabe_id": aid, "woche": self.woche, "ampel": "y",
                                                           "problem": "zu laut", "massnahme": "anderen suchen", "verantwortlich_id": self.lena})
        alt = [z for z in tafel.lesen(self.con, self.pid)["postits"] if z["art"] == "problem"][0]
        self.assertEqual((alt["aufgabe_id"], alt["verantwortlich_id"]), (aid, self.lena))
        self.board(aktion="position", key=alt["key"], x=300, y=400)
        self.board(aktion="sticker", art="stern", key=alt["key"])
        with self.assertRaises(ProjektFehler):   # das Team aendert Probleme im Sheet, nicht hier
            self.team(aktion="problem_aendern", aufgabe_id=aid, problem="x", massnahme="y", verantwortlich_id=self.lena)
        self.board(aktion="problem_aendern", key=alt["key"], aufgabe_id=aid, problem="Lüfter zu laut (52 dB)",
                   massnahme="Noctua testen", verantwortlich_id=self.ben)
        # Sheet: neue Zeile oben, die alte des Teams bleibt unveraendert stehen
        pr = sheet.lesen(self.con, self.pid)["phasen"][1]["aufgaben"][0]["probleme"]
        self.assertEqual([(p["problem"], p["wer_art"]) for p in pr], [("Lüfter zu laut (52 dB)", "lehrkraft"), ("zu laut", "team")])
        self.assertEqual((pr[0]["woche"], pr[0]["ampel"], pr[0]["verantwortlich_id"]), (self.woche, "y", self.ben))
        d = self.ereignisse("problem_geaendert")[-1]
        self.assertEqual((d["aufgabe_id"], d["problem_alt"], d["verantwortlich"], d["verantwortlich_alt"]), (aid, "zu laut", "BW", "LS"))
        self.assertIn("problem_geaendert", [v["art"] for v in sheet.aufgabe_verlauf(self.con, self.pid, aid)])
        # Tafel: neuer Text, Platz und Sticker sind mitgewandert
        t = tafel.lesen(self.con, self.pid)
        neu = [z for z in t["postits"] if z["art"] == "problem"][0]
        self.assertEqual((neu["text"], neu["massnahme"], neu["geaendert_von"]), ("Lüfter zu laut (52 dB)", "Noctua testen", "gob"))
        self.assertNotEqual(neu["key"], alt["key"])
        self.assertEqual(t["positionen"][neu["key"]], [300, 400])
        self.assertEqual(t["objekte"]["sticker"][0]["key"], neu["key"])
        # gleicher Stand: nichts Neues
        self.board(aktion="problem_aendern", key=neu["key"], aufgabe_id=aid, problem="Lüfter zu laut (52 dB)",
                   massnahme="Noctua testen", verantwortlich_id=self.ben)
        self.assertEqual(len(sheet.lesen(self.con, self.pid)["phasen"][1]["aufgaben"][0]["probleme"]), 2)


if __name__ == "__main__":
    unittest.main()
