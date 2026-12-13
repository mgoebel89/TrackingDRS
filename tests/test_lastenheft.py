"""Lastenheft mit Versionen (0.22.0, frueher Mindmap): Uebernahme der bisherigen Mindmaps als Version 1, neue Versionen
nur als PDF/Office, umbenennen (auch der Download-Name), loeschen nur ausblenden, "neu" fuer das Team."""
import base64
import os
import shutil
import tempfile
import unittest
from unittest import mock

from app import db, extras, konten, lastenheft, projekte, server

PDF = base64.b64encode(b"%PDF-1.4\n%\xe2\xe3\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF").decode()
DOCX = base64.b64encode(b"PK\x03\x04" + b"\x00" * 100).decode()
DOC = base64.b64encode(b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1" + b"\x00" * 100).decode()
RTF = base64.b64encode(b"{\\rtf1\\ansi Lastenheft}").decode()
JPEG = base64.b64encode(b"\xff\xd8\xff\xe0" + b"\x00" * 300).decode()


class H:
    """Handler-Ersatz: merkt sich die Antwort."""
    def __init__(self, ordner, pfad="/x"):
        self.server = type("S", (), {"daten_dir": ordner})()
        self.path = pfad

    def antwort(self, status, inhalt, typ=None, extra=(), **mehr):
        self.status, self.inhalt, self.typ, self.extra = status, inhalt, typ, dict(extra)

    def datei(self, pfad, typ=None, cache=False):
        with open(pfad, "rb") as f:
            self.antwort(200, f.read(), typ)


class Uebernahme(unittest.TestCase):
    """Das Update macht aus der aktuellen Mindmap jedes Projekts Version 1; nichts geht verloren."""

    def setUp(self):
        self.ordner = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.ordner, True)

    def test_aktuelle_mindmap_wird_version_1(self):
        con = db.verbinden(os.path.join(self.ordner, "trackingdrs.sqlite"))
        self.addCleanup(con.close)
        with mock.patch.object(db, "MIGRATIONEN", db.MIGRATIONEN[:23]):
            db.migrieren(con)
        with db.transaktion(con):
            gob = konten.anlegen(con, "gob", "Matthias Göbel", "admin", "geheim123", vorlaeufig=False)
        pids = [projekte.anlegen(con, "gob", t, "BSMT 22b", "2026-10-26", "2027-01-04", [gob["id"]], []) for t in ("A", "B", "C")]
        zeilen = [  # (projekt, name, typ, titel, verworfen)
            (pids[0], "a" * 24, "image/jpeg", "Mindmap", 1),           # ersetzt
            (pids[0], "b" * 24, "application/pdf", "Mindmap Klima", 0),  # aktuell
            (pids[1], "c" * 24, "image/png", "Ideen", 0),
            (pids[2], "d" * 24, "application/pdf", "weg", 1),           # nur ersetzte: kein Lastenheft
        ]
        with db.transaktion(con):
            for pid, name, typ, titel, verworfen in zeilen:
                con.execute("INSERT INTO datei (projekt_id, art, name, typ, titel, verworfen, erstellt, wer_art, wer) "
                            "VALUES (?, 'mindmap', ?, ?, ?, ?, '2026-10-27T10:00:00', 'lehrkraft', 'gob')", (pid, name, typ, titel, verworfen))
        vorher = [tuple(z) for z in con.execute("SELECT * FROM datei ORDER BY id")]
        db.migrieren(con)
        self.assertEqual([tuple(z) for z in con.execute("SELECT * FROM datei ORDER BY id")], vorher)   # unveraendert
        a = lastenheft.versionen(con, pids[0], lehrkraft=True)
        self.assertEqual([(v["version"], v["titel"], v["dateiname"], v["neu"]) for v in a], [(1, "Mindmap Klima", "Mindmap Klima.pdf", False)])
        self.assertEqual(con.execute("SELECT datei FROM lastenheft WHERE projekt_id = ?", (pids[0],)).fetchone()[0], "b" * 24 + ".pdf")
        b = lastenheft.aktuell(con, pids[1])
        self.assertEqual((b["version"], b["dateiname"], b["bild"]), (1, "Ideen.png", True))
        self.assertIsNone(lastenheft.aktuell(con, pids[2]))
        # die alte Datei ist unter dem Namen der Version abrufbar
        os.makedirs(os.path.join(self.ordner, "bilder"))
        with open(os.path.join(self.ordner, "bilder", "b" * 24 + ".pdf"), "wb") as f:
            f.write(b"%PDF-1.4 alt")
        self.assertEqual(lastenheft.datei(con, self.ordner, pids[0], a[0]["id"])[2], "Mindmap Klima.pdf")


