"""Gruppen-Passwort (Stufe R): Die Lehrkraft kann je Projekt ein Passwort vergeben. Dann zeigt der Team-Link erst nach
dem Passwort etwas an. Ein Passwort je Gruppe, kein zweiter Faktor.

Das Passwort steht lesbar in projekt.team_passwort, damit die Lehrkraft es der Gruppe noch einmal sagen kann (leer oder
NULL = kein Passwort, der Link genuegt wie bisher). Ein Geraet bekommt nach dem Passwort ein signiertes Cookie je Projekt:
<projekt>.<stand>.<ablauf>.<signatur>. Aendern oder Entfernen des Passworts zaehlt projekt.team_stand hoch, damit enden
alle Anmeldungen der Gruppe. Ohne "angemeldet bleiben" ist es ein Sitzungs-Cookie (bis der Browser zu ist, hoechstens
SITZUNG_S), mit 30 Tage.
"""
import hmac
import time

from . import db, konten
from .projekte import ProjektFehler

SITZUNG_S = 12 * 3600          # ohne "angemeldet bleiben": Schul-PC, Browser bleibt evtl. offen
MERKEN_S = 30 * 24 * 3600      # mit "angemeldet bleiben": eigenes Handy
MIN_LAENGE, MAX_LAENGE = 4, 64


def cookie_name(pid):
    return "tdrs_team%d" % pid


def passwort(con, pid):
    """Das Passwort des Projekts oder None."""
    z = con.execute("SELECT team_passwort FROM projekt WHERE id = ?", (pid,)).fetchone()
    return z[0] if z is not None and z[0] else None


def setzen(con, wer, pid, neu):
    """Passwort setzen, aendern oder (leer) entfernen. Alle angemeldeten Geraete der Gruppe werden abgemeldet."""
    neu = (neu or "").strip()
    if neu and not MIN_LAENGE <= len(neu) <= MAX_LAENGE:
        raise ProjektFehler("Das Passwort muss %d bis %d Zeichen lang sein." % (MIN_LAENGE, MAX_LAENGE))
    alt = passwort(con, pid)
    if (neu or None) == alt:
        return
    with db.transaktion(con):
        con.execute("UPDATE projekt SET team_passwort = ?, team_stand = team_stand + 1 WHERE id = ?", (neu or None, pid))
        # das Passwort selbst steht nie im Verlauf
        db.ereignis(con, pid, "lehrkraft", wer, "team_passwort",
                    aktion="entfernt" if not neu else "geaendert" if alt else "gesetzt")


def _stand(con, pid):
    return con.execute("SELECT team_stand FROM projekt WHERE id = ?", (pid,)).fetchone()[0]


def anmeldung_erzeugen(con, pid, merken, uhr=None):
    """Wert fuer das Cookie und seine Lebensdauer in s (None = Sitzungs-Cookie)."""
    dauer = MERKEN_S if merken else SITZUNG_S
    ablauf = int((time.time() if uhr is None else uhr) + dauer)
    text = "%d.%d.%d" % (pid, _stand(con, pid), ablauf)
    return "%s.%s" % (text, konten._signatur(con, "team." + text)), (dauer if merken else None)


def angemeldet(con, pid, wert, uhr=None):
    """Gilt das Cookie fuer dieses Projekt (richtiges Projekt, aktueller Stand, nicht abgelaufen, Signatur)?"""
    try:
        p, stand, ablauf, signatur = (wert or "").split(".")
        p, stand, ablauf = int(p), int(stand), int(ablauf)
    except ValueError:
        return False
    if p != pid or ablauf < (time.time() if uhr is None else uhr) or stand != _stand(con, pid):
        return False
    return hmac.compare_digest(signatur, konten._signatur(con, "team.%d.%d.%d" % (p, stand, ablauf)))


def pruefen(con, pid, eingabe):
    """Stimmt das eingegebene Passwort? (Vergleich in konstanter Zeit, Gross-/Kleinschreibung zaehlt.)"""
    soll = passwort(con, pid)
    return soll is not None and hmac.compare_digest((eingabe or "").strip().encode(), soll.encode())
