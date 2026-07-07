import os
import tempfile
from pathlib import Path
from uuid import uuid4

from flask import Blueprint, jsonify, request, send_file

import config
from boundary_detection import read_embedded_geometry
from compute_service import ComputeServiceError, create_service
from dxf_serializer import merge_summoned_layer_dxfs, normalize_summoned_layers_for_export
from llm_chat import parse_chat_intent
from routes._paths import JOBS_DIR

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


def _input_suffix(filename: str) -> str:
    suffix = Path(filename or "input.dxf").suffix.lower()
    return suffix if suffix in (".dxf", ".3dm") else ".dxf"


def _solve_hops(upload):
    filename = os.path.basename(upload.filename or "input.dxf")
    suffix = _input_suffix(filename)
    fd, path = tempfile.mkstemp(suffix=suffix)
    os.close(fd)
    summoned_path = None
    job_id = str(uuid4())
    try:
        upload.save(path)
        summoned_fd, summoned_path = tempfile.mkstemp(suffix=".dxf")
        os.close(summoned_fd)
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

        job_dir = os.path.join(JOBS_DIR, job_id)
        output_dir = os.path.join(job_dir, "output")
        os.makedirs(output_dir, exist_ok=True)
        Path(os.path.join(job_dir, f"input{suffix}")).write_bytes(Path(path).read_bytes())
        Path(os.path.join(output_dir, "result.dxf")).write_text(dxf_text, encoding="utf-8")

        return {
            "jobId": job_id,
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
    payload, err = _solve_hops(upload)
    if err:
        return err
    return jsonify(payload)


@bp.post("/api/hops/solve")
def hops_solve():
    upload = request.files.get("file")
    if not upload:
        return jsonify({"error": "Missing file"}), 400
    payload, err = _solve_hops(upload)
    if err:
        return err
    return jsonify(payload)


@bp.get("/api/jobs/<job_id>/download")
def download_job(job_id):
    result_path = os.path.join(JOBS_DIR, job_id, "output", "result.dxf")
    if not os.path.isfile(result_path):
        return jsonify({"error": "Job not found"}), 404

    include_text = request.args.get("includeText", "true").lower() != "false"
    if include_text:
        return send_file(
            result_path,
            mimetype="application/dxf",
            as_attachment=True,
            download_name="result.dxf",
        )

    import ezdxf
    from io import BytesIO

    from layer_scheme import LAYER_TEXT

    doc = ezdxf.readfile(result_path)
    for entity in list(doc.modelspace()):
        if entity.dxf.layer == LAYER_TEXT:
            doc.modelspace().delete_entity(entity)
    stream = BytesIO()
    doc.write(stream)
    stream.seek(0)
    return send_file(
        stream,
        mimetype="application/dxf",
        as_attachment=True,
        download_name="result-no-text.dxf",
    )
