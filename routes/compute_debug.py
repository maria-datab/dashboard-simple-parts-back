import os
import tempfile

from flask import Blueprint, jsonify, request

from compute_service import ComputeServiceError, create_service
from dxf_serializer import is_3d_dxf

bp = Blueprint("compute_debug", __name__)


@bp.post("/api/compute/summon-debug")
def compute_summon_debug():
    upload = request.files.get("file")
    if not upload:
        return jsonify({"error": "Missing file"}), 400

    fd, path = tempfile.mkstemp(suffix=".dxf")
    os.close(fd)
    try:
        upload.save(path)
        if not is_3d_dxf(path):
            return jsonify({"error": "File is not a 3D DXF — compute summon only applies to 3D inputs."}), 400
        debug = create_service().debug_summon2d(
            path, filename=os.path.basename(upload.filename or "input.dxf")
        )
        return jsonify(debug)
    except ComputeServiceError as exc:
        return jsonify({"error": str(exc)}), 500
    finally:
        if os.path.isfile(path):
            os.remove(path)
