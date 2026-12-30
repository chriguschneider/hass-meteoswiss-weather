"""Point-major files sorted by the id as text or as a number (issue #316).

Measured 2026-12-30 (docs/ogd.md §E4): ``point_major_type`` files sort the id as
text within a type, ``point_major_id`` files sort by the id as a number and mix
the types, with ids shared between types. Pure, no network.
"""

from __future__ import annotations

from datetime import UTC, date, datetime, timedelta

import pytest

from custom_components.meteoswiss_weather.ogd import FileLayout, ForecastPoint
from custom_components.meteoswiss_weather.ogd import hourly as H

_HEADER = "point_id;point_type_id;Date;tre200h0"
_H0 = datetime(2026, 12, 30, 8, 0, tzinfo=UTC)
_HOURS = 30
_DAY = date(2026, 12, 30)

# type 1 and 3 ids of three to five digits (so text order differs from numeric
# order), type 2 postal codes; 464 exists as type 1 and as type 3.
_TYPE1 = [*range(100, 140), 435, 464, 1007, 1024, 10239, 10299, 213, 900]
_TYPE3 = [*range(1000, 1040), 464, 1159, 1169, 213, 900]
_TYPE2 = list(range(3000, 3040))
_POINTS = (
    [(i, 1) for i in sorted(set(_TYPE1))]
    + [(i, 2) for i in _TYPE2]
    + [(i, 3) for i in sorted(set(_TYPE3))]
)


def _render(rows: list[tuple[int, int, int]]) -> bytes:
    lines = [_HEADER]
    for pid, ptype, h in rows:
        stamp = (_H0 + timedelta(hours=h)).strftime("%Y%m%d%H%M")
        lines.append(f"{pid};{ptype};{stamp};{float(pid % 7)}")
    return ("\n".join(lines) + "\n").encode("iso-8859-1")


def _rows():
    return [(pid, ptype, h) for pid, ptype in _POINTS for h in range(_HOURS)]


def _type_text() -> bytes:
    return _render(sorted(_rows(), key=lambda r: (r[1], str(r[0]), r[2])))


def _type_numeric() -> bytes:
    return _render(sorted(_rows(), key=lambda r: (r[1], r[0], r[2])))


def _id_numeric() -> bytes:
    return _render(sorted(_rows(), key=lambda r: (r[0], r[1], r[2])))


def _id_text() -> bytes:
    return _render(sorted(_rows(), key=lambda r: (str(r[0]), r[1], r[2])))


class _Mem:
    def __init__(self, data: bytes) -> None:
        self._data = data

    async def size(self) -> int:
        return len(self._data)

    async def read(self, start: int, length: int) -> bytes:
        return self._data[start : start + length]

    async def read_all(self) -> bytes:
        return self._data


def _point(pid: int, ptype: int) -> ForecastPoint:
    return ForecastPoint(pid, ptype, "0000", "x", 46.9, 7.4, None)


async def _series(data: bytes, point: ForecastPoint, hint=None):
    return await H._fetch_series(
        H._CountingReader(_Mem(data), 96),
        point,
        window_start=None,
        window_end=None,
        hint=hint,
        utc_day=_DAY,
    )


def _own_rows(result, point: ForecastPoint) -> bool:
    lines = [ln for ln in result.text.split("\n")[1:] if ln]
    return len(lines) == _HOURS and all(
        ln.startswith(f"{point.point_id};{point.point_type_id};") for ln in lines
    )


_MAKERS = {
    "type_text": (_type_text, FileLayout.POINT_MAJOR_TYPE),
    "type_numeric": (_type_numeric, FileLayout.POINT_MAJOR_TYPE),
    "id_numeric": (_id_numeric, FileLayout.POINT_MAJOR_ID),
    "id_text": (_id_text, FileLayout.POINT_MAJOR_ID),
}


@pytest.mark.parametrize("name", list(_MAKERS))
async def test_every_point_found_at_level_1_then_0_with_hint(name: str) -> None:
    make, layout = _MAKERS[name]
    data = make()
    for pid, ptype in _POINTS:
        point = _point(pid, ptype)
        cold = await _series(data, point)
        assert cold.level == 1, (name, pid, ptype)
        assert cold.layout is layout
        assert _own_rows(cold, point), (name, pid, ptype)
        assert cold.requests <= 96
        warm = await _series(data, point, hint=cold.hint)
        assert warm.level == 0, (name, pid, ptype)
        assert _own_rows(warm, point)


@pytest.mark.parametrize("name", list(_MAKERS))
async def test_shared_id_464_returns_only_its_own_type(name: str) -> None:
    data = _MAKERS[name][0]()
    for ptype in (1, 3):
        point = _point(464, ptype)
        result = await _series(data, point)
        assert result.level == 1
        assert _own_rows(result, point)


@pytest.mark.parametrize("name", list(_MAKERS))
async def test_absent_point_ends_as_before(name: str) -> None:
    data = _MAKERS[name][0]()
    result = await _series(data, _point(777777, 2))
    assert not result.has_rows
