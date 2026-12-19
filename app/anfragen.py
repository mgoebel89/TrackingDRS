"""Anfragen als Vorgaenge mit Gespraechsverlauf (wie ein Ticket): Rueckfrage, Material ausleihen, Abnahme/Freigabe und
eingereichte Bestelllisten.

Ein Vorgang hat einen Stand (offen = "neu" in der Oberflaeche, in Bearbeitung, erledigt), optional eine zustaendige
Lehrkraft und einen Verlauf aus Nachrichten (Team und Lehrkraft), internen Notizen (nur Lehrkraefte) und Ereignissen
(Statuswechsel, Zuweisung, Sonderfenster, Pruefentscheidungen ...). Zuweisen (an eine Lehrkraft, die das Projekt
betreut) setzt "in Bearbeitung", Zustaendigkeit wegnehmen wieder "neu"; wer als erste antwortet, uebernimmt den
Vorgang, wenn noch niemand zustaendig ist. Schreibt das Team in einen erledigten Vorgang, ist er wieder in Bearbeitung
bei derselben Lehrkraft (ohne Zustaendige: neu). Ungelesenes zaehlt je Lehrkraft und fuer das Team (Tabelle gelesen);
wer zugewiesen wird, hat den Vorgang ungelesen.

Die Schritte je Art bleiben im Feld status: Ausleihe neu/bereitgelegt/ausgegeben/zurueck/abgelehnt, Abnahme
neu/freigegeben/nachbessern; ein abschliessender Schritt setzt den Vorgang auf erledigt. Eine Rueckfrage mit "in der
Besprechung klaeren" liegt zusaetzlich als Frage auf der Tafel und wird dort erledigt. Nichts wird geloescht.
"""
import datetime
import json
import secrets

from . import anhaenge, besprechung, db, md
from .projekte import ProjektFehler

STATUS = {
    "rueckfrage": ("neu", "beantwortet", "zurueckgezogen"),
    "ausleihe": ("neu", "bereitgelegt", "ausgegeben", "zurueck", "abgelehnt", "zurueckgezogen"),
    "abnahme": ("neu", "freigegeben", "nachbessern", "zurueckgezogen"),
    "bestellung": ("neu",),
}
ABSCHLUSS = {"beantwortet", "zurueck", "abgelehnt", "freigegeben", "zurueckgezogen"}
STAENDE = ("offen", "bearbeitung", "erledigt")
NAMEN = {"rueckfrage": "Rückfrage", "ausleihe": "Ausleihe", "abnahme": "Abnahme", "bestellung": "Bestellliste"}
# Nachrichten der Lehrkraft an Teams (0.26.0): Art -> (Name, was das Team zum Bestaetigen tippt)
MITTEILUNG = {"hinweis": ("Hinweis", "Gelesen"), "frage": ("Frage an euch", None), "wichtig": ("Wichtig", "Verstanden")}
MAX_NACHRICHT = 4000


def _text(wert, feld, laenge, pflicht=True):
    wert = (wert or "").strip()
    if pflicht and not wert:
        raise ProjektFehler("Bitte %s angeben." % feld)
    if len(wert) > laenge:
        raise ProjektFehler("Der Text ist zu lang (höchstens %d Zeichen)." % laenge)
    return wert


def _datum(wert, feld):
    try:
        return datetime.date.fromisoformat(str(wert or "")[:10]).isoformat()
    except ValueError:
        raise ProjektFehler("Bitte %s angeben." % feld)


def _aufgabe(con, pid, aid):
    if aid in (None, ""):
        return None
    try:
        a = con.execute("SELECT id FROM aufgabe WHERE id = ? AND projekt_id = ?", (int(aid), pid)).fetchone()
    except (TypeError, ValueError):
        a = None
    if a is None:
        raise ProjektFehler("Diese Tätigkeit gibt es nicht.")
    return a["id"]


def _holen(con, pid, aid):
    try:
        a = con.execute("SELECT * FROM anfrage WHERE id = ? AND projekt_id = ?", (int(aid), pid)).fetchone()
    except (TypeError, ValueError):
        a = None
    if a is None:
        raise ProjektFehler("Diese Anfrage gibt es nicht.")
    return a


def _dict(a, titel_aufgabe=None):
    return {"id": a["id"], "art": a["art"], "titel": a["titel"], "text": a["text"], "aufgabe_id": a["aufgabe_id"],
            "aufgabe": titel_aufgabe, "menge": a["menge"], "von": a["von"], "bis": a["bis"], "bild": a["bild"],
            "in_besprechung": bool(a["in_besprechung"]), "status": a["status"], "stand": a["stand"],
            "zustaendig_id": a["zustaendig_id"], "bestellliste_id": a["bestellliste_id"],
            "erstellt": a["erstellt"], "geaendert": a["geaendert"], "geaendert_von": a["geaendert_von"],
            "angelegt_von": a["angelegt_von"].upper() if a["angelegt_von"] else None, "herkunft": a["herkunft"],
            "mitteilung": a["mitteilung"], "gruppe": a["gruppe"], "bestaetigt": a["bestaetigt"],
            "offen": a["stand"] != "erledigt",
            "ueberfaellig": a["art"] == "ausleihe" and a["status"] == "ausgegeben" and bool(a["bis"]) and a["bis"] < db.jetzt()[:10]}


def liste(con, pid):
    titel = {a["id"]: a["titel"] for a in con.execute("SELECT id, titel FROM aufgabe WHERE projekt_id = ?", (pid,))}
    zeilen = [_dict(a, titel.get(a["aufgabe_id"])) for a in con.execute("SELECT * FROM anfrage WHERE projekt_id = ? ORDER BY id DESC", (pid,))]
    zeilen.sort(key=lambda a: (not a["offen"], -a["id"]))
    return zeilen


# --- Verlauf schreiben (in der Transaktion des Aufrufers) ---

