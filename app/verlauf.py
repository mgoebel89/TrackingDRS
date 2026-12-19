"""Verlauf eines Projekts, je Woche zusammengefasst (0.30.0): Reiter "Projekt & Team", Projektbericht und PDF.

Jedes Ereignis bekommt seinen Text (dieselben Woerter wie T.verlaufText in web/gemeinsam.js; ein Test prueft, dass
beide dieselben Arten kennen) und einen Bereich. Je Woche (Montag) und Bereich entsteht eine Zeile mit Zahlen, etwa
"4 Ampeln (2 grün, 1 gelb, 1 rot) · 2 Tätigkeiten neu". Wochen ohne Ereignis zwischen Projektbeginn und heute stehen
mit "keine Einträge" (oder dem Namen der Ferien) dabei, damit man stille Wochen sieht.
"""
import collections
import datetime
import json

from . import db, md, termine

TAGE = ["Mo", "Di", "Mi", "Do", "Fr", "Sa", "So"]
AMPEL = {"g": "grün", "y": "gelb", "r": "rot"}
EINTRAG = {"frage": "Frage", "thema": "Thema", "idee": "Idee", "auftrag": "Auftrag", "absprache": "Absprache", "meilenstein": "Meilenstein"}
ANFRAGE = {"rueckfrage": "Rückfrage", "ausleihe": "Ausleihe", "abnahme": "Abnahme", "bestellung": "Bestellliste"}
STATUS = {"beantwortet": "beantwortet", "bereitgelegt": "bereitgelegt", "ausgegeben": "ausgegeben", "zurueck": "zurückgegeben",
          "abgelehnt": "abgelehnt", "freigegeben": "freigegeben", "nachbessern": "nachbessern", "zurueckgezogen": "zurückgezogen",
          "neu": "erneut angefragt"}
ENTSCHEIDUNG = {"bestellen": "bestellt", "lager": "aus dem SchulLager", "firma": "über die Firma", "ersetzen": "ersetzt",
                "ablehnen": "abgelehnt"}
MITTEILUNG = {"hinweis": "Hinweis", "frage": "Frage an das Team", "wichtig": "Wichtig"}

# Reihenfolge der Bereiche in der Zusammenfassung
BEREICHE = [("sheet", "Tracking-Sheet"), ("besprechung", "Besprechung"), ("anfragen", "Anfragen"), ("bestellung", "Bestellung"),
            ("dateien", "Dateien"), ("projekt", "Projekt & Team")]
BEREICH = {}
for _b, _arten in {
    "sheet": "aufgabe_neu titel verantwortlich verworfen wiederhergestellt reihenfolge plan ende ampel meilenstein_neu "
             "meilenstein_geaendert problem_geaendert meilenstein_verworfen meilenstein_zurueck erledigt nicht_erledigt phase_umbenannt "
             "phase_neu phase_verschoben phase_entfernt phasen_standard oberpunkte_team version",
    "besprechung": "termin_gebucht termin_storniert termin_entfallen vorbereitung online_angelegt online_verschoben online_abgesagt "
                   "eintrag_neu eintrag_erledigt eintrag_offen eintrag_geaendert eintrag_haken postit_antwort eintrag_verworfen "
                   "eintrag_umgewandelt besprechung_abgeschlossen besprechung_wieder_aufgenommen besprechung_nachgetragen",
    "anfragen": "anfrage_neu anfrage_status anfrage_nachricht mitteilung_neu mitteilung_bestaetigt anfrage_wieder hilfe_gerufen "
                "hilfe_zurueck hilfe_erledigt",
    "bestellung": "sonderfenster position_neu position_geaendert position_gestrichen position_zurueck liste_eingereicht "
                  "position_entschieden position_status firma_zugesagt firma_nein firma_besorgt firma_nicht_besorgt",
    "dateien": "foto_neu foto_verworfen mindmap lastenheft_neu lastenheft_umbenannt lastenheft_geloescht lastenheft_zurueck "
               "dokument_neu dokument_entfernt",
}.items():
    for _a in _arten.split():
        BEREICH[_a] = _b


def _kurz_tag(iso):
    return termine.tag_text(iso)


def _tag_punkt(iso):
    return iso[8:10] + "." + iso[5:7] + "." if iso else "–"


def _kw(w):
    return termine.kw_text(w) if w else "keine"


