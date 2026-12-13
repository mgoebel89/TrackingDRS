"""Lehrkraft-Konten: Passwoerter (PBKDF2), Anmeldung per signiertem Cookie, Sperre gegen Passwort-Raten,
Einrichtungscode fuer das erste Admin-Konto.

Cookie-Inhalt: <id>.<ablauf>.<stand>.<signatur>. `stand` steigt bei Passwortwechsel, Sperre und beim Einrichten oder
Zuruecksetzen der Zwei-Faktor-Anmeldung, damit alle bestehenden Anmeldungen ungueltig werden. Abmelden merkt sich die
Signatur bis zum Ablauf.

Zwei-Faktor (zweifaktor.py): Hat ein Konto eine App eingerichtet, gibt das Passwort allein noch keine Anmeldung,
sondern einen Vorgang (signiert, 5 Minuten), zu dem dann der Code aus der App oder ein Wiederherstellungscode
gehoert. Jede gueltige Anmeldung eines solchen Kontos ist deshalb mit beiden Faktoren entstanden.

Vertraute Geraete (0.22.0, wie Lehrerkalender 0.42.0): Wer beim Code "Diesem Geraet 30 Tage vertrauen" anhakt, bekommt
ein eigenes Cookie je Konto (Zufallswert, in der Datenbank nur seine Pruefsumme). Solange es gilt, reicht auf diesem
Geraet das Passwort. Es gilt 30 Tage ab der Code-Eingabe (ohne Verlaengerung) und erlischt bei Passwortwechsel, Sperre,
neuer Einrichtung oder Zuruecksetzen der Zwei-Faktor-Anmeldung und wenn die Lehrkraft das Geraet unter "Mein Konto"
vergisst.
"""
import datetime
import hashlib
import hmac
import re
import secrets
import time

from . import db, zweifaktor

SITZUNG_S = 10 * 3600
ITERATIONEN = 200_000
MIN_PASSWORT = 8
ROLLEN = ("admin", "lehrkraft")
KUERZEL = re.compile(r"[a-z0-9]{2,8}")
FEHLVERSUCHE = 5          # danach ist die Anmeldung von diesem Rechner (fuer dieses Konto) eine Weile gesperrt
FEHLVERSUCHE_ADRESSE = 25  # so viele Fehler von einer Adresse ueber alle Konten (Schule: alle hinter einer Adresse)
SPERRE_S = 60             # jede weitere Sperre doppelt so lang ...
SPERRE_MAX_S = 15 * 60    # ... aber hoechstens so lang
VORGANG_S = 5 * 60        # so lange gilt das richtige Passwort, bis der Code aus der App kommen muss


class KontoFehler(Exception):
    """Fehler mit einer Meldung, die direkt in der Oberflaeche erscheinen darf."""


def _hash(passwort, salz, iterationen=ITERATIONEN):
    return hashlib.pbkdf2_hmac("sha256", passwort.encode("utf-8"), bytes.fromhex(salz), iterationen).hex()


def passwort_hash(passwort):
    if len(passwort or "") < MIN_PASSWORT:
        raise KontoFehler("Das Passwort braucht mindestens %d Zeichen." % MIN_PASSWORT)
    if len(passwort) > 100:
        raise KontoFehler("Das Passwort ist zu lang.")
    salz = secrets.token_hex(16)
    return "pbkdf2_sha256$%d$%s$%s" % (ITERATIONEN, salz, _hash(passwort, salz))


def passwort_stimmt(gespeichert, passwort):
    try:
        _verfahren, iterationen, salz, soll = gespeichert.split("$")
        return hmac.compare_digest(_hash(passwort or "", salz, int(iterationen)), soll)
    except ValueError:
        return False


def _geheimnis(con):
    wert = db.einstellung(con, "sitzung_geheimnis")
    if wert is None:
        wert = secrets.token_hex(32)
        db.einstellung_setzen(con, "sitzung_geheimnis", wert)
    return wert


def oeffentlich(zeile):
    return {"id": zeile["id"], "kuerzel": zeile["kuerzel"], "name": zeile["name"], "rolle": zeile["rolle"],
            "pw_vorlaeufig": bool(zeile["pw_vorlaeufig"]), "gesperrt": bool(zeile["gesperrt"]),
            "zwei_faktor": "totp_geheim" in zeile.keys() and bool(zeile["totp_geheim"])}   # alte Stände (Tests) ohne Spalte


