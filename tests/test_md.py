"""Formatierter Text (Markdown-Teilmenge): Zerlegen, Klartext und PDF. Die Regeln muessen zu T.mdBloecke/T.mdTeile in
web/gemeinsam.js passen (dort im Browser geprueft)."""
import unittest

from app import md, pdf


class Zerlegen(unittest.TestCase):
    def test_bloecke(self):
        b = md.bloecke("**Variante B**\n- weniger Fräszeit\n* Lüfter\n\n1. messen\n2) bauen\n- [ ] offen\n- [x] fertig\n\n")
        self.assertEqual([x["art"] for x in b], ["zeile", "punkt", "punkt", "leer", "nummer", "nummer", "haken", "haken"])
        self.assertEqual(b[4]["nr"], 1)
        self.assertEqual(b[5]["text"], "bauen")
        self.assertEqual((b[6]["an"], b[7]["an"], b[7]["text"]), (False, True, "fertig"))
        self.assertEqual(md.bloecke("\n\n"), [])
        self.assertEqual(md.bloecke("a\r\nb")[1]["text"], "b")

    def test_teile(self):
        self.assertEqual(md.teile("ganz **fett** und *schräg*"),
                         [("ganz ", {}), ("fett", {"b": True}), (" und ", {}), ("schräg", {"i": True})])
        self.assertEqual(md.teile("==gelb== ~~weg~~"), [("gelb", {"m": True}), (" ", {}), ("weg", {"s": True})])
        self.assertEqual(md.teile("**fett *und schräg***"), [("fett ", {"b": True}), ("und schräg", {"b": True, "i": True})])
        # keine Auszeichnung: einzelne Sterne, Leerzeichen hinter dem Zeichen, ungeschlossen, Backslash
        for roh in ("2 * 3 * 4", "* nicht", "**offen", "a ** b", "==", "****"):
            with self.subTest(roh=roh):
                self.assertEqual("".join(t for t, _ in md.teile(roh)), roh)
        self.assertEqual(md.teile(r"\*kein\* Stern"), [("*kein* Stern", {})])

    def test_klartext(self):
        self.assertEqual(md.klartext("**Lüfter** prüfen\n- 80 mm\n1. ==bestellen==\n- [x] fertig\n\nEnde"),
                         "Lüfter prüfen · 80 mm · 1. bestellen · fertig · Ende")
        self.assertEqual(md.klartext("einfach"), "einfach")
        self.assertEqual(md.klartext(""), "")


class Pdf(unittest.TestCase):
    def test_md_absatz(self):
        d = pdf.Dokument()
        d.md_absatz("**Variante B** prüfen\n- ==weniger== Fräszeit\n- [x] Maße\n- [ ] ~~Alu~~ PLA", 10, einzug=10, marke="-",
                    anhang=" · bis 10.11.2026")
        inhalt = d.bytes()
        self.assertIn(b"/BaseFont /Helvetica-Oblique", inhalt)
        self.assertIn(b"/F2 10 Tf", inhalt)              # fett
        self.assertIn(b"(Variante B) Tj", inhalt)        # ein Lauf je Auszeichnung, durchsuchbar
        self.assertIn(" Fräszeit".encode("cp1252"), inhalt)
        self.assertIn(b"re f", inhalt)                   # Textmarker
        self.assertIn(b"re B", inhalt)                   # abgehaktes Kaestchen
        self.assertIn(b"bis 10.11.2026", inhalt)
        self.assertNotIn(b"**", inhalt)

    def test_langer_text_bricht_um(self):
        d = pdf.Dokument()
        y = d.y
        d.md_absatz("Wort " * 200, 10)
        self.assertLess(d.y, y - 3 * 13.5)


if __name__ == "__main__":
    unittest.main()
