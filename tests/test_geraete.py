"""Vertraute Geraete (0.22.0): nach dem Code aus der App kann eine Lehrkraft das Geraet 30 Tage lang merken lassen,
dann reicht dort das Passwort (wie Lehrerkalender 0.42.0)."""
import http.client
import json
import os
import shutil
import tempfile
import threading
import time
import unittest
from unittest import mock

from app import db, konten, server, zweifaktor


class Konten(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.mkdtemp()
        self.con = db.oeffnen(self.ordner)
        with db.transaktion(self.con):
            self.k = konten.anlegen(self.con, "gob", "M. Göbel", "admin", "geheim123", vorlaeufig=False)
            self.con.execute("UPDATE lehrkraft SET totp_geheim = 'ABCDEFGH' WHERE id = ?", (self.k["id"],))

    def tearDown(self):
        self.con.close()
        shutil.rmtree(self.ordner, ignore_errors=True)

    def merken(self, uhr=None):
        with db.transaktion(self.con):
            return konten.geraet_merken(self.con, self.k["id"], konten.geraet_name(
                "Mozilla/5.0 (Windows NT 10.0) AppleWebKit/537.36 Chrome/120.0 Safari/537.36"), uhr)

    def test_gilt_30_tage_ohne_verlaengerung(self):
        jetzt = time.time()
        wert = self.merken(jetzt)
        self.assertTrue(konten.geraet_pruefen(self.con, self.k["id"], wert, jetzt + 29 * 86400))
        self.assertFalse(konten.geraet_pruefen(self.con, self.k["id"], wert, jetzt + 30 * 86400 + 5))
        self.assertFalse(konten.geraet_pruefen(self.con, self.k["id"], "falsch", jetzt))
        self.assertFalse(konten.geraet_pruefen(self.con, self.k["id"] + 1, wert, jetzt))   # nur fuer dieses Konto
        # in der Datenbank steht nur die Pruefsumme
        self.assertIsNone(self.con.execute("SELECT 1 FROM vertrautes_geraet WHERE kennung = ?", (wert,)).fetchone())
        liste = konten.geraete(self.con, self.k["id"], wert)
        self.assertEqual((len(liste), liste[0]["name"], liste[0]["dieses"]), (1, "Chrome unter Windows", True))

    def test_nur_mit_zwei_faktor(self):
        with db.transaktion(self.con):
            self.con.execute("UPDATE lehrkraft SET totp_geheim = NULL WHERE id = ?", (self.k["id"],))
        with self.assertRaises(konten.KontoFehler):
            self.merken()

    def test_erlischt_bei_passwort_sperre_und_zwei_faktor(self):
        for aktion in (lambda: konten.passwort_setzen(self.con, self.k["id"], "anderes123", False),
                       lambda: konten.zwei_faktor_entfernen(self.con, self.k["id"])):
            with self.subTest():
                with db.transaktion(self.con):
                    self.con.execute("UPDATE lehrkraft SET totp_geheim = 'ABCDEFGH' WHERE id = ?", (self.k["id"],))
                wert = self.merken()
                self.assertTrue(konten.geraet_pruefen(self.con, self.k["id"], wert))
                with db.transaktion(self.con):
                    aktion()
                self.assertFalse(konten.geraet_pruefen(self.con, self.k["id"], wert))
                self.assertEqual(konten.geraete(self.con, self.k["id"]), [])
        # Sperre (es braucht einen weiteren Admin)
        with db.transaktion(self.con):
            konten.anlegen(self.con, "adm", "Admin", "admin", "geheim123")
            self.con.execute("UPDATE lehrkraft SET totp_geheim = 'ABCDEFGH' WHERE id = ?", (self.k["id"],))
        wert = self.merken()
        with db.transaktion(self.con):
            konten.aendern(self.con, self.k["id"], gesperrt=True)
        self.assertFalse(konten.geraet_pruefen(self.con, self.k["id"], wert))

    def test_hoechstens_20_und_vergessen(self):
        werte = [self.merken() for _ in range(konten.GERAETE_MAX + 2)]
        self.assertEqual(len(konten.geraete(self.con, self.k["id"])), konten.GERAETE_MAX)
        self.assertFalse(konten.geraet_pruefen(self.con, self.k["id"], werte[0]))
        self.assertTrue(konten.geraet_pruefen(self.con, self.k["id"], werte[-1]))
        gid = konten.geraete(self.con, self.k["id"], werte[-1])[0]["id"]
        with db.transaktion(self.con):
            konten.geraet_vergessen(self.con, self.k["id"], gid)
        self.assertFalse(konten.geraet_pruefen(self.con, self.k["id"], werte[-1]))
        with self.assertRaises(konten.KontoFehler):
            konten.geraet_vergessen(self.con, self.k["id"], gid)
        with db.transaktion(self.con):
            self.assertEqual(konten.geraete_vergessen(self.con, self.k["id"]), konten.GERAETE_MAX - 1)


class Anmeldung(unittest.TestCase):
    """Ueber den Webserver: Haken beim Code, danach reicht das Passwort; Liste und Vergessen unter "Mein Konto"."""

    def setUp(self):
        self.ordner = tempfile.mkdtemp()
        db.oeffnen(self.ordner).close()
        for name, wert in (("SPERRE", konten.Sperre()), ("CODE_SPERRE", konten.Sperre()), ("KONTO_SPERRE", konten.Sperre()),
                           ("ADRESS_SPERRE", konten.Sperre(grenze=konten.FEHLVERSUCHE_ADRESSE))):
            p = mock.patch.object(server, name, wert)
            p.start()
            self.addCleanup(p.stop)
        self.srv = server.HTTPServer(("127.0.0.1", 0), server.Handler, os.path.join(self.ordner, "trackingdrs.sqlite"))
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.dose = {}
        con = db.verbinden(os.path.join(self.ordner, "trackingdrs.sqlite"))
        with db.transaktion(con):
            self.kid = konten.anlegen(con, "gob", "M. Göbel", "admin", "geheim123", vorlaeufig=False)["id"]
        con.close()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        shutil.rmtree(self.ordner, ignore_errors=True)

    def anfrage(self, methode, pfad, daten=None):
        verbindung = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=10)
        koepfe = {"X-TrackingDRS": "1", "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Firefox/128.0"}
        if self.dose:
            koepfe["Cookie"] = "; ".join("%s=%s" % kv for kv in self.dose.items())
        verbindung.request(methode, pfad, body=json.dumps(daten).encode() if daten is not None else None, headers=koepfe)
        antwort = verbindung.getresponse()
        roh = antwort.read()
        for kopf, wert in antwort.getheaders():
            if kopf.lower() == "set-cookie":
                name, _, rest = wert.partition("=")
                inhalt = rest.split(";")[0]
                if "Max-Age=0" in wert or not inhalt:
                    self.dose.pop(name, None)
                else:
                    self.dose[name] = inhalt
                if name.startswith(server.GERAET_COOKIE) and inhalt:
                    self.assertIn("HttpOnly", wert)
                    self.assertIn("Max-Age=%d" % konten.GERAET_S, wert)
        verbindung.close()
        return antwort, json.loads(roh)

    def abmelden(self):
        self.anfrage("POST", "/api/abmelden", {})
        self.assertNotIn(server.COOKIE, self.dose)

    def code(self, schritt):
        """Code zum Zeitschritt; vorher den zuletzt benutzten Schritt zuruecksetzen (jeder Code gilt sonst nur einmal)."""
        con = db.verbinden(os.path.join(self.ordner, "trackingdrs.sqlite"))
        with db.transaktion(con):
            con.execute("UPDATE lehrkraft SET totp_schritt = 0")
        con.close()
        return zweifaktor.code_fuer(self.geheimnis, schritt)

    def test_haken_merkt_das_geraet(self):
        a, d = self.anfrage("POST", "/api/anmelden", {"kuerzel": "gob", "passwort": "geheim123"})
        self.assertEqual(a.status, 200, d)
        a, d = self.anfrage("POST", "/api/zwei-faktor", {"aktion": "beginnen"})
        self.geheimnis = d["geheimnis"].replace(" ", "")
        jetzt = zweifaktor.schritt_jetzt()
        a, d = self.anfrage("POST", "/api/zwei-faktor", {"aktion": "bestaetigen", "code": self.code(jetzt)})
        self.assertEqual(a.status, 200, d)
        self.abmelden()

        # ohne Haken: beim naechsten Mal wieder der Code
        a, d = self.anfrage("POST", "/api/anmelden", {"kuerzel": "gob", "passwort": "geheim123"})
        a, d = self.anfrage("POST", "/api/anmelden/code", {"vorgang": d["vorgang"], "code": self.code(zweifaktor.schritt_jetzt())})
        self.assertEqual(a.status, 200, d)
        self.assertFalse(any(n.startswith(server.GERAET_COOKIE) for n in self.dose))
        self.abmelden()

        # mit Haken
        a, d = self.anfrage("POST", "/api/anmelden", {"kuerzel": "gob", "passwort": "geheim123"})
        self.assertTrue(d["code_noetig"])
        a, d = self.anfrage("POST", "/api/anmelden/code", {"vorgang": d["vorgang"], "code": self.code(zweifaktor.schritt_jetzt()), "merken": True})
        self.assertEqual(a.status, 200, d)
        self.assertIn(server.GERAET_COOKIE + str(self.kid), self.dose)
        a, d = self.anfrage("GET", "/api/konto/geraete")
        self.assertEqual((d["tage"], len(d["geraete"]), d["geraete"][0]["name"], d["geraete"][0]["dieses"]),
                         (30, 1, "Firefox unter Linux", True))
        self.abmelden()

        # jetzt reicht das Passwort
        a, d = self.anfrage("POST", "/api/anmelden", {"kuerzel": "gob", "passwort": "geheim123"})
        self.assertEqual(a.status, 200, d)
        self.assertNotIn("code_noetig", d)
        self.assertIn(server.COOKIE, self.dose)
        a, _d = self.anfrage("GET", "/api/projekte")
        self.assertEqual(a.status, 200)
        # aber nicht mit falschem Passwort
        self.abmelden()
        a, _d = self.anfrage("POST", "/api/anmelden", {"kuerzel": "gob", "passwort": "falsch123"})
        self.assertEqual(a.status, 400)

        # vergessen: Cookie weg, wieder mit Code
        a, d = self.anfrage("POST", "/api/anmelden", {"kuerzel": "gob", "passwort": "geheim123"})
        gid = self.anfrage("GET", "/api/konto/geraete")[1]["geraete"][0]["id"]
        a, d = self.anfrage("POST", "/api/konto/geraete/%d/vergessen" % gid, {})
        self.assertEqual((a.status, d["geraete"]), (200, []))
        self.abmelden()
        a, d = self.anfrage("POST", "/api/anmelden", {"kuerzel": "gob", "passwort": "geheim123"})
        self.assertTrue(d["code_noetig"])
        self.assertNotIn(server.GERAET_COOKIE + str(self.kid), self.dose)   # das ungueltige Cookie raeumt die Anmeldung weg

    def test_fremdes_cookie_hilft_nicht(self):
        con = db.verbinden(os.path.join(self.ordner, "trackingdrs.sqlite"))
        with db.transaktion(con):
            con.execute("UPDATE lehrkraft SET totp_geheim = 'ABCDEFGH' WHERE id = ?", (self.kid,))
            andere = konten.anlegen(con, "mue", "A. Müller", "lehrkraft", "geheim123", vorlaeufig=False)["id"]
            con.execute("UPDATE lehrkraft SET totp_geheim = 'ABCDEFGH' WHERE id = ?", (andere,))
            wert = konten.geraet_merken(con, andere, "x")
        con.close()
        self.dose[server.GERAET_COOKIE + str(self.kid)] = wert   # Cookie von mue unter der Nummer von gob
        a, d = self.anfrage("POST", "/api/anmelden", {"kuerzel": "gob", "passwort": "geheim123"})
        self.assertTrue(d["code_noetig"])


if __name__ == "__main__":
    unittest.main()
