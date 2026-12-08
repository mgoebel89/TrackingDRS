"""Sicherung einspielen (app/wiederherstellung.py): pruefen, in Stuecken hochladen, beauftragen, austauschen."""
import http.client
import json
import os
import shutil
import sqlite3
import tempfile
import threading
import unittest
import zipfile
from unittest import mock

from app import db, extras, konten, projekte, server, updates, wiederherstellung as wh


def _instanz(ordner, kuerzel, name, bild, logo):
    """Datenordner mit einem Admin, einem Projekt (zwei Teammitglieder), einer Datei in bilder/ und einem Logo."""
    con = db.oeffnen(ordner)
    with db.transaktion(con):
        k = konten.anlegen(con, kuerzel, name, "admin", "geheim123", vorlaeufig=False)
    projekte.anlegen(con, kuerzel, "Projekt von " + kuerzel.upper(), "BSMT 22b", "2026-10-26", "2027-01-04", [k["id"]],
                     [{"vorname": "Lena", "nachname": "Schmitt"}, {"vorname": "Ben", "nachname": "Weber"}])
    os.makedirs(os.path.join(ordner, "bilder"), exist_ok=True)
    with open(os.path.join(ordner, "bilder", bild), "wb") as f:
        f.write(b"\xff\xd8\xff" + kuerzel.encode() * 100)
    with open(os.path.join(ordner, logo), "wb") as f:
        f.write(b"logo-" + kuerzel.encode())
    return con, k


