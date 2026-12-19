# SPDX-License-Identifier: GPL-3.0-or-later
"""Rahmen, Formen, Barcodes und Datum im Aufbau wie P-touch Editor 6.13 (Stand 2026-12).

Die XML-Schnipsel hier sind selbst geschrieben und bilden nur den beobachteten Aufbau nach (Element- und
Attributnamen, Verschachtelung); es sind keine Originaldateien im Repo.

Optional: ETIKETTOR_REFERENCE_DIR=<ordner mit .lbx> lädt jede Datei dort, speichert sie mit Etikettor, lädt
sie wieder und vergleicht Objektarten, Boxen und Inhalte.

Läuft mit `python3 -m unittest tests.test_format_real`."""
import os
import sys
import tempfile
import unittest
import zipfile
from pathlib import Path
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from etikettor import inserts as I  # noqa: E402
from etikettor import lbx  # noqa: E402
from etikettor.model import BarcodeObject, Box, FrameObject, Label, ShapeObject, TextObject  # noqa: E402

PTOUCH = "P-touch Editor 6.13.0.0 Windows"


def _style(x=10, y=8.4, w=40, h=40, pen="INSIDEFRAME", lock="2", name="Obj1"):
    return (f'<pt:objectStyle x="{x}pt" y="{y}pt" width="{w}pt" height="{h}pt" backColor="#FFFFFF" '
            'backPrintColorNumber="0" ropMode="COPYPEN" angle="0" anchor="TOPLEFT" flip="NONE">'
            f'<pt:pen style="{pen}" widthX="0.5pt" widthY="0.5pt" color="#000000" printColorNumber="1"/>'
            '<pt:brush style="NULL" color="#000000" printColorNumber="1" id="0"/>'
            f'<pt:expanded objectName="{name}" objectID="1a2b3" ID="0" lock="{lock}" templateMergeTarget="LABELLIST" '
            'templateMergeType="NONE" templateMergeID="0" allowOutOfBoundsTransfer="false" linkStatus="NONE" '
            'linkID="0"/></pt:objectStyle>')


def _rect(shape):
    return (f'<draw:rect>{_style(name="Shape1")}'
            f'<draw:rectStyle shape="{shape}" roundnessX="0.1pt" roundnessY="0.1pt"/></draw:rect>')


def _barcode(proto, data, ecc=None, check="false", hr="true", lengths="48"):
    qr = (f'<barcode:qrcodeStyle model="2" eccLevel="{ecc}" cellSize="1.6pt" mbcs="auto" joint="1" '
          'version="auto"/>') if ecc else ""
    return (f'<barcode:barcode>{_style(lock="0", name="Barcode1")}'
            f'<barcode:barcodeStyle protocol="{proto}" lengths="{lengths}" zeroFill="false" barWidth="0.8pt" '
            f'barRatio="1:3" humanReadable="{hr}" humanReadableAlignment="LEFT" checkDigit="{check}" '
            'autoLengths="true" margin="true" sameLengthBar="false" bearerBar="false"/>'
            f'{qr}<pt:data>{data}</pt:data></barcode:barcode>')


def _datetime(fmt="25", fixed="true"):
    return (f'<text:datetime>{_style(w=120, h=51.2, pen="NULL", name="DateTime1")}'
            '<text:ptFontInfo><text:logFont name="Helsinki" width="0" italic="false" weight="400" charSet="0" '
            'pitchAndFamily="34"/><text:fontExt effect="NOEFFECT" underline="0" strikeout="0" size="20pt" '
            'orgSize="20pt" textColor="#000000" textPrintColorNumber="1"/></text:ptFontInfo>'
            f'<text:dateTimeStyle mode="DATE" format="{fmt}" horizontalAlignment="CENTER" verticalAlignment="CENTER" '
            f'fixedFrame="{fixed}" aspectNormal="true" charSpace="0" orgSize="20pt" atPrint="true" vertical="false" '
            'addtion="true" units="DAYS" addPeriod="0" halfWidthDigits="false"/>'
            '<text:dateAndTime date="2026-01-02" hour="3" minute="4" additionSourceType="0" '
            'additionMergeFieldName=""/></text:datetime>')


