"""Shared DXF layer names for part boundary scheme (Outside / Inside / Bores)."""

import re

LAYER_OUTSIDE = "Outside"
LAYER_INSIDE = "Inside"
LAYER_BORES = "Bores"
LAYER_TEXT = "Text"
LAYER_SHEETS = "Sheets"
ADMITTED_LAYERS = frozenset({LAYER_OUTSIDE, LAYER_INSIDE, LAYER_BORES})

SKIP_LAYER_RE = re.compile(r"defpoints|bemassung", re.IGNORECASE)
