"""Als App installieren (0.22.0): Web-App-Beschreibung (Manifest) fuer den Lehrerbereich, Symbole fuer Startmenue und
Startbildschirm."""
import http.client
import json
import os
import pathlib
import shutil
import struct
import tempfile
import threading
import unittest

from app import db, server

WEB = pathlib.Path(__file__).resolve().parent.parent / "web"


def png_groesse(pfad):
    kopf = pfad.read_bytes()[:24]
    assert kopf.startswith(b"\x89PNG\r\n\x1a\n")
    return struct.unpack(">II", kopf[16:24])


class Manifest(unittest.TestCase):
    def test_inhalt_und_symbole(self):
        m = json.loads((WEB / "trackingdrs.webmanifest").read_text(encoding="utf-8"))
        self.assertEqual((m["start_url"], m["scope"], m["display"]), ("/lehrer", "/", "standalone"))
        for symbol in m["icons"]:
            datei = WEB / symbol["src"].replace("/static/", "")
            self.assertTrue(datei.exists(), symbol["src"])
            if symbol["type"] == "image/png":
                breite, hoehe = png_groesse(datei)
                self.assertEqual("%dx%d" % (breite, hoehe), symbol["sizes"])
        self.assertIn("maskable", [s["purpose"] for s in m["icons"]])
        lehrer = (WEB / "lehrer.js").read_text(encoding="utf-8")
        for kurz in m["shortcuts"]:
            ansicht = kurz["url"].split("#")[1]
            self.assertIn("ansicht === '%s'" % ansicht, lehrer)
        self.assertEqual(png_groesse(WEB / "logo-180.png"), (180, 180))

    def test_seiten_verweisen_darauf(self):
        for name in ("lehrer.html", "anmelden.html", "einrichtung.html"):
            html = (WEB / name).read_text(encoding="utf-8")
            with self.subTest(seite=name):
                self.assertIn('<link rel="manifest" href="/static/trackingdrs.webmanifest">', html)
                self.assertIn('<link rel="apple-touch-icon" href="/static/logo-180.png">', html)
        # Team-Seite: nur die Symbole (der Team-Link selbst kommt auf den Startbildschirm)
        team = (WEB / "team.html").read_text(encoding="utf-8")
        self.assertNotIn('rel="manifest"', team)
        self.assertIn('rel="apple-touch-icon"', team)


class Abruf(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.mkdtemp()
        db.oeffnen(self.ordner).close()
        self.srv = server.HTTPServer(("127.0.0.1", 0), server.Handler, os.path.join(self.ordner, "trackingdrs.sqlite"))
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        shutil.rmtree(self.ordner, ignore_errors=True)

    def test_ohne_anmeldung_mit_typ(self):
        v = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=10)
        v.request("GET", "/static/trackingdrs.webmanifest")
        a = v.getresponse()
        inhalt = a.read()
        v.close()
        self.assertEqual(a.status, 200)
        self.assertEqual(a.getheader("Content-Type"), "application/manifest+json; charset=utf-8")
        self.assertEqual(json.loads(inhalt)["short_name"], "Projektarbeit")


if __name__ == "__main__":
    unittest.main()
