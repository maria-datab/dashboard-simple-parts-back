"""Custom AC1015 DXF writer — no Rhino, no ezdxf."""

import math
import os
import re

DEFAULT_LAYER_COLOR = 5  # Blue ACI

MATERIAL_LAYER_COLORS = {
    "1-schicht": 1,  # Red
    "2-schicht": 3,  # Green
    "3-schicht": 5,  # Blue
}


def normalize_material(value):
    if value is None:
        return ""
    return re.sub(r"\s+", "", str(value)).strip().lower()


def aci_color_for_material(material):
    return MATERIAL_LAYER_COLORS.get(normalize_material(material), DEFAULT_LAYER_COLOR)


def point3d(x=0.0, y=0.0, z=0.0):
    return {"X": float(x), "Y": float(y), "Z": float(z)}


def point3d_distance_to(p0, p1):
    dx = p0["X"] - p1["X"]
    dy = p0["Y"] - p1["Y"]
    dz = p0["Z"] - p1["Z"]
    return math.sqrt(dx * dx + dy * dy + dz * dz)


class BoundingBox:
    def __init__(self):
        self.Min = point3d(float("inf"), float("inf"), float("inf"))
        self.Max = point3d(float("-inf"), float("-inf"), float("-inf"))
        self._empty = True

    @classmethod
    def empty(cls):
        return cls()

    def union_point(self, p):
        if self._empty:
            self.Min = point3d(p["X"], p["Y"], p["Z"])
            self.Max = point3d(p["X"], p["Y"], p["Z"])
            self._empty = False
        else:
            self.Min["X"] = min(self.Min["X"], p["X"])
            self.Min["Y"] = min(self.Min["Y"], p["Y"])
            self.Min["Z"] = min(self.Min["Z"], p["Z"])
            self.Max["X"] = max(self.Max["X"], p["X"])
            self.Max["Y"] = max(self.Max["Y"], p["Y"])
            self.Max["Z"] = max(self.Max["Z"], p["Z"])

    def union_xy(self, x, y, z=0.0):
        self.union_point(point3d(x, y, z))


_dxf_buf = []
_dxf_handle = [0x40]


def dxf_g(code, value):
    """Append one DXF group code/value pair."""
    _dxf_buf.append("%3d" % code)

    if isinstance(value, float):
        s = "%.15g" % value

        if "." not in s and "e" not in s.lower():
            s += ".0"

        _dxf_buf.append(s)
    else:
        _dxf_buf.append(str(value))


def dxf_nh():
    """Next unique DXF handle."""
    _dxf_handle[0] += 1
    return format(_dxf_handle[0], "X")


def dxf_reset():
    global _dxf_buf
    _dxf_buf = []
    _dxf_handle[0] = 0x40


def dxf_head(etype, layer, owner):
    dxf_g(0, etype)
    dxf_g(5, dxf_nh())
    dxf_g(330, owner)
    dxf_g(100, "AcDbEntity")
    dxf_g(8, layer)


def dxf_write_line(p0, p1, layer, owner):
    dxf_head("LINE", layer, owner)
    dxf_g(100, "AcDbLine")
    dxf_g(10, p0["X"])
    dxf_g(20, p0["Y"])
    dxf_g(30, p0["Z"])
    dxf_g(11, p1["X"])
    dxf_g(21, p1["Y"])
    dxf_g(31, p1["Z"])


def dxf_write_circle(center, radius, layer, owner):
    dxf_head("CIRCLE", layer, owner)
    dxf_g(100, "AcDbCircle")
    dxf_g(10, center["X"])
    dxf_g(20, center["Y"])
    dxf_g(30, center["Z"])
    dxf_g(40, radius)


def dxf_write_arc(center, radius, start_deg, end_deg, layer, owner, normal=None):
    dxf_head("ARC", layer, owner)
    dxf_g(100, "AcDbCircle")
    dxf_g(10, center["X"])
    dxf_g(20, center["Y"])
    dxf_g(30, center["Z"])
    dxf_g(40, radius)
    dxf_g(100, "AcDbArc")
    dxf_g(50, start_deg)
    dxf_g(51, end_deg)

    if normal and (
        abs(normal["X"]) > 1e-9 or
        abs(normal["Y"]) > 1e-9 or
        abs(normal["Z"] - 1.0) > 1e-9
    ):
        dxf_g(210, normal["X"])
        dxf_g(220, normal["Y"])
        dxf_g(230, normal["Z"])


