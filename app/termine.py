"""Termine: Projektzeiten als Regeln, Ausfaelle und Ferien, daraus die Projekttage mit ihren Besprechungsterminen.
Buchung durch das Team (ein Termin je Woche, bis zum Buchungsschluss) oder die Lehrkraft (jederzeit), Warnungen und
die Version zum Buchungsschluss.

Eine Regel gehoert einer Lehrkraft und gilt fuer eine Klasse, also fuer alle Projekte dieser Klasse, die die Lehrkraft
betreut. Projekttag = Datum, an dem eine Regel greift, ohne Ferien, Ausfaelle und gestrichene Tage. Die Termine eines
Tages ergeben sich aus dem Besprechungsfenster und der Terminlaenge (einzelne Tage anpassbar).
Besprechung je Projektzeit (einzelne Tage koennen umstellen): Pflicht (je Woche muss das Team einen Termin buchen),
freiwillig (das Team darf buchen, ohne Buchung gibt es keine Warnung) oder keine (das Projekt laeuft ohne Termine).
Hauptbetreuung je Projekt (optional): Hat sie in einer Woche Besprechungstermine, bucht das Team nur bei ihr; die Tage der
anderen betreuenden Lehrkraefte laufen dann ohne Besprechung ("Besprechung bei XY"). Hat sie in der Woche keine (Ausfall,
Rhythmus, ohne Besprechung ...), gibt es fuer das Team keine Besprechung; ausweichen zu den anderen geht nicht (seit 0.21.3,
vorher freiwillig). Schon gebuchte Termine bei den anderen bleiben bestehen.
Nichts wird geloescht: Regeln, Ausfaelle, Ferien und Buchungen werden nur deaktiviert.
"""
import datetime
import json
import re

from . import db, md, sheet
from .projekte import ProjektFehler, montag

TAGE = ("Mo", "Di", "Mi", "Do", "Fr", "Sa", "So")
RHYTHMEN = ("jede", "gerade", "ungerade")
BESPRECHUNG = ("pflicht", "freiwillig", "keine")
UHRZEIT = re.compile(r"([01]\d|2[0-3]):[0-5]\d")
TAG = datetime.timedelta(days=1)
KEINE = "keine Besprechung"   # Grund, wenn bei "ohne Besprechung" keiner angegeben ist
REGEL_FELDER = ("klasse", "wochentag", "rhythmus", "von", "bis", "fenster_von", "fenster_bis", "laenge", "schluss_tage",
                "schluss_zeit", "gueltig_von", "gueltig_bis", "besprechung")


# --- Hilfen ---

def _datum(wert, feld="ein Datum"):
    try:
        return datetime.date.fromisoformat(str(wert or "")[:10])
    except ValueError:
        raise ProjektFehler("Bitte %s angeben." % feld)


def _uhrzeit(wert, feld="eine Uhrzeit"):
    wert = str(wert or "").strip()
    if len(wert) == 4 and wert[1] == ":":   # 8:30 -> 08:30
        wert = "0" + wert
    if not UHRZEIT.fullmatch(wert):
        raise ProjektFehler("Bitte %s als Uhrzeit (HH:MM) angeben." % feld)
    return wert


def _min(uhrzeit):
    h, m = uhrzeit.split(":")
    return int(h) * 60 + int(m)


def _uhr(minuten):
    return "%02d:%02d" % divmod(minuten, 60)


def _ganz(wert, feld, kleinst, groesst):
    try:
        wert = int(wert)
    except (TypeError, ValueError):
        raise ProjektFehler("Bitte %s angeben." % feld)
    if not kleinst <= wert <= groesst:
        raise ProjektFehler("Bitte für %s einen Wert von %d bis %d angeben." % (feld, kleinst, groesst))
    return wert


def _text(wert, feld, laenge, pflicht=True):
    wert = (wert or "").strip()
    if pflicht and not wert:
        raise ProjektFehler("Bitte %s angeben." % feld)
    if len(wert) > laenge:
        raise ProjektFehler("Der Text ist zu lang (höchstens %d Zeichen)." % laenge)
    return wert


def _gleich(klasse_a, klasse_b):
    return klasse_a.strip().lower() == klasse_b.strip().lower()


def zeitpunkt_text(iso):
    """'2026-11-09T18:00:00' -> 'Mo 09.11., 18:00'"""
    t = datetime.datetime.fromisoformat(iso)
    return "%s %s, %s" % (TAGE[t.weekday()], t.strftime("%d.%m."), t.strftime("%H:%M"))


def tag_text(iso):
    d = datetime.date.fromisoformat(iso[:10])
    return "%s %s" % (TAGE[d.weekday()], d.strftime("%d.%m."))


def kw_text(woche):
    return "KW %d" % datetime.date.fromisoformat(woche[:10]).isocalendar()[1]


def besprechung_text(woche):
    """'Besprechung KW 51' oder fuer eine Zusatzbesprechung 'Zusatzbesprechung Di 15.12., 16:00'."""
    if ist_sonder(woche):
        return "Zusatzbesprechung %s, %s" % (tag_text(woche), woche[11:16])
    return "Besprechung " + kw_text(woche)


def _heute():
    return datetime.date.fromisoformat(db.jetzt()[:10])


def _projekt(con, pid):
    p = con.execute("SELECT * FROM projekt WHERE id = ?", (pid,)).fetchone()
    if p is None:
        raise ProjektFehler("Dieses Projekt gibt es nicht.")
    return p


def _projekt_ende(p):
    """Letzter Tag des Projekts (Sonntag der letzten Projektwoche)."""
    return datetime.date.fromisoformat(p["ende"]) + 6 * TAG


# --- Regeln und Projekttage ---

def _regel(z):
    d = {k: z[k] for k in ("id", "lehrkraft_id") + REGEL_FELDER}
    d["aktiv"] = bool(z["aktiv"])
    return d


def projekt_regeln(con, p):
    """Aktive Projektzeiten, die fuer ein Projekt gelten: gleiche Klasse, Regel einer betreuenden Lehrkraft."""
    return [_regel(z) for z in con.execute(
        "SELECT pz.* FROM projektzeit pz JOIN projekt_lehrkraft pl ON pl.lehrkraft_id = pz.lehrkraft_id "
        "WHERE pl.projekt_id = ? AND pz.aktiv = 1 ORDER BY pz.wochentag, pz.fenster_von", (p["id"],))
        if _gleich(z["klasse"], p["klasse"])]


def _greift(r, tag):
    if tag.weekday() != r["wochentag"] or not r["gueltig_von"] <= tag.isoformat() <= r["gueltig_bis"]:
        return False
    gerade = tag.isocalendar()[1] % 2 == 0
    return r["rhythmus"] == "jede" or gerade == (r["rhythmus"] == "gerade")