def _lbx(path, objects_xml, generator=PTOUCH):
    ns = " ".join(f'xmlns:{k}="{v}"' for k, v in lbx.NAMESPACES.items())
    xml = (f'<?xml version="1.0" encoding="UTF-8"?><pt:document {ns} version="1.11" generator="{generator}">'
           '<pt:body currentSheet="Blatt 1" direction="LTR"><style:sheet name="Blatt 1">'
           '<style:paper media="0" width="68pt" height="2834.4pt" marginLeft="8.4pt" marginTop="5.6pt" '
           'marginRight="8.4pt" marginBottom="5.6pt" orientation="landscape" autoLength="true" format="261"/>'
           f'<pt:objects>{objects_xml}</pt:objects></style:sheet></pt:body></pt:document>')
    with zipfile.ZipFile(path, "w") as zf:
        zf.writestr("label.xml", xml)
    return path


def _xml(label):
    return lbx._label_xml(label)[0]


def _el(xml, path):
    root = ET.fromstring(xml)
    ns = {k: v for k, v in lbx.NAMESPACES.items()}
    return root.find(f".//{path}", ns)


class FormatRealTest(unittest.TestCase):
    def setUp(self):
        self._td = tempfile.TemporaryDirectory()
        self.dir = Path(self._td.name)

    def tearDown(self):
        self._td.cleanup()

    def load(self, objects_xml, generator=PTOUCH):
        return lbx.load(_lbx(self.dir / "in.lbx", objects_xml, generator))

    def roundtrip(self, label):
        p = self.dir / "out.lbx"
        lbx.save(label, p)
        with zipfile.ZipFile(p) as zf:
            xml = zf.read("label.xml").decode()
        return xml, lbx.load(p)

    # ---- Formen
    def test_rect_ellipse_reads_as_ellipse(self):
        lb = self.load(_rect("ELLIPSE") + _rect("RECTANGLE"))
        self.assertEqual(lb.raw_objects, [])
        self.assertEqual([(o.kind, o.shape) for o in lb.objects], [("shape", "ellipse"), ("shape", "rect")])
        self.assertEqual(lb.objects[0].line_width, 0.5)
        self.assertFalse(lb.objects[0].box.locked)
        self.assertIsNone(lb.objects[0].box.lock_raw)      # lock="2" ist der Standard für Formen

    def test_writer_emits_rect_ellipse(self):
        lb = Label(tape_mm=24, objects=[ShapeObject(Box(10, 10, 30, 20), shape="ellipse")])
        xml = _xml(lb)
        self.assertNotIn("draw:ellipse", xml)
        rs = _el(xml, "draw:rect/draw:rectStyle")
        self.assertEqual(rs.get("shape"), "ELLIPSE")
        self.assertEqual(rs.get("roundnessX"), "0.1pt")
        pen = _el(xml, "draw:rect/pt:objectStyle/pt:pen")
        self.assertEqual(pen.get("style"), "INSIDEFRAME")
        self.assertEqual(_el(xml, "draw:rect/pt:objectStyle/pt:expanded").get("lock"), "2")

    def test_old_draw_ellipse_still_reads(self):
        old = (f'<draw:ellipse>{_style(pen="SOLID", lock="0")}<draw:ellipseStyle/></draw:ellipse>')
        lb = self.load(old, generator="Etikettor 0.4.0")
        self.assertEqual([(o.kind, o.shape) for o in lb.objects], [("shape", "ellipse")])
        xml, back = self.roundtrip(lb)
        self.assertIn('shape="ELLIPSE"', xml)
        self.assertEqual(back.objects[0].shape, "ellipse")
        self.assertEqual(back.objects[0].box, lb.objects[0].box)

    def test_frame_simple(self):
        fr = (f'<draw:frame>{_style(name="Frame1")}'
              '<draw:frameStyle category="SIMPLE" style="0" stretchCenter="true"/></draw:frame>')
        lb = self.load(fr)
        self.assertIsInstance(lb.objects[0], FrameObject)
        self.assertEqual(lb.objects[0].style, "plain")
        xml, back = self.roundtrip(lb)
        fs = _el(xml, "draw:frame/draw:frameStyle")
        self.assertEqual((fs.get("category"), fs.get("style"), fs.get("stretchCenter")), ("SIMPLE", "0", "true"))
        self.assertEqual(back.objects[0].box, lb.objects[0].box)
        # anderer Rahmenstil bleibt roh erhalten
        lb2 = self.load(fr.replace('style="0"', 'style="7"'))
        self.assertEqual(lb2.objects, [])
        self.assertEqual(len(lb2.raw_objects), 1)

    # ---- Barcodes
    def test_ecc_percent_mapping_both_ways(self):
        for level, pct in (("L", "7%"), ("M", "15%"), ("Q", "25%"), ("H", "30%")):
            with self.subTest(level=level):
                lb = self.load(_barcode("QRCODE", "https://example.org", ecc=pct))
                self.assertEqual(lb.objects[0].error_correction, level)
                fresh = Label(tape_mm=24, objects=[BarcodeObject(Box(10, 10, 40, 40), data="x",
                                                                 error_correction=level)])
                self.assertEqual(_el(_xml(fresh), "barcode:barcode/barcode:qrcodeStyle").get("eccLevel"), pct)

    def test_unknown_ecc_round_trips(self):
        lb = self.load(_barcode("QRCODE", "abc", ecc="99%"))
        self.assertEqual(lb.objects[0].error_correction, "M")
        xml, _back = self.roundtrip(lb)
        self.assertEqual(_el(xml, "barcode:barcode/barcode:qrcodeStyle").get("eccLevel"), "99%")
        lb.objects[0].error_correction = "H"          # geändert -> neuer Wert
        self.assertEqual(_el(_xml(lb), "barcode:barcode/barcode:qrcodeStyle").get("eccLevel"), "30%")

    def test_qr_defaults_like_ptouch(self):
        fresh = Label(tape_mm=24, objects=[BarcodeObject(Box(10, 10, 40, 40), data="x")])
        xml = _xml(fresh)
        bs = _el(xml, "barcode:barcode/barcode:barcodeStyle")
        self.assertEqual((bs.get("lengths"), bs.get("barWidth"), bs.get("checkDigit"),
                          bs.get("humanReadableAlignment")), ("48", "1.2pt", "false", "LEFT"))
        qs = _el(xml, "barcode:barcode/barcode:qrcodeStyle")
        self.assertEqual([qs.get(k) for k in ("model", "eccLevel", "cellSize", "mbcs", "joint", "version")],
                         ["2", "15%", "1.6pt", "auto", "1", "auto"])
        self.assertEqual(_el(xml, "barcode:barcode/pt:objectStyle/pt:pen").get("style"), "INSIDEFRAME")
        self.assertEqual(list(bs.attrib)[:3], ["protocol", "lengths", "zeroFill"])

    def test_qr_human_readable_from_ptouch_ignored(self):
        lb = self.load(_barcode("QRCODE", "abc", ecc="15%", hr="true"))
        self.assertFalse(lb.objects[0].show_text)          # P-touch zeigt bei QR keinen Klartext
        lb2 = self.load(_barcode("QRCODE", "abc", ecc="15%", hr="true"), generator="Etikettor 0.5.0")
        self.assertTrue(lb2.objects[0].show_text)          # eigene Einstellung bleibt

    def test_code128_check_digit(self):
        fresh = Label(tape_mm=24, objects=[I.make_barcode(Label(tape_mm=24), "PT-P700", "code128")])
        bs = _el(_xml(fresh), "barcode:barcode/barcode:barcodeStyle")
        self.assertEqual((bs.get("protocol"), bs.get("checkDigit"), bs.get("barWidth")), ("CODE128", "true", "0.8pt"))
        self.assertIsNone(_el(_xml(fresh), "barcode:barcode/barcode:qrcodeStyle"))
        lb = self.load(_barcode("CODE128", "PT-P700", check="true", lengths="12"))
        o = lb.objects[0]
        self.assertEqual((o.symbology, o.data, o.show_text), ("code128", "PT-P700", True))
        xml, back = self.roundtrip(lb)
        bs = _el(xml, "barcode:barcode/barcode:barcodeStyle")
        self.assertEqual((bs.get("checkDigit"), bs.get("lengths")), ("true", "12"))   # Rohwerte bleiben
        self.assertEqual(back.objects[0].data, "PT-P700")

    def test_symbology_change_drops_old_raw(self):
        lb = self.load(_barcode("CODE128", "PT-P700", check="true"))
        lb.objects[0].symbology = "qr"
        xml = _xml(lb)
        bs = _el(xml, "barcode:barcode/barcode:barcodeStyle")
        self.assertEqual((bs.get("protocol"), bs.get("checkDigit")), ("QRCODE", "false"))
        self.assertIsNotNone(_el(xml, "barcode:barcode/barcode:qrcodeStyle"))

    # ---- Datum/Uhrzeit
    def test_datetime_reads(self):
        lb = self.load(_datetime())
        o = lb.objects[0]
        self.assertIsInstance(o, TextObject)
        self.assertEqual(o.datetime_format, "%d.%m.%Y")
        self.assertEqual(o.font.size, 20)
        self.assertEqual(o.control, "FREE")
        self.assertEqual(o.box.name, "DateTime1")
        self.assertIsNone(o.box.lock_raw)

    def test_datetime_round_trip(self):
        lb = self.load(_datetime())
        xml, back = self.roundtrip(lb)
        ds = _el(xml, "text:datetime/text:dateTimeStyle")
        self.assertEqual((ds.get("mode"), ds.get("format"), ds.get("atPrint"), ds.get("fixedFrame")),
                         ("DATE", "25", "true", "true"))
        da = _el(xml, "text:datetime/text:dateAndTime")
        self.assertEqual((da.get("date"), da.get("hour"), da.get("minute")), ("2026-01-02", "3", "4"))
        self.assertEqual(_el(xml, "text:datetime/pt:objectStyle/pt:pen").get("style"), "NULL")
        self.assertEqual(_el(xml, "text:datetime/text:ptFontInfo/text:fontExt").get("orgSize"), "20pt")
        o, b = lb.objects[0], back.objects[0]
        self.assertEqual((b.datetime_format, b.box, b.font, b.control), (o.datetime_format, o.box, o.font, o.control))

    def test_datetime_unknown_format_kept(self):
        lb = self.load(_datetime(fmt="7"))
        self.assertEqual(lb.objects[0].datetime_format, "%d.%m.%Y")      # Ersatzanzeige
        xml, _back = self.roundtrip(lb)
        self.assertEqual(_el(xml, "text:datetime/text:dateTimeStyle").get("format"), "7")

    def test_new_datetime_written_as_ptouch_object(self):
        lb = Label(tape_mm=12)
        lb.objects.append(I.make_datetime(lb))
        xml = _xml(lb)
        self.assertIsNotNone(_el(xml, "text:datetime"))
        self.assertIsNone(_el(xml, "text:text"))
        self.assertEqual(_el(xml, "text:datetime/text:dateTimeStyle").get("format"), "25")
        self.assertEqual(_el(xml, "text:datetime/pt:objectStyle/pt:expanded").get("lock"), "2")

    def test_datetime_without_ptouch_code_falls_back_to_text(self):
        lb = Label(tape_mm=12)
        o = I.make_datetime(lb, "%Y-%m-%d %H:%M")
        lb.objects.append(o)
        xml = _xml(lb)
        self.assertIsNone(_el(xml, "text:datetime"))
        self.assertIsNotNone(_el(xml, "text:text"))


