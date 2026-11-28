"""Ensure `backend/` is importable when pytest is invoked as bare `pytest`."""

import os
import sys

sys.path.insert(0, os.path.dirname(__file__))
