"""Tests for pdf_scan and scan_inspector (no LLM)."""

import os
import sys
import tempfile
import unittest
from unittest.mock import patch

import fitz

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from pdf_scan import rasterize_pdf
from scan_inspector import inspect


class ScanInspectorTests(unittest.TestCase):
    def _blank_pdf(self):
        fd, path = tempfile.mkstemp(suffix=".pdf")
        os.close(fd)
        doc = fitz.open()
        doc.new_page()
        doc.save(path)
        doc.close()
        return path

    def test_rasterize_pdf(self):
        path = self._blank_pdf()
        try:
            pages = rasterize_pdf(path)
            self.assertEqual(len(pages), 1)
            self.assertEqual(pages[0]["media_type"], "image/png")
            self.assertTrue(pages[0]["image_b64"])
        finally:
            os.remove(path)

    @patch("scan_inspector.analyze_scan_page")
    def test_inspect_builds_dxf_response(self, mock_analyze):
        mock_analyze.return_value = {
            "parts": [
                {
                    "nr": "99",
                    "mat": None,
                    "anz": "2",
                    "width": 100,
                    "height": 200,
                    "rotation": 0,
                    "holes": [{"x": 50, "y": 50}],
                    "subdimensions": [],
                }
            ]
        }
        path = self._blank_pdf()
        try:
            result = inspect(path)
            self.assertEqual(result["sourceType"], "scan")
            self.assertEqual(result["partsFound"], 1)
            self.assertEqual(len(result["boundaries"]), 1)
            self.assertEqual(len(result["blockInserts"]), 1)
            self.assertIn("dxfText", result)
            self.assertIn("SECTION", result["dxfText"])
            self.assertEqual(result["metadataOverrides"][result["boundaries"][0]["id"]]["nr"], "99")
            self.assertEqual(len(result["pageImages"]), 1)
            self.assertEqual(len(result["scanParts"]), 1)
            self.assertEqual(result["scanParts"][0]["width"], 100)
        finally:
            os.remove(path)


if __name__ == "__main__":
    unittest.main()
