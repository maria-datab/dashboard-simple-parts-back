import os
import tempfile

from flask import Blueprint, jsonify, request

from scan_inspector import apply_drill_diameter, inspect as inspect_scan

bp = Blueprint("scan", __name__)


@bp.post("/api/scan/analyze")
def scan_analyze():
    upload = request.files.get("file")
    if not upload:
        return jsonify({"error": "Missing file"}), 400

    fd, path = tempfile.mkstemp(suffix=".pdf")
    os.close(fd)
    try:
        upload.save(path)
        return jsonify(inspect_scan(path))
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500
    finally:
        if os.path.isfile(path):
            os.remove(path)


@bp.post("/api/scan/apply-drill-diameter")
def scan_apply_drill_diameter():
    body = request.get_json(silent=True) or {}
    parts_by_page = body.get("partsByPage")
    drill_diameter_mm = body.get("drillDiameterMm")
    if not parts_by_page:
        return jsonify({"error": "Missing partsByPage"}), 400
    if drill_diameter_mm is None:
        return jsonify({"error": "Missing drillDiameterMm"}), 400
    try:
        return jsonify(apply_drill_diameter(parts_by_page, drill_diameter_mm))
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500
