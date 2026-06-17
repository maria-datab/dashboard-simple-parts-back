import os
from uuid import uuid4

from flask import Flask, jsonify, request, send_from_directory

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

    run(
        os.path.join(job_dir, "input.dxf"),
        output_dir,
        MATERIAL_TO_EXPORT,
        DEFAULT_TOLERANCE,
    )

    files = os.listdir(output_dir)
    return jsonify({
        "jobId": job_id,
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
