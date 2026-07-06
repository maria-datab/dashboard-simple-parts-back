"""Backward-compatible re-exports; prefer llm_chat in new code."""

from llm_chat import parse_chat_intent, parse_material

__all__ = ["parse_chat_intent", "parse_material"]
