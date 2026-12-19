"""Anhaenge an Anfragen (0.29.0): PDF, Word, Excel ... an einer Nachricht im Verlauf oder an einer neuen Anfrage des
Teams. Fotos laufen weiter ueber die Spalte bild (verkleinert, in der Seite sichtbar); alles andere ist ein Anhang.

Die Datei liegt einmal in bilder/<name>.dok (wie die Dokumente, Typen und Pruefung von dort), die Zeile in anhang.
Eine Nachricht der Lehrkraft an mehrere Teams verweist mit jeder ihrer Nachrichten auf denselben Anhang. Ausgeliefert
wird immer als Download, nur an Lehrkraefte des Projekts und an das Team (interne Notizen nicht ans Team).

Ablauf beim Senden: schreiben() legt die Datei ab (ausserhalb der Transaktion), eintragen() traegt sie in der
Transaktion des Vorgangs ein. Geht danach etwas schief, raeumt verwerfen() die Datei wieder weg.
"""
import os
import secrets

from . import db, dokumente
from .projekte import ProjektFehler

ENDUNG = ".dok"


def schreiben(daten_dir, d):
    """d = {'dateiname', 'inhalt' (Base64)}. Prueft Endung, Groesse und Inhalt, legt die Datei ab.
    Rueckgabe: Angaben fuer eintragen()."""
    if not isinstance(d, dict):
        raise ProjektFehler("Der Anhang konnte nicht gelesen werden.")
    dateiname, endung = dokumente.dateiname_pruefen(d.get("dateiname"))
    roh = dokumente._lesen(d.get("inhalt"), endung)
    ordner = os.path.join(daten_dir, "bilder")
    os.makedirs(ordner, exist_ok=True)
    name = secrets.token_hex(12)
    with open(os.path.join(ordner, name + ENDUNG), "wb") as f:
        f.write(roh)
    return {"name": name, "typ": dokumente.ARTEN[endung][0], "dateiname": dateiname, "groesse": len(roh),
            "pfad": os.path.join(ordner, name + ENDUNG)}


def verwerfen(info):
    """Datei eines Anhangs entfernen, der nicht eingetragen wurde (Fehler beim Senden)."""
    if info and os.path.exists(info["pfad"]):
        os.remove(info["pfad"])


def eintragen(con, info, wer):
    """Zeile in anhang (in der Transaktion des Aufrufers). Rueckgabe: id."""
    return con.execute("INSERT INTO anhang (name, typ, dateiname, groesse, erstellt, wer) VALUES (?, ?, ?, ?, ?, ?)",
                       (info["name"], info["typ"], info["dateiname"], info["groesse"], db.jetzt(), wer)).lastrowid


def sicht(con, anhang_id):
    if not anhang_id:
        return None
    z = con.execute("SELECT * FROM anhang WHERE id = ?", (anhang_id,)).fetchone()
    if z is None:
        return None
    return {"id": z["id"], "dateiname": z["dateiname"], "groesse": z["groesse"],
            "art": dokumente.ARTEN.get(z["dateiname"].rsplit(".", 1)[-1].lower(), (None, None, "Datei"))[2]}


def datei(con, daten_dir, pid, anhang_id, team=False):
    """(pfad, typ, dateiname), nur wenn der Anhang an einer Anfrage dieses Projekts haengt. team: ohne interne Notizen."""
    try:
        anhang_id = int(anhang_id)
    except (TypeError, ValueError):
        raise ProjektFehler("Diesen Anhang gibt es nicht.")
    gehoert = con.execute("SELECT 1 FROM anfrage WHERE projekt_id = ? AND anhang_id = ?", (pid, anhang_id)).fetchone() or \
        con.execute("SELECT 1 FROM nachricht n JOIN anfrage a ON a.id = n.anfrage_id WHERE a.projekt_id = ? AND n.anhang_id = ?" +
                    (" AND n.art != 'intern'" if team else ""), (pid, anhang_id)).fetchone()
    z = con.execute("SELECT * FROM anhang WHERE id = ?", (anhang_id,)).fetchone() if gehoert else None
    if z is None:
        raise ProjektFehler("Diesen Anhang gibt es nicht.")
    pfad = os.path.join(daten_dir, "bilder", z["name"] + ENDUNG)
    if not os.path.exists(pfad):
        raise ProjektFehler("Die Datei fehlt auf dem Server.")
    return pfad, z["typ"], z["dateiname"]


def verwaiste_entfernen(con, daten_dir):
    """Nach dem endgueltigen Loeschen eines Projekts: Anhaenge, auf die nichts mehr verweist, samt Datei entfernen."""
    frei = "id NOT IN (SELECT anhang_id FROM nachricht WHERE anhang_id IS NOT NULL) " \
           "AND id NOT IN (SELECT anhang_id FROM anfrage WHERE anhang_id IS NOT NULL)"
    namen = [z[0] for z in con.execute("SELECT name FROM anhang WHERE " + frei)]
    if not namen:
        return
    with db.transaktion(con):
        con.execute("DELETE FROM anhang WHERE " + frei)
    for name in namen:
        pfad = os.path.join(daten_dir, "bilder", name + ENDUNG)
        if os.path.exists(pfad):
            os.remove(pfad)