def _kuerzel_pruefen(kuerzel):
    kuerzel = (kuerzel or "").strip().lower()
    if not KUERZEL.fullmatch(kuerzel):
        raise KontoFehler("Das Kürzel braucht 2 bis 8 Kleinbuchstaben oder Ziffern, z. B. gob.")
    return kuerzel


def _name_pruefen(name):
    name = (name or "").strip()
    if not 2 <= len(name) <= 80:
        raise KontoFehler("Bitte einen Namen mit 2 bis 80 Zeichen angeben.")
    return name


def hat_konten(con):
    return con.execute("SELECT 1 FROM lehrkraft LIMIT 1").fetchone() is not None


def liste(con):
    return [oeffentlich(z) for z in con.execute("SELECT * FROM lehrkraft ORDER BY name")]


def holen(con, lehrkraft_id):
    zeile = con.execute("SELECT * FROM lehrkraft WHERE id = ?", (lehrkraft_id,)).fetchone()
    return oeffentlich(zeile) if zeile else None


def anlegen(con, kuerzel, name, rolle, passwort, vorlaeufig=True):
    kuerzel = _kuerzel_pruefen(kuerzel)
    name = _name_pruefen(name)
    if rolle not in ROLLEN:
        raise KontoFehler("Unbekannte Rolle.")
    pw = passwort_hash(passwort)
    if con.execute("SELECT 1 FROM lehrkraft WHERE kuerzel = ?", (kuerzel,)).fetchone():
        raise KontoFehler("Das Kürzel %s ist schon vergeben." % kuerzel)
    cur = con.execute("INSERT INTO lehrkraft (kuerzel, name, rolle, pw, pw_vorlaeufig, erstellt) VALUES (?, ?, ?, ?, ?, ?)",
                      (kuerzel, name, rolle, pw, 1 if vorlaeufig else 0, db.jetzt()))
    return holen(con, cur.lastrowid)


def _aktive_admins(con, ohne=None):
    return con.execute("SELECT COUNT(*) FROM lehrkraft WHERE rolle = 'admin' AND gesperrt = 0 AND id != ?",
                       (ohne or -1,)).fetchone()[0]


def aendern(con, lehrkraft_id, name=None, rolle=None, gesperrt=None):
    k = holen(con, lehrkraft_id)
    if k is None:
        raise KontoFehler("Dieses Konto gibt es nicht.")
    if rolle is not None and rolle not in ROLLEN:
        raise KontoFehler("Unbekannte Rolle.")
    wird_admin_los = (rolle == "lehrkraft" or gesperrt) and k["rolle"] == "admin"
    if wird_admin_los and _aktive_admins(con, ohne=lehrkraft_id) == 0:
        raise KontoFehler("Das ist der letzte aktive Admin. Lege zuerst einen weiteren Admin an.")
    if name is not None:
        con.execute("UPDATE lehrkraft SET name = ? WHERE id = ?", (_name_pruefen(name), lehrkraft_id))
    if rolle is not None:
        con.execute("UPDATE lehrkraft SET rolle = ? WHERE id = ?", (rolle, lehrkraft_id))
    if gesperrt is not None:
        # sperren beendet alle Anmeldungen (stand + 1)
        con.execute("UPDATE lehrkraft SET gesperrt = ?, stand = stand + ? WHERE id = ?",
                    (1 if gesperrt else 0, 1 if gesperrt else 0, lehrkraft_id))
        if gesperrt:
            geraete_vergessen(con, lehrkraft_id)
    return holen(con, lehrkraft_id)


def passwort_setzen(con, lehrkraft_id, passwort, vorlaeufig):
    pw = passwort_hash(passwort)
    con.execute("UPDATE lehrkraft SET pw = ?, pw_vorlaeufig = ?, stand = stand + 1 WHERE id = ?",
                (pw, 1 if vorlaeufig else 0, lehrkraft_id))
    geraete_vergessen(con, lehrkraft_id)


def passwort_aendern(con, lehrkraft_id, alt, neu):
    zeile = con.execute("SELECT pw FROM lehrkraft WHERE id = ?", (lehrkraft_id,)).fetchone()
    if zeile is None or not passwort_stimmt(zeile["pw"], alt):
        raise KontoFehler("Das bisherige Passwort stimmt nicht.")
    if alt == neu:
        raise KontoFehler("Das neue Passwort muss sich vom bisherigen unterscheiden.")
    passwort_setzen(con, lehrkraft_id, neu, vorlaeufig=False)


# --- Anmeldung ---

