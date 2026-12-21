"""Besprechungstafel (Smartboard): Post-its in drei Zonen und Striche vom Stift, je Besprechung.

Die Tafel ist 1600 x 900 Einheiten gross (der Browser skaliert). Zonen: "Seit letztem Mal" links (die
Kurzzusammenfassung als Post-its), "Skizzen & Ideen" in der Mitte (auch live von den Geraeten des Teams) und "Ergebnis"
rechts mit Absprachen, Auftraegen und Meilensteinen. Ein Post-it, das in eine Ergebnis-Zone gezogen wird, wird sofort
zu diesem Ergebnis. Beim Abschliessen (besprechung.py) wird die Tafel eingefroren und steht im Protokoll.
Lehrernotizen und Warnungen zu anderen Teams erscheinen nie auf der Tafel.

Post-its haben einen Schluessel: "e<id>" fuer Eintraege, "p..." fuer Probleme aus der Kurzzusammenfassung (nur
Anzeige; "a..." waren bis 0.22.0 Aenderungen am Sheet, die stehen nur noch auf alten, eingefrorenen Tafeln). Fotos liegen als Datei im Ordner bilder/ des Datenordners.
"""
import base64
import binascii
import hashlib
import json
import os
import secrets
import threading
import time

from . import besprechung, db, md
from .projekte import ProjektFehler

BREITE, HOEHE = 1600, 900
GRENZE_IDEEN, GRENZE_ERGEBNIS = 450, 1060
ERGEBNIS_ZONEN = {"absprachen": "absprache", "auftraege": "auftrag", "meilensteine": "meilenstein"}
MAX_STRICHE = 1500
MAX_PUNKTE = 3000
MAX_BILD = 1400 * 1024   # Base64 + JSON muss unter MAX_BODY des Servers (2 MB) bleiben
FARBEN = ("#1d2433", "#00639C", "#D4005E", "#3d8b00", "#e07b00")
MARKER_FARBEN = ("#f5c400", "#7fd13b", "#ff6fb0", "#4fb3ff")   # Textmarker: breit und halbdurchsichtig
STICKER = ("idee", "problem", "frage", "ok", "nein", "stern", "ziel", "uhr", "flagge", "gut", "schlecht", "team",
           "fertigung", "elektrik", "mechanik", "programm", "material", "mass")
MAX_OBJEKTE = 400   # Pfeile und Sticker je Tafel

# Wer gerade da ist (nur im Speicher): Tafel offen (Lehrkraft) und Geraete des Teams, je Projekt mit Zeitpunkt
_ANWESEND = {}
_SPERRE = threading.Lock()


def zone_bei(x, y):
    if x < GRENZE_IDEEN:
        return "seit"
    if x < GRENZE_ERGEBNIS:
        return "ideen"
    return "absprachen" if y < HOEHE / 3 else "auftraege" if y < 2 * HOEHE / 3 else "meilensteine"


def _schluessel(praefix, text):
    return praefix + hashlib.sha1(text.encode("utf-8")).hexdigest()[:10]


def problem_schluessel(aufgabe, problem):
    return _schluessel("p", aufgabe + problem)


def schluessel_umziehen(con, pid, woche, aufgabe_id, problem_alt, problem):
    """Ein Problem-Post-it bekommt mit neuem Text einen neuen Schluessel: auf der offenen Tafel wandern Platz, Rahmen,
    Sticker und Pfeile mit (in der Transaktion des Aufrufers)."""
    a = con.execute("SELECT titel FROM aufgabe WHERE id = ? AND projekt_id = ?", (aufgabe_id, pid)).fetchone()
    z = besprechung._zeile(con, pid, woche)
    if a is None or z is None:
        return
    t = con.execute("SELECT * FROM tafel WHERE besprechung_id = ?", (z["id"],)).fetchone()
    alt, neu = problem_schluessel(a["titel"], problem_alt), problem_schluessel(a["titel"], problem)
    if t is None or neu == alt:
        return
    positionen = json.loads(t["positionen"])
    if alt in positionen:
        positionen[neu] = positionen.pop(alt)
    o = _objekte(t["objekte"])
    for r in o["rahmen"]:
        r["postits"] = [neu if k == alt else k for k in r.get("postits", [])]
    for s in o["sticker"]:
        if s.get("key") == alt:
            s["key"] = neu
    for p in o["pfeile"]:
        for ende in ("a", "b"):
            if p[ende].get("key") == alt:
                p[ende]["key"] = neu
    _speichern(con, z["id"], positionen=json.dumps(positionen), objekte=json.dumps(o, separators=(",", ":")))


def melden(pid, wer):
    """Anwesenheit: wer = 'tafel' (Lehrkraft hat die Tafel offen) oder eine Geraete-Kennung des Teams."""
    with _SPERRE:
        _ANWESEND.setdefault(pid, {})[str(wer)[:40]] = time.monotonic()


def anwesend(pid, sekunden=12):
    jetzt = time.monotonic()
    with _SPERRE:
        da = {k: t for k, t in _ANWESEND.get(pid, {}).items() if jetzt - t < sekunden}
        _ANWESEND[pid] = da
    return {"tafel": "tafel" in da, "geraete": len([k for k in da if k != "tafel"])}


