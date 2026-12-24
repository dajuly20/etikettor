# Etikettor

**A Linux label editor for Brother P-touch label printers.** Etikettor opens and saves the `.lbx` files written
by Brother's P-touch Editor, shows an exact 180 dpi print preview and prints through CUPS with the free
`printer-driver-ptouch`.

*Etikettor is an independent project, not affiliated with, sponsored or endorsed by Brother Industries, Ltd.
Brother and P-touch are trademarks of Brother Industries, Ltd., used here only to describe compatibility.*

![Etikettor main window with a 24 mm QR-code label](https://raw.githubusercontent.com/dajuly20/etikettor/main/docs/screenshot.png)

The user interface is available in English and German (more languages welcome, see *Translations*). The window uses a classic
label-editor layout: menus, toolbar, label settings on the left, property tabs on the right, print preview at the
bottom.

## Features

- **Open, edit and save `.lbx` files** (12 mm and 24 mm tape, automatic or fixed length). Objects Etikettor does not
  understand yet (e.g. cable wizards) are kept unchanged when saving.
- **Text:** multi-line, font, size, bold/italic/underline, alignment, "shrink to fit", automatic length,
  per-section formatting (e.g. first line bold) is read, drawn and written back.
- **Symbols:** built-in library of ~300 Unicode/emoji symbols in 10 categories with search, printed in monochrome
  with the bundled Noto Emoji font. Brother clip-art symbols in existing files can be replaced by an equivalent
  symbol on opening (the Brother symbol font itself is not used). Favourites (right-click a symbol) and the last
  16 used symbols are shown at the top of the symbol picker.
- **Images:** insert PNG/JPG/BMP, black-and-white threshold, brightness/contrast.
- **Barcodes:** QR code (with quick helpers for URL and Wi-Fi, error correction L/M/Q/H) and Code 128 (own encoder).
- **Frames, shapes** (rectangle, rounded rectangle, ellipse), **lines** and **date/time** fields.
- Move and resize objects with the mouse (0.5 mm grid), arrow keys, Delete, lock objects.
- **Undo/redo** for every edit (move, resize, text, font, properties, insert, delete, tape, length, margins); a mouse
  drag or a typed word is one step, the menu names the step.
- **Templates:** *File → New from template …* with ready-made labels (cable, host/IP, USB drive, QR link, plain
  text) and your own templates (*File → Save as template …*); sample texts follow the UI language.
- **Tape re-layout:** switching between 12 and 24 mm scales objects and font sizes to the new print area; images,
  QR codes and symbols keep their aspect ratio.
- **Exact print preview** (the very image that goes to the printer, 180 dpi).
- **Print dialog:** copies, auto cut, chain printing, special tape (no cut), mirror printing, large preview and a
  **dry run** that runs the ptouch driver offline without printing.
- **Print rule built in: the tape width must be confirmed before every print.** The "Yes, N mm tape is loaded"
  checkbox starts unchecked and is reset after each print, so a wrong tape is noticed before tape is wasted.
- Desktop integration via `etikettor --install-desktop` (pipx/pip) or `install.sh` (source folder): menu entry,
  icon, `.lbx` double click (no root needed).

## Installation

### With pipx (recommended)

```bash
sudo apt install pipx cups printer-driver-ptouch fonts-liberation   # printer driver and fonts from the distribution
pipx install etikettor
etikettor --install-desktop       # optional: menu entry, icon and .lbx double click (current user, no sudo)
```

`pipx` installs Etikettor with its Python dependencies (PyQt5, Pillow, qrcode) into its own environment and puts
the command `etikettor` into `~/.local/bin`. `etikettor --uninstall-desktop` removes the menu entry again,
`pipx upgrade etikettor` updates, `pipx uninstall etikettor` removes the program. `pip install etikettor` in a
virtual environment works the same way. A second command, `etikettor-printerstatus`, asks the printer which tape
is loaded (see *Reading the loaded tape*).

PyPI: <https://pypi.org/project/etikettor/>. For the MCP server, install the optional extra:
`pipx install "etikettor[mcp]"` (see *MCP server*).

### As Flatpak

Each GitHub release has a single-file Flatpak, `etikettor-<version>.flatpak` (with a `.sha256` checksum):

```bash
sudo apt install cups printer-driver-ptouch          # the printer driver stays on the host system
flatpak install --user etikettor-0.6.0.flatpak       # fetches the KDE runtime from Flathub if needed
flatpak run io.github.dajuly20.Etikettor
```

Etikettor itself is not published on Flathub; updates come as a new file with each release. The Flatpak prints
through the host's CUPS queue (`printer-driver-ptouch` must be installed on the host) and opens and saves files
through the file chooser portal. Asking the printer which tape is loaded needs access to the USB device, which the
Flatpak does not have by default; allow it once with
`flatpak override --user --device=all io.github.dajuly20.Etikettor`. Building the Flatpak yourself:
see `packaging/flatpak/README.md`.

### From source

Clone the repository and start `python3 etikettor.py` with the distribution packages below; `bash install.sh` adds
the menu entry (see *Menu entry and file association*). `pip install .` in the source folder builds and installs
the same package as on PyPI.

### Requirements

- Python 3.10 or newer (developed with 3.12)
- PyQt5, Pillow, qrcode
- CUPS and `printer-driver-ptouch` (for printing)
- Fonts: Liberation Sans (or DejaVu Sans); Noto Emoji is bundled. Noto Color Emoji is used as an optional fallback
  for emoji the monochrome font lacks.

Debian / Ubuntu:

```bash
sudo apt install python3 python3-pyqt5 python3-pil python3-qrcode cups printer-driver-ptouch \
                 fonts-liberation fonts-noto-color-emoji
```

Optional for the QR decode test: `python3-opencv`.

Set up a CUPS queue for the printer (the default queue name is `PT-P700`; any queue can be chosen in the print
dialog), for example with the system printer settings or:

```bash
sudo lpadmin -p PT-P700 -E -v <device-uri> -m ptouch:0/ppd/ptouch-driver/Brother-PT-P700-ptouch-pt.ppd
```

(`lpinfo -v` lists the device URIs.)

## Usage

```bash
etikettor                                            # installed with pipx/pip: new 12 mm label
etikettor label.lbx                                  # open a file
python3 etikettor.py                                 # from the source folder: new 12 mm label
python3 etikettor.py samples/qr-example-24mm.lbx     # open a file
python3 -m etikettor samples/cable-desk-left.lbx     # same, as a module
```

The `samples/` folder contains synthetic example labels (generated by `tools/make_samples.py`).

### Templates

*File → New from template …* (Ctrl+Shift+N) shows a library of ready-made labels: cable (12 mm), host/IP (12 mm),
USB drive (24 mm), QR link (24 mm) and plain text (12/24 mm). Pick one, fill in its fields (name, IP address, link …)
and check the live preview; *Create* opens the result as a new, unsaved label.

*File → Save as template …* saves the current label to your template folder
(`~/.local/share/etikettor/templates`, override with `ETIKETTOR_TEMPLATE_DIR`); every text and barcode object of a
saved template becomes a field. The built-in templates live in `etikettor/templates/` and are generated by
`tools/make_templates.py` (fields and titles in `templates/index.json`).

### Batch printing

*File → Batch print from CSV …* (also under *Database*) prints one label per row of a CSV file, using the label
in the editor as the template. The header row names objects of the label (the object name is shown in the *More*
tab): a text object gets the cell as its text, a barcode/QR object as its data; auto-length texts are re-measured
per row. An optional column `copies` sets the copies of each row. Columns without a matching object are shown as a
warning and ignored. The CSV may use `,` `;` or tab as delimiter, UTF-8 with or without BOM; quoted cells may contain
line breaks. The dialog shows the rows with a check box each (select all/none), the column mapping and a preview of
the current row; *Print selected …* opens the normal print dialog (tape width must be confirmed, dry run available).
Each row is sent as its own CUPS job (labels of a batch usually differ in length); *Chain printing* avoids the feed
and cut after every job.

From the command line (example data: `samples/batch-qr-links.csv` for the built-in QR link template):

```bash
python3 -m etikettor --batch etikettor/templates/qr-link-24mm.lbx samples/batch-qr-links.csv --preview out/
python3 -m etikettor --batch etikettor/templates/qr-link-24mm.lbx samples/batch-qr-links.csv --print --dry-run
python3 -m etikettor --batch template.lbx data.csv --print --tape 24 [--queue PT-P700] [--chain]
```

`--preview` writes one PNG per row (`001-<first column>.png`, …). Real printing (`--print` without `--dry-run`)
is refused unless `--tape 12|24` confirms the loaded tape and matches the template. Tests: `tests/test_batch.py`.

### Command line

Subcommands work without the editor window (no display needed). `python3 -m etikettor COMMAND --help` shows all
options; texts are English. Exit codes: 0 ok, 1 error, 2 usage error, 3 print refused.

```bash
# new label: [image] [QR] [emoji] [text lines] [Code 128], left to right, automatic length
python3 -m etikettor new --tape 12 --emoji 🔌 --text "Desk left" -o desk.lbx --preview desk.png
python3 -m etikettor new --tape 24 --emoji plug --text "Server rack" --text "192.0.2.10" \
                         --qr https://example.org -o rack.lbx
python3 -m etikettor new --tape 12 --text "Box 7" --code128 ABC-123 --length 80 --align center -o box.lbx

python3 -m etikettor template list                     # built-in and own templates with their fields
python3 -m etikettor template show qr-link-24mm
python3 -m etikettor template fill qr-link-24mm --set Link=https://example.org --set Caption="Scan me" \
                                   -o qr.lbx --preview qr.png

python3 -m etikettor preview desk.lbx -o desk.png --scale 3     # exact print image, enlarged for viewing
python3 -m etikettor info desk.lbx [--json]                       # tape, length, objects
python3 -m etikettor print desk.lbx --tape 12 --dry-run           # shows the lp command, runs the driver offline
python3 -m etikettor print desk.lbx --tape 12 [--queue Q] [--copies N] [--no-cut]
python3 -m etikettor status [--json]                              # loaded tape (USB status, never prints)
python3 -m etikettor symbols search plug
python3 -m etikettor config list | get KEY | set KEY VALUE | unset KEY
```

Layout of `new`: every object is as high as the print area. Several `--text` give several lines (`\n` inside a
text also starts a new line); the font size fills the tape height unless `--size` is given. With one text line the
emoji is put in front of the text ("🔌 Desk left", like the built-in templates); with several lines it becomes its
own symbol. `--emoji` also takes a word that is looked up in the symbol library. `--length` fixes the length; the
text box then takes the free space, so `--align` has an effect.

**Print rule:** `print` needs `--tape 12|24` every time, also for `--dry-run`, and it must match the label. For a
real print the printer is asked which tape is loaded (if it can be asked); another tape (or none) refuses the print.
`new` and `template fill` never print; preview is the default. Queue and auto cut default to the settings
(Preferences / `etikettor config`). Without a subcommand, `etikettor [file.lbx]` and `--batch` work as before.

### Preferences

*Edit → Preferences …* (Ctrl+,) holds the settings shared by the editor, the command line and the MCP server
(stored with QSettings in `~/.config/etikettor/etikettor.conf`; `etikettor config list` shows the same values):

| Setting | Key | Default |
|---|---|---|
| Language (General) | `ui/language` | system |
| Default printer queue | `print/default_queue` | `PT-P700` |
| Auto cut between labels | `print/auto_cut` | on |
| Printer device for the tape check | `printer/device` | auto-detect (`ETIKETTOR_PRINTER_DEV` wins) |
| Allow printing via MCP | `mcp/allow_print` | **off** (`ETIKETTOR_MCP_ALLOW_PRINT=1/0` wins) |
| MCP output folder | `mcp/output_dir` | documents folder/`Etikettor` (`ETIKETTOR_MCP_DIR` wins) |

The MCP section also shows the command to register the server with Claude Code.

### MCP server

`etikettor/mcp_server.py` lets AI assistants that speak the Model Context Protocol (Claude Code, Claude Desktop, …)
create and preview labels, and print them if you allow it. It uses the official MCP Python SDK, an optional
dependency: `pip install "etikettor[mcp]"` (or `pip install mcp`). Start (stdio): `python3 -m etikettor.mcp_server`.
Note: what the server returns (label texts, preview images, printer status) is sent to the AI assistant and thus to
its provider; don't put confidential data on labels you create this way.

```bash
claude mcp add etikettor -- python3 -m etikettor.mcp_server
```

Claude Desktop (`claude_desktop_config.json`; add `"env": {"PYTHONPATH": "/path/to/etikettor"}` if Etikettor is
not installed as a package):

```json
{"mcpServers": {"etikettor": {"command": "python3", "args": ["-m", "etikettor.mcp_server"]}}}
```

| Tool | What it does |
|---|---|
| `create_label(tape_mm, text_lines, emoji?, qr?, code128?, path?, …)` | same layout as `etikettor new`; saves `.lbx` + `.png`, returns path, summary, current printer tape and the preview image |
| `list_templates()`, `fill_template(name, fields, path?)` | templates with their fields; filled label + preview image |
| `preview_label(path)` | PNG of the exact print image |
| `label_info(path)` | tape, length, objects |
| `search_symbols(query)` | emoji/symbol lookup |
| `printer_status(queue?)` | loaded tape width, media type, colours, errors, whether the device is accessible |
| `print_label(path, confirm_tape_mm, queue?, copies?, dry_run=true)` | dry run by default; real print only under the rules below |

Safety rules:

- **Writing** only inside the output folder (see Preferences); relative paths are relative to it, paths outside it
  are refused, existing files are only replaced with `overwrite=true`. **Reading**: `.lbx` files in that folder or
  any absolute path to a `.lbx` file.
- **Printing** needs all of: *Allow printing via MCP* switched on (off by default; `ETIKETTOR_MCP_ALLOW_PRINT=1`
  or `0` overrides the setting for headless setups), `dry_run=false`, `confirm_tape_mm` equal to the label's tape
  width, and, if the printer status can be read, the loaded tape equal to the label's tape. The tool description
  tells the assistant to show you the preview and get your explicit OK and tape width first.
- `create_label`, `fill_template` and `print_label` report the tape the printer has loaded, with a warning if it
  differs from the label. The printer is never asked while CUPS has a job on the queue.

### Keyboard shortcuts

| Keys | Action |
|---|---|
| Ctrl+N | New label (asks for the tape width) |
| Ctrl+Shift+N | New from template … |
| Ctrl+O | Open … |
| Ctrl+S / Ctrl+Shift+S | Save / Save as … |
| Ctrl+P | Print … |
| Ctrl+, | Preferences … |
| Ctrl+Q | Quit |
| Ctrl+Z | Undo |
| Ctrl+Y or Ctrl+Shift+Z | Redo |
| Ctrl+A | Select all |
| Delete / Backspace | Delete the selected objects |
| Arrow keys | Move the selection by 0.5 pt (with Shift or the grid on: 0.5 mm) |
| Ctrl+B / Ctrl+I / Ctrl+U | Bold / italic / underline |
| Ctrl+0 / Ctrl+1 | Zoom to fit / actual size (100 %) |
| Ctrl++ / Ctrl+- , Ctrl+mouse wheel | Zoom in / out |

### Reading the loaded tape

*Check tape* in the left *Label* panel asks the printer over USB which tape is loaded (PT-P700 class printers,
USB printer device `/dev/usb/lp*`). The answer appears in the status bar, e.g. "PT-P700: 12 mm tape loaded", and
you still confirm the tape yourself. The print dialog then shows "Printer reports 12 mm" next to the confirmation
checkbox (the checkbox is never ticked for you); if the printer reports a different width than the label, a warning
is shown and *Print* stays disabled until the tape or label is changed (*Ask printer* asks again).

Only a status request is sent (invalidate, `ESC @`, `ESC i S`; layout from Brother's public raster command
reference), never print data. While CUPS has a job on the queue (`lpstat -o <queue>`), the printer is not asked.
Without a printer or without permission everything works as before (manual confirmation only).

One-time setup: the device belongs to the group `lp`, so add your user to it and log out and in again:

```bash
sudo usermod -aG lp $USER        # then log out and in again
python3 -m etikettor.printerstatus --list       # detected P-touch devices
python3 -m etikettor.printerstatus --queue PT-P700        # print the parsed status (never prints a label)
python3 -m etikettor.printerstatus --dev /dev/usb/lp0     # explicit device (or ETIKETTOR_PRINTER_DEV)
```

The device is found via its IEEE-1284 ID (`/sys/class/usbmisc/lp*/device/ieee1284_id`). While CUPS prints through
its USB backend the device may briefly disappear; just ask again after the job.

### Menu entry and file association

```bash
etikettor --install-desktop   # installed with pipx/pip: icon, menu entry "Etikettor" (Office), *.lbx type
etikettor --uninstall-desktop # remove exactly these files again
bash install.sh               # the same from the source folder (current user only, no sudo)
bash install.sh --uninstall   # remove exactly these files again
xdg-mime default etikettor.desktop application/x-ptouch-lbx    # optional: default app for .lbx
```

Both write the same files to `~/.local/share` (`$XDG_DATA_HOME`); the menu entry starts the installed `etikettor`
command or `etikettor.py` in the source folder.

Icon sources are in `assets/src/`; `assets/build-icons.sh` rebuilds the PNGs.

### Tests

All tests run without a display and never print:

```bash
python3 tests/test_lbx.py
QT_QPA_PLATFORM=offscreen python3 -m unittest discover -s tests
QT_QPA_PLATFORM=offscreen python3 tests/test_editor_smoke.py
```

`tests/test_mcp_server.py` is skipped unless the MCP SDK is installed (`pip install mcp`).

Screenshots and preview images produced by the tests go to a temporary folder (override with `ETIKETTOR_SHOTS`,
`ETIKETTOR_PANEL_SHOTS`, `ETIKETTOR_SYMBOL_SHOTS`, `ETIKETTOR_PREVIEW_DIR`). `tools/make_screenshot.py` renders
`docs/screenshot.png`.

### Project layout

| Path | Content |
|---|---|
| `etikettor/model.py` | data model (Label, TextObject, ImageObject, ClipartObject, BarcodeObject, …) |
| `etikettor/lbx.py` | read and write `.lbx` |
| `etikettor/render.py` | print image (180 dpi), PDF, printing via CUPS (`print_label`, with `dry_run`) |
| `etikettor/printerstatus.py` | ask the printer for the loaded tape (USB status request, no Qt; also a CLI) |
| `etikettor/emoji.py` | emoji font lookup and glyph helpers |
| `etikettor/editor.py`, `panels.py`, `symbolpanel.py`, `barcodedialog.py`, `printdialog.py` | PyQt5 user interface |
| `etikettor/symbols.py`, `inserts.py` | symbol library, factories for new objects |
| `etikettor/fonts/` | bundled Noto Emoji (SIL OFL 1.1) |
| `etikettor/templatedialog.py`, `etikettor/templates/` | "New from template" dialog, built-in templates (`tools/make_templates.py`) |
| `etikettor/batch.py`, `batchdialog.py` | batch printing from CSV (core + command line, dialog) |
| `etikettor/resources.py`, `desktop.py` | data file lookup (source tree and installed wheel), `--install-desktop` |
| `pyproject.toml`, `.github/workflows/` | PyPI package, CI tests, release upload (see `docs/RELEASING.md`) |
| `etikettor/cli.py`, `compose.py` | command line subcommands; headless layout engine, info, print rule |
| `etikettor/mcp_server.py` | MCP server (optional dependency `mcp`) |
| `etikettor/settings.py`, `settingsdialog.py` | shared settings (QSettings), Preferences dialog |
| `tests/` | test suites; `tests/ptouch_fixture.py` builds synthetic files in P-touch Editor's structure |

## Translations

Source strings are English; translations are plain gettext `.po` files in `etikettor/locale/<lang>/` that are read
at start-up (no compile step). All `.po` files of one language are merged, so they can be split per module.

- **Language used:** `ETIKETTOR_LANG` environment variable → *View → Language* (saved, applies after restart) →
  system locale (`LANGUAGE`, `LC_ALL`, `LC_MESSAGES`, `LANG`) → English.
- **Add a language:** copy `etikettor/locale/etikettor.pot` to `etikettor/locale/<lang>/etikettor.po`, fill in the
  `msgstr` lines (any text editor or Poedit), done – the language appears in *View → Language*.
- **After code changes:** `python3 tools/i18n_extract.py` regenerates the template (needs GNU `xgettext`);
  `python3 tools/i18n_extract.py --check` lists missing translations per language, `--orphans` lists stale
  entries whose msgid is no longer in the code.
- **In code:** wrap UI text as `_("Print")`; placeholders with `.format()`: `_("{n} objects").format(n=3)`;
  module-level constants with `N_()` and translate on display. Label content and file data are never translated.

## Tested hardware

- Brother **PT-P700** with 12 mm TZe tape (real prints match the preview). 24 mm output was verified with the
  driver's dry run. Other P-touch models supported by `printer-driver-ptouch` may work but are untested.
- Compatibility of saved files was checked by opening them in Brother's software: tape width, layout and preview
  match (emoji text is the exception, see limitations).

## The `.lbx` format

Derived from label files created by the authors (interoperability). An `.lbx` file is a **ZIP** archive containing:

| File | Content |
|---|---|
| `label.xml` | the label (paper, objects) |
| `prop.xml` | metadata (Dublin Core: title, created, modified, last printed, revision) |
| `Object0.bmp`, `Object1.bmp` … | embedded images as 32-bit BMP (original size) |

### label.xml structure

```
pt:document  version="1.11" generator="P-touch Editor 6.13.0.0 Windows"
└─ pt:body currentSheet="…" direction="LTR"
   └─ style:sheet name="…"
      ├─ style:paper      tape, length, margins, printer
      ├─ style:cutLine
      ├─ style:backGround printable area (x, y, width, height)
      └─ pt:objects       text:text | text:datetime | image:image | image:clipart | draw:frame | draw:rect
                          | draw:poly | barcode:barcode | cable:cable …
```

Namespaces: `http://schemas.brother.info/ptouch/2007/lbx/<name>` with `main` (prefix `pt`), `style`, `text`,
`draw`, `image`, `barcode`, `database`, `table`, `cable`; in `prop.xml` `meta`, `dc`, `dcterms`.

**Units:** all lengths are text with a `pt` suffix (1/72 inch), including float noise such as
`76.60000000000001pt`.

### style:paper (tape)

| Attribute | Meaning | Values seen |
|---|---|---|
| `format` | tape type, like the Windows driver's paper form | `259` = 12 mm TZe, `261` = 24 mm TZe; other values for other media |
| `width` | **tape width** (across) | 12 mm = `33.6pt`, 24 mm = `68pt` |
| `height` | **label length** (along) | fixed e.g. `226.8pt` (80 mm); with `autoLength="true"` the placeholder `2834.4pt` (1 m) |
| `autoLength` | length follows the content | `true` / `false` |
| `marginLeft/Right` | margin **across** (top/bottom edge of the tape) | 12 mm `2.8pt`, 24 mm `8.4pt` |
| `marginTop/Bottom` | margin **along** (leading/trailing feed) | `5.6pt` (≈2 mm) |
| `orientation` | `landscape` for horizontal labels | |
| `printerName`, `printerID` | last printer used | e.g. "Brother PT-P700", 26416 |
| `media`, `split`, `paperColor`, `paperInk`, `monochromeDisplay` … | display/colour | `0`, `1`, `#FFFFFF`, `#000000`, `true` |

`style:backGround` gives the printable area in the **object coordinate system**: `x = marginTop`, `y = marginLeft`,
`width = length − 2·marginTop`, `height = tape width − 2·marginLeft` (12 mm: 28 pt usable across).
With automatic length P-touch Editor measures `style:backGround` from the actual content; with a fixed length the
formula above applies.

### Object coordinates

Every object has `pt:objectStyle x y width height angle anchor flip`. **x runs along the tape, y across** (as the label
is read), origin at the top left of the label including the margin. `angle` is 0 or 270 (rotated),
`anchor="TOPLEFT"`. Inside are `pt:pen` (outline, `style="NULL"` = none), `pt:brush` (fill) and `pt:expanded`
(`objectName` such as `Text1`, `Symbol3`, `Image6`; `objectID`; `lock`). Templates address objects by `objectName`.

- `pt:expanded@objectID` is a 5-digit hex number (from editor 6.13 / document version 1.11; older files use 1.10).
- Images, symbols, frames, shapes and date objects have `lock="2"`, texts and barcodes `lock="0"`.

### text:text

| Element | Important attributes |
|---|---|
| `text:ptFontInfo/text:logFont` | `name` (e.g. `Helsinki`, `Impact`, `Segoe UI Emoji`), `weight` 400/700, `italic` |
| `text:ptFontInfo/text:fontExt` | `size` (e.g. `11pt`), `orgSize`, `underline`, `strikeout`, `effect`, `textColor` |
| `text:textControl` | `control` = `FREE` (fixed frame), `AUTOLEN` (grows with the text) or `LONGTEXTFIXED` (with `autoLF="true"`), `shrink` (shrink text to fit), `autoLF` |
| `text:textAlign` | `horizontalAlignment` / `verticalAlignment` = `LEFT/CENTER/RIGHT`, `TOP/CENTER/BOTTOM` |
| `text:textStyle` | `vertical`, `charSpace`, `lineSpace`, `orgPoint` |
| `pt:data` | the text, line breaks as real `\n`, emoji as UTF-8 |
| `text:stringItem charLen="n"` | **formatting per section**: the next n characters get this `ptFontInfo` (e.g. first line bold 700, second normal 400). The lengths add up to the text length including line breaks |

- `text:stringItem@charLen` counts **UTF-16 code units**: an emoji such as 🥛 counts 2.
- Every text has at least one `stringItem`, even without formatting.
- "Helsinki" is Brother's Helvetica-like font; on Linux Liberation Sans or Noto Sans match it.

### image:image

`image:imageStyle fileName="Object0.bmp" originalName="logo.png"` points to the BMP in the ZIP.
Plus `image:orgPos` (original position), `image:trimming` (crop), `image:transparent`, `image:effect`
(brightness/contrast 0–100) and `image:mono` (conversion to black and white: `operationKind="BINARY"`,
`threshold="128"`, `ditherKind="MESH"`, greyscale weights 30/59/11).

- Images are 32-bit BMPs with a real alpha channel (4th byte), stored bottom-up.
- `image:trimming trimOrgWidth/Height` = pixel size × 0.1 pt.

### image:clipart (editor symbol)

`image:clipartStyle originalName="FONT,PTC Dingbats3,57856,1"` plus `image:category categoryName="…"`.
The symbol is **a character from a Brother font** (font name, code point 57856 = U+E200 in the private use area).
That font belongs to Brother; Etikettor shows such objects as a placeholder and offers to replace them with an
equivalent symbol from its own library (Noto Emoji) or an image.

### Other objects (rare)

- `draw:poly` with `draw:polyStyle shape="LINE"`, `arrowBegin/End` and `draw:polyLinePoints`: lines.
- `cable:cable` with `cable:cableStyle cableType=…` and `table:cells`: cable wizard labels (flag, wrap, patch panel).
  Kept unchanged when saving.
- `database:*`: namespace present, not used.

### Frames, shapes, barcodes, date/time

Verified against files saved by P-touch Editor 6.13 (2026-12). Frames, shapes and barcodes have
`pt:pen style="INSIDEFRAME" widthX/widthY` (line width) inside `pt:objectStyle`.

| Object | Element | Style element |
|---|---|---|
| frame (simple) | `draw:frame` | `draw:frameStyle category="SIMPLE" style="0" stretchCenter="true"` |
| rectangle | `draw:rect` | `draw:rectStyle shape="RECTANGLE" roundnessX="0.1pt" roundnessY="0.1pt"` |
| ellipse | `draw:rect` (not `draw:ellipse`) | `draw:rectStyle shape="ELLIPSE" roundnessX="0.1pt" roundnessY="0.1pt"` |
| QR code | `barcode:barcode` + `pt:data` | `barcode:barcodeStyle protocol="QRCODE" lengths="48" barWidth="1.2pt" humanReadable="true" humanReadableAlignment="LEFT" checkDigit="false" …` + `barcode:qrcodeStyle model="2" eccLevel="15%" cellSize="1.6pt" mbcs="auto" joint="1" version="auto"` |
| Code 128 | `barcode:barcode` + `pt:data` | `barcode:barcodeStyle protocol="CODE128" … barWidth="0.8pt" checkDigit="true"` |
| date | `text:datetime` with `text:ptFontInfo` | `text:dateTimeStyle mode="DATE" format="25" atPrint="true" fixedFrame horizontalAlignment verticalAlignment …` + `text:dateAndTime date="YYYY-MM-DD" hour minute` |

- QR error correction `eccLevel` is a percentage: `7%` = L, `15%` = M (default), `25%` = Q, `30%` = H.
- P-touch writes `humanReadable="true"` for QR codes but shows no text under them; Etikettor ignores it when reading
  P-touch files.
- `format="25"` is P-touch's default date format "* 28.03.2024" (the star means: short date from the regional
  settings, `dd.mm.yyyy` in German); Etikettor maps it to `%d.%m.%Y`. Other format numbers are shown as
  `dd.mm.yyyy` and written back unchanged. `atPrint="true"`: the date of printing is used.
