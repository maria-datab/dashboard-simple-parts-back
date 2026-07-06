import io
import json
import os
import zipfile
from uuid import uuid4

from flask import Blueprint, jsonify, request, send_file, send_from_directory

from compute_service import ComputeServiceError, create_service
from dxf_serializer import is_3d_dxf, normalize_summoned_layers_for_export
from llm_chat import parse_material
from main import DEFAULT_TOLERANCE, run
from routes._paths import JOBS_DIR

bp = Blueprint("export", __name__)


@bp.post("/api/process")
def process():
    job_id = str(uuid4())
    job_dir = os.path.join(JOBS_DIR, job_id)
    output_dir = os.path.join(job_dir, "output")
    os.makedirs(output_dir)

    try:
        upload = request.files["file"]
    except KeyError:
        return jsonify({"error": "Missing file"}), 400

    original_filename = os.path.basename(upload.filename or "input.dxf")
    upload.save(os.path.join(job_dir, "input.dxf"))

    try:
        overrides = json.loads(request.form.get("metadataOverrides") or "{}")
    except json.JSONDecodeError as exc:
        return jsonify({"error": str(exc)}), 400

    material_text = request.form.get("materialText")
    only_complete = request.form.get("onlyComplete", "").lower() in ("true", "1", "yes")
    default_material = None

    if material_text and not only_complete:
        try:
            known = list({v["mat"] for v in overrides.values() if v.get("mat")})
            default_material = parse_material(material_text, known)
            for handle, ov in overrides.items():
                if not ov.get("mat"):
                    ov["mat"] = default_material
        except Exception:
            raise

    input_path = os.path.join(job_dir, "input.dxf")
    is_3d = is_3d_dxf(input_path)

    if is_3d:
        summoned_path = os.path.join(job_dir, "summoned_flat.dxf")
        try:
            create_service().summon_flat_dxf(
                input_path, summoned_path, filename=original_filename
            )
            normalize_summoned_layers_for_export(summoned_path)
            input_path = summoned_path
        except ComputeServiceError as exc:
            return jsonify({"error": str(exc)}), 500

    try:
        run(
            input_path,
            output_dir,
            DEFAULT_TOLERANCE,
            metadata_overrides=overrides,
            default_material=default_material,
            only_complete=only_complete,
        )
    except Exception:
        raise

    export_root = os.path.join(output_dir, "Export")
    dxf_files = []
    csv_files = []
    if os.path.isdir(export_root):
        for dirpath, _, filenames in os.walk(export_root):
            for name in filenames:
                rel = os.path.relpath(os.path.join(dirpath, name), output_dir)
                if name.lower().endswith(".dxf"):
                    dxf_files.append(rel)
                elif name.lower().endswith(".csv"):
                    csv_files.append(rel)

    return jsonify({
        "jobId": job_id,
        "dxfFiles": dxf_files,
        "csvFiles": csv_files,
    })


@bp.get("/api/jobs/<job_id>/files/<filename>")
def get_file(job_id, filename):
    return send_from_directory(
        os.path.join(JOBS_DIR, job_id, "output"),
        filename,
    )


@bp.get("/api/jobs/<job_id>/download")
def download_job(job_id):
    output_dir = os.path.join(JOBS_DIR, job_id, "output")
    export_root = os.path.join(output_dir, "Export")
    if not os.path.isdir(export_root):
        return jsonify({"error": "Job not found"}), 404

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for dirpath, _, filenames in os.walk(export_root):
            for name in filenames:
                path = os.path.join(dirpath, name)
                arcname = os.path.relpath(path, export_root)
                zf.write(path, arcname)
    buf.seek(0)
    return send_file(buf, mimetype="application/zip", as_attachment=True, download_name="export.zip")