# --- Lesen ---

def _objekte(text):
    o = json.loads(text or "{}")
    for k in ("pfeile", "sticker", "rahmen"):
        o.setdefault(k, [])
    return o


def _tafel(con, bid):
    t = con.execute("SELECT * FROM tafel WHERE besprechung_id = ?", (bid,)).fetchone() if bid else None
    if t is None:
        return {"striche": [], "positionen": {}, "objekte": _objekte("{}"), "stand": 0}
    return {"striche": json.loads(t["striche"]), "positionen": json.loads(t["positionen"]), "objekte": _objekte(t["objekte"]),
            "stand": t["stand"]}


def _zettel(schluessel, art, zone, text, **mehr):
    z = {"key": schluessel, "art": art, "zone": zone, "text": text}
    z.update(mehr)
    return z


def postits(con, pid, woche):
    """Alle Post-its der Tafel einer (offenen) Besprechung, mit ihrer Zone."""
    z = besprechung._zeile(con, pid, woche)
    bid = z["id"] if z else None
    zus = besprechung.zusammenfassung(con, pid, woche)
    liste = []
    for e in zus["auftraege"]:
        if e["besprechung_id"] != bid:
            liste.append(_zettel("e%d" % e["id"], "auftrag", "seit", e["text"], eintrag_id=e["id"], frist=e["frist"],
                                 erledigt=e["erledigt"], ueberfaellig=e["ueberfaellig"], verantwortlich=e["verantwortlich"],
                                 verantwortlich_id=e["verantwortlich_id"]))
    for p in zus["probleme"]:
        liste.append(_zettel(problem_schluessel(p["aufgabe"], p["problem"]), "problem", "seit", p["problem"],
                             aufgabe=p["aufgabe"], aufgabe_id=p.get("aufgabe_id"), ampel=p["ampel"], massnahme=p["massnahme"],
                             seit=p["seit"], verantwortlich=p.get("verantwortlich"), verantwortlich_id=p.get("verantwortlich_id"),
                             geaendert_von=p.get("geaendert_von")))
    termin = besprechung._termin(con, pid, woche)
    for e in zus["fragen"]:
        # was am Besprechungstag (live von den Geraeten) kommt, gehoert in die Mitte; Vorbereitetes nach links
        live = e["besprechung_id"] == bid and (e["art"] == "idee" or (termin and e["erstellt"][:10] == termin["datum"]))
        zone = "ideen" if live else "seit"
        liste.append(_zettel("e%d" % e["id"], e["art"], zone, e["text"], eintrag_id=e["id"], wer_art=e["wer_art"],
                             wer=e["wer"], erstellt=e["erstellt"], bild=e.get("bild")))
    # an der Tafel geklaerte Fragen bleiben durchgestrichen stehen (und lassen sich wieder oeffnen); was schon zwischen den
    # Besprechungen erledigt wurde, kommt nicht mehr an die Tafel (0.22.1). Aenderungen am Sheet stehen nicht mehr hier.
    tage = {besprechung._heute().isoformat()} | ({termin["datum"]} if termin else set())
    for e in con.execute("SELECT * FROM eintrag WHERE projekt_id = ? AND art IN ('frage', 'thema', 'idee') AND verworfen = 0 "
                         "AND erledigt > ? ORDER BY id", (pid, zus["seit"])):
        if e["erledigt"][:10] in tage:
            liste.append(_zettel("e%d" % e["id"], e["art"], "seit", e["text"], eintrag_id=e["id"], erledigt=e["erledigt"],
                                 bild=e["bild"], wer_art=e["wer_art"], wer=e["wer"]))
    if bid:
        kuerzel = besprechung._kuerzel(con, pid)
        for e in con.execute("SELECT * FROM eintrag WHERE besprechung_id = ? AND art IN ('absprache', 'auftrag', 'meilenstein') "
                             "AND verworfen = 0 ORDER BY id", (bid,)):
            zone = {"absprache": "absprachen", "auftrag": "auftraege", "meilenstein": "meilensteine"}[e["art"]]
            liste.append(_zettel("e%d" % e["id"], e["art"], zone, e["text"], eintrag_id=e["id"], frist=e["frist"],
                                 erledigt=e["erledigt"], verantwortlich=kuerzel.get(e["verantwortlich_id"]),
                                 verantwortlich_id=e["verantwortlich_id"]))
    # Antworten der Lehrkraefte und Vorgang (Status-Plakette) am Post-it (0.25.0)
    eintraege = [z for z in liste if z.get("eintrag_id")]
    for z in eintraege:
        z["id"] = z["eintrag_id"]
    besprechung.anreichern(con, pid, eintraege, [z for z in liste if z["art"] == "problem" and z.get("aufgabe_id")])
    for z in eintraege:
        del z["id"]
    return liste