def dxf_write_lwpolyline(pts_2d, closed, elevation, layer, owner):
    dxf_head("LWPOLYLINE", layer, owner)
    dxf_g(100, "AcDbPolyline")
    dxf_g(90, len(pts_2d))
    dxf_g(70, 1 if closed else 0)
    dxf_g(43, 0.0)
    dxf_g(38, elevation)
    dxf_g(39, 0.0)

    for x, y in pts_2d:
        dxf_g(10, float(x))
        dxf_g(20, float(y))


def dxf_pts_to_entity(pts, is_closed, layer, owner, tol):
    """Write points as flat LWPOLYLINE if possible, otherwise 3D LINE segments."""
    if not pts or len(pts) < 2:
        return

    zs = [p["Z"] for p in pts]

    if (max(zs) - min(zs)) < tol:
        pts_2d = [(p["X"], p["Y"]) for p in pts]

        if is_closed and len(pts_2d) > 1:
            if point3d_distance_to(pts[0], pts[-1]) <= tol:
                pts_2d = pts_2d[:-1]

        if len(pts_2d) >= 2:
            dxf_write_lwpolyline(pts_2d, is_closed, zs[0], layer, owner)

    else:
        for i in range(len(pts) - 1):
            dxf_write_line(pts[i], pts[i + 1], layer, owner)

        if is_closed and len(pts) > 1:
            dxf_write_line(pts[-1], pts[0], layer, owner)


def dxf_write_primitives(primitives, layer, owner, tol=0.01):
    """
    Dispatch stored DXF-native primitives to entity writers.

    Primitive tuples:
        ("LINE", p0, p1)
        ("CIRCLE", center, radius)
        ("ARC", center, radius, start_deg, end_deg [, normal])
        ("LWPOLYLINE", pts_2d, closed, z)
        ("POLYLINE3D", pts, closed)  — 3D points as LINE segments or flat LWPOLYLINE
    """
    for prim in primitives:
        kind = prim[0]

        if kind == "LINE":
            _, p0, p1 = prim
            dxf_write_line(p0, p1, layer, owner)

        elif kind == "CIRCLE":
            _, center, radius = prim
            dxf_write_circle(center, radius, layer, owner)

        elif kind == "ARC":
            _, center, radius, start_deg, end_deg = prim[1:6]
            normal = prim[6] if len(prim) > 6 else None
            dxf_write_arc(center, radius, start_deg, end_deg, layer, owner, normal)

        elif kind == "LWPOLYLINE":
            _, pts_2d, closed, z = prim
            dxf_write_lwpolyline(pts_2d, closed, z, layer, owner)

        elif kind == "POLYLINE3D":
            _, pts, closed = prim
            dxf_pts_to_entity(pts, closed, layer, owner, tol)


def _bbox_from_primitives(primitives, bbox):
    """Expand bounding box from primitive geometry."""
    for prim in primitives:
        kind = prim[0]

        if kind == "LINE":
            bbox.union_point(prim[1])
            bbox.union_point(prim[2])

        elif kind == "CIRCLE":
            center = prim[1]
            radius = prim[2]
            bbox.union_xy(center["X"] - radius, center["Y"] - radius, center["Z"])
            bbox.union_xy(center["X"] + radius, center["Y"] + radius, center["Z"])

        elif kind == "ARC":
            center = prim[1]
            radius = prim[2]
            bbox.union_xy(center["X"] - radius, center["Y"] - radius, center["Z"])
            bbox.union_xy(center["X"] + radius, center["Y"] + radius, center["Z"])

        elif kind == "LWPOLYLINE":
            for x, y in prim[1]:
                bbox.union_xy(x, y, prim[3])

        elif kind == "POLYLINE3D":
            for p in prim[1]:
                bbox.union_point(p)