def _signatur(con, text):
    return hmac.new(bytes.fromhex(_geheimnis(con)), text.encode(), hashlib.sha256).hexdigest()


def sitzung_erzeugen(con, lehrkraft_id, uhr=None):
    stand = con.execute("SELECT stand FROM lehrkraft WHERE id = ?", (lehrkraft_id,)).fetchone()[0]
    ablauf = int((time.time() if uhr is None else uhr) + SITZUNG_S)
    while True:   # in derselben Sekunde ab- und wieder angemeldet: sonst gleiche Signatur wie die abgemeldete
        text = "%d.%d.%d" % (lehrkraft_id, ablauf, stand)
        signatur = _signatur(con, text)
        if not con.execute("SELECT 1 FROM abgemeldet WHERE signatur = ?", (signatur,)).fetchone():
            return "%s.%s" % (text, signatur)
        ablauf += 1


def passwort_pruefen(con, kuerzel, passwort):
    """Prueft Kuerzel und Passwort. Rueckgabe: die Zeile des Kontos."""
    zeile = con.execute("SELECT * FROM lehrkraft WHERE kuerzel = ?", ((kuerzel or "").strip().lower(),)).fetchone()
    # auch bei unbekanntem Kuerzel rechnen, damit die Antwortzeit nichts verraet
    stimmt = passwort_stimmt(zeile["pw"] if zeile else "pbkdf2_sha256$%d$00$00" % ITERATIONEN, passwort)
    if zeile is None or not stimmt:
        raise KontoFehler("Kürzel oder Passwort stimmt nicht.")
    if zeile["gesperrt"]:
        raise KontoFehler("Dieses Konto ist gesperrt.")
    return zeile


def anmelden(con, kuerzel, passwort):
    """Anmeldung ohne Zwei-Faktor. Rueckgabe: (Cookie-Wert, Kontoangaben)."""
    zeile = passwort_pruefen(con, kuerzel, passwort)
    if zeile["totp_geheim"]:
        raise KontoFehler("Für dieses Konto ist ein Code aus der Authenticator-App nötig.")
    return sitzung_erzeugen(con, zeile["id"]), oeffentlich(zeile)


def passwort_bestaetigen(con, lehrkraft_id, passwort):
    """Fuer heikle Aenderungen am eigenen Konto: das Passwort noch einmal eingeben."""
    zeile = con.execute("SELECT pw FROM lehrkraft WHERE id = ?", (lehrkraft_id,)).fetchone()
    if zeile is None or not passwort_stimmt(zeile["pw"], passwort):
        raise KontoFehler("Das Passwort stimmt nicht.")


# --- Zwei-Faktor ---

def vorgang_erzeugen(con, lehrkraft_id, uhr=None):
    """Nach richtigem Passwort: Nachweis fuer den zweiten Schritt (kein Zugang, nur 5 Minuten gueltig)."""
    stand = con.execute("SELECT stand FROM lehrkraft WHERE id = ?", (lehrkraft_id,)).fetchone()[0]
    text = "%d.%d.%d" % (lehrkraft_id, int((time.time() if uhr is None else uhr) + VORGANG_S), stand)
    return "%s.%s" % (text, _signatur(con, "2fa." + text))


def vorgang_pruefen(con, token, uhr=None):
    """Zeile des Kontos zum Vorgang, oder None (abgelaufen, gefaelscht, Konto inzwischen geaendert)."""
    try:
        lid, ablauf, stand, signatur = (token or "").split(".")
        if not hmac.compare_digest(signatur, _signatur(con, "2fa.%s.%s.%s" % (lid, ablauf, stand))):
            return None
        zeile = con.execute("SELECT * FROM lehrkraft WHERE id = ?", (int(lid),)).fetchone()
    except ValueError:
        return None
    if zeile is None or zeile["gesperrt"] or int(stand) != zeile["stand"]:
        return None
    if int(ablauf) < (time.time() if uhr is None else uhr):
        return None
    return zeile


def zweiter_faktor(con, zeile, code, uhr=None):
    """Prueft den Code aus der App oder einen Wiederherstellungscode. Rueckgabe: 'app', 'wiederherstellung' oder None.
    Ein Code gilt nur einmal."""
    schritt = zweifaktor.code_pruefen(zeile["totp_geheim"], code, zeile["totp_schritt"], uhr)
    if schritt is not None:
        con.execute("UPDATE lehrkraft SET totp_schritt = ? WHERE id = ? AND totp_schritt < ?", (schritt, zeile["id"], schritt))
        return "app" if con.execute("SELECT changes()").fetchone()[0] else None
    rest = zweifaktor.code_einloesen(zeile["totp_codes"], code)
    if rest is not None:
        con.execute("UPDATE lehrkraft SET totp_codes = ? WHERE id = ? AND totp_codes = ?", (rest, zeile["id"], zeile["totp_codes"]))
        return "wiederherstellung" if con.execute("SELECT changes()").fetchone()[0] else None
    return None


