"""Dokumente fuer die Teams: Datenblaetter, Anleitungen, Vorlagen ... (Stufe M). Die Lehrkraft laedt hoch, das Team
sieht sie im Reiter "Projekt" unter dem Lastenheft und laedt sie herunter.

Eine Datei liegt einmal im Ordner bilder/ des Datenordners (Name: 24 Hexzeichen + ".dok", der Typ steht in der
Datenbank) und kann mehreren Projekten zugeordnet sein (projekt_dokument). Entfernen nimmt das Dokument nur aus einem
Projekt (verworfen = 1); die Datei bleibt, solange ein Projekt auf sie verweist. Ausgeliefert wird immer als Download,
nur Bilder (PNG, JPEG) duerfen in der Seite erscheinen.
"""
import base64
import binascii
import os
import secrets
import unicodedata

from . import db
from .projekte import ProjektFehler, darf

MAX_DOKUMENT = 20 * 1024 * 1024
ENDUNG = ".dok"
PDF, ZIP, OLE = b"%PDF-", b"PK\x03\x04", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
# Endung -> (Typ, erwarteter Dateianfang oder None, kurzer Name fuer die Anzeige)
ARTEN = {
    "pdf": ("application/pdf", (PDF,), "PDF"),
    "png": ("image/png", (b"\x89PNG\r\n\x1a\n",), "Bild"),
    "jpg": ("image/jpeg", (b"\xff\xd8\xff",), "Bild"),
    "jpeg": ("image/jpeg", (b"\xff\xd8\xff",), "Bild"),
    "docx": ("application/vnd.openxmlformats-officedocument.wordprocessingml.document", (ZIP,), "Word"),
    "xlsx": ("application/vnd.openxmlformats-officedocument.spreadsheetml.sheet", (ZIP,), "Excel"),
    "pptx": ("application/vnd.openxmlformats-officedocument.presentationml.presentation", (ZIP,), "PowerPoint"),
    "doc": ("application/msword", (OLE,), "Word"),
    "xls": ("application/vnd.ms-excel", (OLE,), "Excel"),
    "ppt": ("application/vnd.ms-powerpoint", (OLE,), "PowerPoint"),
    "odt": ("application/vnd.oasis.opendocument.text", (ZIP,), "Text"),
    "ods": ("application/vnd.oasis.opendocument.spreadsheet", (ZIP,), "Tabelle"),
    "odp": ("application/vnd.oasis.opendocument.presentation", (ZIP,), "Präsentation"),
    "zip": ("application/zip", (ZIP,), "ZIP"),
    "txt": ("text/plain", None, "Text"),
    "csv": ("text/csv", None, "CSV"),
    "step": ("application/octet-stream", None, "CAD"),
    "stp": ("application/octet-stream", None, "CAD"),
    "stl": ("application/octet-stream", None, "CAD"),
    "dxf": ("application/octet-stream", None, "CAD"),
    "igs": ("application/octet-stream", None, "CAD"),
    "iges": ("application/octet-stream", None, "CAD"),
}
BILD = ("image/png", "image/jpeg")


def endungen():
    return sorted(ARTEN)


def _text(wert, laenge, feld, pflicht=False):
    wert = (wert or "").strip()
    if pflicht and not wert:
        raise ProjektFehler("Bitte %s angeben." % feld)
    if len(wert) > laenge:
        raise ProjektFehler("Der Text ist zu lang (höchstens %d Zeichen)." % laenge)
    return wert


def dateiname_pruefen(name):
    """Dateiname fuer den Download: ohne Pfad und Steuerzeichen, hoechstens 120 Zeichen, mit erlaubter Endung."""
    name = unicodedata.normalize("NFC", str(name or "")).replace("\\", "/").split("/")[-1]
    name = "".join(c for c in name if c.isprintable() and c not in '"<>|:*?').strip(" .")
    if "." not in name:
        raise ProjektFehler("Die Datei braucht eine Endung (z. B. .pdf).")
    stamm, endung = name.rsplit(".", 1)
    endung = endung.lower()
    if endung not in ARTEN:
        raise ProjektFehler("Dieser Dateityp geht nicht. Erlaubt: %s." % ", ".join(endungen()))
    stamm = stamm.strip() or "Dokument"
    return stamm[:120 - len(endung) - 1] + "." + endung, endung


