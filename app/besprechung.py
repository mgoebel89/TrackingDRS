"""Besprechungen: Vorbereitung durch das Team, Kurzzusammenfassung (ohne KI aus den Daten), Lehrernotizen, Ergebnis
(Absprachen, Auftraege mit Frist, Meilensteine) und Abschliessen mit Protokoll.

Eine Besprechung gehoert zu einem Projekt und einer Woche. Aktuell ist die frueheste Woche mit gebuchtem Termin (ab vor
sechs Tagen), deren Besprechung noch nicht abgeschlossen ist; ohne Buchung die laufende Woche (Wochen, in denen die
Besprechung ausfaellt, werden uebersprungen: was das Team dann eintraegt, gehoert in die naechste). Die Zeile entsteht beim
ersten Eintrag. Eintraege (Post-its) haengen am Projekt: offene Auftraege, Fragen und Ideen wandern so von selbst in die
naechste Besprechung. Lehrernotizen sieht das Team nie, auch nicht im Protokoll. Nichts wird geloescht, nur verworfen.

Online-Besprechungen (0.27.0) legt die Lehrkraft zusaetzlich an, auch ausserhalb der Projekttage. Ihr Schluessel steht statt
der Woche in besprechung.woche ('JJJJ-MM-TTTHH:MM'). Sie zaehlen wie gebuchte Termine: aktuell ist der frueheste Termin
(gebucht oder online), dessen Besprechung offen ist. Geordnet wird nach dem tatsaechlichen Zeitpunkt (zeitpunkt()).
"""
import datetime
import json

from . import cockpit, db, md, sheet, termine
from .projekte import ProjektFehler, montag

TAG = datetime.timedelta(days=1)
MAX_TEXT = 500
MAX_LANG = 4000
TEAM_ARTEN = ("frage", "thema", "idee")
LEHRKRAFT_ARTEN = ("frage", "thema", "idee", "auftrag", "absprache")


def _heute():
    return datetime.date.fromisoformat(db.jetzt()[:10])


def _projekt(con, pid):
    p = con.execute("SELECT * FROM projekt WHERE id = ?", (pid,)).fetchone()
    if p is None:
        raise ProjektFehler("Dieses Projekt gibt es nicht.")
    return p


def _text(wert, feld, laenge=MAX_TEXT, pflicht=True):
    wert = (wert or "").strip()
    if pflicht and not wert:
        raise ProjektFehler("Bitte %s angeben." % feld)
    if len(wert) > laenge:
        raise ProjektFehler("Der Text ist zu lang (höchstens %d Zeichen)." % laenge)
    return wert


def _zeile(con, pid, woche):
    return con.execute("SELECT * FROM besprechung WHERE projekt_id = ? AND woche = ?", (pid, woche)).fetchone()


def _anlegen(con, pid, woche):
    """Zeile der Besprechung holen oder anlegen (in der Transaktion des Aufrufers)."""
    con.execute("INSERT OR IGNORE INTO besprechung (projekt_id, woche) VALUES (?, ?)", (pid, woche))
    return _zeile(con, pid, woche)


def _wieder_offen(con, pid):
    """Die abgeschlossene Besprechung, die eine Lehrkraft gerade nachtraeglich bearbeitet (hoechstens eine je Projekt)."""
    return con.execute("SELECT * FROM besprechung WHERE projekt_id = ? AND wieder_offen IS NOT NULL", (pid,)).fetchone()


def gesperrt(z):
    """Abgeschlossen und nicht wieder aufgenommen: dann ist an dieser Besprechung nichts mehr zu aendern."""
    return z is not None and bool(z["abgeschlossen"]) and not z["wieder_offen"]


def aktuelle_woche(con, pid, lehrkraft=True):
    """Die Woche der Besprechung, die gerade dran ist. Hat die Lehrkraft eine abgeschlossene wieder aufgenommen, ist es fuer
    sie diese; das Team bleibt bei der naechsten (es sieht bis zum erneuten Abschliessen das bisherige Protokoll)."""
    if lehrkraft:
        z = _wieder_offen(con, pid)
        if z is not None:
            return z["woche"]
    heute = _heute()
    ab = (heute - 6 * TAG).isoformat()
    kandidaten = [(b["datum"] + "T" + b["uhrzeit"], b["woche"]) for b in con.execute(
        "SELECT datum, uhrzeit, woche FROM buchung WHERE projekt_id = ? AND aktiv = 1 AND datum >= ?", (pid, ab))]
    kandidaten += [(s["schluessel"], s["schluessel"]) for s in termine.sondertermine(con, pid, ab)]   # online (0.27.0)
    for _zp, woche in sorted(kandidaten):
        z = _zeile(con, pid, woche)
        if z is None or not z["abgeschlossen"]:
            return woche
    diese = montag(heute)
    z = _zeile(con, pid, diese.isoformat())
    woche = diese if z is None or not z["abgeschlossen"] else diese + 7 * TAG
    # Wochen ohne Besprechung ueberspringen: was das Team dann eintraegt, gehoert in die naechste Besprechung
    p = _projekt(con, pid)
    if termine.woche_ohne_besprechung(con, p, woche):
        for _ in range(10):   # zur naechsten Woche, in der es eine Besprechung gibt (Wochen ohne Projekttag zaehlen nicht)
            woche += 7 * TAG
            if any(not t["ohne_besprechung"] for t in termine.projekt_tage(con, p, woche, woche + 6 * TAG)):
                break
    return woche.isoformat()


