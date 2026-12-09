"""Tests fuer Stufe R: Gruppen-Passwort je Projekt (von der Lehrkraft vergeben, schuetzt den ganzen Team-Bereich)."""
import http.client
import json
import os
import shutil
import tempfile
import threading
import unittest
from unittest import mock

from app import db, konten, projekte, server, teamzugang


class Einheit(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.ordner, True)
        self.con = db.oeffnen(self.ordner)
        self.addCleanup(self.con.close)
        with db.transaktion(self.con):
            self.k = konten.anlegen(self.con, "gob", "Matthias Göbel", "admin", "geheim123", vorlaeufig=False)
        self.pid = projekte.anlegen(self.con, "gob", "Klimaanlage", "BSMT 22b", "2026-10-26", "2027-01-04", [self.k["id"]], [])

    def test_setzen_pruefen_entfernen(self):
        self.assertIsNone(teamzugang.passwort(self.con, self.pid))
        with self.assertRaises(projekte.ProjektFehler):
            teamzugang.setzen(self.con, "gob", self.pid, "abc")   # zu kurz
        teamzugang.setzen(self.con, "gob", self.pid, " Robo42 ")
        self.assertEqual(teamzugang.passwort(self.con, self.pid), "Robo42")
        self.assertEqual(projekte.details(self.con, self.pid)["team_passwort"], "Robo42")
        self.assertTrue(teamzugang.pruefen(self.con, self.pid, "Robo42"))
        self.assertFalse(teamzugang.pruefen(self.con, self.pid, "robo42"))   # Gross-/Kleinschreibung zaehlt
        token = self.con.execute("SELECT link_token FROM projekt").fetchone()[0]
        self.assertTrue(projekte.team_sicht(self.con, token)["mit_passwort"])
        self.assertNotIn("team_passwort", projekte.team_sicht(self.con, token))
        teamzugang.setzen(self.con, "gob", self.pid, "")
        self.assertIsNone(teamzugang.passwort(self.con, self.pid))
        verlauf = [json.loads(z[0]) for z in self.con.execute("SELECT daten FROM ereignis WHERE art = 'team_passwort'")]
        self.assertEqual([v["aktion"] for v in verlauf], ["gesetzt", "entfernt"])
        self.assertNotIn("Robo42", json.dumps(verlauf))   # nie im Verlauf

    def test_anmeldung_endet_bei_aenderung_und_ablauf(self):
        teamzugang.setzen(self.con, "gob", self.pid, "Robo42")
        wert, dauer = teamzugang.anmeldung_erzeugen(self.con, self.pid, merken=False, uhr=1000)
        self.assertIsNone(dauer)   # Sitzungs-Cookie
        self.assertTrue(teamzugang.angemeldet(self.con, self.pid, wert, uhr=1000))
        self.assertFalse(teamzugang.angemeldet(self.con, self.pid, wert, uhr=1000 + teamzugang.SITZUNG_S + 1))
        self.assertFalse(teamzugang.angemeldet(self.con, self.pid + 1, wert, uhr=1000))   # anderes Projekt
        falsch = wert[:-1] + ("1" if wert[-1] == "0" else "0")
        self.assertFalse(teamzugang.angemeldet(self.con, self.pid, falsch, uhr=1000))   # Signatur
        wert, dauer = teamzugang.anmeldung_erzeugen(self.con, self.pid, merken=True, uhr=1000)
        self.assertEqual(dauer, teamzugang.MERKEN_S)
        self.assertTrue(teamzugang.angemeldet(self.con, self.pid, wert, uhr=1000 + 20 * 24 * 3600))
        teamzugang.setzen(self.con, "gob", self.pid, "Neu1234")   # aendern meldet alle Geraete ab
        self.assertFalse(teamzugang.angemeldet(self.con, self.pid, wert, uhr=1000))


