# Changelog


## 0.6.2 – 2026-12-25 – fix for the invisible editor window, MCP over HTTP

- Fix: the editor started without a visible window (0.6.0 and 0.6.1): the command line module switched Qt to
  "offscreen" for the editor as well.
- Flatpak: the editor crashed at start on systems with WOFF fonts installed; these fonts are now skipped.
- MCP server over HTTP: `etikettor-mcp --http [HOST:]PORT` (or env `ETIKETTOR_MCP_HTTP`), streamable HTTP at
  `/mcp`, loopback by default.
- Docker: `packaging/docker/` (Dockerfile, compose file with defaults, `.env.example`) for a headless MCP server
  that prints through the host's CUPS socket; USB printer pass-through for reading the tape.

## 0.6.1 – 2026-12-24 – fix for PyQt5 5.15.12

- Fixed: crashes with PyQt5 5.15.12 from PyPI (released 2026-12-22): `etikettor print`, `status`, `config`,
  `--help` and batch printing segfaulted when reading settings without a window, and the editor tests could not
  load the offscreen platform plugin. PyQt5 5.15.12 is now excluded (`PyQt5>=5.15,!=5.15.12`).

## 0.6.0 – 2026-12-19 – packaging (PyPI, Flatpak), command line, MCP server, preferences

- Flatpak packaging in `packaging/flatpak/` (app ID `io.github.dajuly20.Etikettor`, KDE 5.15-25.08 runtime with the
  PyQt BaseApp, bundled `lp`/`lpstat`, `--socket=cups`, file chooser portal, no filesystem or device access by
  default), AppStream metainfo, desktop file and MIME type named after the app ID, build and Flathub submission
  notes; extra screenshots in `docs/screenshots-app/` (`tools/make_app_screenshots.py`).
- Sandbox helpers (`etikettor/sandbox.py`): fonts are also found in the Flatpak runtime layout
  (`/usr/share/fonts/liberation-fonts/`, `/app/share/fonts`, `/run/host/fonts`); a missing `lp`, ptouch driver or
  `foomatic-rip` gives a readable error instead of a traceback; *Check tape* inside Flatpak explains how to allow
  USB access.
- PyPI package: `pyproject.toml` (setuptools, version from `etikettor.__version__`, license
  `GPL-3.0-or-later AND OFL-1.1` for the bundled Noto Emoji font). `pipx install etikettor` installs the commands
  `etikettor` and `etikettor-printerstatus`; the wheel contains fonts, templates, translations, icons, desktop
  file, MIME XML and the samples (`assets/` and `samples/` become `etikettor/_assets/` and `etikettor/_samples/`).
- `etikettor/resources.py` finds these data files both in the source tree and in an installed package; the window
  icon and *Open sample* work from a pip/pipx install.
- `etikettor --install-desktop` / `--uninstall-desktop`: menu entry, icons and `.lbx` file type for the current
  user (same files as `install.sh`, no sudo); the entry starts the installed `etikettor` command.
- `etikettor.__main__.main()` as entry point (`python3 -m etikettor` and `etikettor.py` unchanged).
- GitHub Actions: `tests.yml` (test suites headless on Python 3.10 and 3.12, translation check, wheel install
  smoke test) and `release.yml` (build and upload to PyPI with Trusted Publishing when a release is published).
  One-time PyPI/GitHub setup in `docs/RELEASING.md`.
- `tests/test_packaging.py`; README: *Installation* section (pipx, from source).
- Command line subcommands (`etikettor/cli.py`, headless): `new` (simple layout engine: emoji, text lines, QR,
  Code 128, image, fixed or automatic length), `template list|show|fill`, `preview`, `info [--json]`,
  `print --tape 12|24 [--dry-run]` (refuses without or with a different tape, or if the printer reports another
  tape; the dry run shows the `lp` command and runs the driver offline), `status`, `symbols search`,
  `config list|get|set|unset`. `etikettor [file.lbx]` and `--batch` are unchanged.
- MCP server `python3 -m etikettor.mcp_server` (optional dependency `mcp`): create/fill/preview/inspect labels,
  symbol search, printer status, printing only with *Allow printing via MCP* on (or `ETIKETTOR_MCP_ALLOW_PRINT=1`),
  confirmed tape width and matching printer tape; files only written inside the output folder.
- *Edit → Preferences …* (Ctrl+,): language, default queue, auto cut default, printer device, MCP settings; one
  settings store (`etikettor/settings.py`, QSettings) for editor, command line and MCP server. The printer device
  setting is used by the tape check, the default queue is listed first in the printer list.
- `render.lp_command` / `render.page_size`: the `lp` call of `print_label`, reusable for dry-run output.

## 0.5.0 – 2026-12-19 – undo, templates, batch printing, printer status

- `.lbx` frames, shapes, barcodes and dates aligned with files saved by P-touch Editor 6.13: ellipses are written as
  `draw:rect` with `rectStyle shape="ELLIPSE"` (files with the old `draw:ellipse` still open), outlines use
  `pen style="INSIDEFRAME"`, barcode style attributes and defaults as in the original (`lengths="48"`,
  `checkDigit` true for Code 128 / false for QR, QR `cellSize="1.6pt"`), lock values for frames, shapes and dates.
- Date/time objects are saved as P-touch date objects (`text:datetime`, `dateTimeStyle format="25"`, printed with
  the date of printing) instead of plain text, and P-touch date objects open as Etikettor date objects; unknown
  format numbers are kept.
- QR codes from P-touch files no longer show human-readable text (P-touch writes `humanReadable="true"` but never
  shows it). Style attributes Etikettor does not use are written back unchanged.