def schluessel_von(con, pid, wert):
    """Der Schluessel der Besprechung, die die Oberflaeche zeigt: eine Woche (auf den Montag gebracht) oder eine
    Online-Besprechung, die es noch gibt (aktiv oder schon mit Besprechung)."""
    if not termine.ist_sonder(wert):
        return montag(wert).isoformat()
    s = termine.sonder_schluessel(termine._datum(wert).isoformat(), termine._uhrzeit(str(wert)[11:16]))
    if termine.sondertermin_zu(con, pid, s) is None and _zeile(con, pid, s) is None:
        raise ProjektFehler("Diese Online-Besprechung gibt es nicht mehr. Bitte die Seite neu laden.")
    return s


def zeitpunkt(con, pid, woche, z=None):
    """Wann eine Besprechung ist oder war, zum Ordnen: der Online-Termin; sonst der gebuchte Termin der Woche; sonst der
    Abschluss, wenn er in die Woche faellt; sonst das Ende der Woche. Wochen bleiben so untereinander in ihrer Reihenfolge."""
    if termine.ist_sonder(woche):
        return woche
    b = con.execute("SELECT datum, uhrzeit FROM buchung WHERE projekt_id = ? AND woche = ? AND aktiv = 1", (pid, woche)).fetchone()
    if b is not None:
        return b["datum"] + "T" + b["uhrzeit"]
    ende = (montag(woche) + 6 * TAG).isoformat()
    z = z if z is not None else _zeile(con, pid, woche)
    if z is not None and z["abgeschlossen"] and woche <= z["abgeschlossen"][:10] <= ende:
        return z["abgeschlossen"][:16]
    return ende + "T23:59"


def _abgeschlossene(con, pid):
    """Die abgeschlossenen Besprechungen mit ihrem Zeitpunkt, die neueste zuerst."""
    zeilen = con.execute("SELECT * FROM besprechung WHERE projekt_id = ? AND abgeschlossen IS NOT NULL", (pid,)).fetchall()
    return sorted(((zeitpunkt(con, pid, z["woche"], z), z) for z in zeilen), key=lambda x: (x[0], x[1]["woche"]), reverse=True)


def _termin(con, pid, woche):
    if termine.ist_sonder(woche):   # Online-Besprechung: Tag, Uhrzeit und Link
        s = termine.sondertermin_zu(con, pid, woche)
        return {"datum": woche[:10], "uhrzeit": woche[11:16], "online": True, "link": s["link"] if s else ""}
    b = con.execute("SELECT datum, uhrzeit FROM buchung WHERE projekt_id = ? AND woche = ? AND aktiv = 1", (pid, woche)).fetchone()
    return {"datum": b["datum"], "uhrzeit": b["uhrzeit"]} if b else None


def _kuerzel(con, pid):
    return {m["id"]: m["kuerzel"] for m in con.execute("SELECT id, kuerzel FROM mitglied WHERE projekt_id = ?", (pid,))}


def _eintrag(e, kuerzel):
    heute = _heute().isoformat()
    return {"id": e["id"], "art": e["art"], "text": e["text"], "frist": e["frist"], "erledigt": e["erledigt"],
            "verantwortlich": kuerzel.get(e["verantwortlich_id"]), "verantwortlich_id": e["verantwortlich_id"],
            "ueberfaellig": e["art"] == "auftrag" and not e["erledigt"] and bool(e["frist"]) and e["frist"] < heute,
            "erstellt": e["erstellt"], "wer_art": e["wer_art"], "wer": e["wer"], "besprechung_id": e["besprechung_id"],
            "bild": e["bild"]}


def _seit(con, pid, woche):
    """Zeitpunkt der letzten abgeschlossenen Besprechung vor dieser (sonst Projektbeginn)."""
    zp = zeitpunkt(con, pid, woche)
    z = max((x["abgeschlossen"] for t, x in _abgeschlossene(con, pid) if x["woche"] != woche and t < zp), default=None)
    return z or _projekt(con, pid)["erstellt"]


# --- Kurzzusammenfassung ---