def codes_uebrig(con, lehrkraft_id):
    zeile = con.execute("SELECT totp_codes FROM lehrkraft WHERE id = ?", (lehrkraft_id,)).fetchone()
    return zweifaktor.codes_uebrig(zeile[0]) if zeile else 0


def zwei_faktor_beginnen(con, lehrkraft_id):
    """Neues Geheimnis fuer die App (gilt erst nach zwei_faktor_bestaetigen). Rueckgabe: (Geheimnis, otpauth-Adresse)."""
    zeile = con.execute("SELECT kuerzel FROM lehrkraft WHERE id = ?", (lehrkraft_id,)).fetchone()
    geheimnis = zweifaktor.geheimnis_neu()
    con.execute("UPDATE lehrkraft SET totp_neu = ? WHERE id = ?", (geheimnis, lehrkraft_id))
    return geheimnis, zweifaktor.uri(geheimnis, zeile["kuerzel"])


def zwei_faktor_bestaetigen(con, lehrkraft_id, code, uhr=None):
    """Erster Code aus der App: Geheimnis uebernehmen, neue Wiederherstellungscodes, alle anderen Anmeldungen
    beenden. Rueckgabe: die Codes (nur jetzt im Klartext)."""
    zeile = con.execute("SELECT totp_neu FROM lehrkraft WHERE id = ?", (lehrkraft_id,)).fetchone()
    if zeile is None or not zeile["totp_neu"]:
        raise KontoFehler("Bitte die Einrichtung neu beginnen.")
    schritt = zweifaktor.code_pruefen(zeile["totp_neu"], code, 0, uhr)
    if schritt is None:
        raise KontoFehler("Der Code passt nicht. Bitte den aktuellen Code aus der App eingeben (Uhrzeit am Handy prüfen).")
    codes, gespeichert = zweifaktor.codes_neu()
    con.execute("UPDATE lehrkraft SET totp_geheim = totp_neu, totp_neu = NULL, totp_schritt = ?, totp_codes = ?, "
                "stand = stand + 1 WHERE id = ?", (schritt, gespeichert, lehrkraft_id))
    geraete_vergessen(con, lehrkraft_id)
    return codes


def codes_erneuern(con, lehrkraft_id):
    if not con.execute("SELECT totp_geheim FROM lehrkraft WHERE id = ?", (lehrkraft_id,)).fetchone()[0]:
        raise KontoFehler("Die Zwei-Faktor-Anmeldung ist nicht eingerichtet.")
    codes, gespeichert = zweifaktor.codes_neu()
    con.execute("UPDATE lehrkraft SET totp_codes = ? WHERE id = ?", (gespeichert, lehrkraft_id))
    return codes


def zwei_faktor_entfernen(con, lehrkraft_id):
    """Ausschalten bzw. zuruecksetzen (Handy verloren): App und Codes weg, alle Anmeldungen beendet."""
    con.execute("UPDATE lehrkraft SET totp_geheim = NULL, totp_neu = NULL, totp_schritt = 0, totp_codes = NULL, "
                "stand = stand + 1 WHERE id = ?", (lehrkraft_id,))
    geraete_vergessen(con, lehrkraft_id)


# --- Vertraute Geraete ---

GERAET_TAGE = 30
GERAET_S = GERAET_TAGE * 86400
GERAETE_MAX = 20   # je Konto; beim Merken eines weiteren faellt das aelteste weg


def _kennung(wert):
    return hashlib.sha256(wert.encode("utf-8")).hexdigest()


def geraet_name(user_agent):
    """Kurze Beschreibung aus dem User-Agent, z. B. "Chrome unter Windows" (nur zum Wiedererkennen in der Liste)."""
    ua = user_agent or ""
    browser = next((n for k, n in (("Edg/", "Edge"), ("OPR/", "Opera"), ("Firefox/", "Firefox"), ("Chromium/", "Chromium"),
                                   ("Chrome/", "Chrome"), ("Safari/", "Safari")) if k in ua), "Browser")
    system = next((n for k, n in (("iPhone", "iPhone"), ("iPad", "iPad"), ("Android", "Android"), ("CrOS", "ChromeOS"),
                                  ("Windows", "Windows"), ("Macintosh", "macOS"), ("Linux", "Linux")) if k in ua), "")
    return "%s unter %s" % (browser, system) if system else browser