def tage(con, regeln, von, bis):
    """Alle Tage von..bis (date, einschliesslich), an denen eine der Regeln greift, nach Datum und Uhrzeit sortiert.
    Entfallene Tage sind dabei (entfaellt = Grund), damit die Lehrkraft sieht, warum ein Tag fehlt.
    ohne_besprechung = Grund, wenn der Tag stattfindet, aber ohne Besprechungstermine (einzeln oder als Zeitraum);
    ohne_tag sagt, ob das am Tag selbst eingetragen ist (dann kann der Tag-Dialog es zuruecksetzen).
    freiwillig: der Tag hat Besprechungstermine, das Team muss aber keinen buchen. besprechung_tag: Pflicht/freiwillig,
    wenn der Tag selbst von seiner Projektzeit abweicht (sonst None)."""
    if not regeln or von > bis:
        return []
    v, b = von.isoformat(), bis.isoformat()
    ferien = con.execute("SELECT von, bis, name FROM ferien WHERE aktiv = 1 AND bis >= ? AND von <= ?", (v, b)).fetchall()
    ausfaelle = con.execute("SELECT lehrkraft_id, klasse, von, bis, grund FROM ausfall WHERE aktiv = 1 AND bis >= ? AND von <= ?",
                            (v, b)).fetchall()
    frei = con.execute("SELECT lehrkraft_id, klasse, von, bis, grund FROM besprechungsfrei WHERE aktiv = 1 AND bis >= ? AND von <= ?",
                       (v, b)).fetchall()
    ids = [r["id"] for r in regeln]
    anpassung = {(z["projektzeit_id"], z["datum"]): z for z in con.execute(
        "SELECT * FROM projekttag WHERE datum BETWEEN ? AND ? AND projektzeit_id IN (%s)" % ",".join("?" * len(ids)), [v, b] + ids)}
    liste = []
    tag = von
    while tag <= bis:
        d = tag.isoformat()
        for r in regeln:
            if not _greift(r, tag):
                continue
            a = anpassung.get((r["id"], d))
            grund = next((f["name"] for f in ferien if f["von"] <= d <= f["bis"]), None)
            if grund is None:
                grund = next((x["grund"] for x in ausfaelle if x["lehrkraft_id"] == r["lehrkraft_id"] and x["von"] <= d <= x["bis"]
                              and (not x["klasse"] or _gleich(x["klasse"], r["klasse"]))), None)
            if grund is None and a is not None and a["gestrichen"]:
                grund = a["grund"] or "gestrichen"
            ohne_tag = grund is None and a is not None and bool(a["ohne_besprechung"])
            modus_tag = a["besprechung"] if a is not None and not a["gestrichen"] and not a["ohne_besprechung"] else None
            ohne = None
            if grund is None:   # der Tag selbst geht vor dem Zeitraum, der Zeitraum vor der Projektzeit
                if ohne_tag:
                    ohne = a["grund"] or KEINE
                elif modus_tag is None:
                    ohne = next((x["grund"] or KEINE for x in frei if x["lehrkraft_id"] == r["lehrkraft_id"] and x["von"] <= d <= x["bis"]
                                 and (not x["klasse"] or _gleich(x["klasse"], r["klasse"]))), None)
                    if ohne is None and r["besprechung"] == "keine":
                        ohne = KEINE
            freiwillig = grund is None and ohne is None and (modus_tag or r["besprechung"]) == "freiwillig"
            fenster_von = a["fenster_von"] if a is not None and a["fenster_von"] else r["fenster_von"]
            fenster_bis = a["fenster_bis"] if a is not None and a["fenster_bis"] else r["fenster_bis"]
            laenge = a["laenge"] if a is not None and a["laenge"] else r["laenge"]
            schluss = datetime.datetime.combine(tag - r["schluss_tage"] * TAG, datetime.time.fromisoformat(r["schluss_zeit"]))
            liste.append({
                "regel_id": r["id"], "lehrkraft_id": r["lehrkraft_id"], "klasse": r["klasse"], "datum": d,
                "woche": montag(tag).isoformat(), "von": r["von"], "bis": r["bis"], "fenster_von": fenster_von,
                "fenster_bis": fenster_bis, "laenge": laenge, "schluss": schluss.isoformat(), "entfaellt": grund,
                "angepasst": a is not None and not a["gestrichen"] and bool(a["fenster_von"] or a["fenster_bis"] or a["laenge"] or modus_tag),
                "gestrichen": a is not None and bool(a["gestrichen"]), "grund": a["grund"] if a is not None else "",
                "ohne_besprechung": ohne, "ohne_tag": ohne_tag, "freiwillig": freiwillig, "besprechung_tag": modus_tag,
                "regel_besprechung": r["besprechung"]})
        tag += TAG
    liste.sort(key=lambda t: (t["datum"], t["fenster_von"]))
    return liste


def plaetze(t):
    """Anfangszeiten der Termine eines Projekttags (keine, wenn der Tag ohne Besprechung ist)."""
    if t.get("ohne_besprechung"):
        return []
    anfang, ende = _min(t["fenster_von"]), _min(t["fenster_bis"])
    return [_uhr(m) for m in range(anfang, ende - t["laenge"] + 1, t["laenge"])]


def hauptbetreuung(con, p, regeln=None):
    """Lehrkraft-ID der Hauptbetreuung, wenn sie gesetzt ist, das Projekt noch betreut und fuer dessen Klasse eine
    Projektzeit hat; sonst None (dann sind alle betreuenden Lehrkraefte gleich)."""
    hid = p["hauptbetreuung"] if "hauptbetreuung" in p.keys() else None
    if not hid:
        return None
    if regeln is None:
        regeln = projekt_regeln(con, p)
    return hid if any(r["lehrkraft_id"] == hid for r in regeln) else None


def projekt_tage(con, p, von=None, bis=None):
    """Stattfindende Projekttage eines Projekts (ohne entfallene), begrenzt auf den Projektzeitraum. Mit Hauptbetreuung
    entscheidet die ganze Woche: Tage der anderen Lehrkraefte sind ohne Besprechung, mit bei = Kuerzel der Hauptbetreuung,
    wenn sie in der Woche Termine hat, sonst mit nur_haupt = Kuerzel (das Team bucht nur bei der Hauptbetreuung)."""
    start, ende = datetime.date.fromisoformat(p["start"]), _projekt_ende(p)
    von, bis = max(von or start, start), min(bis or ende, ende)
    regeln = projekt_regeln(con, p)
    haupt = hauptbetreuung(con, p, regeln)
    if haupt is None:
        return [t for t in tage(con, regeln, von, bis) if not t["entfaellt"]]
    alle = [t for t in tage(con, regeln, max(montag(von), start), min(montag(bis) + 6 * TAG, ende)) if not t["entfaellt"]]
    da = {t["woche"] for t in alle if t["lehrkraft_id"] == haupt and not t["ohne_besprechung"]}
    kuerzel = _kuerzel(con).get(haupt, "?")
    for t in alle:
        if t["lehrkraft_id"] == haupt or t["ohne_besprechung"]:
            continue
        if t["woche"] in da:
            t.update(ohne_besprechung="Besprechung bei %s" % kuerzel, freiwillig=False, bei=kuerzel)
        else:
            t.update(ohne_besprechung="Besprechung nur bei %s, diese Woche keine" % kuerzel, freiwillig=False, nur_haupt=kuerzel)
    v, b = von.isoformat(), bis.isoformat()
    return [t for t in alle if v <= t["datum"] <= b]


def wochen_info(con, p, mit_tagen=False):
    """(projektwochen, ausfallwochen): Wochen (Montage) mit mindestens einem Projekttag, und Wochen, in denen alle
    Projekttage entfallen, mit Grund ({woche: 'Herbstferien'}). (None, {}) solange keine Projektzeit gilt.
    mit_tagen: dazu die stattfindenden Projekttage je Woche ({woche: ['2026-11-03', ...]}) fuer die Tagesansicht."""
    regeln = projekt_regeln(con, p)
    if not regeln:
        return (None, {}, {}) if mit_tagen else (None, {})
    alle = tage(con, regeln, datetime.date.fromisoformat(p["start"]), _projekt_ende(p))
    statt = {t["woche"] for t in alle if not t["entfaellt"]}
    ausfall, je_woche = {}, {}
    for t in alle:
        if t["entfaellt"] and t["woche"] not in statt and t["entfaellt"] not in ausfall.setdefault(t["woche"], []):
            ausfall[t["woche"]].append(t["entfaellt"])
        if not t["entfaellt"] and t["datum"] not in je_woche.setdefault(t["woche"], []):
            je_woche[t["woche"]].append(t["datum"])
    ergebnis = sorted(statt), {w: ", ".join(g) for w, g in ausfall.items() if g}
    return ergebnis + ({w: d for w, d in je_woche.items() if d},) if mit_tagen else ergebnis


def projektwochen(con, p):
    """Wochen (Montage) mit mindestens einem Projekttag; None, solange fuer das Projekt keine Projektzeit gilt."""
    return wochen_info(con, p)[0]


def _gruende(tage_w):
    return ", ".join(dict.fromkeys(t["ohne_besprechung"] for t in tage_w if t["ohne_besprechung"]))


def nur_freiwillig(tage_w):
    """Gibt es in diesen Tagen Besprechungstermine, aber nur freiwillige (das Team muss nicht buchen)?"""
    mit = [t for t in tage_w if not t["ohne_besprechung"]]
    return bool(mit) and all(t["freiwillig"] for t in mit)


def woche_ohne_besprechung(con, p, woche):
    """Grund, wenn in der Woche Projekttage stattfinden, aber keiner davon mit Besprechung; sonst None."""
    m = montag(woche)
    tage_w = projekt_tage(con, p, m, m + 6 * TAG)
    if tage_w and all(t["ohne_besprechung"] for t in tage_w):
        return _gruende(tage_w)
    return None


def entfallende_tage(con, pid, tage_voraus=21):
    """Projekttage von heute an, die wegen Ferien, Ausfall oder Streichung wegfallen (fuer die Team-Uebersicht)."""
    p = _projekt(con, pid)
    heute = _heute()
    bis = min(heute + tage_voraus * TAG, _projekt_ende(p))
    liste = []
    for t in tage(con, projekt_regeln(con, p), max(heute, datetime.date.fromisoformat(p["start"])), bis):
        if t["entfaellt"] and not any(x["datum"] == t["datum"] for x in liste):
            liste.append({"datum": t["datum"], "woche": t["woche"], "grund": t["entfaellt"]})
    return liste


def _wochen_schluss(tage_woche, buchung):
    """Buchungsschluss einer Woche: der des gebuchten Tags, sonst der spaeteste der Woche (bis dahin kann das Team buchen)."""
    if buchung is not None:
        for t in tage_woche:
            if t["regel_id"] == buchung["projektzeit_id"] and t["datum"] == buchung["datum"]:
                return t["schluss"]
    return max(t["schluss"] for t in tage_woche)


