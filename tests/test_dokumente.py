"""Tests fuer die Dokumente (Stufe M): hochladen, mehreren Projekten zuordnen, Team laedt herunter, entfernen, loeschen."""
import base64
import os
import shutil
import tempfile
import unittest
from unittest import mock

from app import db, dokumente, extras, konten, projekte, server

PDF = base64.b64encode(b"%PDF-1.4\n1 0 obj<<>>endobj\n%%EOF").decode()
DOCX = base64.b64encode(b"PK\x03\x04" + b"\x00" * 100).decode()


class Dokumente(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.mkdtemp()
        self.con = db.oeffnen(self.ordner)
        uhr = mock.patch.object(db, "jetzt", return_value="2026-11-02T10:00:00")
        uhr.start()
        self.addCleanup(uhr.stop)
        with db.transaktion(self.con):
            self.gob = konten.anlegen(self.con, "gob", "Matthias Göbel", "admin", "geheim123", vorlaeufig=False)
            self.mue = konten.anlegen(self.con, "mue", "Anna Müller", "lehrkraft", "geheim123", vorlaeufig=False)
        leute = [{"vorname": "Lena", "nachname": "Schmitt"}]
        self.pid = projekte.anlegen(self.con, "gob", "Klimaanlage", "BSMT 22b", "2026-10-26", "2027-01-04", [self.mue["id"]], leute)
        self.zwei = projekte.anlegen(self.con, "gob", "Hubtisch", "BSMT 22b", "2026-10-26", "2027-01-04", [self.mue["id"]], leute)
        self.fremd = projekte.anlegen(self.con, "gob", "Roboter", "BSMT 22a", "2026-10-26", "2027-01-04", [self.gob["id"]], leute)
        self.konto = self.con.execute("SELECT * FROM lehrkraft WHERE kuerzel = 'mue'").fetchone()

    def tearDown(self):
        self.con.close()
        shutil.rmtree(self.ordner, ignore_errors=True)

    def _token(self, pid):
        return self.con.execute("SELECT link_token FROM projekt WHERE id = ?", (pid,)).fetchone()[0]

    def test_hochladen_fuer_mehrere_projekte_eine_datei(self):
        did = dokumente.hochladen(self.con, self.konto, self.pid, self.ordner,
                                  {"inhalt": PDF, "dateiname": "C:\\Daten\\Datenblatt Lüfter.pdf", "projekte": [self.zwei]})
        for pid in (self.pid, self.zwei):
            d = dokumente.liste(self.con, pid)
            self.assertEqual([(x["id"], x["titel"], x["dateiname"], x["art"]) for x in d],
                             [(did, "Datenblatt Lüfter", "Datenblatt Lüfter.pdf", "PDF")])
        self.assertEqual(len([n for n in os.listdir(os.path.join(self.ordner, "bilder")) if n.endswith(".dok")]), 1)
        self.assertEqual(dokumente.liste(self.con, self.fremd), [])
        pfad, typ, name = dokumente.datei(self.con, self.ordner, self.zwei, did)
        self.assertEqual((typ, name), ("application/pdf", "Datenblatt Lüfter.pdf"))
        with self.assertRaises(projekte.ProjektFehler):   # nicht zugeordnet
            dokumente.datei(self.con, self.ordner, self.fremd, did)
        self.assertTrue(self.con.execute("SELECT 1 FROM ereignis WHERE projekt_id = ? AND art = 'dokument_neu'", (self.zwei,)).fetchone())

    def test_pruefungen(self):
        with self.assertRaises(projekte.ProjektFehler):   # fremdes Projekt
            dokumente.hochladen(self.con, self.konto, self.pid, self.ordner, {"inhalt": PDF, "dateiname": "a.pdf", "projekte": [self.fremd]})
        with self.assertRaises(projekte.ProjektFehler):   # Endung nicht erlaubt
            dokumente.hochladen(self.con, self.konto, self.pid, self.ordner, {"inhalt": PDF, "dateiname": "seite.html"})
        with self.assertRaises(projekte.ProjektFehler):   # Inhalt passt nicht zur Endung
            dokumente.hochladen(self.con, self.konto, self.pid, self.ordner, {"inhalt": DOCX, "dateiname": "a.pdf"})
        with self.assertRaises(projekte.ProjektFehler):
            dokumente.hochladen(self.con, self.konto, self.pid, self.ordner, {"inhalt": "", "dateiname": "a.pdf"})
        with mock.patch.object(dokumente, "MAX_DOKUMENT", 10), self.assertRaises(projekte.ProjektFehler):
            dokumente.hochladen(self.con, self.konto, self.pid, self.ordner, {"inhalt": PDF, "dateiname": "a.pdf"})
        did = dokumente.hochladen(self.con, self.konto, self.pid, self.ordner, {"inhalt": DOCX, "dateiname": "Vorlage.docx"})
        self.assertEqual(dokumente.liste(self.con, self.pid)[0]["art"], "Word")
        dokumente.hochladen(self.con, self.konto, self.pid, self.ordner,
                            {"inhalt": base64.b64encode(b"ISO-10303-21;").decode(), "dateiname": "gehaeuse.STEP"})
        self.assertEqual(len(dokumente.liste(self.con, self.pid)), 2)
        self.assertTrue(did)

    def test_aendern_zuordnen_entfernen(self):
        did = dokumente.hochladen(self.con, self.konto, self.pid, self.ordner, {"inhalt": PDF, "dateiname": "a.pdf"})
        dokumente.aendern(self.con, self.konto, self.pid, did, {"titel": "Motor", "beschreibung": "für den Antrieb", "projekte": [self.zwei]})
        self.assertEqual(dokumente.liste(self.con, self.zwei)[0]["titel"], "Motor")
        self.assertEqual([p["id"] for p in dokumente.liste(self.con, self.pid, self.konto)[0]["projekte"]], sorted([self.pid, self.zwei],
                         key=lambda x: {self.pid: "Klimaanlage", self.zwei: "Hubtisch"}[x]))
        dokumente.aendern(self.con, self.konto, self.pid, did, {"projekte": []})   # aus dem zweiten Projekt nehmen
        self.assertEqual(dokumente.liste(self.con, self.zwei), [])
        self.assertEqual(len(dokumente.liste(self.con, self.pid)), 1)   # das Projekt der Seite bleibt
        dokumente.aendern(self.con, self.konto, self.pid, did, {"projekte": [self.zwei]})   # wieder rein
        dokumente.entfernen(self.con, self.konto, self.pid, did)
        self.assertEqual(dokumente.liste(self.con, self.pid), [])
        self.assertEqual(len(dokumente.liste(self.con, self.zwei)), 1)
        with self.assertRaises(projekte.ProjektFehler):
            dokumente.entfernen(self.con, self.konto, self.pid, did)

    def test_team_sieht_und_laedt_herunter(self):
        did = dokumente.hochladen(self.con, self.konto, self.pid, self.ordner, {"inhalt": PDF, "dateiname": "Datenblatt.pdf"})

        class H:
            def __init__(self, ordner):
                self.server = type("S", (), {"daten_dir": ordner})()
                self.ordner = ordner

            def antwort(self, status, inhalt, typ=None, extra=(), **mehr):
                self.status, self.inhalt, self.typ, self.extra = status, inhalt, typ, dict(extra)
        h = H(self.ordner)
        with mock.patch.object(server, "_daten_dir", return_value=self.ordner):
            server.api_team_extras(h, self.con, {}, self._token(self.pid))
            self.assertEqual([d["id"] for d in h.inhalt["dokumente"]], [did])
            self.assertNotIn("dokument_projekte", h.inhalt)
            server.api_team_dokument(h, self.con, {}, self._token(self.pid), str(did))
            self.assertTrue(h.inhalt.startswith(b"%PDF"))
            self.assertIn("attachment", h.extra["Content-Disposition"])
            with self.assertRaises(projekte.ProjektFehler):
                server.api_team_dokument(h, self.con, {}, self._token(self.fremd), str(did))

    def test_endgueltig_loeschen_behaelt_geteilte_dateien(self):
        geteilt = dokumente.hochladen(self.con, self.konto, self.pid, self.ordner, {"inhalt": PDF, "dateiname": "a.pdf", "projekte": [self.zwei]})
        allein = dokumente.hochladen(self.con, self.konto, self.pid, self.ordner, {"inhalt": PDF, "dateiname": "b.pdf"})
        projekte.archivieren(self.con, "gob", self.pid, True)
        extras.loeschen(self.con, self.pid, self.ordner, "gob", "Klimaanlage")
        self.assertEqual([d["id"] for d in dokumente.liste(self.con, self.zwei)], [geteilt])
        self.assertTrue(os.path.exists(dokumente.datei(self.con, self.ordner, self.zwei, geteilt)[0]))
        self.assertIsNone(self.con.execute("SELECT 1 FROM dokument WHERE id = ?", (allein,)).fetchone())
        self.assertEqual(len([n for n in os.listdir(os.path.join(self.ordner, "bilder")) if n.endswith(".dok")]), 1)


if __name__ == "__main__":
    unittest.main()
