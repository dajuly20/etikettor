# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests für die eigene Symbol-Bibliothek (etikettor/symbols.py) und die Symbol-Auswahl (etikettor/symbolpanel.py).

Start:  QT_QPA_PLATFORM=offscreen python3 -m unittest tests.test_symbols   (oder pytest)
Bilder (Kontaktbogen catalog.png, Screenshots von Reiter und Dialog) landen in $ETIKETTOR_SYMBOL_SHOTS bzw. im
temporären Ordner etikettor-tests/symbols.
"""
import os
import sys
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from PIL import Image, ImageDraw, ImageFont  # noqa: E402
from PyQt5.QtCore import QSettings  # noqa: E402

QSettings.setPath(QSettings.NativeFormat, QSettings.UserScope,      # Favoriten/zuletzt benutzt nicht in ~/.config
                  tempfile.mkdtemp(prefix="etikettor-sym-settings-"))

import ptouch_fixture  # noqa: E402
from etikettor import i18n, lbx, render as R, symbols as S  # noqa: E402
from etikettor.i18n import _ as tr, set_language  # noqa: E402

set_language("de")          # die Tests unten prüfen die deutsche Oberfläche; Englisch: EnglishTest
from etikettor.model import ClipartObject, Label, TextObject  # noqa: E402

SHOTS = Path(os.environ.get("ETIKETTOR_SYMBOL_SHOTS") or os.path.join(tempfile.gettempdir(), "etikettor-tests", "symbols"))
PT_DIR = Path(tempfile.mkdtemp(prefix="etikettor-sym-"))
TOFU = "\U0010FFFD"


def _label_with(ch, tape):
    lab = Label(tape_mm=tape)
    o = S.make_symbol(lab, ch)
    lab.objects.append(o)
    return lab, o


def _problem(ch, tape):
    """None wenn das Symbol sauber gedruckt wird, sonst Grund."""
    lab, o = _label_with(ch, tape)
    img = R.render(lab)
    ink = img.convert("L").histogram()[0]
    if ink < 30:
        return f"zu wenig Tinte ({ink} px)"
    # Ersatzkasten (.notdef der Textschrift) gleich breit zeichnen und vergleichen
    t = Label(tape_mm=tape)
    to = S.make_symbol(t, TOFU)
    to.box.width = o.box.width
    t.objects.append(to)
    if R.render(t).tobytes() == img.tobytes():
        return "Ersatzkasten (Glyphe fehlt)"
    laid, _ = R._layout_text(o, R.DPI, 1, 1)
    for kind, s, *_ in laid.lines[0][0]:
        if kind == "text" and not all(R._font_has(R.text_font(o.font, 40).path, c) for c in s):
            return "Textschrift ohne Glyphe"
    # Symbol muss den Druckbereich in der Höhe ordentlich nutzen
    inv = img.convert("L").point(lambda v: 255 - v)
    bbox = inv.getbbox()
    usable = R._px(Label(tape_mm=tape).tape_width - 2 * Label(tape_mm=tape).margin_across, R.DPI)
    if bbox and max(bbox[3] - bbox[1], bbox[2] - bbox[0]) < usable * 0.2:
        return f"winzig ({bbox[3] - bbox[1]} px hoch)"
    if bbox and (bbox[1] < R._px(lab.margin_across, R.DPI) - 1
                 or bbox[3] > R._px(lab.tape_width - lab.margin_across, R.DPI) + 1):
        return "ragt aus dem Druckbereich"
    return None


class CatalogTest(unittest.TestCase):
    def test_categories_shape(self):
        self.assertGreaterEqual(len(S.CATEGORIES), 10)
        for name, items in S.CATEGORIES:
            self.assertTrue(name)
            self.assertGreaterEqual(len(items), 15, name)
            self.assertLessEqual(len(items), 40, name)
            for ch, nm in items:
                self.assertTrue(S.is_single_grapheme(ch), (name, ch))
                self.assertTrue(nm, ch)
            chars = [c for c, _ in items]
            self.assertEqual(len(chars), len(set(chars)), f"doppelt in {name}")

    def test_every_symbol_prints_12_and_24(self):
        bad = []
        for ch, name, cat in S.all_symbols():
            for tape in (12, 24):
                p = _problem(ch, tape)
                if p:
                    bad.append(f"{tape} mm {ch} {name} ({cat}): {p}")
        self.assertEqual(bad, [])

    def test_tofu_is_detected(self):
        self.assertIsNotNone(_problem("★", 12))     # Liberation Sans/Noto Emoji haben ★ nicht

    def test_contact_sheet(self):
        SHOTS.mkdir(parents=True, exist_ok=True)
        cell, cols = 118, 12
        font = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", 11)
        bold = ImageFont.truetype("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf", 16)
        blocks = []
        for cat, items in S.CATEGORIES:
            rows = -(-len(items) // cols)
            blk = Image.new("L", (cols * cell, 28 + rows * cell), 255)
            d = ImageDraw.Draw(blk)
            d.text((6, 4), f"{cat} ({len(items)})", font=bold, fill=0)
            for i, (ch, name) in enumerate(items):
                x, y = (i % cols) * cell, 28 + (i // cols) * cell
                img = R.render(_label_with(ch, 12)[0]).convert("L")
                d.rectangle([x + 3, y + 3, x + 3 + img.width + 1, y + 3 + img.height + 1], outline=200)
                blk.paste(img, (x + 4, y + 4))
                d.text((x + 4, y + 82), name[:18], font=font, fill=0)
                d.text((x + 4, y + 96), f"U+{ord(ch[0]):04X} {S.font_name_for(ch)[9:]}", font=font, fill=110)
            blocks.append(blk)
        sheet = Image.new("L", (cols * cell, sum(b.height for b in blocks)), 255)
        y = 0
        for b in blocks:
            sheet.paste(b, (0, y))
            y += b.height
        sheet.save(SHOTS / "catalog.png")


class SymbolObjectTest(unittest.TestCase):
    def test_make_symbol(self):
        for tape in (12, 24):
            lab = Label(tape_mm=tape)
            o = S.make_symbol(lab, "💻")
            self.assertIsInstance(o, TextObject)
            self.assertEqual(o.box.name, "Symbol1")
            self.assertEqual(o.control, "AUTOLEN")
            self.assertEqual(o.font.name, "Segoe UI Emoji")
            ph = lab.tape_width - 2 * lab.margin_across
            self.assertAlmostEqual(o.box.height, ph, places=2)
            self.assertAlmostEqual(o.box.y, lab.margin_across, places=2)
            self.assertGreater(o.font.size, ph * 0.6)
            lab.objects.append(o)
            o2 = S.make_symbol(lab, "←")
            self.assertEqual(o2.box.name, "Symbol2")
            self.assertEqual(o2.font.name, "Segoe UI Symbol")
            self.assertGreater(o2.box.x, o.box.x + o.box.width - 0.01)
            # gerendert nicht breiter als die Box (AUTOLEN würde sonst verlängern)
            plan, _ = R._plan(lab, R.DPI)
            self.assertLessEqual(plan[0][1], o.box.width + 0.01)

    def test_is_symbol(self):
        lab = Label()
        o = S.make_symbol(lab, "⚠")
        self.assertTrue(S.is_symbol(o))
        self.assertTrue(S.is_single_grapheme("👨‍💻"))
        self.assertTrue(S.is_single_grapheme("❤️"))
        self.assertFalse(S.is_single_grapheme("ab"))
        self.assertFalse(S.is_single_grapheme("☕ "))
        o.text = "☕ Tee"
        self.assertFalse(S.is_symbol(o))
        t = TextObject(box=o.box.__class__(0, 0, 10, 10, name="Text1"), text="☕")
        self.assertFalse(S.is_symbol(t))
        self.assertFalse(S.is_symbol(ClipartObject(box=o.box, original_name="FONT,X,1,1")))

    def test_set_symbol_char(self):
        lab = Label()
        o = S.make_symbol(lab, "←")
        S.set_symbol_char(o, "🍷")
        self.assertEqual(o.text, "🍷")
        self.assertEqual(o.font.name, "Segoe UI Emoji")
        self.assertEqual(o.runs[0].length, len("🍷"))
        self.assertTrue(S.is_symbol(o))

    def test_search(self):
        self.assertEqual(S.search("weinglas")[0][0], "🍷")
        self.assertIn("💻", [c for c, _ in S.search("laptop")])
        self.assertIn("💻", [c for c, _ in S.search("U+1F4BB")])
        self.assertEqual(S.search("💻")[0][0], "💻")
        self.assertIn("⚠", [c for c, _ in S.search("Warnung")])
        self.assertIn("🔧", [c for c, _ in S.search("schluessel")])     # Umlaut-Umschrift
        self.assertEqual(S.search("gibtsnicht-xyz"), [])
        self.assertEqual(len(S.search("")), len(S.all_symbols()))

    def test_lbx_roundtrip(self):
        lab = Label(tape_mm=12)
        lab.objects.append(S.make_symbol(lab, "🔌"))
        p = SHOTS / "symbol_roundtrip.lbx"
        SHOTS.mkdir(parents=True, exist_ok=True)
        lbx.save(lab, p)
        back = lbx.load(p)
        o = back.objects[0]
        self.assertTrue(S.is_symbol(o))
        self.assertEqual(o.text, "🔌")


class ClipartTest(unittest.TestCase):
    def test_mapping(self):
        self.assertEqual(S.clipart_to_symbol("FONT,PTC Dingbats3,58450,3", "Büro"), "💻")
        self.assertEqual(S.clipart_to_symbol("FONT,PTC Dingbats3,57950,15", "Elektrogeräte"), "📺")
        self.assertEqual(S.clipart_to_symbol("FONT,PTC Dingbats3,57663,64", "Zeichen"), "🍷")
        self.assertEqual(S.clipart_to_symbol("FONT,PTC Dingbats3,57856,1", "Symbole Elektrotechnik"), "⚡")
        self.assertEqual(S.clipart_to_symbol("FONT,PTC Dingbats3,1,1", "Pfeile"), "➡")
        self.assertIsNone(S.clipart_to_symbol("FONT,PTC Dingbats3,1,1", "Unbekannt"))
        self.assertIsNone(S.clipart_to_symbol("", ""))

    def _replace(self, path):
        lab = lbx.load(path)
        name = Path(path).name
        before = [(o.box.x, o.box.y, o.box.width, o.box.height, o.box.name)
                  for o in lab.objects if isinstance(o, ClipartObject)]
        self.assertTrue(before)
        n = S.replace_cliparts(lab)
        self.assertEqual(n, len(before))
        self.assertFalse(any(isinstance(o, ClipartObject) for o in lab.objects))
        syms = [o for o in lab.objects if S.is_symbol(o)]
        self.assertEqual([(o.box.x, o.box.y, o.box.width, o.box.height, o.box.name) for o in syms], before)
        img = R.render(lab)
        SHOTS.mkdir(parents=True, exist_ok=True)
        img.save(SHOTS / f"replaced_{Path(name).stem}.png")
        for o in syms:                         # Symbol druckt innerhalb seiner Box mit Tinte
            x0, y0 = R._px(o.box.x, R.DPI), R._px(o.box.y, R.DPI)
            x1, y1 = R._px(o.box.x + o.box.width, R.DPI), R._px(o.box.y + o.box.height, R.DPI)
            self.assertGreater(img.convert("L").crop((x0, y0, x1, y1)).histogram()[0], 30)
        return syms

    def test_replace_ptouch_file(self):
        """Datei im P-touch-Editor-Aufbau: Symbol3 (Elektrotechnik) und Symbol5 („Büro“)."""
        p = ptouch_fixture.write_clipart_image(PT_DIR / "clipart.lbx")
        syms = self._replace(p)
        self.assertEqual([o.text for o in syms if o.box.name.startswith("Symbol")], ["⚡", "💻"])

    def test_replace_tv_and_wine(self):
        """Bekannte Codepoints in einer mit lbx.save geschriebenen Datei."""
        from etikettor.model import Box
        lab = Label(tape_mm=12)
        lab.objects += [ClipartObject(Box(5.6, 2.8, 28, 28, name="Symbol1"), "FONT,PTC Dingbats3,57950,15",
                                      "Elektrogeräte"),
                        ClipartObject(Box(40, 2.8, 28, 28, name="Symbol2"), "FONT,PTC Dingbats3,57663,64", "Zeichen")]
        p = PT_DIR / "tv_wine.lbx"
        lbx.save(lab, p)
        self.assertEqual([o.text for o in self._replace(p)], ["📺", "🍷"])


class PanelTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from PyQt5.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication(sys.argv)
        SHOTS.mkdir(parents=True, exist_ok=True)

    def _flush(self):
        for _ in range(5):
            self.app.processEvents()

    def test_symbol_tab(self):
        from etikettor.symbolpanel import SymbolTab
        lab = Label(tape_mm=12)
        o = S.make_symbol(lab, "←")
        lab.objects.append(o)
        tab = SymbolTab()
        tab.resize(320, 760)
        hits = []
        tab.changed.connect(lambda: hits.append(1))
        tab.show()
        tab.set_target(o, lab)
        self._flush()
        self.assertTrue(tab.isEnabled())
        self.assertTrue(tab.browser.grid.buttons["←"][0].isChecked())
        tab.grab().save(str(SHOTS / "symbol_tab.png"))
        tab.browser.grid.buttons["⬅"][0].click()
        self.assertEqual(o.text, "⬅")
        self.assertEqual(hits, [1])
        # Kategorie wechseln scrollt zur Überschrift
        tab.browser.combo.setCurrentIndex(2)
        self._flush()
        self.assertGreater(tab.browser.scroll.verticalScrollBar().value(), 0)
        tab.grab().save(str(SHOTS / "symbol_tab_warnzeichen.png"))
        tab.set_target(None)
        self.assertFalse(tab.isEnabled())
        tab.close()

    def test_symbol_picker(self):
        from etikettor.symbolpanel import SymbolPicker
        dlg = SymbolPicker()
        dlg.show()
        self._flush()
        dlg.grab().save(str(SHOTS / "symbol_picker.png"))
        dlg.browser.search_edit.setText("glas")
        self._flush()
        dlg.grab().save(str(SHOTS / "symbol_picker_suche.png"))
        chars = list(dlg.browser.grid.buttons)
        self.assertIn("🍷", chars)
        dlg.browser.grid.buttons["🍷"][0].click()
        self.assertEqual(dlg.chosen, "🍷")
        self.assertEqual(dlg.result(), dlg.Accepted)


class FavoritesRecentTest(unittest.TestCase):
    """Favoriten und zuletzt benutzte Symbole: Speichern in QSettings, Kontextmenü, Reihen oben im Raster."""

    @classmethod
    def setUpClass(cls):
        from PyQt5.QtWidgets import QApplication
        cls.app = QApplication.instance() or QApplication(sys.argv)

    def setUp(self):
        set_language("de")
        st = QSettings("etikettor", "etikettor")
        st.remove(S.SETTINGS_FAVORITES)
        st.remove(S.SETTINGS_RECENT)
        st.sync()

    def _flush(self):
        for _ in range(5):
            self.app.processEvents()

    def test_default_favorites_all_in_catalog(self):
        favs = S.favorites()
        self.assertEqual(len(favs), len(S.DEFAULT_FAVORITES))
        self.assertEqual(favs[:3], ["🔌", "🖥", "🌐"])          # 🖥️ (mit VS16) -> Katalogschreibweise
        self.assertIn("🐧", favs)

    def test_add_remove_persist_and_unknown_ignored(self):
        S.remove_favorite("🔌")
        S.add_favorite("🍷")
        favs = S.favorites()
        self.assertNotIn("🔌", favs)
        self.assertEqual(favs[-1], "🍷")
        S.add_favorite("🍷")                                   # keine Doppelten
        self.assertEqual(S.favorites().count("🍷"), 1)
        # unbekannte/kaputte Einträge in den Einstellungen werden beim Laden ignoriert
        st = QSettings("etikettor", "etikettor")
        st.setValue(S.SETTINGS_FAVORITES, '["💻", "X-unknown", "' + TOFU + '", "💻", 5, "⚡"]')
        st.setValue(S.SETTINGS_RECENT, "kein json")
        st.sync()
        self.assertEqual(S.favorites(), ["💻", "⚡"])
        self.assertEqual(S.recent(), [])
        S.set_favorites([])
        self.assertEqual(S.favorites(), [])                     # leer bleibt leer (keine Standardwerte)

    def test_recent_order_dedupe_limit(self):
        for ch in ["←", "→", "←", "unbekannt"]:
            S.note_used(ch)
        self.assertEqual(S.recent(), ["←", "→"])
        chars = [c for c, _n, _k in S.all_symbols()][:30]
        for ch in chars:
            S.note_used(ch)
        rec = S.recent()
        self.assertEqual(len(rec), S.RECENT_MAX)
        self.assertEqual(rec[0], chars[-1])
        self.assertEqual(rec, list(reversed(chars))[:S.RECENT_MAX])

    def test_picker_rows_context_menu_and_recent(self):
        from etikettor.symbolpanel import SymbolPicker
        dlg = SymbolPicker()
        dlg.show()
        self._flush()
        grid = dlg.browser.grid
        titles = [t for t, *_r in grid.sections]
        self.assertEqual(titles[0], "Favoriten")
        self.assertNotIn("Zuletzt benutzt", titles)              # noch nichts benutzt
        self.assertEqual(titles[1], tr(S.CATEGORIES[0][0]))
        self.assertEqual([b.property("symbol") for b in grid.sections[0][3]], S.favorites())
        # Kontextmenü auf einem Nicht-Favoriten
        menu = grid.context_menu_for("🍷")
        self.assertEqual([a.text() for a in menu.actions()], ["Zu Favoriten hinzufügen"])
        menu.actions()[0].trigger()
        self._flush()
        self.assertIn("🍷", S.favorites())
        self.assertIn("🍷", [b.property("symbol") for b in grid.sections[0][3]])
        menu = grid.context_menu_for("🍷")
        self.assertEqual([a.text() for a in menu.actions()], ["Aus Favoriten entfernen"])
        menu.actions()[0].trigger()
        self._flush()
        self.assertNotIn("🍷", [b.property("symbol") for b in grid.sections[0][3]])
        dlg.grab().save(str(SHOTS / "symbol_picker_favoriten.png"))
        # Einfügen merkt das Symbol als zuletzt benutzt
        grid.buttons["🍷"][0].click()
        self.assertEqual(dlg.chosen, "🍷")
        self.assertEqual(S.recent(), ["🍷"])
        dlg2 = SymbolPicker()
        titles = [t for t, *_r in dlg2.browser.grid.sections]
        self.assertEqual(titles[:2], ["Favoriten", "Zuletzt benutzt"])
        self.assertEqual([b.property("symbol") for b in dlg2.browser.grid.sections[1][3]], ["🍷"])

    def test_symbol_tab_records_recent(self):
        from etikettor.symbolpanel import SymbolTab
        lab = Label(tape_mm=12)
        o = S.make_symbol(lab, "←")
        lab.objects.append(o)
        tab = SymbolTab()
        tab.resize(320, 760)
        tab.show()
        tab.set_target(o, lab)
        self._flush()
        cat_btn = tab.browser.grid.buttons["🔥"][-1]
        cat_btn.click()
        self._flush()
        self.assertEqual(o.text, "🔥")
        self.assertEqual(S.recent(), ["🔥"])
        titles = [t for t, *_r in tab.browser.grid.sections]
        self.assertIn("Zuletzt benutzt", titles)
        tab.grab().save(str(SHOTS / "symbol_tab_zuletzt.png"))
        tab.close()


class EnglishTest(unittest.TestCase):
    """Quelltexte sind englisch, Deutsch kommt aus locale/de/symbols.po; Suche findet beide Sprachen."""

    def tearDown(self):
        set_language("de")

    def test_every_name_has_german_translation(self):
        set_language("de")
        names = {cat for cat, _items in S.CATEGORIES} | {n for _c, n, _k in S.all_symbols()}
        self.assertEqual(sorted(n for n in names if n not in i18n._catalog), [])
        self.assertEqual(tr(S.CATEGORIES[0][0]), "Pfeile")
        self.assertEqual(tr("Wine glass"), "Weinglas")

    def test_english_categories_and_search(self):
        set_language("en")
        cats = [tr(c) for c, _items in S.CATEGORIES]
        self.assertEqual(cats[0], "Arrows")
        self.assertIn("Warning signs", cats)
        self.assertIn("Office", cats)
        glass = [c for c, _n in S.search("glass")]
        for ch in ("🍷", "🍸", "🥃"):
            self.assertIn(ch, glass)
        self.assertIn("💻", [c for c, _n in S.search("laptop")])
        self.assertIn("⚠", [c for c, _n in S.search("warning")])
        # deutscher Suchbegriff im englischen Modus: kein Treffer über den Namen
        self.assertNotIn("🍷", [c for c, _n in S.search("weinglas")])

    def test_german_mode_finds_both_languages(self):
        set_language("de")
        self.assertIn("🍷", [c for c, _n in S.search("glas")])
        self.assertIn("🍷", [c for c, _n in S.search("glass")])           # englischer Quellname
        self.assertIn("🔧", [c for c, _n in S.search("schlüssel")])       # Umlaut direkt
        self.assertIn("🔧", [c for c, _n in S.search("wrench")])

    def test_clipart_fallback_unaffected_by_language(self):
        set_language("en")              # Brother-Kategorien in .lbx bleiben deutsche Daten
        self.assertEqual(S.clipart_to_symbol("FONT,PTC Dingbats3,1,1", "Symbole Elektrotechnik"), "⚡")
        self.assertEqual(S.clipart_to_symbol("FONT,PTC Dingbats3,1,1", "Büro"), "💼")

    def test_picker_english(self):
        from PyQt5.QtWidgets import QApplication
        app = QApplication.instance() or QApplication(sys.argv)
        set_language("en")
        from etikettor.symbolpanel import SymbolPicker
        dlg = SymbolPicker()
        dlg.show()
        app.processEvents()
        self.assertEqual(dlg.windowTitle(), "Insert symbol")
        self.assertEqual(dlg.browser.combo.itemText(0), "Arrows")
        titles = [t for t, *_r in dlg.browser.grid.sections]
        self.assertEqual(titles[0], "Favorites")
        self.assertIn("Arrows", titles)
        self.assertEqual(dlg.browser.grid.buttons["🍷"][0].property("symbol_name"), "Wine glass")
        dlg.browser.search_edit.setText("glass")
        app.processEvents()
        self.assertIn("🍷", list(dlg.browser.grid.buttons))
        self.assertTrue(dlg.browser.grid.sections[0][0].startswith("Search results ("))
        dlg.close()


if __name__ == "__main__":
    unittest.main()