- Attributes Etikettor does not interpret are kept and written back unchanged.
- **Not verified** (no sample yet): rounded rectangle (`shape="ROUNDRECTANGLE"`), Etikettor's rounded frame
  (`category="ROUND"`), filled shapes (`pt:brush style="SOLID"`), other date formats and time objects
  (`mode="TIME"`). Other frame styles, shapes and symbologies are kept unchanged as raw XML.
- Etikettor 0.4 and older wrote ellipses as `draw:ellipse` and dates as plain text; such files still open.

### prop.xml

`meta:appName`, `dc:title`, `dcterms:created`, `dcterms:modified`, `meta:lastPrinted`, `meta:revision`,
`meta:editTime`. When saving, updating `modified` and `revision` is sufficient.

## Docker: headless MCP server

`packaging/docker/` runs the MCP server without a window as an HTTP endpoint (`http://127.0.0.1:8790/mcp`). It
prints through the host's CUPS and can read the loaded tape when the USB printer is passed through:

```bash
docker compose -f packaging/docker/compose.yaml up -d --build
claude mcp add --transport http etikettor http://127.0.0.1:8790/mcp
```

Without Docker: `etikettor-mcp --http 127.0.0.1:8790`. Details, variables and the printer options are in
`packaging/docker/README.md`.