def _tag_der_buchung(con, b):
    r = con.execute("SELECT * FROM projektzeit WHERE id = ?", (b["projektzeit_id"],)).fetchone()
    if r is None:
        return None
    gefunden = tage(con, [_regel(r)], datetime.date.fromisoformat(b["datum"]), datetime.date.fromisoformat(b["datum"]))
    return gefunden[0] if gefunden and not gefunden[0]["entfaellt"] else None


def _kuerzel(con):
    return {z[0]: z[1].upper() for z in con.execute("SELECT id, kuerzel FROM lehrkraft")}


# --- Online-Besprechungen (0.27.0) ---
# Zusaetzlich zur Wochenbesprechung legt eine betreuende Lehrkraft jederzeit einen Termin an, auch ausserhalb der
# Projekttage (z. B. online). Er ist eine eigene Besprechung mit eigener Tafel und eigenem Protokoll; ihr Schluessel in
# besprechung.woche ist 'JJJJ-MM-TTTHH:MM'. Das Team sieht ihn, buchen kann es weiter nur zu den Projektzeiten.

MAX_LINK = 1000
LINK = re.compile(r"https://[^\s<>\"']+")


def ist_sonder(woche):
    """Ist der Besprechungsschluessel ein Sondertermin ('JJJJ-MM-TTTHH:MM') statt einer Woche?"""
    return "T" in str(woche or "")


def sonder_schluessel(datum, uhrzeit):
    return "%sT%s" % (datum, uhrzeit)


def _link(wert):
    wert = str(wert or "").strip()
    if not wert:
        return ""
    if len(wert) > MAX_LINK or not LINK.fullmatch(wert):
        raise ProjektFehler("Bitte als Link eine Adresse angeben, die mit https:// beginnt (ohne Leerzeichen).")
    return wert


def _sonder_aus(z):
    return {"id": z["id"], "datum": z["datum"], "uhrzeit": z["uhrzeit"], "link": z["link"], "wer": z["wer"],
            "schluessel": sonder_schluessel(z["datum"], z["uhrzeit"])}


def sondertermine(con, pid, ab=None):
    """Die aktiven Online-Besprechungen eines Projekts ab einem Tag (Vorgabe: heute), mit ihrem Stand."""
    ab = ab or _heute().isoformat()
    liste = []
    for z in con.execute("SELECT * FROM sondertermin WHERE projekt_id = ? AND aktiv = 1 AND datum >= ? ORDER BY datum, uhrzeit",
                         (pid, ab)):
        s = _sonder_aus(z)
        b = con.execute("SELECT abgeschlossen FROM besprechung WHERE projekt_id = ? AND woche = ?", (pid, s["schluessel"])).fetchone()
        s["abgeschlossen"] = b["abgeschlossen"] if b else None
        liste.append(s)
    return liste


def sondertermin_zu(con, pid, schluessel):
    """Der aktive Sondertermin zu einem Besprechungsschluessel (oder None)."""
    if not ist_sonder(schluessel):
        return None
    z = con.execute("SELECT * FROM sondertermin WHERE projekt_id = ? AND aktiv = 1 AND datum = ? AND uhrzeit = ?",
                    (pid, schluessel[:10], schluessel[11:16])).fetchone()
    return _sonder_aus(z) if z else None


def _sonder_felder(con, pid, d, ohne=None):
    datum = _datum(d.get("datum"), "den Tag der Besprechung").isoformat()
    uhrzeit = _uhrzeit(d.get("uhrzeit"), "die Uhrzeit der Besprechung")
    if datum < _heute().isoformat():
        raise ProjektFehler("Der Tag liegt in der Vergangenheit.")
    doppelt = con.execute("SELECT id FROM sondertermin WHERE projekt_id = ? AND aktiv = 1 AND datum = ? AND uhrzeit = ? AND id IS NOT ?",
                          (pid, datum, uhrzeit, ohne)).fetchone()
    if doppelt is not None:
        raise ProjektFehler("Zu dieser Zeit gibt es für das Team schon eine Zusatzbesprechung.")
    return datum, uhrzeit, _link(d.get("link"))


def _sonder_besprechung(con, pid, s):
    return con.execute("SELECT * FROM besprechung WHERE projekt_id = ? AND woche = ?",
                       (pid, sonder_schluessel(s["datum"], s["uhrzeit"]))).fetchone()


def _offener_sondertermin(con, pid, sid):
    """Ein aktiver Sondertermin des Projekts mit seiner Besprechung, die noch nicht abgeschlossen sein darf."""
    p = _projekt(con, pid)
    if p["archiviert"]:
        raise ProjektFehler("Das Projekt ist archiviert.")
    z = con.execute("SELECT * FROM sondertermin WHERE id = ? AND projekt_id = ? AND aktiv = 1", (sid, pid)).fetchone()
    if z is None:
        raise ProjektFehler("Diese Zusatzbesprechung gibt es nicht (mehr).")
    b = _sonder_besprechung(con, pid, z)
    if b is not None and b["abgeschlossen"]:
        raise ProjektFehler("Diese Zusatzbesprechung ist schon abgeschlossen.")
    return z, b


def sondertermin_anlegen(con, pid, wer, d):
    """Online-Besprechung fuer ein Team anlegen (nur Lehrkraft; jeder Tag ab heute, unabhaengig von den Projektzeiten)."""
    if _projekt(con, pid)["archiviert"]:
        raise ProjektFehler("Das Projekt ist archiviert.")
    datum, uhrzeit, link = _sonder_felder(con, pid, d)
    with db.transaktion(con):
        sid = con.execute("INSERT INTO sondertermin (projekt_id, datum, uhrzeit, link, zeit, wer) VALUES (?, ?, ?, ?, ?, ?)",
                          (pid, datum, uhrzeit, link, db.jetzt(), wer)).lastrowid
        db.ereignis(con, pid, "lehrkraft", wer, "online_angelegt", datum=datum, uhrzeit=uhrzeit)
    return sid


def sondertermin_aendern(con, pid, wer, sid, d):
    """Verschieben oder den Link aendern, solange die Besprechung nicht abgeschlossen ist. Was schon an ihrer Tafel steht,
    zieht mit (der Schluessel der Besprechung wandert mit dem Termin)."""
    alt, b = _offener_sondertermin(con, pid, sid)
    datum, uhrzeit, link = _sonder_felder(con, pid, d, ohne=alt["id"])
    with db.transaktion(con):
        if b is not None:
            con.execute("UPDATE besprechung SET woche = ? WHERE id = ?", (sonder_schluessel(datum, uhrzeit), b["id"]))
        con.execute("UPDATE sondertermin SET datum = ?, uhrzeit = ?, link = ?, geaendert = ? WHERE id = ?",
                    (datum, uhrzeit, link, db.jetzt(), alt["id"]))
        if (datum, uhrzeit) != (alt["datum"], alt["uhrzeit"]):
            db.ereignis(con, pid, "lehrkraft", wer, "online_verschoben", datum=datum, uhrzeit=uhrzeit,
                        alt_datum=alt["datum"], alt_uhrzeit=alt["uhrzeit"])


def sondertermin_absagen(con, pid, wer, sid):
    """Absagen, solange die Besprechung kein Ergebnis hat. Fragen und Ideen des Teams haengen am Projekt und stehen in der
    naechsten Besprechung."""
    alt, b = _offener_sondertermin(con, pid, sid)
    if b is not None and con.execute("SELECT 1 FROM eintrag WHERE besprechung_id = ? AND art IN ('absprache', 'auftrag', "
                                     "'meilenstein') AND verworfen = 0", (b["id"],)).fetchone():
        raise ProjektFehler("Diese Zusatzbesprechung hat schon Ergebnisse. Bitte abschließen oder verschieben.")
    with db.transaktion(con):
        con.execute("UPDATE sondertermin SET aktiv = 0, geaendert = ? WHERE id = ?", (db.jetzt(), alt["id"]))
        db.ereignis(con, pid, "lehrkraft", wer, "online_abgesagt", datum=alt["datum"], uhrzeit=alt["uhrzeit"])


# --- Sicht fuer Team und Lehrkraft auf die Termine eines Projekts ---

