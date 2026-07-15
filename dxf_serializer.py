import base64
import os
import tempfile
from pathlib import Path


def encode_file_to_base64(filepath: str) -> str:
    """Read a file's raw bytes and return its base64-encoded string."""
    raw_bytes = Path(filepath).read_bytes()
    return base64.b64encode(raw_bytes).decode("ascii")


def decode_base64_dxf_text(b64_text: str) -> str:
    """Decode a base64 DXF payload from Grasshopper into plain DXF text."""
    payload = str(b64_text or "").strip()
    if not payload:
        raise ValueError("empty base64 DXF payload")
    return base64.b64decode(payload).decode("utf-8", errors="replace")


def decode_base64_dxf_bytes(b64_text: str) -> bytes:
    """Decode a base64 DXF payload to raw bytes (preserves binary DXF from Hops)."""
    payload = str(b64_text or "").strip()
    if not payload:
        raise ValueError("empty base64 DXF payload")
    return base64.b64decode(payload)


def write_dxf_text(path: str, dxf_text: str) -> None:
    """Write plain DXF text to disk (e.g. decoded Hops preview)."""
    Path(path).write_text(str(dxf_text or ""), encoding="utf-8", errors="replace")


def write_dxf_bytes(path: str, raw: bytes) -> None:
    """Write raw DXF bytes to disk."""
    Path(path).write_bytes(raw or b"")


def _read_doc_from_bytes(raw_bytes: bytes):
    import ezdxf

    raw_bytes = raw_bytes or b""
    fd = None
    temp_path = None
    try:
        fd, temp_path = tempfile.mkstemp(suffix=".dxf")
        os.write(fd, raw_bytes)
        os.close(fd)
        fd = None
        return ezdxf.readfile(temp_path)
    finally:
        if fd is not None:
            os.close(fd)
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)


def _doc_to_bytes(doc) -> bytes:
    fd = None
    temp_path = None
    try:
        fd, temp_path = tempfile.mkstemp(suffix=".dxf")
        os.close(fd)
        fd = None
        doc.saveas(temp_path)
        return Path(temp_path).read_bytes()
    finally:
        if fd is not None:
            os.close(fd)
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)


def _entity_count(doc) -> int:
    return sum(1 for _ in doc.modelspace())


def _finalize_preview_doc_header(doc) -> None:
    doc.update_extents()
    extmin = doc.header.get("$EXTMIN")
    extmax = doc.header.get("$EXTMAX")
    if extmin and extmax:
        doc.header["$LIMMIN"] = (float(extmin[0]), float(extmin[1]))
        doc.header["$LIMMAX"] = (float(extmax[0]), float(extmax[1]))


def _promote_closed_polylines(doc) -> int:
    """Convert closed legacy POLYLINE entities to closed LWPOLYLINE."""
    from boundary_detection import _copy_entity_xdata

    msp = doc.modelspace()
    promoted = 0
    to_delete = []

    for entity in list(msp):
        if entity.dxftype() != "POLYLINE":
            continue
        if getattr(entity, "is_poly_face_mesh", False):
            continue
        if not entity.is_closed:
            continue

        pts = []
        for vertex in entity.vertices:
            loc = vertex.dxf.location
            pts.append((float(loc.x), float(loc.y)))
        if len(pts) < 2:
            continue
        if len(pts) > 2 and pts[0] == pts[-1]:
            pts = pts[:-1]

        attribs = {"layer": entity.dxf.layer or "0"}
        color = getattr(entity.dxf, "color", None)
        if color not in (None, 256):
            attribs["color"] = color
        linetype = getattr(entity.dxf, "linetype", None)
        if linetype:
            attribs["linetype"] = linetype

        poly = msp.add_lwpolyline(pts, format="xy", dxfattribs=attribs)
        poly.closed = True
        _copy_entity_xdata(entity, poly)
        to_delete.append(entity)
        promoted += 1

    for entity in to_delete:
        msp.delete_entity(entity)
    return promoted


def normalize_hops_preview_dxf(b64_text: str) -> tuple[str, bytes, bytes, dict]:
    """
    Decode Hops 2DViewerContent, join endpoint-connected curves into closed
    LWPOLYLINE, fix drawing limits, and return normalized preview text/bytes.
    """
    from boundary_detection import apply_curve_join_to_document, resolve_preview_join_tolerance

    raw_bytes = decode_base64_dxf_bytes(b64_text)
    doc = _read_doc_from_bytes(raw_bytes)
    tolerance = resolve_preview_join_tolerance(doc)
    joined_count = apply_curve_join_to_document(doc, tolerance=tolerance)
    promoted_count = _promote_closed_polylines(doc)
    _finalize_preview_doc_header(doc)
    normalized_bytes = _doc_to_bytes(doc)
    normalized_text = normalized_bytes.decode("utf-8", errors="replace")
    stats = {
        "rawSize": len(raw_bytes),
        "cleanSize": len(normalized_bytes),
        "entityCount": _entity_count(doc),
        "joinTolerance": tolerance,
        "joinedCount": joined_count,
        "promotedPolylineCount": promoted_count,
    }
    return normalized_text, normalized_bytes, raw_bytes, stats