def _probleme(con, pid, diese, kuerzel):
    liste = []
    for a in con.execute("SELECT * FROM aufgabe WHERE projekt_id = ? AND verworfen = 0 AND erledigt IS NULL ORDER BY pos, id", (pid,)):
        z = con.execute("SELECT woche, ampel FROM zelle WHERE aufgabe_id = ? AND ampel IS NOT NULL AND woche <= ? ORDER BY woche DESC",
                        (a["id"], diese)).fetchall()
        if not z or z[0]["ampel"] not in ("y", "r"):
            continue
        seit = z[0]["woche"]
        for x in z[1:]:
            if x["ampel"] not in ("y", "r"):
                break
            seit = x["woche"]
        pr = con.execute("SELECT * FROM problem WHERE aufgabe_id = ? ORDER BY id DESC LIMIT 1", (a["id"],)).fetchone()
        liste.append({"aufgabe": a["titel"], "aufgabe_id": a["id"], "ampel": z[0]["ampel"], "seit": seit,
                      "verantwortlich_id": pr["verantwortlich_id"] if pr else None, "geaendert_von": pr["wer"] if pr and pr["wer_art"] == "lehrkraft" else None,
                      "problem": pr["problem"] if pr else "", "massnahme": pr["massnahme"] if pr else "",
                      "verantwortlich": kuerzel.get(pr["verantwortlich_id"]) if pr else None})
    return liste


def _basisplan(con, pid):
    v = con.execute("SELECT daten FROM version WHERE projekt_id = ? AND art = 'basisplan' AND aktiv = 1", (pid,)).fetchone()
    if v is None:
        return None
    basis, jetzt = json.loads(v["daten"])["aufgaben"], sheet.momentaufnahme(con, pid)["aufgaben"]
    spaeter = sum(1 for i, a in jetzt.items() if i in basis and a["ende"] and basis[i]["ende"] and a["ende"] > basis[i]["ende"])
    frueher = sum(1 for i, a in jetzt.items() if i in basis and a["ende"] and basis[i]["ende"] and a["ende"] < basis[i]["ende"])
    neu = sum(1 for i, a in jetzt.items() if i not in basis and not a["verworfen"])
    weg = sum(1 for i, a in jetzt.items() if a["verworfen"] and not (i in basis and basis[i]["verworfen"]))
    teile = []
    if spaeter:
        teile.append("%d Endtermin%s später" % (spaeter, "" if spaeter == 1 else "e"))
    if frueher:
        teile.append("%d Endtermin%s früher" % (frueher, "" if frueher == 1 else "e"))
    if neu:
        teile.append("%d Tätigkeit%s neu" % (neu, "" if neu == 1 else "en"))
    if weg:
        teile.append("%d verworfen" % weg)
    return ", ".join(teile) if teile else "wie im Basisplan"


def zusammenfassung(con, pid, woche):
    """Die Kurzzusammenfassung fuer die Besprechung einer Woche, berechnet aus den Daten."""
    p = _projekt(con, pid)
    heute = _heute()
    diese = montag(heute).isoformat()
    seit = _seit(con, pid, woche)
    kuerzel = _kuerzel(con, pid)
    gesamt = cockpit.gesamt_je_woche(con, pid)
    bisher = sorted(w for w in gesamt if w <= diese)
    zp = zeitpunkt(con, pid, woche)
    frueher = []   # Wochen der letzten vier Besprechungen davor (fuer den Ampelverlauf; online zaehlt mit ihrer Woche)
    for t, x in _abgeschlossene(con, pid):
        w = montag(x["woche"]).isoformat()
        if x["woche"] != woche and t < zp and w not in frueher and len(frueher) < 4:
            frueher.append(w)
    z = _zeile(con, pid, woche)
    ms = con.execute("SELECT * FROM meilenstein WHERE projekt_id = ? AND verworfen = 0 AND woche >= ? ORDER BY woche, id LIMIT 1",
                     (pid, diese)).fetchone()
    ausblick = None
    if ms:
        wochen = termine.projektwochen(con, p)
        n = len([w for w in wochen if diese <= w <= ms["woche"]]) if wochen is not None else \
            (datetime.date.fromisoformat(ms["woche"]) - montag(heute)).days // 7 + 1
        ausblick = {"titel": ms["titel"], "woche": ms["woche"], "projektwochen": n}
    auftraege = [_eintrag(e, kuerzel) for e in con.execute(
        "SELECT * FROM eintrag WHERE projekt_id = ? AND art = 'auftrag' AND verworfen = 0 AND (erledigt IS NULL OR erledigt > ?) "
        "ORDER BY erledigt IS NOT NULL, frist, id", (pid, seit))]
    return {
        "seit": seit,
        "ampel": {"woche": bisher[-1], "ampel": gesamt[bisher[-1]]} if bisher else None,
        "verlauf": [{"woche": w, "ampel": gesamt.get(w)} for w in reversed(frueher)],
        "probleme": _probleme(con, pid, diese, kuerzel),
        "auftraege": auftraege,
        "vorbereitung": z["vorbereitung"] if z else "", "vorbereitet": z["vorbereitet"] if z else None,
        "fragen": [_eintrag(e, kuerzel) for e in con.execute(
            "SELECT * FROM eintrag WHERE projekt_id = ? AND art IN ('frage', 'thema', 'idee') AND verworfen = 0 AND erledigt IS NULL "
            "ORDER BY id", (pid,))],
        "ausblick": ausblick,
        "basisplan": _basisplan(con, pid),
    }


# --- Lesen ---