def dxf_write_header(bbox):
    dxf_g(0, "SECTION")
    dxf_g(2, "HEADER")

    dxf_g(9, "$ACADVER")
    dxf_g(1, "AC1015")

    dxf_g(9, "$DWGCODEPAGE")
    dxf_g(3, "ANSI_1252")

    dxf_g(9, "$INSBASE")
    dxf_g(10, 0.0)
    dxf_g(20, 0.0)
    dxf_g(30, 0.0)

    dxf_g(9, "$EXTMIN")
    dxf_g(10, bbox.Min["X"])
    dxf_g(20, bbox.Min["Y"])
    dxf_g(30, bbox.Min["Z"])

    dxf_g(9, "$EXTMAX")
    dxf_g(10, bbox.Max["X"])
    dxf_g(20, bbox.Max["Y"])
    dxf_g(30, bbox.Max["Z"])

    dxf_g(9, "$LTSCALE")
    dxf_g(40, 1.0)

    dxf_g(9, "$MEASUREMENT")
    dxf_g(70, 1)

    dxf_g(0, "ENDSEC")


def dxf_write_tables(ms_rec, ps_rec, layers):
    """layers: list of (dxf_name, aci_color)"""
    dxf_g(0, "SECTION")
    dxf_g(2, "TABLES")

    # LTYPE
    dxf_g(0, "TABLE")
    dxf_g(2, "LTYPE")
    dxf_g(5, dxf_nh())
    dxf_g(100, "AcDbSymbolTable")
    dxf_g(70, 1)

    dxf_g(0, "LTYPE")
    dxf_g(5, dxf_nh())
    dxf_g(100, "AcDbSymbolTableRecord")
    dxf_g(100, "AcDbLinetypeTableRecord")
    dxf_g(2, "CONTINUOUS")
    dxf_g(70, 0)
    dxf_g(3, "Solid line")
    dxf_g(72, 65)
    dxf_g(73, 0)
    dxf_g(40, 0.0)

    dxf_g(0, "ENDTAB")

    # LAYER
    all_layers = [("0", 7)] + layers

    dxf_g(0, "TABLE")
    dxf_g(2, "LAYER")
    dxf_g(5, dxf_nh())
    dxf_g(100, "AcDbSymbolTable")
    dxf_g(70, len(all_layers))

    for name, color in all_layers:
        dxf_g(0, "LAYER")
        dxf_g(5, dxf_nh())
        dxf_g(100, "AcDbSymbolTableRecord")
        dxf_g(100, "AcDbLayerTableRecord")
        dxf_g(2, name)
        dxf_g(70, 0)
        dxf_g(62, color)
        dxf_g(6, "CONTINUOUS")

    dxf_g(0, "ENDTAB")

    # Required empty tables
    for tbl in ("STYLE", "VIEW", "UCS"):
        dxf_g(0, "TABLE")
        dxf_g(2, tbl)
        dxf_g(5, dxf_nh())
        dxf_g(100, "AcDbSymbolTable")
        dxf_g(70, 0)
        dxf_g(0, "ENDTAB")

    # APPID
    dxf_g(0, "TABLE")
    dxf_g(2, "APPID")
    dxf_g(5, dxf_nh())
    dxf_g(100, "AcDbSymbolTable")
    dxf_g(70, 1)

    dxf_g(0, "APPID")
    dxf_g(5, dxf_nh())
    dxf_g(100, "AcDbSymbolTableRecord")
    dxf_g(100, "AcDbRegAppTableRecord")
    dxf_g(2, "ACAD")
    dxf_g(70, 0)

    dxf_g(0, "ENDTAB")

    # DIMSTYLE
    dxf_g(0, "TABLE")
    dxf_g(2, "DIMSTYLE")
    dxf_g(5, dxf_nh())
    dxf_g(100, "AcDbSymbolTable")
    dxf_g(70, 0)
    dxf_g(100, "AcDbDimStyleTable")
    dxf_g(0, "ENDTAB")

    # BLOCK_RECORD
    dxf_g(0, "TABLE")
    dxf_g(2, "BLOCK_RECORD")
    dxf_g(5, dxf_nh())
    dxf_g(100, "AcDbSymbolTable")
    dxf_g(70, 2)

    dxf_g(0, "BLOCK_RECORD")
    dxf_g(5, ms_rec)
    dxf_g(100, "AcDbSymbolTableRecord")
    dxf_g(100, "AcDbBlockTableRecord")
    dxf_g(2, "*MODEL_SPACE")

    dxf_g(0, "BLOCK_RECORD")
    dxf_g(5, ps_rec)
    dxf_g(100, "AcDbSymbolTableRecord")
    dxf_g(100, "AcDbBlockTableRecord")
    dxf_g(2, "*PAPER_SPACE")

    dxf_g(0, "ENDTAB")
    dxf_g(0, "ENDSEC")


