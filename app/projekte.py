"""Projekte: anlegen aus einer Vorlage, Teammitglieder, Lehrkraefte (Teamteaching), Team-Link.

Ein Projekt ist die Arbeit genau eines Teams. Das Team erreicht es ueber einen geheimen Link (/t/<token>);
erneuern macht den alten Link ungueltig.
"""
import datetime
import json
import re
import secrets

from . import db


class ProjektFehler(Exception):
    """Fehler mit einer Meldung, die direkt in der Oberflaeche erscheinen darf."""


TOKEN = re.compile(r"[A-Za-z0-9_-]{20,64}")
MAX_TEXT = 200


def neuer_token():
    return secrets.token_urlsafe(24)


def montag(datum):
    """Montag der Kalenderwoche eines Datums (ISO-Text oder date)."""
    if isinstance(datum, str):
        try:
            datum = datetime.date.fromisoformat(datum[:10])
        except ValueError:
            raise ProjektFehler("Bitte ein gültiges Datum angeben.")
    return datum - datetime.timedelta(days=datum.weekday())


def schuljahr_zu(datum):
    """Schuljahr als Text, z. B. 2026/27 (Wechsel am 1. August)."""
    j = datum.year if datum.month >= 8 else datum.year - 1
    return "%d/%02d" % (j, (j + 1) % 100)


def _text(wert, feld, pflicht=True, laenge=MAX_TEXT):
    wert = (wert or "").strip()
    if pflicht and not wert:
        raise ProjektFehler("Bitte %s angeben." % feld)
    if len(wert) > laenge:
        raise ProjektFehler("%s ist zu lang (höchstens %d Zeichen)." % (feld[0].upper() + feld[1:], laenge))
    return wert


def vorlagen(con):
    return [{"schluessel": z["schluessel"], "name": z["name"], "daten": json.loads(z["daten"])}
            for z in con.execute("SELECT * FROM vorlage ORDER BY name")]


def _kuerzel(con, projekt_id, vorname, nachname, ohne=None):
    basis = (vorname[:1] + nachname[:1]).upper() or "X"
    vergeben = {z[0] for z in con.execute("SELECT kuerzel FROM mitglied WHERE projekt_id = ? AND id != ?",
                                          (projekt_id, ohne or -1))}
    kuerzel, n = basis, 2
    while kuerzel in vergeben:
        kuerzel, n = "%s%d" % (basis, n), n + 1
    return kuerzel


def _mitglied_pruefen(m):
    return _text(m.get("vorname"), "einen Vornamen", laenge=60), _text(m.get("nachname"), "einen Nachnamen", laenge=60)


MAX_TAGS = 8
MAX_TAG = 24


def tags_pruefen(con, wert):
    """Tags aus einer Liste oder einem Text mit Kommas: gekuerzt, ohne Doppelte (Gross-/Kleinschreibung egal), hoechstens
    MAX_TAGS. Gibt es ein Tag schon in einem anderen Projekt, gilt dessen Schreibweise (sonst zerfaellt der Filter)."""
    if isinstance(wert, str):
        wert = wert.split(",")
    if not isinstance(wert, (list, tuple)):
        raise ProjektFehler("Ungültige Tags.")
    vorhanden = {z[0].lower(): z[0] for z in con.execute("SELECT DISTINCT tag FROM projekt_tag")}
    tags, gesehen = [], set()
    for t in wert:
        t = " ".join(str(t or "").split()).lstrip("#")
        if not t:
            continue
        if len(t) > MAX_TAG:
            raise ProjektFehler("Ein Tag ist zu lang (höchstens %d Zeichen): %s" % (MAX_TAG, t[:30]))
        if t.lower() in gesehen:
            continue
        gesehen.add(t.lower())
        tags.append(vorhanden.get(t.lower(), t))
    if len(tags) > MAX_TAGS:
        raise ProjektFehler("Höchstens %d Tags je Projekt." % MAX_TAGS)
    return sorted(tags, key=str.lower)


def tags(con, pid):
    return [z[0] for z in con.execute("SELECT tag FROM projekt_tag WHERE projekt_id = ? ORDER BY tag COLLATE NOCASE", (pid,))]


def alle_tags(con):
    """Alle vergebenen Tags (fuer die Vorschlaege beim Bearbeiten)."""
    return [z[0] for z in con.execute("SELECT DISTINCT tag FROM projekt_tag ORDER BY tag COLLATE NOCASE")]


