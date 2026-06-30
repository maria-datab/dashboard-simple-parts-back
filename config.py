import os

from dotenv import load_dotenv

load_dotenv()

ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY")

SCAN_TARGET_LONG_EDGE = int(os.getenv("SCAN_TARGET_LONG_EDGE", "1568"))
SCAN_MIN_LONG_EDGE = int(os.getenv("SCAN_MIN_LONG_EDGE", "1200"))
SCAN_ENHANCE_CONTRAST = os.getenv("SCAN_ENHANCE_CONTRAST", "true").lower() in (
    "1",
    "true",
    "yes",
)
