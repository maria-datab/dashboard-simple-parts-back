import io
import json
import os
import zipfile
from uuid import uuid4

from flask import Flask, jsonify, request, send_file, send_from_directory

from llm import parse_chat_intent, parse_material
from main import DEFAULT_TOLERANCE, MATERIAL_TO_EXPORT, run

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


@app.post("/api/process")
def process():
    job_id = str(uuid4())
    job_dir = os.path.join(JOBS_DIR, job_id)
    output_dir = os.path.join(job_dir, "output")
    os.makedirs(output_dir)

    request.files["file"].save(os.path.join(job_dir, "input.dxf"))

    export_material = request.form.get("exportMaterial") or MATERIAL_TO_EXPORT
    overrides = json.loads(request.form.get("metadataOverrides") or "{}")
    material_text = request.form.get("materialText")
    default_material = None

    if material_text:
        known = list({v["mat"] for v in overrides.values() if v.get("mat")})
        default_material = parse_material(material_text, known)
        for handle, ov in overrides.items():
            if not ov.get("mat"):
                ov["mat"] = default_material

    run(
        os.path.join(job_dir, "input.dxf"),
        output_dir,
        export_material,
        DEFAULT_TOLERANCE,
        metadata_overrides=overrides,
        default_material=default_material,
    )

    files = os.listdir(output_dir)
    return jsonify({
        "jobId": job_id,
        "exportMaterial": export_material,
        "dxfFiles": [f for f in files if f.lower().endswith(".dxf")],
        "csvFiles": [f for f in files if f.lower().endswith(".csv")],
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
    if not os.path.isdir(output_dir):
        return jsonify({"error": "Job not found"}), 404

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for name in os.listdir(output_dir):
            path = os.path.join(output_dir, name)
            if os.path.isfile(path):
                zf.write(path, name)
    buf.seek(0)
    return send_file(buf, mimetype="application/zip", as_attachment=True, download_name="export.zip")


if __name__ == "__main__":
    app.run(port=5000)
