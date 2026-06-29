"""Orchestrate PDF scan: rasterize, LLM extract, build DXF, detect boundaries."""

import io

from block_detection import find_block_inserts
from boundary_detection import boundaries_for_api, find_boundaries
from dxf_manual_inspector import TOLERANCE, _write_boundary_overrides
from llm import analyze_scan_page
from pdf_scan import rasterize_pdf
from scan_dxf_builder import build_scan_dxf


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

    stream = io.StringIO()
    doc.write(stream)

    return {
        "sourceType": "scan",
        "pageCount": len(pages),
        "partsFound": sum(len(p) for p in parts_by_page),
        "pageImages": [
            {
                "pageIndex": page["pageIndex"],
                "imageBase64": page["image_b64"],
                "mediaType": page["media_type"],
            }
            for page in pages
        ],
        "scanParts": scan_parts,
        "boundaries": boundaries_for_api(doc, TOLERANCE, raw=raw_boundaries),
        "metadataOverrides": overrides,
        "blockInserts": find_block_inserts(doc),
        "dxfText": stream.getvalue(),
    }