def _protokolle(con, pid, lehrkraft, ohne_offene=False):
    """Die abgeschlossenen Besprechungen, neueste zuerst. Eine wieder aufgenommene steht mit ihrem bisherigen Protokoll
    darin (fuers Team und den Bericht); die Lehrkraft, die sie gerade bearbeitet, bekommt sie mit ohne_offene=True nicht."""
    liste = []
    zeilen = [z for _t, z in _abgeschlossene(con, pid)]
    offen = any(z["wieder_offen"] for z in zeilen)
    for i, z in enumerate(zeilen):
        if ohne_offene and z["wieder_offen"]:
            continue
        p = json.loads(z["protokoll"] or "{}")
        p.update({"id": z["id"], "woche": z["woche"], "abgeschlossen": z["abgeschlossen"], "von": z["abgeschlossen_von"],
                  "tafel": bool(p.get("tafel") and (p["tafel"]["striche"] or p["tafel"]["positionen"]))})   # Tafel einzeln laden
        if lehrkraft:
            p["notizen"] = z["notizen"]
            p["aufnehmbar"] = i == 0 and not offen   # nur die letzte, und nur eine zur Zeit
        else:
            p.pop("zusammenfassung", None)
        liste.append(p)
    return liste


def lesen(con, pid, lehrkraft=False):
    """Aktuelle Besprechung mit offenen Eintraegen und den Protokollen. Die Lehrkraft bekommt dazu Kurzzusammenfassung,
    Lehrernotizen und die Ergebnisse dieser Besprechung."""
    woche = aktuelle_woche(con, pid, lehrkraft)
    z = _zeile(con, pid, woche)
    kuerzel = _kuerzel(con, pid)
    seit = _seit(con, pid, woche)
    offen = [dict(_eintrag(e, kuerzel), aenderbar=lehrkraft or team_darf_aendern(con, e), abhakbar=lehrkraft or team_darf_haken(con, e))
             for e in con.execute(
        "SELECT * FROM eintrag WHERE projekt_id = ? AND verworfen = 0 AND art IN ('frage', 'thema', 'idee', 'auftrag') "
        "AND (erledigt IS NULL OR erledigt > ?) ORDER BY art, id", (pid, seit))]
    d = {
        "woche": woche, "termin": _termin(con, pid, woche),
        "vorbereitung": z["vorbereitung"] if z else "", "vorbereitet": z["vorbereitet"] if z else None,
        "eintraege": offen,
        "mitglieder": [{"id": m["id"], "kuerzel": m["kuerzel"], "name": m["vorname"] + " " + m["nachname"]}
                       for m in con.execute("SELECT * FROM mitglied WHERE projekt_id = ? AND aktiv = 1 ORDER BY nachname", (pid,))],
        "protokolle": _protokolle(con, pid, lehrkraft, ohne_offene=lehrkraft),
        "projektwochen": termine.projektwochen(con, _projekt(con, pid)),
        "projekt_titel": _projekt(con, pid)["titel"],   # fuer Dateinamen (PDF, Bild)
    }
    anreichern(con, pid, offen)
    diese = montag(_heute()).isoformat()
    grund = termine.woche_ohne_besprechung(con, _projekt(con, pid), diese) if woche != diese else None
    if grund:
        d["ohne_besprechung"] = {"woche": diese, "grund": grund}
    if lehrkraft:
        d["zusammenfassung"] = zusammenfassung(con, pid, woche)
        d["notizen"] = z["notizen"] if z else ""
        if z is not None and z["wieder_offen"]:
            # nachtraeglich: die Kurzzusammenfassung so, wie sie in der Besprechung war; nur die offenen Fragen sind aktuell
            alt = json.loads(z["protokoll"] or "{}").get("zusammenfassung")
            if alt:
                alt["fragen"] = d["zusammenfassung"]["fragen"]
                d["zusammenfassung"] = dict(alt, eingefroren=z["abgeschlossen"])
            d["wieder_offen"] = {"seit": z["wieder_offen"], "abgeschlossen": z["abgeschlossen"], "von": z["abgeschlossen_von"]}
        d["ergebnis"] = [_eintrag(e, kuerzel) for e in con.execute(
            "SELECT * FROM eintrag WHERE besprechung_id = ? AND art IN ('absprache', 'auftrag', 'meilenstein') AND verworfen = 0 "
            "ORDER BY id", (z["id"],))] if z else []
        zf = d["zusammenfassung"]
        anreichern(con, pid, list(zf.get("fragen") or []) + list(zf.get("auftraege") or []) + d["ergebnis"],
                   [p for p in zf.get("probleme") or [] if p.get("aufgabe_id")])
    return d


# --- Antworten und Anfragen am Post-it (0.25.0) ---

def antworten(con, pid):
    """Antworten der Lehrkraefte an Post-its: {"e<eintrag_id>" | "a<aufgabe_id>": [{wer, text, zeit}]}, je Lehrkraft die
    juengste (zurueckgenommene = leerer Text fehlen), nach Zeit."""
    neueste = {}
    for r in con.execute("SELECT * FROM postit_antwort WHERE projekt_id = ? ORDER BY id", (pid,)):
        ziel = "e%d" % r["eintrag_id"] if r["eintrag_id"] else "a%d" % r["aufgabe_id"]
        neueste[(ziel, r["wer"])] = r
    aus = {}
    for (ziel, wer), r in neueste.items():
        if r["text"]:
            aus.setdefault(ziel, []).append({"wer": wer.upper(), "text": r["text"], "zeit": r["zeit"]})
    for liste in aus.values():
        liste.sort(key=lambda x: x["zeit"])
    return aus


