# SPDX-License-Identifier: GPL-3.0-or-later
"""Synthetic .lbx files that reproduce the *structure* written by P-touch Editor 6 (element order, attribute sets,
float noise like 76.60000000000001pt, stringItem runs, clip-art symbols, 32-bit BMP images).

The content is neutral test data only ("Host: example", 192.0.2.10 from the documentation range).

    write_two_texts(path)       12 mm, fixed length, two text objects with a bold first line (revision 27)
    write_clipart_image(path)   24 mm, automatic length: text, two clip-art symbols ("Büro", electrical),
                                an emoji text in "Segoe UI Emoji" and a 32-bit BMP image
"""
from __future__ import annotations

import struct
import zipfile
from pathlib import Path

from PIL import Image, ImageDraw

NS = ('xmlns:pt="http://schemas.brother.info/ptouch/2007/lbx/main" '
      'xmlns:style="http://schemas.brother.info/ptouch/2007/lbx/style" '
      'xmlns:text="http://schemas.brother.info/ptouch/2007/lbx/text" '
      'xmlns:draw="http://schemas.brother.info/ptouch/2007/lbx/draw" '
      'xmlns:image="http://schemas.brother.info/ptouch/2007/lbx/image" '
      'xmlns:barcode="http://schemas.brother.info/ptouch/2007/lbx/barcode" '
      'xmlns:database="http://schemas.brother.info/ptouch/2007/lbx/database" '
      'xmlns:table="http://schemas.brother.info/ptouch/2007/lbx/table" '
      'xmlns:cable="http://schemas.brother.info/ptouch/2007/lbx/cable"')
GEN = 'version="1.11" generator="P-touch Editor 6.13.0.0 Windows"'


def _paper(width, height, m_across, fmt, auto):
    return (f'<style:paper media="0" width="{width}" height="{height}" marginLeft="{m_across}" marginTop="5.6pt" '
            f'marginRight="{m_across}" marginBottom="5.6pt" orientation="landscape" autoLength="{auto}" '
            'monochromeDisplay="true" printColorDisplay="false" printColorsID="0" paperColor="#FEFEFF" '
            f'paperInk="#000000" split="1" format="{fmt}" backgroundTheme="0" printerID="26416" '
            'printerName="Brother PT-P700"/><style:cutLine regularCut="0pt" freeCut=""/>')


def _background(x, y, w, h):
    return (f'<style:backGround x="{x}" y="{y}" width="{w}" height="{h}" brushStyle="NULL" brushId="0" '
            'userPattern="NONE" userPatternId="0" color="#000000" printColorNumber="1" backColor="#FFFFFF" '
            'backPrintColorNumber="0"/>')


def _style(x, y, w, h, name, oid, lock):
    return (f'<pt:objectStyle x="{x}" y="{y}" width="{w}" height="{h}" backColor="#FFFFFF" backPrintColorNumber="0" '
            'ropMode="COPYPEN" angle="0" anchor="TOPLEFT" flip="NONE"><pt:pen style="NULL" widthX="0.5pt" '
            'widthY="0.5pt" color="#000000" printColorNumber="1"/><pt:brush style="NULL" color="#000000" '
            f'printColorNumber="1" id="0"/><pt:expanded objectName="{name}" objectID="{oid}" ID="0" lock="{lock}" '
            'templateMergeTarget="LABELLIST" templateMergeType="NONE" templateMergeID="0" '
            'allowOutOfBoundsTransfer="false" linkStatus="NONE" linkID="0"/></pt:objectStyle>')


def _font(name="Helsinki", weight=400, size="11pt"):
    return (f'<text:ptFontInfo><text:logFont name="{name}" width="0" italic="false" weight="{weight}" charSet="0" '
            f'pitchAndFamily="34"/><text:fontExt effect="NOEFFECT" underline="0" strikeout="0" size="{size}" '
            'orgSize="28.8pt" textColor="#000000" textPrintColorNumber="1"/></text:ptFontInfo>')


