"""WSGI entrypoint.

Exposes a module-level ``app`` for WSGI servers (waitress) and any
standard ``wsgi:app`` loader.
"""
from __future__ import annotations

from pulsetrack import create_app

app = create_app()
