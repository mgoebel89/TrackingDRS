"""Zwei-Faktor-Anmeldung fuer Lehrkraefte: Einmal-Codes aus einer Authenticator-App (TOTP nach RFC 6238: SHA-1,
30 Sekunden, 6 Ziffern, wie Google/Microsoft Authenticator, FreeOTP, Aegis) und zehn Wiederherstellungscodes fuer
den Fall, dass das Handy weg ist.

Ablauf beim Einrichten: einrichten_beginnen() legt ein neues Geheimnis in lehrkraft.totp_neu ab (das bisherige gilt
weiter), einrichten_bestaetigen() prueft einen Code aus der App und uebernimmt es erst dann nach totp_geheim.
Jeder Code gilt nur einmal (totp_schritt merkt sich den letzten benutzten Zeitschritt).
Wiederherstellungscodes stehen nur als SHA-256 in der Datenbank und gelten je einmal.
"""
import base64
import hashlib
import hmac
import json
import re
import secrets
import struct
import time
import urllib.parse

SCHRITT_S = 30
STELLEN = 6
FENSTER = 1                 # ein Zeitschritt davor und danach (Uhr am Handy geht etwas falsch)
ANZAHL_CODES = 10
CODE_ZEICHEN = "abcdefghjkmnpqrstuvwxyz23456789"   # ohne 0/o, 1/l/i
AUSSTELLER = "TrackingDRS"


class ZweiFaktorFehler(Exception):
    """Fehler mit einer Meldung fuer die Oberflaeche."""


def geheimnis_neu():
    """160 Bit, Base32 ohne Auffuellzeichen (so erwarten es die Apps)."""
    return base64.b32encode(secrets.token_bytes(20)).decode("ascii").rstrip("=")


def _schluessel(geheimnis):
    text = re.sub(r"[\s-]", "", geheimnis or "").upper()
    return base64.b32decode(text + "=" * (-len(text) % 8))


def code_fuer(geheimnis, schritt):
    """Code fuer einen Zeitschritt (Zahl der 30-Sekunden-Abschnitte seit 1970)."""
    mac = hmac.new(_schluessel(geheimnis), struct.pack(">Q", schritt), hashlib.sha1).digest()
    versatz = mac[-1] & 0x0F
    zahl = struct.unpack(">I", mac[versatz:versatz + 4])[0] & 0x7FFFFFFF
    return str(zahl % 10 ** STELLEN).zfill(STELLEN)


def schritt_jetzt(uhr=None):
    return int((time.time() if uhr is None else uhr) // SCHRITT_S)


def code_pruefen(geheimnis, code, letzter_schritt=0, uhr=None):
    """Zeitschritt des passenden Codes, oder None. Codes aus Zeitschritten bis letzter_schritt gelten nicht mehr."""
    code = re.sub(r"\s", "", code or "")
    if not re.fullmatch(r"\d{%d}" % STELLEN, code) or not geheimnis:
        return None
    jetzt = schritt_jetzt(uhr)
    for schritt in range(jetzt - FENSTER, jetzt + FENSTER + 1):
        if schritt > (letzter_schritt or 0) and hmac.compare_digest(code_fuer(geheimnis, schritt), code):
            return schritt
    return None


def uri(geheimnis, konto, aussteller=AUSSTELLER):
    """otpauth-Adresse fuer den QR-Code: die App zeigt dann 'Aussteller (konto)'."""
    name = urllib.parse.quote("%s:%s" % (aussteller, konto))
    return "otpauth://totp/%s?%s" % (name, urllib.parse.urlencode(
        {"secret": geheimnis, "issuer": aussteller, "algorithm": "SHA1", "digits": STELLEN, "period": SCHRITT_S}))


def lesbar(geheimnis):
    """Zum Abtippen in Vierergruppen."""
    return " ".join(geheimnis[i:i + 4] for i in range(0, len(geheimnis), 4))


def _code_hash(code):
    return hashlib.sha256(re.sub(r"[\s-]", "", code or "").lower().encode()).hexdigest()


def codes_neu():
    """Zehn Wiederherstellungscodes (je 10 Zeichen, als xxxxx-xxxxx). Rueckgabe: (Codes zum Anzeigen, JSON fuer die DB)."""
    codes = []
    for _ in range(ANZAHL_CODES):
        z = "".join(secrets.choice(CODE_ZEICHEN) for _ in range(10))
        codes.append(z[:5] + "-" + z[5:])
    return codes, json.dumps([_code_hash(c) for c in codes])


def code_einloesen(gespeichert, code):
    """Prueft einen Wiederherstellungscode. Rueckgabe: neues JSON ohne diesen Code, oder None, wenn er nicht passt."""
    try:
        liste = json.loads(gespeichert or "[]")
    except ValueError:
        return None
    soll = _code_hash(code)
    treffer = [h for h in liste if hmac.compare_digest(h, soll)]
    if not treffer or len(re.sub(r"[\s-]", "", code or "")) != 10:
        return None
    liste.remove(treffer[0])
    return json.dumps(liste)


def codes_uebrig(gespeichert):
    try:
        return len(json.loads(gespeichert or "[]"))
    except ValueError:
        return 0