def notieren(con, aid, wer_art, wer, art="ereignis", text="", bild=None, anhang_id=None, **daten):
    """Einen Eintrag an den Verlauf haengen: Nachricht, interne Notiz oder Ereignis (daten: was = Art des Ereignisses)."""
    jetzt = db.jetzt()
    nid = con.execute("INSERT INTO nachricht (anfrage_id, art, text, bild, anhang_id, daten, zeit, wer_art, wer) "
                      "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                      (aid, art, text, bild, anhang_id, json.dumps(daten, ensure_ascii=False), jetzt, wer_art, wer)).lastrowid
    con.execute("UPDATE anfrage SET geaendert = ?, geaendert_von = ? WHERE id = ?", (jetzt, wer, aid))
    return nid


def _stand(con, a, neu, wer_art, wer):
    if a["stand"] != neu:
        con.execute("UPDATE anfrage SET stand = ? WHERE id = ?", (neu, a["id"]))
        notieren(con, a["id"], wer_art, wer, was="stand", stand=neu, alt=a["stand"])
        if neu == "erledigt":
            _postit_klaeren(con, a, wer_art, wer)


def _postit_klaeren(con, a, wer_art, wer):
    """Erledigter Vorgang aus einem Post-it (0.25.0): Frage, Thema oder Idee gilt damit als geklaert. Auftraege bleiben
    offen (eine beantwortete Frage zum Auftrag hakt ihn nicht ab); zurueckgezogen klaert nichts."""
    status = con.execute("SELECT status FROM anfrage WHERE id = ?", (a["id"],)).fetchone()[0]
    if status == "zurueckgezogen":
        return
    for e in con.execute("SELECT * FROM eintrag WHERE anfrage_id = ? AND art IN ('frage', 'thema', 'idee') AND erledigt IS NULL "
                         "AND verworfen = 0", (a["id"],)).fetchall():
        con.execute("UPDATE eintrag SET erledigt = ? WHERE id = ?", (db.jetzt(), e["id"]))
        db.ereignis(con, a["projekt_id"], wer_art, wer, "eintrag_erledigt", eintrag_id=e["id"], eintragsart=e["art"], text=e["text"],
                    durch_anfrage=a["id"])


def _uebernehmen(con, a, konto, wer_art="lehrkraft", von=None):
    """konto wird zustaendig. von: die Lehrkraft, die zuweist (sonst uebernimmt konto selbst)."""
    fremd = von is not None and von["id"] != konto["id"]
    con.execute("UPDATE anfrage SET zustaendig_id = ? WHERE id = ?", (konto["id"], a["id"]))
    notieren(con, a["id"], wer_art, (von if fremd else konto)["kuerzel"], was="zustaendig", kuerzel=konto["kuerzel"].upper(),
             name=konto["name"], von=von["kuerzel"].upper() if fremd else None)
    if fremd:   # fuer die Zugewiesene ungelesen
        con.execute("DELETE FROM gelesen WHERE anfrage_id = ? AND leser = ?", (a["id"], "l%d" % konto["id"]))


def betreuer(con, pid):
    """Lehrkraefte, die das Projekt betreuen (fuer die Auswahl "Zustaendig")."""
    return [{"id": z["id"], "kuerzel": z["kuerzel"].upper(), "name": z["name"]} for z in con.execute(
        "SELECT l.id, l.kuerzel, l.name FROM lehrkraft l JOIN projekt_lehrkraft pl ON pl.lehrkraft_id = l.id "
        "WHERE pl.projekt_id = ? AND l.gesperrt = 0 ORDER BY l.name", (pid,))]


# --- Team ---

def anlegen(con, pid, d, bild=None):
    """Neuer Vorgang des Teams. bild: Dateiname eines schon gespeicherten Fotos. d['anhang']: schon abgelegte Datei
    (anhaenge.schreiben)."""
    art = d.get("art")
    if art not in STATUS or art == "bestellung":
        raise ProjektFehler("Unbekannte Art der Anfrage.")
    titel = _text(d.get("titel"), {"rueckfrage": "die Frage", "ausleihe": "was ihr ausleihen wollt",
                                   "abnahme": "was geprüft werden soll"}[art], 200)
    text = _text(d.get("text"), "Details", 2000, pflicht=False)
    aufgabe_id = _aufgabe(con, pid, d.get("aufgabe_id"))
    menge, von, bis = "", None, None
    if art == "ausleihe":
        menge = _text(d.get("menge"), "wie viele", 40, pflicht=False) or "1"
        von, bis = _datum(d.get("von"), "ab wann"), _datum(d.get("bis"), "bis wann")
        if bis < von:
            raise ProjektFehler("Die Rückgabe liegt vor der Ausgabe.")
    in_besprechung = art == "rueckfrage" and bool(d.get("in_besprechung"))
    jetzt = db.jetzt()
    with db.transaktion(con):
        anhang_id = anhaenge.eintragen(con, d["anhang"], "Team") if d.get("anhang") else None
        aid = con.execute("INSERT INTO anfrage (projekt_id, art, titel, text, aufgabe_id, menge, von, bis, bild, in_besprechung, "
                          "status, erstellt, geaendert, geaendert_von, anhang_id) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'neu', ?, ?, 'Team', ?)",
                          (pid, art, titel, text, aufgabe_id, menge, von, bis, bild, 1 if in_besprechung else 0, jetzt, jetzt,
                           anhang_id)).lastrowid
        db.ereignis(con, pid, "team", "Team", "anfrage_neu", anfrage_id=aid, anfrageart=art, titel=titel, aufgabe_id=aufgabe_id)
    if in_besprechung:   # als Frage auf die Tafel der naechsten Besprechung
        eid = besprechung.aendern(con, pid, "team", "Team", {"aktion": "eintrag_neu", "art": "frage", "text": titel})["eintrag_id"]
        con.execute("UPDATE eintrag SET anfrage_id = ? WHERE id = ?", (aid, eid))
        with db.transaktion(con):
            notieren(con, aid, "team", "Team", was="tafel")
    return aid


def aus_postit(con, pid, d, konto=None):
    """Rueckfrage aus einem Post-it (0.25.0), vom Team oder (konto) von einer Lehrkraft. d: key ("e<id>" fuer Eintraege)
    oder aufgabe_id (Problem-Post-it), titel (vorbelegt mit dem Post-it), text. Die Lehrkraft fragt das Team: sie ist
    zustaendig, ihr Text ist die erste Nachricht, der Vorgang steht in Bearbeitung und ist fuer das Team ungelesen."""
    lehrkraft = konto is not None
    wer_art, wer = ("lehrkraft", konto["kuerzel"]) if lehrkraft else ("team", "Team")
    schluessel = str(d.get("key") or "")
    e = None
    if schluessel.startswith("e") and schluessel[1:].isdigit():
        e = besprechung._eintrag_holen(con, pid, schluessel[1:])
        if e["verworfen"]:
            raise ProjektFehler("Dieses Post-it ist verworfen.")
        if e["anfrage_id"]:
            alt = con.execute("SELECT stand FROM anfrage WHERE id = ?", (e["anfrage_id"],)).fetchone()
            if alt is not None and alt["stand"] != "erledigt":
                raise ProjektFehler("Zu diesem Post-it läuft schon eine Anfrage.")
        herkunft, aufgabe_id, vorlage = "e%d" % e["id"], None, e["text"]
    else:
        aufgabe_id = _aufgabe(con, pid, d.get("aufgabe_id"))
        if aufgabe_id is None:
            raise ProjektFehler("Zu diesem Post-it lässt sich keine Anfrage starten.")
        herkunft, vorlage = "a%d" % aufgabe_id, ""
    titel = _text(d.get("titel") or md.klartext(vorlage)[:200], "die Frage", 200)
    text = _text(d.get("text"), "deine Frage an das Team" if lehrkraft else "Details", MAX_NACHRICHT if lehrkraft else 2000,
                 pflicht=lehrkraft)
    jetzt = db.jetzt()
    with db.transaktion(con):
        aid = con.execute("INSERT INTO anfrage (projekt_id, art, titel, text, aufgabe_id, status, stand, zustaendig_id, erstellt, geaendert, "
                          "geaendert_von, angelegt_von, herkunft) VALUES (?, 'rueckfrage', ?, ?, ?, 'neu', ?, ?, ?, ?, ?, ?, ?)",
                          (pid, titel, "" if lehrkraft else text, aufgabe_id, "bearbeitung" if lehrkraft else "offen",
                           konto["id"] if lehrkraft else None, jetzt, jetzt, wer, wer if lehrkraft else None, herkunft)).lastrowid
        notieren(con, aid, wer_art, wer, was="postit", eintragsart=e["art"] if e else "problem")
        if lehrkraft:
            nid = notieren(con, aid, wer_art, wer, art="nachricht", text=text)
            _gelesen(con, aid, "l%d" % konto["id"], nid)
        if e is not None:
            con.execute("UPDATE eintrag SET anfrage_id = ? WHERE id = ?", (aid, e["id"]))
        db.ereignis(con, pid, wer_art, wer, "anfrage_neu", anfrage_id=aid, anfrageart="rueckfrage", titel=titel, aufgabe_id=aufgabe_id,
                    herkunft=herkunft)
    return aid


def postit_anfragen(con, pid):
    """Vorgaenge zu Post-its: {"e<id>" | "a<aufgabe_id>": {id, stand, status, angelegt_von}} (bei mehreren der juengste)."""
    aus = {}
    for a in con.execute("SELECT * FROM anfrage WHERE projekt_id = ? AND art = 'rueckfrage' ORDER BY id", (pid,)):
        d = {"id": a["id"], "stand": a["stand"], "status": a["status"], "erstellt": a["erstellt"],
             "angelegt_von": a["angelegt_von"].upper() if a["angelegt_von"] else None}
        if a["herkunft"]:
            aus[a["herkunft"]] = d
    for e in con.execute("SELECT e.id, e.anfrage_id FROM eintrag e WHERE e.projekt_id = ? AND e.anfrage_id IS NOT NULL", (pid,)):
        a = con.execute("SELECT * FROM anfrage WHERE id = ?", (e["anfrage_id"],)).fetchone()   # auch "in der Besprechung klaeren"
        if a is not None:
            aus["e%d" % e["id"]] = {"id": a["id"], "stand": a["stand"], "status": a["status"], "erstellt": a["erstellt"],
                                    "angelegt_von": a["angelegt_von"].upper() if a["angelegt_von"] else None}
    return aus


def team_aendern(con, pid, d):
    a = _holen(con, pid, d.get("anfrage_id"))
    aktion = d.get("aktion")
    with db.transaktion(con):
        if aktion == "zurueckziehen":
            if a["stand"] != "offen" or a["art"] == "bestellung":
                raise ProjektFehler("Die Anfrage ist schon in Bearbeitung.")
            con.execute("UPDATE anfrage SET status = 'zurueckgezogen' WHERE id = ?", (a["id"],))
            notieren(con, a["id"], "team", "Team", was="status", status="zurueckgezogen")
            _stand(con, a, "erledigt", "team", "Team")
        elif aktion == "wieder_oeffnen":   # J7: erledigte Anfrage mit Grund wieder oeffnen, zurueck an dieselbe Lehrkraft
            if a["stand"] != "erledigt":
                raise ProjektFehler("Die Anfrage ist nicht erledigt.")
            grund = _text(d.get("text"), "kurz, was noch offen ist", MAX_NACHRICHT)
            zust = a["zustaendig_id"]
            if zust is not None and not con.execute("SELECT 1 FROM projekt_lehrkraft WHERE projekt_id = ? AND lehrkraft_id = ?",
                                                    (pid, zust)).fetchone():
                con.execute("UPDATE anfrage SET zustaendig_id = NULL WHERE id = ?", (a["id"],))   # betreut nicht mehr: wieder neu
                notieren(con, a["id"], "team", "Team", was="zustaendig", kuerzel=None)
                zust = None
            if a["status"] == "zurueckgezogen":
                con.execute("UPDATE anfrage SET status = 'neu' WHERE id = ?", (a["id"],))
            notieren(con, a["id"], "team", "Team", was="wieder_geoeffnet")
            nid = notieren(con, a["id"], "team", "Team", art="nachricht", text=grund)
            con.execute("UPDATE anfrage SET stand = ? WHERE id = ?", ("bearbeitung" if zust else "offen", a["id"]))
            _gelesen(con, a["id"], "team", nid)
            db.ereignis(con, pid, "team", "Team", "anfrage_wieder", anfrage_id=a["id"], anfrageart=a["art"], titel=a["titel"], text=grund[:200])
            return
        elif aktion == "bestaetigen":   # Hinweis "Gelesen", Wichtig "Verstanden" (0.26.0); eine Frage beantwortet ihr
            if a["mitteilung"] not in ("hinweis", "wichtig"):
                raise ProjektFehler("Eine Frage beantwortet ihr mit einer Nachricht.")
            if a["bestaetigt"]:
                return
            jetzt = db.jetzt()
            con.execute("UPDATE anfrage SET bestaetigt = ?, status = 'beantwortet' WHERE id = ?", (jetzt, a["id"]))
            nid = notieren(con, a["id"], "team", "Team", was="bestaetigt", mitteilung=a["mitteilung"])
            _gelesen(con, a["id"], "team", nid)
            _stand(con, a, "erledigt", "team", "Team")
            db.ereignis(con, pid, "team", "Team", "mitteilung_bestaetigt", anfrage_id=a["id"], mitteilung=a["mitteilung"], titel=a["titel"])
            return
        elif aktion == "erneut":   # nach "nachbessern": Abnahme erneut anfragen
            if a["art"] != "abnahme" or a["status"] != "nachbessern":
                raise ProjektFehler("Nur eine Abnahme mit „nachbessern“ lässt sich erneut anfragen.")
            con.execute("UPDATE anfrage SET status = 'neu' WHERE id = ?", (a["id"],))
            notieren(con, a["id"], "team", "Team", was="status", status="neu")
            _stand(con, a, "offen", "team", "Team")
        else:
            raise ProjektFehler("Unbekannte Aktion.")
        db.ereignis(con, pid, "team", "Team", "anfrage_status", anfrage_id=a["id"], anfrageart=a["art"], titel=a["titel"],
                    status="zurueckgezogen" if aktion == "zurueckziehen" else "neu", aufgabe_id=a["aufgabe_id"])


def nachricht(con, pid, aid, wer_art, d, konto=None):
    """Nachricht in den Verlauf. konto: die schreibende Lehrkraft (sonst schreibt das Team). Interne Notizen nur von
    Lehrkraeften. bild: Dateiname eines schon gespeicherten Fotos, anhang: schon abgelegte Datei (anhaenge.schreiben)."""
    a = _holen(con, pid, aid)
    lehrkraft = wer_art == "lehrkraft"
    intern = lehrkraft and bool(d.get("intern"))
    text = _text(d.get("text"), "einen Text", MAX_NACHRICHT, pflicht=not d.get("bild") and not d.get("anhang"))
    wer = konto["kuerzel"] if lehrkraft else "Team"
    with db.transaktion(con):
        anhang_id = anhaenge.eintragen(con, d["anhang"], wer) if d.get("anhang") else None
        nid = notieren(con, a["id"], wer_art, wer, art="intern" if intern else "nachricht", text=text, bild=d.get("bild"),
                       anhang_id=anhang_id)
        if not intern:
            if lehrkraft:
                if a["zustaendig_id"] is None:
                    _uebernehmen(con, a, konto)
                if a["stand"] == "offen":
                    _stand(con, a, "bearbeitung", wer_art, wer)
            elif a["stand"] == "erledigt":   # zurueck zu derselben Lehrkraft
                _stand(con, a, "bearbeitung" if a["zustaendig_id"] else "offen", wer_art, wer)
            if not lehrkraft and a["mitteilung"] == "frage" and not a["bestaetigt"]:   # Frage an euch: die Antwort bestaetigt
                con.execute("UPDATE anfrage SET bestaetigt = ? WHERE id = ?", (db.jetzt(), a["id"]))
            db.ereignis(con, pid, wer_art, wer, "anfrage_nachricht", anfrage_id=a["id"], anfrageart=a["art"], titel=a["titel"],
                        text=text[:200])
        if lehrkraft:   # eigene Nachricht gilt als gelesen
            _gelesen(con, a["id"], "l%d" % konto["id"], nid)
        else:
            _gelesen(con, a["id"], "team", nid)
    return nid


# --- Lehrkraft ---

def bearbeiten(con, pid, konto, d):
    """Lehrkraft: Status setzen (aktion stand: offen/bearbeitung/erledigt; aktion status: Schritt der Ausleihe/Abnahme;
    aktion uebernehmen/abgeben). Zu 'nachbessern' und 'abgelehnt' gehoert eine Nachricht."""
    a = _holen(con, pid, d.get("anfrage_id"))
    aktion = d.get("aktion") or "status"
    wer = konto["kuerzel"]
    with db.transaktion(con):
        if aktion == "uebernehmen":
            _uebernehmen(con, a, konto)
            if a["stand"] == "offen":
                _stand(con, a, "bearbeitung", "lehrkraft", wer)
        elif aktion == "abgeben" or (aktion == "zuweisen" and d.get("lehrkraft_id") in (None, "")):
            if a["zustaendig_id"] is not None:
                con.execute("UPDATE anfrage SET zustaendig_id = NULL WHERE id = ?", (a["id"],))
                notieren(con, a["id"], "lehrkraft", wer, was="zustaendig", kuerzel=None)
            if a["stand"] == "bearbeitung":
                _stand(con, a, "offen", "lehrkraft", wer)
        elif aktion == "zuweisen":   # an eine Lehrkraft, die das Projekt betreut (auch an sich selbst)
            try:
                ziel = int(d.get("lehrkraft_id"))
            except (TypeError, ValueError):
                ziel = None
            if not any(b["id"] == ziel for b in betreuer(con, pid)):
                raise ProjektFehler("Zuweisen geht nur an Lehrkräfte, die das Projekt betreuen.")
            if a["zustaendig_id"] != ziel:
                _uebernehmen(con, a, con.execute("SELECT * FROM lehrkraft WHERE id = ?", (ziel,)).fetchone(), von=konto)
            if a["stand"] == "offen":
                _stand(con, a, "bearbeitung", "lehrkraft", wer)
        elif aktion == "stand":
            stand = d.get("stand")
            if stand not in STAENDE:
                raise ProjektFehler("Unbekannter Status.")
            if a["zustaendig_id"] is None and stand != "offen":
                _uebernehmen(con, a, konto)
            _stand(con, a, stand, "lehrkraft", wer)
        elif aktion == "status":
            status = d.get("status")
            if status not in STATUS[a["art"]] or status in ("neu", "zurueckgezogen"):
                raise ProjektFehler("Diesen Schritt gibt es für diese Anfrage nicht.")
            text = _text(d.get("text"), "einen Hinweis für das Team", MAX_NACHRICHT, pflicht=status in ("nachbessern", "abgelehnt"))
            con.execute("UPDATE anfrage SET status = ? WHERE id = ?", (status, a["id"]))
            notieren(con, a["id"], "lehrkraft", wer, was="status", status=status)
            if text:
                notieren(con, a["id"], "lehrkraft", wer, art="nachricht", text=text)
            if a["zustaendig_id"] is None:
                _uebernehmen(con, a, konto)
            _stand(con, a, "erledigt" if status in ABSCHLUSS else "bearbeitung", "lehrkraft", wer)
            db.ereignis(con, pid, "lehrkraft", wer, "anfrage_status", anfrage_id=a["id"], anfrageart=a["art"], titel=a["titel"],
                        status=status, antwort=text, aufgabe_id=a["aufgabe_id"])
        else:
            raise ProjektFehler("Unbekannte Aktion.")


# --- Nachrichten der Lehrkraft an Teams (0.26.0) ---

def empfaenger(con, konto):
    """Projekte, an die die Lehrkraft schreiben kann (betreut, nicht archiviert), nach Klasse und Titel."""
    return sorted(({"id": p["id"], "titel": p["titel"], "klasse": p["klasse"]} for p in _meine_projekte(con, konto).values()),
                  key=lambda p: (p["klasse"], p["titel"].lower()))


def mitteilung_senden(con, konto, d):
    """Hinweis, Frage oder Wichtiges an ein oder mehrere Teams: je Team ein eigener Vorgang (das Gespraech bleibt beim
    Team), alle mit derselben Gruppe. Die Lehrkraft ist zustaendig, der Vorgang steht in Bearbeitung."""
    art = d.get("art")
    if art not in MITTEILUNG:
        raise ProjektFehler("Bitte wählen: Hinweis, Frage oder Wichtig.")
    titel = _text(d.get("titel"), "einen Betreff", 200)
    text = _text(d.get("text"), "den Text der Nachricht", MAX_NACHRICHT)
    bild = d.get("bild")   # Foto (schon gespeichert) und Anhang (schon abgelegt): einmal fuer alle Teams
    erlaubt = _meine_projekte(con, konto)
    try:
        ziele = sorted({int(x) for x in d.get("projekt_ids") or []})
    except (TypeError, ValueError):
        ziele = []
    if not ziele:
        raise ProjektFehler("Bitte mindestens ein Team wählen.")
    if any(pid not in erlaubt for pid in ziele):
        raise ProjektFehler("Schreiben geht nur an Teams, die du betreust.")
    gruppe, jetzt, wer, ids = secrets.token_hex(8), db.jetzt(), konto["kuerzel"], []
    with db.transaktion(con):
        anhang_id = anhaenge.eintragen(con, d["anhang"], wer) if d.get("anhang") else None
        for pid in ziele:
            aid = con.execute("INSERT INTO anfrage (projekt_id, art, titel, text, status, stand, zustaendig_id, erstellt, geaendert, "
                              "geaendert_von, angelegt_von, mitteilung, gruppe) VALUES (?, 'rueckfrage', ?, '', 'neu', 'bearbeitung', ?, ?, ?, ?, ?, ?, ?)",
                              (pid, titel, konto["id"], jetzt, jetzt, wer, wer, art, gruppe)).lastrowid
            notieren(con, aid, "lehrkraft", wer, was="mitteilung", mitteilung=art, teams=len(ziele))
            nid = notieren(con, aid, "lehrkraft", wer, art="nachricht", text=text, bild=bild, anhang_id=anhang_id)
            _gelesen(con, aid, "l%d" % konto["id"], nid)
            db.ereignis(con, pid, "lehrkraft", wer, "mitteilung_neu", anfrage_id=aid, mitteilung=art, titel=titel, text=text[:200])
            ids.append(aid)
    return {"gruppe": gruppe, "anfrage_ids": ids}


def _zustand(con, a):
    """Stand einer Nachricht bei einem Team: beantwortet (das Team hat geschrieben), gelesen (bestaetigt), geoeffnet,
    offen."""
    if con.execute("SELECT 1 FROM nachricht WHERE anfrage_id = ? AND wer_art = 'team' AND art = 'nachricht' LIMIT 1", (a["id"],)).fetchone():
        return "beantwortet"
    if a["bestaetigt"]:
        return "gelesen"
    if con.execute("SELECT 1 FROM gelesen WHERE anfrage_id = ? AND leser = 'team'", (a["id"],)).fetchone():
        return "geoeffnet"
    return "offen"


def gruppe_stand(con, gruppe, konto):
    """Alle Vorgaenge einer Sendung mit Team und Stand (nur Projekte, die die Lehrkraft betreut)."""
    meine = _meine_projekte(con, konto)
    aus = []
    for a in con.execute("SELECT * FROM anfrage WHERE gruppe = ? ORDER BY id", (gruppe,)).fetchall():
        p = meine.get(a["projekt_id"])
        if p is not None:
            aus.append({"anfrage_id": a["id"], "projekt_id": p["id"], "projekt": p["titel"], "klasse": p["klasse"],
                        "zustand": _zustand(con, a), "bestaetigt": a["bestaetigt"]})
    return aus


def mitteilungen_team(con, pid):
    """Was oben auf der Startseite des Teams steht: Nachrichten der Lehrkraft, die das Team noch nicht bestaetigt oder
    beantwortet hat (und die die Lehrkraft nicht schon erledigt hat)."""
    namen = {z["kuerzel"]: z["name"] for z in con.execute("SELECT kuerzel, name FROM lehrkraft")}
    aus = []
    for a in con.execute("SELECT * FROM anfrage WHERE projekt_id = ? AND mitteilung IS NOT NULL AND bestaetigt IS NULL "
                         "AND stand != 'erledigt' ORDER BY id DESC", (pid,)).fetchall():
        n = con.execute("SELECT text, bild, anhang_id FROM nachricht WHERE anfrage_id = ? AND art = 'nachricht' AND wer_art = 'lehrkraft' "
                        "ORDER BY id LIMIT 1", (a["id"],)).fetchone()
        aus.append({"id": a["id"], "art": a["mitteilung"], "titel": a["titel"], "text": n["text"] if n else "", "zeit": a["erstellt"],
                    "von": (a["angelegt_von"] or "").upper(), "name": namen.get(a["angelegt_von"]),
                    "bild": n["bild"] if n else None, "anhang": anhaenge.sicht(con, n["anhang_id"]) if n else None})
    aus.sort(key=lambda m: m["art"] != "wichtig")   # Wichtiges zuerst, sonst das Neueste oben (stabil)
    return aus


def in_besprechung_geklaert(con, anfrage_id, wer):
    """Hook aus der Besprechung: die zugehoerige Frage wurde an der Tafel geklaert (in deren Transaktion)."""
    a = con.execute("SELECT * FROM anfrage WHERE id = ?", (anfrage_id,)).fetchone()
    if a is None or a["stand"] == "erledigt":
        return
    con.execute("UPDATE anfrage SET status = 'beantwortet' WHERE id = ?", (a["id"],))
    notieren(con, a["id"], "lehrkraft", wer, was="geklaert", datum=db.jetzt()[:10])
    _stand(con, a, "erledigt", "lehrkraft", wer)
    db.ereignis(con, a["projekt_id"], "lehrkraft", wer, "anfrage_status", anfrage_id=a["id"], anfrageart=a["art"],
                titel=a["titel"], status="beantwortet", antwort="In der Besprechung geklärt.", aufgabe_id=a["aufgabe_id"])


# --- Bestelllisten als Vorgang (Aufrufe aus bestellung.py, in dessen Transaktion) ---

def bestellung_notieren(con, liste_id, wer_art, wer, **daten):
    """Seit Stufe J1 legt Einreichen keine Anfrage mehr an. Listen aus der Zeit davor haben noch einen Vorgang: dessen
    Verlauf wird weitergeschrieben (er steht bei der Liste), der Stand aendert sich nicht mehr."""
    a = con.execute("SELECT * FROM anfrage WHERE bestellliste_id = ?", (liste_id,)).fetchone()
    if a is not None:
        notieren(con, a["id"], wer_art, wer, **daten)


def vorgang_notieren(con, aid, pid, wer_art, wer, **daten):
    """Ereignis an einen Vorgang des Projekts haengen (z. B. Sonderfenster aus einer Rueckfrage)."""
    a = con.execute("SELECT * FROM anfrage WHERE id = ? AND projekt_id = ?", (aid, pid)).fetchone()
    if a is not None:
        notieren(con, a["id"], wer_art, wer, **daten)


# --- Gelesen und Listen ---

def _gelesen(con, aid, leser, bis):
    con.execute("INSERT INTO gelesen (anfrage_id, leser, bis) VALUES (?, ?, ?) ON CONFLICT (anfrage_id, leser) "
                "DO UPDATE SET bis = MAX(bis, excluded.bis)", (aid, leser, bis))


def _ungelesen(con, a, leser, kuerzel=None):
    """Ungelesen fuer die Lehrkraft (leser 'l<id>'): Neues vom Team oder von anderen Lehrkraeften, oder ein offener
    Vorgang, den sie noch nie geoeffnet hat. Fuer das Team: Neues von Lehrkraeften (ohne interne Notizen)."""
    g = con.execute("SELECT bis FROM gelesen WHERE anfrage_id = ? AND leser = ?", (a["id"], leser)).fetchone()
    bis = g["bis"] if g else 0
    if leser == "team":
        sql = "SELECT 1 FROM nachricht WHERE anfrage_id = ? AND id > ? AND wer_art != 'team' AND art != 'intern' LIMIT 1"
        return bool(con.execute(sql, (a["id"], bis)).fetchone())
    if g is None and (a["stand"] == "offen" or "l%s" % a["zustaendig_id"] == leser):   # neu oder mir zugewiesen
        return True
    sql = ("SELECT 1 FROM nachricht WHERE anfrage_id = ? AND id > ? AND (wer_art = 'team' OR (wer_art = 'lehrkraft' AND wer != ? "
           "AND art != 'ereignis')) LIMIT 1")
    return bool(con.execute(sql, (a["id"], bis, kuerzel)).fetchone())


def _letzte(con, aid, mit_intern):
    z = con.execute("SELECT * FROM nachricht WHERE anfrage_id = ? AND art != 'ereignis'%s ORDER BY id DESC LIMIT 1"
                    % ("" if mit_intern else " AND art != 'intern'"), (aid,)).fetchone()
    if z is None:
        return None
    text = z["text"][:140] or ("Anhang" if z["anhang_id"] else "Foto" if z["bild"] else "")
    return {"text": text, "wer_art": z["wer_art"], "wer": z["wer"], "zeit": z["zeit"], "intern": z["art"] == "intern"}


def _meine_projekte(con, konto):
    return {p["id"]: p for p in con.execute("SELECT p.* FROM projekt p JOIN projekt_lehrkraft pl ON pl.projekt_id = p.id "
                                            "WHERE pl.lehrkraft_id = ? AND p.archiviert = 0", (konto["id"],))}


def vorgaenge_lehrkraft(con, konto, filter_="aktiv", projekt_id=None, art=None, staende=None, meine=False):
    """Eingang der Lehrkraft. staende: Liste aus offen, bearbeitung, erledigt (die Knoepfe im Eingang), dazu meine
    (nur mir zugewiesen). Ohne staende gilt filter_: aktiv (offen + in Bearbeitung), offen, bearbeitung, meine,
    erledigt, alle."""
    projekte = _meine_projekte(con, konto)
    if projekt_id is not None:
        projekte = {k: v for k, v in projekte.items() if k == projekt_id}
    if not projekte:
        return []
    kuerzel = {z["id"]: z["kuerzel"].upper() for z in con.execute("SELECT id, kuerzel FROM lehrkraft")}
    sql = "SELECT * FROM anfrage WHERE art != 'bestellung' AND projekt_id IN (%s)" % ",".join("?" * len(projekte))
    werte = list(projekte)
    if art in STATUS:
        sql += " AND art = ?"
        werte.append(art)
    if staende is not None:
        staende = [x for x in staende if x in STAENDE]
        sql += (" AND stand IN (%s)" % ",".join("?" * len(staende))) if staende else " AND 0"
        werte.extend(staende)
        if meine:
            sql += " AND zustaendig_id = ?"
            werte.append(konto["id"])
        if "erledigt" in staende:
            sql += " ORDER BY geaendert DESC LIMIT 200"
    elif filter_ in STAENDE:
        sql += " AND stand = ?"
        werte.append(filter_)
    elif filter_ == "meine":
        sql += " AND zustaendig_id = ? AND stand != 'erledigt'"
        werte.append(konto["id"])
    elif filter_ != "alle":
        sql += " AND stand != 'erledigt'"
    if staende is None and filter_ in ("erledigt", "alle"):
        sql += " ORDER BY geaendert DESC LIMIT 200"
    betreut = {(z["projekt_id"], z["lehrkraft_id"]) for z in con.execute("SELECT projekt_id, lehrkraft_id FROM projekt_lehrkraft")}
    liste_ = []
    for a in con.execute(sql, werte).fetchall():
        d = _dict(a)
        p = projekte[a["projekt_id"]]
        d.update({"projekt_id": p["id"], "projekt": p["titel"], "klasse": p["klasse"], "zustaendig": kuerzel.get(a["zustaendig_id"]),
                  "zustaendig_ehemalig": a["zustaendig_id"] is not None and (p["id"], a["zustaendig_id"]) not in betreut,
                  "ungelesen": _ungelesen(con, a, "l%d" % konto["id"], konto["kuerzel"]), "letzte": _letzte(con, a["id"], True)})
        liste_.append(d)
    return sorted(liste_, key=lambda d: (not d["ungelesen"], -_zeitwert(d["geaendert"])))   # Ungelesenes oben, dann das Neueste


def eingang(con, konto, projekt_id=None, art=None, staende=None, meine=False):
    """Alles fuer den Eingang: Liste, Zahlen je Stand (fuer die Knoepfe), Betreuer je Projekt (fuer "Zustaendig")."""
    liste_ = vorgaenge_lehrkraft(con, konto, projekt_id=projekt_id, art=art, staende=staende, meine=meine)
    aktiv = vorgaenge_lehrkraft(con, konto, projekt_id=projekt_id, art=art, staende=["offen", "bearbeitung"], meine=meine)
    projekte = list(_meine_projekte(con, konto)) if projekt_id is None else [projekt_id]
    return {"vorgaenge": liste_, "zahlen": {st: sum(1 for d in aktiv if d["stand"] == st) for st in ("offen", "bearbeitung")},
            "betreuer": {str(pid): betreuer(con, pid) for pid in projekte}}


def _zeitwert(zeit):
    return datetime.datetime.fromisoformat(zeit).timestamp()


def vorgaenge_team(con, pid):
    liste_ = []
    namen = {z["id"]: z["name"] for z in con.execute("SELECT id, name FROM lehrkraft")}
    for a in con.execute("SELECT * FROM anfrage WHERE projekt_id = ? AND art != 'bestellung' ORDER BY geaendert DESC", (pid,)).fetchall():
        d = _dict(a)
        d.update({"ungelesen": _ungelesen(con, a, "team"), "letzte": _letzte(con, a["id"], False),
                  "zustaendig_name": namen.get(a["zustaendig_id"])})
        liste_.append(d)
    return sorted(liste_, key=lambda d: (not d["offen"], not d["ungelesen"], -_zeitwert(d["geaendert"])))


def vorgang(con, pid, aid, konto=None):
    """Ein Vorgang mit Verlauf. Mit konto (Lehrkraft) samt internen Notizen; das Oeffnen markiert alles als gelesen."""
    a = _holen(con, pid, aid)
    titel = con.execute("SELECT titel FROM aufgabe WHERE id = ?", (a["aufgabe_id"],)).fetchone() if a["aufgabe_id"] else None
    d = _dict(a, titel[0] if titel else None)
    p = con.execute("SELECT titel, klasse FROM projekt WHERE id = ?", (pid,)).fetchone()
    d.update({"projekt_id": pid, "projekt": p["titel"], "klasse": p["klasse"]})
    if a["zustaendig_id"]:
        z = con.execute("SELECT kuerzel, name FROM lehrkraft WHERE id = ?", (a["zustaendig_id"],)).fetchone()
        d["zustaendig"] = {"id": a["zustaendig_id"], "kuerzel": z["kuerzel"].upper(), "name": z["name"],
                           "ehemalig": not con.execute("SELECT 1 FROM projekt_lehrkraft WHERE projekt_id = ? AND lehrkraft_id = ?",
                                                       (pid, a["zustaendig_id"])).fetchone()}
    if konto:
        d["betreuer"] = betreuer(con, pid)
        if a["gruppe"]:
            d["gesendet_an"] = gruppe_stand(con, a["gruppe"], konto)
    sql = "SELECT * FROM nachricht WHERE anfrage_id = ?" + ("" if konto else " AND art != 'intern'") + " ORDER BY id"
    d["anhang"] = anhaenge.sicht(con, a["anhang_id"])
    d["verlauf"] = [{"id": n["id"], "art": n["art"], "text": n["text"], "bild": n["bild"], "anhang": anhaenge.sicht(con, n["anhang_id"]),
                     "daten": json.loads(n["daten"]),
                     "zeit": n["zeit"], "wer_art": n["wer_art"], "wer": n["wer"]} for n in con.execute(sql, (a["id"],))]
    if a["bestellliste_id"]:
        d["positionen"] = con.execute("SELECT COUNT(*) FROM position WHERE liste_id = ? AND gestrichen = 0",
                                      (a["bestellliste_id"],)).fetchone()[0]
    letzte = d["verlauf"][-1]["id"] if d["verlauf"] else 0
    with db.transaktion(con):
        _gelesen(con, a["id"], "l%d" % konto["id"] if konto else "team", letzte)
    return d


def _neu(con, liste_, mit_intern):
    """Die ungelesenen Vorgaenge zum Melden (Einblendung, Benachrichtigung). nid = letzter Eintrag im Verlauf: aendert
    er sich, ist etwas Neues dazugekommen."""
    sql = "SELECT MAX(id) FROM nachricht WHERE anfrage_id = ?" + ("" if mit_intern else " AND art != 'intern'")
    return [{"id": d["id"], "titel": d["titel"], "projekt": d.get("projekt"), "projekt_id": d.get("projekt_id"),
             "nid": con.execute(sql, (d["id"],)).fetchone()[0] or 0, "text": d["letzte"]["text"] if d["letzte"] else d["text"]}
            for d in liste_ if d["ungelesen"]]


def zaehler(con, konto):
    """Fuer das Menue: ungelesene Vorgaenge und offene (noch niemand dran), dazu die ungelesenen zum Melden."""
    liste_ = vorgaenge_lehrkraft(con, konto)
    return {"ungelesen": sum(1 for d in liste_ if d["ungelesen"]), "offen": sum(1 for d in liste_ if d["stand"] == "offen"),
            "neu": _neu(con, liste_, True)}


def team_zaehler(con, pid):
    """Fuer die Reiter des Teams: Vorgaenge mit neuer Antwort einer Lehrkraft."""
    from . import bestellung   # hier, um einen Import-Kreis zu vermeiden
    liste_ = vorgaenge_team(con, pid)
    return {"ungelesen": sum(1 for d in liste_ if d["ungelesen"]), "neu": _neu(con, liste_, False),
            "bestellung": bestellung.team_neu(con, pid), "mitteilungen": mitteilungen_team(con, pid)}


def _schultage_seit(zeit, heute):
    tag, n = datetime.date.fromisoformat(zeit[:10]), 0
    while tag < heute:
        tag += datetime.timedelta(days=1)
        if tag.weekday() < 5:
            n += 1
    return n


def warnungen(con, pid):
    heute = datetime.date.fromisoformat(db.jetzt()[:10])
    liste_ = []
    for a in con.execute("SELECT * FROM anfrage WHERE projekt_id = ? AND art = 'ausleihe' AND status = 'ausgegeben' AND bis < ?",
                         (pid, heute.isoformat())):
        liste_.append({"art": "rueckgabe_ueberfaellig", "stufe": "warnung", "anfrage_id": a["id"],
                       "text": "Rückgabe überfällig: „%s“ (bis %s)." % (a["titel"], datetime.date.fromisoformat(a["bis"]).strftime("%d.%m."))})
    # wartet: das Letzte im Gespraech kam vom Team (oder es gibt nur die Anfrage) und ist zwei Schultage her
    for a in con.execute("SELECT * FROM anfrage WHERE projekt_id = ? AND stand != 'erledigt' AND art != 'bestellung'", (pid,)).fetchall():
        letzte = con.execute("SELECT wer_art, zeit FROM nachricht WHERE anfrage_id = ? AND art = 'nachricht' ORDER BY id DESC LIMIT 1",
                             (a["id"],)).fetchone()
        wer_art, zeit = (letzte["wer_art"], letzte["zeit"]) if letzte else ("team", a["erstellt"])
        if wer_art == "team" and _schultage_seit(zeit, heute) >= 2:
            liste_.append({"art": "anfrage_wartet", "stufe": "intern", "anfrage_id": a["id"],
                           "text": "%s „%s“ wartet seit %s auf eine Antwort." % (NAMEN[a["art"]], a["titel"],
                                                                               datetime.date.fromisoformat(zeit[:10]).strftime("%d.%m."))})
    return liste_
