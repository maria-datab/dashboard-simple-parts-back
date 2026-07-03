#!/usr/bin/env python3
"""
Read client DXF with embedded curve metadata (Nr/Mat/Anz on each polyline),
export quantity-based CNC DXFs and CSV reports.

Metadata is read from the single XData block on each curve entity (any app
name). Fixed keys Nr, Mat, Anz; each key's value is the tag immediately
following it in the XData stream.

Usage:
    1) Set INPUT_DXF, OUTPUT_DIR and other values in SETTINGS.
    2) From repo root: pipenv install && pipenv run export
       Or from this folder: pipenv run python main.py

OUTPUT_DIR must already exist.
"""

import os
import re
import csv
import math
import sys
from dxf_writer import point3d, point3d_distance_to, write_primitives_to_dxf

# ------------------------------------------------------------
# SETTINGS
# ------------------------------------------------------------

_LAYERS = ("OUTSIDE_MASS_T201_Z10", "OUTSIDE_MASS_FINAL_T202_ZM02")

MATERIAL_LAYERS = {
    "1-schicht": _LAYERS,
    "2-schicht": _LAYERS,
    "3-schicht": _LAYERS,
}
DEFAULT_LAYERS = _LAYERS

CSV_EXPORTS = "exported_dxf_files.csv"
CSV_PARTS = "parts_overview.csv"
CSV_WARNINGS = "assignment_warnings.csv"

DEFAULT_TOLERANCE = 0.01

METADATA_KEYS = frozenset({"Nr", "Mat", "Anz"})
XDATA_VALUE_CODES = frozenset({1000, 1040, 1070, 1071})

# Source DXF file:
INPUT_DXF = r"c:\Users\maria\Documents\GitHub\simple-parts-back\rhino-independent-code\input\ClientInputExample-w-metadata.dxf"

# Output folder for DXF and CSV files (must already exist):
OUTPUT_DIR = r"c:\Users\maria\Documents\GitHub\simple-parts-back\rhino-independent-code\output\metadata"


# ------------------------------------------------------------
# HELPERS
# ------------------------------------------------------------

def normalize_material(value):
    if value is None:
        return ""
    return re.sub(r"\s+", "", str(value)).strip().lower()


def safe_filename(name):
    name = re.sub(r"\s+", "", str(name or "")).strip()
    name = re.sub(r'[\\/:*?"<>|]', "_", name)
    return name or "UNNAMED"

def get_entity_xdata_tags(entity):
    """Return XData tags from the single XData block on an entity. An entity is an element read by ezdxf."""
    # DXF entities may not expose XData at all (e.g. plain geometry with no app data).
    try:
        xdata = entity.xdata
    except AttributeError:
        return []
    if not xdata:
        return []

    # ezdxf stores XData per registered app name in xdata.data (dict: app_name -> tags).
    data = getattr(xdata, "data", None)
    if not data:
        return []

    # We expect exactly one XData block; take its app name (the name itself is not parsed).
    app_name = next(iter(data))
    try:
        tags = entity.get_xdata(app_name)
    except (AttributeError, KeyError):
        return []

    # Flatten to (DXF group code, value) pairs in stream order for downstream parsing.
    return [(tag.code, tag.value) for tag in tags]


def read_curve_metadata(entity):
    """Read Nr/Mat/Anz from the entity's XData (key followed by value tag)."""
    tags = get_entity_xdata_tags(entity)
    if not tags:
        return {}

    metadata = {}
    for i, (code, value) in enumerate(tags):
        # A metadata key is a string tag (1000) whose value is Nr, Mat, or Anz.
        if code != 1000 or value not in METADATA_KEYS:
            continue
        # Keys must be immediately followed by their value tag in the XData stream.
        if i + 1 >= len(tags):
            continue
        next_code, next_val = tags[i + 1]
        # Value may be string (1000), real (1040), or int (1070/1071); see XDATA_VALUE_CODES.
        if next_code not in XDATA_VALUE_CODES:
            continue
        metadata[value] = str(next_val).strip()

    return metadata


def write_csv(path, headers, rows):
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        writer = csv.writer(f, delimiter=";")
        writer.writerow(headers)
        for row in rows:
            writer.writerow(["" if value is None else str(value) for value in row])


# ------------------------------------------------------------
# DXF READER
# ------------------------------------------------------------

def _dxf_point3d(vec):
    return point3d(float(vec.x), float(vec.y), float(getattr(vec, "z", 0.0) or 0.0))


def _flatten_entity_xy(entity, tolerance):
    from ezdxf import path as ezpath

    p = ezpath.make_path(entity)
    return [(float(v.x), float(v.y)) for v in p.flattening(distance=tolerance)]


