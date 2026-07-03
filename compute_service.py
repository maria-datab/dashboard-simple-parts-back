# Rhino.Compute client for simple-parts-summon2d (3D flatten on export only).

import json
import os
import threading
import time
from contextlib import nullcontext
from pathlib import Path
from typing import Any
from urllib import error, request

import config
from dxf_serializer import encode_file_to_base64, merge_summoned_layer_dxfs

# #region agent log
_DEBUG_LOG = os.path.normpath(
    os.path.join(os.path.dirname(__file__), "..", "debug-8bfa73.log")
)
_DEBUG_LOG_680589 = os.path.normpath(
    os.path.join(os.path.dirname(__file__), "..", "debug-680589.log")
)
_GRASSHOPPER_ACTIVE = 0
_GRASSHOPPER_ACTIVE_LOCK = threading.Lock()
_GRASSHOPPER_CALL_LOCK = threading.Lock()


def _debug_log_680589(
    hypothesis_id: str, location: str, message: str, data: dict | None = None, run_id: str = "pre-fix"
) -> None:
    try:
        payload = {
            "sessionId": "680589",
            "runId": run_id,
            "hypothesisId": hypothesis_id,
            "location": location,
            "message": message,
            "data": data or {},
            "timestamp": int(time.time() * 1000),
        }
        with open(_DEBUG_LOG_680589, "a", encoding="utf-8") as f:
            f.write(json.dumps(payload) + "\n")
    except OSError:
        pass


# #endregion


def _agent_log(hypothesis_id: str, location: str, message: str, data: dict | None = None, run_id: str = "pre-fix") -> None:
    try:
        payload = {
            "sessionId": "8bfa73",
            "runId": run_id,
            "hypothesisId": hypothesis_id,
            "location": location,
            "message": message,
            "data": data or {},
            "timestamp": int(time.time() * 1000),
        }
        with open(_DEBUG_LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(payload) + "\n")
    except OSError:
        pass


