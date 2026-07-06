"""Orchestrate PDF scan: rasterize, LLM extract, build DXF, detect boundaries."""

import io

from block_detection import find_block_inserts
from boundary_detection import LAYER_BOHR, boundaries_for_api, find_boundaries
from dxf_manual_inspector import TOLERANCE, _write_boundary_overrides
from scan_llm import analyze_scan_page
from main import read_curve_metadata
from pdf_scan import rasterize_pdf
from scan_dxf_builder import build_scan_dxf


def _hole_count(parts_by_page):
    return sum(
        1
        for page_parts in parts_by_page
        for part in page_parts
        for hole in (part.get("holes") or [])
        if hole.get("x") is not None and hole.get("y") is not None
    )


def _markers_from_doc(doc):
    inserts = find_block_inserts(doc)
    if inserts:
        return inserts
    results = []
    for entity in doc.modelspace().query("CIRCLE"):
        if (entity.dxf.layer or "0") != LAYER_BOHR:
            continue
        handle = str(entity.dxf.handle)
        center = entity.dxf.center
        results.append({
            "id": handle,
            "handle": handle,
            "name": "DRILL",
            "layer": LAYER_BOHR,
            "x": float(center.x),
            "y": float(center.y),
            "rotation": 0.0,
            "xScale": 1.0,
            "yScale": 1.0,
            "radius": float(entity.dxf.radius),
        })
    return results


def _inspect_built_doc(doc):
    raw_boundaries = find_boundaries(doc, TOLERANCE)
    overrides = {}
    for boundary in raw_boundaries:
        _write_boundary_overrides(
            overrides,
            boundary,
            {
                "nr": boundary.get("nr") or "",
                "mat": boundary.get("mat") or "",
                "anz": boundary.get("anz") or "",
            },
        )
    for entity in doc.modelspace().query("CIRCLE"):
        if (entity.dxf.layer or "0") != LAYER_BOHR:
            continue
        meta = read_curve_metadata(entity)
        if not meta:
            continue
        handle = str(entity.dxf.handle)
        overrides[handle] = {
            "nr": meta.get("Nr") or "",
            "mat": meta.get("Mat") or "",
            "anz": meta.get("Anz") or "",
        }
    stream = io.StringIO()
    doc.write(stream)
    return {
        "boundaries": boundaries_for_api(doc, TOLERANCE, raw=raw_boundaries),
        "metadataOverrides": overrides,
        "blockInserts": _markers_from_doc(doc),
        "dxfText": stream.getvalue(),
    }


def apply_drill_diameter(parts_by_page, drill_diameter_mm):
    diameter = float(drill_diameter_mm)
    if diameter <= 0:
        raise ValueError("Drill diameter must be a positive number")
    doc = build_scan_dxf(parts_by_page, drill_diameter_mm=diameter)
    return _inspect_built_doc(doc)


def inspect(pdf_path):
    pages = rasterize_pdf(pdf_path)
    parts_by_page = []

    for page in pages:
        result = analyze_scan_page(page["image_b64"], page["media_type"])
        page_parts = []
        for part in result.get("parts") or []:
            if part.get("width") is None or part.get("height") is None:
                continue
            if not part.get("anz"):
                part["anz"] = "1"
            if part.get("subdimensions") is None:
                part["subdimensions"] = []
            page_parts.append(part)
        parts_by_page.append(page_parts)

    if not any(parts_by_page):
        raise ValueError("No panels with readable dimensions found")

    scan_parts = []
    for page_index, page_parts in enumerate(parts_by_page):
        for part in page_parts:
            scan_parts.append({
                "pageIndex": page_index,
                "nr": part.get("nr"),
                "width": part.get("width"),
                "height": part.get("height"),
                "rotation": part.get("rotation") or 0,
                "anz": part.get("anz") or "1",
            })

    doc = build_scan_dxf(parts_by_page)
    inspect_data = _inspect_built_doc(doc)

    return {
        "sourceType": "scan",
        "pageCount": len(pages),
        "partsFound": sum(len(p) for p in parts_by_page),
        "holeCount": _hole_count(parts_by_page),
        "partsByPage": parts_by_page,
        "pageImages": [
            {
                "pageIndex": page["pageIndex"],
                "imageBase64": page["image_b64"],
                "mediaType": page["media_type"],
            }
            for page in pages
        ],
        "scanParts": scan_parts,
        **inspect_data,
    }
