"""Tests for block_detection and inspect integration."""

import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import ezdxf

from block_detection import find_block_inserts
from dxf_manual_inspector import inspect


class BlockDetectionTests(unittest.TestCase):
    def _doc(self):
        return ezdxf.new()

    def _save_doc(self, doc):
        fd, path = tempfile.mkstemp(suffix=".dxf")
        os.close(fd)
        doc.saveas(path)
        return path

    def _add_hole_block(self, doc, name="HOLE"):
        block = doc.blocks.new(name)
        block.add_circle((0, 0), 1)
        return name

    def test_single_insert(self):
        doc = self._doc()
        self._add_hole_block(doc)
        doc.modelspace().add_blockref(
            "HOLE",
            (10, 20),
            dxfattribs={"layer": "DRILL", "xscale": 2, "yscale": 1.5, "rotation": 45},
        )

        results = find_block_inserts(doc)
        self.assertEqual(len(results), 1)
        row = results[0]
        self.assertEqual(row["name"], "HOLE")
        self.assertEqual(row["layer"], "DRILL")
        self.assertAlmostEqual(row["x"], 10.0)
        self.assertAlmostEqual(row["y"], 20.0)
        self.assertAlmostEqual(row["rotation"], 45.0)
        self.assertAlmostEqual(row["xScale"], 2.0)
        self.assertAlmostEqual(row["yScale"], 1.5)

    def test_array_insert_expansion(self):
        doc = self._doc()
        self._add_hole_block(doc)
        ins = doc.modelspace().add_blockref("HOLE", (0, 0))
        ins.grid((2, 2), (5, 10))

        results = find_block_inserts(doc)
        self.assertEqual(len(results), 4)
        positions = {(r["x"], r["y"]) for r in results}
        self.assertEqual(positions, {(0.0, 0.0), (10.0, 0.0), (0.0, 5.0), (10.0, 5.0)})

    def test_skips_system_blocks(self):
        doc = self._doc()
        self._add_hole_block(doc)
        doc.modelspace().add_blockref("HOLE", (1, 1))
        doc.modelspace().add_blockref("*Model_Space", (99, 99))

        results = find_block_inserts(doc)
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["name"], "HOLE")

    def test_layer_filter(self):
        doc = self._doc()
        self._add_hole_block(doc)
        doc.modelspace().add_blockref("HOLE", (1, 1), dxfattribs={"layer": "A"})
        doc.modelspace().add_blockref("HOLE", (2, 2), dxfattribs={"layer": "B"})

        results = find_block_inserts(doc, layer="A")
        self.assertEqual(len(results), 1)
        self.assertEqual(results[0]["layer"], "A")

    def test_inspect_includes_block_inserts(self):
        doc = self._doc()
        self._add_hole_block(doc)
        doc.modelspace().add_blockref("HOLE", (3, 4), dxfattribs={"layer": "DRILL"})
        path = self._save_doc(doc)
        try:
            result = inspect(
                path,
                exterior_layer="NONE",
                serial_layer="NONE",
                amount_layer="NONE",
                drill_layer="NONE",
            )
            self.assertIn("blockInserts", result)
            self.assertIn("boundaries", result)
            self.assertEqual(len(result["blockInserts"]), 1)
            self.assertEqual(result["blockInserts"][0]["name"], "HOLE")
        finally:
            os.remove(path)


if __name__ == "__main__":
    unittest.main()
