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
    # isolated integer surrounded by whitespace
    match = re.search(r'(?<!\S)(\d+)(?!\S)', txt)
    if match:
        return match.group(1)
    # "Pos." followed by integer
    match = re.search(r'Pos\.?\s*(\d+)', txt)
    if match:
        return match.group(1)
    return None

def extract_serial_any(txt):
    """Accept the full stripped text as the serial — used when text is inside the curve."""
    val = txt.strip()
    return val if val else None

def split_shared_layer_texts(texts):
    """Split a single text list into (serial_texts, amount_texts) based on keywords."""
    amount_keywords = re.compile(r'Stk\.|Stück', re.IGNORECASE)
    serial_texts = []
    amount_texts = []
    for t in texts:
        raw = rs.TextObjectText(t) or ""
        if amount_keywords.search(raw):
            amount_texts.append(t)
        else:
            serial_texts.append(t)
    return serial_texts, amount_texts

def separate_nested_exteriors(curves):
    """Split curves on the exterior layer into true outer boundaries and nested ones.
    A curve is nested if its center falls inside any other curve on the same layer."""
    outer = []
    nested = []
    curve_set = set(curves)
    for c in curves:
        center = curve_center(c)
        is_nested = any(
            other != c and contains_point(other, center)
            for other in curve_set
        )
        if is_nested:
            nested.append(c)
        else:
            outer.append(c)
    return outer, nested

def assign_serials_above(exterior, serial_texts):
    """Match each serial text to the nearest curve whose top is at or below the text Y."""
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

        assigned = next((c for c in candidates if t_pt.Y >= curve_max_y(c)), None)
        if assigned:
            serials[assigned] = serial
    return serials

def assign_serials_inside(exterior, serial_texts):
    """Match each serial text to the exterior curve that contains it."""
    serials = {}
    for t in serial_texts:
        txt = rs.TextObjectText(t)
        print("  [serial inside] raw text: '{}'".format(txt))
        serial = extract_serial_any(txt)
        print("  [serial inside] extracted: {}".format(serial))
        if not serial:
            continue
        pt = rs.TextObjectPoint(t)
        t_pt = rg.Point3d(pt.X, pt.Y, 0)

        matched = [(i, c) for i, c in enumerate(exterior) if c not in serials and contains_point(c, t_pt)]
        print("  [serial inside] curves containing text pt: {}".format(len(matched)))

        assigned = next(
            (c for c in exterior if c not in serials and contains_point(c, t_pt)),
            None
        )
        if assigned:
            serials[assigned] = serial
            print("  [serial inside] -> assigned '{}' to curve {}".format(serial, assigned))
        else:
            print("  [serial inside] -> no curve contained this text")
    return serials


def main(
    exterior_layer="ANSICHT Paneel",                    # "MAX Exerior" | "ANSICHT Paneel"
    serial_layer="ANSICHT Paneel Positionsnummer",      # "0S-Konst1" | "ANSICHT Paneel Positionsnummer"
    amount_layer="ANSICHT Paneel Positionsnummer",      # "Stückzahl" | "ANSICHT Paneel Positionsnummer"
    drill_layer="FERTIGUNG Bohrungen",                  # "FERTIGUNG Bohrungen" | "Bohrungen"
    serial_position="inside"                            # "above" | "inside"
):
    all_exterior = [o for o in rs.ObjectsByLayer(exterior_layer) if rs.IsCurveClosed(o)]
    exterior, nested_exterior = separate_nested_exteriors(all_exterior)

    exterior = sorted(exterior, key=lambda c: (-curve_max_y(c), curve_center(c).X))

    drill_curves = [o for o in (rs.ObjectsByLayer(drill_layer) or []) if rs.IsCurveClosed(o)]
    inner = nested_exterior + drill_curves

    # --- Resolve text lists, splitting if serial and amount share a layer ---
    if serial_layer == amount_layer and serial_position == "inside":
        all_texts = sorted(
            [o for o in rs.ObjectsByLayer(serial_layer) if rs.IsText(o)],
            key=lambda t: (-rs.TextObjectPoint(t).Y, rs.TextObjectPoint(t).X)
        )
        serial_texts, amount_texts = split_shared_layer_texts(all_texts)
        amount_texts = list(amount_texts)
        print("[split] serial_texts: {}, amount_texts: {}".format(len(serial_texts), len(amount_texts)))
        for t in serial_texts:
            print("  serial: '{}'".format(rs.TextObjectText(t)))
        for t in amount_texts:
            print("  amount: '{}'".format(rs.TextObjectText(t)))
    else:
        serial_texts = sorted(
            [o for o in rs.ObjectsByLayer(serial_layer) if rs.IsText(o)],
            key=lambda t: (-rs.TextObjectPoint(t).Y, rs.TextObjectPoint(t).X)
        )
        amount_texts = list([o for o in rs.ObjectsByLayer(amount_layer) if rs.IsText(o)])

    # --- Assign serial numbers to exterior curves ---
    if serial_position == "inside":
        serials = assign_serials_inside(exterior, serial_texts)
    else:
        serials = assign_serials_above(exterior, serial_texts)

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