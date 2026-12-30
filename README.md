<p align="center">
  <img src="https://raw.githubusercontent.com/chriguschneider/hass-meteoswiss-weather/master/docs/images/icon.svg" alt="MeteoSwiss Weather icon: a rain cloud in front of the sun" width="120" />
</p>

<h1 align="center">MeteoSwiss Weather</h1>

<p align="center"><strong>The most complete MeteoSwiss integration for Home Assistant.</strong><br />
<em>Forecast, live station data, pollen and more for your postal code or summit, from the official open data.</em></p>

<p align="center">
  <a href="LICENSE"><img alt="License: MIT" src="https://img.shields.io/badge/License-MIT-yellow.svg" /></a>
  <a href="https://hacs.xyz/"><img alt="HACS Default" src="https://img.shields.io/badge/HACS-Default-orange.svg" /></a>
  <a href="https://github.com/chriguschneider/hass-meteoswiss-weather/releases/latest"><img alt="Latest release" src="https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2Fchriguschneider%2Fhass-meteoswiss-weather%2Fbadges%2Frelease.json" /></a>
  <a href="https://github.com/chriguschneider/hass-meteoswiss-weather/actions/workflows/ci.yml"><img alt="CI status" src="https://img.shields.io/github/actions/workflow/status/chriguschneider/hass-meteoswiss-weather/ci.yml?branch=master&label=CI" /></a>
  <a href="https://sonarcloud.io/summary/overall?id=chriguschneider_hass-meteoswiss-weather&branch=master"><img alt="Quality Gate Status" src="https://sonarcloud.io/api/project_badges/measure?project=chriguschneider_hass-meteoswiss-weather&metric=alert_status" /></a>
  <a href="https://github.com/chriguschneider/hass-meteoswiss-weather/releases"><img alt="Downloads" src="https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2Fchriguschneider%2Fhass-meteoswiss-weather%2Fbadges%2Fdownloads.json" /></a>
  <a href="https://github.com/chriguschneider/hass-meteoswiss-weather/stargazers"><img alt="Stars" src="https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2Fchriguschneider%2Fhass-meteoswiss-weather%2Fbadges%2Fstars.json" /></a>
  <a href="https://github.com/chriguschneider/hass-meteoswiss-weather/commits/master"><img alt="Last commit" src="https://img.shields.io/endpoint?url=https%3A%2F%2Fraw.githubusercontent.com%2Fchriguschneider%2Fhass-meteoswiss-weather%2Fbadges%2Flastcommit.json" /></a>
  <a href="https://buymeacoffee.com/chriguschneider"><img alt="Buy Me a Coffee" src="https://img.shields.io/badge/Buy%20Me%20a%20Coffee-support-FFDD00.svg" /></a>
  <a href="#ai-assisted-development"><img alt="AI Assisted" src="https://img.shields.io/badge/AI-assisted-2196F3.svg" /></a>
</p>

<p align="center">
  <a href="https://my.home-assistant.io/redirect/hacs_repository/?owner=chriguschneider&repository=hass-meteoswiss-weather&category=integration"><img src="https://my.home-assistant.io/badges/hacs_repository.svg" alt="Open in HACS" /></a>
  &nbsp;·&nbsp;
  <a href="docs/CONFIGURATION.md">Configuration</a>
  &nbsp;·&nbsp;
  <a href="docs/comparison.md">Comparison</a>
  &nbsp;·&nbsp;
  <a href="https://github.com/chriguschneider/hass-meteoswiss-weather/issues">Issues</a>
  &nbsp;·&nbsp;
  <a href="CHANGELOG.md">Changelog</a>
</p>

<p align="center">
  <img
    src="https://raw.githubusercontent.com/chriguschneider/hass-meteoswiss-weather/master/docs/images/weather-card.png"
    alt="The Home Assistant weather card showing the MeteoSwiss forecast for a Swiss postal code"
    width="440"
  />
</p>

If you live in Switzerland, the MeteoSwiss app is probably where you look before
you plan the weekend. This puts that forecast into Home Assistant, and a lot
more besides: what the nearest weather station is measuring right now, the
hour-by-hour details, pollen, and the station's history back to the 1980s. It
all comes from the data MeteoSwiss publishes officially, set up in a few clicks.

## Everything in one integration

No other MeteoSwiss integration brings this much into Home Assistant. Here is
what you get:

