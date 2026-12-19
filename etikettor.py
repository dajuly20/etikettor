#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Start Etikettor: python3 etikettor.py [file.lbx]  (same as: python3 -m etikettor [file.lbx]).
Batch printing from CSV: python3 etikettor.py --batch TEMPLATE.lbx DATA.csv … (see --help)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PyQt5.QtWidgets import QApplication  # noqa: E402

from etikettor import i18n  # noqa: E402

if __name__ == "__main__":
    from etikettor.cli import is_subcommand, main as cli_main
    if is_subcommand(sys.argv[1:]):
        sys.exit(cli_main(sys.argv[1:]))
    from etikettor.batch import main as batch_main, wants_cli
    if wants_cli(sys.argv[1:]):
        i18n.set_language()
        sys.exit(batch_main(sys.argv[1:]))
    # QApplication and language first, so nothing translated is built before the catalogue is loaded
    app = QApplication.instance() or QApplication(sys.argv)
    i18n.set_language()
    from etikettor.editor import main
    sys.exit(main())