def stand(con, pid, bid):
    letzte = con.execute("SELECT MAX(id) FROM ereignis WHERE projekt_id = ?", (pid,)).fetchone()[0] or 0
    vorgang = con.execute("SELECT MAX(n.id) FROM nachricht n JOIN anfrage a ON a.id = n.anfrage_id WHERE a.projekt_id = ?",
                          (pid,)).fetchone()[0] or 0   # Stand der Anfragen (Plakette am Post-it)
    return "%d.%d.%d" % (_tafel(con, bid)["stand"], letzte, vorgang)


def lesen(con, pid):
    """Die Tafel der aktuellen Besprechung (fuer die Lehrkraft am Board)."""
    woche = besprechung.aktuelle_woche(con, pid)
    z = besprechung._zeile(con, pid, woche)
    bid = z["id"] if z else None
    t = _tafel(con, bid)
    if bid is None or con.execute("SELECT 1 FROM tafel WHERE besprechung_id = ?", (bid,)).fetchone() is None:
        t["striche"], t["positionen"], t["objekte"] = _vortrag(con, pid, woche)   # so sieht die neue Tafel aus
    p = con.execute("SELECT titel, klasse FROM projekt WHERE id = ?", (pid,)).fetchone()
    return {"projekt": {"id": pid, "titel": p["titel"], "klasse": p["klasse"]}, "woche": woche,
            "nachtraeglich": bool(z and z["wieder_offen"]),   # wieder aufgenommene Besprechung: "Erneut abschließen"
            "termin": besprechung._termin(con, pid, woche), "postits": _ohne_rahmen_ergebnis(postits(con, pid, woche), t["objekte"]),
            "striche": t["striche"],
            "positionen": t["positionen"], "objekte": t["objekte"], "stand": stand(con, pid, bid), "anwesend": anwesend(pid),
            "mitglieder": [{"id": m["id"], "name": m["vorname"] + " " + m["nachname"]}
                           for m in con.execute("SELECT * FROM mitglied WHERE projekt_id = ? AND aktiv = 1 ORDER BY nachname", (pid,))]}


def momentaufnahme(con, pid, woche):
    """Was beim Abschliessen eingefroren wird (vor dem Setzen von 'abgeschlossen' aufrufen)."""
    z = besprechung._zeile(con, pid, woche)
    t = _tafel(con, z["id"] if z else None)
    return {"postits": _ohne_rahmen_ergebnis(postits(con, pid, woche), t["objekte"]), "striche": t["striche"],
            "positionen": t["positionen"], "objekte": t["objekte"]}


def _ohne_rahmen_ergebnis(liste, objekte):
    """Ein Rahmen, der zum Eintrag wurde, steht selbst auf der Tafel: dessen Post-it nicht noch einmal zeigen."""
    weg = {r["ergebnis"]["key"] for r in objekte["rahmen"] if r.get("ergebnis")}
    return [z for z in liste if z["key"] not in weg]


def eingefroren(con, pid, bid):
    z = con.execute("SELECT * FROM besprechung WHERE id = ? AND projekt_id = ? AND abgeschlossen IS NOT NULL", (bid, pid)).fetchone()
    if z is None:
        raise ProjektFehler("Diese Tafel gibt es nicht.")
    proto = json.loads(z["protokoll"] or "{}")
    tafel = proto.get("tafel") or {"postits": [], "striche": [], "positionen": {}}
    tafel["objekte"] = _objekte(json.dumps(tafel.get("objekte") or {}))
    tafel.update({"woche": z["woche"], "termin": proto.get("termin"), "abgeschlossen": z["abgeschlossen"]})
    return tafel


# --- Aendern ---

def _tafel_zeile(con, pid, woche):
    b = besprechung._anlegen(con, pid, woche)
    if besprechung.gesperrt(b):
        raise ProjektFehler("Diese Besprechung ist schon abgeschlossen.")
    if con.execute("SELECT 1 FROM tafel WHERE besprechung_id = ?", (b["id"],)).fetchone() is None:
        striche, positionen, objekte = _vortrag(con, pid, woche)   # offene Rahmen der letzten Tafel wandern mit
        con.execute("INSERT INTO tafel (besprechung_id, striche, positionen, objekte) VALUES (?, ?, ?, ?)",
                    (b["id"], json.dumps(striche, separators=(",", ":")), json.dumps(positionen), json.dumps(objekte, separators=(",", ":"))))
    return b, con.execute("SELECT * FROM tafel WHERE besprechung_id = ?", (b["id"],)).fetchone()


