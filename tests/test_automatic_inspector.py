"""Smoke tests for dxf_automatic_inspector."""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import ezdxf

from dxf_automatic_inspector import inspect


class AutomaticInspectorTests(unittest.TestCase):
    def _save_rectangle_with_block(self, serial_text=None):
        doc = ezdxf.new()
        layer = "EXTERIOR"
        serial_layer = "SERIAL"
        msp = doc.modelspace()
        msp.add_line((0, 0), (100, 0), dxfattribs={"layer": layer})
        msp.add_line((100, 0), (100, 100), dxfattribs={"layer": layer})
        msp.add_line((100, 100), (0, 100), dxfattribs={"layer": layer})
        msp.add_line((0, 100), (0, 0), dxfattribs={"layer": layer})
        if serial_text is not None:
            msp.add_text(serial_text, dxfattribs={"layer": serial_layer, "insert": (50, 50)})
        doc.blocks.new("HOLE").add_circle((0, 0), 1)
        msp.add_blockref("HOLE", (50, 50))
        fd, path = tempfile.mkstemp(suffix=".dxf")
        os.close(fd)
        doc.saveas(path)
        return path, serial_layer

    def test_returns_boundaries_blocks_and_metadata(self):
        path, serial_layer = self._save_rectangle_with_block("42")
        try:
            result = inspect(
                path,
                serial_layer=serial_layer,
                amount_layer=serial_layer,
                serial_position="inside",
            )
            self.assertEqual(result["inspectMode"], "automatic")
            self.assertIn("boundaries", result)
            self.assertIn("blockInserts", result)
            self.assertIn("metadataOverrides", result)
            self.assertGreaterEqual(len(result["boundaries"]), 1)
            self.assertEqual(len(result["blockInserts"]), 1)
            b = result["boundaries"][0]
            self.assertIn("memberHandles", b)
            self.assertIn("layerOutliers", b)
            self.assertIn("bbox", b)
            overrides = result["metadataOverrides"]
            self.assertEqual(overrides.get(b["id"], {}).get("nr"), "42")
            for handle in b["memberHandles"]:
                self.assertEqual(overrides.get(handle, {}).get("nr"), "42")
        finally:
            os.remove(path)


if __name__ == "__main__":
    unittest.main()
