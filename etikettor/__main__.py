# SPDX-License-Identifier: GPL-3.0-or-later
"""python3 -m etikettor [file.lbx]"""
import sys

from PyQt5.QtWidgets import QApplication

from . import i18n

# QApplication and language first, so nothing translated is built before the catalogue is loaded
app = QApplication.instance() or QApplication(sys.argv)
i18n.set_language()

from .editor import main  # noqa: E402

sys.exit(main())