def _lesen(inhalt_b64, endung):
    try:
        roh = base64.b64decode(inhalt_b64 or "", validate=True)
    except (binascii.Error, ValueError):
        raise ProjektFehler("Die Datei konnte nicht gelesen werden.")
    if not roh:
        raise ProjektFehler("Die Datei ist leer.")
    if len(roh) > MAX_DOKUMENT:
        raise ProjektFehler("Die Datei ist zu groß (höchstens %d MB)." % (MAX_DOKUMENT // (1024 * 1024)))
    anfaenge = ARTEN[endung][1]
    if anfaenge and not any(roh.startswith(a) for a in anfaenge):
        raise ProjektFehler("Der Inhalt passt nicht zur Endung .%s." % endung)
    return roh


def _projekte_pruefen(con, konto, pid, weitere):
    """Projekt der Seite plus die angekreuzten weiteren: alle muessen von der Lehrkraft betreut und nicht archiviert sein."""
    ids = [pid]
    for x in weitere or []:
        try:
            x = int(x)
        except (TypeError, ValueError):
            raise ProjektFehler("Ungültiges Projekt.")
        if x not in ids:
            ids.append(x)
    if len(ids) > 60:
        raise ProjektFehler("Zu viele Projekte auf einmal.")
    for x in ids:
        p = con.execute("SELECT archiviert FROM projekt WHERE id = ?", (x,)).fetchone()
        if p is None or not darf(con, konto, x):
            raise ProjektFehler("Dieses Projekt gibt es nicht oder du betreust es nicht.")
        if p["archiviert"]:
            raise ProjektFehler("Das Projekt ist archiviert.")
    return ids


def _sicht(z, projekte=None):
    d = {"id": z["id"], "titel": z["titel"], "beschreibung": z["beschreibung"], "dateiname": z["dateiname"], "typ": z["typ"],
         "art": ARTEN.get(z["dateiname"].rsplit(".", 1)[-1].lower(), (None, None, "Datei"))[2], "groesse": z["groesse"],
         "erstellt": z["erstellt"], "wer": z["wer"], "bild": z["typ"] in BILD}
    if projekte is not None:
        d["projekte"] = projekte
    return d


def liste(con, pid, konto=None):
    """Dokumente eines Projekts, neueste zuerst. Mit konto (Lehrkraft): je Dokument die Projekte, denen es noch
    zugeordnet ist (nur die, die diese Lehrkraft sehen darf)."""
    ergebnis = []
    for z in con.execute("SELECT d.* FROM dokument d JOIN projekt_dokument pd ON pd.dokument_id = d.id "
                         "WHERE pd.projekt_id = ? AND pd.verworfen = 0 ORDER BY pd.erstellt DESC, d.id DESC", (pid,)).fetchall():
        projekte = None
        if konto is not None:
            projekte = [{"id": p["id"], "titel": p["titel"]} for p in con.execute(
                "SELECT p.id, p.titel FROM projekt_dokument pd JOIN projekt p ON p.id = pd.projekt_id "
                "WHERE pd.dokument_id = ? AND pd.verworfen = 0 ORDER BY p.titel", (z["id"],)) if darf(con, konto, p["id"])]
        ergebnis.append(_sicht(z, projekte))
    return ergebnis


def auswahl(con, konto, pid):
    """Weitere Projekte zum Mitzuordnen: laufende Projekte, die die Lehrkraft betreut (die gleiche Klasse zuerst)."""
    p = con.execute("SELECT klasse FROM projekt WHERE id = ?", (pid,)).fetchone()
    klasse = (p["klasse"] if p else "").strip().lower()
    if konto["rolle"] == "admin":
        zeilen = con.execute("SELECT id, titel, klasse FROM projekt WHERE archiviert = 0 AND id != ?", (pid,)).fetchall()
    else:
        zeilen = con.execute("SELECT p.id, p.titel, p.klasse FROM projekt p JOIN projekt_lehrkraft pl ON pl.projekt_id = p.id "
                             "WHERE pl.lehrkraft_id = ? AND p.archiviert = 0 AND p.id != ?", (konto["id"], pid)).fetchall()
    zeilen = sorted(zeilen, key=lambda z: (z["klasse"].strip().lower() != klasse, z["klasse"], z["titel"]))
    return [{"id": z["id"], "titel": z["titel"], "klasse": z["klasse"]} for z in zeilen]


def hochladen(con, konto, pid, daten_dir, d):
    """Neues Dokument fuer dieses Projekt und auf Wunsch weitere (d['projekte']). Rueckgabe: id des Dokuments."""
    dateiname, endung = dateiname_pruefen(d.get("dateiname"))
    titel = _text(d.get("titel"), 200, "einen Titel") or dateiname.rsplit(".", 1)[0]
    beschreibung = _text(d.get("beschreibung"), 500, "eine Beschreibung")
    ids = _projekte_pruefen(con, konto, pid, d.get("projekte"))
    roh = _lesen(d.get("inhalt"), endung)
    ordner = os.path.join(daten_dir, "bilder")
    os.makedirs(ordner, exist_ok=True)
    name = secrets.token_hex(12)
    with open(os.path.join(ordner, name + ENDUNG), "wb") as f:
        f.write(roh)
    jetzt = db.jetzt()
    try:
        with db.transaktion(con):
            did = con.execute("INSERT INTO dokument (name, typ, dateiname, groesse, titel, beschreibung, erstellt, wer) "
                              "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                              (name, ARTEN[endung][0], dateiname, len(roh), titel, beschreibung, jetzt, konto["kuerzel"])).lastrowid
            for x in ids:
                con.execute("INSERT INTO projekt_dokument (projekt_id, dokument_id, erstellt, wer) VALUES (?, ?, ?, ?)",
                            (x, did, jetzt, konto["kuerzel"]))
                db.ereignis(con, x, "lehrkraft", konto["kuerzel"], "dokument_neu", dokument_id=did, titel=titel, dateiname=dateiname)
    except Exception:
        os.remove(os.path.join(ordner, name + ENDUNG))
        raise
    return did


def _zugeordnet(con, pid, did):
    try:
        did = int(did)
    except (TypeError, ValueError):
        raise ProjektFehler("Ungültiges Dokument.")
    z = con.execute("SELECT d.* FROM dokument d JOIN projekt_dokument pd ON pd.dokument_id = d.id "
                    "WHERE d.id = ? AND pd.projekt_id = ? AND pd.verworfen = 0", (did, pid)).fetchone()
    if z is None:
        raise ProjektFehler("Dieses Dokument gibt es nicht.")
    return z


def aendern(con, konto, pid, did, d):
    """Titel und Beschreibung aendern (gilt in allen Projekten) und die Zuordnung zu weiteren Projekten setzen.
    d['projekte']: alle Projekte, in denen es stehen soll (ohne das der Seite, das bleibt). Projekte, die die Lehrkraft
    nicht betreut, bleiben unberuehrt."""
    z = _zugeordnet(con, pid, did)
    if con.execute("SELECT archiviert FROM projekt WHERE id = ?", (pid,)).fetchone()["archiviert"]:
        raise ProjektFehler("Das Projekt ist archiviert.")
    titel = _text(d.get("titel", z["titel"]), 200, "einen Titel", pflicht=True)
    beschreibung = _text(d.get("beschreibung", z["beschreibung"]), 500, "eine Beschreibung")
    soll = set(_projekte_pruefen(con, konto, pid, d.get("projekte"))) if "projekte" in d else None
    jetzt = db.jetzt()
    with db.transaktion(con):
        if (titel, beschreibung) != (z["titel"], z["beschreibung"]):
            con.execute("UPDATE dokument SET titel = ?, beschreibung = ? WHERE id = ?", (titel, beschreibung, z["id"]))
        if soll is None:
            return
        bisher = {x[0]: x[1] for x in con.execute("SELECT projekt_id, verworfen FROM projekt_dokument WHERE dokument_id = ?", (z["id"],))}
        for x in soll:
            if x not in bisher:
                con.execute("INSERT INTO projekt_dokument (projekt_id, dokument_id, erstellt, wer) VALUES (?, ?, ?, ?)",
                            (x, z["id"], jetzt, konto["kuerzel"]))
            elif bisher[x]:
                con.execute("UPDATE projekt_dokument SET verworfen = 0, erstellt = ?, wer = ? WHERE projekt_id = ? AND dokument_id = ?",
                            (jetzt, konto["kuerzel"], x, z["id"]))
            else:
                continue
            db.ereignis(con, x, "lehrkraft", konto["kuerzel"], "dokument_neu", dokument_id=z["id"], titel=titel, dateiname=z["dateiname"])
        for x, verworfen in bisher.items():
            if x not in soll and not verworfen and darf(con, konto, x):
                if con.execute("SELECT archiviert FROM projekt WHERE id = ?", (x,)).fetchone()["archiviert"]:
                    continue
                con.execute("UPDATE projekt_dokument SET verworfen = 1 WHERE projekt_id = ? AND dokument_id = ?", (x, z["id"]))
                db.ereignis(con, x, "lehrkraft", konto["kuerzel"], "dokument_entfernt", dokument_id=z["id"], titel=titel)


def entfernen(con, konto, pid, did):
    """Nimmt das Dokument aus diesem Projekt (die anderen behalten es)."""
    z = _zugeordnet(con, pid, did)
    if con.execute("SELECT archiviert FROM projekt WHERE id = ?", (pid,)).fetchone()["archiviert"]:
        raise ProjektFehler("Das Projekt ist archiviert.")
    with db.transaktion(con):
        con.execute("UPDATE projekt_dokument SET verworfen = 1 WHERE projekt_id = ? AND dokument_id = ?", (pid, z["id"]))
        db.ereignis(con, pid, "lehrkraft", konto["kuerzel"], "dokument_entfernt", dokument_id=z["id"], titel=z["titel"])


def datei(con, daten_dir, pid, did):
    """(pfad, typ, dateiname) eines Dokuments, nur wenn es diesem Projekt zugeordnet ist."""
    z = _zugeordnet(con, pid, did)
    pfad = os.path.join(daten_dir, "bilder", z["name"] + ENDUNG)
    if not os.path.exists(pfad):
        raise ProjektFehler("Die Datei fehlt auf dem Server.")
    return pfad, z["typ"], z["dateiname"]


def verwaiste_entfernen(con, daten_dir):
    """Nach dem endgueltigen Loeschen eines Projekts: Dokumente ohne jedes Projekt samt Datei entfernen."""
    namen = [z[0] for z in con.execute(
        "SELECT name FROM dokument WHERE id NOT IN (SELECT dokument_id FROM projekt_dokument)")]
    if not namen:
        return
    with db.transaktion(con):
        con.execute("DELETE FROM dokument WHERE id NOT IN (SELECT dokument_id FROM projekt_dokument)")
    for name in namen:
        pfad = os.path.join(daten_dir, "bilder", name + ENDUNG)
        if os.path.exists(pfad):
            os.remove(pfad)
