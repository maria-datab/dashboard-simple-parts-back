import os
import tempfile

from flask import Blueprint, jsonify, request

from dxf_manual_inspector import inspect as inspect_dxf

bp = Blueprint("inspect", __name__)


@bp.post("/api/inspect")
def inspect():
    upload = request.files.get("file")
    if not upload:
        return jsonify({"error": "Missing file"}), 400

    text_position = request.form.get("textPosition") or request.form.get("serialPosition", "inside")
    if text_position == "above":
        text_position = "outside"
    if text_position not in ("inside", "outside"):
        text_position = "inside"

    fd, path = tempfile.mkstemp(suffix=".dxf")
    os.close(fd)
    try:
        upload.save(path)
        result = inspect_dxf(path, text_position=text_position)
        return jsonify(result)
    except Exception as exc:
        return jsonify({"error": str(exc)}), 500
    finally:
        if os.path.isfile(path):
            os.remove(path)
