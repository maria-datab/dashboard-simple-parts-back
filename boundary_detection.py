"""Rhino-style curve join for closed part boundaries and foreign LINE flagging."""

import math
import re

CURVE_TYPES = frozenset({
    "LINE", "LWPOLYLINE", "POLYLINE", "POLYLINE3D",
    "CIRCLE", "ARC", "ELLIPSE", "SPLINE",
})

LAYER_OUTSIDE = "Outside"
LAYER_INSIDE = "Inside"
LAYER_BOHR = "Bohr"
ADMITTED_LAYERS = frozenset({LAYER_OUTSIDE, LAYER_INSIDE, LAYER_BOHR})

SKIP_LAYER_RE = re.compile(r"defpoints|bemassung", re.IGNORECASE)

MIN_BBOX_DIM = 10.0
MAX_BBOX_DIM = 5000.0


def _snap_key(pt, tolerance):
    return (round(pt[0] / tolerance), round(pt[1] / tolerance))


def _points_close(a, b, tolerance):
    return abs(a[0] - b[0]) <= tolerance and abs(a[1] - b[1]) <= tolerance


def _polyline_length(pts):
    total = 0.0
    for i in range(len(pts) - 1):
        dx = pts[i + 1][0] - pts[i][0]
        dy = pts[i + 1][1] - pts[i][1]
        total += math.hypot(dx, dy)
    return total


def _bbox_dims(pts):
    xs = [p[0] for p in pts]
    ys = [p[1] for p in pts]
    return max(xs) - min(xs), max(ys) - min(ys)


def _bbox_in_detectable_range(pts):
    if len(pts) < 2:
        return False
    width, height = _bbox_dims(pts)
    if width < MIN_BBOX_DIM or height < MIN_BBOX_DIM:
        return False
    if width > MAX_BBOX_DIM or height > MAX_BBOX_DIM:
        return False
    return True


def _is_admitted_layer(layer):
    return (layer or "0") in ADMITTED_LAYERS


def _should_skip_join_layer(layer):
    return bool(SKIP_LAYER_RE.search(layer or ""))


def _include_in_boundary_join(entity):
    """Admitted-layer curves plus foreign LINEs that may close open Outside chains."""
    dxftype = entity.dxftype()
    if dxftype not in CURVE_TYPES:
        return False
    layer = entity.dxf.layer or "0"
    if _should_skip_join_layer(layer):
        return False
    if _is_admitted_layer(layer):
        return True
    return dxftype == "LINE"


def find_scheme_outliers(doc):
    """Entities on layers other than Outside, Inside, or Bohr."""
    outliers = []
    seen = set()
    for entity in doc.modelspace():
        layer = entity.dxf.layer or "0"
        if layer in ADMITTED_LAYERS:
            continue
        handle = str(entity.dxf.handle)
        if handle in seen:
            continue
        seen.add(handle)
        outliers.append({
            "handle": handle,
            "layer": layer,
            "entityType": entity.dxftype(),
        })
    return outliers


def _entity_native_closed(entity):
    dxftype = entity.dxftype()
    if dxftype in ("CIRCLE", "ELLIPSE"):
        return True
    if dxftype == "LWPOLYLINE":
        return bool(entity.closed)
    if dxftype in ("POLYLINE", "POLYLINE3D"):
        return bool(entity.is_closed)
    return False


def _collect_edges(msp, flatten_fn, tolerance):
    edges = []
    node_map = {}

    for entity in msp:
        if entity.dxftype() not in CURVE_TYPES:
            continue
        layer = entity.dxf.layer or "0"
        if not _include_in_boundary_join(entity):
            continue

        pts = flatten_fn(entity, tolerance)
        if len(pts) < 2:
            continue

        native_closed = _entity_native_closed(entity)
        if native_closed and _points_close(pts[0], pts[-1], tolerance) and len(pts) > 1:
            pts = pts[:-1]

        start_key = _snap_key(pts[0], tolerance)
        end_key = _snap_key(pts[-1], tolerance)

        idx = len(edges)
        edges.append({
            "handle": str(entity.dxf.handle),
            "layer": layer,
            "entity_type": entity.dxftype(),
            "pts": pts,
            "start_key": start_key,
            "end_key": end_key,
            "native_closed": native_closed,
        })

        node_map.setdefault(start_key, []).append((idx, "start"))
        node_map.setdefault(end_key, []).append((idx, "end"))

    return edges, node_map


def _pick_next_edge(node_map, node_key, used):
    for edge_idx, _end_name in node_map.get(node_key, []):
        if edge_idx in used:
            continue
        return edge_idx
    return None


def _orient_edge(edge, connect_key, tolerance):
    if edge["start_key"] == connect_key:
        return edge["pts"], edge["end_key"]
    if edge["end_key"] == connect_key:
        pts = list(reversed(edge["pts"]))
        return pts, edge["start_key"]
    sk = _snap_key(edge["pts"][0], tolerance)
    ek = _snap_key(edge["pts"][-1], tolerance)
    if sk == connect_key:
        return edge["pts"], ek
    return list(reversed(edge["pts"])), sk


