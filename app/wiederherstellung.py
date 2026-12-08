"""Sicherung einspielen (Einstellungen > Sicherung, nur Admins): z. B. die Daten aus der Schule auf den Server im Internet
uebernehmen. Bauweise wie im Lehrerkalender MT und wie das Update:

  1. hochladen   Die Seite schickt die ZIP aus "Sicherung herunterladen" in Stuecken (je hoechstens 16 MB, damit kein
                 Proxy sie abweist). Der Webdienst prueft sie (ZIP lesbar, nur erlaubte Dateien, Datenbank unversehrt,
                 nicht neuer als dieses Programm, mindestens ein Admin-Konto, genug Platz) und legt sie als
                 <daten>/wiederherstellung/hochgeladen.zip bereit. Die Seite zeigt, was darin steht.
  2. anfordern   Mit Passwort bestaetigt: <daten>/wiederherstellung/einspielen (enthaelt die Pruefsumme der ZIP).
                 trackingdrs-wiederherstellen.path startet daraufhin als root deploy/wiederherstellen.sh.
  3. ausfuehren  root stoppt den Dienst und ruft "trackingdrs wiederherstellung-ausfuehren" auf - das laeuft wieder als
                 Dienstbenutzer, im eigenen Datenordner: Pruefsumme und ZIP noch einmal pruefen, den bisherigen Stand
                 sichern (<daten>/sicherungen/vor-wiederherstellung-*.zip), Datenbank, Fotos/Dokumente (bilder/) und
                 Logo austauschen, migrieren, alle Anmeldungen beenden. Danach startet root den Dienst wieder. root selbst
                 liest die hochgeladene Datei nie.
Ergebnisse von root in /var/lib/trackingdrs-wiederherstellung (lauf.json, protokoll.txt), fuer den Webdienst lesbar.
Nicht in der Sicherung und deshalb nicht betroffen: Zertifikat, VPN, Betriebsart (Schule/Internet).
"""
import datetime
import hashlib
import json
import os
import pathlib
import re
import shutil
import sqlite3
import stat
import zipfile
import zlib

from . import VERSION, db, updates

STAND_DIR = os.environ.get("TRACKINGDRS_WIEDERHERSTELLUNG_DIR", "/var/lib/trackingdrs-wiederherstellung")
EINHEIT = os.environ.get("TRACKINGDRS_WIEDERHERSTELLUNG_EINHEIT", "/etc/systemd/system/trackingdrs-wiederherstellen.path")
TEIL_MAX = 16 * 1024 * 1024               # ein Stueck beim Hochladen (Proxy laesst 30 MB je Anfrage durch)
MAX_HOCHLADEN = 8 * 1024 * 1024 * 1024    # ganze ZIP
MAX_ENTPACKT = 16 * 1024 * 1024 * 1024    # Summe der Dateien in der ZIP
DATENBANK = "trackingdrs.sqlite"
HOCHGELADEN = "hochgeladen.zip"
UPLOAD = "upload.tmp"
INFO = "hochgeladen.json"
AUFTRAG = "einspielen"
LAUF_MAX = datetime.timedelta(minutes=30)
SQLITE_KOPF = b"SQLite format 3\x00"
# was in einer Sicherung stehen darf (extras.sicherung): sonst nichts, und keine Pfade nach oben oder Unterordner
DATEI_BILD = re.compile(r"bilder/[A-Za-z0-9][A-Za-z0-9._-]{0,150}")
DATEI_LOGO = re.compile(r"logo\.[a-z]{2,5}")
DATEI_SONST = ("LIESMICH.txt",)


class WiederherstellungFehler(Exception):
    pass


def ordner(daten_dir):
    return os.path.join(daten_dir, "wiederherstellung")


def eingerichtet():
    return os.path.exists(EINHEIT)