def _tag(ablauf):
    t = datetime.datetime.fromtimestamp(ablauf, db.ZONE) if db.ZONE else datetime.datetime.fromtimestamp(ablauf)
    return t.date().isoformat()


def geraet_merken(con, lehrkraft_id, name, uhr=None):
    """Neues vertrautes Geraet (nach dem Code). Rueckgabe: Wert fuer das Geraete-Cookie (nur jetzt im Klartext)."""
    zeile = con.execute("SELECT stand, totp_geheim FROM lehrkraft WHERE id = ?", (lehrkraft_id,)).fetchone()
    if zeile is None or not zeile["totp_geheim"]:
        raise KontoFehler("Ein Gerät lässt sich nur mit eingeschalteter Zwei-Faktor-Anmeldung merken.")
    jetzt_s = int(time.time() if uhr is None else uhr)
    con.execute("DELETE FROM vertrautes_geraet WHERE lehrkraft_id = ? AND (ablauf < ? OR stand != ?)",
                (lehrkraft_id, jetzt_s, zeile["stand"]))
    for z in con.execute("SELECT id FROM vertrautes_geraet WHERE lehrkraft_id = ? ORDER BY ablauf DESC, id DESC "
                         "LIMIT -1 OFFSET ?", (lehrkraft_id, GERAETE_MAX - 1)).fetchall():
        con.execute("DELETE FROM vertrautes_geraet WHERE id = ?", (z["id"],))
    wert = secrets.token_urlsafe(32)
    jetzt_text = db.jetzt()
    con.execute("INSERT INTO vertrautes_geraet (lehrkraft_id, kennung, name, angelegt, zuletzt, ablauf, stand) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)", (lehrkraft_id, _kennung(wert), (name or "Browser")[:60], jetzt_text,
                                                 jetzt_text, jetzt_s + GERAET_S, zeile["stand"]))
    return wert


def geraet_pruefen(con, lehrkraft_id, wert, uhr=None):
    """True, wenn das Geraete-Cookie fuer dieses Konto noch gilt (und vermerkt die Nutzung)."""
    if not wert or len(wert) > 100:
        return False
    z = con.execute("SELECT g.id, g.ablauf, g.stand, l.stand AS l_stand, l.totp_geheim, l.gesperrt FROM vertrautes_geraet g "
                    "JOIN lehrkraft l ON l.id = g.lehrkraft_id WHERE g.kennung = ? AND g.lehrkraft_id = ?",
                    (_kennung(wert), lehrkraft_id)).fetchone()
    if z is None or not z["totp_geheim"] or z["gesperrt"] or z["stand"] != z["l_stand"]:
        return False
    if z["ablauf"] < (time.time() if uhr is None else uhr):
        return False
    con.execute("UPDATE vertrautes_geraet SET zuletzt = ? WHERE id = ?", (db.jetzt(), z["id"]))
    return True


def geraete(con, lehrkraft_id, wert=None, uhr=None):
    """Noch gueltige vertraute Geraete des Kontos; `dieses` markiert das Geraet mit dem Cookie-Wert `wert`."""
    jetzt_s = time.time() if uhr is None else uhr
    kennung = _kennung(wert) if wert else None
    zeilen = con.execute("SELECT g.* FROM vertrautes_geraet g JOIN lehrkraft l ON l.id = g.lehrkraft_id "
                         "WHERE g.lehrkraft_id = ? AND g.ablauf >= ? AND g.stand = l.stand AND l.totp_geheim IS NOT NULL "
                         "AND l.totp_geheim != '' ORDER BY g.zuletzt DESC, g.id DESC", (lehrkraft_id, jetzt_s)).fetchall()
    return [{"id": z["id"], "name": z["name"], "angelegt": z["angelegt"], "zuletzt": z["zuletzt"],
             "bis": _tag(z["ablauf"]), "dieses": z["kennung"] == kennung} for z in zeilen]


def geraet_vergessen(con, lehrkraft_id, geraet_id):
    if con.execute("DELETE FROM vertrautes_geraet WHERE id = ? AND lehrkraft_id = ?", (geraet_id, lehrkraft_id)).rowcount == 0:
        raise KontoFehler("Dieses Gerät ist nicht (mehr) gemerkt.")


