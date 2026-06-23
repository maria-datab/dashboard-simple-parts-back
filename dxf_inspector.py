import rhinoscriptsyntax as rs
import scriptcontext as sc
import Rhino.Geometry as rg
import re


def curve_center(crv_id):
    bbox = rs.BoundingBox(crv_id)
    c = (bbox[0] + bbox[6]) / 2.0
    return rg.Point3d(c.X, c.Y, 0)

def curve_max_y(crv_id):
    rh_crv = rs.coercecurve(crv_id)
    pts = rh_crv.ToNurbsCurve().GrevillePoints()
    return max(pt.Y for pt in pts)

def curve_top_left(crv_id):
    rh_crv = rs.coercecurve(crv_id)
    pts = list(rh_crv.ToNurbsCurve().GrevillePoints())
    max_y = max(pt.Y for pt in pts)
    top_pts = [pt for pt in pts if abs(pt.Y - max_y) < sc.doc.ModelAbsoluteTolerance]
    return min(top_pts, key=lambda pt: pt.X)

def contains_point(crv_id, pt):
    rh_crv = rs.coercecurve(crv_id)
    result = rh_crv.Contains(pt, rg.Plane.WorldXY, sc.doc.ModelAbsoluteTolerance)
    return result == rg.PointContainment.Inside

def extract_serial(txt):
    match = re.search(r'(?<!\S)(\d+)(?!\S)', txt)
    if match:
        return match.group(1)
    match = re.search(r'Pos\.?\s*(\d+)', txt)
    if match:
        return match.group(1)
    return None


def main():
    exterior = sorted(
        [o for o in rs.ObjectsByLayer("MAX Exerior") if rs.IsCurveClosed(o)],
        key=lambda c: (-curve_max_y(c), curve_center(c).X)
    )
    all_closed = [o for o in rs.ObjectsByType(rs.filter.curve) if rs.IsCurveClosed(o)]
    inner = [c for c in all_closed if c not in set(exterior)]

    amount_texts = list([o for o in rs.ObjectsByLayer("Stückzahl") if rs.IsText(o)])
    serial_texts = sorted(
        [o for o in rs.ObjectsByLayer("0S-Konst1") if rs.IsText(o)],
        key=lambda t: (-rs.TextObjectPoint(t).Y, rs.TextObjectPoint(t).X)
    )

    # --- Assign serial numbers to exterior curves ---
    serials = {}
    for t in serial_texts:
        pt = rs.TextObjectPoint(t)
        txt = rs.TextObjectText(t)
        serial = extract_serial(txt)
        if not serial:
            continue
        t_pt = rg.Point3d(pt.X, pt.Y, 0)

        candidates = sorted(
            [c for c in exterior if c not in serials],
            key=lambda c: t_pt.DistanceTo(curve_top_left(c))
        )

        assigned = next(c for c in candidates if t_pt.Y >= curve_max_y(c))
        serials[assigned] = serial

    # --- Build metadata per exterior curve and propagate to inner curves ---
    for ext in exterior:
        amount = ""
        matched_t = None

        for t in amount_texts:
            pt = rs.TextObjectPoint(t)
            if contains_point(ext, rg.Point3d(pt.X, pt.Y, 0)):
                raw = rs.TextObjectText(t) or ""
                match = re.match(r'(\d+)', raw.strip())
                if not match:
                    break
                amount = match.group(1)
                matched_t = t
                break

        if not amount:
            center = curve_center(ext)
            closest = min(amount_texts, key=lambda t: rg.Point3d(
                rs.TextObjectPoint(t).X, rs.TextObjectPoint(t).Y, 0
            ).DistanceTo(center))
            raw = rs.TextObjectText(closest) or ""
            match = re.match(r'(\d+)', raw.strip())
            if match:
                amount = match.group(1)
                matched_t = closest

        if matched_t:
            amount_texts.remove(matched_t)

        serial = serials.get(ext, "")
        metadata = {"Serial Nr": serial, "Material": "FunderMAX", "Amount": amount}

        for key, val in metadata.items():
            rs.SetUserText(ext, key, val)

        for crv in inner:
            if contains_point(ext, curve_center(crv)):
                for key, val in metadata.items():
                    rs.SetUserText(crv, key, val)


main()