class UeberHTTP(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.ordner, True)
        con = db.oeffnen(self.ordner)
        with db.transaktion(con):
            k = konten.anlegen(con, "gob", "Matthias Göbel", "admin", "geheim123", vorlaeufig=False)
            konten.anlegen(con, "scu", "Herr Schu", "lehrkraft", "geheim123", vorlaeufig=False)
        self.pid = projekte.anlegen(con, "gob", "Klimaanlage", "BSMT 22b", "2026-10-26", "2027-01-04", [k["id"]],
                                    [{"vorname": "Lena", "nachname": "Schmitt"}])
        self.token = con.execute("SELECT link_token FROM projekt").fetchone()[0]
        self.gob = konten.anmelden(con, "gob", "geheim123")[0]
        self.scu = konten.anmelden(con, "scu", "geheim123")[0]
        con.close()
        p = mock.patch.object(server, "TEAM_SPERRE", konten.Sperre())
        p.start()
        self.addCleanup(p.stop)
        self.srv = server.HTTPServer(("127.0.0.1", 0), server.Handler, os.path.join(self.ordner, "trackingdrs.sqlite"))
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)
        self.team = "/api/t/" + self.token

    def anfrage(self, methode, pfad, daten=None, cookie=None):
        v = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=10)
        koepfe = {"X-TrackingDRS": "1", "Content-Type": "application/json"}
        if cookie:
            koepfe["Cookie"] = cookie
        v.request(methode, pfad, body=json.dumps(daten).encode() if daten is not None else None, headers=koepfe)
        a = v.getresponse()
        d = json.loads(a.read() or b"{}")
        v.close()
        return a.status, d, a.getheader("Set-Cookie")

    def test_ohne_passwort_wie_bisher(self):
        status, d, _ = self.anfrage("GET", self.team)
        self.assertEqual(status, 200)
        self.assertFalse(d["projekt"]["mit_passwort"])

    def test_passwort_schuetzt_den_team_bereich(self):
        lk = "%s=%s" % (server.COOKIE, self.gob)
        status, d, _ = self.anfrage("POST", "/api/projekte/%d/team-passwort" % self.pid, {"passwort": "Robo42"}, cookie=lk)
        self.assertEqual((status, d["projekt"]["team_passwort"]), (200, "Robo42"))
        status, _, _ = self.anfrage("POST", "/api/projekte/%d/team-passwort" % self.pid, {"passwort": "x"},
                                    cookie="%s=%s" % (server.COOKIE, self.scu))
        self.assertEqual(status, 404)   # betreut das Projekt nicht
        for pfad in ("", "/sheet", "/termine", "/anfragen", "/besprechung", "/zaehler"):
            self.assertEqual(self.anfrage("GET", self.team + pfad)[0], 401, pfad)
        self.assertEqual(self.anfrage("POST", self.team + "/sheet", {"aktion": "x"})[0], 401)
        # falsches Passwort, dann richtiges ohne "angemeldet bleiben"
        status, d, gesetzt = self.anfrage("POST", self.team + "/anmelden", {"passwort": "robo42"})
        self.assertEqual((status, gesetzt), (403, None))
        status, _, gesetzt = self.anfrage("POST", self.team + "/anmelden", {"passwort": "Robo42"})
        self.assertEqual(status, 200)
        self.assertTrue(gesetzt.startswith("tdrs_team%d=" % self.pid))
        self.assertNotIn("Max-Age", gesetzt)   # Sitzungs-Cookie
        team = gesetzt.split(";")[0]
        status, d, _ = self.anfrage("GET", self.team, cookie=team)
        self.assertEqual(status, 200)
        self.assertTrue(d["projekt"]["mit_passwort"])
        self.assertEqual(self.anfrage("GET", self.team + "/sheet", cookie=team)[0], 200)
        # mit "angemeldet bleiben": 30 Tage
        _, _, gesetzt = self.anfrage("POST", self.team + "/anmelden", {"passwort": "Robo42", "merken": True})
        self.assertIn("Max-Age=%d" % teamzugang.MERKEN_S, gesetzt)
        # die betreuende Lehrkraft kommt auch ohne Gruppen-Passwort hinein, eine fremde nicht
        self.assertEqual(self.anfrage("GET", self.team, cookie=lk)[0], 200)
        self.assertEqual(self.anfrage("GET", self.team, cookie="%s=%s" % (server.COOKIE, self.scu))[0], 401)
        # Passwort aendern meldet ab
        self.anfrage("POST", "/api/projekte/%d/team-passwort" % self.pid, {"passwort": "Neu1234"}, cookie=lk)
        self.assertEqual(self.anfrage("GET", self.team, cookie=team)[0], 401)
        # Abmelden loescht das Cookie
        _, _, gesetzt = self.anfrage("POST", self.team + "/abmelden", {})
        self.assertIn("Max-Age=0", gesetzt)

    def test_sperre_nach_fehlversuchen(self):
        con = db.oeffnen(self.ordner)
        teamzugang.setzen(con, "gob", self.pid, "Robo42")
        con.close()
        for _ in range(konten.FEHLVERSUCHE):
            self.anfrage("POST", self.team + "/anmelden", {"passwort": "falsch"})
        status, d, _ = self.anfrage("POST", self.team + "/anmelden", {"passwort": "Robo42"})
        self.assertEqual(status, 429)


if __name__ == "__main__":
    unittest.main()
