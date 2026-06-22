import rhinoscriptsyntax as rs
import scriptcontext as sc
import Rhino.Geometry as rg
import re


def curve_center(crv_id):
    bbox = rs.BoundingBox(crv_id)
    if bbox:
        c = (bbox[0] + bbox[6]) / 2.0
        return rg.Point3d(c.X, c.Y, 0)
    return None


def contains_point(crv_id, pt):
    rh_crv = rs.coercecurve(crv_id)
    if not rh_crv or not pt:
        return False
    result = rh_crv.Contains(pt, rg.Plane.WorldXY, sc.doc.ModelAbsoluteTolerance)
    return result == rg.PointContainment.Inside


def main():
    print("--- Metadata Injector ---")

    exterior = [o for o in (rs.ObjectsByLayer("MAX Exerior") or []) if rs.IsCurveClosed(o)]
    all_closed = [o for o in rs.ObjectsByType(rs.filter.curve) if rs.IsCurveClosed(o)]
    inner = [c for c in all_closed if c not in set(exterior)]

    amount_texts = [o for o in (rs.ObjectsByLayer("Stückzahl") or []) if rs.IsText(o)]
    serial_texts = [o for o in (rs.ObjectsByLayer("0S-Konst1") or []) if rs.IsText(o)]

    print("{} exterior, {} inner, {} amount texts, {} serial texts".format(
        len(exterior), len(inner), len(amount_texts), len(serial_texts)))

    # --- Assign serial numbers to exterior curves (1:1, greedy, Y-rule) ---
    serials = {}
    for t in serial_texts:
        pt  = rs.TextObjectPoint(t)
        txt = rs.TextObjectText(t)
        if not pt or not txt:
            continue

        match = re.search(r'\s(\d+)\s', ' ' + txt + ' ')
        txt = match.group(1) if match else ""
        if not txt:
            print("  [WARN] No integer found in serial text '{}' — skipped.".format(rs.TextObjectText(t)))
            continue

        t_pt = rg.Point3d(pt.X, pt.Y, 0)

        candidates = sorted(
            [c for c in exterior if c not in serials],
            key=lambda c: t_pt.DistanceTo(curve_center(c))
        )

        assigned = next((c for c in candidates if t_pt.Y >= curve_center(c).Y), None)

        if assigned:
            serials[assigned] = txt
        else:
            print("  [WARN] '{}' is below all remaining curves — unassigned.".format(txt))

    # --- Build metadata per exterior curve and propagate to inner curves ---
    for ext in exterior:

        # Amount: first Stückzahl text inside the curve, else closest to center
        amount = ""
        for t in amount_texts:
            pt = rs.TextObjectPoint(t)
            if pt and contains_point(ext, rg.Point3d(pt.X, pt.Y, 0)):
                raw = rs.TextObjectText(t) or ""
                match = re.match(r'(\d+)', raw.strip())
                amount = match.group(1) if match else ""
                break
        
        if not amount:
            center = curve_center(ext)
            closest = min(amount_texts, key=lambda t: rg.Point3d(
                rs.TextObjectPoint(t).X, rs.TextObjectPoint(t).Y, 0
            ).DistanceTo(center), default=None)
            if closest:
                raw = rs.TextObjectText(closest) or ""
                match = re.match(r'(\d+)', raw.strip())
                amount = match.group(1) if match else ""
                print("  [INFO] No amount inside curve {} — using closest: '{}'".format(ext, amount))

        serial = serials.get(ext, "")
        metadata = {"Serial Nr": serial, "Material": "FunderMAX", "Amount": amount}

        print("Exterior {} | {}".format(ext, metadata))

        for key, val in metadata.items():
            rs.SetUserText(ext, key, val)

        for crv in inner:
            if contains_point(ext, curve_center(crv)):
                for key, val in metadata.items():
                    rs.SetUserText(crv, key, val)

    print("--- Done ---")


main()