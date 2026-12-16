"""Bildschirmfotos fuer die Anleitungen (web/anl-*.png) und die Lage der roten Punkte (data-x/data-y in den HTML-Seiten).

Nach Aenderungen an der Oberflaeche neu ausfuehren. Braucht Playwright (pip install playwright, playwright install chromium)
und Pillow sowie einen laufenden Testserver mit Beispieldaten (tests/dev_server.py), dazu:
  TRACKINGDRS_FOTO_URL      Adresse des Testservers (Vorgabe http://127.0.0.1:8461)
  TRACKINGDRS_FOTO_TEAM     Pfad eines Team-Links mit Beispieldaten, z. B. /t/abc...
  TRACKINGDRS_FOTO_KUERZEL, TRACKINGDRS_FOTO_PASSWORT   Testkonto fuer den Lehrerbereich (Projekt 1 muss es geben)
  oder statt dessen TRACKINGDRS_FOTO_SITZUNG   Wert eines Sitzungs-Cookies (tdrs), z. B. aus konten.sitzung_erzeugen
Jede Erklaerung mit data-wo nennt das Element: css=<Selektor>[|n] (n-tes Vorkommen, ab 0) oder text=<Text>[|knopf].
Der Punkt sitzt mittig, bei breiten Elementen links.
"""
import io, json, os, pathlib, re
from PIL import Image
from playwright.sync_api import sync_playwright


REPO = pathlib.Path(__file__).resolve().parent.parent
BASIS = os.environ.get("TRACKINGDRS_FOTO_URL", "http://127.0.0.1:8461").rstrip("/")
TEAM = BASIS + os.environ.get("TRACKINGDRS_FOTO_TEAM", "")
KUERZEL = os.environ.get("TRACKINGDRS_FOTO_KUERZEL", "")
PW = os.environ.get("TRACKINGDRS_FOTO_PASSWORT", "")
SITZUNG = os.environ.get("TRACKINGDRS_FOTO_SITZUNG", "")
PC = {"width": 1280, "height": 820}
PC_HOCH = {"width": 1280, "height": 960}   # Seiten mit Balken und Warnungen oben (0.26.1)

FOTOS = [   # (Datei, Name in data-bild, Seite (html), Adresse, Lehrkraft?, Viewport, Skalierung)
    ("anl-uebersicht.png", "uebersicht", "anleitung.html", TEAM + "#uebersicht", False, PC_HOCH, 1.25),
    ("anl-sheet.png", "sheet", "anleitung.html", TEAM + "#sheet", False, PC_HOCH, 1.25),
    ("anl-besprechung.png", "besprechung", "anleitung.html", TEAM + "#besprechung", False, PC, 1.25),
    ("anl-anfragen.png", "anfragen", "anleitung.html", TEAM + "#anfragen", False, PC, 1.25),
    ("anl-bestellung.png", "bestellung", "anleitung.html", TEAM + "#bestellung", False, PC, 1.25),
    ("anl-handy.png", "handy", "anleitung.html", TEAM + "#uebersicht", False, {"width": 390, "height": 1000}, 2),
    ("anl-lk-cockpit.png", "lk-cockpit", "anleitung-lehrkraft.html", BASIS + "/lehrer#cockpit", True, PC, 1.25),
    ("anl-lk-projekt.png", "lk-projekt", "anleitung-lehrkraft.html", BASIS + "/lehrer#projekt/1", True, PC, 1.25),
    ("anl-lk-termine.png", "lk-termine", "anleitung-lehrkraft.html", BASIS + "/lehrer#termine", True, PC, 1.25),
]


def element(seite, wo):
    art, _, rest = wo.partition("=")
    ziel, _, zusatz = rest.partition("|")
    if art == "css":
        return seite.locator(ziel).nth(int(zusatz or 0))
    if zusatz == "knopf":
        return seite.get_by_role("button", name=ziel, exact=True).first
    return seite.get_by_text(ziel).first


def punkte_der_seite(html, name):
    a = html.index('<ol class="erklaerung" data-bild="%s">' % name)
    teil = html[a:html.index("</ol>", a)]
    return re.findall(r'<li data-nr="(\d+)" data-wo="([^"]+)"', teil)


def eintragen(html, name, lage):
    a = html.index('<ol class="erklaerung" data-bild="%s">' % name)
    b = html.index("</ol>", a)
    teil = html[a:b]
    for nr, (x, y) in lage.items():
        teil = re.sub(r'(<li data-nr="%s" data-wo="[^"]+")(?: data-x="[^"]*" data-y="[^"]*")?' % nr,
                      r'\1 data-x="%.1f" data-y="%.1f"' % (x, y), teil)
    return html[:a] + teil + html[b:]


def main():
    seiten = {d: (REPO / "web" / d).read_bytes().decode("utf-8") for d in {f[2] for f in FOTOS}}
    with sync_playwright() as p:
        b = p.chromium.launch()
        kontexte = {}
        for datei, name, html, url, lehrkraft, vp, skala in FOTOS:
            schluessel = (lehrkraft, vp["width"], skala)
            if schluessel not in kontexte:
                k = b.new_context(viewport=vp, device_scale_factor=skala, locale="de-DE")
                if lehrkraft and SITZUNG:
                    k.add_cookies([{"name": "tdrs", "value": SITZUNG, "url": BASIS}])
                elif lehrkraft:
                    s = k.new_page()
                    s.goto(BASIS + "/anmelden")
                    st = s.evaluate("""async ([k, p]) => (await fetch('/api/anmelden', {method: 'POST', headers: {'Content-Type':
                        'application/json', 'X-TrackingDRS': '1'}, body: JSON.stringify({kuerzel: k, passwort: p})})).status""", [KUERZEL, PW])
                    assert st == 200, st
                    s.close()
                kontexte[schluessel] = k
            s = kontexte[schluessel].new_page()
            s.goto(url)
            s.wait_for_timeout(1600)
            s.evaluate("window.scrollTo(0, 0)")
            lage = {}
            for nr, wo in punkte_der_seite(seiten[html], name):
                e = element(s, wo)
                box = e.bounding_box()
                if box is None:
                    print("NICHT GEFUNDEN", name, nr, wo)
                    continue
                breit = box["width"] > 300
                x = box["x"] + (28 if breit else box["width"] / 2)
                y = box["y"] + box["height"] / 2
                if not (0 <= y <= vp["height"]):
                    print("AUSSERHALB", name, nr, wo, round(y))
                lage[nr] = (100 * x / vp["width"], 100 * y / vp["height"])
            roh = s.screenshot()
            bild = Image.open(io.BytesIO(roh)).convert("RGB").quantize(colors=128, method=Image.Quantize.MEDIANCUT, dither=Image.Dither.NONE)
            bild.save(REPO / "web" / datei, optimize=True)
            seiten[html] = eintragen(seiten[html], name, lage)
            print(datei, os.path.getsize(REPO / "web" / datei) // 1024, "KB", json.dumps({k: [round(v[0], 1), round(v[1], 1)] for k, v in lage.items()}))
            s.close()
        b.close()
    for d, html in seiten.items():
        (REPO / "web" / d).write_bytes(html.encode("utf-8"))


if __name__ == "__main__":
    main()