def _klar(text):
    return md.klartext(text or "")


def text(e):
    """Text eines Ereignisses wie im Verlauf der Seite. e: art, daten (dict)."""
    d = e.get("daten") or {}
    a = e["art"]
    try:
        return _TEXTE[a](d) if a in _TEXTE else a
    except (KeyError, TypeError, AttributeError, ValueError, IndexError):
        return a


def _q(t):
    return "„%s“" % t


def _eintrag_geaendert(d):
    s = "%s geändert: %s" % (EINTRAG.get(d.get("eintragsart"), "Eintrag"), _q(_klar(d["text"])))
    if d.get("text") != d.get("text_alt"):
        s += " (vorher %s)" % _q(_klar(d.get("text_alt")))
    if "frist_alt" in d:
        s += ", Frist %s → %s" % (_tag_punkt(d["frist_alt"]), _tag_punkt(d.get("frist")))
    if "verantwortlich_alt" in d:
        s += ", verantwortlich %s → %s" % (d["verantwortlich_alt"] or "Team", d.get("verantwortlich") or "Team")
    return s


_TEXTE = {
    "projekt_angelegt": lambda d: "Projekt angelegt",
    "projekt_geaendert": lambda d: "Projekt geändert: " + ", ".join(
        {"titel": "Titel", "klasse": "Klasse", "schuljahr": "Schuljahr", "beschreibung": "Beschreibung", "start": "Start",
         "ende": "Ende"}.get(k, k) for k in d),
    "lehrkraefte_geaendert": lambda d: "Betreuung jetzt: " + ", ".join(k.upper() for k in d["lehrkraefte"]),
    "team_passwort": lambda d: "Gruppen-Passwort " + d["aktion"],
    "hauptbetreuung_geaendert": lambda d: "Hauptbetreuung jetzt: " + d["kuerzel"].upper() if d.get("kuerzel") else "Keine Hauptbetreuung mehr",
    "tags_geaendert": lambda d: "Tags jetzt: " + " ".join("#" + t for t in d["tags"]) if d.get("tags") else "Alle Tags entfernt",
    "test_geaendert": lambda d: "Als Testprojekt markiert" if d.get("test") else "Kein Testprojekt mehr",
    "mitglied_angelegt": lambda d: "Teammitglied %s hinzugefügt" % d["name"],
    "mitglied_geaendert": lambda d: "Teammitglied %s %s" % (d["name"], "geändert" if d.get("aktiv") else "deaktiviert"),
    "link_erneuert": lambda d: "Team-Link erneuert, der alte gilt nicht mehr",
    "archiviert": lambda d: "Projekt archiviert",
    "reaktiviert": lambda d: "Projekt wieder aktiv",
    "aufgabe_neu": lambda d: "Tätigkeit %s angelegt (%s)%s" % (_q(d["titel"]), d.get("phase"), ", verantwortlich " + d["kuerzel"] if d.get("kuerzel") else ""),
    "titel": lambda d: "umbenannt: %s → %s" % (_q(d["alt"]), _q(d["titel"])),
    "verantwortlich": lambda d: "%s: verantwortlich %s%s" % (_q(d["titel"]), d["alt"] + " → " if d.get("alt") else "", d.get("kuerzel")),
    "verworfen": lambda d: "%s verworfen" % _q(d["titel"]),
    "wiederhergestellt": lambda d: "%s wiederhergestellt" % _q(d["titel"]),
    "reihenfolge": lambda d: "%s verschoben" % _q(d["titel"]),
    "plan": lambda d: "%s: %s %s" % (_q(d["titel"]), ", ".join(termine.kw_text(w) for w in d["wochen"]),
                                     "geplant" if d.get("wert") else "nicht mehr geplant"),
    "ende": lambda d: "%s: Endtermin %s%s" % (_q(d["titel"]), _kw(d["alt"]) + " → " if d.get("alt") else "", _kw(d.get("woche"))),
    "ampel": lambda d: "%s: %s %s%s" % (_q(d["titel"]), termine.kw_text(d["woche"]), AMPEL.get(d.get("ampel"), "leer"),
                                        " – " + d["problem"] if d.get("problem") else ""),
    "meilenstein_neu": lambda d: "Meilenstein %s in %s" % (_q(d["titel"]), _kw(d.get("woche"))),
    "meilenstein_geaendert": lambda d: "Meilenstein %s heißt jetzt %s" % (_q(d["titel_alt"]), _q(d["titel"])) if d.get("titel_alt")
    else "Meilenstein %s: %s → %s" % (_q(d["titel"]), _kw(d.get("woche_alt")), _kw(d.get("woche"))),
    "problem_geaendert": lambda d: "%s: Problem geändert – %s → %s (%s) · vorher: %s → %s%s" % (
        _q(d["titel"]), d.get("problem"), d.get("massnahme"), d.get("verantwortlich"), d.get("problem_alt"), d.get("massnahme_alt"),
        " (%s)" % d["verantwortlich_alt"] if d.get("verantwortlich_alt") else ""),
    "meilenstein_verworfen": lambda d: "Meilenstein %s verworfen" % _q(d["titel"]),
    "meilenstein_zurueck": lambda d: "Meilenstein %s wiederhergestellt" % _q(d["titel"]),
    "erledigt": lambda d: "%s erledigt ✓" % _q(d["titel"]),
    "nicht_erledigt": lambda d: "%s doch nicht erledigt" % _q(d["titel"]),
    "termin_gebucht": lambda d: ("Termin umgebucht: %s %s → " % (_kurz_tag(d["alt_datum"]), d.get("alt_uhrzeit")) if d.get("alt_datum")
                                 else "Termin gebucht: ") + "%s %s" % (_kurz_tag(d["datum"]), d["uhrzeit"]),
    "termin_storniert": lambda d: "Termin %s %s abgesagt" % (_kurz_tag(d["datum"]), d["uhrzeit"]),
    "termin_entfallen": lambda d: "Termin %s %s entfällt: %s" % (_kurz_tag(d["datum"]), d["uhrzeit"], d.get("grund")),
    "vorbereitung": lambda d: "Stand für die %s eingetragen" % termine.besprechung_text(d["woche"]),
    "online_angelegt": lambda d: "Zusatzbesprechung angelegt: %s %s" % (_kurz_tag(d["datum"]), d["uhrzeit"]),
    "online_verschoben": lambda d: "Zusatzbesprechung verschoben: %s %s → %s %s" % (_kurz_tag(d["alt_datum"]), d["alt_uhrzeit"],
                                                                                 _kurz_tag(d["datum"]), d["uhrzeit"]),
    "online_abgesagt": lambda d: "Zusatzbesprechung %s %s abgesagt" % (_kurz_tag(d["datum"]), d["uhrzeit"]),
    "eintrag_neu": lambda d: "%s: %s%s" % (EINTRAG.get(d.get("eintragsart"), "Eintrag"), _q(_klar(d["text"])),
                                           " bis " + _tag_punkt(d["frist"]) if d.get("frist") else ""),
    "eintrag_erledigt": lambda d: "%s: %s%s" % ("Auftrag erledigt" if d.get("eintragsart") == "auftrag" else "Geklärt", _q(_klar(d["text"])),
                                                " (Anfrage erledigt)" if d.get("durch_anfrage") else ""),
    "eintrag_offen": lambda d: "Wieder offen: %s" % _q(_klar(d["text"])),
    "eintrag_geaendert": _eintrag_geaendert,
    "eintrag_haken": lambda d: ("Abgehakt: " if d.get("an") else "Wieder offen: ") + _q(d["punkt"]),
    "postit_antwort": lambda d: ("Antwort am Post-it" if d.get("text") else "Antwort am Post-it zurückgenommen") +
    (" (%s)" % _q(d["titel"]) if d.get("titel") else "") + (": " + _klar(d["text"]) if d.get("text") else "") +
    (" (vorher: %s)" % _klar(d["text_alt"]) if d.get("text_alt") else ""),
    "eintrag_verworfen": lambda d: "Verworfen: %s" % _q(_klar(d["text"])),
    "eintrag_umgewandelt": lambda d: "%s an der Tafel: %s" % (_q(_klar(d["text"])), EINTRAG.get(d.get("eintragsart"), "")),
    "besprechung_abgeschlossen": lambda d: "%s abgeschlossen (%s Ergebnisse)" % (termine.besprechung_text(d["woche"]), d.get("ergebnisse")),
    "besprechung_wieder_aufgenommen": lambda d: "%s wieder aufgenommen" % termine.besprechung_text(d["woche"]),
    "besprechung_nachgetragen": lambda d: "Protokoll %s nachträglich ergänzt (%s Ergebnisse)" % (
        termine.besprechung_text(d["woche"]).replace("Besprechung ", "", 1) if not termine.ist_sonder(d["woche"])
        else termine.besprechung_text(d["woche"]), d.get("ergebnisse")),
    "anfrage_neu": lambda d: "%s: %s%s" % (ANFRAGE.get(d.get("anfrageart"), "Anfrage"), _q(d["titel"]), " (aus einem Post-it)" if d.get("herkunft") else ""),
    "anfrage_status": lambda d: "%s: %s%s" % (_q(d["titel"]), STATUS.get(d.get("status"), d.get("status")), " – " + d["antwort"] if d.get("antwort") else ""),
    "anfrage_nachricht": lambda d: "%s %s: %s" % (ANFRAGE.get(d.get("anfrageart"), "Anfrage"), _q(d["titel"]), _klar(d.get("text"))),
    "mitteilung_neu": lambda d: "%s: %s" % (MITTEILUNG.get(d.get("mitteilung"), "Nachricht"), _q(d["titel"])),
    "mitteilung_bestaetigt": lambda d: "%s: %s" % (_q(d["titel"]), "verstanden" if d.get("mitteilung") == "wichtig" else "gelesen"),
    "anfrage_wieder": lambda d: "%s wieder geöffnet: %s" % (_q(d["titel"]), _klar(d.get("text"))),
    "phase_umbenannt": lambda d: "Oberpunkt %s heißt jetzt %s" % (_q(d["alt"]), _q(d["name"])),
    "phase_neu": lambda d: "Neuer Oberpunkt %s" % _q(d["name"]),
    "phase_verschoben": lambda d: "Oberpunkt %s an Stelle %s verschoben" % (_q(d["name"]), d.get("pos")),
    "phase_entfernt": lambda d: "Oberpunkt %s entfernt%s" % (_q(d["name"]), " (%s Tätigkeiten nach %s)" % (d["anzahl"], _q(d.get("ziel"))) if d.get("anzahl") else ""),
    "phasen_standard": lambda d: "Oberpunkte auf den Standard zurückgesetzt",
    "oberpunkte_team": lambda d: "Team darf die Oberpunkte ändern" if d.get("erlaubt") else "Oberpunkte für das Team gesperrt",
    "hilfe_gerufen": lambda d: "Hilfe gerufen" + (" (%s)" % d["name"] if d.get("name") else ""),
    "hilfe_zurueck": lambda d: "Hilfe-Meldung zurückgezogen",
    "hilfe_erledigt": lambda d: "Hilfe-Meldung erledigt",
    "sonderfenster": lambda d: "Sonderfenster für die Bestellliste bis %s, %s" % (_tag_punkt(d["bis"]), d["bis"][11:16]),
    "position_neu": lambda d: "Bestellliste: %s× %s%s" % (d.get("menge"), _q(d["artikel"]), " (übernommen)" if d.get("uebernommen") else ""),
    "position_geaendert": lambda d: "Bestellliste: %s geändert" % _q(d["artikel"]),
    "position_gestrichen": lambda d: "Bestellliste: %s gestrichen" % _q(d["artikel"]),
    "position_zurueck": lambda d: "Bestellliste: %s wieder aufgenommen" % _q(d["artikel"]),
    "liste_eingereicht": lambda d: "Bestellliste eingereicht (%s Positionen)" % d.get("positionen"),
    "position_entschieden": lambda d: "%s: %s%s" % (_q(d["artikel"]), {
        "bestellen": "wird bestellt", "lager": "aus dem SchulLager", "firma": "über die Firma",
        "ersetzen": "ersetzt durch " + d["ersatz"] if d.get("ersatz") else "Ersatz gesucht", "ablehnen": "abgelehnt"}.get(d.get("entscheidung"), ""),
        " – " + d["kommentar"] if d.get("kommentar") else ""),
    "position_status": lambda d: "%s: %s" % (_q(d["artikel"]), d.get("status") or "Status zurückgesetzt"),
    "firma_zugesagt": lambda d: "%s: %s besorgt es über die Firma" % (_q(d["artikel"]), d.get("name")),
    "firma_nein": lambda d: "%s: über die Firma nicht möglich" % _q(d["artikel"]),
    "firma_besorgt": lambda d: "%s: über die Firma besorgt und mitgebracht" % _q(d["artikel"]),
    "firma_nicht_besorgt": lambda d: "%s: Haken „besorgt“ zurückgenommen" % _q(d["artikel"]),
    "foto_neu": lambda d: "Foto" + (": " + _q(d["titel"]) if d.get("titel") else " hochgeladen"),
    "foto_verworfen": lambda d: "Foto entfernt" + (": " + _q(d["titel"]) if d.get("titel") else ""),
    "mindmap": lambda d: "Mindmap hochgeladen: " + d["titel"],
    "lastenheft_neu": lambda d: "Lastenheft Version %s hochgeladen: %s" % (d["version"], _q(d["titel"])),
    "lastenheft_umbenannt": lambda d: "Lastenheft Version %s umbenannt: %s → %s" % (d["version"], _q(d["alt"]), _q(d["titel"])),
    "lastenheft_geloescht": lambda d: "Lastenheft Version %s gelöscht: %s" % (d["version"], _q(d["titel"])),
    "lastenheft_zurueck": lambda d: "Lastenheft Version %s zurückgeholt: %s" % (d["version"], _q(d["titel"])),
    "dokument_neu": lambda d: "Dokument bereitgestellt: %s" % _q(d["titel"]),
    "dokument_entfernt": lambda d: "Dokument entfernt: %s" % _q(d["titel"]),
    "warnung_erledigt": lambda d: "Warnung als erledigt markiert: " + d["text"],
    "version": lambda d: ("Basisplan festgelegt" if d.get("versionsart") == "basisplan" else "Version gespeichert") + ": " + d["name"],
}