def _entity_export_primitives(entity, tolerance):
    dxftype = entity.dxftype()

    if dxftype == "LINE":
        return [
            ("LINE", _dxf_point3d(entity.dxf.start), _dxf_point3d(entity.dxf.end))
        ]

    if dxftype == "CIRCLE":
        return [
            (
                "CIRCLE",
                _dxf_point3d(entity.dxf.center),
                float(entity.dxf.radius),
            )
        ]

    if dxftype == "ARC":
        center = entity.dxf.center
        radius = float(entity.dxf.radius)
        cx = float(center.x)
        cy = float(center.y)
        start_deg = math.degrees(
            math.atan2(float(entity.start_point.y) - cy, float(entity.start_point.x) - cx)
        ) % 360.0
        end_deg = math.degrees(
            math.atan2(float(entity.end_point.y) - cy, float(entity.end_point.x) - cx)
        ) % 360.0

        return [
            ("ARC", _dxf_point3d(center), radius, start_deg, end_deg)
        ]

    if dxftype == "LWPOLYLINE":
        pts_2d = [(float(x), float(y)) for x, y, *_ in entity.get_points("xyseb")]
        z = float(getattr(entity.dxf, "elevation", 0.0) or 0.0)
        closed = bool(entity.closed)

        if closed and len(pts_2d) > 1 and pts_2d[0] == pts_2d[-1]:
            pts_2d = pts_2d[:-1]

        return [("LWPOLYLINE", pts_2d, closed, z)]

    if dxftype in ("POLYLINE", "POLYLINE3D"):
        pts = [_dxf_point3d(v.dxf.location) for v in entity.vertices]
        closed = bool(entity.is_closed)

        if closed and len(pts) > 1 and point3d_distance_to(pts[0], pts[-1]) <= tolerance:
            pts = pts[:-1]

        return [("POLYLINE3D", pts, closed)]

    boundary = _flatten_entity_xy(entity, tolerance)

    if len(boundary) < 2:
        return []

    pts = [point3d(x, y, 0.0) for x, y in boundary]
    return [("POLYLINE3D", pts, True)]


def _entity_is_closed_boundary(entity):
    dxftype = entity.dxftype()

    if dxftype == "CIRCLE":
        return True

    if dxftype == "LWPOLYLINE":
        return bool(entity.closed)

    if dxftype in ("POLYLINE", "POLYLINE3D"):
        return bool(entity.is_closed)

    if dxftype == "ELLIPSE":
        return True

    return False


def read_dxf(path, tolerance=DEFAULT_TOLERANCE):
    import ezdxf
    from block_detection import find_block_inserts
    from boundary_detection import find_boundaries

    try:
        doc = ezdxf.readfile(path)
    except Exception:
        from ezdxf.recover import readfile

        doc, auditor = readfile(path)

        if auditor.has_errors:
            print("Warning: DXF recovered with errors in {}".format(path))

    block_inserts = find_block_inserts(doc)
    for entity in doc.modelspace().query("CIRCLE"):
        if (entity.dxf.layer or "0") != "Bohr":
            continue
        handle = str(entity.dxf.handle)
        center = entity.dxf.center
        block_inserts.append({
            "id": handle,
            "handle": handle,
            "name": "DRILL",
            "layer": "Bohr",
            "x": float(center.x),
            "y": float(center.y),
            "rotation": 0.0,
            "xScale": 1.0,
            "yScale": 1.0,
            "radius": float(entity.dxf.radius),
        })
    curves = []

    for boundary in find_boundaries(doc, tolerance):
        curve_id = boundary["id"]
        print(
            "handle={} members={} metadata=Nr={} Mat={} Anz={}".format(
                curve_id,
                ",".join(boundary["member_handles"]),
                boundary["nr"],
                boundary["mat"],
                boundary["anz"],
            )
        )
        curves.append({
            "id": curve_id,
            "member_handles": boundary["member_handles"],
            "is_composite": boundary["is_composite"],
            "majority_layer": boundary["majority_layer"],
            "layer_outliers": boundary["layer_outliers"],
            "has_layer_outliers": boundary["has_layer_outliers"],
            "export_primitives": boundary["export_primitives"],
            "pts": boundary["pts"],
            "nr": boundary["nr"],
            "mat": boundary["mat"],
            "anz": boundary["anz"],
        })

    return curves, block_inserts


# ------------------------------------------------------------
# EXPORT
# ------------------------------------------------------------

CSV_HEADERS_EXPORTS = [
    "DXF Filename", "Full Path", "Part Name", "Export Number",
    "Total Quantity", "Material", "Layer 1", "Layer 2", "Status",
]

