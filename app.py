import json
import os
from uuid import uuid4

from flask import Flask, jsonify, request, send_from_directory

from llm import parse_material
from main import DEFAULT_TOLERANCE, MATERIAL_TO_EXPORT, run

app = Flask(__name__)
JOBS_DIR = os.path.join(os.path.dirname(__file__), "tmp", "jobs")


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
        if not export_material or export_material == material_text:
            export_material = default_material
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


if __name__ == "__main__":
    app.run(port=5000)