def wer(e):
    return "Team" if e["wer_art"] == "team" else "System" if e["wer_art"] == "system" else (e["wer"] or "").upper()


def zeit_text(zeit):
    t = datetime.datetime.fromisoformat(zeit[:19])
    return "%s %s %s" % (TAGE[t.weekday()], t.strftime("%d.%m."), t.strftime("%H:%M"))


# --- Zusammenfassen ---

def _zahl(n, eins, mehr):
    return "%d %s" % (n, eins if n == 1 else mehr)


def _namen(titel, n=3):
    """Bis zu n Titel in Anfuehrung, sonst die ersten n und "…"."""
    titel = list(dict.fromkeys(_kuerzen(t) for t in titel if t))
    if not titel:
        return ""
    s = ", ".join(_q(t) for t in titel[:n])
    return s + (" …" if len(titel) > n else "")


def _kuerzen(t, n=45):
    t = _klar(t)
    return t if len(t) <= n else t[:n - 1].rstrip() + "…"


def _ergebnisse(n):
    return "1 Ergebnis" if str(n) == "1" else "%s Ergebnisse" % n


def _sheet(ev):
    teile, c = [], collections.Counter(e["art"] for e in ev)
    ampeln = [e["daten"].get("ampel") for e in ev if e["art"] == "ampel" and e["daten"].get("ampel") in AMPEL]
    if ampeln:
        z = collections.Counter(ampeln)
        teile.append("%s (%s)" % (_zahl(len(ampeln), "Ampel", "Ampeln"), ", ".join("%d %s" % (z[k], AMPEL[k]) for k in "gyr" if z[k])))
    if c["aufgabe_neu"]:
        teile.append(_zahl(c["aufgabe_neu"], "Tätigkeit neu", "Tätigkeiten neu"))
    if c["erledigt"]:
        teile.append("%d erledigt" % c["erledigt"])
    if c["plan"] + c["ende"]:
        teile.append("Planung %d× geändert" % (c["plan"] + c["ende"]))
    ms = [e["daten"].get("titel") for e in ev if e["art"] == "meilenstein_neu"]
    if ms:
        teile.append(("Meilenstein " if len(ms) == 1 else "Meilensteine ") + _namen(ms))
    if c["problem_geaendert"]:
        teile.append(_zahl(c["problem_geaendert"], "Problem bearbeitet", "Probleme bearbeitet"))
    for e in ev:
        if e["art"] == "version":
            teile.append("Basisplan festgelegt" if e["daten"].get("versionsart") == "basisplan" else "Stand gespeichert")
    rest = len(ev) - sum(c[a] for a in ("ampel", "aufgabe_neu", "erledigt", "plan", "ende", "meilenstein_neu", "problem_geaendert", "version"))
    rest += len([e for e in ev if e["art"] == "ampel"]) - len(ampeln)
    if rest:
        teile.append(_zahl(rest, "weitere Änderung", "weitere Änderungen"))
    return teile


