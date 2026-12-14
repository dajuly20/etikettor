# SPDX-License-Identifier: GPL-3.0-or-later
"""Eigene Symbol-Bibliothek (eigener Code): Unicode-Zeichen, gezeichnet mit freien Schriften.

Brothers Symbolschrift (PTC Dingbats) wird weder benutzt noch nachgebaut. Jedes Symbol hier ist ein Unicode-Zeichen,
das render.py einfarbig zeichnen kann: aus Liberation Sans (Pfeile, Formen, ♥ …), aus Noto Emoji (einfarbig) oder als
Silhouette aus Noto Color Emoji. tests/test_symbols.py prüft, dass jedes Zeichen mit Tinte und ohne Ersatzkasten
gedruckt wird.

Ein Symbol im Label ist ein ganz normales TextObject mit genau einem Zeichen, Objektname „Symbol<n>“, Steuerung AUTOLEN
und Druckbereichshöhe. Schriftname „Segoe UI Emoji“ (Emoji-Zeichen) bzw. „Segoe UI Symbol“ (Pfeile/Formen), damit
P-touch Editor unter Windows das Zeichen ebenfalls zeigt.

    CATEGORIES                      [(Kategorie, [(Zeichen, deutscher Name), …]), …]
    make_symbol(label, char)        -> TextObject (nicht eingefügt; wie inserts.py)
    is_symbol(obj)                  -> bool
    set_symbol_char(obj, char)      Zeichen eines Symbol-Objekts austauschen (Schrift passend)
    search(query)                   -> [(Zeichen, Name), …]
    clipart_to_symbol(original_name, category) -> Optional[str]
    replace_cliparts(label)         -> Anzahl ersetzter ClipartObjects
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from typing import Optional

from .model import Box, ClipartObject, Font, Label, Run, TextObject
from .inserts import free_x, next_name, printable_height

FONT_EMOJI_NAME = "Segoe UI Emoji"      # wie Emoji-Texte in P-touch-Editor-Dateien
FONT_SYMBOL_NAME = "Segoe UI Symbol"    # Windows-Schrift mit Pfeilen/Formen; render.py nimmt Liberation Sans

# --------------------------------------------------------------------------- Katalog

CATEGORIES: list[tuple[str, list[tuple[str, str]]]] = [
    ("Pfeile", [
        ("←", "Pfeil links"), ("→", "Pfeil rechts"), ("↑", "Pfeil hoch"), ("↓", "Pfeil runter"),
        ("↔", "Pfeil links-rechts"), ("↕", "Pfeil hoch-runter"), ("⇔", "Doppelpfeil links-rechts"),
        ("⬅", "Pfeil links fett"), ("➡", "Pfeil rechts fett"), ("⬆", "Pfeil hoch fett"), ("⬇", "Pfeil runter fett"),
        ("↖", "Pfeil oben links"), ("↗", "Pfeil oben rechts"), ("↘", "Pfeil unten rechts"), ("↙", "Pfeil unten links"),
        ("↩", "Pfeil zurück"), ("↪", "Pfeil weiter"), ("⤴", "Pfeil Bogen hoch"), ("⤵", "Pfeil Bogen runter"),
        ("▶", "Dreieck rechts"), ("◀", "Dreieck links"), ("▲", "Dreieck hoch"), ("▼", "Dreieck runter"),
        ("⏩", "Doppelpfeil rechts (vorspulen)"), ("⏪", "Doppelpfeil links (zurückspulen)"),
        ("⏫", "Doppelpfeil hoch"), ("⏬", "Doppelpfeil runter"),
        ("🔀", "Kreuzen / Zufall"), ("🔁", "Wiederholen / Kreislauf"), ("🔃", "Drehen im Uhrzeigersinn"),
        ("🔄", "Drehen gegen Uhrzeigersinn / Aktualisieren"),
        ("👉", "Hand zeigt rechts"), ("👈", "Hand zeigt links"), ("👆", "Hand zeigt hoch"), ("👇", "Hand zeigt runter"),
    ]),
    ("Formen", [
        ("⭐", "Stern"), ("🌟", "Stern leuchtend"), ("♥", "Herz"), ("❤", "Herz groß"), ("♦", "Karo"), ("♠", "Pik"),
        ("♣", "Kreuz (Spielkarte)"), ("⭕", "Ring dick"),
        ("🔘", "Knopf rund"), ("⬛", "Quadrat groß gefüllt"),
        ("⬜", "Quadrat groß"), ("◼", "Quadrat mittel gefüllt"), ("◻", "Quadrat mittel"), ("🔲", "Rahmen schwarz"), ("🔳", "Rahmen weiß"),
        ("🔺", "Dreieck hoch schraffiert"), ("🔻", "Dreieck runter schraffiert"), ("🔶", "Raute groß"),
        ("🔷", "Raute groß gemustert"), ("🔴", "Kreis schraffiert"), ("💠", "Blüte in Raute"),
        ("➕", "Plus"), ("➖", "Minus"), ("✖", "Mal / Kreuz"), ("➗", "Geteilt"),
        ("✔", "Haken"), ("✅", "Haken fett"), ("❌", "Kreuz fett"), ("❎", "Kreuz im Kasten"),
        ("✳", "Stern achtzackig"), ("✴", "Stern spitz"), ("❇", "Funke"), ("✨", "Glitzer"),
    ]),
    ("Warnzeichen", [
        ("⚠", "Warnung / Achtung"), ("⚡", "Hochspannung / Blitz"), ("🔥", "Feuer / heiß"), ("☢", "Radioaktiv"),
        ("☣", "Biogefährdung"), ("☠", "Giftig / Totenkopf"), ("💀", "Totenkopf"), ("⛔", "Durchfahrt verboten"),
        ("🚫", "Verboten"), ("🚭", "Rauchen verboten"), ("🚯", "Abfall wegwerfen verboten"),
        ("🚱", "Kein Trinkwasser"), ("🚳", "Fahrräder verboten"), ("🚷", "Fußgänger verboten"),
        ("📵", "Handy verboten"), ("🔞", "Ab 18"), ("🔇", "Ton aus / Ruhe"), ("❗", "Ausrufezeichen"),
        ("❕", "Ausrufezeichen hohl"), ("❓", "Fragezeichen"),
        ("❔", "Fragezeichen hohl"), ("⁉", "Ausrufe-Fragezeichen"), ("ℹ", "Information"), ("🆘", "SOS / Notruf"),
        ("🚨", "Rundumleuchte / Alarm"), ("🚧", "Baustelle / Absperrung"), ("🚸", "Kinder"), ("♿", "Rollstuhl"),
        ("🅿", "Parken"), ("🚻", "WC Damen und Herren"), ("🚹", "Herren"), ("🚺", "Damen"), ("🚼", "Baby / Wickelraum"),
        ("🚾", "WC"), ("🚰", "Trinkwasser"), ("🚮", "Abfall hier"), ("♻", "Recycling"), ("🔒", "Verschlossen"),
    ]),
    ("Technik & Computer", [
        ("💻", "Laptop / Notebook"), ("🖥", "Computer / Bildschirm"), ("⌨", "Tastatur"), ("🖱", "Maus"),
        ("🖨", "Drucker"), ("🕹", "Joystick"), ("🖲", "Trackball"), ("💾", "Diskette / Speichern"),
        ("💽", "Festplatte / Minidisc"), ("💿", "CD"), ("📀", "DVD"), ("📱", "Handy / Smartphone"),
        ("📲", "Handy Anruf"), ("☎", "Telefon"), ("📞", "Telefonhörer"), ("📟", "Pager"), ("📠", "Fax"),
        ("📺", "Fernseher / TV"), ("📻", "Radio"), ("📷", "Kamera"), ("📹", "Videokamera"), ("🎥", "Filmkamera"),
        ("📼", "Videokassette"), ("🎮", "Spielkonsole / Controller"), ("🎧", "Kopfhörer"), ("🎤", "Mikrofon"),
        ("🔊", "Lautsprecher laut"), ("🔈", "Lautsprecher"), ("⌚", "Armbanduhr"), ("⏰", "Wecker"),
        ("🔦", "Taschenlampe"),
    ]),
    ("Netzwerk & Strom", [
        ("🔌", "Stecker / Strom"), ("⚡", "Strom / Blitz"), ("🔋", "Batterie / Akku / USV"), ("💡", "Glühbirne / Licht"),
        ("📶", "Signal / WLAN / Empfang"), ("📡", "Satellitenschüssel / Antenne"), ("🌐", "Internet / Globus"),
        ("🔗", "Verbindung / Link"), ("☁", "Cloud / Wolke"), ("🏠", "Zuhause / Heimnetz"), ("🏢", "Büro / Firma"),
        ("🔒", "Verschlossen / sicher"), ("🔓", "Offen / unsicher"), ("🔐", "Schloss mit Schlüssel"),
        ("🔑", "Schlüssel / Passwort"), ("📧", "E-Mail"), ("✉", "Brief / Nachricht"), ("📨", "Eingehende Nachricht"),
        ("📤", "Ausgang / Upload"), ("📥", "Eingang / Download"), ("🔄", "Synchronisieren"), ("🆔", "ID"),
        ("🆗", "OK"), ("🆕", "Neu"), ("🆙", "Up"), ("🔛", "On / an"), ("📳", "Vibration"), ("📴", "Handy aus"),
        ("🔆", "Hell"), ("🔅", "Dunkel"),
    ]),
    ("Haushalt & Küche", [
        ("🍴", "Besteck"), ("🍽", "Teller mit Besteck"), ("🥄", "Löffel"), ("🔪", "Messer"), ("🍳", "Pfanne / Kochen"),
        ("🍞", "Brot"), ("🍚", "Reis"), ("🍝", "Nudeln"), ("🍕", "Pizza"), ("🧀", "Käse"), ("🍰", "Kuchen"),
        ("🍪", "Keks"), ("🍫", "Schokolade"), ("🍯", "Honig"), ("🧂", "Salz"), ("🍎", "Apfel"), ("🍋", "Zitrone"),
        ("🍅", "Tomate"), ("🥕", "Karotte"), ("❄", "Tiefkühl / Schneeflocke"), ("♨", "Heiß / Dampf"),
        ("🌡", "Thermometer"), ("🛁", "Badewanne"), ("🚿", "Dusche"), ("🚽", "Toilette"), ("🚪", "Tür"),
        ("🛏", "Bett"), ("🛋", "Sofa"), ("🧺", "Wäschekorb"), ("🗑", "Mülleimer"), ("🧴", "Flasche / Lotion"),
        ("🧸", "Teddy / Spielzeug"), ("🪴", "Topfpflanze"), ("✂", "Schere"), ("🎁", "Geschenk"),
    ]),
    ("Getränke", [
        ("☕", "Kaffee / Tee heiß"), ("🍵", "Teetasse"), ("🫖", "Teekanne"), ("🍶", "Sake / Karaffe"),
        ("🍷", "Weinglas"), ("🥂", "Sektgläser / Anstoßen"), ("🍸", "Cocktailglas"), ("🍹", "Cocktail"),
        ("🍺", "Bier"), ("🍻", "Bier anstoßen"), ("🥃", "Whiskyglas / Tumbler"), ("🥛", "Glas Milch / Shotglas"),
        ("🥤", "Becher mit Strohhalm"), ("🧋", "Bubble Tea"), ("🧉", "Mate"), ("🍾", "Sektflasche"),
        ("🍼", "Babyflasche"), ("🚰", "Wasserhahn / Trinkwasser"),
    ]),
    ("Werkzeug", [
        ("🔧", "Schraubenschlüssel"), ("🔨", "Hammer"), ("🛠", "Hammer und Schlüssel"), ("⚒", "Hammer und Pickel"),
        ("🪛", "Schraubendreher"), ("🪚", "Säge"), ("🔩", "Schraube und Mutter"), ("⚙", "Zahnrad / Einstellungen"),
        ("🧰", "Werkzeugkasten"), ("🧲", "Magnet"), ("🪜", "Leiter"), ("⛏", "Spitzhacke"), ("📏", "Lineal"),
        ("📐", "Geodreieck"), ("🔍", "Lupe"), ("🔬", "Mikroskop"), ("🔭", "Teleskop"), ("🧪", "Reagenzglas"),
        ("🔦", "Taschenlampe"), ("⚓", "Anker"), ("🔗", "Kette"), ("✂", "Schere"), ("🔪", "Messer / Cutter"),
    ]),
    ("Büro", [
        ("✏", "Bleistift"), ("✒", "Füller"), ("🖊", "Kugelschreiber"), ("📝", "Notiz"), ("📎", "Büroklammer"),
        ("📌", "Reißzwecke"), ("📍", "Stecknadel / Ort"), ("📁", "Ordner"), ("📂", "Ordner offen"), ("🗃", "Karteibox"),
        ("🗄", "Aktenschrank"), ("📄", "Dokument"), ("📃", "Seite / Rolle"), ("📋", "Klemmbrett"), ("📅", "Kalender"),
        ("📆", "Abreißkalender"), ("📈", "Diagramm steigend"), ("📉", "Diagramm fallend"), ("📊", "Balkendiagramm"),
        ("📒", "Notizbuch"), ("📓", "Heft"), ("📖", "Buch offen"), ("📚", "Bücher"), ("📦", "Paket / Karton"),
        ("📫", "Briefkasten"), ("📮", "Postkasten"), ("💼", "Aktentasche"), ("🔖", "Lesezeichen"), ("🏷", "Etikett"),
        ("✉", "Brief"), ("📞", "Telefon"),
    ]),
    ("Sonstiges", [
        ("🎵", "Musiknote"), ("🎶", "Musiknoten"), ("♪", "Achtelnote"), ("♫", "Notenpaar"), ("☀", "Sonne"),
        ("☁", "Wolke"), ("☔", "Regenschirm"), ("⛄", "Schneemann"), ("🌙", "Mond"), ("🎄", "Weihnachtsbaum"),
        ("🎂", "Geburtstagstorte"), ("🔔", "Glocke"), ("🔕", "Glocke aus"), ("⚽", "Fußball"), ("🏆", "Pokal"),
        ("🚗", "Auto"), ("🚲", "Fahrrad"), ("✈", "Flugzeug"), ("🚀", "Rakete"), ("🐾", "Pfoten / Haustier"),
        ("🌱", "Pflanze / Keimling"), ("🌳", "Baum"), ("🌸", "Blüte"), ("👍", "Daumen hoch"), ("👎", "Daumen runter"),
        ("😀", "Lachen"), ("⌛", "Sanduhr"), ("💤", "Schlafen"), ("👓", "Brille"), ("🕶", "Sonnenbrille"),
        ("👕", "T-Shirt / Kleidung"), ("🧦", "Socken"), ("🎒", "Rucksack"), ("🛒", "Einkaufswagen"),
    ]),
]


def all_symbols() -> list[tuple[str, str, str]]:
    """[(Zeichen, Name, Kategorie)] ohne doppelte Zeichen (erstes Vorkommen gewinnt)."""
    seen, out = set(), []
    for cat, items in CATEGORIES:
        for ch, name in items:
            if ch not in seen:
                seen.add(ch)
                out.append((ch, name, cat))
    return out


# --------------------------------------------------------------------------- Zeichen-Helfer

_MODIFIERS = re.compile(r"[︎️\U0001f3fb-\U0001f3ff\U000e0020-\U000e007f⃣]")


def is_single_grapheme(s: str) -> bool:
    """Grob: genau ein sichtbares Zeichen (inkl. Emoji-Sequenzen mit ZWJ, Variantenwähler, Hautton, Flagge)."""
    if not s or any(c.isspace() for c in s):
        return False
    core = _MODIFIERS.sub("", s)
    parts = core.split("‍")
    if any(len(p) == 0 for p in parts):
        return False
    for p in parts:
        if len(p) == 1:
            continue
        if len(p) == 2 and all(0x1F1E6 <= ord(c) <= 0x1F1FF for c in p):   # Flagge
            continue
        return False
    return True


@lru_cache(maxsize=1024)
def font_name_for(char: str) -> str:
    """„Segoe UI Symbol“ für Zeichen, die die Textschrift hat (Pfeile, ♥, ●), sonst „Segoe UI Emoji“."""
    from . import render as R
    base = _MODIFIERS.sub("", char)
    if len(base) == 1 and ord(base) < 0x1F000:
        try:
            if R._font_has(R.text_font(Font(), 40).path, base):
                return FONT_SYMBOL_NAME
        except Exception:
            pass
    return FONT_EMOJI_NAME


def _fit_size(char: str, font_name: str, w_pt: Optional[float], h_pt: float) -> tuple[float, float]:
    """Größte Schriftgröße (pt, 0,1er Schritte), bei der das Zeichen in h_pt (und w_pt, falls gegeben) passt.
    Liefert (Größe, gemessene Breite in pt)."""
    from . import render as R
    dpi = R.DPI

    def measure(size):
        o = TextObject(box=Box(0, 0, 1, 1), text=char, font=Font(name=font_name, size=size), shrink=False)
        laid, _ = R._layout_text(o, dpi, 1, 1)
        return laid.width * 72 / dpi, laid.height * 72 / dpi

    s0 = 40.0
    w0, h0 = measure(s0)
    k = h_pt / h0 if h0 else 1.0
    if w_pt and w0:
        k = min(k, w_pt / w0)
    size = max(1.0, round(s0 * k, 1))
    for _ in range(40):
        w, h = measure(size)
        if h <= h_pt + 0.01 and (not w_pt or w <= w_pt + 0.01):
            return size, w
        size = round(size - 0.1, 1)
        if size <= 1.0:
            break
    return max(size, 1.0), measure(max(size, 1.0))[0]


# --------------------------------------------------------------------------- Symbol-Objekte

def make_symbol(label: Label, char: str) -> TextObject:
    """Symbol in Druckbereichshöhe hinter dem letzten Objekt, Name „Symbol<n>“ (Objekt wird nicht eingefügt)."""
    h = printable_height(label)
    fname = font_name_for(char)
    size, w = _fit_size(char, fname, None, h)
    font = Font(name=fname, size=size)
    return TextObject(box=Box(round(free_x(label), 3), label.margin_across, round(max(w, 1.0) + 0.5, 3), round(h, 3),
                              name=next_name(label, "Symbol")),
                      text=char, font=font, runs=[Run(len(char), font)],
                      h_align="CENTER", v_align="CENTER", control="AUTOLEN", shrink=True)


def is_symbol(obj) -> bool:
    return (isinstance(obj, TextObject) and obj.box.name.startswith("Symbol") and not obj.datetime_format
            and is_single_grapheme(obj.text))


def set_symbol_char(obj: TextObject, char: str) -> None:
    """Zeichen eines Symbol-Objekts austauschen: Schriftname passend, Größe bleibt, ein einziger Abschnitt."""
    base = obj.runs[0].font if obj.runs else obj.font
    font = Font(name=font_name_for(char), size=base.size, bold=base.bold, italic=base.italic)
    obj.text = char
    obj.font = font
    obj.runs = [Run(len(char), font)]
    if obj.control == "AUTOLEN":          # Box an die neue Zeichenbreite anpassen (wie make_symbol)
        from . import render as R
        o = TextObject(box=Box(0, 0, 1, 1), text=char, font=font, shrink=False)
        laid, _ = R._layout_text(o, R.DPI, 1, 1)
        obj.box.width = round(max(laid.width * 72 / R.DPI, 1.0) + 0.5, 3)


def _norm(s: str) -> str:
    s = s.casefold()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        s = s.replace(a, b)
    return s


def search(query: str) -> list[tuple[str, str]]:
    """Symbole, deren Name/Kategorie alle Suchwörter enthält; auch das Zeichen selbst oder „U+1F4BB“."""
    q = (query or "").strip()
    if not q:
        return [(c, n) for c, n, _ in all_symbols()]
    out = []
    m = re.fullmatch(r"(?:u\+?)?([0-9a-f]{4,6})", q, re.I)
    words = _norm(q).split()
    for ch, name, cat in all_symbols():
        hay = _norm(f"{name} {cat} {unicodedata.name(_MODIFIERS.sub('', ch)[:1], '')}")
        if ch == q or _MODIFIERS.sub("", ch) == _MODIFIERS.sub("", q):
            out.insert(0, (ch, name))
        elif m and ord(_MODIFIERS.sub("", ch)[0]) == int(m.group(1), 16):
            out.append((ch, name))
        elif words and all(w in hay for w in words):
            out.append((ch, name))
    return out


# --------------------------------------------------------------------------- Brother-Clip-Art ersetzen

# Nur Codepoints, deren Bedeutung aus selbst erstellten Etiketten bekannt ist (keine Brother-Schrift gerendert):
#   Kategorie „Büro“ 58450          -> Laptop
#   Kategorie „Elektrogeräte“ 57950 -> Fernseher
#   Kategorie „Zeichen“ 57663       -> Weinglas
KNOWN_CLIPARTS: dict[tuple[str, int], str] = {
    ("PTC Dingbats3", 58450): "💻",
    ("PTC Dingbats3", 57950): "📺",
    ("PTC Dingbats3", 57663): "🍷",
}

# Ersatz nach Brother-Kategoriename (Teilwort, klein), erste Übereinstimmung gewinnt
CATEGORY_FALLBACK: list[tuple[str, str]] = [
    ("elektrotechnik", "⚡"), ("elektroger", "🔌"), ("computer", "💻"), ("netzwerk", "🌐"), ("büro", "💼"),
    ("buero", "💼"), ("pfeil", "➡"), ("form", "⬛"), ("warn", "⚠"), ("zeichen", "⚠"), ("verbot", "🚫"),
    ("küche", "🍴"), ("kueche", "🍴"), ("haushalt", "🏠"), ("lebensmittel", "🍎"), ("getränk", "☕"),
    ("getraenk", "☕"), ("werkzeug", "🔧"), ("musik", "🎵"), ("wetter", "☀"), ("tier", "🐾"), ("pflanze", "🌱"),
    ("fahrzeug", "🚗"), ("verkehr", "🚗"), ("sport", "⚽"), ("feier", "🎁"), ("fest", "🎁"), ("person", "👤"),
    ("telefon", "📞"), ("post", "✉"),
]


def clipart_to_symbol(original_name: str, category: str) -> Optional[str]:
    """Brother-Clip-Art (originalName „FONT,<Schrift>,<Codepoint>,<n>“, categoryName) -> eigenes Symbolzeichen.
    Erst bekannte Codepoints, dann nach Kategoriename, sonst None."""
    parts = [p.strip() for p in (original_name or "").split(",")]
    if len(parts) >= 3 and parts[0].upper() == "FONT":
        try:
            ch = KNOWN_CLIPARTS.get((parts[1], int(parts[2])))
        except ValueError:
            ch = None
        if ch:
            return ch
    cat = (category or "").casefold()
    if cat:
        for key, ch in CATEGORY_FALLBACK:
            if key in cat:
                return ch
    return None


def replace_cliparts(label: Label) -> int:
    """Ersetzt ClipartObjects im Label durch Symbol-TextObjects in derselben Box (Zeichen in die Box eingepasst,
    Objektname bleibt, wenn er mit „Symbol“ beginnt). Liefert die Anzahl ersetzter Objekte."""
    n = 0
    for i, o in enumerate(list(label.objects)):
        if not isinstance(o, ClipartObject):
            continue
        ch = clipart_to_symbol(o.original_name, o.category)
        if not ch:
            continue
        b = o.box
        rot = b.angle in (90, 270)
        bw, bh = (b.height, b.width) if rot else (b.width, b.height)
        fname = font_name_for(ch)
        size, _ = _fit_size(ch, fname, bw, bh)
        font = Font(name=fname, size=size)
        name = b.name if b.name.startswith("Symbol") else next_name(label, "Symbol")
        label.objects[i] = TextObject(box=Box(b.x, b.y, b.width, b.height, b.angle, name), text=ch, font=font,
                                      runs=[Run(len(ch), font)], h_align="CENTER", v_align="CENTER",
                                      control="FREE", shrink=True)
        n += 1
    return n
