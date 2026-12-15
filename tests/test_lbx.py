# SPDX-License-Identifier: GPL-3.0-or-later
"""Tests für etikettor/lbx.py. Läuft mit `python3 -m pytest tests/` oder direkt `python3 tests/test_lbx.py`.

samples/*.lbx sind synthetische Beispiele (tools/make_samples.py). Dateien im Aufbau von P-touch Editor 6
erzeugt tests/ptouch_fixture.py mit neutralem Inhalt."""
from __future__ import annotations

import dataclasses
import io
import sys
import tempfile
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "tests"))

from PIL import Image  # noqa: E402

import ptouch_fixture  # noqa: E402
from etikettor import __version__, lbx  # noqa: E402
from etikettor.model import (  # noqa: E402
    ClipartObject, Font, ImageObject, Label, Run, TextObject, Box, AUTO_LENGTH_PLACEHOLDER,
)

SAMPLES = ROOT / "samples"
_FIXTURE_DIR = Path(tempfile.mkdtemp(prefix="etikettor-fixture-"))
PT_TWO_TEXTS, PT_CLIPART_IMAGE = ptouch_fixture.make_all(_FIXTURE_DIR)
# eigene Beispiele + Dateien im P-touch-Editor-Aufbau
SAMPLE_FILES = sorted(SAMPLES.glob("*.lbx")) + [PT_TWO_TEXTS, PT_CLIPART_IMAGE]


def _norm(label: Label) -> dict:
    d = dataclasses.asdict(label)
    d.pop("revision")
    return d


def test_sample_count():
    assert len(SAMPLE_FILES) == 6


def test_load_all_samples():
    for f in SAMPLE_FILES:
        lab = lbx.load(f)
        assert lab.tape_mm in (12, 24), f
        assert lab.objects or lab.raw_objects, f
        for o in lab.objects:
            if isinstance(o, TextObject):
                assert sum(r.length for r in o.runs_or_default()) == len(o.text), (f, o.text)


def test_ptouch_two_texts():
    lab = lbx.load(PT_TWO_TEXTS)
    assert lab.tape_mm == 12
    assert lab.length == 226.8
    assert lab.margin_along == 5.6
    assert lab.revision == 27
    assert lab.title == ""
    texts = [o for o in lab.objects if isinstance(o, TextObject)]
    assert len(texts) == 2 and len(lab.objects) == 2
    t = texts[0]
    assert t.text == "Host: example\n192.0.2.10"
    assert t.box.name == "Text1"
    assert (t.box.x, t.box.y, t.box.width, t.box.height, t.box.angle) == (5.6, 2.8, 76.6, 28.0, 0)
    assert t.font == Font("Helsinki", 11.0, False, False, False, False)
    assert [(r.length, r.font.bold) for r in t.runs] == [(13, True), (11, False)]
    assert t.h_align == "CENTER" and t.v_align == "CENTER"
    assert t.control == "FREE" and t.shrink is True


def test_ptouch_clipart_image():
    lab = lbx.load(PT_CLIPART_IMAGE)
    assert lab.tape_mm == 24
    assert lab.length is None
    kinds = [o.kind for o in lab.objects]
    assert kinds == ["text", "clipart", "clipart", "text", "text", "image"]
    clip = next(o for o in lab.objects if isinstance(o, ClipartObject))
    assert clip.original_name == "FONT,PTC Dingbats3,57856,1"
    assert clip.category == "Symbole Elektrotechnik"
    img = next(o for o in lab.objects if isinstance(o, ImageObject))
    assert img.original_name == "arrow.png"
    assert img.threshold == 128
    im = Image.open(io.BytesIO(img.png))
    assert im.format == "PNG" and im.size == (60, 120)
    assert im.convert("RGBA").getpixel((0, 0))[3] == 0          # Alphakanal aus dem 4. BMP-Byte


def test_own_samples():
    lab = lbx.load(SAMPLES / "qr-example-24mm.lbx")
    assert lab.tape_mm == 24 and lab.length is None
    assert [o.kind for o in lab.objects] == ["barcode", "text"]
    assert lab.objects[0].data == "https://example.org"
    lab = lbx.load(SAMPLES / "cable-desk-left.lbx")
    assert lab.tape_mm == 12 and lab.length is not None
    assert lab.objects[0].text == "🔌" and lab.objects[1].text == "Desk\nleft"
    assert any(isinstance(o, ImageObject) for o in lbx.load(SAMPLES / "image-house.lbx").objects)


