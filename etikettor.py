#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-3.0-or-later
"""Start Etikettor: python3 etikettor.py [file.lbx]  (same as: python3 -m etikettor [file.lbx])"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from etikettor.editor import main  # noqa: E402

if __name__ == "__main__":
    sys.exit(main())