def _tags_setzen(con, pid, liste):
    con.execute("DELETE FROM projekt_tag WHERE projekt_id = ?", (pid,))
    con.executemany("INSERT INTO projekt_tag (projekt_id, tag) VALUES (?, ?)", [(pid, t) for t in liste])


def haupt_id(con, z):
    """Wer auf den Karten als Hauptbetreuung erscheint: die gesetzte (wenn sie noch betreut), sonst die einzige
    betreuende Lehrkraft; bei mehreren ohne Hauptbetreuung niemand (alle gleich)."""
    ids = [r[0] for r in con.execute("SELECT lehrkraft_id FROM projekt_lehrkraft WHERE projekt_id = ?", (z["id"],))]
    if z["hauptbetreuung"] in ids:
        return z["hauptbetreuung"]
    return ids[0] if len(ids) == 1 else None


def passt(con, z, konto, klasse=None, tag=None, haupt=False):
    """Filter im Cockpit und in der Projektuebersicht: Klasse, Tag, nur eigene Hauptbetreuung."""
    if klasse and z["klasse"].strip().lower() != klasse.strip().lower():
        return False
    if tag and tag.lower() not in {t.lower() for t in tags(con, z["id"])}:
        return False
    return not haupt or haupt_id(con, z) == konto["id"]


def _haupt_pruefen(wert, ids):
    """Hauptbetreuung: leer = keine, sonst eine der betreuenden Lehrkraefte."""
    if wert in (None, "", 0, "0"):
        return None
    try:
        wert = int(wert)
    except (TypeError, ValueError):
        raise ProjektFehler("Ungültige Hauptbetreuung.")
    if wert not in ids:
        raise ProjektFehler("Die Hauptbetreuung muss das Projekt auch betreuen.")
    return wert


def anlegen(con, wer, titel, klasse, start, ende, lehrkraefte, mitglieder, vorlage="standard", schuljahr=None,
            beschreibung="", hauptbetreuung=None, tag_liste=None, test=False):
    """Legt ein Projekt mit Phasen und Vorgabe-Tätigkeiten aus der Vorlage an. wer: Kuerzel der Lehrkraft.
    hauptbetreuung: Lehrkraft-ID (eine der betreuenden) oder None; tag_liste: Tags; test: Testprojekt."""
    titel = _text(titel, "einen Projekttitel", laenge=80)
    klasse = _text(klasse, "eine Klasse", laenge=30)
    beschreibung = _text(beschreibung, "eine Beschreibung", pflicht=False, laenge=2000)
    start, ende = montag(start), montag(ende)
    if ende < start:
        raise ProjektFehler("Das Projektende liegt vor dem Start.")
    if (ende - start).days > 7 * 60:
        raise ProjektFehler("Ein Projekt kann höchstens 60 Wochen dauern.")
    schuljahr = _text(schuljahr, "ein Schuljahr", pflicht=False, laenge=9) or schuljahr_zu(start)
    zeile = con.execute("SELECT daten FROM vorlage WHERE schluessel = ?", (vorlage,)).fetchone()
    if zeile is None:
        raise ProjektFehler("Diese Vorlage gibt es nicht.")
    phasen = json.loads(zeile["daten"])["phasen"]
    ids = sorted({int(i) for i in lehrkraefte or []})
    if not ids:
        raise ProjektFehler("Mindestens eine Lehrkraft muss das Projekt betreuen.")
    if len(ids) != con.execute("SELECT COUNT(*) FROM lehrkraft WHERE id IN (%s)" % ",".join("?" * len(ids)),
                               ids).fetchone()[0]:
        raise ProjektFehler("Unbekannte Lehrkraft.")
    haupt = _haupt_pruefen(hauptbetreuung, ids)
    leute = [_mitglied_pruefen(m) for m in mitglieder or []]
    neue_tags = tags_pruefen(con, tag_liste) if tag_liste else []

    with db.transaktion(con):
        cur = con.execute("INSERT INTO projekt (titel, klasse, schuljahr, beschreibung, start, ende, link_token, erstellt) "
                          "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                          (titel, klasse, schuljahr, beschreibung, start.isoformat(), ende.isoformat(), neuer_token(),
                           db.jetzt()))
        pid = cur.lastrowid
        if haupt is not None:
            con.execute("UPDATE projekt SET hauptbetreuung = ? WHERE id = ?", (haupt, pid))
        if test:
            con.execute("UPDATE projekt SET test = 1 WHERE id = ?", (pid,))
        if neue_tags:
            _tags_setzen(con, pid, neue_tags)
        con.executemany("INSERT INTO projekt_lehrkraft (projekt_id, lehrkraft_id) VALUES (?, ?)", [(pid, i) for i in ids])
        for pos, phase in enumerate(phasen):
            ph = con.execute("INSERT INTO phase (projekt_id, pos, name) VALUES (?, ?, ?)", (pid, pos, phase["name"])).lastrowid
            for apos, aufgabe in enumerate(phase.get("aufgaben", [])):
                con.execute("INSERT INTO aufgabe (projekt_id, phase_id, pos, titel, aus_vorlage, erstellt) "
                            "VALUES (?, ?, ?, ?, 1, ?)", (pid, ph, apos, aufgabe, db.jetzt()))
        for vorname, nachname in leute:
            con.execute("INSERT INTO mitglied (projekt_id, vorname, nachname, kuerzel) VALUES (?, ?, ?, ?)",
                        (pid, vorname, nachname, _kuerzel(con, pid, vorname, nachname)))
        db.ereignis(con, pid, "lehrkraft", wer, "projekt_angelegt", titel=titel, vorlage=vorlage,
                    **({"tags": neue_tags} if neue_tags else {}), **({"test": True} if test else {}))
    return pid