def _besprechung(ev):
    teile, c = [], collections.Counter(e["art"] for e in ev)
    for e in ev:
        if e["art"] == "besprechung_abgeschlossen":
            teile.append("%s abgeschlossen (%s)" % (termine.besprechung_text(e["daten"]["woche"]), _ergebnisse(e["daten"].get("ergebnisse"))))
    gebucht = [e for e in ev if e["art"] == "termin_gebucht"]
    if gebucht and not any(e["art"] == "besprechung_abgeschlossen" for e in ev):
        d = gebucht[-1]["daten"]
        teile.append("Termin %s %s gebucht" % (_kurz_tag(d["datum"]), d["uhrzeit"]))
    for e in ev:
        if e["art"] == "online_angelegt":
            teile.append("Zusatzbesprechung %s %s" % (_kurz_tag(e["daten"]["datum"]), e["daten"]["uhrzeit"]))
    if c["termin_storniert"] + c["termin_entfallen"] + c["online_abgesagt"]:
        teile.append("%d× abgesagt/entfallen" % (c["termin_storniert"] + c["termin_entfallen"] + c["online_abgesagt"]))
    arten = collections.Counter(e["daten"].get("eintragsart") for e in ev if e["art"] == "eintrag_neu")
    if arten:
        namen = {"frage": ("Frage", "Fragen"), "thema": ("Thema", "Themen"), "idee": ("Idee", "Ideen"),
                 "auftrag": ("Auftrag", "Aufträge"), "absprache": ("Absprache", "Absprachen")}
        teile.append(", ".join(_zahl(n, *namen.get(k, ("Post-it", "Post-its"))) for k, n in arten.most_common()))
    if c["eintrag_erledigt"]:
        teile.append("%d erledigt/geklärt" % c["eintrag_erledigt"])
    if c["vorbereitung"]:
        teile.append("Stand eingetragen")
    if c["postit_antwort"]:
        teile.append(_zahl(c["postit_antwort"], "Antwort am Post-it", "Antworten am Post-it"))
    bekannt = ("besprechung_abgeschlossen", "termin_gebucht", "online_angelegt", "termin_storniert", "termin_entfallen", "online_abgesagt",
               "eintrag_neu", "eintrag_erledigt", "vorbereitung", "postit_antwort")
    rest = len(ev) - sum(c[a] for a in bekannt)
    if rest:
        teile.append(_zahl(rest, "weitere Änderung", "weitere Änderungen"))
    return teile