def _vortrag(con, pid, woche):
    """Was von der letzten abgeschlossenen Tafel auf die neue wandert: Rahmen, die nicht im Ergebnis gelandet sind, mit
    ihren Strichen, Stickern und Post-it-Positionen, dazu Pfeile, deren beide Enden zu diesen Rahmen gehoeren."""
    zp = besprechung.zeitpunkt(con, pid, woche)   # die zuletzt abgeschlossene davor, nach dem Zeitpunkt (online zaehlt mit)
    z = None
    for t, b in besprechung._abgeschlossene(con, pid):
        if b["woche"] != woche and t < zp:
            z = con.execute("SELECT * FROM tafel WHERE besprechung_id = ?", (b["id"],)).fetchone()
            break
    leer = ([], {}, _objekte("{}"))
    if z is None:
        return leer
    alt = _objekte(z["objekte"])
    rahmen = [r for r in alt["rahmen"] if not r.get("ergebnis")]
    if not rahmen:
        return leer
    striche_ids = {i for r in rahmen for i in r.get("striche", [])}
    sticker_ids = {i for r in rahmen for i in r.get("sticker", [])}
    keys = {k for r in rahmen for k in r.get("postits", [])}
    rids = {r["id"] for r in rahmen}
    alte_pos = json.loads(z["positionen"])
    striche = [s for s in json.loads(z["striche"]) if s["id"] in striche_ids]
    sticker = [s for s in alt["sticker"] if s["id"] in sticker_ids or s.get("key") in keys]

    def drin(e):
        return e.get("rahmen") in rids or e.get("key") in keys or (
            "x" in e and any(r["x"] <= e["x"] <= r["x"] + r["w"] and r["y"] <= e["y"] <= r["y"] + r["h"] for r in rahmen))
    pfeile = [p for p in alt["pfeile"] if drin(p["a"]) and drin(p["b"])]
    return striche, {k: alte_pos[k] for k in keys if k in alte_pos}, {"pfeile": pfeile, "sticker": sticker, "rahmen": rahmen}


def _speichern(con, bid, **werte):
    werte["aktualisiert"] = db.jetzt()
    con.execute("UPDATE tafel SET %s, stand = stand + 1 WHERE besprechung_id = ?" % ", ".join("%s = ?" % k for k in werte),
                list(werte.values()) + [bid])


def _zahl(wert, kleinst, groesst):
    try:
        return max(kleinst, min(groesst, int(round(float(wert)))))
    except (TypeError, ValueError):
        raise ProjektFehler("Ungültige Position.")


def _neue_id(liste):
    return max([x["id"] for x in liste] or [0]) + 1


def _anteil(wert):
    try:
        return round(min(max(float(wert), 0.0), 1.0), 3)
    except (TypeError, ValueError):
        raise ProjektFehler("Ungültige Position.")


def _ende(e):
    """Ende eines Pfeils: {key, rx, ry} haftet an einem Post-it, {rahmen, rx, ry} an einem Rahmen, sonst {x, y}."""
    if not isinstance(e, dict):
        raise ProjektFehler("Ungültiger Pfeil.")
    if e.get("key"):
        return {"key": str(e["key"])[:20], "rx": _anteil(e.get("rx", .5)), "ry": _anteil(e.get("ry", .5))}
    if e.get("rahmen"):
        return {"rahmen": _zahl(e["rahmen"], 1, 10 ** 6), "rx": _anteil(e.get("rx", .5)), "ry": _anteil(e.get("ry", .5))}
    return {"x": _zahl(e.get("x"), 0, BREITE), "y": _zahl(e.get("y"), 0, HOEHE)}


def _stickerort(d):
    """Sticker auf einem Post-it (haftet an dessen Ecke) oder frei auf der Tafel."""
    if d.get("key"):
        return {"key": str(d["key"])[:20]}
    return {"x": _zahl(d.get("x"), 0, BREITE), "y": _zahl(d.get("y"), 0, HOEHE)}


def _eintrag_id(schluessel):
    if isinstance(schluessel, str) and schluessel.startswith("e") and schluessel[1:].isdigit():
        return int(schluessel[1:])
    return None


