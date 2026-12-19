"""Tests fuer Stufe C1: Projektzeiten als Regeln, Ferien, Ausfaelle, angepasste Tage, Buchung mit Buchungsschluss,
Haekchen "erledigt", Warnungen, Version zum Buchungsschluss und Team-Links ueber HTTP."""
import datetime
import http.client
import json
import os
import shutil
import tempfile
import threading
import unittest
from unittest import mock

from app import db, konten, projekte, server, sheet, termine
from app.projekte import ProjektFehler

DI = 1


class Termine(unittest.TestCase):
    def setUp(self):
        self.ordner = tempfile.mkdtemp()
        self.con = db.oeffnen(self.ordner)
        self.uhr("2026-11-02T10:00:00")   # Montag, KW 45
        with db.transaktion(self.con):
            self.gob = konten.anlegen(self.con, "gob", "Matthias Göbel", "admin", "geheim123", vorlaeufig=False)
            self.scu = konten.anlegen(self.con, "scu", "Herr Schu", "lehrkraft", "geheim123", vorlaeufig=False)
        leute = [{"vorname": "Lena", "nachname": "Schmitt"}, {"vorname": "Ben", "nachname": "Weber"}]
        self.klima = projekte.anlegen(self.con, "gob", "Klimaanlage", "BSMT 22b", "2026-10-26", "2027-01-04", [self.gob["id"]], leute)
        self.hub = projekte.anlegen(self.con, "gob", "Hubtisch", "bsmt 22b ", "2026-10-26", "2027-01-04", [self.gob["id"]], leute)
        self.fremd = projekte.anlegen(self.con, "scu", "Förderband", "BSMT 22b", "2026-10-26", "2027-01-04", [self.scu["id"]], leute)
        # Projekte "vorher" angelegt, damit Versionen zum Buchungsschluss entstehen duerfen
        self.con.execute("UPDATE projekt SET erstellt = '2026-10-01T08:00:00'")
        self.regel = termine.regel_anlegen(self.con, self.gob, self.regel_daten())

    def tearDown(self):
        self.con.close()
        shutil.rmtree(self.ordner, ignore_errors=True)

    def uhr(self, zeit):
        """Stellt die Uhr der Anwendung (db.jetzt, davon abgeleitet db.heute)."""
        if not hasattr(self, "zeit"):
            patcher = mock.patch.object(db, "jetzt", side_effect=lambda: self.zeit)
            patcher.start()
            self.addCleanup(patcher.stop)
        self.zeit = zeit

    def regel_daten(self, **d):
        daten = {"klasse": "BSMT 22b", "wochentag": DI, "rhythmus": "ungerade", "von": "08:00", "bis": "11:15",
                 "fenster_von": "08:30", "fenster_bis": "10:00", "laenge": 15, "schluss_tage": 1, "schluss_zeit": "18:00",
                 "gueltig_von": "2026-08-01", "gueltig_bis": "2027-07-31"}
        daten.update(d)
        return daten

    def tage(self, pid):
        p = self.con.execute("SELECT * FROM projekt WHERE id = ?", (pid,)).fetchone()
        return [t["datum"] for t in termine.projekt_tage(self.con, p)]

    def ereignisse(self, pid, art):
        return [json.loads(e["daten"]) for e in self.con.execute("SELECT * FROM ereignis WHERE projekt_id = ? AND art = ?", (pid, art))]

    # --- Projekttage ---

    def test_projekttage_ungerade_kw_ferien_ausfall(self):
        self.assertEqual(self.tage(self.klima), ["2026-11-03", "2026-11-17", "2026-12-01", "2026-12-15", "2026-12-29", "2027-01-05"])
        termine.ferien_anlegen(self.con, self.gob, {"von": "2026-12-21", "bis": "2027-01-02", "name": "Weihnachtsferien"})
        termine.ausfall_anlegen(self.con, self.gob, {"von": "2026-12-01", "grund": "Prüfung", "klasse": "BSMT 22B"})
        termine.tag_anpassen(self.con, self.gob, self.regel, "2026-12-15", {"gestrichen": True, "grund": "Ausflug"})
        self.assertEqual(self.tage(self.klima), ["2026-11-03", "2026-11-17", "2027-01-05"])
        # Ausfall gilt nur fuer die eigenen Regeln: Herr Schu hat keine Regel, sein Projekt hat keine Tage
        self.assertEqual(self.tage(self.fremd), [])
        # die Uebersicht zeigt entfallene Tage mit Grund
        u = termine.uebersicht(self.con, self.gob, "2026-11-30", wochen=5)
        self.assertEqual([(t["datum"], t["entfaellt"]) for t in u["tage"]],
                         [("2026-12-01", "Prüfung"), ("2026-12-15", "Ausflug"), ("2026-12-29", "Weihnachtsferien")])

    def test_tag_anpassen_und_plaetze(self):
        termine.tag_anpassen(self.con, self.gob, self.regel, "2026-11-03", {"fenster_von": "09:00", "fenster_bis": "10:00", "laenge": 20})
        sicht = termine.termin_sicht(self.con, self.klima)
        tag = sicht["wochen"][0]["tage"][0]
        self.assertEqual([p["uhrzeit"] for p in tag["plaetze"]], ["09:00", "09:20", "09:40"])
        with self.assertRaises(projekte.ProjektFehler):   # Montag greift die Regel nicht
            termine.tag_anpassen(self.con, self.gob, self.regel, "2026-11-02", {"gestrichen": True, "grund": "x"})

    def test_regel_pruefungen(self):
        with self.assertRaises(projekte.ProjektFehler):   # gleiches Fenster, jede Woche ueberschneidet ungerade
            termine.regel_anlegen(self.con, self.gob, self.regel_daten(klasse="BSMT 23a", rhythmus="jede", fenster_von="09:30"))
        # gerade Wochen ueberschneiden ungerade nicht
        termine.regel_anlegen(self.con, self.gob, self.regel_daten(klasse="BSMT 23a", rhythmus="gerade"))
        with self.assertRaises(projekte.ProjektFehler):
            termine.regel_anlegen(self.con, self.gob, self.regel_daten(fenster_von="09:00", fenster_bis="09:10", wochentag=3))
        with self.assertRaises(projekte.ProjektFehler):
            termine.regel_anlegen(self.con, self.gob, self.regel_daten(wochentag=3, schluss_tage=0, schluss_zeit="09:00"))
        with self.assertRaises(projekte.ProjektFehler):   # fremde Regel
            termine.regel_aendern(self.con, self.scu, self.regel, {"laenge": 20})

    # --- Buchen ---

    def test_buchen_umbuchen_belegt_schluss(self):
        termine.buchen(self.con, self.klima, "team", "Team", self.regel, "2026-11-03", "08:45")
        with self.assertRaises(projekte.ProjektFehler):   # schon vergeben
            termine.buchen(self.con, self.hub, "team", "Team", self.regel, "2026-11-03", "08:45")
        with self.assertRaises(projekte.ProjektFehler):   # gibt es nicht
            termine.buchen(self.con, self.hub, "team", "Team", self.regel, "2026-11-03", "08:50")
        with self.assertRaises(projekte.ProjektFehler):   # Regel einer anderen Lehrkraft
            termine.buchen(self.con, self.fremd, "team", "Team", self.regel, "2026-11-03", "09:00")
        # umbuchen: ein Termin je Woche, der alte wird frei
        termine.buchen(self.con, self.klima, "team", "Team", self.regel, "2026-11-03", "09:15")
        termine.buchen(self.con, self.hub, "team", "Team", self.regel, "2026-11-03", "08:45")
        sicht = termine.termin_sicht(self.con, self.hub)
        status = {p["uhrzeit"]: p["status"] for p in sicht["wochen"][0]["tage"][0]["plaetze"]}
        self.assertEqual((status["08:45"], status["09:15"], status["08:30"]), ("eigen", "belegt", "frei"))
        self.assertNotIn("team", sicht["wochen"][0]["tage"][0]["plaetze"][3])   # Team sieht nicht, wer
        lk = termine.termin_sicht(self.con, self.hub, lehrkraft=True)
        self.assertEqual(lk["wochen"][0]["tage"][0]["plaetze"][3]["team"], "Klimaanlage")
        self.assertEqual(len(self.ereignisse(self.klima, "termin_gebucht")), 2)
        # nach dem Buchungsschluss (Mo 18:00) darf nur noch die Lehrkraft aendern
        self.uhr("2026-11-02T18:00:00")
        with self.assertRaises(projekte.ProjektFehler):
            termine.buchen(self.con, self.klima, "team", "Team", self.regel, "2026-11-03", "09:30")
        with self.assertRaises(projekte.ProjektFehler):
            termine.stornieren(self.con, self.klima, "team", "Team", "2026-11-02")
        self.assertTrue(termine.termin_sicht(self.con, self.klima)["wochen"][0]["fest"])
        termine.buchen(self.con, self.klima, "lehrkraft", "gob", self.regel, "2026-11-03", "09:30")
        termine.stornieren(self.con, self.hub, "lehrkraft", "gob", "2026-11-02")
        aktiv = self.con.execute("SELECT projekt_id, uhrzeit FROM buchung WHERE aktiv = 1").fetchall()
        self.assertEqual([tuple(z) for z in aktiv], [(self.klima, "09:30")])
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM buchung").fetchone()[0], 4)   # nichts geloescht

    def test_aenderungen_heben_buchungen_auf(self):
        termine.buchen(self.con, self.klima, "team", "Team", self.regel, "2026-11-17", "09:45")
        termine.regel_aendern(self.con, self.gob, self.regel, {"fenster_bis": "09:30"})
        self.assertEqual(self.ereignisse(self.klima, "termin_entfallen")[0]["uhrzeit"], "09:45")
        termine.buchen(self.con, self.klima, "team", "Team", self.regel, "2026-11-17", "08:30")
        termine.ferien_anlegen(self.con, self.gob, {"von": "2026-11-16", "bis": "2026-11-20", "name": "Herbstferien"})
        self.assertEqual(self.ereignisse(self.klima, "termin_entfallen")[1]["grund"], "Herbstferien")
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM buchung WHERE aktiv = 1").fetchone()[0], 0)

    # --- Erledigt, Warnungen, Versionen ---

    def aufgabe(self, pid, titel, plan=(), ende=None):
        ph = sheet.lesen(self.con, pid)["phasen"][1]["id"]
        aid = sheet.aendern(self.con, pid, "team", "Team", {"aktion": "aufgabe_neu", "phase_id": ph, "titel": titel,
                                                            "verantwortlich_id": sheet.lesen(self.con, pid)["mitglieder"][0]["id"]})["aufgabe_id"]
        if plan:
            sheet.aendern(self.con, pid, "team", "Team", {"aktion": "plan", "aufgabe_id": aid, "wochen": list(plan), "wert": True})
        if ende:
            sheet.aendern(self.con, pid, "team", "Team", {"aktion": "ende", "aufgabe_id": aid, "woche": ende})
        return aid

    def arten(self, pid):
        return {w["art"]: w["stufe"] for w in termine.warnungen(self.con, pid)}

    def test_warnungen(self):
        aid = self.aufgabe(self.klima, "Lüfter auslegen", plan=["2026-10-26", "2026-11-02"], ende="2026-10-26")
        self.con.execute("UPDATE aufgabe SET verantwortlich_id = NULL WHERE id = ?", (aid,))   # angelegt vor 0.21.1
        a = self.arten(self.klima)
        self.assertEqual(a["termin_offen"], "hinweis")
        self.assertEqual(a["ampel_offen"], "hinweis")
        self.assertEqual(a["endtermin"], "warnung")
        self.assertEqual(a["verantwortlich_fehlt"], "hinweis")
        self.uhr("2026-11-02T18:05:00")
        a = self.arten(self.klima)
        self.assertEqual((a["termin_fehlt"], a["nicht_aktualisiert"]), ("warnung", "warnung"))
        sheet.aendern(self.con, self.klima, "team", "Team", {"aktion": "ampel", "aufgabe_id": aid, "woche": "2026-11-02", "ampel": "g"})
        sheet.aendern(self.con, self.klima, "team", "Team", {"aktion": "erledigt", "aufgabe_id": aid})
        termine.buchen(self.con, self.klima, "lehrkraft", "gob", self.regel, "2026-11-03", "08:30")
        a = self.arten(self.klima)
        self.assertNotIn("termin_fehlt", a)
        self.assertNotIn("nicht_aktualisiert", a)
        self.assertNotIn("endtermin", a)
        self.assertTrue(sheet.lesen(self.con, self.klima)["phasen"][1]["aufgaben"][0]["erledigt"])
        self.assertEqual(len(self.ereignisse(self.klima, "erledigt")), 1)
        # Woche ohne Projekttag (KW 46): nur die naechste Projektwoche zaehlt, ihr Schluss ist erst Mo 16.11.
        self.uhr("2026-11-10T09:00:00")
        self.assertEqual(self.arten(self.klima).get("termin_offen"), "hinweis")


    def test_warnung_der_woche_erledigen(self):
        """0.29.0: Die Lehrkraft blendet "kein Termin" und "Ampeln fehlen" aus, fuer alle; andere Warnungen bleiben."""
        self.aufgabe(self.klima, "Lüfter auslegen", plan=["2026-10-26", "2026-11-02"], ende="2026-10-26")
        self.uhr("2026-11-02T18:05:00")
        w = {x["art"]: x for x in termine.warnungen(self.con, self.klima)}
        self.assertEqual(w["termin_fehlt"]["schluessel"], "termin_fehlt:2026-11-02")
        self.assertNotIn("schluessel", w["endtermin"])   # ueberschrittener Endtermin: nur durch Erledigen weg
        termine.warnung_erledigen(self.con, self.klima, "gob", "termin_fehlt:2026-11-02")
        termine.warnung_erledigen(self.con, self.klima, "gob", w["nicht_aktualisiert"]["schluessel"])
        a = self.arten(self.klima)
        self.assertNotIn("termin_fehlt", a)
        self.assertNotIn("nicht_aktualisiert", a)
        self.assertEqual(a["endtermin"], "warnung")
        self.assertTrue(self.ereignisse(self.klima, "warnung_erledigt")[0]["text"].startswith("Kein Besprechungstermin"))
        with self.assertRaises(ProjektFehler):   # schon weg, oder gar keine Warnung der Woche
            termine.warnung_erledigen(self.con, self.klima, "gob", "termin_fehlt:2026-11-02")
        with self.assertRaises(ProjektFehler):
            termine.warnung_erledigen(self.con, self.klima, "gob", "endtermin")

    def test_version_zum_buchungsschluss(self):
        termine.buchen(self.con, self.klima, "team", "Team", self.regel, "2026-11-03", "08:30")
        self.assertEqual(termine.faellige_versionen(self.con), 0)
        self.uhr("2026-11-02T18:00:30")
        self.assertEqual(termine.faellige_versionen(self.con), 2)   # Klimaanlage und Hubtisch
        self.assertEqual(termine.faellige_versionen(self.con), 0)   # nur einmal je Woche
        v = self.con.execute("SELECT * FROM version WHERE projekt_id = ?", (self.klima,)).fetchone()
        self.assertEqual((v["art"], v["woche"]), ("buchungsschluss", "2026-11-02"))
        self.assertIn("KW 45", v["name"])
        self.assertEqual(self.ereignisse(self.klima, "version")[0]["versionsart"], "buchungsschluss")
        # Server war zum naechsten Buchungsschluss (Mo 16.11., 18:00) laenger als 2 Tage aus: nichts nachholen
        self.uhr("2026-11-19T19:00:00")
        self.assertEqual(termine.faellige_versionen(self.con), 0)

    def test_projektwochen_im_sheet(self):
        d = sheet.lesen(self.con, self.klima)
        self.assertEqual(d["projektwochen"][:2], ["2026-11-02", "2026-11-16"])
        self.assertEqual(d["ausfallwochen"], {})
        self.assertIsNone(sheet.lesen(self.con, self.fremd)["projektwochen"])   # ohne Regel: nichts schraffieren
        termine.ferien_anlegen(self.con, self.gob, {"von": "2026-12-21", "bis": "2027-01-02", "name": "Weihnachtsferien"})
        d = sheet.lesen(self.con, self.klima)
        self.assertEqual(d["ausfallwochen"], {"2026-12-28": "Weihnachtsferien"})   # KW 52 hat ohnehin keinen Projekttag
        self.assertNotIn("2026-12-28", d["projektwochen"])
        # Projekttage je Woche fuer die Ansicht "Projekttage" (eine Spalte je Tag)
        termine.regel_anlegen(self.con, self.gob, self.regel_daten(wochentag=3, rhythmus="jede", fenster_von="10:00", fenster_bis="11:00"))
        tage = sheet.lesen(self.con, self.klima)["projekttage"]
        self.assertEqual(tage["2026-11-02"], ["2026-11-03", "2026-11-05"])
        self.assertEqual(tage["2026-11-09"], ["2026-11-12"])
        self.assertNotIn("2026-12-28", tage)
        self.assertEqual(sheet.lesen(self.con, self.fremd)["projekttage"], {})

    # --- Projekttag ohne Besprechung ---

    def test_tag_ohne_besprechung(self):
        from app import besprechung
        aid = self.aufgabe(self.klima, "Lüfter auslegen", plan=["2026-11-02"])
        termine.buchen(self.con, self.klima, "team", "Team", self.regel, "2026-11-03", "08:45")
        vorschau = termine.betroffene_buchungen(self.con, self.gob, {"regel_id": self.regel, "datum": "2026-11-03"})
        self.assertEqual(vorschau, [{"team": "Klimaanlage", "datum": "2026-11-03", "uhrzeit": "08:45"}])
        termine.tag_anpassen(self.con, self.gob, self.regel, "2026-11-03", {"ohne_besprechung": True, "grund": "Klassenarbeit"})
        # der Projekttag findet statt, nur ohne Termine; die Buchung ist abgesagt, nicht geloescht
        self.assertIn("2026-11-03", self.tage(self.klima))
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM buchung WHERE aktiv = 0").fetchone()[0], 1)
        self.assertEqual(self.ereignisse(self.klima, "termin_entfallen")[0]["grund"], "keine Besprechung (Klassenarbeit)")
        with self.assertRaises(projekte.ProjektFehler):
            termine.buchen(self.con, self.hub, "team", "Team", self.regel, "2026-11-03", "08:30")
        with self.assertRaises(projekte.ProjektFehler):
            termine.buchen(self.con, self.hub, "lehrkraft", "gob", self.regel, "2026-11-03", "08:30")
        # Hinweis fuers Team mit dem abgesagten Termin, keine Termin-Warnung; die naechste Projektwoche ist buchbar
        w = {x["art"]: x for x in termine.warnungen(self.con, self.klima) if x.get("woche") in ("2026-11-02", None) or x["art"] == "termin_offen"}
        self.assertEqual(w["keine_besprechung"]["stufe"], "hinweis")
        self.assertIn("Di 03.11., 08:45 entfällt (Klassenarbeit)", w["keine_besprechung"]["text"])
        self.assertEqual(w["termin_offen"]["woche"], "2026-11-16")
        self.assertIn("ampel_offen", w)   # die Ampel bleibt Pflicht
        hub = {x["art"]: x["text"] for x in termine.warnungen(self.con, self.hub)}
        self.assertEqual(hub["keine_besprechung"], "In KW 45 gibt es keine Besprechung (Klassenarbeit). "
                                                   "Das Projekt läuft weiter, die Ampeln braucht es trotzdem.")
        # das Team sieht die ausfallende und die naechste Woche
        sicht = termine.termin_sicht(self.con, self.klima, wochen=6, aktuell=True)["wochen"]
        self.assertEqual([(x["woche"], x["ohne_besprechung"]) for x in sicht], [("2026-11-02", "Klassenarbeit"), ("2026-11-16", None)])
        self.assertEqual(sicht[0]["tage"][0]["plaetze"], [])
        # Besprechung: was das Team eintraegt, gehoert in die naechste
        self.assertEqual(besprechung.aktuelle_woche(self.con, self.klima), "2026-11-16")
        self.assertEqual(besprechung.lesen(self.con, self.klima)["ohne_besprechung"], {"woche": "2026-11-02", "grund": "Klassenarbeit"})
        # Lehrkraft: Tag mit Grund, ohne Termine, ohne "Teams ohne Termin"
        t = termine.uebersicht(self.con, self.gob, "2026-11-02", wochen=1)["tage"][0]
        self.assertEqual((t["ohne_besprechung"], t["ohne_tag"], t["plaetze"], t["ohne_termin"], t["entfaellt"]),
                         ("Klassenarbeit", True, [], [], None))
        # Version zum Buchungsschluss entsteht trotzdem
        self.uhr("2026-11-02T18:00:30")
        self.assertEqual(termine.faellige_versionen(self.con), 2)
        self.assertIn("nicht_aktualisiert", self.arten(self.klima))
        sheet.aendern(self.con, self.klima, "team", "Team", {"aktion": "ampel", "aufgabe_id": aid, "woche": "2026-11-02", "ampel": "g"})
        # zuruecksetzen: der Tag hat wieder Termine
        termine.tag_anpassen(self.con, self.gob, self.regel, "2026-11-03", {"zuruecksetzen": True})
        t = termine.uebersicht(self.con, self.gob, "2026-11-02", wochen=1)["tage"][0]
        self.assertEqual((t["ohne_besprechung"], len(t["plaetze"])), (None, 6))

    def test_ohne_besprechung_an_einem_von_zwei_tagen(self):
        """Zwei Projekttage in der Woche, nur einer faellt aus: das Team erfaehrt, warum sein Termin weg ist, und bucht neu."""
        do = termine.regel_anlegen(self.con, self.gob, self.regel_daten(wochentag=3, fenster_von="10:00", fenster_bis="11:00"))
        termine.buchen(self.con, self.klima, "team", "Team", do, "2026-11-05", "10:15")
        termine.tag_anpassen(self.con, self.gob, do, "2026-11-05", {"ohne_besprechung": True, "grund": "Klassenarbeit"})
        w = {x["art"]: x["text"] for x in termine.warnungen(self.con, self.klima)}
        self.assertEqual(w["termin_abgesagt"], "Eure Besprechung am Do 05.11., 10:15 entfällt: keine Besprechung (Klassenarbeit). "
                                               "Bitte einen anderen Termin buchen.")
        self.assertIn("termin_offen", w)
        self.assertNotIn("keine_besprechung", w)
        # nach dem Buchungsschluss: kein Vorwurf "kein Termin gebucht", das Team hatte ja gebucht
        self.uhr("2026-11-02T18:30:00")
        w = {x["art"]: x["text"] for x in termine.warnungen(self.con, self.klima)}
        self.assertNotIn("termin_fehlt", w)
        self.assertTrue(w["termin_abgesagt"].endswith("(Klassenarbeit)."))
        termine.buchen(self.con, self.klima, "lehrkraft", "gob", self.regel, "2026-11-03", "08:30")
        self.assertNotIn("termin_abgesagt", {x["art"] for x in termine.warnungen(self.con, self.klima)})

    def test_besprechung_freiwillig_in_der_projektzeit(self):
        """Freiwillig: das Team darf buchen, ohne Buchung gibt es nur einen Hinweis und nach dem Schluss keine Warnung."""
        termine.regel_aendern(self.con, self.gob, self.regel, {"besprechung": "freiwillig"})
        t = termine.uebersicht(self.con, self.gob, "2026-11-02", wochen=1)["tage"][0]
        self.assertEqual((t["freiwillig"], t["ohne_besprechung"], len(t["plaetze"])), (True, None, 6))
        w = {x["art"]: x for x in termine.warnungen(self.con, self.klima)}
        self.assertNotIn("termin_offen", w)
        self.assertEqual(w["termin_freiwillig"]["stufe"], "hinweis")
        self.assertIn("freiwillig", w["termin_freiwillig"]["text"])
        sicht = termine.termin_sicht(self.con, self.klima, wochen=1)["wochen"][0]
        self.assertTrue(sicht["freiwillig"])
        self.uhr("2026-11-02T18:30:00")
        w = {x["art"] for x in termine.warnungen(self.con, self.klima)}
        self.assertFalse(w & {"termin_fehlt", "termin_offen", "termin_freiwillig"})
        self.uhr("2026-11-02T10:00:00")
        termine.buchen(self.con, self.klima, "team", "Team", self.regel, "2026-11-03", "08:30")   # buchen geht trotzdem
        self.assertNotIn("termin_freiwillig", {x["art"] for x in termine.warnungen(self.con, self.klima)})
        with self.assertRaises(projekte.ProjektFehler):
            termine.regel_aendern(self.con, self.gob, self.regel, {"besprechung": "manchmal"})

    def test_freiwillig_und_pflicht_an_einzelnen_tagen(self):
        """Ein Tag kann von seiner Projektzeit abweichen; eine Woche mit einem Pflichttag braucht einen Termin."""
        do = termine.regel_anlegen(self.con, self.gob, self.regel_daten(wochentag=3, fenster_von="10:00", fenster_bis="11:00",
                                                                         besprechung="freiwillig"))
        w = {x["art"] for x in termine.warnungen(self.con, self.klima)}
        self.assertIn("termin_offen", w)   # dienstags Pflicht
        termine.tag_anpassen(self.con, self.gob, self.regel, "2026-11-03", {"besprechung": "freiwillig"})
        tage = termine.uebersicht(self.con, self.gob, "2026-11-02", wochen=1)["tage"]
        self.assertEqual([(t["datum"], t["freiwillig"], t["angepasst"], t["besprechung_tag"]) for t in tage],
                         [("2026-11-03", True, True, "freiwillig"), ("2026-11-05", True, False, None)])
        self.uhr("2026-11-04T19:00:00")   # nach allen Buchungsschluessen der Woche
        self.assertNotIn("termin_fehlt", {x["art"] for x in termine.warnungen(self.con, self.klima)})
        # Donnerstag als Pflicht: Woche braucht wieder einen Termin, der Dienstag bleibt freiwillig
        self.uhr("2026-11-02T10:00:00")
        termine.tag_anpassen(self.con, self.gob, do, "2026-11-05", {"besprechung": "pflicht"})
        self.assertIn("termin_offen", {x["art"] for x in termine.warnungen(self.con, self.klima)})
        termine.tag_anpassen(self.con, self.gob, do, "2026-11-05", {"zuruecksetzen": True})
        self.assertNotIn("termin_offen", {x["art"] for x in termine.warnungen(self.con, self.klima)})

    def test_projektzeit_ohne_besprechung(self):
        """Keine: die Projekttage zaehlen (Ampeln, Version), Termine gibt es nur an Tagen, die die Lehrkraft freigibt."""
        do = termine.regel_anlegen(self.con, self.gob, self.regel_daten(wochentag=3, besprechung="keine"))
        tage = {t["datum"]: t for t in termine.uebersicht(self.con, self.gob, "2026-11-02", wochen=1)["tage"]}
        self.assertEqual(tage["2026-11-05"]["ohne_besprechung"], "keine Besprechung")
        self.assertEqual(termine.plaetze(tage["2026-11-05"]), [])
        with self.assertRaises(projekte.ProjektFehler):
            termine.buchen(self.con, self.klima, "team", "Team", do, "2026-11-05", "08:30")
        termine.tag_anpassen(self.con, self.gob, do, "2026-11-05", {"besprechung": "freiwillig"})
        termine.buchen(self.con, self.klima, "team", "Team", do, "2026-11-05", "08:30")
        # ohne Besprechung belegt eine Regel kein Fenster: dienstags in geraden KW darf eine zweite liegen
        termine.regel_anlegen(self.con, self.gob, self.regel_daten(rhythmus="gerade", klasse="BSMT 21a", besprechung="keine"))
        with self.assertRaises(projekte.ProjektFehler):   # mit Besprechung schon
            termine.regel_anlegen(self.con, self.gob, self.regel_daten(rhythmus="jede", klasse="BSMT 21a"))

    def test_zeitraum_ohne_besprechung(self):
        termine.buchen(self.con, self.klima, "team", "Team", self.regel, "2026-11-17", "09:00")
        vorschau = termine.betroffene_buchungen(self.con, self.gob, {"von": "2026-11-16", "bis": "2026-12-04", "klasse": "bsmt 22b"})
        self.assertEqual([b["team"] for b in vorschau], ["Klimaanlage"])
        self.assertEqual(termine.betroffene_buchungen(self.con, self.gob, {"von": "2026-11-16", "bis": "2026-12-04", "klasse": "BSMT 21a"}), [])
        with self.assertRaises(projekte.ProjektFehler):   # endet vor dem Beginn
            termine.besprechungsfrei_anlegen(self.con, self.gob, {"von": "2026-11-20", "bis": "2026-11-16"})
        termine.besprechungsfrei_anlegen(self.con, self.gob, {"von": "2026-11-21", "bis": "2026-11-21", "klasse": "BSMT 21a"})
        fid = termine.besprechungsfrei_anlegen(self.con, self.gob, {"von": "2026-11-16", "bis": "2026-12-04", "klasse": "bsmt 22b"})
        u = termine.uebersicht(self.con, self.gob, "2026-11-16", wochen=3)
        self.assertEqual([(t["datum"], t["ohne_besprechung"], t["ohne_tag"]) for t in u["tage"]],
                         [("2026-11-17", "keine Besprechung", False), ("2026-12-01", "keine Besprechung", False)])
        self.assertEqual([z["klasse"] for z in u["besprechungsfrei"]], ["bsmt 22b", "BSMT 21a"])
        self.assertEqual(self.ereignisse(self.klima, "termin_entfallen")[0]["grund"], "keine Besprechung")
        self.uhr("2026-11-16T09:00:00")
        self.assertIn("In KW 47 gibt es keine Besprechung. Das Projekt", {x["art"]: x["text"] for x in termine.warnungen(self.con, self.hub)}["keine_besprechung"])
        with self.assertRaises(projekte.ProjektFehler):   # fremder Zeitraum
            termine.besprechungsfrei_entfernen(self.con, self.scu, fid)
        termine.besprechungsfrei_entfernen(self.con, self.gob, fid)
        u = termine.uebersicht(self.con, self.gob, "2026-11-16", wochen=3)
        self.assertEqual([t["ohne_besprechung"] for t in u["tage"]], [None, None])
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM besprechungsfrei").fetchone()[0], 2)   # nichts geloescht

    def test_team_sieht_nur_aktuelle_woche(self):
        termine.ferien_anlegen(self.con, self.gob, {"von": "2026-11-16", "bis": "2026-11-20", "name": "Herbstferien"})
        wochen = lambda: [w["woche"] for w in termine.termin_sicht(self.con, self.klima, wochen=6, aktuell=True)["wochen"]]
        self.assertEqual(wochen(), ["2026-11-02"])        # Montag: der Dienstag kommt noch
        self.uhr("2026-11-03T12:00:00")
        self.assertEqual(wochen(), ["2026-11-02"])        # am Projekttag selbst noch dieselbe Woche
        self.uhr("2026-11-04T08:00:00")
        self.assertEqual(wochen(), ["2026-11-30"])        # KW 47 sind Ferien, also KW 49
        self.assertEqual(termine.entfallende_tage(self.con, self.klima),
                         [{"datum": "2026-11-17", "woche": "2026-11-16", "grund": "Herbstferien"}])
        self.assertEqual(len(termine.termin_sicht(self.con, self.klima, wochen=6)["wochen"]), 2)   # Lehrkraft: alle