def merge_hops_preview_part_dxfs(part_normalized_bytes: list[bytes]) -> bytes:
    """Append each normalized per-part preview DXF into one sheet model."""
    import ezdxf

    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    for raw_bytes in part_normalized_bytes:
        if not raw_bytes:
            continue
        part_doc = _read_doc_from_bytes(raw_bytes)
        for entity in part_doc.modelspace():
            msp.add_entity(entity.copy())
    _finalize_preview_doc_header(doc)
    return _doc_to_bytes(doc)


def normalize_hops_preview_dxf_parts(
    b64_texts: list[str],
) -> tuple[list[str], str, bytes, list[bytes], dict]:
    """
    Decode a GH data tree of per-part 2DViewerContent strings, normalize each
    part, merge into one preview DXF for display, and return parallel part texts.
    """
    if not b64_texts:
        raise ValueError("empty per-part preview DXF list")

    part_texts: list[str] = []
    part_bytes: list[bytes] = []
    raw_sizes: list[int] = []
    entity_counts: list[int] = []
    joined_total = 0
    promoted_total = 0
    join_tolerance = None

    for b64_text in b64_texts:
        normalized_text, normalized_bytes, raw_bytes, part_stats = normalize_hops_preview_dxf(
            b64_text
        )
        part_texts.append(normalized_text)
        part_bytes.append(normalized_bytes)
        raw_sizes.append(part_stats.get("rawSize", len(raw_bytes)))
        entity_counts.append(part_stats.get("entityCount", 0))
        joined_total += part_stats.get("joinedCount", 0)
        promoted_total += part_stats.get("promotedPolylineCount", 0)
        if join_tolerance is None:
            join_tolerance = part_stats.get("joinTolerance")

    merged_bytes = merge_hops_preview_part_dxfs(part_bytes)
    merged_text = merged_bytes.decode("utf-8", errors="replace")
    stats = {
        "partCount": len(part_texts),
        "rawSize": sum(raw_sizes),
        "cleanSize": len(merged_bytes),
        "entityCount": sum(entity_counts),
        "joinTolerance": join_tolerance,
        "joinedCount": joined_total,
        "promotedPolylineCount": promoted_total,
    }
    return part_texts, merged_text, merged_bytes, part_bytes, stats


def write_clean_preview_dxf(path: str, raw_bytes: bytes) -> dict[str, int]:
    """
    Normalize Hops preview bytes through ezdxf for Rhino/CAD compatibility.
    Strips bloated OBJECTS sections and fixes drawing limits from geometry extents.
    """
    from boundary_detection import apply_curve_join_to_document, resolve_preview_join_tolerance

    raw_bytes = raw_bytes or b""
    doc = _read_doc_from_bytes(raw_bytes)
    tolerance = resolve_preview_join_tolerance(doc)
    joined_count = apply_curve_join_to_document(doc, tolerance=tolerance)
    promoted_count = _promote_closed_polylines(doc)
    _finalize_preview_doc_header(doc)
    doc.saveas(path)
    return {
        "rawSize": len(raw_bytes),
        "cleanSize": Path(path).stat().st_size,
        "entityCount": _entity_count(doc),
        "joinTolerance": tolerance,
        "joinedCount": joined_count,
        "promotedPolylineCount": promoted_count,
    }


def _append_branch_layers_to_doc(doc, msp, layer_b64: dict[str, str]) -> None:
    """Decode one branch's per-layer base64 DXFs and append entities to doc."""
    import os
    import tempfile

    import ezdxf

    from layer_scheme import (
        GH_OUTPUT_SHEETS,
        LAYER_BORES,
        LAYER_INSIDE,
        LAYER_OUTSIDE,
        LAYER_PLATE,
        LAYER_TEXT,
    )

    layer_order = (
        (LAYER_OUTSIDE, LAYER_OUTSIDE),
        (LAYER_INSIDE, LAYER_INSIDE),
        (LAYER_BORES, LAYER_BORES),
        (LAYER_TEXT, LAYER_TEXT),
        (GH_OUTPUT_SHEETS, LAYER_PLATE),
    )
    for gh_key, dxf_layer in layer_order:
        payload = layer_b64.get(gh_key, "")
        if not str(payload).strip():
            continue
        if dxf_layer not in doc.layers:
            doc.layers.add(dxf_layer)
        fd, temp_path = tempfile.mkstemp(suffix=".dxf")
        try:
            os.write(fd, base64.b64decode(payload))
            os.close(fd)
            fd = None
            src = ezdxf.readfile(temp_path)
        finally:
            if fd is not None:
                os.close(fd)
            if os.path.exists(temp_path):
                os.unlink(temp_path)
        for entity in src.modelspace():
            copied = entity.copy()
            copied.dxf.layer = dxf_layer
            msp.add_entity(copied)


def merge_summoned_layer_dxfs(layer_b64: dict[str, str], output_path: str) -> None:
    """Decode per-layer base64 DXF strings and write one multi-layer flat DXF."""
    import ezdxf

    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    _append_branch_layers_to_doc(doc, msp, layer_b64)
    doc.saveas(output_path)