def aendern(con, pid, wer, d):
    """Aktionen der Lehrkraft an der Tafel. Ergebnisse laufen ueber besprechung.aendern (gleiche Regeln, gleiche Ereignisse)."""
    woche = besprechung.schluessel_von(con, pid, d["woche"]) if d.get("woche") else besprechung.aktuelle_woche(con, pid)
    aktion = d.get("aktion")

    def bespr(**daten):
        return besprechung.aendern(con, pid, "lehrkraft", wer, dict(daten, woche=woche))

    if aktion in ("strich", "strich_weg", "position"):
        with db.transaktion(con):
            b, t = _tafel_zeile(con, pid, woche)
            if aktion == "strich":
                striche = json.loads(t["striche"])
                if len(striche) >= MAX_STRICHE:
                    raise ProjektFehler("Die Tafel ist voll. Bitte einige Striche wegradieren.")
                punkte = d.get("punkte")
                if not isinstance(punkte, list) or not punkte or len(punkte) > MAX_PUNKTE:
                    raise ProjektFehler("Ungültiger Strich.")
                marker = bool(d.get("marker"))
                farben = MARKER_FARBEN if marker else FARBEN
                strich = {"id": max([s["id"] for s in striche] or [0]) + 1,
                          "farbe": d.get("farbe") if d.get("farbe") in farben else farben[0],
                          "breite": _zahl(d.get("breite", 22 if marker else 4), 1, 60),
                          "punkte": [[_zahl(p[0], 0, BREITE), _zahl(p[1], 0, HOEHE), round(min(max(float(p[2]) if len(p) > 2 else .5, 0), 1), 2)]
                                     for p in punkte if isinstance(p, list) and len(p) >= 2]}
                if marker:
                    strich["marker"] = True
                striche.append(strich)
                werte = {"striche": json.dumps(striche, separators=(",", ":"))}
                if d.get("rahmen"):   # im Rahmen begonnen: gehoert dazu
                    o = _objekte(t["objekte"])
                    r = next((x for x in o["rahmen"] if x["id"] == d.get("rahmen")), None)
                    if r is not None:
                        r.setdefault("striche", []).append(strich["id"])
                        werte["objekte"] = json.dumps(o, separators=(",", ":"))
                _speichern(con, b["id"], **werte)
                return {"strich_id": strich["id"]}
            if aktion == "strich_weg":
                ids = {int(i) for i in d.get("ids") or [] if str(i).isdigit()}
                striche = [s for s in json.loads(t["striche"]) if s["id"] not in ids]
                _speichern(con, b["id"], striche=json.dumps(striche, separators=(",", ":")))
                return {}
            positionen = json.loads(t["positionen"])
            schluessel = str(d.get("key") or "")[:20]
            if not schluessel:
                raise ProjektFehler("Ungültiges Post-it.")
            positionen[schluessel] = [_zahl(d.get("x"), 0, BREITE), _zahl(d.get("y"), 0, HOEHE)]
            _speichern(con, b["id"], positionen=json.dumps(positionen))
            return {}

    if aktion in ("pfeil", "sticker", "sticker_bewegen", "objekte_weg"):
        with db.transaktion(con):
            b, t = _tafel_zeile(con, pid, woche)
            o = _objekte(t["objekte"])
            if aktion in ("pfeil", "sticker") and len(o["pfeile"]) + len(o["sticker"]) >= MAX_OBJEKTE:
                raise ProjektFehler("Die Tafel ist voll. Bitte einige Pfeile oder Sticker entfernen.")
            ergebnis = {}
            if aktion == "pfeil":   # Enden: an einem Post-it/Rahmen haftend (rx, ry relativ) oder frei (x, y)
                p = {"id": _neue_id(o["pfeile"]), "farbe": d.get("farbe") if d.get("farbe") in FARBEN else FARBEN[1],
                     "a": _ende(d.get("a")), "b": _ende(d.get("b"))}
                o["pfeile"].append(p)
                ergebnis = {"pfeil_id": p["id"]}
            elif aktion == "sticker":
                if d.get("art") not in STICKER:
                    raise ProjektFehler("Diesen Sticker gibt es nicht.")
                s = dict({"id": _neue_id(o["sticker"]), "art": d["art"]}, **_stickerort(d))
                o["sticker"].append(s)
                ergebnis = {"sticker_id": s["id"]}
            elif aktion == "sticker_bewegen":
                s = next((x for x in o["sticker"] if x["id"] == d.get("id")), None)
                if s is None:
                    raise ProjektFehler("Diesen Sticker gibt es nicht mehr.")
                for k in ("key", "x", "y"):
                    s.pop(k, None)
                s.update(_stickerort(d))
            else:   # objekte_weg: Pfeile und Sticker entfernen (Radierer, Rueckgaengig)
                pf = {int(i) for i in d.get("pfeile") or [] if str(i).isdigit()}
                st = {int(i) for i in d.get("sticker") or [] if str(i).isdigit()}
                o["pfeile"] = [x for x in o["pfeile"] if x["id"] not in pf]
                o["sticker"] = [x for x in o["sticker"] if x["id"] not in st]
            _speichern(con, b["id"], objekte=json.dumps(o, separators=(",", ":")))
            return ergebnis

    if aktion in ("rahmen", "rahmen_aendern", "rahmen_bewegen", "rahmen_weg"):
        return _rahmen_aendern(con, pid, woche, aktion, d)

    if aktion == "rahmen_ergebnis":   # Rahmen wird Absprache, Auftrag oder Meilenstein; die Skizze haengt als Bild daran
        with db.transaktion(con):
            b, t = _tafel_zeile(con, pid, woche)
            o = _objekte(t["objekte"])
            r = _rahmen_holen(o, d.get("id"))
            if r.get("ergebnis"):
                raise ProjektFehler("Dieser Rahmen ist schon ein Ergebnis.")
        zone = d.get("zone")
        if zone not in ERGEBNIS_ZONEN:
            raise ProjektFehler("Bitte Absprache, Auftrag oder Meilenstein wählen.")
        titel = r["titel"] or "Skizze"
        if zone == "meilensteine":
            bespr(aktion="meilenstein", titel=titel, meilenstein_woche=d.get("meilenstein_woche"))
            eid = con.execute("SELECT MAX(id) FROM eintrag WHERE projekt_id = ? AND art = 'meilenstein'", (pid,)).fetchone()[0]
        else:
            eid = bespr(aktion="eintrag_neu", art=ERGEBNIS_ZONEN[zone], text=titel, frist=d.get("frist"),
                        verantwortlich_id=d.get("verantwortlich_id"))["eintrag_id"]
        with db.transaktion(con):
            if d.get("bild_name"):
                con.execute("UPDATE eintrag SET bild = ? WHERE id = ?", (d["bild_name"], eid))
            e = con.execute("SELECT * FROM eintrag WHERE id = ?", (eid,)).fetchone()
            b, t = _tafel_zeile(con, pid, woche)
            o = _objekte(t["objekte"])
            r = _rahmen_holen(o, d.get("id"))
            r["ergebnis"] = {"key": "e%d" % eid, "art": ERGEBNIS_ZONEN[zone], "frist": e["frist"]}
            _speichern(con, b["id"], objekte=json.dumps(o, separators=(",", ":")))
        return {"key": "e%d" % eid}

    if aktion in ("eintrag_aendern", "haken"):   # Post-it bearbeiten, Punkt einer Abhakliste setzen (0.24.0)
        eid = _eintrag_id(d.get("key"))
        if eid is None:
            raise ProjektFehler("Dieses Post-it lässt sich hier nicht bearbeiten.")
        daten = {k: d[k] for k in ("text", "frist", "verantwortlich_id", "nr", "an") if k in d}
        return bespr(aktion=aktion, eintrag_id=eid, **daten)

    if aktion in ("antwort", "anfrage"):   # Antwort am Post-it, Rueckfrage aus dem Post-it an das Team (0.25.0)
        daten = {k: d[k] for k in ("key", "aufgabe_id", "text", "titel") if k in d}
        return bespr(aktion=aktion, **daten)

    if aktion == "problem_aendern":   # schreibt ins Sheet des Teams (neue Problemzeile, die alte bleibt im Verlauf)
        return bespr(aktion=aktion, aufgabe_id=d.get("aufgabe_id"), problem=d.get("problem"),
                     massnahme=d.get("massnahme"), verantwortlich_id=d.get("verantwortlich_id"))

    if aktion in ("erledigt", "verwerfen"):
        eid = _eintrag_id(d.get("key"))
        if eid is None:
            raise ProjektFehler("Dieses Post-it stammt aus der Zusammenfassung und lässt sich hier nicht ändern.")
        return bespr(aktion=aktion, eintrag_id=eid, erledigt=d.get("erledigt", True))

    if aktion in ("postit", "ablegen"):
        zone = d.get("zone") if d.get("zone") in ("seit", "ideen", "absprachen", "auftraege", "meilensteine") else "ideen"
        text = (d.get("text") or "").strip()
        eid = _eintrag_id(d.get("key")) if aktion == "ablegen" else None
        neu = None
        if zone == "meilensteine":
            if eid is not None:
                e = besprechung._eintrag_holen(con, pid, eid)
                if e["art"] == "meilenstein":
                    return {}
                text = text or e["text"]
            # Meilenstein-Titel im Sheet: eine Zeile ohne Formatierung, hoechstens 120 Zeichen
            bespr(aktion="meilenstein", titel=md.klartext(text)[:120], meilenstein_woche=d.get("meilenstein_woche"))
            neu = con.execute("SELECT MAX(id) FROM eintrag WHERE projekt_id = ? AND art = 'meilenstein'", (pid,)).fetchone()[0]
            if eid is not None:   # die Vorlage ist damit erledigt
                bespr(aktion="erledigt" if e["art"] in ("frage", "thema", "auftrag") else "verwerfen", eintrag_id=eid)
        elif eid is not None:
            _umwandeln(con, pid, wer, woche, eid, zone, d)
            neu = eid
        elif aktion == "postit" or zone in ("absprachen", "auftraege"):
            # neues Post-it, oder eines aus der Zusammenfassung (Problem, Aenderung) wird zum Ergebnis
            art = ERGEBNIS_ZONEN.get(zone, "idee")
            neu = bespr(aktion="eintrag_neu", art=art, text=text, frist=d.get("frist"),
                        verantwortlich_id=d.get("verantwortlich_id"))["eintrag_id"]
        # sonst: Post-it aus der Zusammenfassung nur verschoben
        if neu is not None and d.get("x") is not None:
            aendern(con, pid, wer, {"aktion": "position", "woche": woche, "key": "e%d" % neu, "x": d["x"], "y": d["y"]})
        elif d.get("x") is not None and d.get("key"):
            aendern(con, pid, wer, {"aktion": "position", "woche": woche, "key": d["key"], "x": d["x"], "y": d["y"]})
        return {"key": "e%d" % neu if neu else d.get("key")}
    raise ProjektFehler("Unbekannte Aktion.")


