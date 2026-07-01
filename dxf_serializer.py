import base64
from pathlib import Path


def encode_file_to_base64(filepath: str) -> str:
    """Read a file's raw bytes and return its base64-encoded string."""
    raw_bytes = Path(filepath).read_bytes()
    return base64.b64encode(raw_bytes).decode("ascii")


def normalize_summoned_layers_for_export(path: str) -> None:
    """Remap GH flat-output curve layers so boundary_detection admits them."""
    import ezdxf
    from boundary_detection import ADMITTED_LAYERS, CURVE_TYPES, SKIP_LAYER_RE

    doc = ezdxf.readfile(path)
    changed = False
    for entity in doc.modelspace():
        if entity.dxftype() not in CURVE_TYPES:
            continue
        layer = entity.dxf.layer or "0"
        if layer in ADMITTED_LAYERS or SKIP_LAYER_RE.search(layer):
            continue
        entity.dxf.layer = "Outside"
        changed = True
    if changed:
        doc.saveas(path)


def is_3d_dxf(path: str) -> bool:
    """True when modelspace has solids or polyface meshes (3D summon path)."""
    import ezdxf

    doc = ezdxf.readfile(path)
    for entity in doc.modelspace():
        dxftype = entity.dxftype()
        if dxftype in ("SOLID", "3DFACE"):
            return True
        if dxftype == "POLYLINE" and entity.is_poly_face_mesh:
            return True
    return False


if __name__ == "__main__":
    import sys
    path = sys.argv[1] if len(sys.argv) > 1 else "input.dxf"
    encoded = encode_file_to_base64(path)
    out_path = path.rsplit(".", 1)[0] + "_b64.txt"
    Path(out_path).write_text(encoded, encoding="ascii")
    print(f"Encoded {len(encoded)} chars, written to {out_path}")