class Hauptbetreuung(unittest.TestCase):
    """Stufe Q: Lehrer A (gob) Mo und Mi, Lehrer B (scu) nur Mi. Pflicht-Besprechung nur bei der Hauptbetreuung A; ist A
    in einer Woche nicht da, gibt es keine Besprechung (seit 0.21.3, vorher freiwillig bei B)."""
    MO, MI = 0, 2

    def setUp(self):
        self.ordner = tempfile.mkdtemp()
        self.con = db.oeffnen(self.ordner)
        self.zeit = "2026-11-02T10:00:00"   # Montag, KW 45
        patcher = mock.patch.object(db, "jetzt", side_effect=lambda: self.zeit)
        patcher.start()
        self.addCleanup(patcher.stop)
        with db.transaktion(self.con):
            self.a = konten.anlegen(self.con, "gob", "Matthias Göbel", "admin", "geheim123", vorlaeufig=False)
            self.b = konten.anlegen(self.con, "scu", "Herr Schu", "lehrkraft", "geheim123", vorlaeufig=False)
        self.pid = projekte.anlegen(self.con, "gob", "Klimaanlage", "BSMT 22b", "2026-10-26", "2027-01-04",
                                    [self.a["id"], self.b["id"]], [], hauptbetreuung=self.a["id"])
        self.a_mo = termine.regel_anlegen(self.con, self.a, self.regel(self.MO, "08:30"))
        self.a_mi = termine.regel_anlegen(self.con, self.a, self.regel(self.MI, "08:30"))
        self.b_mi = termine.regel_anlegen(self.con, self.b, self.regel(self.MI, "10:30"))

    def tearDown(self):
        self.con.close()
        shutil.rmtree(self.ordner, ignore_errors=True)

    def regel(self, tag, fenster):
        h, m = fenster.split(":")
        return {"klasse": "BSMT 22b", "wochentag": tag, "rhythmus": "jede", "von": "08:00", "bis": "12:00",
                "fenster_von": fenster, "fenster_bis": "%02d:%s" % (int(h) + 1, m), "laenge": 15, "schluss_tage": 1,
                "schluss_zeit": "18:00", "gueltig_von": "2026-08-01", "gueltig_bis": "2027-07-31"}

    def woche(self, montag):
        return next(w for w in termine.termin_sicht(self.con, self.pid, wochen=8)["wochen"] if w["woche"] == montag)

    def tag(self, montag, regel):
        return next(t for t in self.woche(montag)["tage"] if t["regel_id"] == regel)

    def arten(self):
        return {w["art"] for w in termine.warnungen(self.con, self.pid)}

    def test_pflicht_nur_bei_der_hauptbetreuung(self):
        b = self.tag("2026-11-09", self.b_mi)
        self.assertEqual((b["bei"], b["plaetze"]), ("GOB", []))
        self.assertTrue(self.tag("2026-11-09", self.a_mi)["plaetze"][0]["buchbar"])
        self.assertFalse(self.woche("2026-11-09")["freiwillig"])
        with self.assertRaises(projekte.ProjektFehler):
            termine.buchen(self.con, self.pid, "team", "Team", self.b_mi, "2026-11-11", "10:30")
        self.assertIn("termin_offen", self.arten())   # Pflicht: noch kein Termin
        termine.buchen(self.con, self.pid, "team", "Team", self.a_mi, "2026-11-11", "08:30")

    def test_hauptbetreuung_ganze_woche_nicht_da(self):
        """Seit 0.21.3: kein Ausweichen zu B, die Woche ist ohne Besprechung."""
        termine.ausfall_anlegen(self.con, self.a, {"von": "2026-11-16", "bis": "2026-11-20", "grund": "Fortbildung"})
        w = self.woche("2026-11-16")
        self.assertEqual([t["regel_id"] for t in w["tage"]], [self.b_mi])
        self.assertFalse(w["freiwillig"])
        self.assertEqual(w["ohne_besprechung"], "Besprechung nur bei GOB, diese Woche keine")
        self.assertEqual((w["tage"][0]["nur_haupt"], w["tage"][0]["plaetze"]), ("GOB", []))
        self.zeit = "2026-11-13T10:00:00"   # Freitag vor der Woche: Hinweis "keine Besprechung", keine Pflicht
        kw47 = {w["art"] for w in termine.warnungen(self.con, self.pid) if w.get("woche") == "2026-11-16"}
        self.assertEqual(kw47, {"keine_besprechung"})   # weder Pflicht noch freiwillig; KW 48 bei A ist die naechste
        with self.assertRaises(projekte.ProjektFehler):
            termine.buchen(self.con, self.pid, "team", "Team", self.b_mi, "2026-11-18", "10:30")
        with self.assertRaises(projekte.ProjektFehler):   # auch die Lehrkraft bucht dort nicht
            termine.buchen(self.con, self.pid, "lehrkraft", "scu", self.b_mi, "2026-11-18", "10:30")

    def test_frueheres_ausweichen_bleibt_bestehen(self):
        """Vor 0.21.3 gebuchte Termine bei B in einer Woche ohne A bleiben gueltig, auch nach weiteren Aenderungen."""
        termine.ausfall_anlegen(self.con, self.a, {"von": "2026-11-16", "bis": "2026-11-20", "grund": "Fortbildung"})
        with db.transaktion(self.con):   # so, wie es frueher gebucht werden konnte
            self.con.execute("INSERT INTO buchung (projekt_id, projektzeit_id, datum, uhrzeit, woche, wer_art, wer, aktiv, zeit) "
                             "VALUES (?, ?, '2026-11-18', '10:30', '2026-11-16', 'team', 'Team', 1, '2026-11-02T09:00:00')",
                             (self.pid, self.b_mi))
        termine.ausfall_anlegen(self.con, self.b, {"von": "2026-11-25", "bis": "2026-11-25", "grund": "krank"})   # loest die Pruefung aus
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM buchung WHERE aktiv = 1").fetchone()[0], 1)
        w = self.woche("2026-11-16")
        self.assertEqual(w["buchung"]["uhrzeit"], "10:30")
        self.assertNotIn("keine_besprechung", self.arten())

    def test_hauptbetreuung_nur_einen_tag_nicht_da(self):
        termine.ausfall_anlegen(self.con, self.a, {"von": "2026-11-23", "bis": "2026-11-23", "grund": "krank"})
        self.assertEqual(self.tag("2026-11-23", self.b_mi)["bei"], "GOB")   # am Mittwoch ist A wieder da

    def test_ohne_hauptbetreuung_wie_bisher(self):
        projekte.aendern(self.con, "gob", self.pid, {"hauptbetreuung": None})
        b = self.tag("2026-11-09", self.b_mi)
        self.assertIsNone(b["bei"])
        self.assertFalse(b["freiwillig"])
        termine.buchen(self.con, self.pid, "team", "Team", self.b_mi, "2026-11-11", "10:30")

    def test_hauptbetreuung_setzen_hebt_buchung_bei_b_auf(self):
        projekte.aendern(self.con, "gob", self.pid, {"hauptbetreuung": ""})
        termine.buchen(self.con, self.pid, "team", "Team", self.b_mi, "2026-11-11", "10:30")
        projekte.aendern(self.con, "gob", self.pid, {"hauptbetreuung": self.a["id"]})
        self.assertEqual(self.con.execute("SELECT COUNT(*) FROM buchung WHERE aktiv = 1").fetchone()[0], 0)
        e = [json.loads(z[0]) for z in self.con.execute("SELECT daten FROM ereignis WHERE projekt_id = ? AND art = 'termin_entfallen'",
                                                         (self.pid,))]
        self.assertEqual(e[0]["grund"], "Besprechung bei GOB")
        arten = [z[0] for z in self.con.execute("SELECT art FROM ereignis WHERE projekt_id = ?", (self.pid,))]
        self.assertEqual(arten.count("hauptbetreuung_geaendert"), 2)

    def test_hauptbetreuung_pruefen(self):
        with self.assertRaises(projekte.ProjektFehler):   # muss das Projekt betreuen
            projekte.anlegen(self.con, "gob", "X", "BSMT 22b", "2026-10-26", "2027-01-04", [self.a["id"]], [],
                             hauptbetreuung=self.b["id"])
        projekte.aendern(self.con, "gob", self.pid, {"lehrkraefte": [self.b["id"]]})   # A betreut nicht mehr
        self.assertIsNone(projekte.details(self.con, self.pid)["hauptbetreuung"])
        self.assertTrue(self.tag("2026-11-09", self.b_mi)["plaetze"][0]["buchbar"])

    def test_hauptbetreuung_ohne_projektzeit_warnt(self):
        """0.21.2: Hat die Hauptbetreuung keine Projektzeit fuer die Klasse, wird sie still uebergangen. Das sagt jetzt
        eine Warnung (nur Lehrkraefte) und der Dialog (mit_projektzeit)."""
        self.assertNotIn("haupt_ohne_zeit", self.arten())
        projekte.aendern(self.con, "gob", self.pid, {"hauptbetreuung": self.b["id"]})
        self.assertNotIn("haupt_ohne_zeit", self.arten())
        self.con.execute("UPDATE projektzeit SET aktiv = 0 WHERE id = ?", (self.b_mi,))
        w = {x["art"]: x for x in termine.warnungen(self.con, self.pid)}
        self.assertEqual(w["haupt_ohne_zeit"]["stufe"], "intern")
        self.assertIn("SCU", w["haupt_ohne_zeit"]["text"])
        self.assertEqual(projekte.details(self.con, self.pid)["mit_projektzeit"], [self.a["id"]])
        # ohne Hauptbetreuung: keine Warnung
        projekte.aendern(self.con, "gob", self.pid, {"hauptbetreuung": None})
        self.assertNotIn("haupt_ohne_zeit", self.arten())

    def test_fremde_teamnamen_nur_bei_eigenen_projekten(self):
        """0.21.2: Bucht ein Team, das nur A betreut, einen Termin bei A, sieht B im gemeinsamen Projekt nur 'belegt'."""
        fremd = projekte.anlegen(self.con, "gob", "Förderband", "BSMT 22b", "2026-10-26", "2027-01-04", [self.a["id"]], [])
        termine.buchen(self.con, fremd, "team", "Team", self.a_mi, "2026-11-11", "08:30")

        def platz(fuer):
            w = next(w for w in termine.termin_sicht(self.con, self.pid, lehrkraft=True, wochen=4, fuer=fuer)["wochen"]
                     if w["woche"] == "2026-11-09")
            return next(t for t in w["tage"] if t["regel_id"] == self.a_mi)["plaetze"][0]
        self.assertEqual((platz(self.b["id"])["status"], platz(self.b["id"]).get("team")), ("belegt", None))
        self.assertEqual(platz(self.a["id"])["team"], "Förderband")

    def test_uebersicht_von_b_ohne_dieses_projekt(self):
        tage = termine.uebersicht(self.con, self.b, "2026-11-09", wochen=1)["tage"]
        self.assertEqual(tage[0]["ohne_termin"], [])
        tage = termine.uebersicht(self.con, self.a, "2026-11-09", wochen=1)["tage"]
        self.assertEqual([t["ohne_termin"][0]["titel"] for t in tage], ["Klimaanlage", "Klimaanlage"])


