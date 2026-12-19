#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Start Etikettor from the source folder: python3 etikettor.py [file.lbx]  (same as: python3 -m etikettor [file.lbx],
or the installed command ``etikettor``). Batch printing from CSV: python3 etikettor.py --batch TEMPLATE.lbx DATA.csv …
(see --help)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if __name__ == "__main__":
    from etikettor.__main__ import main
    sys.exit(main())
