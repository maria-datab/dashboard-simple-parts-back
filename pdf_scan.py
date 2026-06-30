"""Rasterize PDF pages to PNG for vision analysis."""

import base64
import io

import fitz
from PIL import Image, ImageEnhance

import config

_CONTRAST_FACTOR = 1.3


def _resize_for_vision(img: Image.Image) -> Image.Image:
    long_edge = max(img.width, img.height)
    target = config.SCAN_TARGET_LONG_EDGE

    if long_edge > target:
        scale = target / long_edge
    elif long_edge < config.SCAN_MIN_LONG_EDGE:
        scale = target / long_edge
    else:
        return img

    new_size = (round(img.width * scale), round(img.height * scale))
    return img.resize(new_size, Image.Resampling.LANCZOS)


def _preprocess_pixmap(pix: fitz.Pixmap) -> bytes:
    img = Image.open(io.BytesIO(pix.tobytes("png")))
    img = _resize_for_vision(img)

    if config.SCAN_ENHANCE_CONTRAST:
        img = ImageEnhance.Contrast(img).enhance(_CONTRAST_FACTOR)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def rasterize_pdf(path):
    doc = fitz.open(path)
    pages = []
    for i in range(len(doc)):
        page = doc[i]
        long_edge_pt = max(page.rect.width, page.rect.height)
        zoom = config.SCAN_TARGET_LONG_EDGE / long_edge_pt
        pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom))
        png_bytes = _preprocess_pixmap(pix)
        pages.append({
            "pageIndex": i,
            "image_b64": base64.standard_b64encode(png_bytes).decode("ascii"),
            "media_type": "image/png",
        })
    doc.close()
    return pages