def test_emoji_runs_utf16():
    # charLen zählt UTF-16-Einheiten: "🥛" hat charLen 2, im Modell 1 Zeichen
    lab = lbx.load(PT_CLIPART_IMAGE)
    icon = lab.objects[3]
    assert icon.text == "🥛"
    assert icon.font.name == "Segoe UI Emoji"
    assert sum(r.length for r in icon.runs_or_default()) == 1
    t = lab.objects[4]
    assert [r.length for r in t.runs] == [10, 2]


def test_roundtrip_all_samples():
    with tempfile.TemporaryDirectory() as td:
        for f in SAMPLE_FILES:
            a = lbx.load(f)
            rev = a.revision
            out = Path(td) / f.name
            lbx.save(a, out)
            assert a.revision == rev + 1
            with zipfile.ZipFile(out) as zf:
                assert zf.testzip() is None
                names = zf.namelist()
                assert "label.xml" in names and "prop.xml" in names
                root = ET.fromstring(zf.read("label.xml"))          # wohlgeformt
                assert root.tag == "{http://schemas.brother.info/ptouch/2007/lbx/main}document"
                assert root.get("generator") == f"Etikettor {__version__}"
                prop = ET.fromstring(zf.read("prop.xml"))
                r = prop.find("{http://schemas.brother.info/ptouch/2007/lbx/meta}revision")
                assert int(r.text) == rev + 1
                n_img = sum(isinstance(o, ImageObject) for o in a.objects)
                bmps = [n for n in names if n.endswith(".bmp")]
                assert len(bmps) == n_img
                for n in bmps:
                    d = zf.read(n)
                    assert d[:2] == b"BM" and int.from_bytes(d[28:30], "little") == 32
            b = lbx.load(out)
            assert _norm(a) == _norm(b), f.name
            # zweiter Durchlauf: Datei existiert -> created bleibt erhalten
            lbx.save(b, out)
            assert _norm(lbx.load(out)) == _norm(a), f.name


def test_saved_structure_matches_sample():
    """Gespeicherte Datei hat dieselbe Element-/Attributstruktur wie das Original (bis auf Werte)."""
    def shape(el):
        return (el.tag, tuple(sorted(el.attrib)), tuple(shape(c) for c in el))

    src = PT_TWO_TEXTS
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "x.lbx"
        lbx.save(lbx.load(src), out)
        with zipfile.ZipFile(src) as z1, zipfile.ZipFile(out) as z2:
            a = ET.fromstring(z1.read("label.xml"))
            b = ET.fromstring(z2.read("label.xml"))
            assert shape(a) == shape(b)
            pa = ET.fromstring(z1.read("prop.xml"))
            pb = ET.fromstring(z2.read("prop.xml"))
            assert [c.tag for c in pa] == [c.tag for c in pb]
            sa = z1.read("label.xml").decode()
            sb = z2.read("label.xml").decode()
            assert 'width="76.6pt"' in sb and 'height="226.8pt"' in sb
            assert '<style:backGround x="5.6pt" y="2.8pt" width="215.6pt" height="28pt"' in sb
            assert 'xmlns:cable=' in sb and 'xmlns:cable=' in sa


def test_raw_objects_preserved():
    lab = lbx.new_label(12)
    lab.objects.append(TextObject(Box(5.6, 2.8, 50, 28), "Hi"))
    raw = ('<cable:cable><pt:objectStyle x="60pt" y="2.8pt" width="20pt" height="28pt"/>'
           '<cable:cableStyle cableType="FLAG"/></cable:cable>')
    lab.raw_objects.append(raw)
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "raw.lbx"
        lbx.save(lab, out)
        b = lbx.load(out)
        assert len(b.raw_objects) == 1
        assert ET.fromstring(f'<w xmlns:cable="{lbx.NAMESPACES["cable"]}" xmlns:pt="{lbx.NAMESPACES["pt"]}">'
                             f'{b.raw_objects[0]}</w>')[0].tag.endswith("cable")
        assert b.raw_objects[0] == raw
        lbx.save(b, out)
        assert lbx.load(out).raw_objects == [raw]