CSV_HEADERS_PARTS = [
    "Part Name", "Quantity", "Material", "Original Curve DXF Handle",
    "Member Handles", "Layer Outliers", "Metadata",
]

CSV_HEADERS_WARNINGS = [
    "Original Curve DXF Handle", "Part Name", "Quantity",
    "Material", "Problem", "Metadata",
]


def export_two_layer_dxf(filepath, export_primitives, tolerance, layer_rough, layer_final, material):
    if os.path.exists(filepath):
        try:
            os.remove(filepath)
        except OSError:
            pass

    success = write_primitives_to_dxf(
        filepath,
        [(export_primitives, layer_rough), (export_primitives, layer_final)],
        tol=tolerance,
        material=material,
    )

    return "OK_CUSTOM_DXF_WRITER" if success else "FAILED"


def _append_markers(path, markers):
    if not markers:
        return
    import ezdxf
    from boundary_detection import LAYER_BOHR

    doc = ezdxf.readfile(path)
    msp = doc.modelspace()
    crosses = [m for m in markers if not m.get("radius")]
    circles = [m for m in markers if m.get("radius")]

    if circles:
        if LAYER_BOHR not in doc.layers:
            doc.layers.new(LAYER_BOHR)
        for marker in circles:
            msp.add_circle(
                (marker["x"], marker["y"]),
                float(marker["radius"]),
                dxfattribs={"layer": LAYER_BOHR},
            )

    if crosses:
        if "BLOCK_MARKERS" not in doc.layers:
            doc.layers.new("BLOCK_MARKERS")
        if "CROSS" not in doc.blocks:
            blk = doc.blocks.new("CROSS")
            h = 20.0
            blk.add_line((-h, 0), (h, 0))
            blk.add_line((0, -h), (0, h))
        for ins in crosses:
            msp.add_blockref(
                "CROSS",
                (ins["x"], ins["y"]),
                dxfattribs={"layer": "BLOCK_MARKERS", "rotation": ins.get("rotation") or 0},
            )

    doc.saveas(path)


def _append_cross_markers(path, inserts):
    _append_markers(path, inserts)


def is_complete_metadata(nr, anz, mat):
    if not nr or safe_filename(nr) == "UNNAMED":
        return False
    if not str(mat or "").strip():
        return False
    if not str(anz or "").strip():
        return False
    return True


def _group_export_items_by_name(items):
    """Merge boundaries that share the same part name (Nr) into one export."""
    buckets = {}
    order = []

    for item in items:
        name = item["name"]
        if name not in buckets:
            buckets[name] = {
                "name": name,
                "mat": item["mat"],
                "quantity": item["quantity"],
                "export_primitives": [],
                "markers": [],
                "curve_ids": [],
                "quantity_conflict": False,
            }
            order.append(name)

        bucket = buckets[name]
        bucket["export_primitives"].extend(item["export_primitives"])
        bucket["markers"].extend(item["markers"])
        bucket["curve_ids"].append(item["curve_id"])
        if item["quantity"] != bucket["quantity"]:
            bucket["quantity_conflict"] = True

    return [buckets[name] for name in order]


