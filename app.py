import io
import json
import os
import tempfile
import zipfile
from uuid import uuid4

from flask import Flask, jsonify, request, send_file, send_from_directory

from dxf_automatic_inspector import inspect as inspect_automatic
from dxf_manual_inspector import inspect as inspect_manual
from llm import parse_chat_intent, parse_material
from main import DEFAULT_TOLERANCE, run
from scan_inspector import inspect as inspect_scan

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

    inspect_mode = request.form.get("inspectMode", "manual")
    if inspect_mode not in ("manual", "automatic"):
        inspect_mode = "manual"

    exterior_layer = request.form.get("exteriorLayer", "")
    serial_layer = request.form.get("serialLayer", "")
    amount_layer = request.form.get("amountLayer", "")
    drill_layer = request.form.get("drillLayer", "")
    serial_position = request.form.get("serialPosition", "inside")
    if serial_position not in ("inside", "above"):
        serial_position = "inside"

    fd, path = tempfile.mkstemp(suffix=".dxf")
    os.close(fd)
    try:
        upload.save(path)
        if inspect_mode == "automatic":
            result = inspect_automatic(
                path,
                serial_layer=serial_layer,
                amount_layer=amount_layer,
                serial_position=serial_position,
            )
        else:
            result = inspect_manual(
                path,
                exterior_layer=exterior_layer,
                serial_layer=serial_layer,
                amount_layer=amount_layer,
                drill_layer=drill_layer,
                serial_position=serial_position,
            )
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


@app.post("/api/process")
def process():
    job_id = str(uuid4())
    job_dir = os.path.join(JOBS_DIR, job_id)
    output_dir = os.path.join(job_dir, "output")
    os.makedirs(output_dir)

    request.files["file"].save(os.path.join(job_dir, "input.dxf"))

    overrides = json.loads(request.form.get("metadataOverrides") or "{}")
    material_text = request.form.get("materialText")
    only_complete = request.form.get("onlyComplete", "").lower() in ("true", "1", "yes")
    default_material = None

    if material_text and not only_complete:
        known = list({v["mat"] for v in overrides.values() if v.get("mat")})
        default_material = parse_material(material_text, known)
        for handle, ov in overrides.items():
            if not ov.get("mat"):
                ov["mat"] = default_material

    run(
        os.path.join(job_dir, "input.dxf"),
        output_dir,
        DEFAULT_TOLERANCE,
        metadata_overrides=overrides,
        default_material=default_material,
        only_complete=only_complete,
    )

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
    app.run(port=5000)
