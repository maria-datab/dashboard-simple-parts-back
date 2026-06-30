#!/usr/bin/env python3
"""Read part metadata from DXF layers; return metadataOverrides for main.run()."""

import argparse
import json
import math
import re
import sys

from block_detection import find_block_inserts
from boundary_detection import (
    LAYER_BOHR,
    LAYER_INSIDE,
    LAYER_OUTSIDE,
    boundaries_for_api,
    find_boundaries,
    find_scheme_outliers,
)

TOLERANCE = 0.01
_MATERIAL_PATTERN = re.compile(r"Material\s*[=:]\s*(.+)", re.IGNORECASE)


def _dist(a, b):
    dx = a[0] - b[0]
    dy = a[1] - b[1]
    return math.sqrt(dx * dx + dy * dy)


def _max_y(pts):
    return max(p[1] for p in pts)


def _center(pts):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return ((min(xs) + max(xs)) * 0.5, (min(ys) + max(ys)) * 0.5)


def _inside(pts, x, y, tol):
    if len(pts) < 3:
        return False
    inside = False
    n = len(pts)
    j = n - 1
    for i in range(n):
        xi, yi = pts[i]
        xj, yj = pts[j]
        if ((yi > y) != (yj > y)) and (x < (xj - xi) * (y - yi) / (yj - yi) + xi):
            inside = not inside
        j = i
    if inside:
        return True
    tol_sq = tol * tol
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        dx, dy = x1 - x0, y1 - y0
        if dx == 0.0 and dy == 0.0:
            ddx, ddy = x - x0, y - y0
        else:
            t = max(0.0, min(1.0, ((x - x0) * dx + (y - y0) * dy) / (dx * dx + dy * dy)))
            ddx = x - (x0 + t * dx)
            ddy = y - (y0 + t * dy)
        if ddx * ddx + ddy * ddy <= tol_sq:
            return True
    return False


def _dist_point_to_segment_sq(px, py, x0, y0, x1, y1):
    dx = x1 - x0
    dy = y1 - y0
    if dx == 0.0 and dy == 0.0:
        ddx = px - x0
        ddy = py - y0
        return ddx * ddx + ddy * ddy
    t = max(0.0, min(1.0, ((px - x0) * dx + (py - y0) * dy) / (dx * dx + dy * dy)))
    ddx = px - (x0 + t * dx)
    ddy = py - (y0 + t * dy)
    return ddx * ddx + ddy * ddy


def _closest_dist_to_boundary(pts, x, y):
    if len(pts) < 2:
        return float("inf")
    min_sq = float("inf")
    n = len(pts)
    for i in range(n):
        x0, y0 = pts[i]
        x1, y1 = pts[(i + 1) % n]
        dist_sq = _dist_point_to_segment_sq(x, y, x0, y0, x1, y1)
        if dist_sq < min_sq:
            min_sq = dist_sq
    return math.sqrt(min_sq)


def _text_inside_any_exterior(exterior, x, y, tol):
    return any(_inside(b["pts"], x, y, tol) for b in exterior)


def _load_dxf(path):
    import ezdxf

    try:
        return ezdxf.readfile(path)
    except Exception:
        from ezdxf.recover import readfile

        doc, auditor = readfile(path)
        if auditor.has_errors:
            print("Warning: DXF recovered with errors in {}".format(path), file=sys.stderr)
        return doc


def extract_serial_any(txt):
    val = txt.strip()
    return val if val else None


_AMOUNT_STK = re.compile(r"Stk\.?|Stück", re.IGNORECASE)
_AMOUNT_X = re.compile(r"^\s*(\d+)\s*x\s*$", re.IGNORECASE)


def _is_amount_text(text):
    stripped = text.strip()
    if _AMOUNT_STK.search(stripped):
        return True
    return bool(_AMOUNT_X.match(stripped))


def _clean_material_value(raw):
    value = raw.strip()
    if not value:
        return ""
    value = re.split(r"\\P", value, maxsplit=1)[0].strip()
    return value


def _material_from_text(text):
    match = _MATERIAL_PATTERN.search(text)
    if not match:
        return ""
    return _clean_material_value(match.group(1))


def find_file_material(texts):
    """Return a single material from Material= / Material: labels in file text, or empty string."""
    found = []
    for t in texts:
        val = _material_from_text(t["text"])
        if val:
            found.append(val)
    if not found:
        return ""

    unique = []
    seen = set()
    for value in found:
        key = re.sub(r"\s+", "", value).lower()
        if key in seen:
            continue
        seen.add(key)
        unique.append(value)
    if len(unique) == 1:
        return unique[0]
    return ""


