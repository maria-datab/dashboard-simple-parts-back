import os
import tempfile

from flask import Blueprint, jsonify, request

from compute_service import ComputeServiceError, create_service

bp = Blueprint("compute_debug", __name__)


def _input_suffix(filename: str) -> str:
    from pathlib import Path
    suffix = Path(filename or "input.dxf").suffix.lower()
    return suffix if suffix in (".dxf", ".3dm") else ".dxf"


@bp.post("/api/compute/summon-debug")
def compute_summon_debug():
    upload = request.files.get("file")
    if not upload:
        return jsonify({"error": "Missing file"}), 400

    fd, path = tempfile.mkstemp(suffix=_input_suffix(upload.filename or "input.dxf"))
    os.close(fd)
    try:
        upload.save(path)
        debug = create_service().debug_summon2d(
            path, filename=os.path.basename(upload.filename or "input.dxf")
        )
        return jsonify(debug)
    except ComputeServiceError as exc:
        return jsonify({"error": str(exc)}), 500
    finally:
        if os.path.isfile(path):
            os.remove(path)