def _anfragen(ev):
    teile, c = [], collections.Counter(e["art"] for e in ev)
    neu = [e["daten"] for e in ev if e["art"] == "anfrage_neu"]
    if neu:
        teile.append("%s: %s" % (_zahl(len(neu), "neue Anfrage", "neue Anfragen"), _namen([d.get("titel") for d in neu], 2)))
    mitt = collections.Counter("%s %s" % (MITTEILUNG.get(e["daten"].get("mitteilung"), "Nachricht"), _q(_kuerzen(e["daten"].get("titel"))))
                               for e in ev if e["art"] == "mitteilung_neu")
    teile.extend(t + (" (%d×)" % n if n > 1 else "") for t, n in mitt.items())
    if c["anfrage_nachricht"]:
        teile.append(_zahl(c["anfrage_nachricht"], "Nachricht", "Nachrichten"))
    st = collections.Counter(STATUS.get(e["daten"].get("status"), "geändert") for e in ev if e["art"] == "anfrage_status")
    if st:
        teile.append(", ".join("%d %s" % (n, s) for s, n in st.most_common()))
    if c["mitteilung_bestaetigt"]:
        teile.append("%d bestätigt" % c["mitteilung_bestaetigt"])
    if c["anfrage_wieder"]:
        teile.append("%d wieder geöffnet" % c["anfrage_wieder"])
    if c["hilfe_gerufen"]:
        teile.append("%d× Hilfe gerufen" % c["hilfe_gerufen"])
    rest = len(ev) - sum(c[a] for a in ("anfrage_neu", "mitteilung_neu", "anfrage_nachricht", "anfrage_status", "mitteilung_bestaetigt",
                                        "anfrage_wieder", "hilfe_gerufen", "hilfe_erledigt", "hilfe_zurueck"))
    if rest:
        teile.append(_zahl(rest, "weitere Änderung", "weitere Änderungen"))
    return teile


