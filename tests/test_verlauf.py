"""Tests fuer 0.30.0: Verlauf je Woche zusammengefasst (Reiter "Projekt & Team", Bericht) und als PDF."""
import http.client
import json
import os
import pathlib
import re
import shutil
import tempfile
import threading
import unittest
from unittest import mock

from app import db, export, konten, projekte, server, verlauf

WEB = pathlib.Path(__file__).resolve().parent.parent / "web"


class Texte(unittest.TestCase):
    def test_gleiche_arten_wie_auf_der_seite(self):
        """Die Texte gibt es zweimal (T.verlaufText fuer Cockpit/Sheet, app/verlauf.py fuer Zusammenfassung und PDF):
        beide muessen dieselben Ereignisarten kennen."""
        js = (WEB / "gemeinsam.js").read_text(encoding="utf-8")
        block = js[js.index("verlaufText(e) {"):]
        block = block[:block.index("try { return (texte[e.art]")]
        arten = set(re.findall(r"^\s{6}(\w+): \(\) =>", block, re.M))
        self.assertGreater(len(arten), 80)
        self.assertEqual(arten - set(verlauf._TEXTE), set(), "fehlt in app/verlauf.py")
        self.assertEqual(set(verlauf._TEXTE) - arten, set(), "fehlt in web/gemeinsam.js")

    def test_texte(self):
        t = lambda art, **d: verlauf.text({"art": art, "daten": d})
        self.assertEqual(t("ampel", titel="Lüfter", woche="2026-11-16", ampel="r", problem="zu laut"), "„Lüfter“: KW 47 rot – zu laut")
        self.assertEqual(t("termin_gebucht", datum="2026-11-17", uhrzeit="08:30"), "Termin gebucht: Di 17.11. 08:30")
        self.assertEqual(t("eintrag_neu", eintragsart="auftrag", text="**Messen**", frist="2026-11-20"), "Auftrag: „Messen“ bis 20.11.")
        self.assertEqual(t("unbekannt_neu"), "unbekannt_neu")
        self.assertEqual(t("ampel"), "ampel")   # fehlende Daten: nie ein Fehler