def _merge_chain_pts(chain_indices, edges, tolerance):
    if not chain_indices:
        return []

    first = edges[chain_indices[0]]
    merged = list(first["pts"])
    tail_key = first["end_key"]

    for idx in chain_indices[1:]:
        edge = edges[idx]
        pts, tail_key = _orient_edge(edge, tail_key, tolerance)
        if _points_close(merged[-1], pts[0], tolerance):
            merged.extend(pts[1:])
        else:
            merged.extend(pts)

    return merged


def _build_chains(edges, node_map, tolerance):
    used = set()
    chains = []

    for start_idx in range(len(edges)):
        if start_idx in used:
            continue

        chain = [start_idx]
        used.add(start_idx)

        while True:
            tail_key = edges[chain[-1]]["end_key"]
            nxt = _pick_next_edge(node_map, tail_key, used)
            if nxt is None:
                break
            chain.append(nxt)
            used.add(nxt)

        while True:
            head_key = edges[chain[0]]["start_key"]
            prev = _pick_next_edge(node_map, head_key, used)
            if prev is None:
                break
            chain.insert(0, prev)
            used.add(prev)

        chains.append(chain)

    closed = []
    for chain in chains:
        pts = _merge_chain_pts(chain, edges, tolerance)
        if len(pts) < 3:
            continue

        is_closed = _points_close(pts[0], pts[-1], tolerance)
        if not is_closed and len(chain) == 1 and edges[chain[0]]["native_closed"]:
            is_closed = True

        if not is_closed:
            continue

        if not _points_close(pts[0], pts[-1], tolerance):
            pts = pts + [pts[0]]

        members = []
        seen_handles = set()
        for idx in chain:
            edge = edges[idx]
            if edge["handle"] in seen_handles:
                continue
            seen_handles.add(edge["handle"])
            members.append({
                "handle": edge["handle"],
                "layer": edge["layer"],
                "entity_type": edge["entity_type"],
            })

        closed.append({
            "member_indices": chain,
            "pts": pts,
            "members": members,
        })

    return closed


def _majority_layer(members, edges_by_handle):
    if not members:
        return None

    layers = {}
    for member in members:
        layer = member["layer"]
        entry = layers.setdefault(layer, {"count": 0, "length": 0.0})
        entry["count"] += 1
        for edge in edges_by_handle.get(member["handle"], []):
            entry["length"] += _polyline_length(edge["pts"])

    def sort_key(item):
        layer, stats = item
        return (-stats["count"], -stats["length"], layer)

    return sorted(layers.items(), key=sort_key)[0][0]


def _flag_foreign_line_outliers(members, majority_layer):
    if majority_layer is None:
        return []
    return [
        {
            "handle": m["handle"],
            "layer": m["layer"],
            "entityType": "LINE",
        }
        for m in members
        if m["entity_type"] == "LINE" and m["layer"] != majority_layer
    ]


def _layer_vote_key(item):
    layer, stats = item
    return (-stats["count"], -stats["length"], layer)


def _infer_closing_layer(preliminary_outliers, edges_by_handle):
    """File-wide majority layer among per-boundary outlier candidates."""
    if not preliminary_outliers:
        return None

    layers = {}
    for outlier in preliminary_outliers:
        layer = outlier["layer"]
        entry = layers.setdefault(layer, {"count": 0, "length": 0.0})
        entry["count"] += 1
        for edge in edges_by_handle.get(outlier["handle"], []):
            entry["length"] += _polyline_length(edge["pts"])

    return sorted(layers.items(), key=_layer_vote_key)[0][0]


def _classify_closing_lines(members, closing_layer, edges_by_handle):
    outliers = [
        {
            "handle": m["handle"],
            "layer": m["layer"],
            "entityType": "LINE",
        }
        for m in members
        if m["entity_type"] == "LINE" and m["layer"] == closing_layer
    ]
    non_closing = [
        m for m in members
        if not (m["entity_type"] == "LINE" and m["layer"] == closing_layer)
    ]
    majority = (
        _majority_layer(non_closing, edges_by_handle)
        or _majority_layer(members, edges_by_handle)
    )
    return majority, outliers


def _dedupe_boundaries(boundaries):
    if len(boundaries) <= 1:
        return boundaries

    handle_sets = [frozenset(b["member_handles"]) for b in boundaries]
    drop = set()

    for i, hs_i in enumerate(handle_sets):
        if i in drop:
            continue
        for j, hs_j in enumerate(handle_sets):
            if i == j or j in drop:
                continue
            if hs_i < hs_j:
                drop.add(i)
                break

    return [b for idx, b in enumerate(boundaries) if idx not in drop]


def _boundary_id(member_handles):
    return sorted(member_handles)[0]


