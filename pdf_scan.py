"""Rasterize PDF pages to PNG for vision analysis."""

import base64

import fitz

DPI = 150


def rasterize_pdf(path):
    doc = fitz.open(path)
    zoom = DPI / 72.0
    matrix = fitz.Matrix(zoom, zoom)
    pages = []
    for i in range(len(doc)):
        pix = doc[i].get_pixmap(matrix=matrix)
        pages.append({
            "pageIndex": i,
            "image_b64": base64.standard_b64encode(pix.tobytes("png")).decode("ascii"),
            "media_type": "image/png",
        })
    doc.close()
    return pages
