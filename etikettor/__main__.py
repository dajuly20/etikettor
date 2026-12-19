# SPDX-License-Identifier: GPL-3.0-or-later
"""etikettor [file.lbx]   ·   etikettor --batch TEMPLATE.lbx DATA.csv …   ·   etikettor --install-desktop (see --help)

Also runs as ``python3 -m etikettor``. ``main()`` is the entry point of the installed ``etikettor`` command."""
import sys
from typing import Optional, Sequence


def main(argv: Optional[Sequence[str]] = None) -> int:
    """argv without the program name (default: ``sys.argv[1:]``)."""
    from . import i18n
    from .batch import main as batch_main, wants_cli

    args = list(sys.argv[1:] if argv is None else argv)
    from .cli import is_subcommand, main as cli_main
    if is_subcommand(args):
        # subcommands (new, template, preview, info, print, status, symbols, config): headless, English
        return cli_main(args)
    if wants_cli(args):
        # command line (batch printing, --help, --install-desktop): no window, no QApplication needed
        i18n.set_language()
        return batch_main(args)

    from PyQt5.QtWidgets import QApplication

    full = [sys.argv[0] if sys.argv else "etikettor", *args]
    # QApplication and language first, so nothing translated is built before the catalogue is loaded
    app = QApplication.instance() or QApplication(full)  # noqa: F841
    i18n.set_language()

    from .editor import main as editor_main
    return editor_main(full)


if __name__ == "__main__":
    sys.exit(main())