def darf(con, konto, projekt_id):
    """Darf diese Lehrkraft das Projekt sehen und bearbeiten? Admins duerfen alles."""
    if konto["rolle"] == "admin":
        return con.execute("SELECT 1 FROM projekt WHERE id = ?", (projekt_id,)).fetchone() is not None
    return con.execute("SELECT 1 FROM projekt_lehrkraft WHERE projekt_id = ? AND lehrkraft_id = ?",
                       (projekt_id, konto["id"])).fetchone() is not None


def _kurz(con, z):
    lk = [r[0] for r in con.execute("SELECT l.kuerzel FROM projekt_lehrkraft pl JOIN lehrkraft l ON l.id = pl.lehrkraft_id "
                                    "WHERE pl.projekt_id = ? ORDER BY l.kuerzel", (z["id"],))]
    anzahl = con.execute("SELECT COUNT(*) FROM mitglied WHERE projekt_id = ? AND aktiv = 1", (z["id"],)).fetchone()[0]
    letzte = con.execute("SELECT zeit FROM ereignis WHERE projekt_id = ? ORDER BY id DESC LIMIT 1", (z["id"],)).fetchone()
    haupt = haupt_id(con, z)
    h = con.execute("SELECT kuerzel FROM lehrkraft WHERE id = ?", (haupt,)).fetchone() if haupt else None
    return {"id": z["id"], "titel": z["titel"], "klasse": z["klasse"], "schuljahr": z["schuljahr"], "start": z["start"],
            "ende": z["ende"], "archiviert": bool(z["archiviert"]), "lehrkraefte": lk, "mitglieder": anzahl,
            "zuletzt": letzte[0] if letzte else None, "haupt": h[0] if h else None, "haupt_id": haupt,
            "tags": tags(con, z["id"]), "test": bool(z["test"])}


def liste(con, konto, archiviert=False):
    if konto["rolle"] == "admin":
        zeilen = con.execute("SELECT * FROM projekt WHERE archiviert = ? ORDER BY klasse, titel", (1 if archiviert else 0,))
    else:
        zeilen = con.execute("SELECT p.* FROM projekt p JOIN projekt_lehrkraft pl ON pl.projekt_id = p.id "
                             "WHERE pl.lehrkraft_id = ? AND p.archiviert = ? ORDER BY p.klasse, p.titel",
                             (konto["id"], 1 if archiviert else 0))
    return [_kurz(con, z) for z in zeilen.fetchall()]


def _struktur(con, pid):
    phasen = []
    for ph in con.execute("SELECT * FROM phase WHERE projekt_id = ? ORDER BY pos", (pid,)).fetchall():
        aufgaben = [{"id": a["id"], "titel": a["titel"], "aus_vorlage": bool(a["aus_vorlage"]),
                     "verantwortlich_id": a["verantwortlich_id"], "verworfen": bool(a["verworfen"])}
                    for a in con.execute("SELECT * FROM aufgabe WHERE phase_id = ? ORDER BY pos", (ph["id"],))]
        phasen.append({"id": ph["id"], "name": ph["name"], "aufgaben": aufgaben})
    return phasen