def _summary(o):
    b = o.box
    out = [o.kind, round(b.x, 2), round(b.y, 2), round(b.width, 2), round(b.height, 2), b.angle, b.name]
    if isinstance(o, TextObject):
        out += [o.datetime_format, o.text if not o.datetime_format else None]
    elif isinstance(o, ShapeObject):
        out += [o.shape, o.line_width, o.filled]
    elif isinstance(o, FrameObject):
        out += [o.style, o.line_width]
    elif isinstance(o, BarcodeObject):
        out += [o.symbology, o.data, o.error_correction]
    return out


REF_DIR = os.environ.get("ETIKETTOR_REFERENCE_DIR")


@unittest.skipUnless(REF_DIR, "ETIKETTOR_REFERENCE_DIR nicht gesetzt")
class ReferenceFilesTest(unittest.TestCase):
    def test_reference_round_trip(self):
        files = sorted(Path(REF_DIR).glob("*.lbx"))
        self.assertTrue(files, f"keine .lbx in {REF_DIR}")
        with tempfile.TemporaryDirectory() as td:
            for f in files:
                with self.subTest(file=f.name):
                    a = lbx.load(f)
                    p = Path(td) / "rt.lbx"
                    lbx.save(a, p)
                    b = lbx.load(p)
                    self.assertEqual([_summary(o) for o in a.objects], [_summary(o) for o in b.objects])
                    self.assertEqual(len(a.raw_objects), len(b.raw_objects))
                    self.assertEqual((a.tape_mm, a.length), (b.tape_mm, b.length))


if __name__ == "__main__":
    unittest.main()
