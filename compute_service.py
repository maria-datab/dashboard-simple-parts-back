# Rhino.Compute client for simple-parts-summon2d (3D flatten on export only).

import json
from pathlib import Path
from typing import Any
from urllib import error, request

import config
from dxf_serializer import encode_file_to_base64, merge_summoned_layer_dxfs

GH_SCALAR_PATH = "{0}"


class ComputeServiceError(RuntimeError):
    """Rhino.Compute failure or bad GH response — becomes HTTP 500 in app.py."""


class ComputeService:
    def __init__(
        self,
        compute_base_url: str,
        compute_api_key: str,
        definition_path: Path,
        request_timeout_seconds: float = 120.0,
    ) -> None:
        self.compute_base_url = compute_base_url.rstrip("/")
        self.compute_api_key = compute_api_key
        self.definition_path = definition_path
        self.request_timeout_seconds = request_timeout_seconds

    def solve_summon2d(self, file_path: str, filename: str | None = None) -> dict[str, str]:
        """Send base64 CAD file to GH; return per-layer base64 flat DXFs."""
        if not self.definition_path.is_file():
            raise ComputeServiceError(f"Definition not found at {self.definition_path}")

        serialized = encode_file_to_base64(file_path)
        filename = filename or Path(file_path).name
        values = [
            {
                "ParamName": config.SUMMON_FILE_PARAM,
                "InnerTree": {
                    GH_SCALAR_PATH: [{"type": "System.String", "data": serialized}]
                },
            },
            {
                "ParamName": config.SUMMON_FILENAME_PARAM,
                "InnerTree": {
                    GH_SCALAR_PATH: [{"type": "System.String", "data": filename}]
                },
            },
        ]
        payload = self._compute_post(
            "/grasshopper",
            {
                "algo": self._bytes_to_base64(self.definition_path.read_bytes()),
                "pointer": None,
                "values": values,
            },
        )
        response_data = self._finalize_solve_response(payload)
        return self._extract_layer_outputs(response_data)

    def summon_flat_dxf(
        self, input_path: str, output_path: str, filename: str | None = None
    ) -> str:
        layer_b64 = self.solve_summon2d(input_path, filename=filename)
        merge_summoned_layer_dxfs(layer_b64, output_path)
        return output_path

    def _extract_layer_outputs(self, payload: dict[str, Any]) -> dict[str, str]:
        layer_b64: dict[str, str] = {}
        for param_name in config.SUMMON_LAYER_OUTPUTS:
            text = self._try_extract_output_text(payload, param_name)
            if text:
                layer_b64[param_name] = text
        if not layer_b64:
            names = ", ".join(config.SUMMON_LAYER_OUTPUTS)
            raise ComputeServiceError(f"Compute returned no data for any layer output ({names})")
        return layer_b64

    def _try_extract_output_text(self, payload: dict[str, Any], param_name: str) -> str | None:
        for output in payload.get("values") or payload.get("Values") or []:
            if output.get("ParamName") != param_name:
                continue
            inner_tree = output.get("InnerTree") or {}
            for branch in inner_tree.values():
                for leaf in branch:
                    data = leaf.get("data")
                    if data is not None and str(data).strip():
                        return str(data)
        return None

    def _compute_post(self, path: str, payload: dict[str, Any]) -> dict[str, Any]:
        body = json.dumps(payload).encode("utf-8")
        endpoint = f"{self.compute_base_url}{path if path.startswith('/') else f'/{path}'}"
        req = request.Request(
            endpoint,
            data=body,
            headers=self._compute_headers(),
            method="POST",
        )
        try:
            with request.urlopen(req, timeout=self.request_timeout_seconds) as response:
                return json.loads(response.read().decode("utf-8"))
        except error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            parsed = self._parse_grasshopper_response(detail)
            if parsed is not None:
                return parsed
            raise ComputeServiceError(
                f"Compute call failed {exc.code} on {path}: {detail or exc.reason}"
            ) from exc
        except error.URLError as exc:
            raise ComputeServiceError(f"Compute call failed on {path}: {exc.reason}") from exc

    @staticmethod
    def _parse_grasshopper_response(raw_body: str) -> dict[str, Any] | None:
        if not raw_body.strip():
            return None
        try:
            parsed = json.loads(raw_body)
        except json.JSONDecodeError:
            return None
        if not isinstance(parsed, dict):
            return None
        if "values" in parsed or "Values" in parsed:
            return parsed
        return None

    @staticmethod
    def _finalize_solve_response(response_data: dict[str, Any]) -> dict[str, Any]:
        values = response_data.get("values") or response_data.get("Values") or []
        errors = response_data.get("errors") or response_data.get("Errors") or []
        if not errors:
            return response_data
        if values:
            warnings = list(response_data.get("warnings") or response_data.get("Warnings") or [])
            warnings.extend(str(message) for message in errors)
            response_data["warnings"] = warnings
            response_data.pop("errors", None)
            response_data.pop("Errors", None)
            return response_data
        raise ComputeServiceError("; ".join(str(message) for message in errors))

    def _compute_headers(self) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        if self.compute_api_key:
            headers["RhinoComputeKey"] = self.compute_api_key
        return headers

    @staticmethod
    def _bytes_to_base64(payload: bytes) -> str:
        import base64

        return base64.b64encode(payload).decode("ascii")


def create_service() -> ComputeService:
    return ComputeService(
        compute_base_url=config.COMPUTE_BASE_URL,
        compute_api_key=config.COMPUTE_API_KEY,
        definition_path=config.definition_gh_path(),
        request_timeout_seconds=config.COMPUTE_TIMEOUT_SECONDS,
    )
