# SPDX-License-Identifier: GPL-3.0-or-later
"""python3 -m etikettor [file.lbx]   ·   python3 -m etikettor --batch TEMPLATE.lbx DATA.csv … (see --help)"""
import sys

from . import i18n
from .batch import main as batch_main, wants_cli
from .cli import is_subcommand, main as cli_main

if is_subcommand(sys.argv[1:]):
    # subcommands (new, template, preview, info, print, status, symbols, config): headless, English
    sys.exit(cli_main(sys.argv[1:]))
if wants_cli(sys.argv[1:]):
    # command line (batch printing, --help): no window, no QApplication needed
    i18n.set_language()
    sys.exit(batch_main(sys.argv[1:]))

from PyQt5.QtWidgets import QApplication  # noqa: E402

# QApplication and language first, so nothing translated is built before the catalogue is loaded
app = QApplication.instance() or QApplication(sys.argv)
i18n.set_language()

from .editor import main  # noqa: E402

sys.exit(main())