def merge_summoned_layer_dxfs_multi(
    branches: list[dict[str, str]],
    output_path: str,
) -> None:
    """Merge every data-tree branch into one multi-layer flat DXF."""
    import ezdxf

    doc = ezdxf.new("R2010")
    msp = doc.modelspace()
    for branch_layers in branches:
        _append_branch_layers_to_doc(doc, msp, branch_layers)
    doc.saveas(output_path)


def normalize_summoned_layers_for_export(path: str) -> None:
    """Remap GH flat-output curve layers so boundary_detection admits them."""
    import ezdxf
    from boundary_detection import CURVE_TYPES
    from layer_scheme import ADMITTED_LAYERS, LAYER_PLATE, LAYER_TEXT, SKIP_LAYER_RE

    preserved_layers = ADMITTED_LAYERS | {LAYER_TEXT, LAYER_PLATE}

    doc = ezdxf.readfile(path)
    changed = False
    for entity in doc.modelspace():
        if entity.dxftype() not in CURVE_TYPES:
            continue
        layer = entity.dxf.layer or "0"
        if layer in preserved_layers or SKIP_LAYER_RE.search(layer):
            continue
        entity.dxf.layer = "Outside"
        changed = True
    if changed:
        doc.saveas(path)


def apply_nesting_layer_colors(doc) -> None:
    """Set nesting layer RGB + ACI colors; entities on those layers use BYLAYER color."""
    from layer_scheme import NESTING_LAYER_ACI, NESTING_LAYER_RGB

    for layer_name, rgb in NESTING_LAYER_RGB.items():
        if layer_name not in doc.layers:
            continue
        layer = doc.layers.get(layer_name)
        layer.rgb = rgb
        aci = NESTING_LAYER_ACI.get(layer_name)
        if aci is not None:
            layer.dxf.color = aci

    for entity in doc.modelspace():
        if entity.dxf.layer in NESTING_LAYER_RGB:
            entity.dxf.color = 256


def apply_nesting_layer_colors_to_path(path: str) -> None:
    import ezdxf

    doc = ezdxf.readfile(path)
    apply_nesting_layer_colors(doc)
    doc.saveas(path)


def exclude_layers(doc, layer_names: set[str]) -> None:
    """Remove entities on the given layers and their layer-table entries."""
    if not layer_names:
        return
    msp = doc.modelspace()
    for entity in list(msp):
        if entity.dxf.layer in layer_names:
            msp.delete_entity(entity)
    for layer_name in layer_names:
        if layer_name in doc.layers:
            doc.layers.remove(layer_name)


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


DEFAULT_UNASSIGNED_TEXT_HEIGHT = 50.0


def _decode_base64_dxf(b64_text: str):
    import os
    import tempfile

    import ezdxf

    payload = str(b64_text or "").strip()
    if not payload:
        return None
    fd = None
    temp_path = None
    try:
        fd, temp_path = tempfile.mkstemp(suffix=".dxf")
        os.write(fd, base64.b64decode(payload))
        os.close(fd)
        fd = None
        return ezdxf.readfile(temp_path)
    except Exception:
        return None
    finally:
        if fd is not None:
            os.close(fd)
        if temp_path and os.path.exists(temp_path):
            os.unlink(temp_path)


def _append_text_labels(doc, texts: list[str] | None, text_points: list[dict] | None) -> None:
    from layer_scheme import LAYER_TEXT

    if not texts or not text_points:
        return

    if LAYER_TEXT not in doc.layers:
        doc.layers.add(LAYER_TEXT)

    msp = doc.modelspace()
    count = min(len(texts), len(text_points))
    for index in range(count):
        text = str(texts[index] or "").strip()
        if not text:
            continue
        point = text_points[index] or {}
        x = point.get("x")
        y = point.get("y")
        if x is None or y is None:
            continue
        z = float(point.get("z") or 0.0)
        msp.add_text(
            text,
            dxfattribs={
                "layer": LAYER_TEXT,
                "insert": (float(x), float(y), z),
                "height": DEFAULT_UNASSIGNED_TEXT_HEIGHT,
            },
        )


def write_unassigned_dxf(
    b64_geometry: str,
    output_path: str,
    *,
    texts: list[str] | None = None,
    text_points: list[dict] | None = None,
) -> bool:
    """Decode GH UnassignedDXF geometry, join connected curves, append labels."""
    from boundary_detection import apply_curve_join_to_document

    doc = _decode_base64_dxf(b64_geometry)
    if doc is None:
        return False

    apply_curve_join_to_document(doc)
    _append_text_labels(doc, texts, text_points)
    doc.saveas(output_path)
    return True


if __name__ == "__main__":
    import sys
    path = sys.argv[1] if len(sys.argv) > 1 else "input.dxf"
    encoded = encode_file_to_base64(path)
    out_path = path.rsplit(".", 1)[0] + "_b64.txt"
    Path(out_path).write_text(encoded, encoding="ascii")
    print(f"Encoded {len(encoded)} chars, written to {out_path}")