# Changelog

## Unreleased

- Symbol picker: *Favorites* and *Recently used* rows at the top (last 16 inserted symbols, newest first).
  Right-click a symbol to add it to or remove it from the favorites; both lists are kept in the settings
  (`symbols/favorites`, `symbols/recent`). New symbol: penguin / Linux.
- Text tab fits the 340 px side panel: font family on its own row, style and size in one row, wrapping check boxes.
- Font style names (Regular, Bold, Italic, Bold Italic) are translated.
- QR codes: error correction level L/M/Q/H (default M) in the barcode tab; used for printing and saved in the
  `.lbx` file (`eccLevel`, attribute values not yet verified against P-touch Editor).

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
