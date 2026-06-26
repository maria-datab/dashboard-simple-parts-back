#!/usr/bin/env python3
"""Automatic DXF inspect: detected boundaries, text metadata, block INSERTs."""

import argparse
import json
import re
import sys

from block_detection import find_block_inserts
from boundary_detection import boundaries_for_api, find_boundaries
from dxf_manual_inspector import (
    DEFAULT_AMOUNT_LAYER,
    DEFAULT_SERIAL_LAYER,
    MATERIAL,
    TOLERANCE,
    _assign_serials_above,
    _assign_serials_inside,
    _center,
    _dist,
    _inside,
    _load_dxf,
    _max_y,
    _separate_nested_exteriors,
    _write_boundary_overrides,
    split_shared_layer_texts,
)


def inspect(
    path,
    serial_layer=DEFAULT_SERIAL_LAYER,
    amount_layer=DEFAULT_AMOUNT_LAYER,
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

    exterior, nested = _separate_nested_exteriors(all_boundaries, tolerance)
    exterior = sorted(exterior, key=lambda b: (-_max_y(b["pts"]), _center(b["pts"])[0]))
    inner = nested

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
        serials = _assign_serials_inside(exterior, serial_texts, tolerance)
    else:
        serials = _assign_serials_above(exterior, serial_texts, tolerance)

    overrides = {}

    for ext in exterior:
        amount = ""
        matched_t = None

        for t in amount_texts:
            if _inside(ext["pts"], t["x"], t["y"], tolerance):
                match = re.match(r"(\d+)", t["text"].strip())
                if not match:
                    break
                amount = match.group(1)
                matched_t = t
                break

        if not amount and amount_texts:
            center = _center(ext["pts"])
            closest = min(amount_texts, key=lambda t: _dist((t["x"], t["y"]), center))
            match = re.match(r"(\d+)", closest["text"].strip())
            if match:
                amount = match.group(1)
                matched_t = closest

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
        "inspectMode": "automatic",
        "metadataOverrides": overrides,
        "blockInserts": find_block_inserts(doc),
        "boundaries": boundaries_for_api(doc, tolerance, raw=all_boundaries),
    }


def main():
    parser = argparse.ArgumentParser(description="Automatic DXF inspect.")
    parser.add_argument("path", help="Input DXF file")
    parser.add_argument("--serial-layer", default=DEFAULT_SERIAL_LAYER)
    parser.add_argument("--amount-layer", default=DEFAULT_AMOUNT_LAYER)
    parser.add_argument("--serial-position", choices=("inside", "above"), default="inside")
    parser.add_argument("--tolerance", type=float, default=TOLERANCE)
    args = parser.parse_args()

    result = inspect(
        args.path,
        serial_layer=args.serial_layer,
        amount_layer=args.amount_layer,
        serial_position=args.serial_position,
        tolerance=args.tolerance,
    )
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