def _pruefsumme(pfad):
    h = hashlib.sha256()
    with open(pfad, "rb") as f:
        for teil in iter(lambda: f.read(1024 * 1024), b""):
            h.update(teil)
    return h.hexdigest()


def _zahl(con, sql):
    try:
        zeile = con.execute(sql).fetchone()
    except sqlite3.Error:
        return None
    return zeile[0] if zeile else None


def _groesse(pfad):
    """Belegter Platz einer Datei oder eines Ordners (ohne Unterordner, so legt TrackingDRS seine Dateien ab)."""
    if os.path.isfile(pfad):
        return os.path.getsize(pfad)
    try:
        return sum(e.stat().st_size for e in os.scandir(pfad) if e.is_file(follow_symlinks=False))
    except OSError:
        return 0


# --- Pruefen ---

def _zip_lesen(pfad):
    """Inhaltsverzeichnis der ZIP pruefen. Rueckgabe: (Eintrag der Datenbank, Bilder, Logos, Summe entpackt)."""
    try:
        z = zipfile.ZipFile(pfad)
    except (zipfile.BadZipFile, OSError):
        raise WiederherstellungFehler("Das ist keine lesbare ZIP-Datei. Bitte eine Sicherung aus „Sicherung herunterladen“ nehmen.") from None
    with z:
        datenbank, bilder, logos, summe = None, [], [], 0
        for e in z.infolist():
            if e.is_dir():
                if e.filename.rstrip("/") == "bilder":
                    continue
                raise WiederherstellungFehler("Die ZIP-Datei enthält einen unerwarteten Ordner (%s)." % e.filename[:60])
            name = e.filename
            if name == DATENBANK:
                datenbank = e
            elif DATEI_BILD.fullmatch(name) and ".." not in name:
                bilder.append(e)
            elif DATEI_LOGO.fullmatch(name):
                logos.append(e)
            elif name not in DATEI_SONST:
                raise WiederherstellungFehler("Die ZIP-Datei enthält eine unerwartete Datei (%s). Bitte eine Sicherung aus "
                                              "„Sicherung herunterladen“ nehmen." % name[:60])
            summe += e.file_size
        if datenbank is None:
            raise WiederherstellungFehler("In der ZIP-Datei fehlt die Datenbank (%s). Bitte eine Sicherung aus „Sicherung "
                                          "herunterladen“ nehmen." % DATENBANK)
        if summe > MAX_ENTPACKT:
            raise WiederherstellungFehler("Der Inhalt der ZIP-Datei ist zu groß.")
        return datenbank, bilder, logos, summe


def _entpacken(z, eintrag, ziel):
    """Eine Datei aus der ZIP schreiben, hoechstens so gross wie angegeben (gepackte Riesendateien)."""
    geschrieben = 0
    with z.open(eintrag) as rein, open(ziel, "wb") as raus:
        for teil in iter(lambda: rein.read(1024 * 1024), b""):
            geschrieben += len(teil)
            if geschrieben > eintrag.file_size:
                raise WiederherstellungFehler("Die ZIP-Datei ist beschädigt (%s)." % eintrag.filename[:60])
            raus.write(teil)


def _datenbank_holen(zip_pfad, ziel):
    datenbank, _bilder, _logos, _summe = _zip_lesen(zip_pfad)
    try:
        with zipfile.ZipFile(zip_pfad) as z:
            _entpacken(z, datenbank, ziel)
    except (zipfile.BadZipFile, OSError, RuntimeError, EOFError, zlib.error):
        raise WiederherstellungFehler("Die Datenbank lässt sich nicht aus der ZIP-Datei holen (ZIP beschädigt).") from None


