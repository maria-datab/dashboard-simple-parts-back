#!/usr/bin/env python3
"""Read part metadata from DXF layers; return metadataOverrides for main.run()."""

import argparse
import json
import math
import re
import sys

from block_detection import find_block_inserts
from boundary_detection import boundaries_for_api, find_boundaries

MATERIAL = "FunderMAX"
TOLERANCE = 0.01

DEFAULT_EXTERIOR_LAYER = "ANSICHT Paneel"
DEFAULT_SERIAL_LAYER = "ANSICHT Paneel Positionsnummer"
DEFAULT_AMOUNT_LAYER = "ANSICHT Paneel Positionsnummer"
DEFAULT_DRILL_LAYER = "FERTIGUNG Bohrungen"


def _dist(a, b):
    dx = a[0] - b[0]
    dy = a[1] - b[1]
    return math.sqrt(dx * dx + dy * dy)


def _max_y(pts):
    return max(p[1] for p in pts)


def _top_left(pts, tol):
    max_y = _max_y(pts)
    top = [p for p in pts if abs(p[1] - max_y) < tol]
    return min(top, key=lambda p: p[0])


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


def extract_serial(txt):
    match = re.search(r"(?<!\S)(\d+)(?!\S)", txt)
    if match:
        return match.group(1)
    match = re.search(r"Pos\.?\s*(\d+)", txt)
    if match:
        return match.group(1)
    return None


def extract_serial_any(txt):
    val = txt.strip()
    return val if val else None


def split_shared_layer_texts(texts):
    amount_keywords = re.compile(r"Stk\.|Stück", re.IGNORECASE)
    serial_texts = []
    amount_texts = []
    for t in texts:
        if amount_keywords.search(t["text"]):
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
    match = re.search(r"(\d+)", text.strip())
    return match.group(1) if match else ""


def _x_aligned_amount(amount_texts, serial_x, serial_y, x_tolerance):
    candidates = [t for t in amount_texts if abs(t["x"] - serial_x) <= x_tolerance]
    if not candidates:
        return None
    below = [t for t in candidates if t["y"] <= serial_y + x_tolerance]
    pool = below if below else candidates
    return min(pool, key=lambda t: abs(t["y"] - serial_y))


def _assign_amount_for_boundary(ext, amount_texts, tolerance, serial_position, serial_ref):
    amount = ""
    matched_t = None

    for t in amount_texts:
        if _inside(ext["pts"], t["x"], t["y"], tolerance):
            extracted = _extract_amount(t["text"])
            if not extracted:
                continue
            amount = extracted
            matched_t = t
            break

    if not amount and serial_position == "inside" and serial_ref:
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

    return amount, matched_t


def _assign_serials_above(exterior, serial_texts, tol):
    serials = {}
    for t in serial_texts:
        serial = extract_serial(t["text"])
        if not serial:
            continue
        t_pt = (t["x"], t["y"])
        candidates = sorted(
            [b for b in exterior if b["id"] not in serials],
            key=lambda b: _dist(t_pt, _top_left(b["pts"], tol)),
        )
        assigned = next((b for b in candidates if t_pt[1] >= _max_y(b["pts"])), None)
        if assigned:
            serials[assigned["id"]] = serial
    return serials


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


def inspect(
    path,
    exterior_layer=DEFAULT_EXTERIOR_LAYER,
    serial_layer=DEFAULT_SERIAL_LAYER,
    amount_layer=DEFAULT_AMOUNT_LAYER,
    drill_layer=DEFAULT_DRILL_LAYER,
    serial_position="inside",
    tolerance=TOLERANCE,
):
    doc = _load_dxf(path)
    all_boundaries = find_boundaries(doc, tolerance)
    texts_by_layer = {}

    for entity in doc.modelspace():
        layer = entity.dxf.layer
        dxftype = entity.dxftype()

        if dxftype in ("TEXT", "MTEXT"):
            text = entity.dxf.text.strip() if dxftype == "TEXT" else entity.plain_text().strip()
            if not text:
                continue
            ins = entity.dxf.insert
            texts_by_layer.setdefault(layer, []).append({
                "handle": str(entity.dxf.handle),
                "text": text,
                "x": float(ins.x),
                "y": float(ins.y),
            })

    exterior_candidates = [b for b in all_boundaries if _boundary_on_layer(b, exterior_layer)]
    exterior, nested_exterior = _separate_nested_exteriors(exterior_candidates, tolerance)
    exterior = sorted(exterior, key=lambda b: (-_max_y(b["pts"]), _center(b["pts"])[0]))

    drill_boundaries = [b for b in all_boundaries if _boundary_on_layer(b, drill_layer)]
    inner = nested_exterior + drill_boundaries

    if serial_layer == amount_layer and serial_position == "inside":
        all_texts = sorted(
            texts_by_layer.get(serial_layer, []),
            key=lambda t: (-t["y"], t["x"]),
        )
        serial_texts, amount_texts = split_shared_layer_texts(all_texts)
        amount_texts = list(amount_texts)
    else:
        serial_texts = sorted(
            texts_by_layer.get(serial_layer, []),
            key=lambda t: (-t["y"], t["x"]),
        )
        amount_texts = list(texts_by_layer.get(amount_layer, []))

    if serial_position == "inside":
        serials, serial_refs = _assign_serials_inside(exterior, serial_texts, tolerance)
    else:
        serials = _assign_serials_above(exterior, serial_texts, tolerance)
        serial_refs = {}

    overrides = {}

    for ext in exterior:
        amount, matched_t = _assign_amount_for_boundary(
            ext,
            amount_texts,
            tolerance,
            serial_position,
            serial_refs.get(ext["id"]),
        )

        if matched_t:
            amount_texts.remove(matched_t)

        meta = {
            "nr": serials.get(ext["id"], ""),
            "mat": MATERIAL,
            "anz": amount,
        }
        _write_boundary_overrides(overrides, ext, meta)

        for inner_b in inner:
            cx, cy = _center(inner_b["pts"])
            if _inside(ext["pts"], cx, cy, tolerance):
                _write_boundary_overrides(overrides, inner_b, meta)

    return {
        "metadataOverrides": overrides,
        "blockInserts": find_block_inserts(doc),
        "boundaries": boundaries_for_api(doc, tolerance, raw=all_boundaries),
    }


def main():
    parser = argparse.ArgumentParser(description="Inspect DXF part metadata from layers.")
    parser.add_argument("path", help="Input DXF file")
    parser.add_argument("--exterior-layer", default=DEFAULT_EXTERIOR_LAYER)
    parser.add_argument("--serial-layer", default=DEFAULT_SERIAL_LAYER)
    parser.add_argument("--amount-layer", default=DEFAULT_AMOUNT_LAYER)
    parser.add_argument("--drill-layer", default=DEFAULT_DRILL_LAYER)
    parser.add_argument("--serial-position", choices=("inside", "above"), default="inside")
    parser.add_argument("--tolerance", type=float, default=TOLERANCE)
    args = parser.parse_args()

    result = inspect(
        args.path,
        exterior_layer=args.exterior_layer,
        serial_layer=args.serial_layer,
        amount_layer=args.amount_layer,
        drill_layer=args.drill_layer,
        serial_position=args.serial_position,
        tolerance=args.tolerance,
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