class Lastenheft(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.mkdtemp()
        self.con = db.oeffnen(self.ordner)
        with db.transaktion(self.con):
            self.gob = konten.anlegen(self.con, "gob", "Matthias Göbel", "admin", "geheim123", vorlaeufig=False)
        self.pid = projekte.anlegen(self.con, "gob", "Klimaanlage", "BSMT 22b", "2026-10-26", "2027-01-04", [self.gob["id"]],
                                    [{"vorname": "Lena", "nachname": "Schmitt"}])
        self.token = self.con.execute("SELECT link_token FROM projekt WHERE id = ?", (self.pid,)).fetchone()[0]

    def tearDown(self):
        self.con.close()
        shutil.rmtree(self.ordner, ignore_errors=True)

    def hoch(self, inhalt, dateiname, titel=""):
        return lastenheft.hochladen(self.con, self.pid, self.ordner, "gob", {"inhalt": inhalt, "dateiname": dateiname, "titel": titel})

    def test_formate(self):
        for inhalt, name in ((PDF, "a.pdf"), (DOCX, "a.docx"), (DOC, "a.doc"), (DOCX, "a.odt"), (RTF, "a.RTF")):
            self.hoch(inhalt, name)
        self.assertEqual([v["endung"] for v in lastenheft.versionen(self.con, self.pid)], ["rtf", "odt", "doc", "docx", "pdf"])
        for inhalt, name in ((JPEG, "a.jpg"), (PDF, "a.xlsx"), (PDF, "a"), (DOCX, "a.pdf"), (base64.b64encode(b"<html>").decode(), "a.doc"), ("", "a.pdf")):
            with self.subTest(name=name), self.assertRaises(projekte.ProjektFehler):
                self.hoch(inhalt, name)
        self.assertEqual(len(lastenheft.versionen(self.con, self.pid)), 5)

    def test_versionen_umbenennen_loeschen_zurueckholen(self):
        v1 = self.hoch(PDF, "Lastenheft Klima.pdf")
        v2 = self.hoch(DOCX, "lh-neu.docx", titel="Lastenheft Klima / Stand Dezember")
        team = lastenheft.versionen(self.con, self.pid)
        self.assertEqual([(v["version"], v["titel"]) for v in team], [(2, "Lastenheft Klima Stand Dezember"), (1, "Lastenheft Klima")])
        self.assertNotIn("geloescht", team[0])   # das Team sieht keine Loesch-Angaben
        lastenheft.aendern(self.con, self.pid, "gob", v2, {"titel": "Lastenheft V2"})
        self.assertEqual(lastenheft.datei(self.con, self.ordner, self.pid, v2)[2], "Lastenheft V2.docx")
        with self.assertRaises(projekte.ProjektFehler):
            lastenheft.aendern(self.con, self.pid, "gob", v2, {"titel": "  "})
        lastenheft.aendern(self.con, self.pid, "gob", v2, {"loeschen": True})
        self.assertEqual(lastenheft.aktuell(self.con, self.pid)["version"], 1)
        self.assertEqual([v["version"] for v in lastenheft.versionen(self.con, self.pid)], [1])
        self.assertEqual([(v["version"], bool(v["geloescht"])) for v in lastenheft.versionen(self.con, self.pid, lehrkraft=True)],
                         [(2, True), (1, False)])
        pfad = os.path.join(self.ordner, "bilder", self.con.execute("SELECT datei FROM lastenheft WHERE id = ?", (v2,)).fetchone()[0])
        self.assertTrue(os.path.exists(pfad))   # die Datei bleibt
        with self.assertRaises(projekte.ProjektFehler):
            lastenheft.datei(self.con, self.ordner, self.pid, v2, team=True)
        # die naechste Version bekommt eine neue Nummer, die alten bleiben
        v3 = self.hoch(PDF, "x.pdf")
        self.assertEqual(lastenheft.aktuell(self.con, self.pid)["version"], 3)
        lastenheft.aendern(self.con, self.pid, "gob", v2, {"zurueckholen": True})
        self.assertEqual([v["version"] for v in lastenheft.versionen(self.con, self.pid)], [3, 2, 1])
        arten = [e[0] for e in self.con.execute("SELECT art FROM ereignis WHERE art LIKE 'lastenheft%' ORDER BY id")]
        self.assertEqual(arten, ["lastenheft_neu", "lastenheft_neu", "lastenheft_umbenannt", "lastenheft_geloescht", "lastenheft_neu",
                                 "lastenheft_zurueck"])
        # archiviert: nichts mehr aendern
        projekte.archivieren(self.con, "gob", self.pid, True)
        for aktion in (lambda: self.hoch(PDF, "y.pdf"), lambda: lastenheft.aendern(self.con, self.pid, "gob", v3, {"loeschen": True})):
            with self.assertRaises(projekte.ProjektFehler):
                aktion()

    def test_team_neu_hinweis_und_download(self):
        lid = self.hoch(PDF, "Lastenheft.pdf")
        h = H(self.ordner)
        with mock.patch.object(server, "_daten_dir", return_value=self.ordner):
            server.api_team_extras(h, self.con, {}, self.token)
            self.assertEqual([(v["version"], v["neu"]) for v in h.inhalt["lastenheft"]], [(1, True)])
            self.assertNotIn("lastenheft_endungen", h.inhalt)
            self.assertEqual([w["art"] for w in server._team_termine(self.con, self.pid)["warnungen"] if w["art"] == "lastenheft_neu"],
                             ["lastenheft_neu"])
            server.api_team_lastenheft(h, self.con, {}, self.token, str(lid))
            self.assertTrue(h.inhalt.startswith(b"%PDF"))
            self.assertIn('filename="Lastenheft.pdf"', h.extra["Content-Disposition"])
            server.api_team_extras(h, self.con, {}, self.token)
            self.assertFalse(h.inhalt["lastenheft"][0]["neu"])
            self.assertEqual([w for w in server._team_termine(self.con, self.pid)["warnungen"] if w["art"] == "lastenheft_neu"], [])
            # Umlaute im Namen: ASCII-Ersatz und UTF-8
            lastenheft.aendern(self.con, self.pid, "gob", lid, {"titel": "Lastenheft Kühlung"})
            server.api_team_lastenheft(h, self.con, {}, self.token, str(lid))
            self.assertIn("filename*=UTF-8''Lastenheft%20K%C3%BChlung.pdf", h.extra["Content-Disposition"])
            # fremdes Projekt
            andere = projekte.anlegen(self.con, "gob", "Hubtisch", "BSMT 22b", "2026-10-26", "2027-01-04", [self.gob["id"]], [])
            token2 = self.con.execute("SELECT link_token FROM projekt WHERE id = ?", (andere,)).fetchone()[0]
            with self.assertRaises(projekte.ProjektFehler):
                server.api_team_lastenheft(h, self.con, {}, token2, str(lid))

    def test_endgueltig_loeschen_nimmt_die_dateien_mit(self):
        self.hoch(PDF, "a.pdf")
        self.hoch(DOCX, "b.docx")
        bilder = os.path.join(self.ordner, "bilder")
        self.assertEqual(len(os.listdir(bilder)), 2)
        projekte.archivieren(self.con, "gob", self.pid, True)
        extras.loeschen(self.con, self.pid, self.ordner, "gob", "Klimaanlage")
        self.assertEqual(os.listdir(bilder), [])
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM lastenheft").fetchone()[0], 0)


if __name__ == "__main__":
    unittest.main()
