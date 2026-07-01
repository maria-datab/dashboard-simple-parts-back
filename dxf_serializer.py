import base64
from pathlib import Path

def encode_file_to_base64(filepath: str) -> str:
    """Read a file's raw bytes and return its base64-encoded string."""
    raw_bytes = Path(filepath).read_bytes()
    return base64.b64encode(raw_bytes).decode("ascii")

if __name__ == "__main__":
    import sys
    path = sys.argv[1] if len(sys.argv) > 1 else "input.dxf"
    encoded = encode_file_to_base64(path)
    out_path = path.rsplit(".", 1)[0] + "_b64.txt"
    Path(out_path).write_text(encoded, encoding="ascii")
    print(f"Encoded {len(encoded)} chars, written to {out_path}")