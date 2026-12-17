"""Tests fuer Online-Besprechungen (0.27.0): die Lehrkraft legt jederzeit einen Termin an, auch ausserhalb der Projekttage.
Er ist eine eigene Besprechung mit eigener Tafel und eigenem Protokoll; die Wochenbesprechung bleibt, das Team bucht weiter
nur zu den Projektzeiten."""
import shutil
import tempfile
import unittest
from unittest import mock

from app import besprechung, cockpit, db, kalender, konten, pdf, projekte, server, tafel, termine


class Online(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.mkdtemp()
        self.con = db.oeffnen(self.ordner)
        self.zeit = "2026-11-02T10:00:00"   # Montag, KW 45; Projekttag ist dienstags
        uhr = mock.patch.object(db, "jetzt", side_effect=lambda: self.zeit)
        uhr.start()
        self.addCleanup(uhr.stop)
        with db.transaktion(self.con):
            self.gob = konten.anlegen(self.con, "gob", "Matthias Göbel", "admin", "geheim123", vorlaeufig=False)
        self.pid = projekte.anlegen(self.con, "gob", "Klimaanlage", "BSMT 22b", "2026-10-26", "2027-01-04", [self.gob["id"]],
                                    [{"vorname": "Lena", "nachname": "Schmitt"}])
        self.con.execute("UPDATE projekt SET erstellt = '2026-10-01T08:00:00'")
        self.regel = termine.regel_anlegen(self.con, self.gob, {
            "klasse": "BSMT 22b", "wochentag": 1, "rhythmus": "jede", "von": "08:00", "bis": "11:15", "fenster_von": "08:30",
            "fenster_bis": "10:00", "laenge": 15, "schluss_tage": 1, "schluss_zeit": "18:00",
            "gueltig_von": "2026-08-01", "gueltig_bis": "2027-07-31"})
        termine.buchen(self.con, self.pid, "team", "Team", self.regel, "2026-11-03", "08:45")

    def tearDown(self):
        self.con.close()
        shutil.rmtree(self.ordner, ignore_errors=True)

    def online(self, **d):
        return termine.sondertermin_anlegen(self.con, self.pid, "gob", d)

    def team(self, **d):
        return besprechung.aendern(self.con, self.pid, "team", "Team", d)

    def lk(self, **d):
        return besprechung.aendern(self.con, self.pid, "lehrkraft", "gob", d)

    def test_anlegen_ausserhalb_der_projekttage_mit_link(self):
        sid = self.online(datum="2026-11-05", uhrzeit="16:00", link="https://teams.microsoft.com/l/meetup-join/abc")
        sicht = termine.termin_sicht(self.con, self.pid, aktuell=True)
        self.assertEqual([(o["id"], o["datum"], o["uhrzeit"], o["link"]) for o in sicht["online"]],
                         [(sid, "2026-11-05", "16:00", "https://teams.microsoft.com/l/meetup-join/abc")])
        # die Buchung des Teams bleibt, und gebucht wird weiter nur zu den Projektzeiten
        self.assertEqual(sicht["wochen"][0]["buchung"]["datum"], "2026-11-03")
        with self.assertRaises(projekte.ProjektFehler):
            termine.buchen(self.con, self.pid, "team", "Team", self.regel, "2026-11-05", "16:00")
        for falsch in ({"datum": "2026-11-01", "uhrzeit": "16:00"},             # Vergangenheit
                       {"datum": "2026-11-05", "uhrzeit": "16:00"},             # doppelt
                       {"datum": "2026-11-06", "uhrzeit": "25:00"},
                       {"datum": "2026-11-06", "uhrzeit": "16:00", "link": "http://unsicher.de"},
                       {"datum": "2026-11-06", "uhrzeit": "16:00", "link": "javascript:alert(1)"}):
            with self.subTest(falsch=falsch), self.assertRaises(projekte.ProjektFehler):
                self.online(**falsch)
        # im Kalender der Lehrkraft und im Cockpit
        e = [x for x in kalender.eintraege(self.con, self.gob, termine._datum("2026-11-02"), termine._datum("2026-11-08"))
             if x["art"] == "besprechung"]
        self.assertEqual([(x["datum"], x["zeit"], bool(x.get("online"))) for x in e], [("2026-11-03", "08:45", False), ("2026-11-05", "16:00", True)])
        self.zeit = "2026-11-04T10:00:00"
        p = self.con.execute("SELECT * FROM projekt WHERE id = ?", (self.pid,)).fetchone()
        self.assertEqual(cockpit.karte(self.con, p, termine._datum("2026-11-04"))["termin"],
                         {"datum": "2026-11-05", "uhrzeit": "16:00", "online": True})

    def test_eigene_besprechung_nach_der_wochenbesprechung(self):
        self.online(datum="2026-11-05", uhrzeit="16:00", link="https://example.org/raum")
        self.assertEqual(besprechung.aktuelle_woche(self.con, self.pid), "2026-11-02")   # erst die Wochenbesprechung am Dienstag
        self.zeit = "2026-11-03T09:00:00"
        self.lk(aktion="eintrag_neu", art="absprache", text="Lüfter bestellen")
        self.lk(aktion="abschliessen", woche="2026-11-02")
        # danach ist die Online-Besprechung dran: eigener Termin mit Link, eigene Tafel
        self.zeit = "2026-11-04T12:00:00"
        d = besprechung.lesen(self.con, self.pid)
        self.assertEqual(d["woche"], "2026-11-05T16:00")
        self.assertEqual(d["termin"], {"datum": "2026-11-05", "uhrzeit": "16:00", "online": True, "link": "https://example.org/raum"})
        frage = self.team(aktion="eintrag_neu", art="frage", text="Passt der Lüfter?", woche=d["woche"])["eintrag_id"]
        t = tafel.lesen(self.con, self.pid)
        self.assertEqual(t["woche"], "2026-11-05T16:00")
        self.assertIn("e%d" % frage, [z["key"] for z in t["postits"]])
        tafel.aendern(self.con, self.pid, "gob", {"aktion": "strich", "woche": "2026-11-05T16:00", "punkte": [[10, 10], [20, 20]]})
        self.assertEqual(len(tafel.lesen(self.con, self.pid)["striche"]), 1)
        self.zeit = "2026-11-05T16:20:00"
        self.lk(aktion="erledigt", eintrag_id=frage, woche="2026-11-05T16:00")
        self.lk(aktion="eintrag_neu", art="auftrag", text="Datenblatt lesen", frist="2026-11-10", woche="2026-11-05T16:00")
        self.lk(aktion="abschliessen", woche="2026-11-05T16:00")
        # Protokolle: neueste zuerst, die Online-Besprechung mit ihrem Termin; nur sie laesst sich wieder aufnehmen
        p = besprechung.lesen(self.con, self.pid, lehrkraft=True)["protokolle"]
        self.assertEqual([x["woche"] for x in p], ["2026-11-05T16:00", "2026-11-02"])
        self.assertEqual(p[0]["termin"]["online"], True)
        self.assertEqual([x["aufnehmbar"] for x in p], [True, False])
        # die naechste Wochenbesprechung beginnt "seit" der Online-Besprechung
        self.zeit = "2026-11-06T08:00:00"
        d = besprechung.lesen(self.con, self.pid, lehrkraft=True)
        self.assertEqual(d["woche"], "2026-11-09")
        self.assertEqual(d["zusammenfassung"]["seit"], "2026-11-05T16:20:00")
        # PDF und Dateiname nennen die Online-Besprechung
        bid = p[0]["id"]
        self.assertEqual(pdf.dateiname(self.con, self.pid, bid), "Online-Besprechung 2026-11-05 1600 - Klimaanlage.pdf")
        self.assertTrue(pdf.besprechung_pdf(self.con, self.ordner, self.pid, bid).startswith(b"%PDF"))

    def test_online_vor_der_wochenbesprechung_derselben_woche(self):
        # Online am Montagabend, die Wochenbesprechung am Dienstag: der Schluessel '2026-11-02T18:00' sortiert als Text hinter
        # der Woche '2026-11-02', geordnet wird aber nach dem Zeitpunkt
        self.online(datum="2026-11-02", uhrzeit="18:00")
        self.assertEqual(besprechung.aktuelle_woche(self.con, self.pid), "2026-11-02T18:00")
        self.zeit = "2026-11-02T18:30:00"
        self.lk(aktion="abschliessen", woche="2026-11-02T18:00")
        self.assertEqual(besprechung.aktuelle_woche(self.con, self.pid), "2026-11-02")
        self.assertEqual(besprechung.lesen(self.con, self.pid, lehrkraft=True)["zusammenfassung"]["seit"], "2026-11-02T18:30:00")
        self.zeit = "2026-11-03T09:00:00"
        self.lk(aktion="abschliessen", woche="2026-11-02")
        self.assertEqual([x["woche"] for x in besprechung.lesen(self.con, self.pid, lehrkraft=True)["protokolle"]],
                         ["2026-11-02", "2026-11-02T18:00"])

    def test_verschieben_und_absagen(self):
        sid = self.online(datum="2026-11-05", uhrzeit="16:00")
        self.zeit = "2026-11-03T09:00:00"
        self.lk(aktion="abschliessen", woche="2026-11-02")
        self.team(aktion="vorbereitung", text="Wir zeigen das Gehäuse.", woche="2026-11-05T16:00")
        # verschieben: was schon an der Besprechung haengt, zieht mit
        termine.sondertermin_aendern(self.con, self.pid, "gob", sid, {"datum": "2026-11-06", "uhrzeit": "15:30", "link": "https://example.org/neu"})
        d = besprechung.lesen(self.con, self.pid)
        self.assertEqual((d["woche"], d["vorbereitung"], d["termin"]["link"]), ("2026-11-06T15:30", "Wir zeigen das Gehäuse.", "https://example.org/neu"))
        with self.assertRaises(projekte.ProjektFehler):   # die alte Ansicht schickt den alten Schluessel
            self.team(aktion="vorbereitung", text="x", woche="2026-11-05T16:00")
        # absagen geht nicht mehr, sobald es Ergebnisse gibt
        self.lk(aktion="eintrag_neu", art="absprache", text="Gehäuse passt", woche="2026-11-06T15:30")
        with self.assertRaises(projekte.ProjektFehler):
            termine.sondertermin_absagen(self.con, self.pid, "gob", sid)
        # eine zweite ohne Ergebnis laesst sich absagen; Fragen des Teams bleiben am Projekt
        zweite = self.online(datum="2026-11-20", uhrzeit="17:00")
        termine.sondertermin_absagen(self.con, self.pid, "gob", zweite)
        self.assertEqual([o["id"] for o in termine.termin_sicht(self.con, self.pid)["online"]], [sid])
        with self.assertRaises(projekte.ProjektFehler):
            termine.sondertermin_aendern(self.con, self.pid, "gob", zweite, {"datum": "2026-11-21", "uhrzeit": "17:00"})
        # abgeschlossen: nicht mehr verschieben oder absagen
        self.lk(aktion="abschliessen", woche="2026-11-06T15:30")
        for f in (lambda: termine.sondertermin_aendern(self.con, self.pid, "gob", sid, {"datum": "2026-11-07", "uhrzeit": "10:00"}),
                  lambda: termine.sondertermin_absagen(self.con, self.pid, "gob", sid)):
            with self.assertRaises(projekte.ProjektFehler):
                f()
        arten = [z[0] for z in self.con.execute("SELECT art FROM ereignis WHERE art LIKE 'online_%' ORDER BY id")]
        self.assertEqual(arten, ["online_angelegt", "online_verschoben", "online_angelegt", "online_abgesagt"])

    def test_nur_lehrkraefte_ueber_die_api(self):
        token = self.con.execute("SELECT link_token FROM projekt WHERE id = ?", (self.pid,)).fetchone()[0]
        pfade = [r[1].pattern for r in server.ROUTEN if r[2] is server.api_projekt_online]
        self.assertEqual(pfade, [r"/api/projekte/(\d+)/online"])
        self.assertFalse(any("online" in r[1].pattern for r in server.ROUTEN if r[1].pattern.startswith(r"/api/t/")))

        class H:
            def __init__(self, konto):
                self.k = konto

            def konto(self, con):
                return self.k

            def antwort(self, status, inhalt):
                self.inhalt = inhalt
        h = H(dict(self.gob))
        server.api_projekt_online(h, self.con, {"aktion": "neu", "datum": "2026-11-05", "uhrzeit": "16:00"}, str(self.pid))
        self.assertEqual(len(h.inhalt["termine"]["online"]), 1)
        with db.transaktion(self.con):
            fremd = konten.anlegen(self.con, "abc", "Andere Lehrkraft", "lehrkraft", "geheim123", vorlaeufig=False)
        with self.assertRaises(server.Fehler):
            server.api_projekt_online(H(dict(fremd)), self.con, {"aktion": "neu", "datum": "2026-11-06", "uhrzeit": "16:00"}, str(self.pid))
        self.assertTrue(token)


if __name__ == "__main__":
    unittest.main()
