"""Ask the configured summarizer whether it is there, without generating text."""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from typing import Any, Dict, List, Optional

from . import get_summarizer
from .base import SummarizerError
from .errors import classify

_TIMEOUT = 4


def _get_json(sm: Any, url: str) -> Any:
    headers = {"Accept": "application/json", "User-Agent": "TokenTelemetry/1.0"}
    if sm.api_key:
        headers["Authorization"] = f"Bearer {sm.api_key}"
    with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=_TIMEOUT) as resp:
        return json.loads(resp.read().decode("utf-8", "replace"))


def _ids(doc: Any, state: Optional[str] = None) -> Optional[List[str]]:
    rows = doc.get("data") if isinstance(doc, dict) else None
    if not isinstance(rows, list):
        return None
    rows = [r for r in rows if isinstance(r, dict) and isinstance(r.get("id"), str)]
    if state is None:
        return [r["id"] for r in rows]
    # Only LM Studio says which models are in memory. Without it, unknown.
    return [r["id"] for r in rows if r.get("state") == state] if any("state" in r for r in rows) else None


def probe(cfg: Dict[str, Any]) -> Dict[str, Any]:
    """``reachable`` is None when it can't be told without running the backend.
    ``offered_models`` is what the server lists, which is not the same as what
    it has loaded (``loaded_models``)."""
    backend, model = cfg.get("backend"), cfg.get("model")
    out: Dict[str, Any] = {
        "enabled": bool(cfg.get("enabled") and backend), "backend": backend, "configured_model": model,
        "endpoint": None, "reachable": None, "error_info": None, "offered_models": None, "loaded_models": None,
    }
    if not out["enabled"]:
        return out
    try:
        sm = get_summarizer(backend, model, cfg.get("openai_compat"))
        if sm is None or not sm.is_available():
            raise SummarizerError(f"summarizer '{backend}' is not available")
        if backend != "openai_compat":
            return out
        out["endpoint"] = sm.endpoint
        url = f"{sm.endpoint}/models"
        try:
            doc = _get_json(sm, url)
        except urllib.error.HTTPError as e:
            raise SummarizerError(f"HTTP {e.code} from {url}") from e
        except ValueError as e:
            raise SummarizerError(f"non-JSON response from {url}") from e
        except OSError as e:
            text = str(getattr(e, "reason", e))
            kind = "timed out" if "timed out" in text.lower() else "connection refused"
            raise SummarizerError(f"could not connect to {url}: {kind}: {text}") from e
    except SummarizerError as e:
        out["reachable"] = False
        out["error_info"] = classify(str(e), backend_name=backend or "")
        return out
    out["reachable"] = True
    out["offered_models"] = _ids(doc)
    if sm.endpoint.endswith("/v1"):
        try:
            out["loaded_models"] = _ids(_get_json(sm, sm.endpoint[:-3] + "/api/v0/models"), "loaded")
        except (OSError, ValueError):
            pass
    return out
