#!/usr/bin/env python3
"""Geometry-only DXF inspect: closed boundaries and block INSERTs (metadata WIP)."""

import argparse
import json
import sys

from block_detection import find_block_inserts
from boundary_detection import find_boundaries

TOLERANCE = 0.01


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


def inspect(path, tolerance=TOLERANCE):
    """
    Detect parts via boundary join and block INSERT positions.

    Metadata assignment (Nr/Mat/Anz text, drills, nested propagation) is not
    implemented yet.
    """
    doc = _load_dxf(path)
    raw = find_boundaries(doc, tolerance)
    boundaries = []
    for b in raw:
        pts = [{"x": float(x), "y": float(y)} for x, y in b["pts"]]
        xs = [p["x"] for p in pts]
        ys = [p["y"] for p in pts]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        boundaries.append({
            "id": b["id"],
            "memberHandles": b["member_handles"],
            "members": [
                {
                    "handle": m["handle"],
                    "layer": m["layer"],
                    "entityType": m["entity_type"],
                }
                for m in b["members"]
            ],
            "isComposite": b["is_composite"],
            "majorityLayer": b["majority_layer"],
            "layerOutliers": b["layer_outliers"],
            "hasLayerOutliers": b["has_layer_outliers"],
            "pts": pts,
            "bbox": {
                "minX": min_x,
                "maxX": max_x,
                "minY": min_y,
                "maxY": max_y,
                "centerX": (min_x + max_x) * 0.5,
                "centerY": (min_y + max_y) * 0.5,
            },
            "nr": b.get("nr") or "",
            "mat": b.get("mat") or "",
            "anz": b.get("anz") or "",
        })

    return {
        "inspectMode": "automatic",
        "boundaries": boundaries,
        "blockInserts": find_block_inserts(doc),
    }


def main():
    parser = argparse.ArgumentParser(description="Automatic DXF geometry inspect.")
    parser.add_argument("path", help="Input DXF file")
    parser.add_argument("--tolerance", type=float, default=TOLERANCE)
    args = parser.parse_args()

    result = inspect(args.path, tolerance=args.tolerance)
    print(json.dumps(result, indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