def anreichern(con, pid, eintraege=(), probleme=()):
    """Antworten und Vorgang (Status-Plakette) an Eintraege und Probleme haengen. Bei Problemen zaehlt nur, was seit
    Beginn des Problems (Woche 'seit') geschrieben oder gefragt wurde."""
    from . import anfragen   # hier, weil anfragen seinerseits besprechung braucht
    antw, anf = antworten(con, pid), anfragen.postit_anfragen(con, pid)
    for e in eintraege:
        e["antworten"] = antw.get("e%d" % e["id"], [])
        e["anfrage"] = anf.get("e%d" % e["id"])
    for p in probleme:
        k = "a%s" % p.get("aufgabe_id")
        p["antworten"] = [x for x in antw.get(k, []) if x["zeit"][:10] >= p["seit"]]
        a = anf.get(k)
        p["anfrage"] = a if a and a["erstellt"][:10] >= p["seit"] else None


# --- Aendern ---

def team_darf_aendern(con, e):
    """Das Team aendert seine eigenen offenen Fragen, Themen und Ideen, bis die Besprechung, zu der sie gehoeren, vorbei ist."""
    if e["wer_art"] != "team" or e["art"] not in TEAM_ARTEN or e["erledigt"] or e["verworfen"]:
        return False
    b = con.execute("SELECT abgeschlossen FROM besprechung WHERE id = ?", (e["besprechung_id"],)).fetchone()
    return b is None or not b["abgeschlossen"]


def team_darf_haken(con, e):
    """Punkte einer Abhakliste hakt das Team in Auftraegen und in dem ab, was es selbst noch aendern darf."""
    return (e["art"] == "auftrag" and not e["verworfen"]) or team_darf_aendern(con, e)


def _meilenstein_id(con, pid, e):
    """Meilenstein im Sheet zu einem Meilenstein-Eintrag; vor 0.24.0 ohne Verweis: gleicher Titel und gleiche Woche."""
    if e["meilenstein_id"]:
        return e["meilenstein_id"]
    m = con.execute("SELECT id FROM meilenstein WHERE projekt_id = ? AND titel = ? AND woche = ? AND verworfen = 0 "
                    "ORDER BY ABS(julianday(erstellt) - julianday(?)) LIMIT 1", (pid, e["text"], e["frist"], e["erstellt"])).fetchone()
    return m["id"] if m else None


def _eintrag_aendern(con, pid, wer_art, wer, lehrkraft, d):
    """Text eines Post-its aendern; bei Auftraegen dazu Frist und Verantwortlich (nur Lehrkraft), bei Meilensteinen den
    Titel auch im Sheet. Laeuft in der Transaktion von aendern(); der alte Stand steht im Ereignis (Verlauf)."""
    e = _eintrag_holen(con, pid, d.get("eintrag_id"))
    if e["verworfen"]:
        raise ProjektFehler("Dieser Eintrag ist verworfen.")
    if not lehrkraft and not team_darf_aendern(con, e):
        raise ProjektFehler("Ändern könnt ihr nur eure eigenen offenen Fragen, Themen und Ideen, bis die Besprechung war.")
    if e["art"] == "meilenstein":
        text = md.klartext(_text(d.get("text"), "einen Namen für den Meilenstein", MAX_TEXT))
        text = _text(text, "einen Namen für den Meilenstein", 120)
    else:
        text = _text(d.get("text"), "einen Text", MAX_TEXT)
    frist, mid = e["frist"], e["verantwortlich_id"]
    if e["art"] == "auftrag" and lehrkraft:
        if "frist" in d:
            frist = _frist(d.get("frist"))
            if not frist:
                raise ProjektFehler("Ein Auftrag braucht eine Frist.")
        if "verantwortlich_id" in d:
            try:
                mid = int(d["verantwortlich_id"]) if d.get("verantwortlich_id") else None
            except (TypeError, ValueError):
                raise ProjektFehler("Dieses Teammitglied gibt es nicht.")
            if mid is not None and not con.execute("SELECT 1 FROM mitglied WHERE id = ? AND projekt_id = ? AND aktiv = 1",
                                                    (mid, pid)).fetchone():
                raise ProjektFehler("Dieses Teammitglied gibt es nicht.")
    if (text, frist, mid) == (e["text"], e["frist"], e["verantwortlich_id"]):
        return {}
    con.execute("UPDATE eintrag SET text = ?, frist = ?, verantwortlich_id = ? WHERE id = ?", (text, frist, mid, e["id"]))
    if e["art"] == "meilenstein" and text != e["text"]:
        ms = _meilenstein_id(con, pid, e)
        if ms:
            if not e["meilenstein_id"]:
                con.execute("UPDATE eintrag SET meilenstein_id = ? WHERE id = ?", (ms, e["id"]))
            sheet.meilenstein_umbenennen(con, pid, ms, text, wer_art, wer)
    kuerzel = _kuerzel(con, pid)
    daten = {"eintrag_id": e["id"], "eintragsart": e["art"], "text": text, "text_alt": e["text"]}
    if frist != e["frist"]:
        daten.update(frist=frist, frist_alt=e["frist"])
    if mid != e["verantwortlich_id"]:
        daten.update(verantwortlich=kuerzel.get(mid), verantwortlich_alt=kuerzel.get(e["verantwortlich_id"]))
    db.ereignis(con, pid, wer_art, wer, "eintrag_geaendert", **daten)
    return {}