def termin_sicht(con, pid, lehrkraft=False, wochen=4, aktuell=False, fuer=None):
    """Die naechsten Projektwochen mit ihren Tagen und Terminen. Das Team sieht fremde Buchungen nur als 'belegt'.
    fuer: Lehrkraft-ID; sie sieht den Teamnamen einer Buchung nur bei Projekten, die sie selbst betreut (0.21.2).
    aktuell: nur eine Woche, die laufende, solange sie noch einen Projekttag hat, sonst die naechste Projektwoche."""
    p = _projekt(con, pid)
    jetzt = db.jetzt()
    heute = _heute()
    von = montag(heute)
    alle = projekt_tage(con, p, von, von + (7 * wochen - 1) * TAG)
    ids = sorted({t["regel_id"] for t in alle})
    eigene_projekte = {z[0] for z in con.execute("SELECT projekt_id FROM projekt_lehrkraft WHERE lehrkraft_id = ?", (fuer,))} \
        if fuer is not None else set()
    belegt = {}
    if alle:
        for z in con.execute("SELECT b.projektzeit_id, b.datum, b.uhrzeit, b.projekt_id, p.titel FROM buchung b "
                             "JOIN projekt p ON p.id = b.projekt_id WHERE b.aktiv = 1 AND b.datum BETWEEN ? AND ? "
                             "AND b.projektzeit_id IN (%s)" % ",".join("?" * len(ids)), [alle[0]["datum"], alle[-1]["datum"]] + ids):
            belegt[(z["projektzeit_id"], z["datum"], z["uhrzeit"])] = z
    eigene = {b["woche"]: b for b in con.execute("SELECT * FROM buchung WHERE projekt_id = ? AND aktiv = 1", (pid,))}
    lk = _kuerzel(con)
    ergebnis = []
    for w in sorted({t["woche"] for t in alle}):
        tage_w = [t for t in alle if t["woche"] == w]
        b = eigene.get(w)
        schluss = _wochen_schluss(tage_w, b)
        # das Team darf umbuchen, solange der gebuchte Tag seinen Buchungsschluss noch nicht erreicht hat
        fest = b is not None and not lehrkraft and jetzt >= schluss
        tage_aus = []
        for t in tage_w:
            offen = jetzt < t["schluss"]
            liste = []
            for u in plaetze(t):
                z = belegt.get((t["regel_id"], t["datum"], u))
                status = "eigen" if z and z["projekt_id"] == pid else "belegt" if z else "frei"
                vergangen = t["datum"] + "T" + u < jetzt[:16]
                platz = {"uhrzeit": u, "status": status,
                         "buchbar": status == "frei" and not vergangen and (lehrkraft or (offen and not fest))}
                if lehrkraft and z and (fuer is None or z["projekt_id"] in eigene_projekte):
                    platz["team"] = z["titel"]
                liste.append(platz)
            tage_aus.append({"regel_id": t["regel_id"], "datum": t["datum"], "lehrkraft": lk.get(t["lehrkraft_id"], "?"),
                             "von": t["von"], "bis": t["bis"], "schluss": t["schluss"], "offen": offen, "plaetze": liste,
                             "ohne_besprechung": t["ohne_besprechung"], "freiwillig": t["freiwillig"],
                             "bei": t.get("bei"), "nur_haupt": t.get("nur_haupt")})
        ergebnis.append({
            "woche": w, "schluss": schluss, "fest": fest, "tage": tage_aus,
            "ohne_besprechung": _gruende(tage_w) if all(t["ohne_besprechung"] for t in tage_w) else None,
            "freiwillig": nur_freiwillig(tage_w),
            "buchung": {"regel_id": b["projektzeit_id"], "datum": b["datum"], "uhrzeit": b["uhrzeit"],
                        "wer_art": b["wer_art"], "wer": b["wer"]} if b is not None else None})
    if aktuell:   # faellt die Besprechung dieser Woche aus oder ist sie freiwillig, kommt die naechste Woche dazu
        kommend = [w for w in ergebnis if any(t["datum"] >= heute.isoformat() for t in w["tage"])]
        weiter = kommend and (kommend[0]["ohne_besprechung"] or (kommend[0]["freiwillig"] and not kommend[0]["buchung"]))
        ergebnis = kommend[:2] if weiter else kommend[:1]
    return {"wochen": ergebnis, "regeln": bool(projekt_regeln(con, p)), "jetzt": jetzt, "online": sondertermine(con, pid)}


# --- Buchen ---