def _text(style, data, items, font_name="Helsinki", size="11pt", control="FREE", h="CENTER", v="CENTER"):
    """items: list of (charLen, weight)."""
    return ('<text:text>' + style + _font(font_name, 400, size)
            + f'<text:textControl control="{control}" clipFrame="false" aspectNormal="true" shrink="true" '
            'autoLF="false" avoidImage="false"/>'
            f'<text:textAlign horizontalAlignment="{h}" verticalAlignment="{v}" inLineAlignment="BASELINE"/>'
            '<text:textStyle vertical="false" nullBlock="false" charSpace="0" lineSpace="0" orgPoint="11pt" '
            'combinedChars="false"/><text:transferSettings editOnPrintFormat="" editOnPrintOrder="0"/>'
            f'<pt:data>{data}</pt:data>'
            + "".join(f'<text:stringItem charLen="{n}">{_font(font_name, w, size)}</text:stringItem>' for n, w in items)
            + '</text:text>')


def _clipart(style, codepoint, category, cat_id):
    return ('<image:clipart>' + style
            + f'<image:clipartStyle originalName="FONT,PTC Dingbats3,{codepoint},1" alignInText="NONE">'
            f'<image:category categoryId="{cat_id}" categoryName="{category}"/></image:clipartStyle></image:clipart>')


def _image(style, x, y, w, h, px_w, px_h):
    return ('<image:image>' + style
            + '<image:imageStyle originalName="arrow.png" alignInText="NONE" firstMerge="true" IpName="" '
            'fileName="Object0.bmp"><image:transparent flag="false" color="#FFFFFF"/>'
            '<image:trimming flag="false" shape="RECTANGLE" trimOrgX="0pt" trimOrgY="0pt" '
            f'trimOrgWidth="{px_w / 10}pt" trimOrgHeight="{px_h / 10}pt"/>'
            f'<image:orgPos x="{x}" y="{y}" width="{w}" height="{h}"/>'
            '<image:effect effect="NONE" brightness="50" contrast="50" photoIndex="4"/>'
            '<image:mono operationKind="BINARY" reverse="0" ditherKind="MESH" threshold="128" gamma="100" '
            'ditherEdge="0" rgbconvProportionRed="30" rgbconvProportionGreen="59" rgbconvProportionBlue="11" '
            'rgbconvProportionReversed="0"/></image:imageStyle></image:image>')


def _doc(paper, background, objects):
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            f'<pt:document {NS} {GEN}><pt:body currentSheet="Blatt 1" direction="LTR"><style:sheet name="Blatt 1">'
            + paper + background + '<pt:objects>' + "".join(objects) + '</pt:objects></style:sheet></pt:body>'
            '</pt:document>')


def _prop(revision):
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<meta:properties '
            'xmlns:meta="http://schemas.brother.info/ptouch/2007/lbx/meta" '
            'xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:dcterms="http://purl.org/dc/terms/">'
            '<meta:appName>P-touch Editor 6.13.0.0 Windows</meta:appName><dc:title></dc:title><dc:subject></dc:subject>'
            '<dc:creator></dc:creator><meta:keyword></meta:keyword><dc:description></dc:description>'
            '<meta:template></meta:template><dcterms:created>2026-01-01T10:00:00Z</dcterms:created>'
            '<dcterms:modified>2026-01-01T10:30:00Z</dcterms:modified><meta:lastPrinted>2026-01-01T10:15:00Z'
            '</meta:lastPrinted><meta:modifiedBy></meta:modifiedBy>'
            f'<meta:revision>{revision}</meta:revision><meta:editTime>10</meta:editTime><meta:numPages>1'
            '</meta:numPages><meta:numWords>0</meta:numWords><meta:numChars>0</meta:numChars>'
            '<meta:security>0</meta:security><meta:transferScript></meta:transferScript></meta:properties>')