def _bestellung(ev):
    teile, c = [], collections.Counter(e["art"] for e in ev)
    if c["position_neu"]:
        teile.append(_zahl(c["position_neu"], "Position eingetragen", "Positionen eingetragen"))
    for e in ev:
        if e["art"] == "liste_eingereicht":
            teile.append("Liste eingereicht (%s Positionen)" % e["daten"].get("positionen"))
    ent = collections.Counter(ENTSCHEIDUNG.get(e["daten"].get("entscheidung"), "entschieden") for e in ev if e["art"] == "position_entschieden")
    if ent:
        teile.append("%d entschieden (%s)" % (sum(ent.values()), ", ".join("%d %s" % (n, s) for s, n in ent.most_common())))
    if c["firma_zugesagt"] + c["firma_besorgt"]:
        teile.append("%d über die Firma" % (c["firma_zugesagt"] + c["firma_besorgt"]))
    if c["sonderfenster"]:
        teile.append("Sonderfenster geöffnet")
    rest = len(ev) - sum(c[a] for a in ("position_neu", "liste_eingereicht", "position_entschieden", "firma_zugesagt", "firma_besorgt", "sonderfenster"))
    if rest:
        teile.append(_zahl(rest, "weitere Änderung", "weitere Änderungen"))
    return teile


