"""Formatierter Text (kleine Markdown-Teilmenge), gleiche Regeln wie T.mdBloecke/T.mdTeile in web/gemeinsam.js.

Zeilen: "- Punkt", "1. Schritt", "- [ ] offen" / "- [x] erledigt", Leerzeile = Absatz. In der Zeile: **fett**, *kursiv*,
~~durchgestrichen~~, ==markiert==; ein Backslash davor zeigt das Zeichen selbst. Gespeichert wird immer der Text, wie
er eingegeben wurde; hier wird er nur fuer PDF und einzeilige Texte (Warnungen, Titel) zerlegt.
"""
import re

_HAKEN = re.compile(r"^\s*[-*•]\s+\[( |x|X)\]\s?(.*)$")
_PUNKT = re.compile(r"^\s*[-*•]\s+(.*)$")
_NUMMER = re.compile(r"^\s*(\d{1,3})[.)]\s+(.*)$")
_ZEICHEN = (("**", "b"), ("~~", "s"), ("==", "m"), ("*", "i"))


def bloecke(text):
    """Liste von dicts: art (zeile/punkt/nummer/haken/leer), text, nr (nummer), an (haken)."""
    aus = []
    for zeile in str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        m = _HAKEN.match(zeile)
        if m:
            aus.append({"art": "haken", "an": m.group(1) != " ", "text": m.group(2)})
            continue
        m = _PUNKT.match(zeile)
        if m:
            aus.append({"art": "punkt", "text": m.group(1)})
            continue
        m = _NUMMER.match(zeile)
        if m:
            aus.append({"art": "nummer", "nr": int(m.group(1)), "text": m.group(2)})
            continue
        aus.append({"art": "leer", "text": ""} if not zeile.strip() else {"art": "zeile", "text": zeile})
    while aus and aus[-1]["art"] == "leer":
        aus.pop()
    while aus and aus[0]["art"] == "leer":
        aus.pop(0)
    return aus


def haken_setzen(text, nr, an):
    """Den nr-ten Punkt einer Abhakliste (ab 0, wie die Kaestchen in der Anzeige) an- oder abhaken.
    Rueckgabe: (neuer Text, Text des Punkts) oder None, wenn es den Punkt nicht gibt."""
    zeilen = str(text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    i = -1
    for k, zeile in enumerate(zeilen):
        m = _HAKEN.match(zeile)
        if not m:
            continue
        i += 1
        if i == nr:
            zeilen[k] = zeile[:m.start(1)] + ("x" if an else " ") + zeile[m.end(1):]
            return "\n".join(zeilen), m.group(2)
    return None


def teile(text, f=None):
    """Text einer Zeile in Stuecke mit Auszeichnung: [(text, {b, i, s, m})]."""
    f = f or {}
    aus, puffer, i = [], "", 0

    def leeren():
        nonlocal puffer
        if puffer:
            aus.append((puffer, f))
        puffer = ""

    while i < len(text):
        if text[i] == "\\" and i + 1 < len(text) and text[i + 1] in "*~=\\-":
            puffer += text[i + 1]
            i += 2
            continue
        treffer = False
        for z, k in _ZEICHEN:
            if not text.startswith(z, i) or f.get(k):
                continue
            innen = i + len(z)
            if innen >= len(text) or text[innen] == " ":
                continue
            j = text.find(z, innen + 1)
            if z == "**":   # "***" am Ende: das letzte Sternchenpaar schliesst fett (das erste gehoert zu kursiv)
                while j > 0 and j + 2 < len(text) and text[j + 2] == "*":
                    j += 1
            if z == "*":
                while j > 0 and ((j + 1 < len(text) and text[j + 1] == "*") or text[j - 1] == "*"):
                    j = text.find(z, j + 2)
            if j < 0 or text[j - 1] == " ":
                continue
            leeren()
            aus.extend(teile(text[innen:j], dict(f, **{k: True})))
            i = j + len(z)
            treffer = True
            break
        if not treffer:
            puffer += text[i]
            i += 1
    leeren()
    return aus


def zeile_klar(text):
    return "".join(t for t, _ in teile(text))


def klartext(text):
    """Einzeilig ohne Zeichen: Zeilen mit " · " verbunden (Warnungen, Titel aus Post-its)."""
    return " · ".join(("%d. " % b["nr"] if b["art"] == "nummer" else "") + zeile_klar(b["text"])
                      for b in bloecke(text) if b["art"] != "leer")
