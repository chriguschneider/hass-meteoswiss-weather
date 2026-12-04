"""The run-scoped forecast store (ADR-0008).

One store per config entry holds, per upstream parameter, the configured
point's series ``{hour → value}`` together with where it came from. Every
writer — the daily refresh and the ``HourlyRefresher`` — puts what it
fetched here, and entities that show "the current hour" read it from here, so
no entity depends on *which* path happened to download a file.

Deliberately free of Home Assistant imports: it is plain bookkeeping and is
unit-tested as such.
"""

from __future__ import annotations

import logging
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

_LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class Provenance:
    """Where a stored series came from."""

    run: datetime
    fetched_at: datetime
    # Which path wrote it ("daily" / "hourly").
    source: str
    # True when this run's values were not fetched but a cheap canary read proved
    # them equal to the series already stored, so it was re-stamped to the run
    # rather than downloaded again (ADR-0008 section 3, issue #125). A confirmed
    # series is as current as a fetched one — it just cost a few KB, not a fetch.
    confirmed: bool = False
    # Escalation ladder level (0–4), HTTP requests and bytes of the fetch that
    # produced this series (ADR-0008 section 4/5). ``None`` when the series was
    # written by a path that did not pass metadata (e.g. a canary confirmation).
    level: int | None = None
    requests: int | None = None
    bytes_fetched: int | None = None
    # Layout of the upstream file as last classified (e.g. "date_major",
    # "point_major_type", "point_major_id", "fallback"). ``None`` when unknown.
    layout: str | None = None


@dataclass(frozen=True, slots=True)
class Series:
    """One parameter's values for the configured point, keyed by UTC hour."""

    values: Mapping[datetime, float | int]
    provenance: Provenance


def _parse_utc(raw: Any) -> datetime:
    """An ISO string as an aware UTC datetime (naive input is taken as UTC)."""
    if not isinstance(raw, str):
        raise TypeError(f"not a datetime string: {raw!r}")
    parsed = datetime.fromisoformat(raw)
    if parsed.tzinfo is None:
        return parsed.replace(tzinfo=UTC)
    return parsed.astimezone(UTC)


def _opt_int(raw: Any) -> int | None:
    if raw is None:
        return None
    if isinstance(raw, bool) or not isinstance(raw, int):
        raise TypeError(f"not an int: {raw!r}")
    return raw


def _series_from_dict(raw: Any) -> Series:
    """One series from its dict; raises on anything malformed in the provenance.

    Individual unparsable hours are dropped; a series with a bad provenance is
    rejected as a whole (the caller skips it).
    """
    prov_raw = raw["provenance"]
    layout = prov_raw.get("layout")
    if layout is not None and not isinstance(layout, str):
        raise TypeError("layout is not a string")
    source = prov_raw["source"]
    if not isinstance(source, str):
        raise TypeError("source is not a string")
    provenance = Provenance(
        run=_parse_utc(prov_raw["run"]),
        fetched_at=_parse_utc(prov_raw["fetched_at"]),
        source=source,
        confirmed=bool(prov_raw.get("confirmed", False)),
        level=_opt_int(prov_raw.get("level")),
        requests=_opt_int(prov_raw.get("requests")),
        bytes_fetched=_opt_int(prov_raw.get("bytes_fetched")),
        layout=layout,
    )
    values: dict[datetime, float | int] = {}
    for hour, value in raw["values"].items():
        try:
            if isinstance(value, bool) or not isinstance(value, int | float):
                raise TypeError(f"not a number: {value!r}")
            values[_parse_utc(hour)] = value
        except (TypeError, ValueError) as err:
            _LOGGER.debug("ignoring stored hour %r: %s", hour, err)
    return Series(values=values, provenance=provenance)