def split_shared_layer_texts(texts):
    serial_texts = []
    amount_texts = []
    for t in texts:
        if _is_amount_text(t["text"]):
            amount_texts.append(t)
        else:
            serial_texts.append(t)
    return serial_texts, amount_texts


def _boundary_on_layer(boundary, layer):
    return any(m["layer"] == layer for m in boundary["members"])


def _separate_nested_exteriors(boundaries, tol):
    outer = []
    nested = []
    for b in boundaries:
        cx, cy = _center(b["pts"])
        if any(
            other["id"] != b["id"] and _inside(other["pts"], cx, cy, tol)
            for other in boundaries
        ):
            nested.append(b)
        else:
            outer.append(b)
    return outer, nested


def _bbox_diagonal(pts):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return math.hypot(max(xs) - min(xs), max(ys) - min(ys))


def _extract_amount(text):
    stripped = text.strip()
    x_match = _AMOUNT_X.match(stripped)
    if x_match:
        return x_match.group(1)
    match = re.search(r"(\d+)", stripped)
    return match.group(1) if match else ""


def _x_aligned_amount(amount_texts, serial_x, serial_y, x_tolerance):
    candidates = [t for t in amount_texts if abs(t["x"] - serial_x) <= x_tolerance]
    if not candidates:
        return None
    below = [t for t in candidates if t["y"] <= serial_y + x_tolerance]
    pool = below if below else candidates
    return min(pool, key=lambda t: abs(t["y"] - serial_y))


def _assign_amount_for_boundary(ext, amount_texts, tolerance, text_position, serial_ref):
    amount = ""
    matched_t = None

    if text_position == "inside":
        for t in amount_texts:
            if _inside(ext["pts"], t["x"], t["y"], tolerance):
                extracted = _extract_amount(t["text"])
                if not extracted:
                    continue
                amount = extracted
                matched_t = t
                break

        if not amount and serial_ref:
            paired = _x_aligned_amount(
                amount_texts,
                serial_ref["x"],
                serial_ref["y"],
                max(tolerance * 100, 1.0),
            )
            if paired:
                extracted = _extract_amount(paired["text"])
                if extracted:
                    amount = extracted
                    matched_t = paired

        if not amount and amount_texts:
            center = _center(ext["pts"])
            max_dist = max(_bbox_diagonal(ext["pts"]) * 2.0, 500.0)
            within = [
                t for t in amount_texts
                if _dist((t["x"], t["y"]), center) <= max_dist
            ]
            if within:
                closest = min(within, key=lambda t: _dist((t["x"], t["y"]), center))
                extracted = _extract_amount(closest["text"])
                if extracted:
                    amount = extracted
                    matched_t = closest
    else:
        outside = [
            t for t in amount_texts
            if not _inside(ext["pts"], t["x"], t["y"], tolerance)
        ]
        if outside:
            closest = min(
                outside,
                key=lambda t: _closest_dist_to_boundary(ext["pts"], t["x"], t["y"]),
            )
            extracted = _extract_amount(closest["text"])
            if extracted:
                amount = extracted
                matched_t = closest

    return amount, matched_t


def _assign_serials_outside(exterior, serial_texts, tol):
    serials = {}
    serial_refs = {}
    used_handles = set()

    for b in exterior:
        best_t = None
        best_dist = float("inf")
        for t in serial_texts:
            if t["handle"] in used_handles:
                continue
            serial = extract_serial_any(t["text"])
            if not serial:
                continue
            if _text_inside_any_exterior(exterior, t["x"], t["y"], tol):
                continue
            dist = _closest_dist_to_boundary(b["pts"], t["x"], t["y"])
            if dist < best_dist:
                best_dist = dist
                best_t = t
        if best_t:
            serials[b["id"]] = extract_serial_any(best_t["text"])
            serial_refs[b["id"]] = best_t
            used_handles.add(best_t["handle"])

    return serials, serial_refs


