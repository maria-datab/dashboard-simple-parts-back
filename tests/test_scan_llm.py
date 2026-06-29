"""Tests for scan prompt/schema loading (no API calls)."""

import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from llm import _load_output_schema, _load_prompt_from_file


class ScanLlmTests(unittest.TestCase):
    def test_load_scan_schema(self):
        schema = _load_output_schema()
        self.assertEqual(schema["required"], ["parts"])
        self.assertIn("parts", schema["properties"])

    def test_load_scan_prompt_includes_schema_placeholder(self):
        prompt = _load_prompt_from_file("scan-prompt.md", "SCAN_PROMPT")
        self.assertIn("{reference_schema}", prompt)
        self.assertIn("No invented dimensions", prompt)
        self.assertIn("subdimensions", prompt)
        self.assertIn("never add to subdimensions", prompt.lower())
        self.assertIn("hole placement only", prompt.lower())


if __name__ == "__main__":
    unittest.main()
