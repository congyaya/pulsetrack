"""CSV export with a hard row cap and formula-injection neutralization.

Reports are exported as streaming CSV capped at ``max_rows`` per file. Every
cell is passed through ``neutralize_csv`` so values beginning with spreadsheet
formula characters cannot execute when opened in a spreadsheet program.
"""
from __future__ import annotations

import csv
import io
import os
import re
import time
from typing import Iterable, List, Optional, Sequence

from ..validation.sanitize import neutralize_csv

DEFAULT_MAX_ROWS = 50000

# Report slugs are reduced to this safe character set before being used in a
# filename, so a report name can never escape the export directory.
_SLUG_RE = re.compile(r"[^a-z0-9_]+")


def stream_csv(
    header: Sequence[str],
    rows: Iterable[Sequence],
    max_rows: int = DEFAULT_MAX_ROWS,
):
    """Yield CSV text chunks. Stops after ``max_rows`` data rows (hard cap)."""
    buffer = io.StringIO()
    writer = csv.writer(buffer)

    writer.writerow([neutralize_csv(h) for h in header])
    yield _drain(buffer)

    count = 0
    for row in rows:
        if count >= max_rows:
            break
        writer.writerow([neutralize_csv(c) for c in row])
        count += 1
        yield _drain(buffer)


def _drain(buffer: io.StringIO) -> str:
    data = buffer.getvalue()
    buffer.seek(0)
    buffer.truncate(0)
    return data


def to_string(header: Sequence[str], rows: List[Sequence], max_rows: int = DEFAULT_MAX_ROWS) -> str:
    """Materialize a full CSV string (used by tests and small exports)."""
    return "".join(stream_csv(header, rows, max_rows))


def safe_report_slug(report: str) -> str:
    """Reduce a report name to a filesystem-safe slug (no path traversal)."""
    slug = _SLUG_RE.sub("", (report or "").lower())
    return slug or "report"


def build_export_path(export_dir: str, report: str, *, now_ms: Optional[int] = None) -> str:
    """Return a timestamped, traversal-safe CSV path under ``export_dir``.

    The directory is created if necessary. ``os.path.basename`` is applied as a
    final guard so the resulting path can never escape ``export_dir``.
    """
    os.makedirs(export_dir, exist_ok=True)
    secs = (now_ms if now_ms is not None else int(time.time() * 1000)) / 1000
    stamp = time.strftime("%Y%m%d_%H%M%S", time.gmtime(secs))
    filename = os.path.basename(f"pulsetrack_{safe_report_slug(report)}_{stamp}.csv")
    return os.path.join(export_dir, filename)


def stream_csv_to_file(
    path: str,
    header: Sequence[str],
    rows: Iterable[Sequence],
    max_rows: int = DEFAULT_MAX_ROWS,
):
    """Yield CSV chunks to the client while persisting the same bytes to ``path``.

    A single pass feeds both the HTTP response and the on-disk file, preserving
    streaming semantics and the ``max_rows`` cap. The file handle is closed when
    the generator is exhausted (or garbage-collected on early client disconnect).
    """
    with open(path, "w", encoding="utf-8", newline="") as fh:
        for chunk in stream_csv(header, rows, max_rows=max_rows):
            fh.write(chunk)
            yield chunk