def _rahmen_holen(o, rid):
    r = next((x for x in o["rahmen"] if x["id"] == rid), None)
    if r is None:
        raise ProjektFehler("Diesen Rahmen gibt es nicht mehr.")
    return r


def _ids(liste, erlaubt=None):
    werte = [int(i) for i in liste or [] if str(i).isdigit()]
    return [i for i in werte if erlaubt is None or i in erlaubt]


def _rahmen_aendern(con, pid, woche, aktion, d):
    """Rahmen um Striche, Sticker und Post-its: anlegen (der Browser sagt, was ganz darin liegt), aendern (Titel,
    Groesse, Inhalt), verschieben (der Inhalt geht mit) und loesen (der Inhalt bleibt auf der Tafel)."""
    with db.transaktion(con):
        b, t = _tafel_zeile(con, pid, woche)
        o = _objekte(t["objekte"])
        striche = json.loads(t["striche"])
        positionen = json.loads(t["positionen"])
        strich_ids = {s["id"] for s in striche}
        sticker_ids = {s["id"] for s in o["sticker"]}
        werte = {}
        ergebnis = {}
        if aktion == "rahmen":
            if len(o["rahmen"]) >= 60:
                raise ProjektFehler("Die Tafel hat schon sehr viele Rahmen.")
            r = {"id": _neue_id(o["rahmen"]), "titel": _titel(d.get("titel")), "x": _zahl(d.get("x"), 0, BREITE),
                 "y": _zahl(d.get("y"), 0, HOEHE), "w": _zahl(d.get("w"), 60, BREITE), "h": _zahl(d.get("h"), 60, HOEHE),
                 "striche": _ids(d.get("striche"), strich_ids), "sticker": _ids(d.get("sticker"), sticker_ids),
                 "postits": [str(k)[:20] for k in d.get("postits") or []][:40]}
            for x in o["rahmen"]:   # was zum neuen Rahmen kommt, gehoert keinem anderen mehr
                x["striche"] = [i for i in x.get("striche", []) if i not in r["striche"]]
                x["sticker"] = [i for i in x.get("sticker", []) if i not in r["sticker"]]
                x["postits"] = [k for k in x.get("postits", []) if k not in r["postits"]]
            o["rahmen"].append(r)
            ergebnis = {"rahmen_id": r["id"]}
        else:
            r = _rahmen_holen(o, d.get("id"))
            if aktion == "rahmen_weg":
                o["rahmen"] = [x for x in o["rahmen"] if x["id"] != r["id"]]
                for p in o["pfeile"]:   # Pfeile am Rahmen bleiben an der Stelle stehen
                    for ende in ("a", "b"):
                        e = p[ende]
                        if e.get("rahmen") == r["id"]:
                            p[ende] = {"x": round(r["x"] + e["rx"] * r["w"]), "y": round(r["y"] + e["ry"] * r["h"])}
            elif aktion == "rahmen_aendern":
                if "titel" in d:
                    r["titel"] = _titel(d.get("titel"))
                for k, kleinst, groesst in (("w", 60, BREITE), ("h", 60, HOEHE)):
                    if k in d:
                        r[k] = _zahl(d[k], kleinst, groesst)
                if "postits" in d:
                    neu = [str(k)[:20] for k in d.get("postits") or []][:40]
                    for x in o["rahmen"]:
                        x["postits"] = [k for k in x.get("postits", []) if k not in neu]
                    r["postits"] = neu
                if "striche" in d:
                    r["striche"] = _ids(d.get("striche"), strich_ids)
                if "sticker" in d:
                    r["sticker"] = _ids(d.get("sticker"), sticker_ids)
            else:   # rahmen_bewegen: um dx, dy; Striche und freie Sticker gehen mit, Post-its kommen mit neuer Lage
                dx = _zahl(d.get("dx"), -BREITE, BREITE)
                dy = _zahl(d.get("dy"), -HOEHE, HOEHE)
                dx = max(-r["x"], min(BREITE - r["w"] - r["x"], dx))
                dy = max(-r["y"], min(HOEHE - r["h"] - r["y"], dy))
                r["x"] += dx
                r["y"] += dy
                mit = set(r.get("striche", []))
                for s in striche:
                    if s["id"] in mit:
                        s["punkte"] = [[max(0, min(BREITE, p[0] + dx)), max(0, min(HOEHE, p[1] + dy))] + p[2:] for p in s["punkte"]]
                for s in o["sticker"]:
                    if s["id"] in r.get("sticker", []) and "x" in s:
                        s["x"] = max(0, min(BREITE, s["x"] + dx))
                        s["y"] = max(0, min(HOEHE, s["y"] + dy))
                for p in o["pfeile"]:   # freie Pfeilenden im Rahmen gehen mit
                    for e in (p["a"], p["b"]):
                        if "x" in e and r["x"] - dx <= e["x"] <= r["x"] - dx + r["w"] and r["y"] - dy <= e["y"] <= r["y"] - dy + r["h"]:
                            e["x"] = max(0, min(BREITE, e["x"] + dx))
                            e["y"] = max(0, min(HOEHE, e["y"] + dy))
                for k, lage in (d.get("postits") or {}).items():
                    if k in r.get("postits", []) and isinstance(lage, list) and len(lage) == 2:
                        positionen[k] = [_zahl(lage[0], 0, BREITE), _zahl(lage[1], 0, HOEHE)]
                werte["striche"] = json.dumps(striche, separators=(",", ":"))
                werte["positionen"] = json.dumps(positionen)
        werte["objekte"] = json.dumps(o, separators=(",", ":"))
        _speichern(con, b["id"], **werte)
        return ergebnis


