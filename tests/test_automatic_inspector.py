"""Smoke tests for dxf_automatic_inspector."""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import ezdxf

from dxf_automatic_inspector import inspect


class AutomaticInspectorTests(unittest.TestCase):
    def _save_rectangle_with_block(self):
        doc = ezdxf.new()
        layer = "EXTERIOR"
        msp = doc.modelspace()
        msp.add_line((0, 0), (100, 0), dxfattribs={"layer": layer})
        msp.add_line((100, 0), (100, 100), dxfattribs={"layer": layer})
        msp.add_line((100, 100), (0, 100), dxfattribs={"layer": layer})
        msp.add_line((0, 100), (0, 0), dxfattribs={"layer": layer})
        doc.blocks.new("HOLE").add_circle((0, 0), 1)
        msp.add_blockref("HOLE", (50, 50))
        fd, path = tempfile.mkstemp(suffix=".dxf")
        os.close(fd)
        doc.saveas(path)
        return path

    def test_returns_boundaries_and_blocks_not_metadata(self):
        path = self._save_rectangle_with_block()
        try:
            result = inspect(path)
            self.assertEqual(result["inspectMode"], "automatic")
            self.assertIn("boundaries", result)
            self.assertIn("blockInserts", result)
            self.assertNotIn("metadataOverrides", result)
            self.assertGreaterEqual(len(result["boundaries"]), 1)
            self.assertEqual(len(result["blockInserts"]), 1)
            b = result["boundaries"][0]
            self.assertIn("memberHandles", b)
            self.assertIn("layerOutliers", b)
            self.assertIn("bbox", b)
        finally:
            os.remove(path)


if __name__ == "__main__":
    unittest.main()