class ForecastStore:
    """Per-parameter series of the newest run, keeping the last good one."""

    def __init__(self) -> None:
        self._series: dict[str, Series] = {}
        # Consecutive escalated (level >= 3) fetch count per parameter (ADR-0008 §5).
        # Reset to 0 on a successful non-escalated fetch. Never decremented by
        # ``confirm()`` — a canary confirmation is not a new fetch.
        self._escalation_streaks: dict[str, int] = {}

    def put(
        self,
        param: str,
        values: Mapping[datetime, float | int],
        *,
        run: datetime,
        fetched_at: datetime,
        source: str,
        level: int | None = None,
        requests: int | None = None,
        bytes_fetched: int | None = None,
        layout: str | None = None,
    ) -> bool:
        """Store ``values`` for ``param``; return whether the store changed.

        Last-good retention (ADR-0008 section 1): an empty series never
        replaces a stored one — a refresh that could not deliver keeps the
        previous run, which still covers the coming hours. A series from an
        older run than the stored one is ignored.

        New values are always **merged over** the stored ones, not just within a
        run. Same-run merges cover the different windows one run's paths deliver
        (the daily block is the whole run, the hourly fetch is trimmed to the
        horizon). A *newer* run's partial window merges too: the eager hourly
        refresh fetches the near window on every changed run but the far
        remainder only at the far cadence (issue #143), so a near-only refresh
        of a new run must keep the previous run's far hours until the far refresh
        replaces them, rather than dropping them and shortening the horizon. The
        provenance always moves to the newest run so the whole series reads as
        current.

        When ``level`` is given it also updates the escalation streak for
        ``param`` (ADR-0008 section 5).
        """
        if not values:
            return False
        current = self._series.get(param)
        merged: Mapping[datetime, float | int] = values
        if current is not None:
            if run < current.provenance.run:
                return False
            merged = {**current.values, **values}
            if run == current.provenance.run and merged == current.values:
                return False
        self._series[param] = Series(
            values=dict(merged),
            provenance=Provenance(
                run=run,
                fetched_at=fetched_at,
                source=source,
                level=level,
                requests=requests,
                bytes_fetched=bytes_fetched,
                layout=layout,
            ),
        )
        if level is not None:
            if level >= 3:
                self._escalation_streaks[param] = (
                    self._escalation_streaks.get(param, 0) + 1
                )
            else:
                self._escalation_streaks[param] = 0
        return True

    def confirm(
        self, param: str, *, run: datetime, fetched_at: datetime
    ) -> bool:
        """Re-stamp ``param``'s series to ``run`` after a canary proved it unchanged.

        The escalating fetch is skipped when a cheap canary read shows the new
        run carries the same values as the one already stored (ADR-0008 section
        3, issue #125): the values are kept as-is but their provenance is moved
        forward to ``run`` and flagged ``confirmed``, so diagnostics show the
        parameter as current for the run rather than "stale, held over from an
        earlier one". The fetch metadata (level, requests, bytes, layout) is
        carried over from the previous provenance unchanged — a confirmation is
        not a new fetch. A no-op when nothing is stored or the stored series is
        not older than ``run`` (there is nothing to move forward).
        """
        current = self._series.get(param)
        if current is None or current.provenance.run >= run:
            return False
        prev = current.provenance
        self._series[param] = Series(
            values=current.values,
            provenance=Provenance(
                run=run,
                fetched_at=fetched_at,
                source=prev.source,
                confirmed=True,
                level=prev.level,
                requests=prev.requests,
                bytes_fetched=prev.bytes_fetched,
                layout=prev.layout,
            ),
        )
        return True

    def prune(self, before: datetime) -> int:
        """Drop every stored hour before ``before``; return how many were dropped.

        ``put`` merges each refresh over the stored series and never forgets an
        hour, so without pruning the store grows for as long as Home Assistant
        runs (issue #164). The owner calls this once per tick with the start of
        the running hour: no reader needs an earlier hour — the forecast starts
        at the running hour, "now" entities read it, and the canary compares
        from it on.

        Provenance and escalation streaks are kept as they are: pruning is
        bookkeeping, not a fetch, and it is not a change for ``put``'s callers.
        A series whose hours have all passed stays, empty, so its provenance
        still shows in diagnostics.
        """
        dropped = 0
        for param, series in self._series.items():
            kept = {
                when: value
                for when, value in series.values.items()
                if when >= before
            }
            if len(kept) == len(series.values):
                continue
            dropped += len(series.values) - len(kept)
            self._series[param] = Series(values=kept, provenance=series.provenance)
        return dropped

    def to_dict(self) -> dict[str, Any]:
        """The whole store as a JSON-serialisable dict (warm start, ADR-0008).

        Datetimes are ISO strings. ``int`` and ``float`` values are kept apart
        by their JSON form (``3`` vs ``3.0``), so symbol codes read back as
        ``int`` and measurements as ``float``.
        """
        series: dict[str, Any] = {}
        for param, entry in self._series.items():
            prov = entry.provenance
            series[param] = {
                "values": {
                    when.isoformat(): value for when, value in entry.values.items()
                },
                "provenance": {
                    "run": prov.run.isoformat(),
                    "fetched_at": prov.fetched_at.isoformat(),
                    "source": prov.source,
                    "confirmed": prov.confirmed,
                    "level": prov.level,
                    "requests": prov.requests,
                    "bytes_fetched": prov.bytes_fetched,
                    "layout": prov.layout,
                },
            }
        return {
            "series": series,
            "escalation_streaks": dict(self._escalation_streaks),
        }

    @classmethod
    def from_dict(cls, data: Any) -> ForecastStore:
        """Restore a store from :meth:`to_dict` output.

        Defensive: a malformed series or streak is skipped with a debug log,
        never raised, and a payload that is not a mapping restores nothing.
        """
        store = cls()
        if not isinstance(data, Mapping):
            return store
        raw_series = data.get("series")
        if isinstance(raw_series, Mapping):
            for param, raw in raw_series.items():
                try:
                    store._series[str(param)] = _series_from_dict(raw)
                except (AttributeError, KeyError, TypeError, ValueError) as err:
                    _LOGGER.debug("ignoring stored series %s: %s", param, err)
        raw_streaks = data.get("escalation_streaks")
        if isinstance(raw_streaks, Mapping):
            for param, streak in raw_streaks.items():
                if isinstance(streak, int) and not isinstance(streak, bool):
                    store._escalation_streaks[str(param)] = streak
                else:
                    _LOGGER.debug("ignoring stored streak for %s", param)
        return store

    def restore_from(self, other: ForecastStore) -> None:
        """Replace this store's content with ``other``'s, in place.

        The coordinator and its ``HourlyRefresher`` hold the same store object,
        so a warm start (issue #295) fills that object rather than swapping it.
        """
        self._series = dict(other._series)
        self._escalation_streaks = dict(other._escalation_streaks)

    def get(self, param: str) -> Series | None:
        """The stored series for ``param``, or ``None``."""
        return self._series.get(param)

    def value_at(self, param: str, when: datetime) -> float | int | None:
        """The value of ``param`` at the UTC hour ``when``, or ``None``."""
        series = self._series.get(param)
        if series is None:
            return None
        return series.values.get(when)

    def is_stale(self, param: str, run: datetime | None) -> bool:
        """Whether ``param`` is missing or held over from an earlier run."""
        series = self._series.get(param)
        if series is None or run is None:
            return True
        return series.provenance.run < run

    def escalation_streak(self, param: str) -> int:
        """Consecutive L3+ fetch count for ``param`` (0 when not tracked or reset)."""
        return self._escalation_streaks.get(param, 0)

    def measured_bytes(self) -> dict[str, int]:
        """Bytes of the last fetch per parameter that recorded them.

        The options-flow traffic estimate prefers these measured numbers over its
        table for any file already active, so an instance quotes its own cost as
        the store warms up. Parameters whose series was written without fetch
        metadata (e.g. a canary confirmation) are omitted.
        """
        return {
            param: series.provenance.bytes_fetched
            for param, series in self._series.items()
            if series.provenance.bytes_fetched is not None
        }

    def as_diagnostics(self, run: datetime | None) -> dict[str, Any]:
        """A JSON-friendly summary per parameter, for the diagnostics dump."""
        result: dict[str, Any] = {}
        for param, series in sorted(self._series.items()):
            prov = series.provenance
            entry: dict[str, Any] = {
                "run": prov.run.isoformat(),
                "fetched_at": prov.fetched_at.isoformat(),
                "source": prov.source,
                "confirmed": prov.confirmed,
                "hours": len(series.values),
                "stale": self.is_stale(param, run),
            }
            if prov.level is not None:
                entry["level"] = prov.level
            if prov.requests is not None:
                entry["requests"] = prov.requests
            if prov.bytes_fetched is not None:
                entry["bytes"] = prov.bytes_fetched
            if prov.layout is not None:
                entry["layout"] = prov.layout
            result[param] = entry
        return result
