"""Build DXF from scan-extracted panel parts."""

import math

import ezdxf

PANEL_GAP = 1000
EXTERIOR_LAYER = "Outside"
DRILL_LAYER = "Bohr"
DIM_LAYER = "SCAN Bemassung"
XDATA_APP = "SIMPLEPARTS"


def _rot(x, y, deg):
    if not deg:
        return x, y
    a = math.radians(-deg)
    c, s = math.cos(a), math.sin(a)
    return x * c - y * s, x * s + y * c


def _place(x, y, rotation, ox, oy):
    rx, ry = _rot(x, y, rotation)
    return rx + ox, ry + oy


def _aabb_width(corners):
    xs = [p[0] for p in corners]
    return max(xs) - min(xs)


def _attach_xdata(entity, nr, mat, anz):
    doc = entity.doc
    if XDATA_APP not in doc.appids:
        doc.appids.new(XDATA_APP)
    tags = []
    if nr:
        tags.extend([(1000, "Nr"), (1000, str(nr))])
    if mat:
        tags.extend([(1000, "Mat"), (1000, str(mat))])
    if anz:
        tags.extend([(1000, "Anz"), (1000, str(anz))])
    if tags:
        entity.set_xdata(XDATA_APP, tags)


def _ensure_dashed_linetype(doc):
    if "DASHED" not in doc.linetypes:
        doc.linetypes.new(
            "DASHED",
            dxfattribs={"description": "Dashed __ __", "pattern": [12.0, -6.0]},
        )


def _add_dimension(msp, x1, y1, x2, y2, value, text_rotation, panel_rotation, ox, oy, text_h):
    if value is None:
        return
    wx1, wy1 = _place(x1, y1, panel_rotation, ox, oy)
    wx2, wy2 = _place(x2, y2, panel_rotation, ox, oy)
    msp.add_line(
        (wx1, wy1),
        (wx2, wy2),
        dxfattribs={"layer": DIM_LAYER, "linetype": "DASHED"},
    )
    mx = (wx1 + wx2) / 2
    my = (wy1 + wy2) / 2
    msp.add_text(
        str(int(value)),
        dxfattribs={
            "layer": DIM_LAYER,
            "insert": (mx, my),
            "height": text_h,
            "rotation": (int(text_rotation) + int(panel_rotation)) % 360,
        },
    )


def _outer_dimensions(msp, w, h, panel_rotation, ox, oy, text_h):
    off = max(25.0, min(w, h) * 0.05)
    _add_dimension(msp, 0, -off, w, -off, w, 0, panel_rotation, ox, oy, text_h)
    _add_dimension(msp, -off, 0, -off, h, h, 90, panel_rotation, ox, oy, text_h)


def build_scan_dxf(parts_by_page, drill_diameter_mm=None):
    """
    parts_by_page: list of pages, each page a list of part dicts
    (width, height, rotation, holes, subdimensions, nr, mat, anz).
    drill_diameter_mm: when set, Bohr circles at that diameter; else HOLE block refs.
    """
    doc = ezdxf.new()
    _ensure_dashed_linetype(doc)
    if EXTERIOR_LAYER not in doc.layers:
        doc.layers.new(EXTERIOR_LAYER)
    if DRILL_LAYER not in doc.layers:
        doc.layers.new(DRILL_LAYER)
    if DIM_LAYER not in doc.layers:
        doc.layers.new(DIM_LAYER)
    use_circles = drill_diameter_mm is not None and drill_diameter_mm > 0
    if not use_circles and "HOLE" not in doc.blocks:
        doc.blocks.new("HOLE").add_circle((0, 0), 1)

    msp = doc.modelspace()
    drill_radius = float(drill_diameter_mm) / 2.0 if use_circles else 0.0
    page_y = 0.0

    for page_parts in parts_by_page:
        cursor_x = 0.0
        page_max_height = 0.0

        for part in page_parts:
            w = int(part["width"])
            h = int(part["height"])
            rotation = int(part.get("rotation") or 0)
            text_h = max(25.0, min(w, h) * 0.035)
            corners = [
                _place(x, y, rotation, cursor_x, page_y)
                for x, y in [(0, 0), (w, 0), (w, h), (0, h)]
            ]
            poly = msp.add_lwpolyline(
                corners, close=True, dxfattribs={"layer": EXTERIOR_LAYER}
            )
            _attach_xdata(poly, part.get("nr"), part.get("mat"), part.get("anz"))

            for hole in part.get("holes") or []:
                if hole.get("x") is None or hole.get("y") is None:
                    continue
                hx, hy = _place(hole["x"], hole["y"], rotation, cursor_x, page_y)
                if use_circles:
                    circle = msp.add_circle(
                        (hx, hy), drill_radius, dxfattribs={"layer": DRILL_LAYER}
                    )
                    _attach_xdata(
                        circle, part.get("nr"), part.get("mat"), part.get("anz")
                    )
                else:
                    msp.add_blockref(
                        "HOLE", (hx, hy), dxfattribs={"layer": DRILL_LAYER}
                    )

            _outer_dimensions(msp, w, h, rotation, cursor_x, page_y, text_h)

            cursor_x += _aabb_width(corners) + PANEL_GAP
            ys = [p[1] for p in corners]
            page_max_height = max(page_max_height, max(ys) - min(ys))

        page_y += page_max_height + PANEL_GAP

    return doc
