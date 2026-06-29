"""Tests for scan_dxf_builder."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from block_detection import find_block_inserts
from boundary_detection import find_boundaries
from scan_dxf_builder import PANEL_GAP, build_scan_dxf


class ScanDxfBuilderTests(unittest.TestCase):
    def test_single_panel_boundary_and_hole(self):
        doc = build_scan_dxf(
            [
                [
                    {
                        "nr": "42",
                        "mat": None,
                        "anz": "1",
                        "width": 100,
                        "height": 200,
                        "rotation": 0,
                        "holes": [{"x": 50, "y": 100}],
                        "subdimensions": [],
                    }
                ]
            ]
        )
        boundaries = find_boundaries(doc)
        blocks = find_block_inserts(doc)
        self.assertEqual(len(boundaries), 1)
        self.assertEqual(len(blocks), 1)
        self.assertEqual(blocks[0]["x"], 50.0)
        self.assertEqual(blocks[0]["y"], 100.0)
        self.assertEqual(boundaries[0]["nr"], "42")

    def test_two_panels_gap(self):
        doc = build_scan_dxf(
            [
                [
                    {
                        "nr": "A",
                        "mat": None,
                        "anz": "1",
                        "width": 100,
                        "height": 100,
                        "rotation": 0,
                        "holes": [],
                        "subdimensions": [],
                    },
                    {
                        "nr": "B",
                        "mat": None,
                        "anz": "1",
                        "width": 100,
                        "height": 100,
                        "rotation": 0,
                        "holes": [],
                        "subdimensions": [],
                    },
                ]
            ]
        )
        boundaries = find_boundaries(doc)
        self.assertEqual(len(boundaries), 2)
        xs = [min(p[0] for p in b["pts"]) for b in boundaries]
        xs.sort()
        self.assertAlmostEqual(xs[1] - xs[0], 100 + PANEL_GAP, places=2)

    def test_rotated_panel(self):
        doc = build_scan_dxf(
            [
                [
                    {
                        "nr": "R",
                        "mat": None,
                        "anz": "1",
                        "width": 100,
                        "height": 200,
                        "rotation": 90,
                        "holes": [{"x": 0, "y": 0}],
                        "subdimensions": [],
                    }
                ]
            ]
        )
        boundaries = find_boundaries(doc)
        blocks = find_block_inserts(doc)
        self.assertEqual(len(boundaries), 1)
        self.assertEqual(len(blocks), 1)
        self.assertAlmostEqual(blocks[0]["x"], 0.0, places=2)
        self.assertAlmostEqual(blocks[0]["y"], 0.0, places=2)


    def test_exterior_dimensions_drawn(self):
        doc = build_scan_dxf(
            [
                [
                    {
                        "nr": "1",
                        "mat": None,
                        "anz": "1",
                        "width": 200,
                        "height": 100,
                        "rotation": 0,
                        "holes": [{"x": 50, "y": 50}],
                        "subdimensions": [
                            {
                                "value": 50,
                                "x1": 0,
                                "y1": 50,
                                "x2": 50,
                                "y2": 50,
                                "rotation": 0,
                            }
                        ],
                    }
                ]
            ]
        )
        dim_lines = [
            e
            for e in doc.modelspace()
            if e.dxftype() == "LINE" and e.dxf.layer == "SCAN Bemassung"
        ]
        dim_text = [
            e
            for e in doc.modelspace()
            if e.dxftype() == "TEXT" and e.dxf.layer == "SCAN Bemassung"
        ]
        self.assertEqual(len(dim_lines), 2)
        self.assertEqual(len(dim_text), 2)
        labels = sorted(t.dxf.text for t in dim_text)
        self.assertEqual(labels, ["100", "200"])


if __name__ == "__main__":
    unittest.main()