def _titel(wert):
    text = (str(wert or "")).strip()[:80]
    return text or "Rahmen"


def _umwandeln(con, pid, wer, woche, eid, zone, d):
    """Ein vorhandenes Post-it wird zur Absprache, zum Auftrag oder (zurueck in Seit/Ideen) wieder zur Idee."""
    e = besprechung._eintrag_holen(con, pid, eid)
    if e["verworfen"]:
        raise ProjektFehler("Dieses Post-it ist verworfen.")
    if e["art"] == "meilenstein":
        raise ProjektFehler("Meilensteine ändert man im Tracking-Sheet.")
    with db.transaktion(con):
        b = besprechung._anlegen(con, pid, woche)
        if besprechung.gesperrt(b):
            raise ProjektFehler("Diese Besprechung ist schon abgeschlossen.")
        if zone in ("absprachen", "auftraege"):
            art = ERGEBNIS_ZONEN[zone]
            frist = besprechung._frist(d.get("frist")) if art == "auftrag" else None
            if art == "auftrag" and not frist:
                raise ProjektFehler("Ein Auftrag braucht eine Frist.")
            if e["art"] == art and e["besprechung_id"] == b["id"]:
                return
            con.execute("UPDATE eintrag SET art = ?, frist = ?, verantwortlich_id = ?, besprechung_id = ?, erledigt = NULL WHERE id = ?",
                        (art, frist, d.get("verantwortlich_id") or e["verantwortlich_id"], b["id"], eid))
        elif e["art"] in ("absprache", "auftrag") and e["besprechung_id"] == b["id"]:
            art = "idee"   # aus dem Ergebnis zurueckgezogen
            con.execute("UPDATE eintrag SET art = 'idee', frist = NULL WHERE id = ?", (eid,))
        else:
            return
        db.ereignis(con, pid, "lehrkraft", wer, "eintrag_umgewandelt", eintrag_id=eid, text=e["text"], alt=e["art"], eintragsart=art)


