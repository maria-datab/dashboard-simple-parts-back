import json
import re
from pathlib import Path
from typing import Any, Dict

from anthropic import Anthropic

import config


def _load_prompt_from_file(filename: str, marker: str) -> str:
    """Load a triple-quoted prompt string from a prompts/*.md file."""
    prompt_path = Path(__file__).parent / "prompts" / filename
    with open(prompt_path, "r", encoding="utf-8") as f:
        content = f.read()

    start_token = f'{marker} = """'
    if start_token not in content:
        raise ValueError(f"Could not find {marker} in {filename}")

    start = content.index(start_token) + len(start_token)
    end = content.rindex('"""')
    return content[start:end]


def _strip_json_fences(response_text: str) -> str:
    response_text = re.sub(r"^```(?:json)?\s*\n?", "", response_text)
    response_text = re.sub(r"\n?```$", "", response_text)
    return response_text.strip()


def _call_claude_json(client: Anthropic, prompt: str) -> Dict[str, Any]:
    message = client.messages.create(
        model="claude-sonnet-4-5",
        max_tokens=4096,
        messages=[{"role": "user", "content": prompt}],
    )

    response_text = _strip_json_fences(message.content[0].text)
    return json.loads(response_text)


def _load_output_schema() -> Dict[str, Any]:
    """Load the default scan output JSON schema."""
    schema_path = Path(__file__).parent / "assets" / "scan-schema.json"
    with open(schema_path, "r", encoding="utf-8") as f:
        return json.load(f)


def _analyze_image_with_prompt(
    image_b64: str, media_type: str, prompt_file: str, prompt_marker: str
) -> Dict[str, Any]:
    if not config.ANTHROPIC_API_KEY:
        raise ValueError("ANTHROPIC_API_KEY is not set")

    client = Anthropic(api_key=config.ANTHROPIC_API_KEY)
    prompt_template = _load_prompt_from_file(prompt_file, prompt_marker)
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

    response_text = _strip_json_fences(message.content[0].text)
    return json.loads(response_text)


def analyze_scan_page(image_b64: str, media_type: str) -> Dict[str, Any]:
    """Return { parts: [...] } from one scanned plan-view page image."""
    return _analyze_image_with_prompt(
        image_b64, media_type, "scan-prompt.md", "SCAN_PROMPT"
    )


def parse_material(user_text: str, known_materials: list | None = None) -> str:
    client = Anthropic(api_key=config.ANTHROPIC_API_KEY)
    template = _load_prompt_from_file("material-parse-prompt.md", "MATERIAL_PARSE_PROMPT")
    prompt = template.replace("{user_text}", user_text).replace(
        "{known_materials}", json.dumps(known_materials or [])
    )
    return _call_claude_json(client, prompt)["material"]


def parse_chat_intent(
    user_message: str,
    chat_step: str,
    parts: list,
    known_materials: list | None = None,
) -> Dict[str, Any]:
    client = Anthropic(api_key=config.ANTHROPIC_API_KEY)
    template = _load_prompt_from_file("chat-intent-prompt.md", "CHAT_INTENT_PROMPT")
    prompt = (
        template.replace("{user_message}", user_message)
        .replace("{chat_step}", chat_step)
        .replace("{parts}", json.dumps(parts))
        .replace("{known_materials}", json.dumps(known_materials or []))
    )
    return _call_claude_json(client, prompt)