| | What you get |
|---|---|
| **Forecast** | 9 days with the official MeteoSwiss symbols, highs and lows, rain, chance of rain, wind and gusts |
| **Hour by hour** *(option)* | temperature, rain, chance of rain, wind, gusts, direction, solar radiation for your PV forecast, zero-degree level |
| **Clouds and uncertainty** *(options)* | total cloud cover plus the high, mid and low layers; the 10–90 % band of the temperature forecast |
| **Right now** | up to 21 sensors from the nearest SwissMetNet station, every 10 minutes: temperature, humidity, three pressures, wind, gusts, rain, sunshine, three kinds of radiation, snow depth, wind chill, ground and soil temperatures |
| **Better rain readings** | optionally from the nearest station of the denser precipitation network |
| **Snow at altitude** *(own entry)* | an SLF IMIS mountain study plot as its own entry: measured and modelled snow height, new snow, temperature, wind, humidity, snow-pack temperatures and radiation (off-piste, snow near 0 in summer) |
| **Mountains** | 631 summits, passes and ski resorts as well as every postal code, and as many places as you like |
| **Pollen** *(option)* | grass, birch, alder, hazel, beech, ash and oak from the nearest of the 15 automatic pollen stations |
| **Your graphs reach back** | one service imports the station's official history into Home Assistant's statistics, back to 1980 |
| **Today at a glance** | high, low and rain for today, and the zero-degree level for the current hour |
| **Nothing hidden** | two sensors show how much data it fetched today, and a diagnostics download lists every file it read and how |
| **Easy to set up** | no YAML and no API key; English, German, French and Italian; your place, weather station and pollen station are pre-selected from your Home Assistant location |