# --- Oberpunkte (Phasen) je Projekt (Stufe J6). Standard ist die vollstaendige Handlung. Seit 0.14.0 darf auch das Team
# sie aendern, solange die Lehrkraft es fuer das Projekt nicht sperrt (projekt.team_oberpunkte). Nichts geht verloren:
# beim Entfernen wandern die Taetigkeiten in einen anderen Oberpunkt. ---

MAX_PHASE = 60


def standard_phasen(con):
    """Namen der Oberpunkte der mitgelieferten Vorlage "standard" (die vollstaendige Handlung)."""
    z = con.execute("SELECT daten FROM vorlage WHERE schluessel = 'standard'").fetchone()
    return [ph["name"] for ph in json.loads(z[0])["phasen"]] if z else []


def phasen_sicht(con, pid):
    liste = [{"id": ph["id"], "name": ph["name"],
              "taetigkeiten": con.execute("SELECT COUNT(*) FROM aufgabe WHERE phase_id = ? AND verworfen = 0", (ph["id"],)).fetchone()[0],
              "alle": con.execute("SELECT COUNT(*) FROM aufgabe WHERE phase_id = ?", (ph["id"],)).fetchone()[0]}
             for ph in con.execute("SELECT * FROM phase WHERE projekt_id = ? ORDER BY pos, id", (pid,))]
    std = standard_phasen(con)
    p = con.execute("SELECT team_oberpunkte, archiviert FROM projekt WHERE id = ?", (pid,)).fetchone()
    return {"phasen": liste, "standard": std, "ist_standard": [x["name"] for x in liste] == std,
            "team_darf": bool(p and p["team_oberpunkte"]), "archiviert": bool(p and p["archiviert"])}


def _phase(con, pid, phid):
    try:
        z = con.execute("SELECT * FROM phase WHERE id = ? AND projekt_id = ?", (int(phid), pid)).fetchone()
    except (TypeError, ValueError):
        z = None
    if z is None:
        raise ProjektFehler("Diesen Oberpunkt gibt es nicht.")
    return z


def _neu_nummerieren(con, pid, ids):
    for pos, i in enumerate(ids):
        con.execute("UPDATE phase SET pos = ? WHERE id = ?", (pos, i))


def _aufgaben_verschieben(con, von_id, nach_id):
    """Alle Taetigkeiten (auch verworfene) hinten an einen anderen Oberpunkt haengen. Rueckgabe: Anzahl."""
    start = con.execute("SELECT COALESCE(MAX(pos), -1) + 1 FROM aufgabe WHERE phase_id = ?", (nach_id,)).fetchone()[0]
    ids = [z[0] for z in con.execute("SELECT id FROM aufgabe WHERE phase_id = ? ORDER BY pos, id", (von_id,))]
    for i, aid in enumerate(ids):
        con.execute("UPDATE aufgabe SET phase_id = ?, pos = ? WHERE id = ?", (nach_id, start + i, aid))
    return len(ids)