## Known limitations

- Tables, the original's database connection (use *Batch print from CSV* instead), multiple sheets, portrait orientation, cable wizards and colour are not supported
  (buttons exist, "coming in a later version").
- Brother clip-art symbols cannot be drawn (the font belongs to Brother); they appear as a "?" placeholder unless
  replaced.
- Frames, rectangles, ellipses, QR codes, Code 128 and dates follow files saved by P-touch Editor 6.13; rounded
  rectangles, the rounded frame and filled shapes are still unverified, and Code 128 bar widths differ slightly.
  Barcode text is centred (P-touch: left-aligned).
- Lines (`draw:poly`) and rotated objects were built without a real example file.
- Emoji inside text are not shown by Brother's software; with automatic length Etikettor's labels come out
  2–3 mm shorter than P-touch Editor's.

## Trademarks

Trademarks: Brother and P-touch are trademarks of Brother Industries, Ltd. Etikettor is an independent project and is
not affiliated with, sponsored by or endorsed by Brother. The .lbx support was built for interoperability by examining
label files created by the authors; no Brother software was decompiled or copied.

## License

Copyright © 2026 Julian Wiche and Etikettor contributors.

Etikettor is free software under the **GNU General Public License v3.0 or later** (see `LICENSE`).
The bundled font `etikettor/fonts/NotoEmoji-Regular.ttf` (Noto Emoji, monochrome, version 1.05 from the
[googlefonts/noto-emoji](https://github.com/googlefonts/noto-emoji) project, as also shipped by Debian/Ubuntu in
`texlive-fonts-extra`) is © 2013 Google Inc. and licensed under the SIL Open Font License 1.1
(`etikettor/fonts/OFL.txt`).

## Kurzfassung (Deutsch)

Etikettor ist ein Etiketten-Editor für Brother-P-touch-Drucker unter Linux. Er öffnet und speichert `.lbx`-Dateien
von P-touch Editor, zeigt eine exakte Druckvorschau (180 dpi) und druckt über CUPS mit `printer-driver-ptouch`.
Text, Symbole (eigene Emoji-Bibliothek), Bilder, QR-Codes, Code 128, Rahmen, Formen, Linien und Datum werden
unterstützt, dazu Vorlagen, Rückgängig/Wiederholen und Bandwechsel mit Neu-Layout. Vor jedem Druck muss die eingelegte Bandbreite bestätigt werden. Getestet mit dem PT-P700 und 12-mm-Band.
Die Oberfläche gibt es auf Deutsch und Englisch. Installation: `pipx install etikettor` (dazu `sudo apt install cups printer-driver-ptouch`), Startmenü-Eintrag mit
`etikettor --install-desktop`. Als Flatpak: Datei `etikettor-<version>.flatpak` vom GitHub-Release, `flatpak install --user etikettor-<version>.flatpak`.
Aus dem Quellordner: `python3 etikettor.py [datei.lbx]`, Startmenü-Eintrag mit `bash install.sh`.
Kommandozeile (`python3 -m etikettor new|template|preview|info|print|status|symbols|config`) und ein MCP-Server für KI-Assistenten (`python3 -m etikettor.mcp_server`, Drucken nur mit *Bearbeiten → Einstellungen → Drucken über MCP erlauben*) sind enthalten.
Lizenz: GPL-3.0-or-later.