class Wiederherstellung(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.quelle = os.path.join(self.tmp, "schule")
        self.ziel = os.path.join(self.tmp, "internet")
        con, _ = _instanz(self.quelle, "gob", "Matthias Göbel", "abc123.jpg", "logo.png")
        self.zip = extras.sicherung(con, self.quelle)
        con.close()
        self.con, self.neu = _instanz(self.ziel, "neu", "Neues Konto", "alt999.jpg", "logo.svg")
        self.stand = os.path.join(self.tmp, "stand")
        self.einheit = os.path.join(self.tmp, "trackingdrs-wiederherstellen.path")
        for name, wert in (("STAND_DIR", self.stand), ("EINHEIT", self.einheit)):
            p = mock.patch.object(wh, name, wert)
            p.start()
            self.addCleanup(p.stop)

    def tearDown(self):
        self.con.close()

    def eigene_zip(self, dateien):
        pfad = os.path.join(self.tmp, "eigen.zip")
        with zipfile.ZipFile(pfad, "w") as z:
            for name, inhalt in dateien.items():
                z.writestr(name, inhalt)
        return pfad

    def datenbank_aus_quelle(self):
        with open(os.path.join(self.quelle, "trackingdrs.sqlite"), "rb") as f:
            return f.read()

    def test_pruefen_und_bereitlegen(self):
        a = wh.bereitlegen(self.zip, self.ziel)
        self.assertEqual((a["konten"], a["admins"], a["projekte"], a["archiviert"], a["mitglieder"]), (1, ["gob"], 1, 0, 2))
        self.assertEqual((a["dateien"], a["logo"], a["stand"]), (1, True, len(db.MIGRATIONEN)))
        self.assertTrue(a["letzte_aenderung"])
        self.assertEqual(wh.hochgeladen(self.ziel)["pruefsumme"], a["pruefsumme"])
        self.assertTrue(os.path.exists(self.zip))   # Konsole: kopiert, nicht verschoben
        wh.verwerfen(self.ziel)
        self.assertIsNone(wh.hochgeladen(self.ziel))

    def test_abgelehnte_sicherungen(self):
        gut = self.datenbank_aus_quelle()
        faelle = {
            "keine ZIP": None,
            "ohne Datenbank": {"bilder/a.jpg": b"x"},
            "Pfad nach oben": {"trackingdrs.sqlite": gut, "bilder/../../etc/passwd": b"x"},
            "Unterordner": {"trackingdrs.sqlite": gut, "bilder/x/a.jpg": b"x"},
            "fremde Datei": {"trackingdrs.sqlite": gut, "start.sh": b"x"},
            "keine Datenbank": {"trackingdrs.sqlite": b"SQLite format 3\x00" + b"\x00" * 200},
        }
        for fall, dateien in faelle.items():
            with self.subTest(fall):
                if dateien is None:
                    pfad = os.path.join(self.tmp, "kaputt.zip")
                    with open(pfad, "wb") as f:
                        f.write(b"PK\x03\x04 kaputt")
                else:
                    pfad = self.eigene_zip(dateien)
                with self.assertRaises(wh.WiederherstellungFehler):
                    wh.bereitlegen(pfad, self.ziel)
                self.assertIsNone(wh.hochgeladen(self.ziel))

    def _veraendert(self, sql):
        pfad = os.path.join(self.tmp, "veraendert.sqlite")
        with open(pfad, "wb") as f:
            f.write(self.datenbank_aus_quelle())
        c = sqlite3.connect(pfad)
        c.executescript(sql)
        c.close()
        with open(pfad, "rb") as f:
            return self.eigene_zip({"trackingdrs.sqlite": f.read()})

    def test_neuere_version_und_ohne_admin(self):
        with self.assertRaisesRegex(wh.WiederherstellungFehler, "neueren Version"):
            wh.bereitlegen(self._veraendert("PRAGMA user_version = %d" % (len(db.MIGRATIONEN) + 1)), self.ziel)
        with self.assertRaisesRegex(wh.WiederherstellungFehler, "kein .*Admin"):
            wh.bereitlegen(self._veraendert("UPDATE lehrkraft SET gesperrt = 1"), self.ziel)

    def test_zu_wenig_platz(self):
        with mock.patch.object(wh.shutil, "disk_usage", return_value=mock.Mock(free=1024)):
            with self.assertRaisesRegex(wh.WiederherstellungFehler, "Zu wenig Platz"):
                wh.bereitlegen(self.zip, self.ziel)

    def test_in_stuecken(self):
        with open(self.zip, "rb") as f:
            roh = f.read()
        teile = [roh[i:i + 1000] for i in range(0, len(roh), 1000)]
        start = 0
        for t in teile:
            start = wh.teil_annehmen(self.ziel, start, lambda f, t=t: f.write(t))
        self.assertEqual(start, len(roh))
        with self.assertRaisesRegex(wh.WiederherstellungFehler, "durcheinander"):   # Luecke
            wh.teil_annehmen(self.ziel, start + 5, lambda f: f.write(b"x"))
        upload = os.path.join(wh.ordner(self.ziel), wh.UPLOAD)
        a = wh.bereitlegen(upload, self.ziel, verschieben=True)
        self.assertFalse(os.path.exists(upload))
        self.assertEqual(a["konten"], 1)

    def test_einspielen(self):
        alte_sitzung = konten.sitzung_erzeugen(self.con, self.neu["id"])
        self.assertIsNotNone(konten.sitzung_pruefen(self.con, alte_sitzung))
        h = wh.bereitlegen(self.zip, self.ziel)
        with self.assertRaisesRegex(wh.WiederherstellungFehler, "nur im Container"):
            wh.anfordern(self.ziel, h["pruefsumme"])
        open(self.einheit, "w").close()
        with self.assertRaisesRegex(wh.WiederherstellungFehler, "geändert"):
            wh.anfordern(self.ziel, "falsch")
        wh.anfordern(self.ziel, h["pruefsumme"])
        self.assertTrue(wh.stand(self.ziel)["wartet"])
        with self.assertRaisesRegex(wh.WiederherstellungFehler, "schon"):
            wh.anfordern(self.ziel, h["pruefsumme"])
        self.con.close()

        meldungen = []
        wh.ausfuehren(self.ziel, ausgabe=meldungen.append)
        self.con = db.oeffnen(self.ziel)
        # Daten aus der Schule, nichts mehr vom alten Stand
        self.assertEqual([z[0] for z in self.con.execute("SELECT kuerzel FROM lehrkraft")], ["gob"])
        self.assertEqual([z[0] for z in self.con.execute("SELECT titel FROM projekt")], ["Projekt von GOB"])
        self.assertEqual(os.listdir(os.path.join(self.ziel, "bilder")), ["abc123.jpg"])
        self.assertTrue(os.path.exists(os.path.join(self.ziel, "logo.png")))
        self.assertFalse(os.path.exists(os.path.join(self.ziel, "logo.svg")))
        self.assertFalse(os.path.exists(os.path.join(self.ziel, "bilder.alt")))
        # alle Anmeldungen enden, der alte Stand ist gesichert, aufgeraeumt
        self.assertIsNone(konten.sitzung_pruefen(self.con, alte_sitzung))
        gesichert = [s["name"] for s in updates.sicherungen(self.ziel)]
        self.assertEqual(len(gesichert), 1)
        self.assertTrue(gesichert[0].startswith("vor-wiederherstellung-"))
        with zipfile.ZipFile(os.path.join(self.ziel, "sicherungen", gesichert[0])) as z:
            self.assertIn("bilder/alt999.jpg", z.namelist())
        s = wh.stand(self.ziel)
        self.assertFalse(s["wartet"])
        self.assertIsNone(s["hochgeladen"])
        self.assertTrue(any("ausgetauscht" in m for m in meldungen))
        # Anmelden mit dem Passwort aus der Sicherung
        self.assertEqual(konten.anmelden(self.con, "gob", "geheim123")[1]["kuerzel"], "gob")

    def test_ohne_auftrag_nichts(self):
        wh.bereitlegen(self.zip, self.ziel)
        self.con.close()
        with self.assertRaisesRegex(wh.WiederherstellungFehler, "Kein Auftrag"):
            wh.ausfuehren(self.ziel)
        self.con = db.oeffnen(self.ziel)
        self.assertEqual([z[0] for z in self.con.execute("SELECT kuerzel FROM lehrkraft")], ["neu"])

    def test_geaenderte_datei_nach_dem_auftrag(self):
        h = wh.bereitlegen(self.zip, self.ziel)
        open(self.einheit, "w").close()
        wh.anfordern(self.ziel, h["pruefsumme"])
        with open(os.path.join(wh.ordner(self.ziel), wh.HOCHGELADEN), "ab") as f:
            f.write(b"angehaengt")
        self.con.close()
        with self.assertRaisesRegex(wh.WiederherstellungFehler, "geändert"):
            wh.ausfuehren(self.ziel)
        self.con = db.oeffnen(self.ziel)
        self.assertEqual([z[0] for z in self.con.execute("SELECT kuerzel FROM lehrkraft")], ["neu"])

    def test_sicherungen_je_art(self):
        tag = [0]

        def jetzt():   # jede Sicherung an einem eigenen Tag (eindeutige Dateinamen)
            return "2026-12-%02dT10:00:00" % tag[0]
        with mock.patch.object(db, "jetzt", side_effect=jetzt), \
                mock.patch.object(updates.db, "jetzt", side_effect=jetzt):
            for art in ("update",) * 3 + ("wiederherstellung",) * 3:
                tag[0] += 1
                updates.sicherung_ablegen(self.con, self.ziel, behalten=2, art=art)
        namen = [s["name"] for s in updates.sicherungen(self.ziel)]
        self.assertEqual(sum(n.startswith("vor-update-") for n in namen), 2)
        self.assertEqual(sum(n.startswith("vor-wiederherstellung-") for n in namen), 2)


class Webserver(unittest.TestCase):
    """Hochladen in Stuecken ueber die Schnittstelle, Passwort beim Beauftragen, nur Admins."""

    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        quelle = os.path.join(self.tmp, "schule")
        con, _ = _instanz(quelle, "gob", "Matthias Göbel", "abc123.jpg", "logo.png")
        with open(extras.sicherung(con, quelle), "rb") as f:
            self.roh = f.read()
        con.close()
        self.ziel = os.path.join(self.tmp, "ziel")
        con, k = _instanz(self.ziel, "neu", "Neues Konto", "alt999.jpg", "logo.svg")
        with db.transaktion(con):
            konten.anlegen(con, "lk", "Lehrkraft", "lehrkraft", "geheim123", vorlaeufig=False)
        self.admin = konten.anmelden(con, "neu", "geheim123")[0]
        self.lehrkraft = konten.anmelden(con, "lk", "geheim123")[0]
        con.close()
        self.einheit = os.path.join(self.tmp, "einheit.path")
        open(self.einheit, "w").close()
        for ziel, name, wert in ((wh, "STAND_DIR", os.path.join(self.tmp, "stand")), (wh, "EINHEIT", self.einheit),
                                 (wh, "TEIL_MAX", 4096), (server, "SPERRE", konten.Sperre())):
            p = mock.patch.object(ziel, name, wert)
            p.start()
            self.addCleanup(p.stop)
        self.srv = server.HTTPServer(("127.0.0.1", 0), server.Handler, os.path.join(self.ziel, "trackingdrs.sqlite"))
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.addCleanup(self.srv.server_close)
        self.addCleanup(self.srv.shutdown)

    def anfrage(self, methode, pfad, inhalt=None, sitzung=None, json_daten=True):
        v = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=10)
        koepfe = {"X-TrackingDRS": "1", "Cookie": "%s=%s" % (server.COOKIE, sitzung or self.admin)}
        if inhalt is not None and json_daten:
            inhalt = json.dumps(inhalt).encode()
        v.request(methode, pfad, body=inhalt, headers=koepfe)
        a = v.getresponse()
        d = json.loads(a.read() or b"{}")
        v.close()
        return a.status, d

    def test_hochladen_und_beauftragen(self):
        status, d = self.anfrage("POST", "/api/wiederherstellung/teil?start=0", self.roh[:100], sitzung=self.lehrkraft, json_daten=False)
        self.assertEqual(status, 403)
        status, d = self.anfrage("POST", "/api/wiederherstellung/teil?start=0", b"x" * 5000, json_daten=False)
        self.assertEqual(status, 413)   # groesser als ein Stueck
        start = 0
        while start < len(self.roh):
            teil = self.roh[start:start + 4096]
            fertig = start + len(teil) >= len(self.roh)
            status, d = self.anfrage("POST", "/api/wiederherstellung/teil?start=%d%s" % (start, "&fertig=1" if fertig else ""),
                                     teil, json_daten=False)
            self.assertEqual(status, 200, d)
            start += len(teil)
        h = d["hochgeladen"]
        self.assertEqual((h["admins"], h["dateien"]), (["gob"], 1))
        status, d = self.anfrage("POST", "/api/wiederherstellung/einspielen", {"passwort": "falsch", "pruefsumme": h["pruefsumme"]})
        self.assertEqual((status, d["fehler"]), (400, "Das Passwort stimmt nicht."))
        status, d = self.anfrage("POST", "/api/wiederherstellung/einspielen", {"passwort": "geheim123", "pruefsumme": h["pruefsumme"]})
        self.assertEqual(status, 200, d)
        self.assertTrue(d["wartet"])
        status, d = self.anfrage("POST", "/api/wiederherstellung/teil?start=0", b"PK", json_daten=False)
        self.assertEqual(status, 400)   # waehrend der Auftrag wartet, kein neues Hochladen
        status, d = self.anfrage("GET", "/api/wiederherstellung", sitzung=self.lehrkraft)
        self.assertEqual(status, 403)


if __name__ == "__main__":
    unittest.main()
