# SPDX-License-Identifier: GPL-3.0-or-later
"""Eigene Symbol-Bibliothek (eigener Code): Unicode-Zeichen, gezeichnet mit freien Schriften.

Brothers Symbolschrift (PTC Dingbats) wird weder benutzt noch nachgebaut. Jedes Symbol hier ist ein Unicode-Zeichen,
das render.py einfarbig zeichnen kann: aus Liberation Sans (Pfeile, Formen, ♥ …), aus Noto Emoji (einfarbig) oder als
Silhouette aus Noto Color Emoji. tests/test_symbols.py prüft, dass jedes Zeichen mit Tinte und ohne Ersatzkasten
gedruckt wird.

Ein Symbol im Label ist ein ganz normales TextObject mit genau einem Zeichen, Objektname „Symbol<n>“, Steuerung AUTOLEN
und Druckbereichshöhe. Schriftname „Segoe UI Emoji“ (Emoji-Zeichen) bzw. „Segoe UI Symbol“ (Pfeile/Formen), damit
P-touch Editor unter Windows das Zeichen ebenfalls zeigt.

    CATEGORIES                      [(Kategorie, [(Zeichen, Name), …]), …]  Namen englisch (N_), Anzeige über _()
    make_symbol(label, char)        -> TextObject (nicht eingefügt; wie inserts.py)
    is_symbol(obj)                  -> bool
    set_symbol_char(obj, char)      Zeichen eines Symbol-Objekts austauschen (Schrift passend)
    search(query)                   -> [(Zeichen, Name), …]
    favorites() / set_favorites(chars) / add_favorite(ch) / remove_favorite(ch) / is_favorite(ch)
    recent() / note_used(ch)        zuletzt eingefügte Symbole (neueste zuerst, max. RECENT_MAX, ohne Doppelte)
                                    beide gespeichert in QSettings("etikettor", "etikettor"), symbols/favorites|recent
    clipart_to_symbol(original_name, category) -> Optional[str]
    replace_cliparts(label)         -> Anzahl ersetzter ClipartObjects
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache
from typing import Optional

from .i18n import N_, _
from .model import Box, ClipartObject, Font, Label, Run, TextObject
from .inserts import free_x, next_name, printable_height

FONT_EMOJI_NAME = "Segoe UI Emoji"      # wie Emoji-Texte in P-touch-Editor-Dateien
FONT_SYMBOL_NAME = "Segoe UI Symbol"    # Windows-Schrift mit Pfeilen/Formen; render.py nimmt Liberation Sans

# --------------------------------------------------------------------------- Katalog
# Kategorie- und Symbolnamen sind englische Quelltexte (N_), übersetzt wird erst bei Anzeige/Suche mit _().

CATEGORIES: list[tuple[str, list[tuple[str, str]]]] = [
    (N_("Arrows"), [
        ("←", N_("Arrow left")), ("→", N_("Arrow right")), ("↑", N_("Arrow up")), ("↓", N_("Arrow down")),
        ("↔", N_("Arrow left-right")), ("↕", N_("Arrow up-down")), ("⇔", N_("Double arrow left-right")),
        ("⬅", N_("Arrow left bold")), ("➡", N_("Arrow right bold")), ("⬆", N_("Arrow up bold")), ("⬇", N_("Arrow down bold")),
        ("↖", N_("Arrow up-left")), ("↗", N_("Arrow up-right")), ("↘", N_("Arrow down-right")), ("↙", N_("Arrow down-left")),
        ("↩", N_("Arrow back")), ("↪", N_("Arrow forward")), ("⤴", N_("Arrow curving up")), ("⤵", N_("Arrow curving down")),
        ("▶", N_("Triangle right")), ("◀", N_("Triangle left")), ("▲", N_("Triangle up")), ("▼", N_("Triangle down")),
        ("⏩", N_("Double arrow right (fast-forward)")), ("⏪", N_("Double arrow left (rewind)")),
        ("⏫", N_("Double arrow up")), ("⏬", N_("Double arrow down")),
        ("🔀", N_("Crossing / shuffle")), ("🔁", N_("Repeat / cycle")), ("🔃", N_("Rotate clockwise")),
        ("🔄", N_("Rotate counterclockwise / refresh")),
        ("👉", N_("Hand pointing right")), ("👈", N_("Hand pointing left")), ("👆", N_("Hand pointing up")), ("👇", N_("Hand pointing down")),
    ]),
    (N_("Shapes"), [
        ("⭐", N_("Star")), ("🌟", N_("Glowing star")), ("♥", N_("Heart")), ("❤", N_("Heart large")), ("♦", N_("Diamonds (card suit)")), ("♠", N_("Spades")),
        ("♣", N_("Clubs (card suit)")), ("⭕", N_("Thick ring")),
        ("🔘", N_("Round button")), ("⬛", N_("Large square filled")),
        ("⬜", N_("Large square")), ("◼", N_("Medium square filled")), ("◻", N_("Medium square")), ("🔲", N_("Black square frame")), ("🔳", N_("White square frame")),
        ("🔺", N_("Triangle up hatched")), ("🔻", N_("Triangle down hatched")), ("🔶", N_("Large diamond")),
        ("🔷", N_("Large diamond patterned")), ("🔴", N_("Circle hatched")), ("💠", N_("Flower in diamond")),
        ("➕", N_("Plus sign")), ("➖", N_("Minus sign")), ("✖", N_("Multiply / cross")), ("➗", N_("Divide")),
        ("✔", N_("Check mark")), ("✅", N_("Check mark bold")), ("❌", N_("Cross mark bold")), ("❎", N_("Cross in box")),
        ("✳", N_("Eight-spoked star")), ("✴", N_("Pointed star")), ("❇", N_("Sparkle")), ("✨", N_("Sparkles")),
    ]),
    (N_("Warning signs"), [
        ("⚠", N_("Warning / caution")), ("⚡", N_("High voltage / lightning")), ("🔥", N_("Fire / hot")), ("☢", N_("Radioactive")),
        ("☣", N_("Biohazard")), ("☠", N_("Toxic / skull and crossbones")), ("💀", N_("Skull")), ("⛔", N_("No entry")),
        ("🚫", N_("Prohibited")), ("🚭", N_("No smoking")), ("🚯", N_("No littering")),
        ("🚱", N_("Non-potable water")), ("🚳", N_("No bicycles")), ("🚷", N_("No pedestrians")),
        ("📵", N_("No mobile phones")), ("🔞", N_("Adults only (18+)")), ("🔇", N_("Sound off / quiet")), ("❗", N_("Exclamation mark")),
        ("❕", N_("Exclamation mark outline")), ("❓", N_("Question mark")),
        ("❔", N_("Question mark outline")), ("⁉", N_("Exclamation question mark")), ("ℹ", N_("Information sign")), ("🆘", N_("SOS / emergency call")),
        ("🚨", N_("Rotating light / alarm")), ("🚧", N_("Construction / barrier")), ("🚸", N_("Children crossing")), ("♿", N_("Wheelchair")),
        ("🅿", N_("Parking")), ("🚻", N_("Restroom women and men")), ("🚹", N_("Men")), ("🚺", N_("Women")), ("🚼", N_("Baby / changing room")),
        ("🚾", N_("Toilet (WC)")), ("🚰", N_("Drinking water")), ("🚮", N_("Put litter here")), ("♻", N_("Recycling")), ("🔒", N_("Locked")),
    ]),
    (N_("Technology & computers"), [
        ("💻", N_("Laptop / notebook")), ("🖥", N_("Computer / monitor")), ("⌨", N_("Keyboard")), ("🖱", N_("Mouse")),
        ("🖨", N_("Printer (device)")), ("🕹", N_("Joystick")), ("🖲", N_("Trackball")), ("💾", N_("Floppy disk / save")),
        ("💽", N_("Hard disk / minidisc")), ("💿", N_("CD")), ("📀", N_("DVD")), ("📱", N_("Mobile phone / smartphone")),
        ("📲", N_("Mobile phone call")), ("☎", N_("Telephone")), ("📞", N_("Telephone receiver")), ("📟", N_("Pager")), ("📠", N_("Fax machine")),
        ("📺", N_("Television / TV")), ("📻", N_("Radio")), ("📷", N_("Camera")), ("📹", N_("Video camera")), ("🎥", N_("Movie camera")),
        ("📼", N_("Videocassette")), ("🎮", N_("Game console / controller")), ("🎧", N_("Headphones")), ("🎤", N_("Microphone")),
        ("🔊", N_("Speaker loud")), ("🔈", N_("Speaker")), ("⌚", N_("Wristwatch")), ("⏰", N_("Alarm clock")),
        ("🔦", N_("Flashlight / torch")), ("🐧", N_("Penguin / Linux")),
    ]),
    (N_("Network & power"), [
        ("🔌", N_("Plug / power")), ("⚡", N_("Power / lightning")), ("🔋", N_("Battery / UPS")), ("💡", N_("Light bulb / light")),
        ("📶", N_("Signal / Wi-Fi / reception")), ("📡", N_("Satellite dish / antenna")), ("🌐", N_("Internet / globe")),
        ("🔗", N_("Connection / link")), ("☁", N_("Cloud (network)")), ("🏠", N_("Home / home network")), ("🏢", N_("Office / company")),
        ("🔒", N_("Locked / secure")), ("🔓", N_("Unlocked / insecure")), ("🔐", N_("Lock with key")),
        ("🔑", N_("Key / password")), ("📧", N_("E-mail")), ("✉", N_("Letter / message")), ("📨", N_("Incoming message")),
        ("📤", N_("Outbox / upload")), ("📥", N_("Inbox / download")), ("🔄", N_("Synchronise")), ("🆔", N_("ID button")),
        ("🆗", N_("OK button")), ("🆕", N_("NEW button")), ("🆙", N_("UP! button")), ("🔛", N_("ON arrow")), ("📳", N_("Vibration mode")), ("📴", N_("Mobile phone off")),
        ("🔆", N_("Bright")), ("🔅", N_("Dim")),
    ]),
    (N_("Household & kitchen"), [
        ("🍴", N_("Fork and knife")), ("🍽", N_("Plate with cutlery")), ("🥄", N_("Spoon")), ("🔪", N_("Knife")), ("🍳", N_("Frying pan / cooking")),
        ("🍞", N_("Bread")), ("🍚", N_("Rice")), ("🍝", N_("Pasta")), ("🍕", N_("Pizza")), ("🧀", N_("Cheese")), ("🍰", N_("Cake")),
        ("🍪", N_("Cookie")), ("🍫", N_("Chocolate")), ("🍯", N_("Honey")), ("🧂", N_("Salt")), ("🍎", N_("Apple")), ("🍋", N_("Lemon")),
        ("🍅", N_("Tomato")), ("🥕", N_("Carrot")), ("❄", N_("Frozen / snowflake")), ("♨", N_("Hot / steam")),
        ("🌡", N_("Thermometer")), ("🛁", N_("Bathtub")), ("🚿", N_("Shower")), ("🚽", N_("Toilet")), ("🚪", N_("Door")),
        ("🛏", N_("Bed")), ("🛋", N_("Sofa")), ("🧺", N_("Laundry basket")), ("🗑", N_("Waste bin")), ("🧴", N_("Bottle / lotion")),
        ("🧸", N_("Teddy bear / toy")), ("🪴", N_("Potted plant")), ("✂", N_("Scissors")), ("🎁", N_("Gift")),
    ]),
    (N_("Drinks"), [
        ("☕", N_("Coffee / hot tea")), ("🍵", N_("Teacup")), ("🫖", N_("Teapot")), ("🍶", N_("Sake / carafe")),
        ("🍷", N_("Wine glass")), ("🥂", N_("Champagne glasses / cheers")), ("🍸", N_("Cocktail glass")), ("🍹", N_("Tropical cocktail")),
        ("🍺", N_("Beer")), ("🍻", N_("Clinking beer mugs")), ("🥃", N_("Whisky glass / tumbler")), ("🥛", N_("Glass of milk / shot glass")),
        ("🥤", N_("Cup with straw")), ("🧋", N_("Bubble tea")), ("🧉", N_("Mate")), ("🍾", N_("Bottle of bubbly")),
        ("🍼", N_("Baby bottle")), ("🚰", N_("Tap / drinking water")),
    ]),
    (N_("Tools & instruments"), [
        ("🔧", N_("Wrench / spanner")), ("🔨", N_("Hammer")), ("🛠", N_("Hammer and wrench")), ("⚒", N_("Hammer and pick")),
        ("🪛", N_("Screwdriver")), ("🪚", N_("Saw")), ("🔩", N_("Nut and bolt")), ("⚙", N_("Gear / settings")),
        ("🧰", N_("Toolbox")), ("🧲", N_("Magnet")), ("🪜", N_("Ladder")), ("⛏", N_("Pickaxe")), ("📏", N_("Ruler")),
        ("📐", N_("Set square")), ("🔍", N_("Magnifying glass")), ("🔬", N_("Microscope")), ("🔭", N_("Telescope")), ("🧪", N_("Test tube")),
        ("🔦", N_("Flashlight / torch")), ("⚓", N_("Anchor")), ("🔗", N_("Chain")), ("✂", N_("Scissors")), ("🔪", N_("Knife / cutter")),
    ]),
    (N_("Office"), [
        ("✏", N_("Pencil")), ("✒", N_("Fountain pen")), ("🖊", N_("Ballpoint pen")), ("📝", N_("Memo")), ("📎", N_("Paperclip")),
        ("📌", N_("Pushpin")), ("📍", N_("Round pushpin / location")), ("📁", N_("File folder")), ("📂", N_("Open file folder")), ("🗃", N_("Card file box")),
        ("🗄", N_("File cabinet")), ("📄", N_("Page (document)")), ("📃", N_("Page with curl / scroll")), ("📋", N_("Clipboard")), ("📅", N_("Calendar")),
        ("📆", N_("Tear-off calendar")), ("📈", N_("Chart increasing")), ("📉", N_("Chart decreasing")), ("📊", N_("Bar chart")),
        ("📒", N_("Ledger / notebook")), ("📓", N_("Exercise book")), ("📖", N_("Open book")), ("📚", N_("Books")), ("📦", N_("Package / box")),
        ("📫", N_("Mailbox")), ("📮", N_("Postbox")), ("💼", N_("Briefcase")), ("🔖", N_("Bookmark")), ("🏷", N_("Label tag")),
        ("✉", N_("Letter")), ("📞", N_("Telephone")),
    ]),
    (N_("Miscellaneous"), [
        ("🎵", N_("Musical note")), ("🎶", N_("Musical notes")), ("♪", N_("Eighth note")), ("♫", N_("Beamed notes")), ("☀", N_("Sun")),
        ("☁", N_("Cloud")), ("☔", N_("Umbrella")), ("⛄", N_("Snowman")), ("🌙", N_("Moon")), ("🎄", N_("Christmas tree")),
        ("🎂", N_("Birthday cake")), ("🔔", N_("Bell")), ("🔕", N_("Bell off")), ("⚽", N_("Football / soccer ball")), ("🏆", N_("Trophy")),
        ("🚗", N_("Car")), ("🚲", N_("Bicycle")), ("✈", N_("Aeroplane")), ("🚀", N_("Rocket")), ("🐾", N_("Paw prints / pet")),
        ("🌱", N_("Plant / seedling")), ("🌳", N_("Tree")), ("🌸", N_("Blossom")), ("👍", N_("Thumbs up")), ("👎", N_("Thumbs down")),
        ("😀", N_("Grinning face")), ("⌛", N_("Hourglass")), ("💤", N_("Sleeping (zzz)")), ("👓", N_("Glasses")), ("🕶", N_("Sunglasses")),
        ("👕", N_("T-shirt / clothing")), ("🧦", N_("Socks")), ("🎒", N_("Backpack")), ("🛒", N_("Shopping cart")),
    ]),
]


def all_symbols() -> list[tuple[str, str, str]]:
    """[(Zeichen, Name, Kategorie)] ohne doppelte Zeichen (erstes Vorkommen gewinnt); Namen unübersetzt (Quelltext)."""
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
        laid, _w = R._layout_text(o, dpi, 1, 1)
        return laid.width * 72 / dpi, laid.height * 72 / dpi

    s0 = 40.0
    w0, h0 = measure(s0)
    k = h_pt / h0 if h0 else 1.0
    if w_pt and w0:
        k = min(k, w_pt / w0)
    size = max(1.0, round(s0 * k, 1))
    for _i in range(40):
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
        laid, _w = R._layout_text(o, R.DPI, 1, 1)
        obj.box.width = round(max(laid.width * 72 / R.DPI, 1.0) + 0.5, 3)


def _norm(s: str) -> str:
    s = s.casefold()
    for a, b in (("ä", "ae"), ("ö", "oe"), ("ü", "ue"), ("ß", "ss")):
        s = s.replace(a, b)
    return s


def search(query: str) -> list[tuple[str, str]]:
    """Symbole, deren Name/Kategorie alle Suchwörter enthält; auch das Zeichen selbst oder „U+1F4BB“.
    Gesucht wird im englischen Quellnamen und im übersetzten Namen; geliefert wird der Quellname (Anzeige: _())."""
    q = (query or "").strip()
    if not q:
        return [(c, n) for c, n, _ in all_symbols()]
    out = []
    m = re.fullmatch(r"(?:u\+?)?([0-9a-f]{4,6})", q, re.I)
    words = _norm(q).split()
    for ch, name, cat in all_symbols():
        hay = _norm(" ".join((name, _(name), cat, _(cat), unicodedata.name(_MODIFIERS.sub("", ch)[:1], ""))))
        if ch == q or _MODIFIERS.sub("", ch) == _MODIFIERS.sub("", q):
            out.insert(0, (ch, name))
        elif m and ord(_MODIFIERS.sub("", ch)[0]) == int(m.group(1), 16):
            out.append((ch, name))
        elif words and all(w in hay for w in words):
            out.append((ch, name))
    return out


# --------------------------------------------------------------------------- Favoriten / zuletzt benutzt

DEFAULT_FAVORITES = ["🔌", "🖥️", "🌐", "💾", "🔋", "🐧", "💻", "📶", "🔑", "⚡"]
RECENT_MAX = 16
SETTINGS_FAVORITES = "symbols/favorites"
SETTINGS_RECENT = "symbols/recent"


def catalog_char(ch: str) -> Optional[str]:
    """Zeichen so, wie es im Katalog steht (Variantenselektor egal), oder None, wenn unbekannt."""
    if not isinstance(ch, str) or not ch:
        return None
    known = {c for c, _n, _c in all_symbols()}
    if ch in known:
        return ch
    bare = ch.replace("\ufe0f", "").replace("\ufe0e", "")
    for c in known:
        if c.replace("\ufe0f", "").replace("\ufe0e", "") == bare:
            return c
    return None


def symbol_name(ch: str) -> str:
    """Quellname (englisch) eines Katalogzeichens, sonst ''."""
    c = catalog_char(ch)
    return next((n for k, n, _c in all_symbols() if k == c), "")


def clean_symbol_list(chars, limit: Optional[int] = None) -> list[str]:
    """Unbekannte Zeichen weglassen, auf Katalogschreibweise bringen, Doppelte entfernen (erstes gewinnt)."""
    out: list[str] = []
    for ch in chars or []:
        c = catalog_char(ch)
        if c and c not in out:
            out.append(c)
    return out[:limit] if limit else out


def _settings():
    from PyQt5.QtCore import QSettings
    return QSettings("etikettor", "etikettor")


def _load_list(key: str, default: list[str]) -> list[str]:
    import json
    try:
        raw = _settings().value(key, None)
    except Exception:
        return list(default)
    if raw is None:
        return list(default)
    if isinstance(raw, (list, tuple)):
        return [str(x) for x in raw]
    try:
        val = json.loads(raw)
    except (TypeError, ValueError):
        return list(default)
    return [str(x) for x in val] if isinstance(val, list) else list(default)


def _save_list(key: str, chars: list[str]) -> None:
    import json
    try:
        s = _settings()
        s.setValue(key, json.dumps(chars, ensure_ascii=False))
        s.sync()
    except Exception:
        pass


def favorites() -> list[str]:
    """Favoriten (Standard DEFAULT_FAVORITES, solange nichts gespeichert ist); unbekannte Zeichen fallen weg."""
    return clean_symbol_list(_load_list(SETTINGS_FAVORITES, DEFAULT_FAVORITES))


def set_favorites(chars) -> list[str]:
    favs = clean_symbol_list(chars)
    _save_list(SETTINGS_FAVORITES, favs)
    return favs


def is_favorite(ch: str) -> bool:
    return catalog_char(ch) in favorites()


def add_favorite(ch: str) -> list[str]:
    c = catalog_char(ch)
    favs = favorites()
    if c and c not in favs:
        favs.append(c)
        _save_list(SETTINGS_FAVORITES, favs)
    return favs


def remove_favorite(ch: str) -> list[str]:
    c = catalog_char(ch)
    favs = [f for f in favorites() if f != c]
    _save_list(SETTINGS_FAVORITES, favs)
    return favs


def recent() -> list[str]:
    return clean_symbol_list(_load_list(SETTINGS_RECENT, []), RECENT_MAX)


def note_used(ch: str) -> list[str]:
    """Symbol als zuletzt benutzt merken: nach vorn, ohne Doppelte, höchstens RECENT_MAX."""
    c = catalog_char(ch)
    lst = recent()
    if c:
        lst = ([c] + [x for x in lst if x != c])[:RECENT_MAX]
        _save_list(SETTINGS_RECENT, lst)
    return lst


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
        size, _w = _fit_size(ch, fname, bw, bh)
        font = Font(name=fname, size=size)
        name = b.name if b.name.startswith("Symbol") else next_name(label, "Symbol")
        label.objects[i] = TextObject(box=Box(b.x, b.y, b.width, b.height, b.angle, name), text=ch, font=font,
                                      runs=[Run(len(ch), font)], h_align="CENTER", v_align="CENTER",
                                      control="FREE", shrink=True)
        n += 1
    return n