def _merge_metadata(entity_by_handle, member_handles, read_metadata_fn):
    nr = mat = anz = ""
    for handle in member_handles:
        entity = entity_by_handle.get(handle)
        if not entity:
            continue
        meta = read_metadata_fn(entity)
        if not nr and meta.get("Nr"):
            nr = meta["Nr"]
        if not mat and meta.get("Mat"):
            mat = meta["Mat"]
        if not anz and meta.get("Anz"):
            anz = meta["Anz"]
    return nr, mat, anz


def _export_primitives_for_boundary(member_handles, entity_by_handle, pts, export_fn, tolerance):
    if len(member_handles) == 1:
        entity = entity_by_handle.get(member_handles[0])
        if entity:
            primitives = export_fn(entity, tolerance)
            if primitives:
                return primitives

    pts_2d = [(float(x), float(y)) for x, y in pts]
    if len(pts_2d) > 1 and _points_close(pts_2d[0], pts_2d[-1], tolerance):
        pts_2d = pts_2d[:-1]
    if len(pts_2d) < 2:
        return []
    return [("LWPOLYLINE", pts_2d, True, 0.0)]


def find_boundaries(doc, tolerance=0.01):
    """
    Detect closed part boundaries via Rhino-style join at coincident endpoints.
    Returns boundary dicts with id, members, pts, layer outliers, and export primitives.
    """
    from main import (
        _entity_export_primitives,
        _flatten_entity_xy,
        read_curve_metadata,
    )

    msp = doc.modelspace()
    edges, node_map = _collect_edges(msp, _flatten_entity_xy, tolerance)
    chains = _build_chains(edges, node_map, tolerance)

    edges_by_handle = {}
    for edge in edges:
        edges_by_handle.setdefault(edge["handle"], []).append(edge)

    entity_by_handle = {}
    for entity in msp:
        if entity.dxftype() in CURVE_TYPES:
            entity_by_handle[str(entity.dxf.handle)] = entity

    pending = []
    all_preliminary_outliers = []
    for chain in chains:
        if not _bbox_in_detectable_range(chain["pts"]):
            continue

        member_handles = [m["handle"] for m in chain["members"]]
        preliminary_majority = _majority_layer(chain["members"], edges_by_handle)
        preliminary_outliers = _flag_foreign_line_outliers(
            chain["members"], preliminary_majority,
        )
        all_preliminary_outliers.extend(preliminary_outliers)
        nr, mat, anz = _merge_metadata(
            entity_by_handle, member_handles, read_curve_metadata,
        )
        export_primitives = _export_primitives_for_boundary(
            member_handles,
            entity_by_handle,
            chain["pts"],
            _entity_export_primitives,
            tolerance,
        )
        if not export_primitives:
            continue

        pending.append({
            "id": _boundary_id(member_handles),
            "member_handles": member_handles,
            "members": chain["members"],
            "is_composite": len(member_handles) > 1,
            "preliminary_majority": preliminary_majority,
            "preliminary_outliers": preliminary_outliers,
            "pts": chain["pts"],
            "export_primitives": export_primitives,
            "nr": nr,
            "mat": mat,
            "anz": anz,
        })

    closing_layer = _infer_closing_layer(all_preliminary_outliers, edges_by_handle)

    raw = []
    for item in pending:
        if closing_layer:
            majority, outliers = _classify_closing_lines(
                item["members"], closing_layer, edges_by_handle,
            )
        else:
            majority = item["preliminary_majority"]
            outliers = item["preliminary_outliers"]

        raw.append({
            "id": item["id"],
            "member_handles": item["member_handles"],
            "members": item["members"],
            "is_composite": item["is_composite"],
            "majority_layer": majority,
            "layer_outliers": outliers,
            "has_layer_outliers": bool(outliers),
            "pts": item["pts"],
            "export_primitives": item["export_primitives"],
            "nr": item["nr"],
            "mat": item["mat"],
            "anz": item["anz"],
        })

    return _dedupe_boundaries(raw)


def boundaries_for_api(doc, tolerance=0.01, raw=None):
    """Closed boundaries from join detection, JSON-ready for the frontend."""
    boundaries = []
    for b in (raw if raw is not None else find_boundaries(doc, tolerance)):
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
    return boundaries


def load_dxf_document(path):
    """Load a DXF, recovering minor corruption when ezdxf allows it."""
    import ezdxf

    try:
        return ezdxf.readfile(path)
    except Exception:
        from ezdxf.recover import readfile

        doc, _auditor = readfile(path)
        return doc


def read_embedded_geometry(path, tolerance=0.01):
    """
    Part boundaries and related geometry from curve XData only.
    No text-label association — used for flattened 3D summon output.
    """
    from block_detection import find_block_inserts

    doc = load_dxf_document(path)
    return {
        "boundaries": boundaries_for_api(doc, tolerance),
        "blockInserts": find_block_inserts(doc),
        "schemeOutliers": find_scheme_outliers(doc),
    }
