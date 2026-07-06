"""Vision LLM for PDF scan page analysis (scan-ingestion branch)."""

import json
from pathlib import Path
from typing import Any, Dict

from anthropic import Anthropic

import config
from llm_common import load_prompt_from_file, strip_json_fences


def _load_output_schema() -> Dict[str, Any]:
    schema_path = Path(__file__).parent / "assets" / "scan-schema.json"
    with open(schema_path, "r", encoding="utf-8") as f:
        return json.load(f)


def analyze_scan_page(image_b64: str, media_type: str) -> Dict[str, Any]:
    """Return { parts: [...] } from one scanned plan-view page image."""
    if not config.ANTHROPIC_API_KEY:
        raise ValueError("ANTHROPIC_API_KEY is not set")

    client = Anthropic(api_key=config.ANTHROPIC_API_KEY)
    prompt_template = load_prompt_from_file("scan-prompt.md", "SCAN_PROMPT")
    prompt = prompt_template.replace(
        "{output_schema}", json.dumps(_load_output_schema(), indent=2)
    )

    message = client.messages.create(
        model="claude-sonnet-4-5",
        max_tokens=4096,
        messages=[
            {
                "role": "user",
                "content": [
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": media_type,
                            "data": image_b64,
                        },
                    },
                    {"type": "text", "text": prompt},
                ],
            }
        ],
    )

    response_text = strip_json_fences(message.content[0].text)
    return json.loads(response_text)
