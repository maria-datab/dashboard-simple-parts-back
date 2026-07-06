import os
import tempfile
from pathlib import Path
from uuid import uuid4

from flask import Blueprint, jsonify, request

import config
from boundary_detection import read_embedded_geometry
from compute_service import ComputeServiceError, create_service
from dxf_serializer import is_3d_dxf, merge_summoned_layer_dxfs, normalize_summoned_layers_for_export
from llm_chat import parse_chat_intent

bp = Blueprint("core", __name__)


@bp.post("/api/chat")
def chat():
    body = request.get_json(silent=True) or {}
    return jsonify(
        parse_chat_intent(
            body.get("message", ""),
            body.get("chatStep", "idle"),
            body.get("parts", []),
            body.get("knownMaterials"),
        )
    )


def _solve_summon_preview(upload):
    fd, path = tempfile.mkstemp(suffix=".dxf")
    os.close(fd)
    summoned_path = None
    try:
        upload.save(path)
        if not is_3d_dxf(path):
            return None, (jsonify({"error": "File is not a 3D DXF — compute summon only applies to 3D inputs."}), 400)
        summoned_fd, summoned_path = tempfile.mkstemp(suffix=".dxf")
        os.close(summoned_fd)
        filename = os.path.basename(upload.filename or "input.dxf")
        service = create_service()
        layer_b64 = service.solve_summon2d(path, filename=filename)
        merge_summoned_layer_dxfs(layer_b64, summoned_path)
        normalize_summoned_layers_for_export(summoned_path)
        geometry_data = read_embedded_geometry(summoned_path)
        dxf_text = Path(summoned_path).read_text(encoding="utf-8", errors="replace")
        routing = {
            name: {
                "hasData": bool(str(layer_b64.get(name, "")).strip()),
                "dataLength": len(layer_b64.get(name, "")),
            }
            for name in config.SUMMON_LAYER_OUTPUTS
        }
        return {
            "dxfText": dxf_text,
            "boundaries": geometry_data["boundaries"],
            "blockInserts": geometry_data["blockInserts"],
            "schemeOutliers": geometry_data["schemeOutliers"],
            "routing": routing,
        }, None
    except ComputeServiceError as exc:
        return None, (jsonify({"error": str(exc)}), 500)
    finally:
        if os.path.isfile(path):
            os.remove(path)
        if summoned_path and os.path.isfile(summoned_path):
            os.remove(summoned_path)


@bp.post("/api/compute/summon-preview")
def compute_summon_preview():
    upload = request.files.get("file")
    if not upload:
        return jsonify({"error": "Missing file"}), 400
    payload, err = _solve_summon_preview(upload)
    if err:
        return err
    return jsonify(payload)


@bp.post("/api/hops/solve")
def hops_solve():
    """Alias for summon-preview; front may adopt this path when stripped dev lands."""
    return compute_summon_preview()
