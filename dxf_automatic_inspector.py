#!/usr/bin/env python3
"""Geometry-only DXF inspect: closed boundaries and block INSERTs (metadata WIP)."""

import argparse
import json
import sys

from block_detection import find_block_inserts
from boundary_detection import boundaries_for_api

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
    return {
        "inspectMode": "automatic",
        "boundaries": boundaries_for_api(doc, tolerance),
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