def geraete_vergessen(con, lehrkraft_id):
    """Alle vertrauten Geraete des Kontos; Rueckgabe: Anzahl."""
    return con.execute("DELETE FROM vertrautes_geraet WHERE lehrkraft_id = ?", (lehrkraft_id,)).rowcount


def sitzung_pruefen(con, token, uhr=None):
    """Kontoangaben zur Anmeldung im Cookie, oder None."""
    try:
        lid, ablauf, stand, signatur = (token or "").split(".")
        zeile = con.execute("SELECT * FROM lehrkraft WHERE id = ?", (int(lid),)).fetchone()
        if zeile is None or zeile["gesperrt"]:
            return None
        if int(ablauf) < (time.time() if uhr is None else uhr) or int(stand) != zeile["stand"]:
            return None
        if not hmac.compare_digest(signatur, _signatur(con, "%s.%s.%s" % (lid, ablauf, stand))):
            return None
        if con.execute("SELECT 1 FROM abgemeldet WHERE signatur = ?", (signatur,)).fetchone():
            return None
    except ValueError:
        return None
    return oeffentlich(zeile)


def abmelden(con, token, uhr=None):
    """Beendet diese Anmeldung, auch wenn jemand das Cookie kopiert hat."""
    if sitzung_pruefen(con, token, uhr) is None:
        return
    _lid, ablauf, _stand, signatur = token.split(".")
    con.execute("DELETE FROM abgemeldet WHERE ablauf < ?", (int(time.time() if uhr is None else uhr),))
    con.execute("INSERT OR IGNORE INTO abgemeldet (signatur, ablauf) VALUES (?, ?)", (signatur, int(ablauf)))


# --- Einrichtung: erstes Admin-Konto ---

def einrichtungscode(con):
    """Code fuer /einrichtung, solange es noch kein Konto gibt (sonst None). Wird beim ersten Aufruf erzeugt."""
    if hat_konten(con):
        return None
    code = db.einstellung(con, "einrichtungscode")
    if code is None:
        code = "-".join(secrets.token_hex(2).upper() for _ in range(3))
        db.einstellung_setzen(con, "einrichtungscode", code)
    return code


def einrichten(con, code, kuerzel, name, passwort):
    soll = einrichtungscode(con)
    if soll is None:
        raise KontoFehler("Die Einrichtung ist schon abgeschlossen. Bitte anmelden.")
    if not hmac.compare_digest((code or "").strip().upper(), soll):
        raise KontoFehler("Der Einrichtungscode stimmt nicht.")
    konto = anlegen(con, kuerzel, name, "admin", passwort, vorlaeufig=False)
    con.execute("DELETE FROM einstellung WHERE schluessel = 'einrichtungscode'")
    return konto


class Sperre:
    """Bremst Passwort-Raten: nach `grenze` Fehlern zu einem Schluessel (Adresse, oder Adresse und Konto) SPERRE_S
    Pause, jede weitere Sperre doppelt so lang (hoechstens SPERRE_MAX_S), bis eine Anmeldung damit klappt."""

    def __init__(self, uhr=time.time, grenze=FEHLVERSUCHE):
        self.uhr = uhr
        self.grenze = grenze
        self.rechner = {}   # Adresse -> (Fehlversuche, gesperrt bis, Anzahl Sperren bisher)

    def wartezeit(self, adresse):
        return max(0.0, self.rechner.get(adresse, (0, 0.0, 0))[1] - self.uhr())

    def fehlversuch(self, adresse):
        """Zaehlt einen Fehlversuch. Rueckgabe: Dauer der jetzt beginnenden Sperre in s, sonst 0."""
        fehler, _bis, stufe = self.rechner.get(adresse, (0, 0.0, 0))
        fehler += 1
        if len(self.rechner) > 1000:   # alte Eintraege vergessen
            grenze = self.uhr() - SPERRE_MAX_S
            self.rechner = {a: e for a, e in self.rechner.items() if e[1] > grenze}
        if fehler < self.grenze:
            self.rechner[adresse] = (fehler, 0.0, stufe)
            return 0
        dauer = min(SPERRE_MAX_S, SPERRE_S * 2 ** stufe)
        self.rechner[adresse] = (0, self.uhr() + dauer, stufe + 1)
        return dauer

    def erfolg(self, adresse):
        self.rechner.pop(adresse, None)