# --- Vom Team: Post-its und Fotos ---

def bild_speichern(daten_dir, inhalt_b64):
    """Foto vom Geraet des Teams (der Browser verkleinert vorher). Nur JPEG/PNG. Rueckgabe: Dateiname ohne Endung."""
    try:
        roh = base64.b64decode(inhalt_b64 or "", validate=True)
    except (binascii.Error, ValueError):
        raise ProjektFehler("Das Foto konnte nicht gelesen werden.")
    if len(roh) > MAX_BILD:
        raise ProjektFehler("Das Foto ist zu groß.")
    if not (roh.startswith(b"\xff\xd8\xff") or roh.startswith(b"\x89PNG\r\n\x1a\n")):
        raise ProjektFehler("Bitte ein Foto (JPEG oder PNG) schicken.")
    ordner = os.path.join(daten_dir, "bilder")
    os.makedirs(ordner, exist_ok=True)
    name = secrets.token_hex(12)
    with open(os.path.join(ordner, name + (".jpg" if roh[:2] == b"\xff\xd8" else ".png")), "wb") as f:
        f.write(roh)
    return name


def bild_pfad(con, daten_dir, pid, name):
    """Datei eines Fotos, nur wenn es zu diesem Projekt gehoert."""
    if not (isinstance(name, str) and len(name) == 24 and all(c in "0123456789abcdef" for c in name)):
        return None, None
    if not (con.execute("SELECT 1 FROM eintrag WHERE projekt_id = ? AND bild = ?", (pid, name)).fetchone()
            or con.execute("SELECT 1 FROM anfrage WHERE projekt_id = ? AND bild = ?", (pid, name)).fetchone()
            or con.execute("SELECT 1 FROM datei WHERE projekt_id = ? AND name = ?", (pid, name)).fetchone()
            or con.execute("SELECT 1 FROM nachricht n JOIN anfrage a ON a.id = n.anfrage_id WHERE a.projekt_id = ? AND n.bild = ?",
                           (pid, name)).fetchone()):
        return None, None
    for endung, typ in ((".jpg", "image/jpeg"), (".png", "image/png"), (".pdf", "application/pdf")):
        pfad = os.path.join(daten_dir, "bilder", name + endung)
        if os.path.exists(pfad):
            return pfad, typ
    return None, None


def team_senden(con, pid, daten_dir, d):
    """Post-it oder Foto vom Geraet des Teams, landet in "Skizzen & Ideen" der aktuellen Besprechung."""
    art = d.get("art") if d.get("art") in ("idee", "frage") else "idee"
    if d.get("bild"):
        name = bild_speichern(daten_dir, d["bild"])
        text = (d.get("text") or "").strip()[:200] or "Foto"
        ergebnis = besprechung.aendern(con, pid, "team", "Team", {"aktion": "eintrag_neu", "art": "idee", "text": text})
        con.execute("UPDATE eintrag SET bild = ? WHERE id = ?", (name, ergebnis["eintrag_id"]))
        return ergebnis
    return besprechung.aendern(con, pid, "team", "Team", {"aktion": "eintrag_neu", "art": art, "text": d.get("text")})