def _eintrag_holen(con, pid, eid):
    try:
        e = con.execute("SELECT * FROM eintrag WHERE id = ? AND projekt_id = ?", (int(eid), pid)).fetchone()
    except (TypeError, ValueError):
        e = None
    if e is None:
        raise ProjektFehler("Diesen Eintrag gibt es nicht.")
    return e


def _frist(wert):
    if not wert:
        return None
    try:
        return datetime.date.fromisoformat(str(wert)[:10]).isoformat()
    except ValueError:
        raise ProjektFehler("Bitte eine gültige Frist angeben.")


def aendern(con, pid, wer_art, wer, d):
    """Eine Aktion (d['aktion']) auf der aktuellen Besprechung. wer_art: 'team' oder 'lehrkraft'."""
    p = _projekt(con, pid)
    if p["archiviert"]:
        raise ProjektFehler("Das Projekt ist archiviert.")
    lehrkraft = wer_art == "lehrkraft"
    aktion = d.get("aktion")
    # die Oberflaeche schickt die Woche mit, die sie zeigt: so landet nichts (z. B. ein doppeltes Abschliessen)
    # still in der naechsten Besprechung
    woche = schluessel_von(con, pid, d["woche"]) if d.get("woche") else aktuelle_woche(con, pid, lehrkraft)
    z = _zeile(con, pid, woche)
    if gesperrt(z) and aktion in ("vorbereitung", "eintrag_neu", "meilenstein", "abschliessen"):
        raise ProjektFehler("Diese Besprechung ist schon abgeschlossen. Bitte die Seite neu laden.")
    if z is not None and z["wieder_offen"] and not lehrkraft and aktion in ("vorbereitung", "eintrag_neu"):
        # das Team arbeitet schon fuer die naechste Besprechung; die Oberflaeche schickt deren Woche mit
        raise ProjektFehler("Diese Besprechung ist schon abgeschlossen. Bitte die Seite neu laden.")
    jetzt = db.jetzt()

    if aktion == "wieder_aufnehmen":
        if not lehrkraft:
            raise ProjektFehler("Eine Besprechung wieder aufnehmen kann nur die Lehrkraft.")
        with db.transaktion(con):
            reihe = _abgeschlossene(con, pid)
            letzte = reihe[0][1] if reihe else None
            if letzte is None or str(letzte["id"]) != str(d.get("besprechung_id")):
                raise ProjektFehler("Wieder aufnehmen lässt sich nur die zuletzt abgeschlossene Besprechung.")
            if _wieder_offen(con, pid) is not None:
                raise ProjektFehler("Diese Besprechung ist schon wieder aufgenommen.")
            con.execute("UPDATE besprechung SET wieder_offen = ? WHERE id = ?", (jetzt, letzte["id"]))
            db.ereignis(con, pid, wer_art, wer, "besprechung_wieder_aufgenommen", woche=letzte["woche"])
        return {"woche": letzte["woche"]}

    if aktion == "meilenstein":   # ueber das Tracking-Sheet (eigene Transaktion), dazu ein Eintrag fuers Protokoll
        if not lehrkraft:
            raise ProjektFehler("Meilensteine aus der Besprechung setzt die Lehrkraft.")
        titel = _text(d.get("titel"), "einen Namen für den Meilenstein", 120)
        ms_woche = d.get("meilenstein_woche")
        mid = sheet.aendern(con, pid, wer_art, wer, {"aktion": "meilenstein_neu", "titel": titel, "woche": ms_woche}).get("meilenstein_id")
        with db.transaktion(con):
            b = _anlegen(con, pid, woche)
            con.execute("INSERT INTO eintrag (projekt_id, besprechung_id, art, text, frist, erstellt, wer_art, wer, meilenstein_id) "
                        "VALUES (?, ?, 'meilenstein', ?, ?, ?, ?, ?, ?)", (pid, b["id"], titel, ms_woche, jetzt, wer_art, wer, mid))
        return {}

    if aktion == "anfrage":   # Rueckfrage aus einem Post-it (eigene Transaktion in anfragen)
        from . import anfragen
        konto = con.execute("SELECT * FROM lehrkraft WHERE kuerzel = ?", (wer,)).fetchone() if lehrkraft else None
        if lehrkraft and konto is None:
            raise ProjektFehler("Unbekannte Lehrkraft.")
        return {"anfrage_id": anfragen.aus_postit(con, pid, d, konto)}

    with db.transaktion(con):
        def ereignis(art, **daten):
            db.ereignis(con, pid, wer_art, wer, art, **daten)

        if aktion == "vorbereitung":
            text = _text(d.get("text"), "den Stand", MAX_LANG, pflicht=False)
            b = _anlegen(con, pid, woche)
            con.execute("UPDATE besprechung SET vorbereitung = ?, vorbereitet = ? WHERE id = ?", (text, jetzt, b["id"]))
            ereignis("vorbereitung", woche=woche)
        elif aktion == "notizen":   # nur Lehrkraefte, kein Ereignis: das Team sieht den Verlauf seiner Tätigkeiten
            if not lehrkraft:
                raise ProjektFehler("Lehrernotizen schreibt nur die Lehrkraft.")
            b = _anlegen(con, pid, woche)
            con.execute("UPDATE besprechung SET notizen = ? WHERE id = ?", (_text(d.get("text"), "Notizen", 20000, pflicht=False), b["id"]))
        elif aktion == "eintrag_neu":
            art = d.get("art")
            if art not in (LEHRKRAFT_ARTEN if lehrkraft else TEAM_ARTEN):
                raise ProjektFehler("Diese Art von Eintrag gibt es hier nicht.")
            text = _text(d.get("text"), "einen Text", MAX_TEXT)
            frist = _frist(d.get("frist"))
            if art == "auftrag" and not frist:
                raise ProjektFehler("Ein Auftrag braucht eine Frist.")
            mid = d.get("verantwortlich_id") or None
            if mid is not None and not con.execute("SELECT 1 FROM mitglied WHERE id = ? AND projekt_id = ? AND aktiv = 1",
                                                    (mid, pid)).fetchone():
                raise ProjektFehler("Dieses Teammitglied gibt es nicht.")
            b = _anlegen(con, pid, woche)
            eid = con.execute("INSERT INTO eintrag (projekt_id, besprechung_id, art, text, frist, verantwortlich_id, zone, x, y, "
                              "erstellt, wer_art, wer) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                              (pid, b["id"], art, text, frist if art == "auftrag" else None, mid, d.get("zone"), d.get("x"),
                               d.get("y"), jetzt, wer_art, wer)).lastrowid
            ereignis("eintrag_neu", eintrag_id=eid, eintragsart=art, text=text, frist=frist)
            return {"eintrag_id": eid}
        elif aktion == "eintrag_aendern":
            return _eintrag_aendern(con, pid, wer_art, wer, lehrkraft, d)
        elif aktion == "haken":
            e = _eintrag_holen(con, pid, d.get("eintrag_id"))
            if e["verworfen"]:
                raise ProjektFehler("Dieser Eintrag ist verworfen.")
            if not lehrkraft and not team_darf_haken(con, e):
                raise ProjektFehler("Diesen Eintrag hakt die Lehrkraft ab.")
            try:
                nr = int(d.get("nr"))
            except (TypeError, ValueError):
                raise ProjektFehler("Diesen Punkt gibt es nicht.")
            neu = md.haken_setzen(e["text"], nr, bool(d.get("an", True)))
            if neu is None:
                raise ProjektFehler("Diesen Punkt gibt es nicht mehr. Bitte neu laden.")
            if neu[0] != e["text"]:
                con.execute("UPDATE eintrag SET text = ? WHERE id = ?", (neu[0], e["id"]))
                ereignis("eintrag_haken", eintrag_id=e["id"], eintragsart=e["art"], punkt=md.zeile_klar(neu[1]), an=bool(d.get("an", True)))
            return {}
        elif aktion == "antwort":   # kurze Antwort der Lehrkraft am Post-it, je Lehrkraft eine (aenderbar, leer = zuruecknehmen)
            if not lehrkraft:
                raise ProjektFehler("Am Post-it antwortet die Lehrkraft. Ihr könnt eine Anfrage starten.")
            text = _text(d.get("text"), "eine Antwort", MAX_TEXT, pflicht=False)
            schluessel = str(d.get("key") or "")
            if schluessel.startswith("e") and schluessel[1:].isdigit():
                e = _eintrag_holen(con, pid, schluessel[1:])
                if e["verworfen"]:
                    raise ProjektFehler("Dieser Eintrag ist verworfen.")
                ziel = {"eintrag_id": e["id"], "eintragsart": e["art"]}
                sql, werte = "eintrag_id = ?", (e["id"],)
            else:
                a = sheet._aufgabe(con, pid, d.get("aufgabe_id"))
                ziel = {"aufgabe_id": a["id"], "titel": a["titel"], "eintragsart": "problem"}
                sql, werte = "aufgabe_id = ? AND eintrag_id IS NULL", (a["id"],)
            alt = con.execute("SELECT text FROM postit_antwort WHERE projekt_id = ? AND wer = ? AND " + sql + " ORDER BY id DESC LIMIT 1",
                              (pid, wer) + werte).fetchone()
            alt = alt["text"] if alt else ""
            if text != alt:
                con.execute("INSERT INTO postit_antwort (projekt_id, eintrag_id, aufgabe_id, wer, text, zeit) VALUES (?, ?, ?, ?, ?, ?)",
                            (pid, ziel.get("eintrag_id"), ziel.get("aufgabe_id"), wer, text, jetzt))
                ereignis("postit_antwort", text=text, text_alt=alt, **ziel)
            return {}
        elif aktion == "problem_aendern":
            if not lehrkraft:
                raise ProjektFehler("Probleme ändert ihr im Tracking-Sheet.")
            r = sheet.problem_aendern(con, pid, wer, d)
            if r is not None:   # Post-it an der Tafel: Platz, Rahmen, Sticker und Pfeile bleiben am Post-it
                from . import tafel
                tafel.schluessel_umziehen(con, pid, woche, r[0]["aufgabe_id"], r[0]["problem"], r[1]["problem"])
            return {}
        elif aktion in ("erledigt", "verwerfen"):
            e = _eintrag_holen(con, pid, d.get("eintrag_id"))
            if e["verworfen"]:
                raise ProjektFehler("Dieser Eintrag ist verworfen.")
            if aktion == "erledigt":
                if not lehrkraft and e["art"] != "auftrag":
                    raise ProjektFehler("Fragen und Themen hakt die Lehrkraft in der Besprechung ab.")
                erledigt = bool(d.get("erledigt", True))
                if erledigt != bool(e["erledigt"]):
                    con.execute("UPDATE eintrag SET erledigt = ? WHERE id = ?", (jetzt if erledigt else None, e["id"]))
                    if erledigt and e["anfrage_id"] and lehrkraft:   # Rueckfrage an der Tafel geklaert
                        from . import anfragen
                        anfragen.in_besprechung_geklaert(con, e["anfrage_id"], wer)
                    ereignis("eintrag_erledigt" if erledigt else "eintrag_offen", eintrag_id=e["id"], eintragsart=e["art"], text=e["text"])
            else:
                if not lehrkraft and (e["wer_art"] != "team" or e["art"] not in TEAM_ARTEN):
                    raise ProjektFehler("Diesen Eintrag kann nur die Lehrkraft verwerfen.")
                con.execute("UPDATE eintrag SET verworfen = 1 WHERE id = ?", (e["id"],))
                ereignis("eintrag_verworfen", eintrag_id=e["id"], eintragsart=e["art"], text=e["text"])
        elif aktion == "abschliessen":
            if not lehrkraft:
                raise ProjektFehler("Abschließen kann nur die Lehrkraft.")
            b = _anlegen(con, pid, woche)
            kuerzel = _kuerzel(con, pid)
            seit = _seit(con, pid, woche)
            ergebnis = [_eintrag(e, kuerzel) for e in con.execute(
                "SELECT * FROM eintrag WHERE besprechung_id = ? AND art IN ('absprache', 'auftrag', 'meilenstein') AND verworfen = 0 "
                "ORDER BY id", (b["id"],))]
            geklaert = [_eintrag(e, kuerzel) for e in con.execute(
                "SELECT * FROM eintrag WHERE projekt_id = ? AND art IN ('frage', 'thema', 'idee') AND verworfen = 0 AND erledigt > ? "
                "ORDER BY id", (pid, seit))]
            from . import tafel   # hier, weil tafel seinerseits besprechung braucht
            if b["wieder_offen"]:
                # erneut abschliessen: Termin und Kurzzusammenfassung bleiben, wie sie in der Besprechung waren; Ergebnis,
                # Geklaertes und Tafel kommen neu dazu. 'abgeschlossen' bleibt der erste Zeitpunkt, damit die naechste
                # Kurzzusammenfassung weiter ab dort zaehlt.
                alt = json.loads(b["protokoll"] or "{}")
                protokoll = dict(alt, vorbereitung=b["vorbereitung"], ergebnis=ergebnis, geklaert=geklaert,
                                 tafel=tafel.momentaufnahme(con, pid, woche), tafel_bild=d.get("bild_name") or alt.get("tafel_bild"),
                                 nachgetragen=(alt.get("nachgetragen") or []) + [{"zeit": jetzt, "von": wer}])
                con.execute("UPDATE besprechung SET wieder_offen = NULL, protokoll = ? WHERE id = ?",
                            (json.dumps(protokoll, ensure_ascii=False), b["id"]))
                ereignis("besprechung_nachgetragen", woche=woche, ergebnisse=len(ergebnis))
                return {}
            protokoll = {"termin": _termin(con, pid, woche), "vorbereitung": b["vorbereitung"],
                         "zusammenfassung": zusammenfassung(con, pid, woche), "ergebnis": ergebnis, "geklaert": geklaert,
                         "tafel": tafel.momentaufnahme(con, pid, woche),
                         "tafel_bild": d.get("bild_name")}   # Bild der Tafel (JPEG, im Browser gemalt) fuer das PDF
            con.execute("UPDATE besprechung SET abgeschlossen = ?, abgeschlossen_von = ?, protokoll = ? WHERE id = ?",
                        (jetzt, wer, json.dumps(protokoll, ensure_ascii=False), b["id"]))
            ereignis("besprechung_abgeschlossen", woche=woche, ergebnisse=len(ergebnis))
        else:
            raise ProjektFehler("Unbekannte Aktion.")
    return {}