def phasen_aendern(con, wer, pid, d, wer_art="lehrkraft"):
    """aktion: umbenennen (phase_id, name), neu (name), verschieben (phase_id, richtung -1/+1), entfernen (phase_id,
    ziel_id: wohin die Taetigkeiten wandern, Pflicht wenn welche da sind), standard (vollstaendige Handlung
    wiederherstellen: gleichnamige Oberpunkte behalten ihre Taetigkeiten, die uebrigen werden der Reihe nach umbenannt,
    ueberzaehlige gehen im Oberpunkt davor auf). Nur Lehrkraft: team_erlauben (wert true/false).
    wer_art 'team': nur, solange die Lehrkraft es fuer das Projekt erlaubt; im Verlauf steht dann das Team."""
    p = con.execute("SELECT * FROM projekt WHERE id = ?", (pid,)).fetchone()
    if p is None:
        raise ProjektFehler("Dieses Projekt gibt es nicht.")
    if p["archiviert"]:
        raise ProjektFehler("Das Projekt ist archiviert.")
    aktion = d.get("aktion")
    team = wer_art == "team"
    if team and aktion == "team_erlauben":
        raise ProjektFehler("Das kann nur die Lehrkraft einstellen.")
    if team and not p["team_oberpunkte"]:
        raise ProjektFehler("Die Lehrkraft hat das Ändern der Oberpunkte für euer Projekt gesperrt.")

    def ereignis(art, **daten):
        db.ereignis(con, pid, wer_art, wer, art, **daten)

    with db.transaktion(con):
        ids = [z[0] for z in con.execute("SELECT id FROM phase WHERE projekt_id = ? ORDER BY pos, id", (pid,))]
        if aktion == "team_erlauben":
            wert = bool(d.get("wert"))
            if wert != bool(p["team_oberpunkte"]):
                con.execute("UPDATE projekt SET team_oberpunkte = ? WHERE id = ?", (1 if wert else 0, pid))
                ereignis("oberpunkte_team", erlaubt=wert)
        elif aktion == "umbenennen":
            ph = _phase(con, pid, d.get("phase_id"))
            name = _text(d.get("name"), "einen Namen", MAX_PHASE)
            if name != ph["name"]:
                con.execute("UPDATE phase SET name = ? WHERE id = ?", (name, ph["id"]))
                ereignis("phase_umbenannt", phase_id=ph["id"], alt=ph["name"], name=name)
        elif aktion == "neu":
            name = _text(d.get("name"), "einen Namen", MAX_PHASE)
            if len(ids) >= 20:
                raise ProjektFehler("Mehr als 20 Oberpunkte gehen nicht.")
            phid = con.execute("INSERT INTO phase (projekt_id, pos, name) VALUES (?, ?, ?)", (pid, len(ids), name)).lastrowid
            ereignis("phase_neu", phase_id=phid, name=name)
        elif aktion == "verschieben":
            ph = _phase(con, pid, d.get("phase_id"))
            i = ids.index(ph["id"])
            j = i + (1 if d.get("richtung") == 1 else -1)
            if 0 <= j < len(ids):
                ids[i], ids[j] = ids[j], ids[i]
                _neu_nummerieren(con, pid, ids)
                ereignis("phase_verschoben", phase_id=ph["id"], name=ph["name"], pos=j + 1)
        elif aktion == "entfernen":
            ph = _phase(con, pid, d.get("phase_id"))
            if len(ids) == 1:
                raise ProjektFehler("Ein Projekt braucht mindestens einen Oberpunkt.")
            n = con.execute("SELECT COUNT(*) FROM aufgabe WHERE phase_id = ?", (ph["id"],)).fetchone()[0]
            ziel = None
            if n:
                if d.get("ziel_id") in (None, ""):
                    raise ProjektFehler("Bitte wählen, in welchen Oberpunkt die Tätigkeiten wandern.")
                ziel = _phase(con, pid, d.get("ziel_id"))
                if ziel["id"] == ph["id"]:
                    raise ProjektFehler("Bitte einen anderen Oberpunkt wählen.")
                _aufgaben_verschieben(con, ph["id"], ziel["id"])
            con.execute("DELETE FROM phase WHERE id = ?", (ph["id"],))
            ids.remove(ph["id"])
            _neu_nummerieren(con, pid, ids)
            ereignis("phase_entfernt", phase_id=ph["id"], name=ph["name"], anzahl=n,
                     ziel=ziel["name"] if ziel else None)
        elif aktion == "standard":
            std = standard_phasen(con)
            if not std:
                raise ProjektFehler("Die Standardvorlage fehlt.")
            alt = {z["id"]: z["name"] for z in con.execute("SELECT id, name FROM phase WHERE projekt_id = ?", (pid,))}
            zuordnung = {}   # Standardname -> Phase
            frei = list(ids)
            for name in std:   # gleichnamige zuerst
                treffer = next((i for i in frei if alt[i].strip().lower() == name.lower()), None)
                if treffer is not None:
                    zuordnung[name] = treffer
                    frei.remove(treffer)
            for name in std:   # dann der Reihe nach umbenennen, fehlende neu anlegen
                if name not in zuordnung:
                    if frei:
                        zuordnung[name] = frei.pop(0)
                    else:
                        zuordnung[name] = con.execute("INSERT INTO phase (projekt_id, pos, name) VALUES (?, 0, ?)", (pid, name)).lastrowid
            for i in frei:   # ueberzaehlige: Taetigkeiten in den Oberpunkt davor (in der bisherigen Reihenfolge)
                davor = [x for x in ids[:ids.index(i)] if x not in frei] or [zuordnung[std[0]]]
                _aufgaben_verschieben(con, i, davor[-1])
                con.execute("DELETE FROM phase WHERE id = ?", (i,))
            for name in std:
                con.execute("UPDATE phase SET name = ? WHERE id = ?", (name, zuordnung[name]))
            _neu_nummerieren(con, pid, [zuordnung[name] for name in std])
            ereignis("phasen_standard")
        else:
            raise ProjektFehler("Unbekannte Aktion.")
    return phasen_sicht(con, pid)