def dxf_write_blocks(ms_rec, ps_rec):
    dxf_g(0, "SECTION")
    dxf_g(2, "BLOCKS")

    for rec, name in [(ms_rec, "*MODEL_SPACE"), (ps_rec, "*PAPER_SPACE")]:
        dxf_g(0, "BLOCK")
        dxf_g(5, dxf_nh())
        dxf_g(330, rec)
        dxf_g(100, "AcDbEntity")
        dxf_g(8, "0")
        dxf_g(100, "AcDbBlockBegin")
        dxf_g(2, name)
        dxf_g(70, 0)
        dxf_g(10, 0.0)
        dxf_g(20, 0.0)
        dxf_g(30, 0.0)
        dxf_g(3, name)
        dxf_g(1, "")

        dxf_g(0, "ENDBLK")
        dxf_g(5, dxf_nh())
        dxf_g(330, rec)
        dxf_g(100, "AcDbEntity")
        dxf_g(8, "0")
        dxf_g(100, "AcDbBlockEnd")

    dxf_g(0, "ENDSEC")


def dxf_write_objects():
    dxf_g(0, "SECTION")
    dxf_g(2, "OBJECTS")
    dxf_g(0, "DICTIONARY")
    dxf_g(5, dxf_nh())
    dxf_g(100, "AcDbDictionary")
    dxf_g(281, 1)
    dxf_g(0, "ENDSEC")


def dxf_sanitize_layer_name(name):
    for ch in '<>/\\:;"?*|=\'':
        name = name.replace(ch, "_")

    name = name.replace("::", "-")

    return name or "DEFAULT"


def write_primitives_to_dxf(path, primitive_layer_items, tol=0.01, material=None, layer_color=None):
    """
    Write a DXF from stored primitive geometry.

    primitive_layer_items:
        [(primitives_list, layer_name), ...]

    layer_color:
        AutoCAD Color Index for export layers. When omitted, resolved from
        material via MATERIAL_LAYER_COLORS, falling back to DEFAULT_LAYER_COLOR.
    """
    if layer_color is None:
        layer_color = aci_color_for_material(material)
    if not primitive_layer_items:
        return False

    try:
        bbox = BoundingBox.empty()
        layer_map = {}
        work_items = []

        for primitives, layer_name in primitive_layer_items:
            if not primitives:
                continue

            _bbox_from_primitives(primitives, bbox)

            dxf_layer_name = dxf_sanitize_layer_name(layer_name)

            if dxf_layer_name not in layer_map:
                layer_map[dxf_layer_name] = layer_color

            work_items.append((primitives, dxf_layer_name))

        if not work_items:
            return False

        if bbox._empty:
            bbox.union_point(point3d(0, 0, 0))

        dxf_reset()

        ms_rec = dxf_nh()
        ps_rec = dxf_nh()

        layers_list = sorted(layer_map.items())

        dxf_write_header(bbox)
        dxf_write_tables(ms_rec, ps_rec, layers_list)
        dxf_write_blocks(ms_rec, ps_rec)

        dxf_g(0, "SECTION")
        dxf_g(2, "ENTITIES")

        for primitives, layer_name in work_items:
            dxf_write_primitives(primitives, layer_name, ms_rec, tol)

        dxf_g(0, "ENDSEC")

        dxf_write_objects()
        dxf_g(0, "EOF")

        content = "\r\n".join(_dxf_buf) + "\r\n"

        with open(path, "wb") as f:
            f.write(content.encode("ascii", "ignore"))

        return os.path.exists(path) and os.path.getsize(path) > 500

    except Exception as e:
        print("DXF writer failed for {}: {}".format(path, e))
        return False
