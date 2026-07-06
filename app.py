import io
import json
import os
import tempfile
import zipfile
from pathlib import Path
from uuid import uuid4

from flask import Flask, jsonify, request, send_file, send_from_directory

import config
from compute_service import ComputeServiceError, create_service
from boundary_detection import read_embedded_geometry
from dxf_manual_inspector import inspect as inspect_dxf
from dxf_serializer import is_3d_dxf, merge_summoned_layer_dxfs, normalize_summoned_layers_for_export
from llm import parse_chat_intent, parse_material
from main import DEFAULT_TOLERANCE, run
from scan_inspector import apply_drill_diameter, inspect as inspect_scan

app = Flask(__name__)
JOBS_DIR = os.path.join(os.path.dirname(__file__), "tmp", "jobs")


@app.post("/api/chat")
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


@app.post("/api/inspect")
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


@app.post("/api/scan/analyze")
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


@app.post("/api/scan/apply-drill-diameter")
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


@app.post("/api/compute/summon-debug")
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


@app.post("/api/compute/summon-preview")
def compute_summon_preview():
    upload = request.files.get("file")
    if not upload:
        return jsonify({"error": "Missing file"}), 400

    fd, path = tempfile.mkstemp(suffix=".dxf")
    os.close(fd)
    summoned_path = None
    try:
        upload.save(path)
        if not is_3d_dxf(path):
            return jsonify({"error": "File is not a 3D DXF — compute summon only applies to 3D inputs."}), 400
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
        return jsonify({
            "dxfText": dxf_text,
            "boundaries": geometry_data["boundaries"],
            "blockInserts": geometry_data["blockInserts"],
            "schemeOutliers": geometry_data["schemeOutliers"],
            "routing": routing,
        })
    except ComputeServiceError as exc:
        return jsonify({"error": str(exc)}), 500
    finally:
        if os.path.isfile(path):
            os.remove(path)
        if summoned_path and os.path.isfile(summoned_path):
            os.remove(summoned_path)


@app.post("/api/process")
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


@app.get("/api/jobs/<job_id>/files/<filename>")
def get_file(job_id, filename):
    return send_from_directory(
        os.path.join(JOBS_DIR, job_id, "output"),
        filename,
    )


@app.get("/api/jobs/<job_id>/download")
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


if __name__ == "__main__":
    app.run(host=config.FLASK_HOST, port=config.PORT, debug=config.FLASK_DEBUG)
