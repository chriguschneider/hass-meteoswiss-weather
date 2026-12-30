"""Point-major files: binary search for the point's contiguous block."""

from __future__ import annotations

from ..const import FORECAST_ENCODING, HOURLY_BLOCK_CHUNK_BYTES
from ..models import FileLayout, ForecastPoint
from .layout import _row_key, _target_key
from .reader import (
    RangeReader,
    _parse_row,
    _read_header,
    _read_row_after,
    _read_row_before,
    _Row,
)

# ---------------------------------------------------------------------------
# Point-major: binary search for the point's contiguous block
# ---------------------------------------------------------------------------


async def _lower_bound(
    reader: RangeReader, layout: FileLayout, target: tuple, text: bool
) -> int:
    """Smallest offset whose following row has ``key >= target`` (bisect left)."""
    lo, hi = 0, await reader.size()
    while lo < hi:
        mid = (lo + hi) // 2
        row = await _read_row_after(reader, mid)
        if row is None or _row_key(layout, row, text) >= target:
            hi = mid
        else:
            lo = mid + 1
    return lo


def _is_target(row: _Row, point: ForecastPoint) -> bool:
    return (row.point_type_id, row.point_id) == (point.point_type_id, point.point_id)


async def _cached_start_valid(
    reader: RangeReader, point: ForecastPoint, block_start: int
) -> bool:
    """Whether ``block_start`` is still the point's first row (one-probe check).

    Order-free on purpose: a block is contiguous in any sort order, so its first
    row is the one whose predecessor belongs to another point (a number- or
    text-sorted file both verify).
    """
    at = await _read_row_after(reader, max(0, block_start - 1))
    if at is None or at.start != block_start or not _is_target(at, point):
        return False
    before = await _read_row_before(reader, block_start)
    if before is None:
        return False  # cannot prove it is the first row → re-search to be safe
    return not _is_target(before, point)


async def _read_block_forward(
    reader: RangeReader, layout: FileLayout, point: ForecastPoint, scan_start: int
) -> tuple[bytes, int | None]:
    """Read from ``scan_start`` the rows of exactly ``point``.

    Returns ``(rows, first_row_offset)``. In a ``point_type`` file the block ends
    where the (type, id) changes. In an id-sorted file the same id also holds
    other types' rows (89 ids are shared, docs/ogd.md §E4), so those are skipped
    and the scan ends where the *id* changes.
    """
    size = await reader.size()
    by_id = layout is FileLayout.POINT_MAJOR_ID
    pos = scan_start
    data_off = scan_start
    collected = bytearray()
    first: int | None = None
    data = b""

    def take(off: int, line: bytes) -> bool | None:
        """True to continue, False when the block is over."""
        nonlocal first
        row = _parse_row(off, line)
        if row is None:
            return True
        if _is_target(row, point):
            if first is None:
                first = off
            collected.extend(line + b"\n")
            return True
        return by_id and row.point_id == point.point_id

    while pos < size:
        chunk = await reader.read(pos, HOURLY_BLOCK_CHUNK_BYTES)
        if not chunk:
            break
        pos += len(chunk)
        data += chunk
        while (nl := data.find(b"\n")) != -1:
            line = data[:nl]
            off = data_off
            data = data[nl + 1 :]
            data_off += nl + 1
            if not take(off, line):
                return bytes(collected), first
    if data:
        take(data_off, data)
    return bytes(collected), first


async def _find_block(
    reader: RangeReader, layout: FileLayout, point: ForecastPoint, text: bool
) -> tuple[bytes, int | None]:
    """Bisect for the point's block under one id order; ``(b"", None)`` on a miss."""
    target = _target_key(layout, point, text)
    lo = await _lower_bound(reader, layout, target, text)
    first = await _read_row_after(reader, lo)
    if first is None or _row_key(layout, first, text) != target:
        return b"", None
    # Under the wrong order the bisection can land inside a block (or on a
    # lookalike): only a row whose predecessor is another point starts one.
    if lo > 0:
        before = await _read_row_before(reader, first.start)
        if before is None or _row_key(layout, before, text) == target:
            return b"", None
    return await _read_block_forward(reader, layout, point, first.start)


async def _fetch_point_major(
    reader: RangeReader,
    layout: FileLayout,
    point: ForecastPoint,
    cached_start: int | None,
    header: bytes | None = None,
) -> tuple[str, int | None]:
    """Fetch the point's contiguous block; returns ``(csv_text, block_start)``.

    ``csv_text`` carries the header so the shared parser reads it unchanged;
    ``block_start`` is the offset to cache for the next run. ``header`` is the
    already-known header line (from a same-day hint); ``None`` reads it.

    Upstream sorts the id as a number in some files and as text in others
    (docs/ogd.md §E4) and re-sorts without notice, so the search tries the
    numeric order and, on a miss, the text order. A found block is verified
    (its predecessor is another point), so a wrong order can only miss.
    """
    if header is None:
        header = await _read_header(reader)

    block = b""
    start: int | None = None
    if cached_start is not None and await _cached_start_valid(
        reader, point, cached_start
    ):
        block, start = await _read_block_forward(reader, layout, point, cached_start)
    if start is None:
        for text in (False, True):
            block, start = await _find_block(reader, layout, point, text)
            if start is not None:
                break
    if start is None:
        return header.decode(FORECAST_ENCODING), None  # point absent
    return (header + block).decode(FORECAST_ENCODING), start