def _assign_serials_inside(exterior, serial_texts, tol):
    serials = {}
    serial_refs = {}
    for t in serial_texts:
        serial = extract_serial_any(t["text"])
        if not serial:
            continue
        assigned = next(
            (
                b
                for b in exterior
                if b["id"] not in serials
                and _inside(b["pts"], t["x"], t["y"], tol)
            ),
            None,
        )
        if assigned:
            serials[assigned["id"]] = serial
            serial_refs[assigned["id"]] = t

    assigned_handles = {t["handle"] for t in serial_refs.values()}
    leftover = [
        t for t in serial_texts
        if extract_serial_any(t["text"]) and t["handle"] not in assigned_handles
    ]
    for b in exterior:
        if b["id"] in serials:
            continue
        center = _center(b["pts"])
        max_dist = max(_bbox_diagonal(b["pts"]) * 2.0, 500.0)
        within = [
            t for t in leftover
            if _dist((t["x"], t["y"]), center) <= max_dist
        ]
        if not within:
            continue
        closest = min(within, key=lambda t: _dist((t["x"], t["y"]), center))
        serials[b["id"]] = extract_serial_any(closest["text"])
        serial_refs[b["id"]] = closest
        leftover.remove(closest)

    return serials, serial_refs


def _write_boundary_overrides(overrides, boundary, meta):
    overrides[boundary["id"]] = dict(meta)
    for handle in boundary["member_handles"]:
        overrides[handle] = dict(meta)


def _collect_all_texts(doc):
    texts = []
    for entity in doc.modelspace():
        dxftype = entity.dxftype()
        if dxftype not in ("TEXT", "MTEXT"):
            continue
        text = entity.dxf.text.strip() if dxftype == "TEXT" else entity.plain_text().strip()
        if not text:
            continue
        ins = entity.dxf.insert
        texts.append({
            "handle": str(entity.dxf.handle),
            "text": text,
            "x": float(ins.x),
            "y": float(ins.y),
        })
    return sorted(texts, key=lambda t: (-t["y"], t["x"]))


def _normalize_text_position(text_position, serial_position=None):
    raw = serial_position if serial_position is not None else text_position
    if raw in ("inside", "outside"):
        return raw
    if raw == "above":
        return "outside"
    return "inside"


def inspect(
    path,
    text_position="inside",
    tolerance=TOLERANCE,
    *,
    serial_position=None,
    **_ignored,
):
    text_position = _normalize_text_position(text_position, serial_position)
    doc = _load_dxf(path)
    all_boundaries = find_boundaries(doc, tolerance)
    scheme_outliers = find_scheme_outliers(doc)

    all_texts = _collect_all_texts(doc)
    file_material = find_file_material(all_texts)
    serial_texts, amount_texts = split_shared_layer_texts(all_texts)
    amount_texts = list(amount_texts)

    exterior_candidates = [b for b in all_boundaries if _boundary_on_layer(b, LAYER_OUTSIDE)]
    exterior, nested_exterior = _separate_nested_exteriors(exterior_candidates, tolerance)
    exterior = sorted(exterior, key=lambda b: (-_max_y(b["pts"]), _center(b["pts"])[0]))

    inside_boundaries = [b for b in all_boundaries if _boundary_on_layer(b, LAYER_INSIDE)]
    drill_boundaries = [b for b in all_boundaries if _boundary_on_layer(b, LAYER_BOHR)]
    inner = nested_exterior + inside_boundaries + drill_boundaries

    if text_position == "inside":
        serials, serial_refs = _assign_serials_inside(exterior, serial_texts, tolerance)
    else:
        serials, serial_refs = _assign_serials_outside(exterior, serial_texts, tolerance)

    overrides = {}

    for ext in exterior:
        amount, matched_t = _assign_amount_for_boundary(
            ext,
            amount_texts,
            tolerance,
            text_position,
            serial_refs.get(ext["id"]),
        )

        if matched_t:
            amount_texts.remove(matched_t)

        meta = {
            "nr": serials.get(ext["id"], ""),
            "mat": file_material,
            "anz": amount,
        }
        _write_boundary_overrides(overrides, ext, meta)

        for inner_b in inner:
            cx, cy = _center(inner_b["pts"])
            if _inside(ext["pts"], cx, cy, tolerance):
                _write_boundary_overrides(overrides, inner_b, meta)

    return {
        "metadataOverrides": overrides,
        "fileMaterial": file_material or None,
        "blockInserts": find_block_inserts(doc),
        "boundaries": boundaries_for_api(doc, tolerance, raw=all_boundaries),
        "schemeOutliers": scheme_outliers,
    }


def main():
    parser = argparse.ArgumentParser(description="Inspect DXF part metadata from layers.")
    parser.add_argument("path", help="Input DXF file")
    parser.add_argument(
        "--text-position",
        choices=("inside", "outside", "above"),
        default="inside",
        help="Metadata text placement relative to part boundary (above is legacy alias for outside)",
    )
    parser.add_argument("--tolerance", type=float, default=TOLERANCE)
    args = parser.parse_args()

    result = inspect(
        args.path,
        text_position=args.text_position,
        tolerance=args.tolerance,
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
