# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/).
Release tags carry a `v` prefix (e.g. `v0.1.0`); the release workflow
(`.github/workflows/release.yml`) turns an annotated tag into a GitHub release
using the matching section below as release notes.

## [Unreleased]

## [v1.2.1-beta.1] — 2027-01-02

![Entity list after moving a test entry from Bern to Zürich. Before: every sensor twice, the old ones unavailable. After: each sensor once, with the same entity IDs as before the move.](https://raw.githubusercontent.com/chriguschneider/hass-meteoswiss-weather/master/docs/images/keep-entities.png)

**Moving to another place keeps your sensors.** Until now, a new forecast point under *Reconfigure* created a second set of sensors and left the old ones dead, so dashboards and automations broke. And when MeteoSwiss does not answer once, the forecast sensors keep their values.

**What you need to do:** nothing. This is a beta for anyone who wants to change their place or uses a separate precipitation station. In HACS, open the integration, choose *Redownload* and pick this version.

### Details

#### Fixed

- Changing the forecast point under *Reconfigure* keeps the entities, their names and their history, as the documentation promised. As before, sensors that a newly chosen weather station does not measure are removed.
- If you changed the point with an older version, the dead sensors from back then are still there. Delete them before you move back to that earlier point, otherwise they come back to life and the ones you use now go dead.
- With a separate precipitation station, *Backfill* and the action *Import history* no longer overwrite the precipitation statistics with values of the main weather station. Statistics that were already overwritten cannot be restored.
- With a separate precipitation station that stays the same, *Discard* keeps its history.
- The forecast, zero-degree and traffic sensors no longer become unavailable when a single refresh fails.

#### Under the hood

- Beta versions are published as pre-releases, so HACS offers them only to people who asked for betas.
- CI uses newer versions of its GitHub Actions.

## [v1.2.0] — 2026-12-30

![Three days of hourly solar radiation forecast for Mürren: the new diffuse part in blue under the total in yellow; on the partly sunny first day the total rises far above it, on the cloudy third day almost everything is diffuse.](https://raw.githubusercontent.com/chriguschneider/hass-meteoswiss-weather/master/docs/images/diffuse-radiation.png)

**The hourly forecast now tells diffuse light from direct sun.** A roof facing the sun lives off direct sun, a north roof or a facade mostly off diffuse light. With both values, a solar automation can estimate each surface on its own. And some mountain points no longer download hundreds of megabytes.

**What you need to do:** nothing if the hourly forecast is on; the new value appears within about 3 hours after the restart. If it is off, switch on *Hourly forecast* under *Configure*.

### Details

#### Added

- The hourly forecast carries `diffuse_radiation` (W/m²) next to `radiation`. Both are means of the hour before `datetime`. It comes with the hourly option, costs about 5 KB per refresh, and is left out for a point where MeteoSwiss has no value.

#### Changed

- **New icon.** The integration has its own icon, a rain cloud in front of the sun, instead of the MeteoSwiss app icon. With Home Assistant 2026.3 or newer it shows under *Settings → Devices & services* after the restart; if the old icon stays, clear the browser cache.

#### Fixed

- Some mountain points (for example Schilthorn, Wistätthore, Lohnerhütte SAC) downloaded whole forecast files, about 400 MB per place, instead of only their own rows. The values were right, only the traffic was wrong. A first full fetch now takes about 1.6 MB, as for any other place.

#### Under the hood

- The automated review of code changes got stricter, and CI uses newer versions of its GitHub Actions.

## [v1.1.1] — 2026-12-20

![The history of the sensor "High temperature today" with version 1.1.0: three one-hour gaps in 31 hours, each time the forecast could not be read.](https://raw.githubusercontent.com/chriguschneider/hass-meteoswiss-weather/master/docs/images/forecast-gaps.png)

**The forecast no longer drops out for an hour now and then.** Sometimes the MeteoSwiss server sent part of a forecast file in a compressed form that the integration could not read. The forecast sensors were then unavailable until the next hourly update. The integration now asks for the file uncompressed, so the forecast stays available.

**What you need to do:** nothing.

### Details

#### Fixed

- The forecast no longer fails about once a day with "Can not decode content-encoding: gzip"; the forecast sensors stay available. Thanks to @toutcas for the report and the analysis.

#### Under the hood

- CI uses newer versions of its GitHub Actions.

## [v1.1.0] — 2026-12-05

![Home Assistant's integration startup times after a restart: MeteoSwiss Weather takes 1.38 seconds, where version 1.0.0 was the slowest integration at 68.6 seconds.](https://raw.githubusercontent.com/chriguschneider/hass-meteoswiss-weather/master/docs/images/startup-time.png)

**Home Assistant restarts faster.** After a restart the integration shows the last forecast right away and checks MeteoSwiss in the background, instead of downloading the whole forecast again first. On a Raspberry Pi 5 with sixteen locations its startup time dropped from 68.6 seconds to about 1.4 seconds.

**What you need to do:** nothing. The first restart after updating is still slow, because no forecast has been saved yet; from the second restart on it is fast.

### Details

#### Changed

- Faster restart: the forecast of each location is saved and shown again at startup, then refreshed in the background. When MeteoSwiss has published nothing new since, the restart downloads almost nothing. A saved forecast older than 24 hours is not used; then startup waits for the download as before. Station measurements are always fetched before the location finishes loading, so an old measurement is never shown as current.
- With several locations, the integration no longer sends more requests at once to MeteoSwiss than with one location (at most six).
- With several locations, the station list is downloaded once instead of once per location, and reading it no longer slows Home Assistant down while it starts.

#### Added

- Diagnostics show `forecast_restored`: whether the last start used the saved forecast.
- Each location keeps its saved forecast in `.storage/meteoswiss_weather.forecast.<entry id>` (30 to 90 KB). The file is removed together with the location.

#### Under the hood

- ADR-0008 has an amendment for the saved forecast and the shared request limit; `docs/ogd.md` describes both.

## [v1.0.0] — 2026-11-26

![The Home Assistant weather card showing the current MeteoSwiss conditions and the next five days for Köniz.](https://raw.githubusercontent.com/chriguschneider/hass-meteoswiss-weather/master/docs/images/weather-card.png)

**Version 1.0: a cleanup release for everyone who installs from the HACS default store.** Your forecast and station sensors keep working as before. In winter the zero-degree forecast now downloads far less, a slow MeteoSwiss server no longer stops the integration from loading, and changing the station can now rewrite your statistics from the new station's history.

**What you need to do:** nothing. If you used the Import history service before, run it again for the same period so precipitation is stored like the live sensor.

### Details

#### Added

- Changing the station can now rewrite the long-term statistics from the new
  station's official history (Backfill), next to Keep and Discard.

#### Fixed

- The options summary no longer warns that long hourly horizons download large
  parts of 30 MB files; it now shows the real, much smaller cost.
- Importing station history (service `import_history`) now puts each hourly
  value at the right hour (it landed one hour late), keeps precipitation in the
  same form as the live sensor so its graph stays readable, and no longer
  creates statistics for disabled sensors. When it cannot run (entry not
  loaded, or a snow station without a MeteoSwiss station) it says why in your
  language, and it stays available while entries reload.
- A slow MeteoSwiss or SLF server (request timeout) is now handled like any
  other connection problem: the entry retries instead of failing to load, and
  the setup dialog says it cannot connect.
- With several locations set up, a repair notice about one location is no
  longer cleared by another location's successful update; the notice now names
  the location.
- The zero-degree forecast no longer downloads about 30 MB on every refresh in
  winter, when the freezing level drops below 1000 m; the repair issue
  'forecast file needed a full download' no longer appears for it.

#### Under the hood

- The code that reads the MeteoSwiss files is reorganised: one place for CSV
  cells and timestamps, one base class for the entities, and the hourly reader
  split into small modules. Same requests, same results.
- Comments and documentation brought in line with 1.0; the smoke test now
  watches MeteoSwiss's announcements for the coming OGC Features API.

## [v0.10.1] — 2026-10-26

### Documentation

- README and configuration guide brought up to v0.10.0: zero-degree sensor
  attributes including `elevation`, the forecast horizon and Reconfigure,
  missing forecast fields and the snow-station `elevation` sensor, a new
  "Works together" section for the Weather Station Card and MeteoSwiss Radar,
  and dashboard examples that use `weather.get_forecasts` instead of the
  removed `forecast` attribute (#230).

### Fixed

- The hourly forecast no longer reads the time zone file from disk inside
  Home Assistant's event loop (reported in the HACS review).

## [v0.10.0] — 2026-10-21

### Changed

- The "Zero-degree level in 48 h" sensor now shows the **lowest** zero-degree
  level within the next 48 hours instead of the level at exactly now + 48 h,
  so a dip of the snow line is no longer hidden. If you relied on the point
  value at now + 48 h, read it from the `forecast` attribute (#225).

### Added

- Both zero-degree sensors expose the attribute `elevation` (m), the height
  of the forecast point, so a dashboard can tell whether the snow line
  reaches your location. Existing entries look the height up once after the
  update (#227).
- The zero-degree 48 h sensor gains the attributes `at`, `change`, `max`,
  `max_at`, `covered_hours` and `forecast` (the hourly curve, not recorded),
  so a dashboard can draw where the snow line goes. Without the hourly
  option the window is only partly covered for most of the day;
  `covered_hours` says how much (#225).

## [v0.9.0] — 2026-10-20

### Added

- New sensor "Sunshine duration today" (hours, enabled by default): today's
  sunshine total from the MeteoSwiss daily forecast. Its recorded history
  gives past days a MeteoSwiss value, which weather-station-card reads as
  `sensors.sunshine_duration` (#222).

## [v0.8.0] — 2026-10-20

### Added

- New sensor "Zero-degree level in 48 h" (disabled by default) with a
  `change` attribute against the current hour, to see whether the snow line
  will rise or fall. It needs the hourly forecast option with a horizon of
  3 days or more; without it the sensor reads unknown for most of the day
  (#214).

## [v0.7.1] — 2026-10-19

### Fixed

- Reconfiguring a location entry no longer reloads the entry twice and no
  longer triggers Home Assistant's "update listener" deprecation warning
  (would break in HA 2026.12, #210).

## [v0.7.0] — 2026-10-19

### Changed

- **A snow station is now its own entry** (ADR-0011, #199, #200, #196, #206).
  An SLF IMIS snow station is the third choice in the setup, next to postal code
  and mountain point, configured as a separate entry with its own device (name =
  the station label, model = `"IMIS snow station, <elevation> m"`, manufacturer
  SLF) instead of being an option on a postal-code or mountain entry — the
  optional snow pick in the station step is gone. A snow-station entry polls only
  the SLF data service and makes **no MeteoSwiss request at all**, and it carries
  **all** its values as sensors (all enabled by default): a static `elevation`
  sensor (always available even when the station is silent), measured and
  modelled snow height, new snow 24 h, air temperature, humidity, wind speed and
  gust (native m/s), wind bearing and its standard deviation, snow surface and
  snow-pack temperatures (0/25/50/100 cm), and reflected radiation. Point entries
  no longer offer or read an IMIS station, and any snow sensors previously
  attached to a point entry are removed on the next restart. There is no
  automatic migration — snow picks existed only briefly in v0.5.0–v0.6.2;
  re-add the station as its own entry by hand.

## [v0.6.2] — 2026-10-19

### Fixed

- **Station step could not be submitted with 'None' selected** (#192). The
  precipitation-station and snow-station pickers used an empty-string option
  value for "None (use the main station)" / "None (no snow station)". The Home
  Assistant frontend treats a required field whose value is `""` as unfilled
  and shows "Not all required fields are filled in." The sentinel is now
  `"none"` (never a valid station code), and existing entries are unchanged —
  the stored value remains `""` when no station is configured.

## [v0.6.1] — 2026-10-19

### Fixed

- **IMIS silent snow stations** (#186, #187). Temporarily silent SNOW_FLAT
  stations stay selectable and are marked "currently no data" in the
  setup/reconfigure picker. The two snow sensors now hold their last real
  value during an outage or any SLF fetch failure — kept across restarts and
  marked with a `measured_at` time and `placeholder: false` — and show a
  marked `0` (`measured_at: null`, `placeholder: true`) before the first real
  value instead of going unavailable. A silent station is reported once a day
  in the log and as a repair issue (Settings → Repairs) that clears itself
  when data returns, instead of logging an error every 30 minutes.

## [v0.6.0] — 2026-10-19

### Added

- **Sunshine duration in the forecast** (ADR-0010, #178/#181). Daily forecast
  entries carry `sunshine_duration` (total minutes for the day, local calendar
  day, absent for incomplete days at the tail of the run). Hourly forecast
  entries carry `sunshine_duration` (minutes in that hour, 0–60) when the
  hourly option is on. Both are fetched without the hourly option via the
  existing daily point-block mechanism — one extra ~5 KB block per changed run.

## [v0.5.0] — 2026-10-19

### Added

- **Optional snow station (SLF IMIS)** (ADR-0009, #171). The setup and
  reconfigure station step offers an optional snow station: the three nearest
  automatic IMIS stations of the WSL Institute for Snow and Avalanche Research
  SLF that measure on a flat study plot, labelled with elevation and distance,
  **none selected by default**. When picked, two sensors appear on the entry's
  device: **Snow height** (measured, every 30 minutes) and **New snow 24 h
  (modelled)** (SNOWPACK model, daily), both attributed to the SLF with a
  `station` and `elevation` attribute. The station stands off-piste, so the
  value is not the lifts' piste snow depth, but it is measured at ski altitude.
  **No SLF request is made when no snow station is configured**; a failing SLF
  fetch leaves the snow sensors unavailable and never affects the MeteoSwiss
  entities.

## [v0.4.2] — 2026-10-14

### Fixed

- **Daily low temperature missing on most forecast days** (#168). The daily
  minimum file's nine day blocks could line up with the layout probes so that
  the date-sorted file looked sorted by point; the integration then read a
  single row and showed a `templow` for one day only. The probes now check a
  row's neighbour when both orders look plausible, and a whole-run read that
  yields just one row is no longer accepted, so the ladder falls back to the
  full file instead of a truncated forecast.

## [v0.4.1] — 2026-10-09

### Changed

- **README rewritten for a wider audience.** Plain-language introduction, install
  and first dashboard card up front, an options table with the measured cost of
  each choice, mountain points mentioned, the reference tables of entities and
  forecast fields folded into collapsible sections, plus release, download and
  star badges and quick links in the style of the sibling repositories. The
  weather-card example in `docs/CONFIGURATION.md` now uses the valid
  `forecast_type` key.
- **README leads with what the integration covers.** A table of everything it
  brings into Home Assistant at the top, and a section on why the bulk open-data
  files make it the best that can be built until MeteoSwiss's announced
  single-place service arrives. `docs/comparison.md` is brought up to date
  (pollen, up to 21 station sensors, changeable station, measured traffic).

### Fixed

- **The hourly forecast no longer begins in the past** (#160 by @jcavat, regression of #92,
  [ADR-0008](docs/adr/0008-run-scoped-forecast-store.md)). The forecast store
  merges every refresh over the last and never drops an hour, so the hourly
  forecast kept starting at the hour of the first fetch after a restart — two
  days later a weather card still opened on that afternoon. The forecast is now
  cut at the running hour when it is read from the store.
- **Open weather cards now follow forecast updates** (#162). The weather entity
  never pushed a refreshed forecast to subscribed cards, so an open dashboard
  kept the forecast it loaded with until the page was reloaded. Every forecast
  refresh is now pushed, and with the hourly option on the hourly forecast is
  also pushed at the top of every hour so the hour that just ended drops out.
- **The forecast store no longer grows without bound** (#164,
  [ADR-0008](docs/adr/0008-run-scoped-forecast-store.md)). It kept every hour
  every refresh had delivered for as long as Home Assistant ran; the hours
  before the running hour are now dropped on every forecast check. The
  diagnostics' `hours` count per parameter now covers the coming hours only.

## [v0.4.0] — 2026-09-20

### Added

- **Settings map in CONFIGURATION.md** (#147). A new
  [What each setting controls](docs/CONFIGURATION.md#what-each-setting-controls)
  section lists every setting (setup, reconfigure, options, entity registry)
  alongside what it produces (entity and forecast field keys), its extra
  traffic cost, and what works without it. The disabled-entities section is
  expanded into a full grouped list (station / forecast / pollen / diagnostic).
  A new test guards the table and fails when a sensor key or extra hourly
  forecast field is added to the code without a matching entry.

- **Two diagnostic sensors show daily traffic to the MeteoSwiss backend** (#146).
  `sensor.<name>_data_fetched_today` (enabled by default, MB, `DATA_SIZE` device
  class, `total_increasing`) counts bytes transferred by the forecast coordinator
  since local midnight.  `sensor.<name>_requests_today` (disabled by default,
  plain count) tracks the number of HTTP requests.  Both reset at midnight,
  survive a restart within the day, and feed from the bytes/requests the existing
  fetch ladder already records — no extra traffic.

- **The hourly options page now ends with a summary of the consequences** (#145).
  After choosing the hourly forecast, horizon and the cloud/percentile extras, a
  confirmation step spells out — before anything is saved — which forecast fields
  the choice **adds or removes** compared with the current options, and an
  **estimated traffic per refresh and per day** for the combination. The estimate
  is derived from the demand registry (options → the demanded files → bytes) and a
  small table of typical bytes per file kind; where a file is already active, its
  last **measured** fetch from the run-scoped store is used instead of the table
  and the summary says "measured" rather than "estimated". For horizons that no
  longer fit row addressing it states the honest consequence (a large prefix of
  the ~30 MB source files) rather than a fixed number.

- **Persisted fetch-ladder hints across restarts** (#133,
  [ADR-0008](docs/adr/0008-run-scoped-forecast-store.md)). The fetch ladder's
  per-file hints (the row-order layout and the point's learned byte positions,
  remembered per UTC day) are now saved per config entry with Home Assistant's
  storage and restored at setup, so the first refresh after a restart or reload
  is warm instead of re-discovering positions known a minute earlier (a cold
  refresh measured ~800 requests / ~2.7 MB). The hints are only ever hints: a
  stale, corrupt or foreign store is ignored — the ladder re-verifies every
  position and falls back to a fresh look, never a wrong row. Diagnostics report
  whether hints were restored; the store is removed with the config entry.

- **Fetch provenance in diagnostics** (#126,
  [ADR-0008](docs/adr/0008-run-scoped-forecast-store.md)). The integration's
  diagnostics dump now reports, per stored forecast parameter, the escalation
  ladder level (0–4), the number of HTTP requests, bytes fetched, and the last
  observed row-order layout of the upstream file. A short "How to read the
  fetch diagnostics" section in `docs/ogd.md` explains each field.

- **Escalated-fetch repair issue** (`forecast_fetch_escalated`, #126). When
  the same parameter needs a full or large-prefix download (fetch ladder level
  3 or 4) on three consecutive refreshes — usually because MeteoSwiss
  re-sorted the file's rows — the integration raises a Home Assistant repair
  issue naming the file and the bytes spent. The issue clears automatically
  once the fetch ladder finds a cheap strategy again.

- **Smoke-test layout report** (#126). The weekly smoke test now prints the
  observed row-order layout for every hourly file so a layout drift is visible
  in the CI log without waiting for three escalated fetches.

### Changed

- **The options dialog is now a menu with an overview page** (#144). Instead of a
  hidden wizard whose second page only appeared after ticking "hourly" and
  pressing submit, the options flow opens a menu with three entries: **Hourly
  forecast** (toggle, horizon, cloud layers and percentiles on one page),
  **Pollen monitoring** (toggle and station on one page) and **Overview**. The
  overview is read-only: it shows what is on now, which forecast fields that
  produces, and how many of the entry's entities are currently created disabled
  (with where to enable them), plus a pointer to `docs/CONFIGURATION.md`. Each
  page saves only its own options, so changing the hourly settings no longer
  resets the pollen settings or vice versa. The stored option keys are unchanged,
  so existing entries keep their settings without a migration.

- **A refresh is a steady trickle, not an ~800-request burst** (#132,
  [ADR-0008](docs/adr/0008-run-scoped-forecast-store.md)). A cold forecast
  refresh fans out every demanded file at once, each row-addressed with several
  small byte-range reads; with the hourly option and the cloud/percentile layers
  on this was ~800 requests in ~2 s against `data.geo.admin.ch`. The volume was
  always inside the budget, but the burst was not (the MeteoSwiss terms of use
  name access frequency as well as volume). All requests of a refresh now share
  one concurrency limiter (`OGD_MAX_CONCURRENT_REQUESTS` = 6), so at most six are
  in flight at once. User-visible effect: a cold refresh takes ~10–20 s instead
  of ~2 s; the first refresh still blocks setup and setup does not time out. The
  per-file request cap is unchanged.

- **A canary read decides whether a new run is refreshed** (#125,
  [ADR-0008](docs/adr/0008-run-scoped-forecast-store.md)). Whether a new forecast
  run is worth downloading is no longer decided by a timetable measured once
  (the near/far "landing hours"). On every new run the integration now reads a
  cheap canary — the point's next few hours of one representative file per group
  (the temperature file for the date-major group, the wind file for the
  point-major group), a few KB using the remembered byte positions — and compares
  it with what it already holds: unchanged values keep the stored series and
  re-stamp it to the run (so diagnostics show it current, not stale), while
  changed values, or a canary that cannot be read, refresh the group. The same
  idea gates the daily files, so an unchanged run no longer re-downloads them.
  The near/far/point-major max-age fallbacks stay as a backstop that still forces
  a refresh, so a canary blind spot can never let a series go stale unbounded.
  User-visible effect: quiet runs (a new run whose content did not move) cost a
  few KB instead of a full group refresh, and the forecast reads as current for
  the run rather than stale.

- **Hourly forecast fetched eagerly; the lazy provider is removed** (#124,
  [ADR-0008](docs/adr/0008-run-scoped-forecast-store.md)). With the hourly
  option on, the demanded files are now fetched by the forecast coordinator's
  own refresh — whether or not a card or automation subscribes — and filed in a
  per-parameter forecast store that every consumer reads. The hourly forecast,
  the current-hour condition and the zero-degree sensor no longer depend on
  another consumer's fetch: the data is there after the first refresh. Which
  files a run fetches comes from a demand registry keyed on the enabled features
  (hourly, cloud layers, temperature percentiles), so a feature that is off
  still fetches nothing; the near/far/point-major refresh cadence is unchanged.
  User-visible effect: an instance with the hourly option on now pays for it
  even when nobody is looking (the traffic cost gates on the option, not on an
  open card).

- **Hourly forecast fetched through the ladder, with a two-way shared cache**
  (#123, [ADR-0008](docs/adr/0008-run-scoped-forecast-store.md)). The hourly
  forecast no longer downloads a date-major file (`tre200h0`) as a multi-MB
  horizon prefix: every parameter is fetched through the escalation ladder for
  the window `[start of the current hour, horizon)`, so a date-major file is
  row-addressed for the horizon (~100–300 KB) and a point-major file returns its
  ~5 KB block. Since MeteoSwiss re-sorted `zprfr0hs` to date-major, this removes
  a hidden ~10 MB per run whenever the hourly option was on. The daily and hourly
  paths now share **one per-run cache keyed by parameter** that records the window
  each text covers: a file either path fetched for the current run is reused by
  the other without a second download, in either order, and a windowed cache
  entry (the daily 48 h zero-degree window) never silently shortens a longer
  hourly horizon.

- **Daily forecast files fetched by row addressing** (#122,
  [ADR-0008](docs/adr/0008-run-scoped-forecast-store.md)). The four daily files
  (`tre200px`, `tre200pn`, `rka150p0`, `jp2000d0`, ~1.3 MB each) are now routed
  through the fetch ladder instead of downloaded whole. Each is date-major with
  nine day blocks (`Date` stamped `YYYYMMDD0000`), so the ladder addresses the
  blocks at a one-day step and reads a few KB per file, climbing to the full
  file only when it cannot prove all nine days. A changed daily refresh drops
  from ~5.3 MB — the largest regular cost of a default installation — to under
  ~100 KB of row reads. The layout classifier now also recognises a
  few-block date-major file (its probes see repeated, not strictly increasing,
  dates), after ruling out the point-major orders so no point-major file is
  ever misread.
- **One hint object per forecast file, remembered per UTC day** (#121,
  [ADR-0008](docs/adr/0008-run-scoped-forecast-store.md)). The fetch ladder no
  longer re-classifies a file's layout and re-reads its header, first and last
  row on every refresh. It carries a single hint per file (layout, the UTC day
  it was learned on, the point-major block offset or the date-major row
  geometry, and the header/first/last stamps) that a later run of the same UTC
  day reuses, verifying it through the rows it finds. A hint from another day or
  for another layout is detected and costs a fresh look, never a prefix or the
  whole file. A warm zero-degree window now needs about one request per hour
  (previously ~90+ for a 72 h window) and a warm point block at most three, so a
  request cap miss no longer throws the whole cheap fetch away.
- **Day-item run discovery** (#120, [ADR-0008](docs/adr/0008-run-scoped-forecast-store.md)).
  Run discovery now fetches today's UTC day item (~80 KB, ETag-capable) instead
  of the full collection listing (~620 KB, no ETag). An unchanged item costs a
  single conditional 304 with 0 bytes. Falls back to yesterday's day item (for
  the brief window after 00:00 UTC when the new day's item is not yet published)
  and then to the full listing as a last resort. Traffic for discovery drops from
  ~15 MB/day to a few KB/day per instance.

### Fixed

- **A point-major-group file re-sorted to date-major upstream no longer falls to
  the whole ~30 MB file** (#153,
  [ADR-0008](docs/adr/0008-run-scoped-forecast-store.md)). `zprfr0hs` (zero-degree
  level) is date-major upstream since 2026-09-16 but still lives in the static
  point-major group; at "Full run" a changed canary (about every hour) dragged it
  to the whole ~32 MB file, and at a 3–8 day horizon to a 16–30 MB prefix — up to
  ~780 MB a day for one sensor value. Two changes fix this by construction: the
  **fetch ladder** now decides about chunking from a file's *detected* layout, not
  the group it was listed in — a date-major demand that overruns the request cap
  (a long window, or a whole run with too many blocks) is row-addressed in
  consecutive cap-sized windows (the #143 far-tail mechanism), with the prefix and
  whole file kept only as the per-window fallback; and the coordinator **schedules
  each demanded file by its last detected layout**, so a file that turned
  date-major follows the date-major near/far cadence (near window on a changed
  canary, far remainder at most every 6 h) instead of being re-fetched whole on
  every changed run. A genuinely point-major file is still one ~5 KB block per run;
  the hourly forecast still carries `zero_degree_level` for every hour to the
  horizon; default-horizon behaviour and cost are unchanged.

- **Long hourly horizons no longer read a multi-MB prefix on every run** (#143,
  [ADR-0008](docs/adr/0008-run-scoped-forecast-store.md)). With the hourly option
  on and a horizon of 3+ days or "Full run", a changed forecast (which MeteoSwiss
  publishes almost every hour) made the date-major group fall back to a prefix of
  the ~30 MB files — up to ~16–30 MB per file per hour, a regression against
  v0.3.1's 6-hourly far range. The date-major refresh is now split by distance:
  a changed run refreshes only the **near window** (what fits row addressing under
  the request cap, ~100–150 KB), while the **far remainder** rides the 6-hourly
  far cadence and is fetched by row addressing in consecutive cap-sized windows —
  never the prefix. The forecast still reaches the configured horizon at all
  times, because a near-only refresh keeps the previous run's far hours until the
  far refresh replaces them. Default-horizon behaviour and cost are unchanged. The
  horizon option text no longer warns that longer horizons read "a much larger
  part of the ~30 MB files on every refresh".

- **The option dialog and the docs describe what each setting really does and
  costs.** The texts still promised a refresh "at most every 3 hours", "7–11 MB
  per refresh" and cloud layers that "quadruple the traffic". Measured on a
  live instance, everything switched on costs about 1.2 MB per refresh, about
  hourly; the cloud layers are the cheapest extra (~0.05 MB) and the
  temperature percentiles the most expensive (~0.5 MB). Every option now says
  what it gives you, what it costs and what works without it, in all four
  languages, and `docs/CONFIGURATION.md` lists the entities that are created
  disabled. `docs/ogd.md` records that MeteoSwiss adjusts the near term about
  every hour, not on the 3-hourly rhythm measured in August.

- **`radiation` and `zero_degree_level` now appear in the hourly forecast** (#135).
  Both fields were already fetched and parsed (`gre000h0` / `zprfr0hs`, part of
  `HOURLY_REQUIRED_PARAMS`) but were silently dropped by `_as_hourly_forecast`.
  `weather.get_forecasts(type: hourly)` now carries `radiation` (W/m²) and
  `zero_degree_level` (m) for every hour that has a value; hours without a value
  omit the key rather than sending `null`.

- **`zprfr0hs` fetched once per run with the hourly option on** (#134). With
  the hourly option on, the zero-degree level file (`zprfr0hs`) was fetched
  twice per run: once by the daily path (fixed 48 h window) and again by the
  hourly refresh (configured horizon, typically 49–72 h). The shared series
  cache from #123 could not serve the second request because 48 h < the hourly
  horizon. The daily path now uses `max(48 h, hourly horizon)` as the
  zero-degree window so one fetch serves both consumers; with the hourly option
  off the 48 h window is unchanged.

## [v0.3.1] — 2026-09-19

### Changed

- **One forecast store per entry** (#116, [ADR-0008](docs/adr/0008-run-scoped-forecast-store.md)).
  Per-hour values such as the zero-degree level now live in one place that
  every fetch path fills and every entity reads. The run is discovered once
  per refresh and handed down, so a refresh costs one ~600 KB STAC listing
  instead of two to four. The diagnostics dump lists, per parameter, which
  run is stored, which path delivered it and whether it is held over.

### Fixed

- **The zero-degree level sensor no longer depends on which path fetched the
  file, or how MeteoSwiss sorts it** (#116). MeteoSwiss re-sorted `zprfr0hs`,
  so the small block fetch of v0.3.0 stopped applying and the sensor read
  `unknown`. Files are now fetched through an escalation ladder: the cheapest
  read the file's layout admits (a point block, or the point's row addressed
  directly inside each hour block), then wider reads, a prefix and finally the
  whole file, until every demanded hour is proven present. The integration
  never again answers `unknown` to save traffic; it does so only when
  MeteoSwiss has no data, and even then the previous run's series stays in
  place. For the re-sorted file this costs about 100–300 KB per refresh
  instead of the 33 MB file. The same applies to the daily wind and
  precipitation-probability blocks should their files ever be re-sorted.

## [v0.3.0] — 2026-09-17

### Added

- **Daily precipitation probability** (#112). Each day of the daily forecast now
  carries a `precipitation_probability`, shown by the weather card. MeteoSwiss
  publishes no daily probability parameter, so it is derived from the hourly
  3-hour probability (`rp0003i0`): the maximum over the local calendar day — the
  conservative "chance of rain today" figure. The value is folded into the
  default daily refresh via one ~5 KB point-major block fetch, next to the wind
  blocks (no measurable traffic cost, [ADR-0002](docs/adr/0002-traffic-budget-bulk-local-forecast.md)
  revision 5); with the hourly option on, the block is fetched once per run and
  reused.

- **Measurement time sensor** (#105). A new `sensor.<name>_measurement_time`
  entity (`device_class: timestamp`, `entity_category: diagnostic`) exposes the
  `reference_timestamp` of the latest station observation. Disabled by default;
  enable it to build automations that detect a stale or dead station (e.g. raise
  an alert when the measurement time has not advanced for more than an hour).

### Fixed

- **The zero-degree level sensor no longer needs the hourly forecast option**
  (#107). `sensor.<name>_zero_degree_level` used to read the lazy hourly
  cache, so it showed a value only when the hourly option was on, something
  had already subscribed to the hourly forecast, and that had happened before
  the coordinator's hourly tick — for most users it was permanently
  `unknown`. The zero-degree file is point-major, so its ~5 KB point block now
  rides along with every daily refresh next to the wind blocks (ADR-0002
  revision 6): the sensor has a value after the first refresh with the option
  off, no card open and no `get_forecasts` call, and it advances at the top
  of every hour. With the option on, the hourly fetch reuses the block, so
  nothing is downloaded twice. Each block file now degrades on its own: a
  wind file that is not point-major no longer blanks the zero-degree level,
  and vice versa.

- **A transient forecast failure no longer makes the weather entity
  unavailable** (#108). The entity's availability is now derived from
  whether each coordinator *has data* rather than whether its most recent
  refresh succeeded. Station observations and automations that depend on the
  weather entity survive a brief forecast outage (a STAC hiccup, a slow run
  rollover, a 5xx from `data.geo.admin.ch`) without going `unavailable`.
  A coordinator that has never succeeded (no data at all) still causes the
  entity to report `unavailable`.

- **The condition no longer stays on the night variant after sunrise**
  (#103). MeteoSwiss keeps the night variant of the hourly symbol
  (`jww003i0`) for a couple of hours past sunrise, so the entity reported
  `clear-night` in broad daylight. The current condition is now reconciled
  with `sun.sun` in both directions: a night code with the sun up renders as
  its day counterpart, a day code with the sun down as its night counterpart
  (the latter already applied to the daily symbol). The per-hour conditions
  in the hourly forecast are unchanged — those are future hours, which
  `sun.sun` cannot answer for.

## [v0.2.2] — 2026-08-31

### Fixed

- **`cloud_coverage` and the cloud-layer attributes now carry correct
  percentages** (#97). MeteoSwiss silently changed the three cloud-cover
  files (`nprohihs`, `npromths`, `nprolohs`) from percent (0–100) to fraction
  (0–1) between 2026-08-27 and 2026-08-31. The parser now applies a tolerant
  per-file heuristic: if every non-`None` value is ≤ 1.0 the file is treated
  as fraction-encoded and multiplied by 100, so a future silent revert to
  percent encoding is also handled correctly.

## [v0.2.1] — 2026-08-29

### Fixed

- **The hourly forecast no longer starts in the past, and no longer
  shows blank leading hours** (#92). The hourly parser bounded only the
  end of the window, so every refresh delivered the hours the model run
  covers *before* now — up to a full day of them — and the first hours
  came out ragged, because the parameter files do not all begin at the
  same hour: an entry would carry a temperature but no icon, no
  precipitation and no wind, and a weather card rendered it as a blank
  slot. Hours before the current hour are now discarded at parse time
  (the running hour is kept), and an hour is only delivered when it
  carries temperature, symbol, precipitation and wind speed. The
  precipitation-probability, zero-degree-level, radiation, cloud-layer
  and temperature-percentile fields stay optional, so a disabled option
  never drops an otherwise good hour. Present since v0.1.1 and made more
  visible by the extra parameter files v0.2.0 added.

## [v0.2.0] — 2026-08-28

### Added

- **Pollen sensors** (#53, #67, ADR-0005). An opt-in pollen option in the
  options flow picks the nearest station of the `ch.meteoschweiz.ogd-pollen`
  network (the three nearest offered) and creates one sensor per taxon that
  station actually measures — grasses and birch enabled by default, alder,
  hazel, beech, ash and oak shipped but disabled. Concentrations in
  grains/m³, refreshed at most once an hour with conditional requests. The
  taxon codes come from the file header and their names from the parameter
  metadata, so nothing about the taxon list is hard-coded. Pollen setup is
  non-fatal: a failure there never blocks the entry.
- **Reconfigure instead of delete-and-re-add** (#52). The forecast point and
  the weather station can now be changed through Home Assistant's standard
  reconfigure step, which re-offers both with the current choices
  pre-selected and updates the entry in place — history and automations
  survive a change that previously meant deleting the entry. When the
  station really changes, a history step asks what to do with the values
  recorded so far: **keep** them (the default; the switch is written to the
  logbook so the seam stays findable), **discard** them (purges the station
  sensors' recorded states and clears their long-term statistics), or
  **backfill** them from the official station history. A point-only change
  never touches history.
- **Mountain forecast points** (#59). Setup and reconfigure now open with a
  mode step: a postal-code point as before, or one of the 631 mountain
  points of interest, offered in a dropdown with altitude labels and
  pre-selected to the one nearest the Home Assistant location.
- **Wind on the daily forecast, on by default** (#60, ADR-0002 revision 3).
  Daily entries now carry wind speed, gust speed and bearing. The three
  point-major wind files are fetched as ~5 KB per-point blocks alongside
  every daily refresh and aggregated per local calendar day. Wind stays
  best-effort: a file that is not point-major, has not been published yet
  for the run, or fails to fetch degrades wind to `None` instead of failing
  the daily refresh — the ~30 MB full file is never downloaded for a
  default feature.
- **Hourly precipitation probability, zero-degree level and radiation**
  (#55, ADR-0002 revision 4). Three more point-major files join the hourly
  set at roughly 5 KB each: precipitation probability is exposed on the
  hourly forecast under Home Assistant's standard key, the zero-degree
  level as its own sensor (disabled by default), and global radiation on
  the hourly data.
- **Cloud layers and temperature percentiles, per-entity gated** (#69).
  Hourly cloud cover in three layers (high, medium, low) and the p10/p90
  temperature percentiles, both off by default. These are date-major files
  — the expensive path, one horizon prefix each — so they are fetched only
  while their option is on, the per-entity gating of ADR-0002. With neither
  enabled the fetch set is byte-for-byte the one before. `cloud_coverage`,
  Home Assistant's single number, is the maximum of the three layers.
- **Optional separate precipitation station** (#70, ADR-0006). The station
  step of setup and reconfigure now offers an optional second station from
  the automatic precipitation-only network (`ch.meteoschweiz.ogd-smn-precip`,
  ~141 gauges), with the three nearest offered and **none selected by
  default**. When set, the `precipitation` sensor and the weather entity's
  `current_precipitation` attribute read from it — its attribution and a
  `station` attribute name the station — while every other value stays with
  the main station. It is polled every 10 minutes, conditionally, only while
  the option is set (~1.2 KB per poll, inside the ADR-0002 station budget);
  unset means zero requests to the precipitation collection.
- **Service `import_history`: backfill long-term statistics from the
  official station history** (#66, ADR-0007). A one-off, user-triggered
  service imports a station's hourly history (`_h_recent` plus the decade
  files) into Home Assistant's long-term statistics under the integration's
  own sensor statistic ids: mean/min/max for temperature, mean for humidity,
  dew point, pressure, wind, gust and radiation, and an hourly sum for
  precipitation. Optional `start`/`end` (default: the current year);
  overlapping periods are replaced, not duplicated. Long-term statistics
  only — the raw states are untouched. Nothing polls the history files, so
  this stays outside the recurring ADR-0002 budget. The shared
  `async_backfill` layer also powers the reconfigure flow's backfill choice
  (#52).

### Changed

- **Hourly forecast now fetched with HTTP Range, plus a horizon option**
  (#50). The bulk hourly files come in two layouts: point-major files are
  fetched as the configured point's contiguous ~5 KB block (located by a
  binary search over byte offsets), and the one date-major minimum-set file
  (`tre200h0`) as a `Range` prefix covering the chosen horizon. Layout is
  detected at runtime and falls back to a full download if unrecognised. A
  new `hourly_horizon_days` option (options flow, shown only with the hourly
  opt-in) chooses how far ahead to fetch, in full local calendar days —
  default 2 (the rest of today plus two full days), plus a "full run" choice.
  The hourly opt-in now costs roughly 7–11 MB per refresh at the default
  horizon instead of ~125 MB. Revises ADR-0002.
- **The hourly forecast is only downloaded when something asks for it**
  (#54, ADR-0002 revision 2). The bulk hourly fetch moved out of the
  coordinator's polling path into `async_forecast_hourly`, so it happens
  only while a card, an automation or a `weather.get_forecasts` call is
  actually subscribed. An instance nobody looks at pays nothing, even with
  the hourly option on.
- **Hourly refresh follows the measured model-run rhythm** (#68, ADR-0002
  revision 2). The flat 3 h staleness floor gave way to three independently
  scheduled groups: a **near tier** (temperature to the end of tomorrow) at
  the ICON-CH1 landing hours or after 3 h, a **far tier** (temperature out
  to the configured horizon) at the ICON-CH2 hours or after 6 h, and the
  **point-major group** (precipitation, symbol, wind, gust, direction) with
  every new run. The three merge by hour into one forecast. At the default
  horizon a permanently subscribed instance settles around 70 MB/day.

## [v0.1.1] — 2026-08-27

### Fixed

- **Weather symbol table was invented, so most forecast conditions were
  wrong** (#44). The `jp2000d0`/`jww003i0` icon-code → HA-condition map in
  `symbols.py` did not describe the MeteoSwiss icon set: code `2` reported
  `sunny` instead of `partlycloudy`, `26` reported `snowy` (a 22 °C
  September day) instead of `sunny`, `27`/`28` were rain/thunder instead of
  `fog`, `38` was `hail` instead of `lightning-rainy`, and more — roughly
  every second forecast day in Switzerland got a wrong icon. The table is
  now copied faithfully from the reference in
  `Rudd-O/homeassistant-meteoswiss` (MIT), which dumps the official
  MeteoSwiss weather-icon spreadsheet, and credited in the module docstring
  and `docs/symbols.md`.
- **Night codes are now mapped from their own entries** instead of being
  synthesised as `day − 100` with only `sunny → clear-night`. The icon set
  assigns 101–142 independently (e.g. `26` is `sunny` but `126` is
  `cloudy`), and night codes do occur in the hourly file.
- The symbol test no longer validates the table against itself; it pins a
  set of codes to the reference condition and asserts every code 1–42 and
  101–142 resolves, so a gap can no longer make the entity report no
  condition at all.

## [v0.1.0] — 2026-08-27

First release: the integration produces a live `weather` entity per Swiss
postal code, plus the sensors of the chosen SwissMetNet station.

### Added

- **`weather` entity** with current conditions (temperature, humidity,
  pressure, wind speed and direction, precipitation) sourced from the
  nearest SwissMetNet station (10-minute values) and a 9-day daily forecast
  sourced from the MeteoSwiss local-forecast file for the configured point.
- **Hourly forecast** as an opt-in option (off by default; ADR-0002). When
  enabled, the weather entity advertises `FORECAST_HOURLY` and serves
  temperature, precipitation, symbol, wind speed, gust and bearing per hour
  from the bulk local-forecast files. The download (~1.5 GB/day) is throttled
  to `HOURLY_FORECAST_MIN_INTERVAL` (3 h) regardless of how often a new run
  appears, and the current hour's symbol drives the entity `condition` when
  available. Toggling the option reloads the entry.
- **Station sensors**: temperature, humidity, dew point, pressure (QFF, and
  QFE as a diagnostic), wind speed, bearing, gust, 10-minute precipitation,
  sunshine duration and global radiation, refreshed every 10 minutes.
- **`ogd/` client package** — pure Python (no HA imports): STAC catalogue
  discovery, station CSV download and parsing, local-forecast CSV download
  and parsing, weather-symbol mapping to HA condition strings.
- **Three-step config flow**: postal-code entry → forecast point selection
  → nearest-station confirmation. Options flow lets users toggle hourly
  forecast.
- Station and forecast `DataUpdateCoordinator`s with conditional HTTP
  requests and executor-offloaded CSV parsing.
- **Weekly upstream smoke test** (`tests/tools/smoke_test.py`, ADR-0004): the
  only check that touches live data. It reads the parameter codes from the
  integration itself and requires the configured postal-code point in every
  daily file — the property whose absence caused the defect below.

### Fixed

- **Daily forecast now has temperatures and precipitation for postal-code
  points.** The daily client fetched `tre200dx`/`tre200dn`/`rka150d0`, which
  MeteoSwiss publishes for weather stations only — so the default configuration
  (a postal-code point) silently got `temp_max`/`temp_min`/`precipitation` of
  `None` and only a symbol. It now fetches the local-calendar-day
  `tre200px`/`tre200pn`/`rka150p0` variants, which cover every point type. The
  daily refresh grows from ~2 MB to ~5 MB, still far below the hourly opt-in
  (ADR-0002). Caught by the smoke test before this release. (#34)
- CI: the Claude agent workflows check out with `persist-credentials: false`.
  `actions/checkout@v7` keeps `GITHUB_TOKEN` in an `includeIf` credentials
  file that `claude-code-action` does not clear, so the reviewer's fix commit
  on PR #26 was pushed as `github-actions[bot]` and its CI runs waited for a
  manual approval instead of letting auto-merge proceed.
- CI: `claude-review.yml` guarded on `draft == true`, which is false by
  definition on a `ready_for_review` event, so an agent marking its own draft
  ready skipped the independent review entirely.

## [v0.0.1] — 2026-08-26

Repository scaffold. Not released: the first release is cut once the
integration produces a weather entity (see the tracking issue in the README).

### Added

- Integration skeleton `custom_components/meteoswiss_weather` with a
  postal-code config flow, brand icons and English strings; no platforms yet
- ADR-0001 (official Open Data is the only upstream), ADR-0002 (traffic
  budget for the bulk local-forecast files), ADR-0003 (sibling of the radar
  integration, not a merge), ADR-0004 (quality gates and release process
  inherited from the radar repo)
- `docs/ogd.md` with the measured facts about the MeteoSwiss open data
  files, so contributors and agents do not have to rediscover them
- CI (hassfest, HACS validation, ruff, pytest), CodeQL, SonarCloud, the
  tag-triggered release gate with a zip asset, and the opt-in Claude agent
  workflows (label, mention, autopilot, reviewer)

[Unreleased]: https://github.com/chriguschneider/hass-meteoswiss-weather/compare/v1.2.1-beta.1...HEAD
[v1.2.1-beta.1]: https://github.com/chriguschneider/hass-meteoswiss-weather/compare/v1.2.0...v1.2.1-beta.1
[v1.2.0]: https://github.com/chriguschneider/hass-meteoswiss-weather/compare/v1.1.1...v1.2.0
[v1.1.1]: https://github.com/chriguschneider/hass-meteoswiss-weather/compare/v1.1.0...v1.1.1
[v1.1.0]: https://github.com/chriguschneider/hass-meteoswiss-weather/compare/v1.0.0...v1.1.0
[v1.0.0]: https://github.com/chriguschneider/hass-meteoswiss-weather/compare/v0.10.1...v1.0.0
[v0.10.1]: https://github.com/chriguschneider/hass-meteoswiss-weather/compare/v0.10.0...v0.10.1
[v0.10.0]: https://github.com/chriguschneider/hass-meteoswiss-weather/compare/v0.9.0...v0.10.0
[v0.9.0]: https://github.com/chriguschneider/hass-meteoswiss-weather/compare/v0.8.0...v0.9.0
[v0.8.0]: https://github.com/chriguschneider/hass-meteoswiss-weather/compare/v0.7.1...v0.8.0
[v0.7.1]: https://github.com/chriguschneider/hass-meteoswiss-weather/compare/v0.7.0...v0.7.1
[v0.7.0]: https://github.com/chriguschneider/hass-meteoswiss-weather/compare/v0.6.2...v0.7.0
[v0.6.2]: https://github.com/chriguschneider/hass-meteoswiss-weather/compare/v0.6.1...v0.6.2
[v0.6.1]: https://github.com/chriguschneider/hass-meteoswiss-weather/compare/v0.6.0...v0.6.1
[v0.6.0]: https://github.com/chriguschneider/hass-meteoswiss-weather/compare/v0.5.0...v0.6.0
[v0.5.0]: https://github.com/chriguschneider/hass-meteoswiss-weather/compare/v0.4.2...v0.5.0
[v0.4.2]: https://github.com/chriguschneider/hass-meteoswiss-weather/compare/v0.4.1...v0.4.2
[v0.4.1]: https://github.com/chriguschneider/hass-meteoswiss-weather/compare/v0.4.0...v0.4.1
[v0.4.0]: https://github.com/chriguschneider/hass-meteoswiss-weather/compare/v0.3.1...v0.4.0
[v0.3.1]: https://github.com/chriguschneider/hass-meteoswiss-weather/compare/v0.3.0...v0.3.1
[v0.3.0]: https://github.com/chriguschneider/hass-meteoswiss-weather/compare/v0.2.2...v0.3.0
[v0.2.2]: https://github.com/chriguschneider/hass-meteoswiss-weather/compare/v0.2.1...v0.2.2
[v0.2.1]: https://github.com/chriguschneider/hass-meteoswiss-weather/compare/v0.2.0...v0.2.1
[v0.2.0]: https://github.com/chriguschneider/hass-meteoswiss-weather/compare/v0.1.1...v0.2.0
[v0.1.1]: https://github.com/chriguschneider/hass-meteoswiss-weather/compare/v0.1.0...v0.1.1
[v0.1.0]: https://github.com/chriguschneider/hass-meteoswiss-weather/compare/v0.0.1...v0.1.0
[v0.0.1]: https://github.com/chriguschneider/hass-meteoswiss-weather/releases/tag/v0.0.1