def buchen(con, pid, wer_art, wer, regel_id, datum, uhrzeit):
    """Bucht einen Termin; eine fruehere Buchung derselben Woche wird dabei abgeloest (umbuchen)."""
    p = _projekt(con, pid)
    if p["archiviert"]:
        raise ProjektFehler("Das Projekt ist archiviert.")
    team = wer_art == "team"
    try:
        regel_id = int(regel_id)
    except (TypeError, ValueError):
        raise ProjektFehler("Ungültiger Termin.")
    datum, uhrzeit = _datum(datum), _uhrzeit(uhrzeit)
    regel = [r for r in projekt_regeln(con, p) if r["id"] == regel_id]
    if not regel:
        raise ProjektFehler("Diese Projektzeit gilt nicht für dieses Projekt.")
    gefunden = projekt_tage(con, p, datum, datum)
    t = next((x for x in gefunden if x["regel_id"] == regel_id), None)
    if t is None:
        raise ProjektFehler("An diesem Tag gibt es keine Besprechungstermine.")
    if t["ohne_besprechung"]:
        raise ProjektFehler("An diesem Tag gibt es keine Besprechung (%s)." % t["ohne_besprechung"])
    if uhrzeit not in plaetze(t):
        raise ProjektFehler("Diesen Termin gibt es nicht.")
    jetzt = db.jetzt()
    if team and jetzt >= t["schluss"]:
        raise ProjektFehler("Für diesen Tag war der Buchungsschluss %s. Bitte die Lehrkraft fragen." % zeitpunkt_text(t["schluss"]))
    if team and t["datum"] + "T" + uhrzeit < jetzt[:16]:
        raise ProjektFehler("Dieser Termin liegt in der Vergangenheit.")
    with db.transaktion(con):
        z = con.execute("SELECT projekt_id FROM buchung WHERE projektzeit_id = ? AND datum = ? AND uhrzeit = ? AND aktiv = 1",
                        (regel_id, t["datum"], uhrzeit)).fetchone()
        if z is not None:
            if z[0] == pid:
                return
            raise ProjektFehler("Dieser Termin ist schon vergeben. Bitte einen anderen wählen.")
        alt = con.execute("SELECT * FROM buchung WHERE projekt_id = ? AND woche = ? AND aktiv = 1", (pid, t["woche"])).fetchone()
        if alt is not None:
            if team:
                alt_tag = _tag_der_buchung(con, alt)
                if alt_tag is not None and jetzt >= alt_tag["schluss"]:
                    raise ProjektFehler("Euer Termin steht fest: Umbuchen ging nur bis %s." % zeitpunkt_text(alt_tag["schluss"]))
            con.execute("UPDATE buchung SET aktiv = 0 WHERE id = ?", (alt["id"],))
        con.execute("INSERT INTO buchung (projekt_id, projektzeit_id, datum, uhrzeit, woche, zeit, wer_art, wer) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (pid, regel_id, t["datum"], uhrzeit, t["woche"], jetzt, wer_art, wer))
        db.ereignis(con, pid, wer_art, wer, "termin_gebucht", datum=t["datum"], uhrzeit=uhrzeit,
                    alt_datum=alt["datum"] if alt is not None else None, alt_uhrzeit=alt["uhrzeit"] if alt is not None else None)


def stornieren(con, pid, wer_art, wer, woche):
    p = _projekt(con, pid)
    if p["archiviert"]:
        raise ProjektFehler("Das Projekt ist archiviert.")
    with db.transaktion(con):
        b = con.execute("SELECT * FROM buchung WHERE projekt_id = ? AND woche = ? AND aktiv = 1", (pid, str(woche or ""))).fetchone()
        if b is None:
            raise ProjektFehler("In dieser Woche ist kein Termin gebucht.")
        if wer_art == "team":
            t = _tag_der_buchung(con, b)
            if t is not None and db.jetzt() >= t["schluss"]:
                raise ProjektFehler("Euer Termin steht fest: Absagen ging nur bis %s." % zeitpunkt_text(t["schluss"]))
        con.execute("UPDATE buchung SET aktiv = 0 WHERE id = ?", (b["id"],))
        db.ereignis(con, pid, wer_art, wer, "termin_storniert", datum=b["datum"], uhrzeit=b["uhrzeit"])


def _buchungen_pruefen(con, wer, wer_art="lehrkraft"):
    """Nach einer Aenderung an Regeln, Ausfaellen, Ferien oder Tagen: kuenftige Buchungen, deren Termin es nicht mehr
    gibt, aufheben und im Projekt vermerken. Laeuft in der Transaktion des Aufrufers."""
    heute = _heute().isoformat()
    for b in con.execute("SELECT b.*, p.klasse FROM buchung b JOIN projekt p ON p.id = b.projekt_id "
                         "WHERE b.aktiv = 1 AND b.datum >= ?", (heute,)).fetchall():
        p = _projekt(con, b["projekt_id"])
        tag = datetime.date.fromisoformat(b["datum"])
        t = next((x for x in projekt_tage(con, p, tag, tag) if x["regel_id"] == b["projektzeit_id"]), None)
        if t is not None and b["uhrzeit"] in plaetze(t):
            continue
        # vor 0.21.3 gebuchtes Ausweichen zu einer anderen Lehrkraft: bleibt bestehen, solange es den Termin gibt
        if t is not None and t.get("nur_haupt") and b["uhrzeit"] in plaetze(dict(t, ohne_besprechung=None)):
            continue
        grund = "Termin gibt es nicht mehr"
        r = con.execute("SELECT * FROM projektzeit WHERE id = ?", (b["projektzeit_id"],)).fetchone()
        if t is not None and t.get("bei"):   # die Hauptbetreuung hat in dieser Woche Termine
            grund = t["ohne_besprechung"]
        elif r is not None:
            alle = tage(con, [_regel(r)], tag, tag)
            if alle and alle[0]["entfaellt"]:
                grund = alle[0]["entfaellt"]
            elif alle and alle[0]["ohne_besprechung"]:
                grund = alle[0]["ohne_besprechung"] if alle[0]["ohne_besprechung"] == KEINE else "%s (%s)" % (KEINE, alle[0]["ohne_besprechung"])
        con.execute("UPDATE buchung SET aktiv = 0 WHERE id = ?", (b["id"],))
        db.ereignis(con, b["projekt_id"], wer_art, wer, "termin_entfallen", datum=b["datum"], uhrzeit=b["uhrzeit"], grund=grund)


# --- Regeln, Tage, Ausfaelle, Ferien verwalten (Lehrkraft) ---

def _regel_pruefen(con, lehrkraft_id, d, ohne=None):
    w = {
        "klasse": _text(d.get("klasse"), "eine Klasse", 30),
        "wochentag": _ganz(d.get("wochentag"), "den Wochentag", 0, 5),
        "rhythmus": d.get("rhythmus") or "jede",
        "von": _uhrzeit(d.get("von"), "den Beginn der Projektzeit"),
        "bis": _uhrzeit(d.get("bis"), "das Ende der Projektzeit"),
        "fenster_von": _uhrzeit(d.get("fenster_von"), "den Beginn des Besprechungsfensters"),
        "fenster_bis": _uhrzeit(d.get("fenster_bis"), "das Ende des Besprechungsfensters"),
        "laenge": _ganz(d.get("laenge"), "die Länge eines Termins (Minuten)", 5, 120),
        "schluss_tage": _ganz(d.get("schluss_tage", 1), "den Buchungsschluss (Tage vorher)", 0, 7),
        "schluss_zeit": _uhrzeit(d.get("schluss_zeit") or "18:00", "die Uhrzeit des Buchungsschlusses"),
        "gueltig_von": _datum(d.get("gueltig_von"), "den ersten Tag der Regel").isoformat(),
        "gueltig_bis": _datum(d.get("gueltig_bis"), "den letzten Tag der Regel").isoformat(),
        "besprechung": d.get("besprechung") or "pflicht",
    }
    if w["besprechung"] not in BESPRECHUNG:
        raise ProjektFehler("Bitte bei der Besprechung Pflicht, freiwillig oder keine wählen.")
    if w["rhythmus"] not in RHYTHMEN:
        raise ProjektFehler("Unbekannter Rhythmus.")
    if _min(w["bis"]) <= _min(w["von"]):
        raise ProjektFehler("Die Projektzeit endet vor ihrem Beginn.")
    if _min(w["fenster_bis"]) - _min(w["fenster_von"]) < w["laenge"]:
        raise ProjektFehler("Ins Besprechungsfenster passt kein einziger Termin.")
    if w["schluss_tage"] == 0 and w["schluss_zeit"] > w["fenster_von"]:
        raise ProjektFehler("Der Buchungsschluss liegt nach dem ersten Termin des Tages.")
    if w["gueltig_bis"] < w["gueltig_von"]:
        raise ProjektFehler("Die Regel endet vor ihrem Beginn.")
    if (datetime.date.fromisoformat(w["gueltig_bis"]) - datetime.date.fromisoformat(w["gueltig_von"])).days > 400:
        raise ProjektFehler("Eine Regel gilt höchstens ein Schuljahr.")
    for r in con.execute("SELECT * FROM projektzeit WHERE lehrkraft_id = ? AND aktiv = 1 AND wochentag = ? AND id != ?",
                         (lehrkraft_id, w["wochentag"], ohne or -1)):
        if r["gueltig_bis"] < w["gueltig_von"] or r["gueltig_von"] > w["gueltig_bis"]:
            continue
        if "jede" not in (r["rhythmus"], w["rhythmus"]) and r["rhythmus"] != w["rhythmus"]:
            continue
        if "keine" in (r["besprechung"], w["besprechung"]):   # ohne Besprechung belegt die Regel kein Fenster
            continue
        if _min(r["fenster_bis"]) <= _min(w["fenster_von"]) or _min(w["fenster_bis"]) <= _min(r["fenster_von"]):
            continue
        raise ProjektFehler("Das Besprechungsfenster überschneidet sich mit deiner Projektzeit %s (%s, %s bis %s)."
                            % (r["klasse"], TAGE[r["wochentag"]], r["fenster_von"], r["fenster_bis"]))
    return w


def _eigene_regel(con, konto, rid):
    try:
        rid = int(rid)
    except (TypeError, ValueError):
        raise ProjektFehler("Ungültige Projektzeit.")
    r = con.execute("SELECT * FROM projektzeit WHERE id = ?", (rid,)).fetchone()
    if r is None or (r["lehrkraft_id"] != konto["id"] and konto["rolle"] != "admin"):
        raise ProjektFehler("Diese Projektzeit gibt es nicht.")
    return r


def regel_anlegen(con, konto, d):
    with db.transaktion(con):
        w = _regel_pruefen(con, konto["id"], d)
        rid = con.execute("INSERT INTO projektzeit (lehrkraft_id, %s, erstellt) VALUES (?, %s, ?)"
                          % (", ".join(REGEL_FELDER), ", ".join("?" * len(REGEL_FELDER))),
                          [konto["id"]] + [w[k] for k in REGEL_FELDER] + [db.jetzt()]).lastrowid
        db.ereignis(con, None, "lehrkraft", konto["kuerzel"], "projektzeit_neu", projektzeit_id=rid, **w)
        _buchungen_pruefen(con, konto["kuerzel"])
    return rid


def regel_aendern(con, konto, rid, d):
    """Aendert eine Regel. {'aktiv': false} beendet sie (sie bleibt gespeichert, kuenftige Buchungen entfallen)."""
    r = _eigene_regel(con, konto, rid)
    with db.transaktion(con):
        if d.get("aktiv") is False:
            con.execute("UPDATE projektzeit SET aktiv = 0 WHERE id = ?", (r["id"],))
            db.ereignis(con, None, "lehrkraft", konto["kuerzel"], "projektzeit_beendet", projektzeit_id=r["id"], klasse=r["klasse"])
        else:
            w = _regel_pruefen(con, r["lehrkraft_id"], dict({k: r[k] for k in REGEL_FELDER}, **d), ohne=r["id"])
            con.execute("UPDATE projektzeit SET %s WHERE id = ?" % ", ".join("%s = ?" % k for k in REGEL_FELDER),
                        [w[k] for k in REGEL_FELDER] + [r["id"]])
            db.ereignis(con, None, "lehrkraft", konto["kuerzel"], "projektzeit_geaendert", projektzeit_id=r["id"], **w)
        _buchungen_pruefen(con, konto["kuerzel"])


def tag_anpassen(con, konto, rid, datum, d):
    """Einen einzelnen Projekttag anpassen (Fenster, Terminlaenge, Besprechung Pflicht/freiwillig abweichend von der
    Projektzeit), ohne Besprechung stattfinden lassen, streichen oder zuruecksetzen. Ohne Besprechung: das Projekt
    laeuft, gebuchte Termine des Tags werden abgesagt (nicht geloescht)."""
    r = _eigene_regel(con, konto, rid)
    tag = _datum(datum)
    if not _greift(_regel(r), tag):
        raise ProjektFehler("An diesem Tag greift die Projektzeit nicht.")
    ohne, modus = 0, None
    if d.get("zuruecksetzen"):
        werte = (0, None, None, None, "")
    elif d.get("gestrichen"):
        werte = (1, None, None, None, _text(d.get("grund"), "einen Grund", 120))
    elif d.get("ohne_besprechung"):
        werte, ohne = (0, None, None, None, _text(d.get("grund"), "einen Grund", 120, pflicht=False)), 1
    else:
        fv = _uhrzeit(d.get("fenster_von") or r["fenster_von"], "den Beginn des Besprechungsfensters")
        fb = _uhrzeit(d.get("fenster_bis") or r["fenster_bis"], "das Ende des Besprechungsfensters")
        laenge = _ganz(d.get("laenge") or r["laenge"], "die Länge eines Termins (Minuten)", 5, 120)
        if _min(fb) - _min(fv) < laenge:
            raise ProjektFehler("Ins Besprechungsfenster passt kein einziger Termin.")
        modus = d.get("besprechung") or None   # None: wie die Projektzeit
        if modus not in (None, "pflicht", "freiwillig"):
            raise ProjektFehler("Bitte bei der Besprechung Pflicht oder freiwillig wählen.")
        if modus == r["besprechung"]:
            modus = None
        # nur geaenderte Zeiten speichern, damit eine spaetere Aenderung der Projektzeit weiter gilt
        fv, fb, laenge = (None if fv == r["fenster_von"] else fv), (None if fb == r["fenster_bis"] else fb), (None if laenge == r["laenge"] else laenge)
        werte = (0, fv, fb, laenge, _text(d.get("grund"), "einen Grund", 120, pflicht=False))
    with db.transaktion(con):
        con.execute("INSERT INTO projekttag (projektzeit_id, datum, gestrichen, fenster_von, fenster_bis, laenge, grund, ohne_besprechung, "
                    "besprechung) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?) ON CONFLICT (projektzeit_id, datum) DO UPDATE SET "
                    "gestrichen = excluded.gestrichen, fenster_von = excluded.fenster_von, fenster_bis = excluded.fenster_bis, "
                    "laenge = excluded.laenge, grund = excluded.grund, ohne_besprechung = excluded.ohne_besprechung, "
                    "besprechung = excluded.besprechung", (r["id"], tag.isoformat()) + werte + (ohne, modus))
        db.ereignis(con, None, "lehrkraft", konto["kuerzel"], "projekttag_angepasst", projektzeit_id=r["id"], datum=tag.isoformat(),
                    gestrichen=bool(werte[0]), fenster_von=werte[1], fenster_bis=werte[2], laenge=werte[3], grund=werte[4],
                    ohne_besprechung=bool(ohne), besprechung=modus, zurueckgesetzt=bool(d.get("zuruecksetzen")))
        _buchungen_pruefen(con, konto["kuerzel"])


def _zeitraum(d):
    von, bis = _datum(d.get("von"), "den ersten Tag"), _datum(d.get("bis") or d.get("von"), "den letzten Tag")
    if bis < von:
        raise ProjektFehler("Der Zeitraum endet vor seinem Beginn.")
    if (bis - von).days > 120:
        raise ProjektFehler("Der Zeitraum ist zu lang (höchstens 120 Tage).")
    return von.isoformat(), bis.isoformat()


def ausfall_anlegen(con, konto, d):
    von, bis = _zeitraum(d)
    grund = _text(d.get("grund"), "einen Grund", 120)
    klasse = _text(d.get("klasse"), "eine Klasse", 30, pflicht=False)
    with db.transaktion(con):
        aid = con.execute("INSERT INTO ausfall (lehrkraft_id, klasse, von, bis, grund, erstellt) VALUES (?, ?, ?, ?, ?, ?)",
                          (konto["id"], klasse, von, bis, grund, db.jetzt())).lastrowid
        db.ereignis(con, None, "lehrkraft", konto["kuerzel"], "ausfall_neu", ausfall_id=aid, von=von, bis=bis, klasse=klasse, grund=grund)
        _buchungen_pruefen(con, konto["kuerzel"])
    return aid


def ausfall_entfernen(con, konto, aid):
    z = con.execute("SELECT * FROM ausfall WHERE id = ?", (aid,)).fetchone()
    if z is None or (z["lehrkraft_id"] != konto["id"] and konto["rolle"] != "admin"):
        raise ProjektFehler("Diesen Ausfall gibt es nicht.")
    with db.transaktion(con):
        con.execute("UPDATE ausfall SET aktiv = 0 WHERE id = ?", (z["id"],))
        db.ereignis(con, None, "lehrkraft", konto["kuerzel"], "ausfall_entfernt", ausfall_id=z["id"], grund=z["grund"])


def besprechungsfrei_anlegen(con, konto, d):
    """Zeitraum ohne Besprechung fuer eine Klasse (ohne Klasse: alle eigenen Projektzeiten). Die Projekttage finden statt."""
    von, bis = _zeitraum(d)
    grund = _text(d.get("grund"), "einen Grund", 120, pflicht=False)
    klasse = _text(d.get("klasse"), "eine Klasse", 30, pflicht=False)
    with db.transaktion(con):
        fid = con.execute("INSERT INTO besprechungsfrei (lehrkraft_id, klasse, von, bis, grund, erstellt) VALUES (?, ?, ?, ?, ?, ?)",
                          (konto["id"], klasse, von, bis, grund, db.jetzt())).lastrowid
        db.ereignis(con, None, "lehrkraft", konto["kuerzel"], "besprechungsfrei_neu", besprechungsfrei_id=fid, von=von, bis=bis,
                    klasse=klasse, grund=grund)
        _buchungen_pruefen(con, konto["kuerzel"])
    return fid


def besprechungsfrei_entfernen(con, konto, fid):
    z = con.execute("SELECT * FROM besprechungsfrei WHERE id = ? AND aktiv = 1", (fid,)).fetchone()
    if z is None or (z["lehrkraft_id"] != konto["id"] and konto["rolle"] != "admin"):
        raise ProjektFehler("Diesen Zeitraum gibt es nicht.")
    with db.transaktion(con):
        con.execute("UPDATE besprechungsfrei SET aktiv = 0 WHERE id = ?", (z["id"],))
        db.ereignis(con, None, "lehrkraft", konto["kuerzel"], "besprechungsfrei_entfernt", besprechungsfrei_id=z["id"],
                    von=z["von"], bis=z["bis"], grund=z["grund"])


def betroffene_buchungen(con, konto, d):
    """Welche kuenftigen Buchungen eine Ausnahme absagen wuerde, bevor die Lehrkraft sie speichert.
    Ein Tag: regel_id + datum. Ein Zeitraum: von, bis und freiwillig klasse (eigene Projektzeiten)."""
    heute = _heute().isoformat()
    if d.get("regel_id") is not None:
        r = _eigene_regel(con, konto, d.get("regel_id"))
        datum = _datum(d.get("datum")).isoformat()
        zeilen = con.execute("SELECT b.datum, b.uhrzeit, p.titel FROM buchung b JOIN projekt p ON p.id = b.projekt_id "
                             "WHERE b.aktiv = 1 AND b.projektzeit_id = ? AND b.datum = ? AND b.datum >= ? ORDER BY b.uhrzeit",
                             (r["id"], datum, heute)).fetchall()
    else:
        von, bis = _zeitraum(d)
        klasse = (d.get("klasse") or "").strip()
        zeilen = [z for z in con.execute(
            "SELECT b.datum, b.uhrzeit, p.titel, pz.klasse FROM buchung b JOIN projekt p ON p.id = b.projekt_id "
            "JOIN projektzeit pz ON pz.id = b.projektzeit_id WHERE b.aktiv = 1 AND pz.lehrkraft_id = ? AND b.datum BETWEEN ? AND ? "
            "AND b.datum >= ? ORDER BY b.datum, b.uhrzeit", (konto["id"], von, bis, heute)) if not klasse or _gleich(z["klasse"], klasse)]
    return [{"team": z["titel"], "datum": z["datum"], "uhrzeit": z["uhrzeit"]} for z in zeilen]


def ferien_anlegen(con, konto, d):
    von, bis = _zeitraum(d)
    name = _text(d.get("name"), "einen Namen (z. B. Herbstferien)", 80)
    with db.transaktion(con):
        fid = con.execute("INSERT INTO ferien (von, bis, name) VALUES (?, ?, ?)", (von, bis, name)).lastrowid
        db.ereignis(con, None, "lehrkraft", konto["kuerzel"], "ferien_neu", ferien_id=fid, von=von, bis=bis, name=name)
        _buchungen_pruefen(con, konto["kuerzel"])
    return fid


def ferien_entfernen(con, konto, fid):
    z = con.execute("SELECT * FROM ferien WHERE id = ? AND aktiv = 1", (fid,)).fetchone()
    if z is None:
        raise ProjektFehler("Diese Ferien gibt es nicht.")
    with db.transaktion(con):
        con.execute("UPDATE ferien SET aktiv = 0 WHERE id = ?", (z["id"],))
        db.ereignis(con, None, "lehrkraft", konto["kuerzel"], "ferien_entfernt", ferien_id=z["id"], name=z["name"])


# --- Uebersicht der Lehrkraft ---

def _betreute_projekte(con, konto, regel):
    """Laufende Projekte der Klasse, die die Lehrkraft der Regel betreut."""
    return [p for p in con.execute("SELECT p.* FROM projekt p JOIN projekt_lehrkraft pl ON pl.projekt_id = p.id "
                                   "WHERE pl.lehrkraft_id = ? AND p.archiviert = 0 ORDER BY p.titel", (regel["lehrkraft_id"],))
            if _gleich(p["klasse"], regel["klasse"])]


def uebersicht(con, konto, von, wochen=4):
    """Eigene Projektzeiten, Ausfaelle, Ferien und die Projekttage der naechsten Wochen mit Belegung."""
    von = montag(_datum(von) if von else _heute())
    bis = von + (7 * wochen - 1) * TAG
    regeln = [_regel(z) for z in con.execute("SELECT * FROM projektzeit WHERE lehrkraft_id = ? ORDER BY aktiv DESC, wochentag, "
                                             "fenster_von", (konto["id"],))]
    aktive = [r for r in regeln if r["aktiv"]]
    alle = tage(con, aktive, von, bis)
    projekte_je_regel = {r["id"]: _betreute_projekte(con, konto, r) for r in aktive}
    haupt_je_projekt = {p["id"]: hauptbetreuung(con, p) for ps in projekte_je_regel.values() for p in ps}
    belegt, gebucht = {}, set()
    for z in con.execute("SELECT b.*, p.titel FROM buchung b JOIN projekt p ON p.id = b.projekt_id WHERE b.aktiv = 1 "
                         "AND b.datum BETWEEN ? AND ?", (von.isoformat(), bis.isoformat())):
        belegt[(z["projektzeit_id"], z["datum"], z["uhrzeit"])] = z
        gebucht.add((z["projekt_id"], z["woche"]))
    jetzt = db.jetzt()
    tage_aus = []
    for t in alle:
        liste = []
        if not t["entfaellt"]:
            for u in plaetze(t):
                z = belegt.get((t["regel_id"], t["datum"], u))
                liste.append({"uhrzeit": u, "projekt_id": z["projekt_id"] if z else None, "team": z["titel"] if z else None,
                              "von_lehrkraft": bool(z) and z["wer_art"] == "lehrkraft",
                              "vergangen": t["datum"] + "T" + u < jetzt[:16]})
        # Projekte mit einer anderen Hauptbetreuung buchen hier hoechstens freiwillig: nicht als "ohne Termin" zeigen
        ohne = [{"id": p["id"], "titel": p["titel"]} for p in projekte_je_regel[t["regel_id"]]
                if p["start"] <= t["woche"] <= p["ende"] and (p["id"], t["woche"]) not in gebucht
                and haupt_je_projekt[p["id"]] in (None, t["lehrkraft_id"])]
        tage_aus.append(dict(t, plaetze=liste, ohne_termin=[] if t["entfaellt"] or t["ohne_besprechung"] else ohne,
                             projekte=len(projekte_je_regel[t["regel_id"]])))
    return {
        "von": von.isoformat(), "bis": bis.isoformat(), "jetzt": jetzt,
        "regeln": [dict(r, projekte=[p["titel"] for p in _betreute_projekte(con, konto, r)]) for r in regeln],
        "tage": tage_aus,
        "ausfaelle": [{"id": z["id"], "klasse": z["klasse"], "von": z["von"], "bis": z["bis"], "grund": z["grund"]}
                      for z in con.execute("SELECT * FROM ausfall WHERE lehrkraft_id = ? AND aktiv = 1 AND bis >= ? ORDER BY von",
                                           (konto["id"], (_heute() - 30 * TAG).isoformat()))],
        "besprechungsfrei": [{"id": z["id"], "klasse": z["klasse"], "von": z["von"], "bis": z["bis"], "grund": z["grund"]}
                             for z in con.execute("SELECT * FROM besprechungsfrei WHERE lehrkraft_id = ? AND aktiv = 1 AND bis >= ? "
                                                  "ORDER BY von", (konto["id"], (_heute() - 30 * TAG).isoformat()))],
        "ferien": [{"id": z["id"], "von": z["von"], "bis": z["bis"], "name": z["name"], "quelle": z["quelle"]}
                   for z in con.execute("SELECT * FROM ferien WHERE aktiv = 1 AND bis >= ? ORDER BY von",
                                        ((_heute() - 30 * TAG).isoformat(),))],
        "klassen": sorted({p["klasse"] for p in con.execute(
            "SELECT p.klasse FROM projekt p JOIN projekt_lehrkraft pl ON pl.projekt_id = p.id "
            "WHERE pl.lehrkraft_id = ? AND p.archiviert = 0", (konto["id"],))}),
    }


# --- Warnungen ---

def _abgesagt(con, pid, woche):
    """Der zuletzt von der Lehrkraft (Ferien, Ausfall, Tag ohne Besprechung ...) aufgehobene Termin dieser Woche."""
    ende = (montag(woche) + 6 * TAG).isoformat()
    for (daten,) in con.execute("SELECT daten FROM ereignis WHERE projekt_id = ? AND art = 'termin_entfallen' ORDER BY id DESC", (pid,)):
        x = json.loads(daten)
        if woche <= x.get("datum", "") <= ende:
            return x
    return None


def _keine_besprechung(con, pid, woche, tage_w):
    """Hinweis fuers Team: in dieser Woche keine Besprechung; war schon ein Termin gebucht, steht er mit Uhrzeit dabei."""
    abgesagt = _abgesagt(con, pid, woche)
    grund = _gruende(tage_w)
    zusatz = "" if grund == KEINE else " (%s)" % grund
    if abgesagt is not None:
        text = "Eure Besprechung am %s, %s entfällt%s. In %s gibt es keine Besprechung." % (
            tag_text(abgesagt["datum"]), abgesagt["uhrzeit"], zusatz, kw_text(woche))
    else:
        text = "In %s gibt es keine Besprechung%s. Das Projekt läuft weiter, die Ampeln braucht es trotzdem." % (kw_text(woche), zusatz)
    return {"art": "keine_besprechung", "stufe": "hinweis", "woche": woche, "text": text}


def warnungen(con, pid):
    """Was fuer ein Projekt gerade zu tun ist. stufe 'warnung' sehen Team und Lehrkraft, 'hinweis' nur das Team,
    'intern' nur die Lehrkraft (rote Ampel)."""
    p = _projekt(con, pid)
    if p["archiviert"]:
        return []
    jetzt = db.jetzt()
    heute = _heute()
    diese = montag(heute).isoformat()
    liste = []
    aufgaben = con.execute("SELECT * FROM aufgabe WHERE projekt_id = ? AND verworfen = 0 ORDER BY pos, id", (pid,)).fetchall()
    zellen = {}
    for z in con.execute("SELECT z.* FROM zelle z JOIN aufgabe a ON a.id = z.aufgabe_id WHERE a.projekt_id = ?", (pid,)):
        zellen[(z["aufgabe_id"], z["woche"])] = z

    alle = projekt_tage(con, p, montag(heute), montag(heute) + 20 * TAG)   # drei ganze Wochen
    kommend = [t for t in alle if t["datum"] >= heute.isoformat()]
    wochen = {t["woche"] for t in alle if t["woche"] == diese}
    if kommend:
        wochen.add(kommend[0]["woche"])
        mit = next((t for t in kommend if not t["ohne_besprechung"]), None)   # faellt die naechste aus: die danach
        if mit is not None:
            wochen.add(mit["woche"])
    buchungen = {b["woche"]: b for b in con.execute("SELECT * FROM buchung WHERE projekt_id = ? AND aktiv = 1", (pid,))}
    for w in sorted(wochen):
        b = buchungen.get(w)
        tage_w = [t for t in alle if t["woche"] == w]
        schluss = _wochen_schluss(tage_w, b)
        vorbei = jetzt >= schluss
        mit_besprechung = [t for t in tage_w if not t["ohne_besprechung"]]
        pflicht = [t for t in mit_besprechung if not t["freiwillig"]]
        if not mit_besprechung:
            if b is None:   # ein vor 0.21.3 gebuchter Ausweich-Termin bleibt, dann kein "keine Besprechung"
                liste.append(_keine_besprechung(con, pid, w, tage_w))
        elif b is None and not pflicht:   # nur freiwillige Termine: ein Hinweis, solange man buchen kann, nie eine Warnung
            frist = _wochen_schluss(mit_besprechung, None)
            if jetzt < frist:
                liste.append({"art": "termin_freiwillig", "stufe": "hinweis", "woche": w,
                              "text": "In %s ist die Besprechung freiwillig. Wenn ihr eine braucht: buchen bis %s." % (
                                  kw_text(w), zeitpunkt_text(frist))})
        elif b is None:
            frist = _wochen_schluss(pflicht, None)
            abgesagt = _abgesagt(con, pid, w)
            if abgesagt is not None and abgesagt["datum"] >= heute.isoformat():
                liste.append({"art": "termin_abgesagt", "stufe": "hinweis", "woche": w,
                              "text": "Eure Besprechung am %s, %s entfällt: %s.%s" % (
                                  tag_text(abgesagt["datum"]), abgesagt["uhrzeit"], abgesagt.get("grund") or "abgesagt",
                                  " Bitte einen anderen Termin buchen." if jetzt < frist else "")})
            if jetzt < frist:
                liste.append({"art": "termin_offen", "stufe": "hinweis", "woche": w,
                              "text": "Noch kein Besprechungstermin für %s. Buchen bis %s." % (kw_text(w), zeitpunkt_text(frist))})
            elif abgesagt is None:   # hatte das Team gebucht und die Lehrkraft abgesagt, gibt es keine Warnung
                liste.append({"art": "termin_fehlt", "stufe": "warnung", "woche": w, "schluessel": "termin_fehlt:" + w,
                              "text": "Kein Besprechungstermin für %s gebucht (Buchungsschluss war %s)." % (kw_text(w), zeitpunkt_text(frist))})
        # Ampeln: fuer die Woche, in der der Buchungsschluss liegt (fruehere geht nicht, spaetere noch nicht)
        aw = montag(schluss[:10]).isoformat()
        if aw > diese:
            continue
        offen = [a for a in aufgaben if not a["erledigt"] and (a["id"], aw) in zellen and zellen[(a["id"], aw)]["plan"]
                 and not zellen[(a["id"], aw)]["ampel"]]
        if offen:
            n = "%d Tätigkeit%s" % (len(offen), "" if len(offen) == 1 else "en")
            if vorbei:
                liste.append({"art": "nicht_aktualisiert", "stufe": "warnung", "woche": aw, "schluessel": "nicht_aktualisiert:" + aw,
                              "text": "%s ohne Ampel für %s zum Buchungsschluss." % (n, kw_text(aw))})
            else:
                liste.append({"art": "ampel_offen", "stufe": "hinweis", "woche": aw,
                              "text": "%s brauch%s noch eine Ampel für %s, bis %s." % (n, "t" if len(offen) == 1 else "en",
                                                                                     kw_text(aw), zeitpunkt_text(schluss))})
    rot = [a for a in aufgaben if (a["id"], diese) in zellen and zellen[(a["id"], diese)]["ampel"] == "r"]
    if rot:
        problem = con.execute("SELECT problem FROM problem WHERE aufgabe_id = ? AND woche = ? AND ampel = 'r' ORDER BY id DESC",
                              (rot[0]["id"], diese)).fetchone()
        liste.append({"art": "rote_ampel", "stufe": "intern", "woche": diese,
                      "text": "Rot in %s: „%s“%s%s." % (kw_text(diese), rot[0]["titel"], ": " + problem[0] if problem else "",
                                                       " und %d weitere" % (len(rot) - 1) if len(rot) > 1 else "")})
    for e in con.execute("SELECT * FROM eintrag WHERE projekt_id = ? AND art = 'auftrag' AND verworfen = 0 AND erledigt IS NULL "
                         "AND frist < ? ORDER BY frist", (pid, heute.isoformat())):
        liste.append({"art": "auftrag_ueberfaellig", "stufe": "warnung", "eintrag_id": e["id"],
                      "text": "Auftrag „%s“ seit %s überfällig." % (md.klartext(e["text"]), tag_text(e["frist"]))})
    for a in aufgaben:
        if a["ende"] and not a["erledigt"] and a["ende"] < diese:
            liste.append({"art": "endtermin", "stufe": "warnung", "aufgabe_id": a["id"],
                          "text": "„%s“: Endtermin %s überschritten, nicht erledigt." % (a["titel"], kw_text(a["ende"]))})
    from . import anfragen, bestellung   # hier, weil beide ueber besprechung wieder termine brauchen
    liste += anfragen.warnungen(con, pid) + bestellung.warnungen(con, pid)
    ohne = [a for a in aufgaben if not a["verantwortlich_id"] and (a["ende"] or any(
        k[0] == a["id"] and z["plan"] for k, z in zellen.items()))]
    if ohne:
        liste.append({"art": "verantwortlich_fehlt", "stufe": "hinweis",
                      "text": "%d geplante Tätigkeit%s ohne Verantwortlichen." % (len(ohne), "" if len(ohne) == 1 else "en")})
    h = haupt_ohne_zeit(con, p)
    if h:
        liste.append({"art": "haupt_ohne_zeit", "stufe": "intern",
                      "text": "Die Hauptbetreuung %s hat keine Projektzeit für die Klasse %s und wirkt deshalb nicht: die Teams "
                              "buchen bei allen betreuenden Lehrkräften. Unter „Termine“ eine Projektzeit für genau diese "
                              "Klasse anlegen." % (h, p["klasse"].strip())})
    erledigt = {z[0] for z in con.execute("SELECT schluessel FROM warnung_erledigt WHERE projekt_id = ?", (pid,))}
    return [w for w in liste if w.get("schluessel") not in erledigt]


def warnung_erledigen(con, pid, wer, schluessel):
    """Die Lehrkraft blendet eine Warnung der Woche aus (kein Termin gebucht, Ampeln fehlen): fuer alle, gespeichert mit
    Kuerzel und Zeit. Nur Warnungen, die gerade anstehen und einen Schluessel haben."""
    w = next((w for w in warnungen(con, pid) if w.get("schluessel") == schluessel), None)
    if w is None:
        raise ProjektFehler("Diese Warnung gibt es nicht mehr.")
    with db.transaktion(con):
        con.execute("INSERT INTO warnung_erledigt (projekt_id, schluessel, wer, zeit) VALUES (?, ?, ?, ?)",
                    (pid, schluessel, wer, db.jetzt()))
        db.ereignis(con, pid, "lehrkraft", wer, "warnung_erledigt", schluessel=schluessel, text=w["text"])


def haupt_ohne_zeit(con, p):
    """Kuerzel der Hauptbetreuung, wenn sie gesetzt ist und noch betreut, aber fuer die Klasse keine aktive Projektzeit
    hat (dann wird sie still uebergangen, siehe hauptbetreuung); sonst None."""
    hid = p["hauptbetreuung"]
    if not hid or not con.execute("SELECT 1 FROM projekt_lehrkraft WHERE projekt_id = ? AND lehrkraft_id = ?",
                                  (p["id"], hid)).fetchone():
        return None
    regeln = projekt_regeln(con, p)
    if not regeln or hauptbetreuung(con, p, regeln) is not None:   # ganz ohne Projektzeit sagt das schon die Projektseite
        return None
    z = con.execute("SELECT kuerzel FROM lehrkraft WHERE id = ?", (hid,)).fetchone()
    return z[0].upper() if z else "?"


# --- Version zum Buchungsschluss (laeuft jede Minute im Server) ---

def faellige_versionen(con):
    """Friert fuer jedes laufende Projekt den Stand ein, sobald der Buchungsschluss einer Woche erreicht ist.
    Eine Version je Projekt und Woche. War der Server zum Buchungsschluss aus, holt er das hoechstens 2 Tage spaeter
    nach (sonst waere der eingefrorene Stand irrefuehrend). Rueckgabe: Anzahl neuer Versionen."""
    jetzt = db.jetzt()
    jetzt_dt = datetime.datetime.fromisoformat(jetzt)
    heute = _heute()
    neu = 0
    for p in con.execute("SELECT * FROM projekt WHERE archiviert = 0").fetchall():
        # ganze Wochen, damit der Buchungsschluss je Woche stimmt (er kann bis zu 7 Tage vor dem Projekttag liegen)
        alle = projekt_tage(con, p, montag(heute - 9 * TAG), montag(heute + 8 * TAG) + 6 * TAG)
        if not alle:
            continue
        buchungen = {b["woche"]: b for b in con.execute("SELECT * FROM buchung WHERE projekt_id = ? AND aktiv = 1", (p["id"],))}
        for w in sorted({t["woche"] for t in alle}):
            schluss = _wochen_schluss([t for t in alle if t["woche"] == w], buchungen.get(w))
            if not schluss <= jetzt or schluss < p["erstellt"]:
                continue
            if jetzt_dt - datetime.datetime.fromisoformat(schluss) > 2 * TAG:
                continue
            name = "Buchungsschluss %s (%s)" % (kw_text(w), zeitpunkt_text(schluss))
            if sheet.version_anlegen(con, p["id"], "buchungsschluss", name, "system", "System", woche=w):
                neu += 1
    return neu
