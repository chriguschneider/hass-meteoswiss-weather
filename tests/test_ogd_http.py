"""A request timeout surfaces as OgdConnectionError / SlfConnectionError (#243).

aiohttp raises a bare ``TimeoutError`` (not an ``aiohttp.ClientError``) when
the request timeout fires; callers only catch the package's own errors.
"""

from __future__ import annotations

import pytest

from custom_components.meteoswiss_weather.ogd.http import get_bytes, get_text
from custom_components.meteoswiss_weather.ogd.models import OgdConnectionError
from custom_components.meteoswiss_weather.slf.client import _fetch_imis_text
from custom_components.meteoswiss_weather.slf.models import SlfConnectionError


class _TimeoutSession:
    """A session whose ``get`` raises ``TimeoutError`` like a fired timeout."""

    def get(self, *args, **kwargs):
        raise TimeoutError


async def test_get_text_timeout_is_connection_error() -> None:
    with pytest.raises(OgdConnectionError, match="timed out"):
        await get_text(_TimeoutSession(), "https://example.invalid/a.csv")


async def test_get_bytes_timeout_is_connection_error() -> None:
    with pytest.raises(OgdConnectionError, match="timed out"):
        await get_bytes(_TimeoutSession(), "https://example.invalid/a.csv")


async def test_fetch_imis_text_timeout_is_connection_error() -> None:
    with pytest.raises(SlfConnectionError, match="timed out"):
        await _fetch_imis_text(_TimeoutSession(), "https://example.invalid/x")


class _RecordingResponse:
    """An async context manager standing in for an aiohttp response."""

    def __init__(self, status: int, body: bytes) -> None:
        self.status = status
        self.headers: dict[str, str] = {}
        self._body = body

    async def __aenter__(self) -> _RecordingResponse:
        return self

    async def __aexit__(self, *exc: object) -> None:
        return None

    async def read(self) -> bytes:
        return self._body


class _RecordingSession:
    """Records the request headers of each ``get`` and answers 200."""

    def __init__(self) -> None:
        self.calls: list[dict[str, str]] = []

    def get(self, url, headers=None, timeout=None, **kwargs):
        self.calls.append(dict(headers or {}))
        return _RecordingResponse(200, b"data")


async def test_get_bytes_range_requests_identity_encoding() -> None:
    session = _RecordingSession()
    await get_bytes(session, "https://example.invalid/a.csv", start=0, end=99)
    (headers,) = session.calls
    assert headers["Range"] == "bytes=0-99"
    assert headers["Accept-Encoding"] == "identity"


async def test_get_bytes_without_range_keeps_default_encoding() -> None:
    session = _RecordingSession()
    await get_bytes(session, "https://example.invalid/a.csv")
    (headers,) = session.calls
    assert "Range" not in headers
    assert "Accept-Encoding" not in headers
