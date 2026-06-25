"""Tests for boundary_detection and inspector integration."""

import math
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import ezdxf

from boundary_detection import find_boundaries
from dxf_inspector import inspect


class BoundaryDetectionTests(unittest.TestCase):
    def _doc(self):
        return ezdxf.new()

    def _save_doc(self, doc):
        fd, path = tempfile.mkstemp(suffix=".dxf")
        os.close(fd)
        doc.saveas(path)
        return path

    def test_same_layer_rectangle(self):
        doc = self._doc()
        msp = doc.modelspace()
        layer = "EXTERIOR"
        msp.add_line((0, 0), (10, 0), dxfattribs={"layer": layer})
        msp.add_line((10, 0), (10, 5), dxfattribs={"layer": layer})
        msp.add_line((10, 5), (0, 5), dxfattribs={"layer": layer})
        msp.add_line((0, 5), (0, 0), dxfattribs={"layer": layer})

        boundaries = find_boundaries(doc, 0.01)
        self.assertEqual(len(boundaries), 1)
        self.assertEqual(len(boundaries[0]["member_handles"]), 4)
        self.assertFalse(boundaries[0]["has_layer_outliers"])

    def test_foreign_line_outlier(self):
        doc = self._doc()
        msp = doc.modelspace()
        msp.add_line((0, 0), (10, 0), dxfattribs={"layer": "EXTERIOR"})
        msp.add_line((10, 0), (10, 5), dxfattribs={"layer": "EXTERIOR"})
        msp.add_line((10, 5), (0, 5), dxfattribs={"layer": "EXTERIOR"})
        line = msp.add_line((0, 5), (0, 0), dxfattribs={"layer": "OTHER"})

        boundaries = find_boundaries(doc, 0.01)
        self.assertEqual(len(boundaries), 1)
        self.assertTrue(boundaries[0]["has_layer_outliers"])
        self.assertEqual(len(boundaries[0]["layer_outliers"]), 1)
        self.assertEqual(boundaries[0]["layer_outliers"][0]["handle"], str(line.dxf.handle))
        self.assertEqual(boundaries[0]["layer_outliers"][0]["entityType"], "LINE")

    def test_foreign_arc_not_flagged(self):
        doc = self._doc()
        msp = doc.modelspace()
        msp.add_line((0, 0), (10, 0), dxfattribs={"layer": "EXTERIOR"})
        msp.add_line((10, 0), (10, 5), dxfattribs={"layer": "EXTERIOR"})
        msp.add_line((0, 5), (0, 0), dxfattribs={"layer": "EXTERIOR"})
        msp.add_arc((10, 2.5), 2.5, 270, 90, dxfattribs={"layer": "OTHER"})

        boundaries = find_boundaries(doc, 0.01)
        closed = [b for b in boundaries if len(b["pts"]) >= 3]
        for b in closed:
            self.assertFalse(b["has_layer_outliers"])

    def test_two_foreign_lines_both_flagged(self):
        doc = self._doc()
        msp = doc.modelspace()
        msp.add_line((0, 0), (10, 0), dxfattribs={"layer": "EXTERIOR"})
        msp.add_line((10, 0), (10, 5), dxfattribs={"layer": "OTHER"})
        msp.add_line((10, 5), (0, 5), dxfattribs={"layer": "EXTERIOR"})
        msp.add_line((0, 5), (0, 0), dxfattribs={"layer": "OTHER"})

        boundaries = find_boundaries(doc, 0.01)
        self.assertEqual(len(boundaries), 1)
        self.assertEqual(len(boundaries[0]["layer_outliers"]), 2)

    def test_native_closed_lwpolyline(self):
        doc = self._doc()
        msp = doc.modelspace()
        msp.add_lwpolyline(
            [(0, 0), (10, 0), (10, 5), (0, 5)],
            close=True,
            dxfattribs={"layer": "EXTERIOR"},
        )

        boundaries = find_boundaries(doc, 0.01)
        self.assertEqual(len(boundaries), 1)
        self.assertEqual(len(boundaries[0]["member_handles"]), 1)
        self.assertFalse(boundaries[0]["has_layer_outliers"])

    def test_inspector_assigns_to_composite_boundary(self):
        doc = self._doc()
        msp = doc.modelspace()
        exterior = "ANSICHT Paneel"
        serial_layer = "ANSICHT Paneel Positionsnummer"
        msp.add_line((0, 0), (10, 0), dxfattribs={"layer": exterior})
        msp.add_line((10, 0), (10, 5), dxfattribs={"layer": exterior})
        msp.add_line((10, 5), (0, 5), dxfattribs={"layer": exterior})
        msp.add_line((0, 5), (0, 0), dxfattribs={"layer": "OTHER"})
        msp.add_text("42", dxfattribs={"layer": serial_layer, "insert": (5, 2.5)})

        path = self._save_doc(doc)
        try:
            result = inspect(
                path,
                exterior_layer=exterior,
                serial_layer=serial_layer,
                amount_layer=serial_layer,
                drill_layer="FERTIGUNG Bohrungen",
                serial_position="inside",
            )
            overrides = result["metadataOverrides"]
            boundaries = find_boundaries(ezdxf.readfile(path), 0.01)
            self.assertEqual(len(boundaries), 1)
            boundary_id = boundaries[0]["id"]
            self.assertEqual(overrides.get(boundary_id, {}).get("nr"), "42")
            for handle in boundaries[0]["member_handles"]:
                self.assertEqual(overrides.get(handle, {}).get("nr"), "42")
        finally:
            os.remove(path)


if __name__ == "__main__":
    unittest.main()
