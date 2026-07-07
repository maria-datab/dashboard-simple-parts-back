"""Smoke test stripped dev API (run while backend is up on PORT from .env)."""

import json
import sys
import urllib.error
import urllib.request
from pathlib import Path

BACK = Path(__file__).resolve().parent
BASE = "http://127.0.0.1:5001"
INPUT_3D = BACK / "input" / "ClientInputExample-3d.dxf"
EXPECTED_LAYER_OUTPUTS = ("Outside", "Inside", "Bores", "Text", "Sheets")


def req(method, path, data=None, headers=None, timeout=200):
    url = f"{BASE}{path}"
    body = None
    hdrs = headers or {}
    if data is not None and not isinstance(data, bytes):
        body = json.dumps(data).encode("utf-8")
        hdrs.setdefault("Content-Type", "application/json")
    elif isinstance(data, bytes):
        body = data
    request = urllib.request.Request(url, data=body, headers=hdrs, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as resp:
            raw = resp.read()
            ctype = resp.headers.get("Content-Type", "")
            if "json" in ctype:
                return resp.status, json.loads(raw.decode("utf-8"))
            return resp.status, raw
    except urllib.error.HTTPError as exc:
        raw = exc.read()
        try:
            payload = json.loads(raw.decode("utf-8"))
        except Exception:
            payload = raw.decode("utf-8", errors="replace")
        return exc.code, payload


def multipart_file(field, path):
    boundary = "----simpleparts-smoke"
    filename = path.name
    content = path.read_bytes()
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="{field}"; filename="{filename}"\r\n'
        f"Content-Type: application/octet-stream\r\n\r\n"
    ).encode("utf-8") + content + f"\r\n--{boundary}--\r\n".encode("utf-8")
    headers = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
    return body, headers


def assert_gone(path):
    status, _ = req("POST", path, data=b"", headers={"Content-Type": "application/json"})
    if status != 404:
        raise AssertionError(f"Expected 404 for stripped route {path}, got {status}")


def main():
    failures = []

    def check(name, fn):
        try:
            fn()
            print(f"PASS  {name}")
        except Exception as exc:
            failures.append((name, str(exc)))
            print(f"FAIL  {name}: {exc}")

    def chat():
        status, data = req("POST", "/api/chat", {"message": "show part 4286", "chatStep": "idle", "parts": [{"nr": "4286", "mat": "MDF", "anz": "1"}]})
        assert status == 200, data
        assert "intent" in data

    def stripped_routes_removed():
        for path in ("/api/inspect", "/api/process", "/api/scan/analyze"):
            assert_gone(path)

    def hops_solve_3d():
        if not INPUT_3D.is_file():
            raise FileNotFoundError(INPUT_3D)
        body, headers = multipart_file("file", INPUT_3D)
        status, data = req("POST", "/api/hops/solve", data=body, headers=headers, timeout=200)
        assert status == 200, data
        assert data.get("jobId"), "missing jobId"
        assert data.get("dxfText"), "missing dxfText"
        assert len(data.get("boundaries") or []) > 0, "no boundaries"
        routing = data.get("routing") or {}
        for layer in EXPECTED_LAYER_OUTPUTS:
            assert layer in routing, f"missing routing key {layer}"
        assert "Bohr" not in routing, "legacy Bohr routing key should be gone"
        main._last_job_id = data["jobId"]
        main._boundary_count = len(data["boundaries"])
        print(f"      boundaries={main._boundary_count}, jobId={main._last_job_id}")

    def job_download():
        job_id = getattr(main, "_last_job_id", None)
        if not job_id:
            raise RuntimeError("no job from hops solve")
        status, data = req("GET", f"/api/jobs/{job_id}/download")
        assert status == 200, data
        assert isinstance(data, bytes) and len(data) > 1000, "download too small"
        assert data[:10].lstrip().startswith(b"0"), "does not look like DXF"
        print(f"      downloaded {len(data)} bytes")

    def hops_alias():
        body, headers = multipart_file("file", INPUT_3D)
        status, data = req("POST", "/api/compute/summon-preview", data=body, headers=headers, timeout=200)
        assert status == 200, data
        assert data.get("dxfText")

    check("NL chat /api/chat", chat)
    check("stripped routes 404", stripped_routes_removed)
    check("Hops solve 3D DXF /api/hops/solve", hops_solve_3d)
    check("Job download /api/jobs/<id>/download", job_download)
    check("Summon-preview alias", hops_alias)

    def hops_solve_2d():
        path_2d = BACK / "input" / "ClientInputExample-w-metadata.dxf"
        if not path_2d.is_file():
            raise FileNotFoundError(path_2d)
        body, headers = multipart_file("file", path_2d)
        status, data = req("POST", "/api/hops/solve", data=body, headers=headers, timeout=200)
        if status != 200:
            print(f"WARN  Hops solve 2D DXF: Compute rejected flat layout (expected — GH expects 3D solids)")
            return
        print(f"      2D boundaries={len(data.get('boundaries') or [])}")

    check("Hops solve 2D DXF (optional)", hops_solve_2d)

    print()
    if failures:
        print(f"{len(failures)} failure(s):")
        for name, err in failures:
            print(f"  - {name}: {err}")
        sys.exit(1)
    print("All API smoke tests passed.")


if __name__ == "__main__":
    main()
