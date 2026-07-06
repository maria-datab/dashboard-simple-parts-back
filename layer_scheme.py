"""Shared DXF layer names for part boundary scheme (Outside / Inside / Bohr)."""

import re

LAYER_OUTSIDE = "Outside"
LAYER_INSIDE = "Inside"
LAYER_BOHR = "Bohr"
ADMITTED_LAYERS = frozenset({LAYER_OUTSIDE, LAYER_INSIDE, LAYER_BOHR})

SKIP_LAYER_RE = re.compile(r"defpoints|bemassung", re.IGNORECASE)