def test_new_label_autolength_and_image():
    lab = lbx.new_label(24)
    t = TextObject(Box(5.6, 8.4, 100, 51.2, name="Text1"), "Hallo 🍷\nWelt",
                   runs=[Run(8, Font(size=20, bold=True)), Run(4, Font(size=12, italic=True, underline=True))])
    img = Image.new("RGBA", (30, 20), (0, 0, 0, 255))
    buf = io.BytesIO()
    img.save(buf, "PNG")
    lab.objects += [t, ImageObject(Box(110, 8.4, 30, 20), buf.getvalue(), original_name="x.png", threshold=100)]
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "new.lbx"
        lbx.save(lab, out)
        with zipfile.ZipFile(out) as zf:
            s = zf.read("label.xml").decode()
        assert f'height="{lbx.fmt_len(AUTO_LENGTH_PLACEHOLDER)}"' in s and 'autoLength="true"' in s
        assert 'format="261"' in s
        assert 'charLen="9"' in s and 'charLen="4"' in s     # 🍷 = 2 UTF-16-Einheiten
        b = lbx.load(out)
        assert b.length is None and b.tape_mm == 24
        assert b.objects[0].runs == t.runs
        assert b.objects[1].box.name == "Image2"
        assert b.objects[1].threshold == 100
        assert Image.open(io.BytesIO(b.objects[1].png)).size == (30, 20)


def test_effect_lock_spacing_roundtrip():
    """Helligkeit/Kontrast (image:effect), Sperre (pt:expanded@lock Bit 0) und Abstände (textStyle)."""
    lab = lbx.new_label(12)
    buf = io.BytesIO()
    Image.new("RGBA", (10, 10), (0, 0, 0, 255)).save(buf, "PNG")
    t = TextObject(Box(5.6, 2.8, 40, 28, name="Text1", locked=True), "a\nb", char_space=1.5, line_space=2)
    im = ImageObject(Box(50, 2.8, 20, 20, name="Image1"), buf.getvalue(), brightness=80, contrast=20)
    t2 = TextObject(Box(80, 2.8, 20, 28, name="Text2"), "x")
    lab.objects += [t, im, t2]
    with tempfile.TemporaryDirectory() as td:
        out = Path(td) / "fx.lbx"
        lbx.save(lab, out)
        with zipfile.ZipFile(out) as zf:
            s = zf.read("label.xml").decode()
        assert 'brightness="80"' in s and 'contrast="20"' in s
        assert 'charSpace="1.5"' in s and 'lineSpace="2"' in s
        assert s.count('lock="1"') == 1 and s.count('lock="2"') == 1 and s.count('lock="0"') == 1
        b = lbx.load(out)
        bt, bi, bt2 = b.objects
        assert (bi.brightness, bi.contrast) == (80, 20)
        assert bt.box.locked and not bi.box.locked and not bt2.box.locked
        assert bt.box.lock_raw is None and bi.box.lock_raw is None
        assert (bt.char_space, bt.line_space) == (1.5, 2.0)
        # Bild sperren: Standardbit 2 bleibt, Bit 0 kommt dazu
        bi.box.locked = True
        lbx.save(b, out)
        with zipfile.ZipFile(out) as zf:
            assert 'lock="3"' in zf.read("label.xml").decode()
        assert lbx.load(out).objects[1].box.locked
    # Beispiele: Standardwerte 50/50, nichts gesperrt
    for f in SAMPLE_FILES:
        for o in lbx.load(f).objects:
            assert not o.box.locked and o.box.lock_raw is None, (f, o.box)
            if isinstance(o, ImageObject):
                assert (o.brightness, o.contrast) == (50, 50)


def test_fmt_len():
    assert lbx.fmt_len(76.60000000000001) == "76.6pt"
    assert lbx.fmt_len(68.0) == "68pt"
    assert lbx.fmt_len(2834.4) == "2834.4pt"
    assert lbx.fmt_len(0) == "0pt"


if __name__ == "__main__":
    failed = 0
    tests = [(n, f) for n, f in sorted(globals().items()) if n.startswith("test_") and callable(f)]
    for n, f in tests:
        try:
            f()
            print(f"ok    {n}")
        except Exception as e:  # noqa: BLE001
            failed += 1
            import traceback
            traceback.print_exc()
            print(f"FAIL  {n}: {e!r}")
    print(f"\n{len(tests) - failed}/{len(tests)} bestanden")
    sys.exit(1 if failed else 0)
