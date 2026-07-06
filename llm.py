"""Backward-compatible re-exports; prefer llm_chat / scan_llm in new code."""

from llm_chat import parse_chat_intent, parse_material
from scan_llm import analyze_scan_page

__all__ = ["parse_chat_intent", "parse_material", "analyze_scan_page"]