The one thing missing is **weather warnings**. MeteoSwiss does not include them in
its open data, so pair this integration with Home Assistant's own
[MeteoAlarm](https://www.home-assistant.io/integrations/meteoalarm/).
[docs/comparison.md](docs/comparison.md) compares it with the other MeteoSwiss
integrations, feature by feature.

## As good as it gets until MeteoSwiss's new API arrives

Since 2025, MeteoSwiss publishes its weather data officially: free to use,
under a licence, and with changes announced ahead of time. For now, though, the
forecast only comes as big files covering all of Switzerland, around 30 MB for
each value. Reading your place out of them is the hard part, and it is what
this integration does well. It reads only the rows for your place, checks that
nothing is missing, and fetches only 1–2 MB an hour, even with every option on.

That makes this the best that can be built on the official data today.
MeteoSwiss has announced a simpler service that answers for one place at a time,
as a beta by the end of 2026. When it arrives, the integration will switch to it,
using far less data, and your entities, dashboards and automations will stay as
they are.

The other integrations read the private backend of the MeteoSwiss app instead,
which can change with any app release without notice. This integration never
does ([why](#why-another-meteoswiss-integration)).

## Install

The integration is installed through [HACS](https://hacs.xyz/), the Home
Assistant Community Store. The button opens it in HACS for you:

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=chriguschneider&repository=hass-meteoswiss-weather&category=integration)

Or by hand:

1. In Home Assistant, search HACS for **MeteoSwiss Weather** and download it.
2. Restart Home Assistant.
3. Go to **Settings → Devices & Services → Add integration** and search for
   **MeteoSwiss Weather**.

Setup first asks what kind of entry to add: a postal code, a mountain point, or
an SLF IMIS **snow station**. For a postal code or mountain point it then asks
which forecast point (if your postal code has several) and which weather station
to use for the current values; for a snow station it just asks which station. The
nearest one is preselected every time, so you can mostly press *Next*.

Needs Home Assistant **2024.7.0 or newer**.

## Put it on a dashboard

The standard weather card works as it is. Set `forecast_type: hourly` once the
hourly option is on:

```yaml
type: weather-forecast
entity: weather.your_place
forecast_type: daily
```

More examples, including an ApexCharts forecast and a current-conditions grid,
are in [docs/CONFIGURATION.md](docs/CONFIGURATION.md#dashboard-examples).

## Options, and what they cost

Everything beyond the daily forecast is optional. You find the options under
**Settings → Devices & Services → MeteoSwiss Weather → Configure**; the dialog
tells you for every choice what you get and shows an estimate of the traffic
before you save.

| Option | Gives you | Per refresh |
|---|---|---|
| *(always on)* | daily forecast, current conditions, zero-degree level | ~0.35 MB |
| Hourly forecast | temperature, rain, chance of rain, wind, global and diffuse radiation, sunshine and zero-degree level for every hour | + ~0.3 MB |
| Cloud cover layers | total cloud cover and the high, mid and low layers per hour | + ~0.05 MB |
| Temperature percentiles | the uncertainty band of the temperature forecast per hour | + ~0.5 MB |
| Pollen | one sensor per pollen type the station measures | one small file per hour |

The hourly forecast also has a **horizon** (`hourly_horizon_days`, in the
options next to the toggle): full local calendar days, default 2 (the rest of
today plus two full days), 0–8 or the full run (about 9 days). Up to the default
every file is read row by row; longer horizons and the full run add a far tail
that is refreshed at most every 6 hours and costs a little more, so choose them
only if you need them.

To change the station or forecast point later, use **Reconfigure** (entry ⋮
menu). The current picks are preselected and the entities are kept. When you
switch the weather station you choose what happens to the recorded history:
*keep* it (default, a logbook entry marks the switch), *discard* it (the station
sensors' states and long-term statistics are cleared), or *backfill* it
(statistics rewritten from the new station's official history,
[ADR-0007](docs/adr/0007-station-history-backfill.md); the import runs in the
background and reports through a notification).

Measured in September 2026 for one place. MeteoSwiss adjusts the coming hours
about once an hour, so with everything switched on expect around **1.2 MB per
hour, some 30 MB a day**. The sensor *Data fetched today* shows the real number
for your installation.

Why this matters: MeteoSwiss publishes the hourly forecast as files of about
30 MB for the whole of Switzerland, one per value and hour. The integration
reads only the rows of your place out of them instead of downloading them. How
that works, and what happens when MeteoSwiss rearranges a file, is written down
in [ADR-0008](docs/adr/0008-run-scoped-forecast-store.md).

## What you get

Every MeteoSwiss-fed entity carries the attribution *Source: MeteoSwiss*;
snow-station sensors carry the SLF attribution
([ADR-0009](docs/adr/0009-slf-imis-second-upstream.md)). Many sensors are
created **disabled** so your entity list stays tidy: open the device page and
enable the ones you want. The complete map from each setting to the entities
and fields it produces is in
[docs/CONFIGURATION.md](docs/CONFIGURATION.md#what-each-setting-controls).

<details>
<summary><b>The <code>weather</code> entity: current conditions, daily and hourly forecast</b></summary>

One per config entry, named after the forecast point.

**Current conditions** — from the chosen SwissMetNet station, refreshed every
10 minutes:

| Attribute | Description | Unit |
|---|---|---|
| `temperature` | Air temperature at 2 m | °C |
| `humidity` | Relative humidity at 2 m | % |
| `dew_point` | Dew point at 2 m | °C |
| `pressure` | Pressure reduced to sea level (QFF) | hPa |
| `wind_speed` | 10-minute mean wind speed | km/h |
| `wind_bearing` | 10-minute mean wind direction, 0 = north | ° |
| `wind_gust_speed` | Peak gust (1 s) in the last 10 minutes | km/h |
| `condition` | Home Assistant condition (`sunny`, `rainy`, `snowy`, …) mapped from the MeteoSwiss weather symbol: the current hour's hourly symbol when the hourly option is on and cached, otherwise today's daily symbol. The day/night variant follows `sun.sun`. | — |
| `current_precipitation` | Precipitation sum of the last 10 minutes | mm |
| `precipitation_station` | Name of the precipitation-only station, present only when one is configured; `current_precipitation` then comes from it | — |

**Daily forecast** — 9 days, always on, refreshed when a new forecast run
lands (checked hourly). Per day:

| Field | Description | Unit |
|---|---|---|
| `condition` | Daytime variant of the day's MeteoSwiss symbol | — |
| `temperature` / `templow` | Daily maximum / minimum temperature (local calendar day) | °C |
| `precipitation` | Daily precipitation sum | mm |
| `wind_speed` | Highest hourly mean wind speed of the day | km/h |
| `wind_gust_speed` | Highest hourly gust of the day | km/h |
| `wind_bearing` | Wind direction at the hour of the strongest wind | ° |
| `precipitation_probability` | Probability of precipitation that day | % |
| `sunshine_duration` | Total sunshine of the day; absent for incomplete days at the tail of the run | min |

**Hourly forecast** — opt-in ([why](#why-another-meteoswiss-integration)).
With the option on it is fetched on every forecast refresh, so the data is
always there when a card opens. Per hour:

| Field | Description | Unit |
|---|---|---|
| `condition` | MeteoSwiss hourly symbol, day/night variant as sent | — |
| `temperature` | Air temperature at 2 m (median forecast) | °C |
| `precipitation` | Hourly precipitation sum | mm |
| `precipitation_probability` | Probability of precipitation in the 3-hour window ending at that hour | % |
| `wind_speed` / `wind_gust_speed` / `wind_bearing` | Hourly mean wind, gust and direction | km/h, km/h, ° |
| `radiation` | Global (incoming short-wave) solar radiation, mean of the hour before `datetime` | W/m² |
| `diffuse_radiation` | Diffuse part of the solar radiation, mean of the hour before `datetime`; left out when MeteoSwiss has no value for your point | W/m² |
| `zero_degree_level` | Altitude of the 0 °C isotherm (snow-line material) | m |
| `sunshine_duration` | Minutes of sunshine in that hour (0–60) | min |
| `cloud_coverage` | Total cloud cover, the maximum of the three layers — **only with the cloud-layers option** | % |
| `cloud_coverage_high` / `_mid` / `_low` | The three cloud layers — **only with the cloud-layers option** | % |
| `temperature_p10` / `temperature_p90` | 10th / 90th percentile of the temperature forecast, the uncertainty band — **only with the temperature-percentiles option** | °C |

</details>

<details>
<summary><b>Station sensors (SwissMetNet, every 10 minutes)</b></summary>

One sensor per measured parameter of the chosen SwissMetNet station, refreshed
every 10 minutes. Only sensors the station actually measures are created; not
every station has every instrument.

| Sensor | Description | Unit | Default |
|---|---|---|---|
| Temperature | Air temperature at 2 m | °C | on |
| Humidity | Relative humidity at 2 m | % | on |
| Pressure QFF | Pressure reduced to sea level (the value forecasts use) | hPa | on |
| Wind speed | 10-minute mean | km/h | on |
| Wind bearing | 10-minute mean direction, 0 = north | ° | on |
| Wind gust speed | Peak gust (1 s) in the last 10 minutes | km/h | on |
| Precipitation (10 min) | Sum of the last 10 minutes; from the optional precipitation-only station when one is configured (a `station` attribute then names it) | mm | on |
| Dew point | Dew point at 2 m | °C | off |
| Pressure QFE | Pressure at station level, not reduced | hPa | off |
| Pressure QNH | Pressure reduced to sea level with the ICAO standard atmosphere (aviation) | hPa | off |
| Sunshine duration (10 min) | Minutes of sunshine in the last 10 minutes | min | off |
| Global radiation | Incoming short-wave solar radiation, 10-minute mean | W/m² | off |
| Diffuse radiation | Diffuse part of the solar radiation | W/m² | off |
| Longwave radiation | Incoming long-wave (thermal) radiation | W/m² | off |
| Snow depth | Automatically measured snow depth | cm | off |
| Wind chill | Perceived temperature from wind and air temperature | °C | off |
| Air temperature (5 cm) | Temperature just above the ground — ground-frost indicator | °C | off |
| Soil temperature (5 / 10 / 20 cm) | Three soil temperature depths, one sensor each | °C | off |
| Measurement time | Timestamp of the last delivered observation (diagnostic) | — | off |

</details>

<details>
<summary><b>Forecast sensors, including the zero-degree level</b></summary>

Derived from the local forecast for the configured point.

| Sensor | Description | Unit | Default |
|---|---|---|---|
| High temperature today | Today's forecast maximum; flips to the new day at local midnight | °C | on |
| Low temperature today | Today's forecast minimum | °C | on |
| Precipitation today | Today's forecast precipitation sum | mm | on |
| Sunshine duration today | Today's forecast sunshine total | h | on |
| Zero-degree level | Forecast altitude of the 0 °C isotherm for the current hour — snow-line material; advances every hour. Works without the hourly forecast option. Attribute `elevation` (m, height of the forecast point, since v0.10.0) | m | off |
| Zero-degree level, lowest in 48 h | Lowest forecast altitude of the 0 °C isotherm within the next 48 h, with `elevation` (m), `at`, `change`, `max`, `max_at`, `covered_hours` and the hourly curve as `forecast` (not recorded). Without the hourly forecast option the window is only partly covered for most of the day (`covered_hours`); with a horizon of 3 days or more (or the full run) it is always complete | m | off |

Both zero-degree sensors are **disabled by default**: open the device page, click
*N entities not shown*, pick the sensor and toggle *Enable* (no extra traffic).
A dashboard compares the snow line with `elevation` to tell whether it reaches
your location; the
[Weather Station Card](https://github.com/chriguschneider/weather-station-card)
uses the curve for its popup and trend row
(see [Works together](#works-together)).

</details>

<details>
<summary><b>Pollen sensors (opt-in)</b></summary>

Opt-in in the options. Hourly concentrations from the nearest of the 15
automatic pollen stations (you can pick another), only for the taxa that
station measures.

| Sensor | Default |
|---|---|
| Grass pollen | on |
| Birch pollen | on |
| Alder pollen | off |
| Hazel pollen | off |
| Beech pollen | off |
| Ash pollen | off |
| Oak pollen | off |

All in grains/m³.

</details>

<details>
<summary><b>Snow-station sensors (SLF IMIS)</b></summary>

A **snow station** is its own config entry — the third choice in the setup, next
to postal code and mountain point. It makes no MeteoSwiss request: it is fed only
by the SLF IMIS network (WSL Institute for Snow and Avalanche Research), a second
official open-data upstream. Every sensor sits on the station's own device, is
enabled by default, carries the attribution
`Source: WSL Institute for Snow and Avalanche Research SLF` and `station`,
`elevation`, `measured_at` and `placeholder` attributes (all sensors except
*Elevation*, which is static). A snow station is a flat
study plot off-piste — **not** the lifts' piste snow depth — so snow values are
near 0 in summer.

| Sensor | Description | Unit |
|---|---|---|
| Elevation | Station altitude from the entry data; always available, even when the station is silent | m |
| Snow height | Measured snow height (`HS`) on the station's flat study plot | cm |
| New snow 24 h (modelled) | SNOWPACK-modelled new snow over the last 24 h (`HN_1D`) | cm |
| Snow height (modelled) | SNOWPACK-modelled snow height | cm |
| Temperature | Air temperature (30-min mean) | °C |
| Humidity | Relative humidity | % |
| Wind speed | Wind speed (30-min mean), native m/s | m/s |
| Wind gust speed | Gust (5 s max), native m/s | m/s |
| Wind bearing | Wind direction | ° |
| Wind bearing standard deviation | Spread of the wind direction | ° |
| Snow surface temperature | Temperature of the snow surface | °C |
| Snow temperature (0 / 25 / 50 / 100 cm) | Snow-pack temperatures | °C |
| Reflected radiation | Reflected short-wave radiation | W/m² |

The snow values (snow height, new snow, modelled snow height) show `0` before the
station's first reading; the others stay unknown until then. During an outage the
last real value is held and restored across restarts.

</details>

<details>
<summary><b>Diagnostic traffic sensors</b></summary>

Two diagnostic sensors on the forecast device let you watch the integration's daily traffic budget:

| Sensor | Default | Unit |
|---|---|---|
| Data fetched today | on | MB |
| Requests today | off | — |

Both reset at local midnight and survive a restart. No extra traffic — they count bytes/requests the fetch ladder already tracks.

</details>

<details>
<summary><b>Service: import the station's history</b></summary>

`meteoswiss_weather.import_history` imports the station's official hourly
history into Home Assistant's long-term statistics (temperature mean/min/max,
means for humidity, dew point, pressure, wind, gust and radiation, and for precipitation the hourly mean of the 10-minute amount, like the live
sensor), so statistics graphs reach back before the install. One-off
download, details in [CONFIGURATION.md](docs/CONFIGURATION.md#services).

</details>

## Good to know

- **Switzerland only.** The data covers Swiss postal codes, mountain points and
  stations.
- **No weather warnings.** They are not part of the open data. Home Assistant's
  own [MeteoAlarm](https://www.home-assistant.io/integrations/meteoalarm/)
  integration has them.
- **It never shows "unknown" to save traffic.** If a cheap read cannot prove it
  got every hour, the integration reads more, up to the whole file, and raises a
  repair notice so you see it. MeteoSwiss has rearranged its files twice without
  notice, which is why every read is checked.
- **Something looks wrong?** *Settings → Devices & Services → MeteoSwiss
  Weather → ⋮ → Download diagnostics* lists every file, when it was read and
  how. Attach it to an [issue](https://github.com/chriguschneider/hass-meteoswiss-weather/issues).

## Why another MeteoSwiss integration

The other integrations read the undocumented backend of the MeteoSwiss mobile
app, which can change with any app release. Since 2025 MeteoSwiss publishes its
data officially, free to use with attribution and with announced changes, and
since September 2025 that includes the forecast per postal code. This
integration reads **only** that open data
([ADR-0001](docs/adr/0001-official-open-data-only-upstream.md)).

[docs/comparison.md](docs/comparison.md) puts it side by side with
`Rudd-O/homeassistant-meteoswiss` and `izacus/hass-swissweather`, feature by
feature, including the things they do better.

## Works together

This integration, [MeteoSwiss Radar](https://github.com/chriguschneider/hass-meteoswiss-radar)
and the [Weather Station Card](https://github.com/chriguschneider/weather-station-card)
are **three independent installs; none needs the others**. Together they fit like this:

```
this integration ──(weather entity · station sensors · zero-degree level + curve + elevation · sunshine today)──▶ weather-station-card
this integration ──(hourly forecast, option on)──▶ hass-meteoswiss-radar ──(next_rain sensor)──▶ weather-station-card
```

| What you want | Which piece | Setting |
|---|---|---|
| Snow line now, lowest in 48 h, popup and trend | this integration | enable `zero_degree_level` and `zero_degree_level_48h` here → card `sensors.zero_degree_level`, `sensors.zero_degree_level_48h` |
| Sunshine today | this integration | `sunshine_duration_today` → card `sensors.sunshine_duration` |
| Next rain beyond the radar's 2 h | radar integration | pick this weather entity in the radar's options **and switch the hourly option on here** → card `sensors.next_rain` |
| Measured values | this integration's station sensors | → card `sensors.*` |
| Radar animation | the radar card | — |

- [**MeteoSwiss Radar**](https://github.com/chriguschneider/hass-meteoswiss-radar)
  ([forum thread](https://community.home-assistant.io/t/1022501)): the app's
  animated rain radar as a dashboard card. Same author, same icon
  family, deliberately a separate install
  ([ADR-0003](docs/adr/0003-sibling-of-the-radar-integration.md)).
- [**Weather Station Card**](https://github.com/chriguschneider/weather-station-card)
  ([forum thread](https://community.home-assistant.io/t/1011385)): one chart
  with what was measured on the left and what is forecast on the right. This
  integration delivers both halves.

## Contributing

Issues and pull requests are welcome. [AGENTS.md](AGENTS.md) has the working
agreement, [docs/ogd.md](docs/ogd.md) the measured facts about the MeteoSwiss
files, and `ruff check custom_components tests` and `pytest -q` run the
checks. Corrections to the German, French and Italian texts from native
speakers are a good first contribution.

Much of the backlog is worked by Claude agents through GitHub Actions.
[docs/agent-automation.md](docs/agent-automation.md) explains how an issue gets
picked up, reviewed and merged.

## AI-assisted development

Built by Chrigu & Claude, a human and an LLM working together. The architecture
calls, the measurements of the MeteoSwiss data and the trade-offs are mine; a
good share of the typing, refactors and tests is
[Claude Code](https://claude.com/claude-code), on my machine and as unattended
agents on GitHub.

AI-assisted commits carry a `Co-Authored-By:` trailer, so the history stays
honest. The badge is there because being upfront about how software gets made
beats pretending otherwise.

If the integration earned a place in your Home Assistant,
[a coffee](https://buymeacoffee.com/chriguschneider) is a nice way to say
thanks. (Claude doesn't drink coffee. More for me.)

## Attribution & licence

Data: © [MeteoSwiss](https://www.meteoswiss.admin.ch), published under
[CC BY 4.0](https://opendatadocs.meteoswiss.ch/general/terms-of-use). Every
MeteoSwiss-fed entity carries the attribution *Source: MeteoSwiss*.
Snow-station sensors use data of the WSL Institute for Snow and Avalanche
Research SLF (IMIS network) and carry its attribution instead. An independent community
project, not affiliated with or endorsed by MeteoSwiss.

Code: MIT, see [LICENSE](LICENSE).