class Wochen(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.mkdtemp()
        self.con = db.oeffnen(self.ordner)
        self.zeit = "2026-10-26T08:00:00"
        uhr = mock.patch.object(db, "jetzt", side_effect=lambda: self.zeit)
        uhr.start()
        self.addCleanup(uhr.stop)
        with db.transaktion(self.con):
            gob = konten.anlegen(self.con, "gob", "Matthias Göbel", "admin", "geheim123", vorlaeufig=False)
        self.pid = projekte.anlegen(self.con, "gob", "Klimaanlage", "BSMT 22b", "2026-10-26", "2027-01-15", [gob["id"]],
                                    [{"vorname": "Lena", "nachname": "Schmitt"}])
        with db.transaktion(self.con):
            self.con.execute("INSERT INTO ferien (von, bis, name) VALUES ('2026-11-02', '2026-11-06', 'Herbstferien')")

    def tearDown(self):
        self.con.close()
        shutil.rmtree(self.ordner, ignore_errors=True)

    def ereignis(self, zeit, art, wer_art="team", wer="Team", **d):
        with db.transaktion(self.con):
            self.con.execute("INSERT INTO ereignis (zeit, projekt_id, wer_art, wer, art, daten) VALUES (?, ?, ?, ?, ?, ?)",
                             (zeit, self.pid, wer_art, wer, art, json.dumps(d)))

    def test_zusammenfassung_je_woche(self):
        for a in "ggyr":
            self.ereignis("2026-11-10T09:00:00", "ampel", titel="Lüfter", woche="2026-11-09", ampel=a)
        self.ereignis("2026-11-10T09:05:00", "aufgabe_neu", titel="Gehäuse", phase="Planen")
        self.ereignis("2026-11-10T10:00:00", "eintrag_neu", eintragsart="frage", text="Welcher Lüfter?")
        self.ereignis("2026-11-10T10:01:00", "eintrag_neu", eintragsart="frage", text="Wie laut?")
        self.ereignis("2026-11-10T10:02:00", "eintrag_neu", eintragsart="idee", text="Zwei Lüfter")
        self.ereignis("2026-11-10T11:00:00", "besprechung_abgeschlossen", "lehrkraft", "gob", woche="2026-11-09", ergebnisse=1)
        self.ereignis("2026-11-11T08:00:00", "anfrage_neu", anfrageart="rueckfrage", titel="Dürfen wir 24 V nehmen?")
        self.ereignis("2026-11-11T08:10:00", "anfrage_nachricht", "lehrkraft", "gob", anfrageart="rueckfrage", titel="Dürfen wir 24 V nehmen?", text="Ja")
        self.ereignis("2026-11-11T08:20:00", "position_entschieden", "lehrkraft", "gob", artikel="Lüfter", entscheidung="bestellen")
        self.ereignis("2026-11-11T08:21:00", "position_entschieden", "lehrkraft", "gob", artikel="Kabel", entscheidung="lager")
        self.zeit = "2026-11-19T12:00:00"
        W = verlauf.wochen(self.con, self.pid)
        self.assertEqual([w["kw"] for w in W], ["KW 47", "KW 46", "KW 45", "KW 44"])   # neueste zuerst, bis heute
        self.assertEqual((W[0]["anzahl"], W[0]["ferien"]), (0, None))
        self.assertEqual(W[2]["ferien"], "Herbstferien")
        b = {x["name"]: x["text"] for x in W[1]["bereiche"]}
        self.assertEqual(list(b), ["Tracking-Sheet", "Besprechung", "Anfragen", "Bestellung"])
        self.assertEqual(b["Tracking-Sheet"], "4 Ampeln (2 grün, 1 gelb, 1 rot) · 1 Tätigkeit neu")
        self.assertEqual(b["Besprechung"], "Besprechung KW 46 abgeschlossen (1 Ergebnis) · 2 Fragen, 1 Idee")
        self.assertEqual(b["Anfragen"], "1 neue Anfrage: „Dürfen wir 24 V nehmen?“ · 1 Nachricht")
        self.assertEqual(b["Bestellung"], "2 entschieden (1 bestellt, 1 aus dem SchulLager)")
        self.assertEqual(W[1]["ereignisse"][0]["wer"], "GOB")   # Einzelereignisse: neueste zuerst
        self.assertEqual(W[1]["ereignisse"][-1]["text"], "„Lüfter“: KW 46 grün")
        self.assertEqual(W[3]["bereiche"][0]["text"], "Projekt angelegt")
        self.assertEqual(export.bericht(self.con, self.pid)["verlauf_wochen"][1]["kw"], "KW 46")

    def test_pdf(self):
        self.ereignis("2026-11-10T09:00:00", "ampel", titel="Lüfter", woche="2026-11-09", ampel="g")
        self.zeit = "2026-11-19T12:00:00"
        kurz = verlauf.pdf(self.con, self.pid)
        lang = verlauf.pdf(self.con, self.pid, alle=True)
        self.assertTrue(kurz.startswith(b"%PDF-1.4") and kurz.rstrip().endswith(b"%%EOF"))
        self.assertIn(b"Projektverlauf", kurz)
        self.assertIn("Herbstferien".encode("cp1252"), kurz)
        self.assertNotIn(b"Alle Einzelereignisse", kurz)
        self.assertIn(b"Alle Einzelereignisse", lang)
        self.assertEqual(verlauf.dateiname(self.con, self.pid), "Verlauf Klimaanlage - 2026-11-19.pdf")


class PdfAbruf(unittest.TestCase):
    """0.30.3: das PDF steht in einer Ebene der App (Rahmen). Nur mit ?ansehen=1 darf es die eigene Seite einbetten."""

    def setUp(self):
        self.ordner = tempfile.mkdtemp()
        con = db.oeffnen(self.ordner)
        with db.transaktion(con):
            gob = konten.anlegen(con, "gob", "Matthias Göbel", "admin", "geheim123", vorlaeufig=False)
        self.pid = projekte.anlegen(con, "gob", "Klimaanlage", "BSMT 22b", "2026-10-26", "2027-01-15", [gob["id"]], [])
        with db.transaktion(con):
            self.sitzung = konten.sitzung_erzeugen(con, gob["id"])
        con.close()
        self.srv = server.HTTPServer(("127.0.0.1", 0), server.Handler, os.path.join(self.ordner, "trackingdrs.sqlite"))
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown()
        self.srv.server_close()
        shutil.rmtree(self.ordner, ignore_errors=True)

    def holen(self, pfad):
        v = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=10)
        v.request("GET", pfad, headers={"Cookie": "tdrs=" + self.sitzung})
        a = v.getresponse()
        a.read()
        v.close()
        return a

    def test_nur_ansehen_im_rahmen(self):
        a = self.holen("/api/projekte/%d/verlauf.pdf?ansehen=1" % self.pid)
        self.assertEqual((a.status, a.getheader("Content-Type")), (200, "application/pdf"))
        self.assertTrue(a.getheader("Content-Disposition").startswith("inline;"))
        self.assertEqual(a.getheader("X-Frame-Options"), "SAMEORIGIN")
        self.assertIn("frame-ancestors 'self'", a.getheader("Content-Security-Policy"))
        a = self.holen("/api/projekte/%d/verlauf.pdf" % self.pid)
        self.assertTrue(a.getheader("Content-Disposition").startswith("attachment;"))
        self.assertEqual(a.getheader("X-Frame-Options"), "DENY")
        self.assertIn("frame-ancestors 'none'", a.getheader("Content-Security-Policy"))
        self.assertEqual(self.holen("/lehrer").getheader("X-Frame-Options"), "DENY")   # Seiten nie im Rahmen


if __name__ == "__main__":
    unittest.main()