def run(input_path, output_dir, tolerance, metadata_overrides=None, default_material=None, only_complete=False):
    if not os.path.isfile(input_path):
        print("Input file not found: {}".format(input_path))
        return 1

    from dxf_manual_inspector import _inside

    curves, block_inserts = read_dxf(input_path, tolerance)

    if not curves:
        print("No part boundaries found.")
        return 1

    block_by_curve = {c["id"]: [] for c in curves}
    for block in block_inserts:
        best_id = None
        best_area = None
        for curve in curves:
            if not _inside(curve["pts"], block["x"], block["y"], tolerance):
                continue
            xs = [p[0] for p in curve["pts"]]
            ys = [p[1] for p in curve["pts"]]
            area = (max(xs) - min(xs)) * (max(ys) - min(ys))
            if best_area is None or area < best_area:
                best_id = curve["id"]
                best_area = area
        if best_id:
            block_by_curve[best_id].append(block)

    parts_rows = []
    warning_rows = []
    groups = {}
    exported_count = 0
    failed_export_count = 0

    for curve in curves:
        curve_id = curve["id"]
        member_handles = curve.get("member_handles", [curve_id])
        ov = dict((metadata_overrides or {}).get(curve_id, {}))
        for handle in member_handles:
            for key, val in (metadata_overrides or {}).get(handle, {}).items():
                if val and not ov.get(key):
                    ov[key] = val
        nr = ov.get("nr") or curve["nr"]
        mat = ov.get("mat") or curve["mat"]
        anz = ov.get("anz") or curve["anz"]
        if not mat and default_material:
            mat = default_material
        meta_str = "Nr={} | Anz={} | Mat={}".format(nr, anz, mat)

        name = safe_filename(nr)
        missing = []

        if not nr or name == "UNNAMED":
            name = "UNNAMED_{}".format(curve_id[:8])
            missing.append("NR")
        if not anz:
            missing.append("ANZ")
        if not mat:
            missing.append("MAT")

        qty_match = re.search(r"\d+", str(anz))
        quantity = int(qty_match.group(0)) if qty_match else 1
        if quantity < 1:
            quantity = 1

        if missing:
            warning_rows.append([
                curve_id, name, quantity, mat, ", ".join(missing), meta_str,
            ])

        outlier_str = ""
        if curve.get("has_layer_outliers"):
            outlier_str = "; ".join(
                "{}@{}".format(o["handle"], o["layer"])
                for o in curve.get("layer_outliers", [])
            )
            warning_rows.append([
                curve_id, name, quantity, mat, "FOREIGN_LINE: {}".format(outlier_str), meta_str,
            ])

        parts_rows.append([
            name, quantity, mat, curve_id,
            ",".join(curve.get("member_handles", [curve_id])),
            outlier_str,
            meta_str,
        ])

        if not mat:
            continue

        if only_complete and not is_complete_metadata(nr, anz, mat):
            warning_rows.append([
                curve_id, name, quantity, mat, "SKIPPED_INCOMPLETE", meta_str,
            ])
            continue

        if not curve["export_primitives"]:
            warning_rows.append([
                curve_id, name, quantity, mat, "NO_EXPORT_GEOMETRY", meta_str,
            ])
            continue

        norm = normalize_material(mat)
        if norm not in groups:
            groups[norm] = {
                "folder": safe_filename(mat),
                "layers": MATERIAL_LAYERS.get(norm, DEFAULT_LAYERS),
                "items": [],
            }

        groups[norm]["items"].append({
            "curve_id": curve_id,
            "name": name,
            "quantity": quantity,
            "mat": mat,
            "export_primitives": curve["export_primitives"],
            "markers": block_by_curve.get(curve_id, []),
        })

    export_root = os.path.join(output_dir, "Export")

    for norm_key, group in groups.items():
        layer_rough, layer_final = group["layers"]
        mat_dir = os.path.join(export_root, group["folder"])
        os.makedirs(mat_dir, exist_ok=True)

        exported_rows = []
        for item in _group_export_items_by_name(group["items"]):
            if item["quantity_conflict"]:
                warning_rows.append([
                    ",".join(item["curve_ids"]),
                    item["name"],
                    item["quantity"],
                    item["mat"],
                    "MERGED_EXPORT: conflicting Anz across boundaries with same Nr",
                    "",
                ])

            for i in range(1, item["quantity"] + 1):
                filename = "{}_{}.dxf".format(item["name"], i)
                filepath = os.path.join(mat_dir, filename)
                status = export_two_layer_dxf(
                    filepath,
                    item["export_primitives"],
                    tolerance,
                    layer_rough,
                    layer_final,
                    item["mat"],
                )

                exported_rows.append([
                    filename, filepath, item["name"], i, item["quantity"], item["mat"],
                    layer_rough, layer_final, status,
                ])

                if status.startswith("OK"):
                    exported_count += 1
                    _append_markers(filepath, item["markers"])
                else:
                    failed_export_count += 1

        group_parts = [r for r in parts_rows if normalize_material(r[2]) == norm_key]
        group_warnings = [r for r in warning_rows if normalize_material(r[3]) == norm_key]

        write_csv(os.path.join(mat_dir, CSV_EXPORTS), CSV_HEADERS_EXPORTS, exported_rows)
        write_csv(os.path.join(mat_dir, CSV_PARTS), CSV_HEADERS_PARTS, group_parts)
        write_csv(os.path.join(mat_dir, CSV_WARNINGS), CSV_HEADERS_WARNINGS, group_warnings)

    print("Done.")
    print("Part boundaries found: {}".format(len(curves)))
    print("Materials exported: {}".format(len(groups)))
    print("DXFs exported: {}".format(exported_count))
    print("DXFs failed: {}".format(failed_export_count))
    print("Export root: {}".format(export_root))

    return 0 if failed_export_count == 0 else 1


def main():
    return run(INPUT_DXF, OUTPUT_DIR, DEFAULT_TOLERANCE)


if __name__ == "__main__":
    sys.exit(main())