# #endregion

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
        response_data = self._solve_summon2d_response(file_path, filename=filename)
        return self._extract_layer_outputs(response_data)

    def debug_summon2d(self, file_path: str, filename: str | None = None) -> dict[str, Any]:
        """Run summon2d and return a routing summary (param names, types, string previews)."""
        filename = filename or Path(file_path).name
        serialized = encode_file_to_base64(file_path)
        response_data = self._solve_summon2d_response(file_path, filename=filename)
        return {
            "computeBaseUrl": self.compute_base_url,
            "definition": self.definition_path.name,
            "inputs": [
                {
                    "paramName": config.SUMMON_FILE_PARAM,
                    "type": "System.String",
                    "dataLength": len(serialized),
                    "preview": serialized[:120],
                },
                {
                    "paramName": config.SUMMON_FILENAME_PARAM,
                    "type": "System.String",
                    "dataLength": len(filename),
                    "preview": filename,
                },
            ],
            "outputs": self._summarize_gh_values(response_data),
            "expectedOutputs": list(config.SUMMON_LAYER_OUTPUTS),
            "routing": self._summarize_routing(response_data),
            "errors": [str(message) for message in (response_data.get("errors") or response_data.get("Errors") or [])],
            "warnings": [str(message) for message in (response_data.get("warnings") or response_data.get("Warnings") or [])],
        }

    def _solve_summon2d_response(self, file_path: str, filename: str | None = None) -> dict[str, Any]:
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
        # #region agent log
        values_out = response_data.get("values") or response_data.get("Values") or []
        errors = response_data.get("errors") or response_data.get("Errors") or []
        warnings = response_data.get("warnings") or response_data.get("Warnings") or []
        _agent_log(
            "H1",
            "compute_service.py:solve_summon2d",
            "compute response summary",
            {
                "computeBaseUrl": self.compute_base_url,
                "outputParamNames": [v.get("ParamName") for v in values_out],
                "errorCount": len(errors),
                "warningCount": len(warnings),
                "errorSample": [str(m)[:200] for m in errors[:2]],
                "warningSample": [str(m)[:200] for m in warnings[:2]],
            },
        )
        # #endregion
        return response_data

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
            detail = self._summarize_gh_messages(payload)
            msg = f"Compute returned no data for any layer output ({names})"
            if detail:
                msg = f"{msg}. {detail}"
            # #region agent log
            _agent_log(
                "H2",
                "compute_service.py:_extract_layer_outputs",
                "empty layer outputs",
                {"detail": detail, "layerNames": list(config.SUMMON_LAYER_OUTPUTS)},
            )
            # #endregion
            raise ComputeServiceError(msg)
        return layer_b64

    @staticmethod
    def _summarize_gh_messages(payload: dict[str, Any]) -> str:
        messages: list[str] = []
        for key in ("errors", "Errors", "warnings", "Warnings"):
            messages.extend(str(message) for message in (payload.get(key) or []))
        if not messages:
            return ""
        unique = list(dict.fromkeys(messages))
        sample = unique[:3]
        suffix = f" (+{len(unique) - len(sample)} more)" if len(unique) > len(sample) else ""
        return "Grasshopper: " + "; ".join(sample) + suffix

    def _try_extract_output_text(self, payload: dict[str, Any], param_name: str) -> str | None:
        return self._try_extract_output_text_static(payload, param_name)

    @staticmethod
    def _summarize_gh_values(payload: dict[str, Any], preview_chars: int = 120) -> list[dict[str, Any]]:
        summarized: list[dict[str, Any]] = []
        for output in payload.get("values") or payload.get("Values") or []:
            param_name = output.get("ParamName")
            inner_tree = output.get("InnerTree") or {}
            branches: list[dict[str, Any]] = []
            for branch_path, leaves in inner_tree.items():
                for index, leaf in enumerate(leaves):
                    data = leaf.get("data")
                    entry: dict[str, Any] = {
                        "branch": branch_path,
                        "index": index,
                        "type": leaf.get("type"),
                        "hasData": data is not None and str(data).strip() != "",
                    }
                    if entry["hasData"]:
                        text = str(data)
                        entry["dataLength"] = len(text)
                        entry["preview"] = text[:preview_chars]
                    branches.append(entry)
            summarized.append(
                {
                    "paramName": param_name,
                    "branchCount": len(branches),
                    "branches": branches,
                }
            )
        return summarized

    @staticmethod
    def _summarize_routing(payload: dict[str, Any]) -> dict[str, dict[str, Any]]:
        routing: dict[str, dict[str, Any]] = {}
        for param_name in config.SUMMON_LAYER_OUTPUTS:
            text = ComputeService._try_extract_output_text_static(payload, param_name)
            routing[param_name] = {
                "hasData": bool(text),
                "dataLength": len(text) if text else 0,
                "preview": text[:120] if text else "",
            }
        return routing

    @staticmethod
    def _try_extract_output_text_static(payload: dict[str, Any], param_name: str) -> str | None:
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
        # #region agent log
        global _GRASSHOPPER_ACTIVE
        with _GRASSHOPPER_ACTIVE_LOCK:
            _GRASSHOPPER_ACTIVE += 1
            active_concurrent = _GRASSHOPPER_ACTIVE
        _debug_log_680589(
            "H1",
            "compute_service.py:_compute_post",
            "grasshopper request start",
            {
                "path": path,
                "activeConcurrent": active_concurrent,
                "payloadBytes": len(body),
                "algoBytes": len(payload.get("algo") or ""),
            },
            run_id="post-fix",
        )
        # #endregion
        req = request.Request(
            endpoint,
            data=body,
            headers=self._compute_headers(),
            method="POST",
        )
        call_lock = _GRASSHOPPER_CALL_LOCK if path == "/grasshopper" else nullcontext()
        try:
            with call_lock:
                with request.urlopen(req, timeout=self.request_timeout_seconds) as response:
                    result = json.loads(response.read().decode("utf-8"))
                    # #region agent log
                    values = result.get("values") or result.get("Values") or []
                    _debug_log_680589(
                        "H1",
                        "compute_service.py:_compute_post",
                        "grasshopper request ok",
                        {
                            "path": path,
                            "valueCount": len(values),
                            "outputParams": [v.get("ParamName") for v in values],
                        },
                        run_id="post-fix",
                    )
                    # #endregion
                    return result
        except error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="ignore")
            parsed = self._parse_grasshopper_response(detail)
            if parsed is not None:
                return parsed
            # #region agent log
            _agent_log(
                "H1",
                "compute_service.py:_compute_post",
                "compute HTTP error",
                {
                    "status": exc.code,
                    "path": path,
                    "detailPreview": detail[:500] if detail else exc.reason,
                    "activeChildren": self._fetch_active_children(),
                    "geometryExeExists": self._expected_geometry_exe_exists(),
                },
            )
            # #endregion
            hint = self._local_compute_setup_hint()
            msg = f"Compute call failed {exc.code} on {path}: {detail or exc.reason}"
            if hint:
                msg = f"{msg}. {hint}"
            # #region agent log
            _debug_log_680589(
                "H1",
                "compute_service.py:_compute_post",
                "grasshopper request failed",
                {
                    "path": path,
                    "status": exc.code,
                    "detailPreview": detail[:300] if detail else exc.reason,
                    "parsedHasValues": parsed is not None,
                },
            )
            # #endregion
            raise ComputeServiceError(msg) from exc
        except error.URLError as exc:
            # #region agent log
            _debug_log_680589(
                "H3",
                "compute_service.py:_compute_post",
                "grasshopper connection failed",
                {"path": path, "reason": str(exc.reason)},
            )
            # #endregion
            raise ComputeServiceError(f"Compute call failed on {path}: {exc.reason}") from exc
        finally:
            # #region agent log
            with _GRASSHOPPER_ACTIVE_LOCK:
                _GRASSHOPPER_ACTIVE = max(0, _GRASSHOPPER_ACTIVE - 1)
            # #endregion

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

    def _fetch_active_children(self) -> str | None:
        try:
            req = request.Request(
                f"{self.compute_base_url}/activechildren",
                headers=self._compute_headers(),
                method="GET",
            )
            with request.urlopen(req, timeout=5) as response:
                return response.read().decode("utf-8", errors="ignore")
        except (error.URLError, OSError):
            return None

    @staticmethod
    def _expected_geometry_exe_exists() -> bool:
        geometry_exe = Path(
            r"C:\Users\maria\Documents\dataB\compute\compute.geometry\compute.geometry.exe"
        )
        return geometry_exe.is_file()

    def _local_compute_setup_hint(self) -> str:
        if "127.0.0.1" not in self.compute_base_url and "localhost" not in self.compute_base_url:
            return ""
        children = self._fetch_active_children()
        if children == "0" or not self._expected_geometry_exe_exists():
            return (
                "Local Rhino Compute has no geometry workers. Deploy compute.geometry.exe to "
                "C:\\Users\\maria\\Documents\\dataB\\compute\\compute.geometry\\ and restart "
                "rhino.compute.exe with --spawn-on-startup."
            )
        return ""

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
