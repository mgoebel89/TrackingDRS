"""Lastenheft je Projekt mit Versionen (0.22.0, frueher "Mindmap").

Die Lehrkraft laedt das Lastenheft als PDF oder Office-Datei (doc, docx, odt, rtf) hoch. Jedes Hochladen ist eine neue
Version (1, 2, 3 ...); das Team sieht die neueste gross mit Nummer und Datum, "neu", solange es sie noch nicht geoeffnet
hat, und darunter die aelteren Versionen. Jede Version laesst sich umbenennen (der Name ist auch der Dateiname beim
Herunterladen) und loeschen. Loeschen blendet die Version nur aus (geloescht = Zeitpunkt); die Datei bleibt im Ordner
bilder/ und in der Sicherung, die Lehrkraft kann sie zurueckholen. Die Nummern der anderen Versionen bleiben gleich.

Die bisherige Mindmap jedes Projekts ist beim Update (Migration 24) unter ihrem Namen Version 1 geworden; ihre Datei und
ihre Zeile in `datei` bleiben unveraendert. Mindmaps waren auch Bilder (JPEG/PNG): die lassen sich weiter ansehen, neue
Versionen nehmen nur PDF und Office.
"""
import base64
import binascii
import os
import secrets
import unicodedata

from . import db
from .projekte import ProjektFehler

MAX_BYTES = 20 * 1024 * 1024
PDF, ZIP, OLE = b"%PDF-", b"PK\x03\x04", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
# Endung -> (Typ, erlaubte Dateianfaenge, kurzer Name fuer die Anzeige). Nur diese duerfen neu hochgeladen werden.
ARTEN = {
    "pdf": ("application/pdf", (PDF,), "PDF"),
    "docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", (ZIP,), "Word"),
    "doc": ("application/msword", (OLE,), "Word"),
    "odt": ("application/vnd.oasis.opendocument.text", (ZIP,), "Text"),
    "rtf": ("application/rtf", (b"{\\rtf",), "RTF"),
}
BILDER = {"jpg": ("image/jpeg", "Bild"), "png": ("image/png", "Bild")}   # nur aus der Mindmap-Zeit
NAME_MAX = 120


def endungen():
    return sorted(ARTEN)


def _offen(con, pid):
    p = con.execute("SELECT archiviert FROM projekt WHERE id = ?", (pid,)).fetchone()
    if p is None:
        raise ProjektFehler("Dieses Projekt gibt es nicht.")
    if p["archiviert"]:
        raise ProjektFehler("Das Projekt ist archiviert.")


def titel_pruefen(titel):
    """Name der Version ohne Endung: ohne Pfad und Zeichen, die in Dateinamen stoeren, hoechstens 120 Zeichen."""
    t = unicodedata.normalize("NFC", str(titel or "")).replace("\\", " ").replace("/", " ")
    t = " ".join("".join(c for c in t if c.isprintable() and c not in '"<>|:*?').split()).strip(" .")
    if not t:
        raise ProjektFehler("Bitte einen Namen angeben.")
    if len(t) > NAME_MAX:
        raise ProjektFehler("Der Name ist zu lang (höchstens %d Zeichen)." % NAME_MAX)
    return t


def _endung(dateiname):
    name = str(dateiname or "")
    endung = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if endung not in ARTEN:
        raise ProjektFehler("Bitte das Lastenheft als PDF oder Office-Datei hochladen (%s)."
                            % ", ".join("." + e for e in endungen()))
    return endung