- `tests/test_format_real.py`; with `ETIKETTOR_REFERENCE_DIR=<dir>` it also round-trips every `.lbx` in that folder.
- Built-in template sample texts follow the UI language ("🔌 Kabelname", "💾 Laufwerksname", "Scannen" in German),
  in the thumbnails, the fields and the created label; emoji prefixes and technical samples (host name, IP, URL)
  stay. Fields marked `"translate": true` in `templates/index.json`.
- Numbers in visible UI text (automatic length, content length, image length, barcode size, font size, line width)
  use the UI language's decimal separator via `i18n.fmt_num`, matching the spin boxes; `.lbx` output keeps dots.
- One rule for "is this a symbol object": `model.is_symbol_object`, used by tape re-layout, `panels.kind_of` and
  `symbols.is_symbol`.
- Own undo/redo icons as fallback when the desktop icon theme has no `edit-undo`/`edit-redo` (`icons.themed`).
- `tools/i18n_extract.py --orphans` lists .po entries whose msgid is no longer in the code; removed one stale
  QR tooltip translation.
- README: keyboard shortcut table, feature list updated (undo/redo, templates, tape re-layout).
- *Check tape* asks the printer over USB which tape is loaded (`etikettor/printerstatus.py`, PT-P700 class,
  `/dev/usb/lp*` found via its IEEE-1284 ID or `ETIKETTOR_PRINTER_DEV`); result in the status bar. The query is
  refused while CUPS has a job on the queue. Needs membership in group `lp` (one-time hint in the app).
- Print dialog: "Printer reports N mm" next to the tape confirmation (never pre-ticked); a different tape width
  shows a warning and keeps *Print* disabled; *Ask printer* asks again.
- `python3 -m etikettor.printerstatus [--dev PATH] [--queue Q] [--list]` prints the parsed printer status.
- Undo/redo for all edits (move, resize, text, font and properties, insert, delete, tape width, length, margins):
  *Edit → Undo/Redo* with the step's name, Ctrl+Z, Ctrl+Y / Ctrl+Shift+Z; a mouse drag or typed word is one step,
  the "modified" mark follows the undo history.
- Switching between 12 and 24 mm tape re-lays out the label: objects and font sizes scale to the new print area,
  images, QR codes and symbols keep their aspect ratio (`model.change_tape`).
- *File → New from template …* (Ctrl+Shift+N, also in the Home button menu): template library with rendered
  thumbnails, fillable fields and live preview; creates a new unsaved label.
- Built-in templates in `etikettor/templates/` (cable 12 mm, host/IP 12 mm, USB drive 24 mm, QR link 24 mm, plain
  text 12/24 mm), generated by `tools/make_templates.py`; fields described in `templates/index.json`.
- *File → Save as template …* stores the current label in `~/.local/share/etikettor/templates`; these user templates
  appear in the dialog with every text/barcode object as a field.
- Symbol picker: *Favorites* and *Recently used* rows at the top (last 16 inserted symbols, newest first).
  Right-click a symbol to add it to or remove it from the favorites; both lists are kept in the settings
  (`symbols/favorites`, `symbols/recent`). New symbol: penguin / Linux.
- Text tab fits the 340 px side panel: font family on its own row, style and size in one row, wrapping check boxes.
- Font style names (Regular, Bold, Italic, Bold Italic) are translated.
- QR codes: error correction level L/M/Q/H (default M) in the barcode tab; used for printing and saved in the
  `.lbx` file (`eccLevel`, attribute values not yet verified against P-touch Editor).
- Batch printing from CSV (“Seriendruck”): *File → Batch print from CSV …* (also in the *Database* menu) fills the
  current label once per CSV row (header = object names, text or barcode/QR data, optional `copies` column),
  with row check boxes, column mapping with warnings, per-row preview and printing through the normal print dialog
  (tape confirmation, dry run; one CUPS job per row). Core in `etikettor/batch.py`, dialog in `batchdialog.py`.
- Command line: `python3 -m etikettor --batch TEMPLATE.lbx DATA.csv --preview OUTDIR` writes one PNG per row;
  `--print [--queue Q] [--dry-run]` prints, real printing only with `--tape 12|24` matching the template.
  `--help` describes both modes. Example data: `samples/batch-qr-links.csv`.

## 0.4.0 – 2026-12-15 – translations

- User interface translatable: English source strings, German translation (`etikettor/locale/de/*.po`, 670 strings).
- *View → Language* menu (applies after restart), `ETIKETTOR_LANG` override, system locale as default.
- `tools/i18n_extract.py` builds `etikettor/locale/etikettor.pot` and checks translations for completeness.
- Number formats follow the UI language; Qt standard dialogs translated where Qt ships translations.
- Symbol names and categories translated; symbol search matches English and translated names.

## 0.3.0 – 2026-12-15 – initial public release

- Open, edit and save Brother P-touch Editor `.lbx` files (12 mm and 24 mm tape, automatic or fixed length);
  unknown objects are preserved.
- Text with per-section formatting, shrink to fit, automatic length; emoji via the bundled Noto Emoji font.
- Own symbol library (~300 Unicode/emoji symbols in 10 categories, searchable); optional replacement of Brother
  clip-art symbols when opening a file.
- Images (threshold, brightness/contrast), QR code and Code 128 barcodes, frames, shapes, lines, date/time.
- Property tabs per object (Text/Image/Symbol/Barcode, Layout, More), rulers, zoom, exact 180 dpi print preview.
- Print dialog for CUPS + `printer-driver-ptouch`: copies, auto cut, chain printing, special tape, mirror printing,
  dry run; the tape width must be confirmed before every print.
- `install.sh` for a per-user menu entry, icon and `.lbx` file association.
- Synthetic example labels in `samples/`, test suites runnable offscreen.
