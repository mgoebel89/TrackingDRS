"""Tests fuer die Anleitungen (/anleitung, /anleitung/lehrkraft) mit QR-Code und fuer die Bedienhilfen der Team-Ansicht.
Die Seiten sind ohne Anmeldung erreichbar, auch ueber den HTTP-Port fuer Team-Links. Bilder, Skripte und Punkte muessen
zueinander passen: jedes Bild existiert, jede Erklaerung mit Element hat ihre Lage (data-x/data-y), jeder Anker existiert."""
import http.client
import os
import pathlib
import re
import shutil
import tempfile
import threading
import unittest

from app import db, qr, server

WEB = pathlib.Path(__file__).resolve().parent.parent / "web"
SEITEN = ("anleitung.html", "anleitung-lehrkraft.html")


class Seiten(unittest.TestCase):
    def test_bilder_skripte_anker(self):
        for name in SEITEN:
            html = (WEB / name).read_text(encoding="utf-8")
            with self.subTest(seite=name):
                for datei in re.findall(r'src="/static/([^"]+)"', html):
                    self.assertTrue((WEB / datei).is_file(), datei)
                    self.assertTrue(server.STATISCH.fullmatch("/static/" + datei), datei)
                for datei in re.findall(r'href="/static/([^"]+)"', html):
                    self.assertTrue((WEB / datei).is_file(), datei)
                ids = set(re.findall(r'\sid="([^"]+)"', html))
                for anker in re.findall(r'href="#([^"]+)"', html):
                    self.assertIn(anker, ids)
                for ziel in re.findall(r'data-ziel="([^"]+)"', html):
                    self.assertIn(ziel, ids)
                for li in re.findall(r'<li data-nr="\d+" data-wo="[^"]+"[^>]*>', html):
                    self.assertRegex(li, r'data-x="[\d.]+" data-y="[\d.]+"')
                for bild in re.findall(r'<div class="bild[^"]*" data-bild="([^"]+)"', html):
                    self.assertIn('<ol class="erklaerung" data-bild="%s">' % bild, html)
                self.assertNotIn("<script>", html)   # CSP: nur Skripte aus /static
                self.assertNotIn("googleapis", html)   # laeuft im Schulnetz ohne Internet

    def test_team_reiter_haben_einen_abschnitt(self):
        html = (WEB / "anleitung.html").read_text(encoding="utf-8")
        team = (WEB / "team.js").read_text(encoding="utf-8")
        for reiter in re.findall(r"\['([a-z]+)', '[^']+', '[^']+', '[a-z]+'\]", team):
            self.assertIn('id="%s"' % reiter, html)

    def test_qr_code(self):
        m = qr.matrix("http://172.20.5.191/anleitung")
        self.assertEqual(len(m), len(m[0]))
        self.assertIn(len(m), (21, 25, 29, 33))
        for y, x in ((0, 0), (0, len(m) - 7), (len(m) - 7, 0)):   # Suchmuster in drei Ecken
            self.assertTrue(all(m[y][x + i] for i in range(7)))
        self.assertTrue(qr.svg("http://x/anleitung").startswith("<svg"))


class Abruf(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.ordner = tempfile.mkdtemp()
        db.oeffnen(cls.ordner).close()
        pfad = os.path.join(cls.ordner, "trackingdrs.sqlite")
        cls.srv = server.HTTPServer(("127.0.0.1", 0), server.Handler, pfad)
        cls.team = server.HTTPServer(("127.0.0.1", 0), server.TeamHandler, pfad)
        for s in (cls.srv, cls.team):
            threading.Thread(target=s.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        for s in (cls.srv, cls.team):
            s.shutdown()
            s.server_close()
        shutil.rmtree(cls.ordner, ignore_errors=True)

    def holen(self, srv, pfad, host=None):
        v = http.client.HTTPConnection("127.0.0.1", srv.server_address[1], timeout=10)
        v.request("GET", pfad, headers={"Host": host} if host else {})
        a = v.getresponse()
        inhalt = a.read()
        v.close()
        return a, inhalt

    def test_ohne_anmeldung_auch_ueber_den_team_port(self):
        for srv in (self.srv, self.team):
            for pfad in ("/anleitung", "/anleitung/lehrkraft", "/static/anleitung.css", "/static/anleitung.js", "/static/anl-sheet.png"):
                with self.subTest(pfad=pfad, team=srv is self.team):
                    self.assertEqual(self.holen(srv, pfad)[0].status, 200)
        self.assertEqual(self.holen(self.team, "/lehrer")[0].status, 301)   # der Lehrerbereich nur ueber HTTPS

    def test_qr_mit_der_aufgerufenen_adresse(self):
        a, svg = self.holen(self.srv, "/anleitung/qr.svg", host="172.20.5.191")
        self.assertEqual(a.status, 200)
        self.assertEqual(a.getheader("Content-Type"), "image/svg+xml; charset=utf-8")
        self.assertEqual(svg, qr.svg("http://172.20.5.191/anleitung").encode())
        self.assertEqual(self.holen(self.srv, "/anleitung/qr.svg", host="böse<script>")[0].status, 400)


if __name__ == "__main__":
    unittest.main()