def _einzeln(ev):
    """Dateien, Projekt & Team: selten, deshalb die Texte selbst (bis 3, sonst Zahl)."""
    texte = list(dict.fromkeys(text(e) for e in ev))
    if len(texte) <= 3:
        return texte
    return texte[:2] + [_zahl(len(texte) - 2, "weitere", "weitere")]


_ZUSAMMEN = {"sheet": _sheet, "besprechung": _besprechung, "anfragen": _anfragen, "bestellung": _bestellung,
             "dateien": _einzeln, "projekt": _einzeln}


def _montag(iso):
    d = datetime.date.fromisoformat(iso[:10])
    return d - datetime.timedelta(days=d.weekday())


def _ferien(con, montag):
    freitag = (montag + datetime.timedelta(days=4)).isoformat()
    z = con.execute("SELECT name FROM ferien WHERE aktiv = 1 AND von <= ? AND bis >= ? ORDER BY id LIMIT 1",
                    (freitag, montag.isoformat())).fetchone()
    return z[0] if z else None


def wochen(con, pid, heute=None):
    """Zusammenfassung je Woche, neueste zuerst: woche (Montag), kw, von/bis (Mo/Fr), ferien, bereiche [{name, text}],
    ereignisse [{zeit, zeit_text, wer, text}] (neueste zuerst)."""
    p = con.execute("SELECT start, ende FROM projekt WHERE id = ?", (pid,)).fetchone()
    alle = [{"zeit": e["zeit"], "wer_art": e["wer_art"], "wer": e["wer"], "art": e["art"], "daten": json.loads(e["daten"] or "{}")}
            for e in con.execute("SELECT * FROM ereignis WHERE projekt_id = ? ORDER BY id", (pid,))]
    je_woche = collections.defaultdict(list)
    for e in alle:
        je_woche[_montag(e["zeit"])].append(e)
    heute = heute or datetime.date.fromisoformat(db.jetzt()[:10])
    anfang = min([_montag(p["start"])] + list(je_woche)) if p["start"] else min(je_woche, default=_montag(heute.isoformat()))
    ende = min(_montag(heute.isoformat()), _montag(p["ende"])) if p["ende"] else _montag(heute.isoformat())
    ende = max([ende] + list(je_woche))
    aus, w = [], ende
    while w >= anfang:
        ev = je_woche.get(w, [])
        bereiche = []
        for k, name in BEREICHE:
            teil = [e for e in ev if BEREICH.get(e["art"], "projekt") == k]
            if teil:
                bereiche.append({"bereich": k, "name": name, "text": " · ".join(_ZUSAMMEN[k](teil))})
        aus.append({"woche": w.isoformat(), "kw": termine.kw_text(w.isoformat()), "von": w.isoformat(),
                    "bis": (w + datetime.timedelta(days=4)).isoformat(), "ferien": None if ev else _ferien(con, w),
                    "anzahl": len(ev), "bereiche": bereiche,
                    "ereignisse": [{"zeit": e["zeit"], "zeit_text": zeit_text(e["zeit"]), "wer": wer(e), "text": text(e)} for e in reversed(ev)]})
        w -= datetime.timedelta(days=7)
    return aus