class TeamUeberHTTP(unittest.TestCase):
    """Neben HTTPS bedient der HTTP-Port nur die Team-Seiten; Lehrerpfade werden umgeleitet oder abgelehnt."""

    @classmethod
    def setUpClass(cls):
        cls.ordner = tempfile.mkdtemp()
        con = db.oeffnen(cls.ordner)
        with db.transaktion(con):
            k = konten.anlegen(con, "gob", "Matthias Göbel", "admin", "geheim123", vorlaeufig=False)
        pid = projekte.anlegen(con, "gob", "Klimaanlage", "BSMT 22b", "2026-10-26", "2027-01-04", [k["id"]], [])
        cls.token = con.execute("SELECT link_token FROM projekt WHERE id = ?", (pid,)).fetchone()[0]
        con.close()
        cls.srv = server.HTTPServer(("127.0.0.1", 0), server.TeamHandler, os.path.join(cls.ordner, "trackingdrs.sqlite"))
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        shutil.rmtree(cls.ordner, ignore_errors=True)

    def anfrage(self, methode, pfad, daten=None):
        v = http.client.HTTPConnection("127.0.0.1", self.srv.server_address[1], timeout=10)
        v.request(methode, pfad, body=json.dumps(daten).encode() if daten is not None else None,
                  headers={"X-TrackingDRS": "1", "Content-Type": "application/json", "Host": "trackingdrs.schule"})
        a = v.getresponse()
        roh = a.read()
        v.close()
        return a, roh

    def test_team_ja_lehrer_nein(self):
        a, roh = self.anfrage("GET", "/t/" + self.token)
        self.assertEqual(a.status, 200)
        self.assertIn(b"team.js", roh)
        a, roh = self.anfrage("GET", "/api/t/%s/termine" % self.token)
        self.assertEqual(a.status, 200)
        self.assertEqual(json.loads(roh)["termine"]["wochen"], [])
        self.assertEqual(self.anfrage("GET", "/static/stil.css")[0].status, 200)
        a, _ = self.anfrage("GET", "/lehrer")
        self.assertEqual((a.status, a.getheader("Location")), (301, "https://trackingdrs.schule/lehrer"))
        a, roh = self.anfrage("POST", "/api/anmelden", {"kuerzel": "gob", "passwort": "geheim123"})
        self.assertEqual(a.status, 403)
        self.assertIsNone(a.getheader("Set-Cookie"))
        self.assertEqual(self.anfrage("GET", "/api/projekte")[0].status, 301)


if __name__ == "__main__":
    unittest.main()