def datenbank_pruefen(pfad):
    """Datenbank der Sicherung nur lesend pruefen. Rueckgabe: was die Seite vor dem Einspielen zeigt, sonst Fehler."""
    try:
        with open(pfad, "rb") as f:
            kopf = f.read(16)
    except OSError:
        raise WiederherstellungFehler("Die Datenbank lässt sich nicht lesen.") from None
    if kopf != SQLITE_KOPF:
        raise WiederherstellungFehler("Das ist keine Datenbank von TrackingDRS.")
    try:
        # immutable: nur lesen, ohne Sperren und ohne -wal/-shm daneben anzulegen
        con = sqlite3.connect(pathlib.Path(os.path.abspath(pfad)).as_uri() + "?mode=ro&immutable=1", uri=True)
    except sqlite3.Error:
        raise WiederherstellungFehler("Die Datenbank lässt sich nicht öffnen.") from None
    try:
        try:
            ergebnis = con.execute("PRAGMA integrity_check").fetchone()[0]
        except sqlite3.Error:
            ergebnis = "Fehler"
        if ergebnis != "ok":
            raise WiederherstellungFehler("Die Datenbank in der Sicherung ist beschädigt (%s)." % str(ergebnis)[:80])
        stand = con.execute("PRAGMA user_version").fetchone()[0]
        tabellen = {z[0] for z in con.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
        if stand < 1 or not {"lehrkraft", "projekt", "einstellung", "ereignis"} <= tabellen:
            raise WiederherstellungFehler("Das ist keine Datenbank von TrackingDRS.")
        if stand > len(db.MIGRATIONEN):
            raise WiederherstellungFehler(
                "Die Sicherung stammt aus einer neueren Version (Datenbankstand %d, hier %d). Bitte TrackingDRS hier zuerst "
                "aktualisieren (Version und Update), dann die Sicherung einspielen." % (stand, len(db.MIGRATIONEN)))
        admins = [z[0] for z in con.execute("SELECT kuerzel FROM lehrkraft WHERE rolle = 'admin' AND gesperrt = 0 ORDER BY kuerzel")]
        if not admins:
            raise WiederherstellungFehler("In der Sicherung gibt es kein (entsperrtes) Admin-Konto. Danach käme niemand mehr an die "
                                          "Verwaltung, deshalb wird sie nicht eingespielt.")
        return {
            "stand": stand, "aktueller_stand": len(db.MIGRATIONEN), "version": VERSION,
            "konten": _zahl(con, "SELECT COUNT(*) FROM lehrkraft"), "admins": admins,
            "projekte": _zahl(con, "SELECT COUNT(*) FROM projekt WHERE archiviert = 0"),
            "archiviert": _zahl(con, "SELECT COUNT(*) FROM projekt WHERE archiviert != 0"),
            "mitglieder": _zahl(con, "SELECT COUNT(*) FROM mitglied") if "mitglied" in tabellen else None,
            "eintraege": _zahl(con, "SELECT COUNT(*) FROM ereignis"),
            "letzte_aenderung": _zahl(con, "SELECT MAX(zeit) FROM ereignis"),
        }
    finally:
        con.close()


def _platz(daten_dir, summe):
    """Frei, noetig: neue Dateien entpackt, dazu die Sicherung des jetzigen Stands (Fotos sind schon gepackt) und Reserve."""
    jetzt = _groesse(os.path.join(daten_dir, "bilder")) + _groesse(os.path.join(daten_dir, DATENBANK))
    return shutil.disk_usage(daten_dir).free, int((summe + jetzt) * 1.1) + 50 * 1024 * 1024


def pruefen(zip_pfad, daten_dir):
    """Hochgeladene ZIP vollstaendig pruefen (Inhalt, Datenbank, Platz). Rueckgabe: Angaben fuer die Seite."""
    _datenbank, bilder, logos, summe = _zip_lesen(zip_pfad)
    o = ordner(daten_dir)
    os.makedirs(o, mode=0o750, exist_ok=True)
    probe = os.path.join(o, "probe.sqlite")
    try:
        _datenbank_holen(zip_pfad, probe)
        angaben = datenbank_pruefen(probe)
    finally:
        if os.path.exists(probe):
            os.remove(probe)
    frei, noetig = _platz(daten_dir, summe)
    if frei < noetig:
        raise WiederherstellungFehler("Zu wenig Platz im Container: frei %d MB, nötig etwa %d MB (Sicherung entpackt und Sicherung "
                                      "des jetzigen Stands). Bitte die Festplatte des Containers vergrößern." % (frei // 2**20, noetig // 2**20))
    angaben.update(dateien=len(bilder), dateien_groesse=sum(e.file_size for e in bilder), logo=bool(logos),
                   groesse=os.path.getsize(zip_pfad))
    return angaben


# --- Hochladen (in Stuecken) ---

def teil_annehmen(daten_dir, start, schreiben):
    """Ein Stueck der ZIP anhaengen. start: Position des Stuecks (0 = neue Datei). schreiben(datei) schreibt es.
    Rueckgabe: bisher angekommene Bytes."""
    o = ordner(daten_dir)
    os.makedirs(o, mode=0o750, exist_ok=True)
    pfad = os.path.join(o, UPLOAD)
    if stand(daten_dir)["wartet"]:
        raise WiederherstellungFehler("Das Einspielen ist schon beauftragt.")
    if start == 0:
        modus = "wb"
    else:
        if not os.path.isfile(pfad) or os.path.getsize(pfad) != start:
            raise WiederherstellungFehler("Das Hochladen ist durcheinandergeraten. Bitte noch einmal von vorn.")
        modus = "ab"
    with open(pfad, modus) as f:
        schreiben(f)
    groesse = os.path.getsize(pfad)
    if groesse > MAX_HOCHLADEN:
        os.remove(pfad)
        raise WiederherstellungFehler("Die Sicherung ist zu groß (höchstens %d GB)." % (MAX_HOCHLADEN // 2**30))
    return groesse


def bereitlegen(quelle, daten_dir, verschieben=False):
    """ZIP pruefen und als hochgeladen.zip bereitlegen. verschieben: quelle liegt schon im Ordner (Upload) und wird
    umbenannt statt kopiert. Rueckgabe: Angaben."""
    o = ordner(daten_dir)
    os.makedirs(o, mode=0o750, exist_ok=True)
    try:
        with open(quelle, "rb") as f:
            kopf = f.read(4)
    except OSError:
        raise WiederherstellungFehler("Die Sicherung lässt sich nicht lesen.") from None
    if not kopf.startswith(b"PK"):
        raise WiederherstellungFehler("Bitte eine Sicherung als ZIP aus „Sicherung herunterladen“ wählen.")
    neu = os.path.join(o, HOCHGELADEN + ".neu")
    try:
        if verschieben:
            os.replace(quelle, neu)
        else:
            shutil.copyfile(quelle, neu)
        os.chmod(neu, 0o640)
        angaben = pruefen(neu, daten_dir)
        angaben.update(pruefsumme=_pruefsumme(neu), hochgeladen=db.jetzt())
        os.replace(neu, os.path.join(o, HOCHGELADEN))
    finally:
        if os.path.exists(neu):
            os.remove(neu)
    _schreiben_json(os.path.join(o, INFO), angaben)
    return angaben


def _schreiben_json(pfad, daten):
    with open(pfad + ".neu", "w", encoding="utf-8") as f:
        json.dump(daten, f, ensure_ascii=False)
    os.replace(pfad + ".neu", pfad)


def _lesen_json(pfad):
    try:
        with open(pfad, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return None


def hochgeladen(daten_dir):
    info = _lesen_json(os.path.join(ordner(daten_dir), INFO))
    return info if info and os.path.exists(os.path.join(ordner(daten_dir), HOCHGELADEN)) else None


def verwerfen(daten_dir):
    for name in (HOCHGELADEN, INFO, AUFTRAG, UPLOAD):
        try:
            os.remove(os.path.join(ordner(daten_dir), name))
        except OSError:
            pass


# --- Stand und Auftrag ---

def _protokoll():
    try:
        with open(os.path.join(STAND_DIR, "protokoll.txt"), encoding="utf-8", errors="replace") as f:
            return "".join(f.readlines()[-200:])
    except OSError:
        return ""


def _laeuft(lauf):
    if not lauf or not lauf.get("beginn") or lauf.get("ende"):
        return False
    try:
        return datetime.datetime.fromisoformat(db.jetzt()) - datetime.datetime.fromisoformat(lauf["beginn"]) < LAUF_MAX
    except ValueError:
        return False


def stand(daten_dir):
    lauf = _lesen_json(os.path.join(STAND_DIR, "lauf.json"))
    return {"eingerichtet": eingerichtet(), "hochgeladen": hochgeladen(daten_dir), "lauf": lauf, "laeuft": _laeuft(lauf),
            "wartet": os.path.exists(os.path.join(ordner(daten_dir), AUFTRAG)), "protokoll": _protokoll(),
            "teil_max": TEIL_MAX}


def anfordern(daten_dir, pruefsumme):
    """Einspielen beauftragen (das Passwort prueft der Server vorher)."""
    if not eingerichtet():
        raise WiederherstellungFehler("Das Einspielen über die Seite geht nur im Container (nach dem nächsten Update).")
    s = stand(daten_dir)
    if s["laeuft"] or s["wartet"]:
        raise WiederherstellungFehler("Es läuft schon ein Einspielen. Bitte kurz warten.")
    info = s["hochgeladen"]
    if not info:
        raise WiederherstellungFehler("Es liegt keine Sicherung bereit. Bitte zuerst hochladen.")
    if not pruefsumme or pruefsumme != info.get("pruefsumme"):
        raise WiederherstellungFehler("Die bereitliegende Sicherung hat sich geändert. Bitte noch einmal hochladen.")
    _schreiben_json(os.path.join(ordner(daten_dir), AUFTRAG), {"pruefsumme": pruefsumme, "zeit": db.jetzt()})


def _auftrag_lesen(pfad):
    """Auftrag lesen und loeschen; kein Verweis, nur eine kleine regulaere Datei."""
    try:
        fd = os.open(pfad, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
    except OSError:
        return None
    try:
        roh = os.read(fd, 4096) if stat.S_ISREG(os.fstat(fd).st_mode) else b""
    finally:
        os.close(fd)
        try:
            os.unlink(pfad)
        except OSError:
            pass
    try:
        d = json.loads(roh.decode("utf-8"))
    except ValueError:
        return None
    return d if isinstance(d, dict) else None


# --- Ausfuehren (Dienst gestoppt, als Dienstbenutzer) ---

def ausfuehren(daten_dir, mit_auftrag=True, ausgabe=print):
    """Datenbank, Fotos/Dokumente und Logo gegen die bereitliegende Sicherung tauschen.
    mit_auftrag: nur mit Auftrag aus der Seite (Pruefsumme muss passen); False = von der Konsole."""
    o = ordner(daten_dir)
    quelle = os.path.join(o, HOCHGELADEN)
    auftrag = None
    if mit_auftrag:
        auftrag = _auftrag_lesen(os.path.join(o, AUFTRAG))
        if not auftrag:
            raise WiederherstellungFehler("Kein Auftrag gefunden.")
    info = hochgeladen(daten_dir)
    if not info:
        raise WiederherstellungFehler("Es liegt keine Sicherung bereit.")
    if os.path.islink(quelle) or not os.path.isfile(quelle):
        raise WiederherstellungFehler("Die bereitliegende Sicherung ist keine normale Datei.")
    summe = _pruefsumme(quelle)
    if summe != info.get("pruefsumme") or (auftrag is not None and summe != auftrag.get("pruefsumme")):
        raise WiederherstellungFehler("Die bereitliegende Sicherung hat sich geändert. Nichts eingespielt.")
    angaben = pruefen(quelle, daten_dir)
    ausgabe("Sicherung geprüft: Datenbankstand %d, %s Konten (Admins: %s), %s Projekte, %d Dateien, letzte Änderung %s" % (
        angaben["stand"], angaben["konten"], ", ".join(angaben["admins"]), angaben["projekte"], angaben["dateien"],
        angaben["letzte_aenderung"] or "–"))

    ziel = os.path.join(daten_dir, DATENBANK)
    if os.path.exists(ziel):
        con = db.verbinden(ziel)
        try:
            ausgabe("Bisheriger Stand gesichert: %s" % updates.sicherung_ablegen(con, daten_dir, art="wiederherstellung"))
        finally:
            con.close()

    # erst alles neben den alten Stand entpacken, dann in einem Zug austauschen
    _datenbank, bilder, logos, _summe = _zip_lesen(quelle)
    neu_db = ziel + ".neu"
    neu_bilder = os.path.join(daten_dir, "bilder.neu")
    neu_logos = os.path.join(o, "logo.neu")
    for weg in (neu_bilder, neu_logos):
        shutil.rmtree(weg, ignore_errors=True)
    os.makedirs(neu_bilder, mode=0o750)
    os.makedirs(neu_logos, mode=0o750)
    try:
        with zipfile.ZipFile(quelle) as z:
            _entpacken(z, _datenbank, neu_db)
            for e in bilder:
                _entpacken(z, e, os.path.join(neu_bilder, os.path.basename(e.filename)))
            for e in logos:
                _entpacken(z, e, os.path.join(neu_logos, e.filename))
    except (zipfile.BadZipFile, OSError, RuntimeError, EOFError, zlib.error) as f:
        for weg in (neu_bilder, neu_logos):
            shutil.rmtree(weg, ignore_errors=True)
        if os.path.exists(neu_db):
            os.remove(neu_db)
        raise WiederherstellungFehler("Entpacken fehlgeschlagen, nichts eingespielt (%s)." % str(f)[:120]) from None
    for pfad in [neu_db] + [os.path.join(neu_bilder, n) for n in os.listdir(neu_bilder)]:
        os.chmod(pfad, 0o640)

    for rest in (ziel + "-wal", ziel + "-shm"):   # zum alten Stand: darf nie auf die neue Datei angewandt werden
        if os.path.exists(rest):
            os.remove(rest)
    os.replace(neu_db, ziel)
    alt_bilder = os.path.join(daten_dir, "bilder.alt")
    shutil.rmtree(alt_bilder, ignore_errors=True)
    if os.path.isdir(os.path.join(daten_dir, "bilder")):
        os.replace(os.path.join(daten_dir, "bilder"), alt_bilder)
    os.replace(neu_bilder, os.path.join(daten_dir, "bilder"))
    shutil.rmtree(alt_bilder, ignore_errors=True)
    for name in os.listdir(daten_dir):
        if DATEI_LOGO.fullmatch(name):
            os.remove(os.path.join(daten_dir, name))
    for name in os.listdir(neu_logos):
        os.replace(os.path.join(neu_logos, name), os.path.join(daten_dir, name))
    shutil.rmtree(neu_logos, ignore_errors=True)
    ausgabe("Datenbank, %d Dateien%s ausgetauscht." % (len(bilder), " und Logo" if logos else ""))

    con = db.oeffnen(daten_dir)   # migriert auf den Stand dieses Programms
    try:
        with db.transaktion(con):
            con.execute("DELETE FROM einstellung WHERE schluessel = 'sitzung_geheimnis'")   # alle Anmeldungen enden
        ausgabe("Datenbank auf Stand %d gebracht. Alle Anmeldungen sind beendet." % con.execute("PRAGMA user_version").fetchone()[0])
    finally:
        con.close()
    verwerfen(daten_dir)
    return angaben