def _mitglieder(con, pid, nur_aktive=False):
    sql = "SELECT * FROM mitglied WHERE projekt_id = ?" + (" AND aktiv = 1" if nur_aktive else "") + " ORDER BY nachname, vorname"
    return [{"id": m["id"], "vorname": m["vorname"], "nachname": m["nachname"], "kuerzel": m["kuerzel"],
             "aktiv": bool(m["aktiv"])} for m in con.execute(sql, (pid,))]


def details(con, pid, ereignisse=50):
    z = con.execute("SELECT * FROM projekt WHERE id = ?", (pid,)).fetchone()
    if z is None:
        return None
    d = _kurz(con, z)
    d.update({
        "beschreibung": z["beschreibung"],
        "link_token": z["link_token"],
        "lehrkraft_ids": [r[0] for r in con.execute("SELECT lehrkraft_id FROM projekt_lehrkraft WHERE projekt_id = ?", (pid,))],
        "hauptbetreuung": z["hauptbetreuung"],
        # Lehrkraefte mit aktiver Projektzeit fuer die Klasse (Hinweis im Dialog, wenn die Hauptbetreuung keine hat)
        "mit_projektzeit": sorted({r["lehrkraft_id"] for r in con.execute("SELECT lehrkraft_id, klasse FROM projektzeit WHERE aktiv = 1")
                                   if r["klasse"].strip().lower() == z["klasse"].strip().lower()}),
        "team_passwort": z["team_passwort"] or "",
        "mitglieder": _mitglieder(con, pid),
        "phasen": _struktur(con, pid),
        "verlauf": [{"zeit": e["zeit"], "wer_art": e["wer_art"], "wer": e["wer"], "art": e["art"],
                     "daten": json.loads(e["daten"])}
                    for e in con.execute("SELECT * FROM ereignis WHERE projekt_id = ? ORDER BY id DESC LIMIT ?",
                                         (pid, ereignisse))],
    })
    return d


