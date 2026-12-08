"""Befehle fuer die Konsole des Containers (Aufruf ueber /usr/local/bin/trackingdrs):

  trackingdrs einrichtungscode            Code fuer /einrichtung zeigen (nur solange es kein Konto gibt)
  trackingdrs konten                      alle Lehrkraft-Konten auflisten
  trackingdrs admin <kuerzel> <name...>   Admin-Konto mit vorlaeufigem Passwort anlegen (Notfall)
  trackingdrs passwort <kuerzel>          vorlaeufiges Passwort setzen und Konto entsperren (Notfall)
  trackingdrs zwei-faktor <kuerzel>       Zwei-Faktor-Anmeldung zuruecksetzen (Handy und Codes weg, Notfall)
  trackingdrs sicherung                   Sicherung (ZIP) nach /var/lib/trackingdrs/sicherungen (vor jedem Update)
  trackingdrs wiederherstellung-pruefen <zip>    Sicherung pruefen und zum Einspielen bereitlegen
  trackingdrs wiederherstellung-ausfuehren [--konsole]   bereitgelegte Sicherung einspielen (bei gestopptem Dienst;
                                          von trackingdrs-wiederherstellen als root aufgerufen)
  trackingdrs vpn einrichten|status|server|aus   WireGuard zum Server (als root, siehe deploy/vpn.sh)
"""
import os
import secrets
import sys

from . import db, konten, updates, wiederherstellung


def _vorlaeufig():
    return secrets.token_urlsafe(9)


def _angaben_zeigen(a):
    print("In der Sicherung:")
    print("  letzte Änderung   %s" % (a["letzte_aenderung"] or "–"))
    print("  Konten            %s (Admins: %s)" % (a["konten"], ", ".join(a["admins"])))
    print("  Projekte          %s (dazu %s archiviert)" % (a["projekte"], a["archiviert"]))
    print("  Teammitglieder    %s" % a["mitglieder"])
    print("  Fotos, Dokumente  %d (%d MB)%s" % (a["dateien"], a["dateien_groesse"] // 2**20, ", mit Logo" if a["logo"] else ""))
    print("  Datenbankstand    %d%s" % (a["stand"], " (wird auf %d gebracht)" % a["aktueller_stand"] if a["stand"] < a["aktueller_stand"] else ""))


def main(argv):
    daten_dir = os.environ.get("TRACKINGDRS_DATEN", "/var/lib/trackingdrs")
    befehl = argv[0] if argv else ""
    # Einspielen ohne offene Verbindung zur Datenbank, die gleich ausgetauscht wird
    if befehl == "wiederherstellung-pruefen" and len(argv) == 2:
        _angaben_zeigen(wiederherstellung.bereitlegen(argv[1], daten_dir))
        return 0
    if befehl == "wiederherstellung-ausfuehren":
        wiederherstellung.ausfuehren(daten_dir, mit_auftrag="--konsole" not in argv)
        return 0
    con = db.oeffnen(daten_dir)
    if befehl == "einrichtungscode":
        code = konten.einrichtungscode(con)
        print(code if code else "Die Einrichtung ist abgeschlossen (es gibt schon ein Konto).")
    elif befehl == "konten":
        for k in konten.liste(con):
            print("%-8s %-10s %s%s%s" % (k["kuerzel"], k["rolle"], k["name"], "  (gesperrt)" if k["gesperrt"] else "",
                                         "  (Zwei-Faktor)" if k["zwei_faktor"] else ""))
    elif befehl == "admin" and len(argv) >= 3:
        pw = _vorlaeufig()
        with db.transaktion(con):
            k = konten.anlegen(con, argv[1], " ".join(argv[2:]), "admin", pw, vorlaeufig=True)
        print("Admin %s angelegt. Vorläufiges Passwort: %s (muss bei der ersten Anmeldung geändert werden)" % (k["kuerzel"], pw))
    elif befehl == "passwort" and len(argv) == 2:
        zeile = con.execute("SELECT id FROM lehrkraft WHERE kuerzel = ?", (argv[1].lower(),)).fetchone()
        if zeile is None:
            print("Kein Konto mit dem Kürzel %s." % argv[1])
            return 1
        pw = _vorlaeufig()
        with db.transaktion(con):
            konten.passwort_setzen(con, zeile[0], pw, vorlaeufig=True)
            con.execute("UPDATE lehrkraft SET gesperrt = 0 WHERE id = ?", (zeile[0],))
        print("Vorläufiges Passwort für %s: %s (muss bei der nächsten Anmeldung geändert werden)" % (argv[1].lower(), pw))
    elif befehl == "zwei-faktor" and len(argv) == 2:
        zeile = con.execute("SELECT id FROM lehrkraft WHERE kuerzel = ?", (argv[1].lower(),)).fetchone()
        if zeile is None:
            print("Kein Konto mit dem Kürzel %s." % argv[1])
            return 1
        with db.transaktion(con):
            konten.zwei_faktor_entfernen(con, zeile[0])
        print("Zwei-Faktor-Anmeldung für %s zurückgesetzt. Bei der nächsten Anmeldung neu einrichten." % argv[1].lower())
    elif befehl == "sicherung":
        print("Sicherung angelegt: %s" % updates.sicherung_ablegen(con, daten_dir))
    else:
        print(__doc__)
        return 1
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (konten.KontoFehler, wiederherstellung.WiederherstellungFehler) as f:
        print(f)
        sys.exit(1)