# --- PDF ---

def pdf(con, pid, alle=False):
    """Verlauf als PDF (A4 quer): Kopf, je Woche die Zusammenfassung; alle=True haengt alle Einzelereignisse an."""
    from . import pdf as pdfmod   # hier: pdf importiert termine, termine nichts von hier
    p = con.execute("SELECT titel, klasse, schuljahr, start, ende FROM projekt WHERE id = ?", (pid,)).fetchone()
    team = ", ".join("%s %s" % (m["vorname"], m["nachname"]) for m in con.execute(
        "SELECT vorname, nachname FROM mitglied WHERE projekt_id = ? AND aktiv = 1 ORDER BY nachname, vorname", (pid,)))
    lk = ", ".join(z[0].upper() for z in con.execute(
        "SELECT l.kuerzel FROM projekt_lehrkraft pl JOIN lehrkraft l ON l.id = pl.lehrkraft_id WHERE pl.projekt_id = ? ORDER BY l.kuerzel", (pid,)))
    W = wochen(con, pid)
    blau, grau = (0, 0.39, 0.61), (0.36, 0.4, 0.47)
    d = pdfmod.Dokument()
    d.zeile("David-Roentgen-Schule Neuwied · Projektarbeit MT", 9, farbe=grau)
    d.y -= 20
    d.zeile("Projektverlauf · %s (%s)" % (p["titel"], p["klasse"]), 16, True)
    d.y -= 16
    d.absatz("Schuljahr %s · %s bis %s · betreut von %s" % (p["schuljahr"], pdfmod._datum(p["start"]), pdfmod._datum(p["ende"]), lk or "–"),
             9, abstand=1.3)
    d.absatz("Team: " + (team or "–"), 9, abstand=1.3)
    d.absatz("Stand %s%s" % (zeit_text(db.jetzt()), " · mit allen Einzelereignissen" if alle else ""), 9, abstand=1.3)
    d.y -= 6
    d.linie()
    d.y -= 8
    i = 0
    while i < len(W):
        w = W[i]
        if not w["bereiche"]:   # stille Wochen in Folge (gleicher Grund) in einer Zeile
            j = i
            while j + 1 < len(W) and not W[j + 1]["bereiche"] and W[j + 1]["ferien"] == w["ferien"]:
                j += 1
            d.platz(16)
            kw = w["kw"] if j == i else "%s–%s" % (W[j]["kw"], w["kw"].replace("KW ", ""))
            d.zeile("%s · %s" % (kw, w["ferien"] or "keine Einträge"), 9, farbe=grau)
            d.y -= 14
            i = j + 1
            continue
        i += 1
        d.platz(46)
        d.zeile("%s · %s–%s" % (w["kw"], pdfmod._datum(w["von"])[:6], pdfmod._datum(w["bis"])), 11, True, farbe=blau)
        d.y -= 15
        for b in w["bereiche"]:
            d.platz(14)
            d.zeile(b["name"], 9, True, x=pdfmod.RAND + 10)
            d.absatz(b["text"], 9, einzug=120, abstand=1.3)
        d.y -= 6
    if alle:
        d.neue_seite()
        d.zeile("Alle Einzelereignisse · %s" % p["titel"], 14, True)
        d.y -= 22
        for w in W:
            if not w["ereignisse"]:
                continue
            d.platz(40)
            d.zeile(w["kw"], 10, True, farbe=blau)
            d.y -= 14
            for e in w["ereignisse"]:
                d.platz(12)
                d.zeile(e["zeit_text"], 8, x=pdfmod.RAND + 10, farbe=grau)
                d.zeile(e["wer"], 8, True, x=pdfmod.RAND + 78)
                d.absatz(e["text"], 8, einzug=118, abstand=1.3)
            d.y -= 4
    return d.bytes()


def dateiname(con, pid):
    p = con.execute("SELECT titel FROM projekt WHERE id = ?", (pid,)).fetchone()
    return "Verlauf %s - %s.pdf" % (p["titel"], db.jetzt()[:10])