def aendern(con, wer, pid, felder):
    """Titel, Klasse, Schuljahr, Beschreibung, Zeitraum, betreuende Lehrkraefte, Hauptbetreuung, Tags und Testprojekt aendern.
    Danach werden kuenftige Buchungen geprueft (z. B. Termine bei einer Nebenbetreuung, wenn die Hauptbetreuung da ist)."""
    alt = con.execute("SELECT * FROM projekt WHERE id = ?", (pid,)).fetchone()
    if alt is None:
        raise ProjektFehler("Dieses Projekt gibt es nicht.")
    neu = {
        "titel": _text(felder.get("titel", alt["titel"]), "einen Projekttitel", laenge=80),
        "klasse": _text(felder.get("klasse", alt["klasse"]), "eine Klasse", laenge=30),
        "schuljahr": _text(felder.get("schuljahr", alt["schuljahr"]), "ein Schuljahr", laenge=9),
        "beschreibung": _text(felder.get("beschreibung", alt["beschreibung"]), "eine Beschreibung", pflicht=False, laenge=2000),
        "start": montag(felder.get("start", alt["start"])).isoformat(),
        "ende": montag(felder.get("ende", alt["ende"])).isoformat(),
    }
    if neu["ende"] < neu["start"]:
        raise ProjektFehler("Das Projektende liegt vor dem Start.")
    geaendert = {k: v for k, v in neu.items() if v != alt[k]}
    neue_tags = tags_pruefen(con, felder["tags"]) if "tags" in felder else None
    neu_betreuung = set()
    with db.transaktion(con):
        if neue_tags is not None and neue_tags != tags(con, pid):
            _tags_setzen(con, pid, neue_tags)
            db.ereignis(con, pid, "lehrkraft", wer, "tags_geaendert", tags=neue_tags)
        if "test" in felder and bool(felder["test"]) != bool(alt["test"]):
            con.execute("UPDATE projekt SET test = ? WHERE id = ?", (1 if felder["test"] else 0, pid))
            db.ereignis(con, pid, "lehrkraft", wer, "test_geaendert", test=bool(felder["test"]))
        if geaendert:
            con.execute("UPDATE projekt SET %s WHERE id = ?" % ", ".join("%s = ?" % k for k in geaendert),
                        list(geaendert.values()) + [pid])
            db.ereignis(con, pid, "lehrkraft", wer, "projekt_geaendert", **geaendert)
        if "lehrkraefte" in felder:
            ids = sorted({int(i) for i in felder["lehrkraefte"] or []})
            if not ids:
                raise ProjektFehler("Mindestens eine Lehrkraft muss das Projekt betreuen.")
            bisher = sorted(r[0] for r in con.execute("SELECT lehrkraft_id FROM projekt_lehrkraft WHERE projekt_id = ?", (pid,)))
            if ids != bisher:
                if len(ids) != con.execute("SELECT COUNT(*) FROM lehrkraft WHERE id IN (%s)" % ",".join("?" * len(ids)),
                                           ids).fetchone()[0]:
                    raise ProjektFehler("Unbekannte Lehrkraft.")
                con.execute("DELETE FROM projekt_lehrkraft WHERE projekt_id = ?", (pid,))
                con.executemany("INSERT INTO projekt_lehrkraft (projekt_id, lehrkraft_id) VALUES (?, ?)",
                                [(pid, i) for i in ids])
                kuerzel = [r[0] for r in con.execute("SELECT kuerzel FROM lehrkraft WHERE id IN (%s) ORDER BY kuerzel"
                                                     % ",".join("?" * len(ids)), ids)]
                db.ereignis(con, pid, "lehrkraft", wer, "lehrkraefte_geaendert", lehrkraefte=kuerzel)
                neu_betreuung.add("lehrkraefte_geaendert")
        ids = [r[0] for r in con.execute("SELECT lehrkraft_id FROM projekt_lehrkraft WHERE projekt_id = ?", (pid,))]
        haupt = _haupt_pruefen(felder["hauptbetreuung"], ids) if "hauptbetreuung" in felder else alt["hauptbetreuung"]
        if haupt not in ids:   # wer das Projekt nicht mehr betreut, ist auch nicht mehr Hauptbetreuung
            haupt = None
        if haupt != alt["hauptbetreuung"]:
            con.execute("UPDATE projekt SET hauptbetreuung = ? WHERE id = ?", (haupt, pid))
            k = con.execute("SELECT kuerzel FROM lehrkraft WHERE id = ?", (haupt,)).fetchone() if haupt else None
            db.ereignis(con, pid, "lehrkraft", wer, "hauptbetreuung_geaendert", kuerzel=k[0] if k else None)
        if haupt != alt["hauptbetreuung"] or "lehrkraefte_geaendert" in neu_betreuung:
            from . import termine   # hier, weil termine die Projekte braucht
            termine._buchungen_pruefen(con, wer)


def _schon_da(con, pid, vorname, nachname, ohne=None):
    z = con.execute("SELECT 1 FROM mitglied WHERE projekt_id = ? AND aktiv = 1 AND id != ? AND LOWER(vorname) = LOWER(?) "
                    "AND LOWER(nachname) = LOWER(?)", (pid, ohne or -1, vorname, nachname)).fetchone()
    if z:
        raise ProjektFehler("%s %s ist schon im Team eingetragen." % (vorname, nachname))


def mitglied_anlegen(con, wer, pid, vorname, nachname, wer_art="lehrkraft"):
    return mitglieder_anlegen(con, wer, pid, [{"vorname": vorname, "nachname": nachname}], wer_art)[0]


def mitglieder_anlegen(con, wer, pid, leute, wer_art="lehrkraft"):
    """Traegt Teammitglieder ein (alle oder keines). Das Team traegt sich ueber seinen Link selbst ein (wer_art team)."""
    leute = [_mitglied_pruefen(m) for m in leute or []]
    if not leute:
        raise ProjektFehler("Bitte mindestens einen Namen eintragen.")
    if len({(v.lower(), n.lower()) for v, n in leute}) < len(leute):
        raise ProjektFehler("Ein Name steht doppelt in der Liste.")
    ids = []
    with db.transaktion(con):
        for vorname, nachname in leute:
            _schon_da(con, pid, vorname, nachname)
            kuerzel = _kuerzel(con, pid, vorname, nachname)
            ids.append(con.execute("INSERT INTO mitglied (projekt_id, vorname, nachname, kuerzel) VALUES (?, ?, ?, ?)",
                                   (pid, vorname, nachname, kuerzel)).lastrowid)
            db.ereignis(con, pid, wer_art, wer, "mitglied_angelegt", name="%s %s" % (vorname, nachname), kuerzel=kuerzel)
    return ids


