"""n8n Public API client, ported from App\\Services\\N8nService."""
from __future__ import annotations

import logging
from typing import Any

import httpx

from .config import settings

log = logging.getLogger("omniclip.n8n")


def is_configured() -> bool:
    return bool(settings.n8n_base_url and settings.n8n_api_key)


def _base() -> str:
    return settings.n8n_base_url.rstrip("/")


def _headers() -> dict[str, str]:
    return {
        "X-N8N-API-KEY": settings.n8n_api_key,
        "ngrok-skip-browser-warning": "true",
        "Accept": "application/json",
    }


def _request(method: str, path: str, **kwargs: Any) -> httpx.Response | None:
    if not is_configured():
        return None
    try:
        response = httpx.request(
            method,
            f"{_base()}/api/v1{path}",
            headers=_headers(),
            timeout=30,
            **kwargs,
        )
        if response.status_code >= 300:
            log.warning("n8n %s %s failed (%s): %s", method, path, response.status_code, response.text[:200])
        return response
    except httpx.HTTPError as exc:
        log.error("n8n %s %s exception: %s", method, path, exc)
        return None


def get_workflows() -> list[Any]:
    response = _request("GET", "/workflows")
    return (response.json().get("data") or []) if response and response.status_code < 300 else []


def get_workflow(workflow_id: str) -> dict[str, Any] | None:
    response = _request("GET", f"/workflows/{workflow_id}")
    return response.json() if response and response.status_code < 300 else None


def activate_workflow(workflow_id: str) -> bool:
    response = _request("POST", f"/workflows/{workflow_id}/activate", json={})
    return bool(response and response.status_code < 300)


def deactivate_workflow(workflow_id: str) -> bool:
    response = _request("POST", f"/workflows/{workflow_id}/deactivate", json={})
    return bool(response and response.status_code < 300)


def update_workflow(workflow_id: str, payload: dict[str, Any]) -> dict[str, Any] | None:
    response = _request("PUT", f"/workflows/{workflow_id}", json=payload)
    return response.json() if response and response.status_code < 300 else None


def delete_workflow(workflow_id: str) -> bool:
    response = _request("DELETE", f"/workflows/{workflow_id}")
    return bool(response and response.status_code < 300)


def get_executions(limit: int = 10) -> list[Any]:
    response = _request("GET", "/executions", params={"limit": limit})
    return (response.json().get("data") or []) if response and response.status_code < 300 else []


def get_execution(execution_id: str, include_data: bool = True) -> dict[str, Any] | None:
    response = _request(
        "GET", f"/executions/{execution_id}", params={"includeData": "true" if include_data else "false"}
    )
    return response.json() if response and response.status_code < 300 else None


def run_workflow(workflow_id: str, payload: dict[str, Any] | None = None) -> dict[str, Any] | None:
    response = _request("POST", f"/workflows/{workflow_id}/run", json=payload or {})
    return response.json() if response and response.status_code < 300 else None
