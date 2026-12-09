"""Central error handling.

Services raise :class:`ApiError` for expected failures; the registered handlers
convert every error into a uniform JSON envelope ``{"code", "msg"}`` for API
clients, or a friendly HTML/HTMX fragment for browser requests. Unhandled
exceptions are caught at the top level and never leak a stack trace to clients.
"""
from __future__ import annotations

import logging

from flask import Response, g, jsonify, render_template, request
from werkzeug.exceptions import HTTPException

logger = logging.getLogger("pulsetrack.errors")


class ApiError(Exception):
    """An expected, client-facing error with an HTTP status code."""

    def __init__(self, code: int, msg: str, detail: str | None = None):
        super().__init__(msg)
        self.code = code
        self.msg = msg
        self.detail = detail


def _wants_json() -> bool:
    if request.path.startswith("/api/"):
        return True
    accept = request.headers.get("Accept", "")
    return "application/json" in accept and "text/html" not in accept


def _error_response(code: int, msg: str):
    correlation = getattr(g, "correlation_id", "-")
    if _wants_json():
        payload = {"code": code, "msg": msg, "correlation_id": correlation}
        resp: Response = jsonify(payload)
        resp.status_code = code
        return resp
    # HTMX path: render a small self-contained fragment so HTMX swaps an inline
    # error block into the target instead of the full-page error chrome.
    if request.headers.get("HX-Request") == "true":
        try:
            html = render_template("_error_fragment.html", code=code, msg=msg,
                                   correlation=correlation)
        except Exception:  # templating must never mask the original error
            html = f"<div class='toast toast-error'>Error {code}: {msg}</div>"
        return Response(html, status=code, mimetype="text/html")
    # HTML path: render a friendly full-page error.
    try:
        html = render_template("error.html", code=code, msg=msg, correlation=correlation)
    except Exception:  # templating must never mask the original error
        html = f"<div class='toast toast-error'>Error {code}: {msg}</div>"
    return Response(html, status=code, mimetype="text/html")


def register_error_handlers(app) -> None:
    @app.errorhandler(ApiError)
    def _handle_api_error(err: ApiError):
        logger.warning(
            "api_error code=%s msg=%s detail=%s corr=%s path=%s",
            err.code, err.msg, err.detail, getattr(g, "correlation_id", "-"), request.path,
        )
        return _error_response(err.code, err.msg)

    @app.errorhandler(HTTPException)
    def _handle_http_error(err: HTTPException):
        return _error_response(err.code or 500, err.description or err.name)

    @app.errorhandler(Exception)
    def _handle_unexpected(err: Exception):
        # Log the full traceback server-side; never expose it to the client.
        logger.exception(
            "unhandled_exception corr=%s path=%s",
            getattr(g, "correlation_id", "-"), request.path,
        )
        return _error_response(500, "Internal server error")