def _bmp32(img: Image.Image) -> bytes:
    """32-bit BI_RGB BMP, bottom-up, 4th byte = alpha (as P-touch Editor writes it)."""
    img = img.convert("RGBA")
    w, h = img.size
    rows = []
    px = img.load()
    for y in range(h - 1, -1, -1):
        rows.append(b"".join(bytes((px[x, y][2], px[x, y][1], px[x, y][0], px[x, y][3])) for x in range(w)))
    data = b"".join(rows)
    header = struct.pack("<IiiHHIIiiII", 40, w, h, 1, 32, 0, len(data), 3780, 3780, 0, 0)
    return b"BM" + struct.pack("<IHHI", 14 + 40 + len(data), 0, 0, 54) + header + data


def arrow_image(w: int = 60, h: int = 120) -> Image.Image:
    im = Image.new("RGBA", (w, h), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.rectangle((w // 3, h // 3, 2 * w // 3, h - 4), fill=(0, 0, 0, 255))
    d.polygon([(w // 2, 2), (w - 2, h // 3), (2, h // 3)], fill=(0, 0, 0, 255))
    return im


def write_two_texts(path: Path) -> Path:
    data = "Host: example\n192.0.2.10"           # 13 + 11 characters
    objs = [
        _text(_style("5.6pt", "2.8pt", "76.60000000000001pt", "28pt", "Text1", "1a001", 0), data,
              [(13, 700), (11, 400)]),
        _text(_style("144.6pt", "2.8pt", "76.60000000000002pt", "28pt", "Text2", "1a002", 0), data,
              [(13, 700), (11, 400)]),
    ]
    xml = _doc(_paper("33.6pt", "226.8pt", "2.8pt", "259", "false"),
               _background("5.6pt", "2.8pt", "215.6pt", "28pt"), objs)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("label.xml", xml)
        zf.writestr("prop.xml", _prop(27))
    return path


def write_clipart_image(path: Path) -> Path:
    img = arrow_image()
    objs = [
        _text(_style("15.7pt", "8.4pt", "60.2pt", "51.2pt", "Text2", "4b0c0", 0), "UPS ", [(4, 400)],
              size="39.6pt", control="AUTOLEN", h="LEFT", v="TOP"),
        _clipart(_style("80.9pt", "3.9pt", "24.1pt", "29pt", "Symbol3", "77122", 2), 57856,
                 "Symbole Elektrotechnik", 301),
        _clipart(_style("110.9pt", "8.4pt", "30pt", "30pt", "Symbol5", "77123", 2), 58450, "Büro", 105),
        _text(_style("150pt", "8.4pt", "30pt", "51.2pt", "Icon1", "4b0c1", 0), "🥛", [(2, 400)],
              font_name="Segoe UI Emoji", size="24pt"),
        _text(_style("185pt", "8.4pt", "80pt", "51.2pt", "Text6", "4b0c2", 0), "Milk glass\n🥛",
              [(10, 700), (3, 400)]),
        _image(_style("80.9pt", "33pt", "16.3pt", "24.5pt", "Image7", "4dd3a", 2),
               "80.9pt", "33pt", "16.3pt", "24.5pt", *img.size),
    ]
    xml = _doc(_paper("68pt", "2834.4pt", "8.4pt", "261", "true"),
               _background("5.6pt", "8.4pt", "259.4pt", "51.2pt"), objs)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("label.xml", xml)
        zf.writestr("Object0.bmp", _bmp32(img))
        zf.writestr("prop.xml", _prop(49))
    return path


def make_all(directory: Path) -> list[Path]:
    directory = Path(directory)
    return [write_two_texts(directory / "pt_two_texts.lbx"), write_clipart_image(directory / "pt_clipart_image.lbx")]


if __name__ == "__main__":   # pragma: no cover - manual helper
    import sys
    for p in make_all(Path(sys.argv[1] if len(sys.argv) > 1 else ".")):
        print(p)