def mitglied_aendern(con, wer, pid, mid, felder, wer_art="lehrkraft"):
    """Name korrigieren, aktiv/inaktiv setzen. Das Team darf nur Schreibweisen korrigieren; austragen kann nur die Lehrkraft."""
    alt = con.execute("SELECT * FROM mitglied WHERE id = ? AND projekt_id = ?", (mid, pid)).fetchone()
    if alt is None or (wer_art == "team" and not alt["aktiv"]):
        raise ProjektFehler("Dieses Teammitglied gibt es nicht.")
    vorname, nachname = _mitglied_pruefen({"vorname": felder.get("vorname", alt["vorname"]),
                                           "nachname": felder.get("nachname", alt["nachname"])})
    aktiv = bool(alt["aktiv"]) if wer_art == "team" else bool(felder.get("aktiv", bool(alt["aktiv"])))
    if aktiv:
        _schon_da(con, pid, vorname, nachname, ohne=mid)
    with db.transaktion(con):
        kuerzel = alt["kuerzel"]
        if (vorname, nachname) != (alt["vorname"], alt["nachname"]):
            kuerzel = _kuerzel(con, pid, vorname, nachname, ohne=mid)
        con.execute("UPDATE mitglied SET vorname = ?, nachname = ?, kuerzel = ?, aktiv = ? WHERE id = ?",
                    (vorname, nachname, kuerzel, 1 if aktiv else 0, mid))
        db.ereignis(con, pid, wer_art, wer, "mitglied_geaendert", name="%s %s" % (vorname, nachname),
                    kuerzel=kuerzel, aktiv=aktiv)


def link_erneuern(con, wer, pid):
    with db.transaktion(con):
        token = neuer_token()
        con.execute("UPDATE projekt SET link_token = ? WHERE id = ?", (token, pid))
        db.ereignis(con, pid, "lehrkraft", wer, "link_erneuert")
    return token


def archivieren(con, wer, pid, archiviert):
    with db.transaktion(con):
        con.execute("UPDATE projekt SET archiviert = ? WHERE id = ?", (1 if archiviert else 0, pid))
        db.ereignis(con, pid, "lehrkraft", wer, "archiviert" if archiviert else "reaktiviert")


def archivieren_schuljahr(con, konto, schuljahr):
    """Alle laufenden Projekte eines Schuljahres archivieren, die die Lehrkraft betreut. Rueckgabe: Anzahl."""
    ids = [z[0] for z in con.execute("SELECT p.id FROM projekt p JOIN projekt_lehrkraft pl ON pl.projekt_id = p.id "
                                     "WHERE pl.lehrkraft_id = ? AND p.schuljahr = ? AND p.archiviert = 0", (konto["id"], schuljahr))]
    for pid in ids:
        archivieren(con, konto["kuerzel"], pid, True)
    return len(ids)


def team_sicht(con, token):
    """Was das Team ueber seinen Link sieht. None, wenn der Link unbekannt oder das Projekt archiviert ist."""
    if not TOKEN.fullmatch(token or ""):
        return None
    z = con.execute("SELECT * FROM projekt WHERE link_token = ? AND archiviert = 0", (token,)).fetchone()
    if z is None:
        return None
    lk = [{"kuerzel": r[0].upper(), "name": r[1]} for r in con.execute(
        "SELECT l.kuerzel, l.name FROM projekt_lehrkraft pl JOIN lehrkraft l ON l.id = pl.lehrkraft_id "
        "WHERE pl.projekt_id = ? ORDER BY l.name", (z["id"],))]
    return {"titel": z["titel"], "klasse": z["klasse"], "schuljahr": z["schuljahr"], "beschreibung": z["beschreibung"],
            "start": z["start"], "ende": z["ende"], "lehrkraefte": lk, "mit_passwort": bool(z["team_passwort"]),
            "mitglieder": _mitglieder(con, z["id"], nur_aktive=True), "phasen": _struktur(con, z["id"])}
