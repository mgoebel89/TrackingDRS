"""Tests fuer die Zwei-Faktor-Anmeldung und den Betrieb im Internet hinter einem Proxy."""
import base64
import http.client
import json
import os
import shutil
import tempfile
import threading
import unittest
from unittest import mock

from app import db, konten, server, zweifaktor

RFC_GEHEIMNIS = base64.b32encode(b"12345678901234567890").decode()


class Totp(unittest.TestCase):
    def test_rfc6238_beispiele(self):
        # RFC 6238, Anhang B (SHA-1), letzte 6 der 8 Ziffern
        for zeit, soll in ((59, "287082"), (1111111109, "081804"), (1234567890, "005924"), (2000000000, "279037")):
            self.assertEqual(zweifaktor.code_fuer(RFC_GEHEIMNIS, zeit // 30), soll)

    def test_fenster_und_einmalig(self):
        uhr = 1_700_000_000
        jetzt = zweifaktor.schritt_jetzt(uhr)
        code = zweifaktor.code_fuer(RFC_GEHEIMNIS, jetzt)
        self.assertEqual(zweifaktor.code_pruefen(RFC_GEHEIMNIS, code, 0, uhr), jetzt)
        self.assertEqual(zweifaktor.code_pruefen(RFC_GEHEIMNIS, code[:3] + " " + code[3:], 0, uhr), jetzt)
        self.assertIsNone(zweifaktor.code_pruefen(RFC_GEHEIMNIS, code, jetzt, uhr))   # schon benutzt
        vorher = zweifaktor.code_fuer(RFC_GEHEIMNIS, jetzt - 1)
        self.assertEqual(zweifaktor.code_pruefen(RFC_GEHEIMNIS, vorher, 0, uhr), jetzt - 1)   # Uhr am Handy etwas daneben
        zu_alt = zweifaktor.code_fuer(RFC_GEHEIMNIS, jetzt - 3)
        self.assertIsNone(zweifaktor.code_pruefen(RFC_GEHEIMNIS, zu_alt, 0, uhr))
        self.assertIsNone(zweifaktor.code_pruefen(RFC_GEHEIMNIS, "abcdef", 0, uhr))
        self.assertIsNone(zweifaktor.code_pruefen(None, code, 0, uhr))

    def test_uri_und_codes(self):
        u = zweifaktor.uri("ABCD", "gob")
        self.assertTrue(u.startswith("otpauth://totp/TrackingDRS%3Agob?"))
        self.assertIn("secret=ABCD", u)
        self.assertIn("issuer=TrackingDRS", u)
        codes, gespeichert = zweifaktor.codes_neu()
        self.assertEqual(len(set(codes)), 10)
        self.assertNotIn(codes[0], gespeichert)   # nur Hashes in der Datenbank
        rest = zweifaktor.code_einloesen(gespeichert, codes[0].upper().replace("-", " "))
        self.assertEqual(zweifaktor.codes_uebrig(rest), 9)
        self.assertIsNone(zweifaktor.code_einloesen(rest, codes[0]))   # nur einmal
        self.assertIsNone(zweifaktor.code_einloesen(gespeichert, "falsch"))


class Internet(unittest.TestCase):
    """Webserver wie hinter dem Proxy: 127.0.0.1 ist der Proxy, die Besucheradresse steht in X-Forwarded-For."""

    def setUp(self):
        self.ordner = tempfile.mkdtemp()
        db.oeffnen(self.ordner).close()
        for name, wert in (("PROXY", ("127.0.0.1",)), ("DOMAIN", "tracking.example.de"),
                           ("SPERRE", konten.Sperre()), ("CODE_SPERRE", konten.Sperre()),
                           ("KONTO_SPERRE", konten.Sperre()), ("ADRESS_SPERRE", konten.Sperre(grenze=konten.FEHLVERSUCHE_ADRESSE))):
            p = mock.patch.object(server, name, wert)
            p.start()
            self.addCleanup(p.stop)
        self.srv = server.HTTPServer(("127.0.0.1", 0), server.Handler, os.path.join(self.ordner, "trackingdrs.sqlite"))
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.cookie = None

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        shutil.rmtree(self.ordner, ignore_errors=True)

    def anfrage(self, methode, pfad, daten=None, von="198.51.100.7", cookie=True):
        verbindung = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=10)
        koepfe = {"X-TrackingDRS": "1", "X-Forwarded-For": "10.0.0.99, " + von}
        if cookie and self.cookie:
            koepfe["Cookie"] = self.cookie
        inhalt = json.dumps(daten).encode() if daten is not None else None
        verbindung.request(methode, pfad, body=inhalt, headers=koepfe)
        antwort = verbindung.getresponse()
        roh = antwort.read()
        setze = antwort.getheader("Set-Cookie")
        if setze:
            self.cookie = setze.split(";")[0]
        verbindung.close()
        try:
            return antwort, json.loads(roh)
        except ValueError:
            return antwort, roh

    def _einrichten(self):
        con = db.verbinden(os.path.join(self.ordner, "trackingdrs.sqlite"))
        code = konten.einrichtungscode(con)
        con.close()
        a, d = self.anfrage("POST", "/api/einrichtung", {"code": code, "kuerzel": "gob", "name": "M. Göbel", "passwort": "geheim123"})
        self.assertEqual(a.status, 200, d)
        self.assertIn("Secure", a.getheader("Set-Cookie"))
        self.assertEqual(a.getheader("Strict-Transport-Security"), "max-age=31536000")

    def _app_einrichten(self):
        a, d = self.anfrage("POST", "/api/zwei-faktor", {"aktion": "beginnen"})
        self.assertEqual(a.status, 200, d)
        self.assertIn("<svg", d["qr"])
        geheimnis = d["geheimnis"].replace(" ", "")
        a, d = self.anfrage("POST", "/api/zwei-faktor", {"aktion": "bestaetigen", "code": "000000"})
        self.assertEqual(a.status, 400)
        jetzt = zweifaktor.schritt_jetzt()
        a, d = self.anfrage("POST", "/api/zwei-faktor", {"aktion": "bestaetigen", "code": zweifaktor.code_fuer(geheimnis, jetzt)})
        self.assertEqual(a.status, 200, d)
        self.assertEqual(len(d["codes"]), 10)
        return geheimnis, jetzt, d["codes"]

    def test_zwei_faktor_ist_pflicht(self):
        self._einrichten()
        a, d = self.anfrage("GET", "/api/ich")
        self.assertEqual((d["betrieb"], d["zwei_faktor_pflicht"], d["konto"]["zwei_faktor"]), ("internet", True, False))
        self.assertIsNone(d["team_port"])   # Team-Links ueber dieselbe https-Adresse
        a, d = self.anfrage("GET", "/api/projekte")
        self.assertEqual(a.status, 403)
        self.assertIn("Zwei-Faktor", d["fehler"])
        geheimnis, schritt, codes = self._app_einrichten()
        a, d = self.anfrage("GET", "/api/projekte")
        self.assertEqual(a.status, 200, d)

        # neu anmelden: Passwort allein gibt keine Anmeldung
        self.anfrage("POST", "/api/abmelden", {})
        self.cookie = None
        a, d = self.anfrage("POST", "/api/anmelden", {"kuerzel": "gob", "passwort": "geheim123"})
        self.assertEqual(a.status, 200, d)
        self.assertTrue(d["code_noetig"])
        self.assertIsNone(a.getheader("Set-Cookie"))
        vorgang = d["vorgang"]
        a, d = self.anfrage("GET", "/api/projekte")
        self.assertEqual(a.status, 401)
        # derselbe Code wie beim Einrichten gilt nicht noch einmal
        a, d = self.anfrage("POST", "/api/anmelden/code", {"vorgang": vorgang, "code": zweifaktor.code_fuer(geheimnis, schritt)})
        self.assertEqual(a.status, 400)
        a, d = self.anfrage("POST", "/api/anmelden/code", {"vorgang": vorgang + "x", "code": "123456"})
        self.assertEqual(a.status, 400)
        self.assertIn("abgelaufen", d["fehler"])
        a, d = self.anfrage("POST", "/api/anmelden/code", {"vorgang": vorgang, "code": zweifaktor.code_fuer(geheimnis, schritt + 1)})
        self.assertEqual(a.status, 200, d)
        self.assertIsNone(d["codes_uebrig"])
        a, d = self.anfrage("GET", "/api/projekte")
        self.assertEqual(a.status, 200)

        # Wiederherstellungscode: einmal
        self.cookie = None
        a, d = self.anfrage("POST", "/api/anmelden", {"kuerzel": "gob", "passwort": "geheim123"})
        a, d = self.anfrage("POST", "/api/anmelden/code", {"vorgang": d["vorgang"], "code": codes[3]})
        self.assertEqual((a.status, d.get("codes_uebrig")), (200, 9), d)
        self.cookie = None
        a, d = self.anfrage("POST", "/api/anmelden", {"kuerzel": "gob", "passwort": "geheim123"})
        a, d = self.anfrage("POST", "/api/anmelden/code", {"vorgang": d["vorgang"], "code": codes[3]})
        self.assertEqual(a.status, 400)

    def test_ausschalten_geht_nicht_und_admin_setzt_zurueck(self):
        self._einrichten()
        self._app_einrichten()
        a, d = self.anfrage("POST", "/api/zwei-faktor", {"aktion": "aus", "passwort": "falsch"})
        self.assertEqual(a.status, 400)
        a, d = self.anfrage("POST", "/api/zwei-faktor", {"aktion": "aus", "passwort": "geheim123"})
        self.assertEqual(a.status, 400)
        self.assertIn("Pflicht", d["fehler"])
        a, d = self.anfrage("POST", "/api/zwei-faktor", {"aktion": "codes", "passwort": "geheim123"})
        self.assertEqual(len(d["codes"]), 10)
        a, d = self.anfrage("POST", "/api/lehrkraefte", {"kuerzel": "mue", "name": "A. Müller", "rolle": "lehrkraft", "passwort": "vorlaeufig1"})
        mue = d["lehrkraft"]["id"]
        con = db.verbinden(os.path.join(self.ordner, "trackingdrs.sqlite"))
        with db.transaktion(con):
            con.execute("UPDATE lehrkraft SET totp_geheim = 'ABCD' WHERE id = ?", (mue,))
        a, d = self.anfrage("POST", "/api/lehrkraefte/%d" % mue, {"zwei_faktor_zuruecksetzen": True})
        self.assertEqual(a.status, 200, d)
        self.assertFalse(d["lehrkraft"]["zwei_faktor"])
        con.close()

    def test_adresse_aus_dem_proxy_und_sperre(self):
        self._einrichten()
        self.cookie = None
        for _ in range(konten.FEHLVERSUCHE):
            a, _d = self.anfrage("POST", "/api/anmelden", {"kuerzel": "gob", "passwort": "falsch"}, von="203.0.113.5")
        a, d = self.anfrage("POST", "/api/anmelden", {"kuerzel": "gob", "passwort": "geheim123"}, von="203.0.113.5")
        self.assertEqual(a.status, 429)
        # ein anderer Besucher hinter demselben Proxy ist nicht gesperrt
        a, d = self.anfrage("POST", "/api/anmelden", {"kuerzel": "gob", "passwort": "geheim123"}, von="203.0.113.6")
        self.assertEqual(a.status, 200, d)

    def test_sperre_je_adresse_und_konto(self):
        """Aus einer Schule kommen alle mit derselben Adresse: Tippfehler von rei sperren gob nicht aus (0.20.3)."""
        self._einrichten()
        self.cookie = None
        for _ in range(konten.FEHLVERSUCHE):
            self.anfrage("POST", "/api/anmelden", {"kuerzel": "rei", "passwort": "falsch"}, von="203.0.113.5")
        a, _d = self.anfrage("POST", "/api/anmelden", {"kuerzel": "REI", "passwort": "falsch"}, von="203.0.113.5")
        self.assertEqual(a.status, 429)
        a, d = self.anfrage("POST", "/api/anmelden", {"kuerzel": "gob", "passwort": "geheim123"}, von="203.0.113.5")
        self.assertEqual(a.status, 200, d)
        # wer viele Kuerzel durchprobiert, wird je Adresse gebremst
        server.sperren_zuruecksetzen()
        for i in range(konten.FEHLVERSUCHE_ADRESSE):
            self.anfrage("POST", "/api/anmelden", {"kuerzel": "x%d" % i, "passwort": "falsch"}, von="203.0.113.7")
        a, _d = self.anfrage("POST", "/api/anmelden", {"kuerzel": "gob", "passwort": "geheim123"}, von="203.0.113.7")
        self.assertEqual(a.status, 429)

    def test_nur_ueber_den_proxy(self):
        h = object.__new__(server.Handler)
        h.headers = {"X-Forwarded-For": "1.2.3.4"}
        h.client_address = ("10.10.10.50", 4711)
        self.assertEqual(h.adresse(), "10.10.10.50")   # kein Proxy: der Kopf zaehlt nicht
        h.client_address = ("127.0.0.1", 4711)
        self.assertEqual(h.adresse(), "1.2.3.4")
        h.headers = {"X-Forwarded-For": "kaputt"}
        self.assertEqual(h.adresse(), "127.0.0.1")
        with mock.patch.object(server, "PROXY", ("10.10.10.10",)):
            a, d = self.anfrage("GET", "/api/status")   # 127.0.0.1 darf (Pruefung bei der Installation)
            self.assertEqual(a.status, 200)
        a, d = self.anfrage("POST", "/api/vpn", {"aktion": "pruefen"})
        self.assertEqual(a.status, 401)
        a, _d = self.anfrage("GET", "/ca.crt")
        self.assertEqual(a.status, 404)


class OhneProxy(unittest.TestCase):
    """In der Schule bleibt alles, wie es war: Zwei-Faktor freiwillig."""

    def test_freiwillig(self):
        ordner = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, ordner, True)
        con = db.oeffnen(ordner)
        with db.transaktion(con):
            k = konten.anlegen(con, "gob", "M. Göbel", "admin", "geheim123", vorlaeufig=False)
        self.assertFalse(server.zwei_faktor_pflicht())
        self.assertFalse(k["zwei_faktor"])
        with db.transaktion(con):
            geheimnis, _ = konten.zwei_faktor_beginnen(con, k["id"])
            with self.assertRaises(konten.KontoFehler):
                konten.zwei_faktor_bestaetigen(con, k["id"], "000000", uhr=1_700_000_000)
            konten.zwei_faktor_bestaetigen(con, k["id"], zweifaktor.code_fuer(geheimnis, zweifaktor.schritt_jetzt(1_700_000_000)),
                                           uhr=1_700_000_000)
        with self.assertRaises(konten.KontoFehler):
            konten.anmelden(con, "gob", "geheim123")   # Passwort allein reicht jetzt nicht mehr
        zeile = konten.passwort_pruefen(con, "gob", "geheim123")
        vorgang = konten.vorgang_erzeugen(con, k["id"], uhr=1_700_000_000)
        self.assertIsNone(konten.vorgang_pruefen(con, vorgang, uhr=1_700_000_000 + konten.VORGANG_S + 1))
        self.assertEqual(konten.vorgang_pruefen(con, vorgang, uhr=1_700_000_100)["id"], zeile["id"])
        with db.transaktion(con):
            konten.zwei_faktor_entfernen(con, k["id"])
        self.assertIsNone(konten.vorgang_pruefen(con, vorgang, uhr=1_700_000_100))   # Stand hat sich geaendert
        konten.anmelden(con, "gob", "geheim123")
        con.close()


if __name__ == "__main__":
    unittest.main()