def _lesen(inhalt_b64, endung):
    try:
        roh = base64.b64decode(inhalt_b64 or "", validate=True)
    except (binascii.Error, ValueError):
        raise ProjektFehler("Die Datei konnte nicht gelesen werden.")
    if not roh:
        raise ProjektFehler("Die Datei ist leer.")
    if len(roh) > MAX_BYTES:
        raise ProjektFehler("Die Datei ist zu groß (höchstens %d MB)." % (MAX_BYTES // (1024 * 1024)))
    if not any(roh.startswith(a) for a in ARTEN[endung][1]):
        raise ProjektFehler("Der Inhalt passt nicht zur Endung .%s." % endung)
    return roh


def dateiname(z):
    return "%s.%s" % (z["titel"], z["endung"])


def _sicht(z, lehrkraft=False):
    art = ARTEN.get(z["endung"], (None, None, None))[2] or BILDER.get(z["endung"], (None, "Datei"))[1]
    d = {"id": z["id"], "version": z["version"], "titel": z["titel"], "dateiname": dateiname(z), "endung": z["endung"],
         "typ": z["typ"], "art": art, "bild": z["endung"] in BILDER, "groesse": z["groesse"], "erstellt": z["erstellt"],
         "wer": z["wer"], "neu": z["team_gesehen"] is None}
    if lehrkraft:
        d["team_gesehen"] = z["team_gesehen"]
        d["geloescht"] = z["geloescht"]
        d["geloescht_von"] = z["geloescht_von"]
    return d


def versionen(con, pid, lehrkraft=False):
    """Versionen des Projekts, neueste zuerst. Das Team sieht nur die nicht geloeschten; die Lehrkraft alle (mit
    `geloescht`)."""
    sql = "SELECT * FROM lastenheft WHERE projekt_id = ?" + ("" if lehrkraft else " AND geloescht IS NULL") + " ORDER BY version DESC"
    return [_sicht(z, lehrkraft) for z in con.execute(sql, (pid,))]


def aktuell(con, pid):
    z = con.execute("SELECT * FROM lastenheft WHERE projekt_id = ? AND geloescht IS NULL ORDER BY version DESC LIMIT 1",
                    (pid,)).fetchone()
    return _sicht(z) if z else None


def hochladen(con, pid, daten_dir, wer, d):
    """Neue Version. d: inhalt (Base64), dateiname (fuer die Endung), titel (Name, sonst der Dateiname ohne Endung).
    Rueckgabe: id der Version."""
    _offen(con, pid)
    endung = _endung(d.get("dateiname"))
    titel = titel_pruefen(d.get("titel") or str(d.get("dateiname")).rsplit(".", 1)[0])
    roh = _lesen(d.get("inhalt"), endung)
    ordner = os.path.join(daten_dir, "bilder")
    os.makedirs(ordner, exist_ok=True)
    datei = "%s.%s" % (secrets.token_hex(12), endung)
    with open(os.path.join(ordner, datei), "wb") as f:
        f.write(roh)
    try:
        with db.transaktion(con):
            version = con.execute("SELECT COALESCE(MAX(version), 0) + 1 FROM lastenheft WHERE projekt_id = ?", (pid,)).fetchone()[0]
            lid = con.execute("INSERT INTO lastenheft (projekt_id, version, titel, endung, typ, datei, groesse, erstellt, wer) "
                              "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                              (pid, version, titel, endung, ARTEN[endung][0], datei, len(roh), db.jetzt(), wer)).lastrowid
            db.ereignis(con, pid, "lehrkraft", wer, "lastenheft_neu", lastenheft_id=lid, version=version, titel=titel)
    except Exception:
        os.remove(os.path.join(ordner, datei))
        raise
    return lid


def _version(con, pid, lid):
    try:
        lid = int(lid)
    except (TypeError, ValueError):
        raise ProjektFehler("Ungültige Version.")
    z = con.execute("SELECT * FROM lastenheft WHERE id = ? AND projekt_id = ?", (lid, pid)).fetchone()
    if z is None:
        raise ProjektFehler("Diese Version des Lastenhefts gibt es nicht.")
    return z


def aendern(con, pid, wer, lid, d):
    """Umbenennen (d['titel']), loeschen (d['loeschen']) oder zurueckholen (d['zurueckholen']) einer Version."""
    _offen(con, pid)
    z = _version(con, pid, lid)
    with db.transaktion(con):
        if d.get("loeschen"):
            if z["geloescht"] is None:
                con.execute("UPDATE lastenheft SET geloescht = ?, geloescht_von = ? WHERE id = ?", (db.jetzt(), wer, z["id"]))
                db.ereignis(con, pid, "lehrkraft", wer, "lastenheft_geloescht", lastenheft_id=z["id"], version=z["version"], titel=z["titel"])
        elif d.get("zurueckholen"):
            if z["geloescht"] is not None:
                con.execute("UPDATE lastenheft SET geloescht = NULL, geloescht_von = NULL WHERE id = ?", (z["id"],))
                db.ereignis(con, pid, "lehrkraft", wer, "lastenheft_zurueck", lastenheft_id=z["id"], version=z["version"], titel=z["titel"])
        else:
            titel = titel_pruefen(d.get("titel"))
            if titel != z["titel"]:
                con.execute("UPDATE lastenheft SET titel = ? WHERE id = ?", (titel, z["id"]))
                db.ereignis(con, pid, "lehrkraft", wer, "lastenheft_umbenannt", lastenheft_id=z["id"], version=z["version"],
                            alt=z["titel"], titel=titel)


def datei(con, daten_dir, pid, lid, team=False):
    """(pfad, typ, dateiname) einer Version. Das Team bekommt keine geloeschten; sein Abruf vermerkt "gesehen"."""
    z = _version(con, pid, lid)
    if team and z["geloescht"] is not None:
        raise ProjektFehler("Diese Version des Lastenhefts gibt es nicht.")
    pfad = os.path.join(daten_dir, "bilder", z["datei"])
    if not os.path.exists(pfad):
        raise ProjektFehler("Die Datei fehlt auf dem Server.")
    if team and z["team_gesehen"] is None:
        with db.transaktion(con):
            con.execute("UPDATE lastenheft SET team_gesehen = ? WHERE id = ? AND team_gesehen IS NULL", (db.jetzt(), z["id"]))
    return pfad, z["typ"], dateiname(z)


def dateien(con, pid):
    """Dateinamen im Ordner bilder/ (fuer das endgueltige Loeschen eines archivierten Projekts)."""
    return [z[0] for z in con.execute("SELECT datei FROM lastenheft WHERE projekt_id = ?", (pid,))]
