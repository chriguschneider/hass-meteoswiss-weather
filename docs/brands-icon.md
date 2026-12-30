# The integration brand icon

Home Assistant shows the default puzzle-piece icon for an integration
until brand images exist for its domain. Since HA 2026.3 a custom
integration can carry them itself: the brands proxy API serves a `brand/`
folder from inside the integration and prefers it over the
[`home-assistant/brands`](https://github.com/home-assistant/brands) CDN —
see the [Brands Proxy API announcement](https://developers.home-assistant.io/blog/2026/02/24/brands-proxy-api).
The legacy `custom_integrations/` route in the brands repository is closed.

```
custom_components/meteoswiss_weather/brand/
├── icon.png      # 256×256
└── icon@2x.png   # 512×512
```

## Decision

An **own icon from the maintainer's icon family** (maintainer decision,
2026-12-30): a rain cloud in front of the sun, on the blue ground every
integration and card of the family shares. The sibling radar integration
has its own drawing in the same style (ADR-0003, amendment of 2026-12-30).

It replaces the official MeteoSwiss app icon, which shipped up to v1.1.1.

## Source and regenerating

The source is [`docs/images/icon.svg`](images/icon.svg); the README shows
the same file. The rules of the family (grid, colours, line widths) are in
[repo-standard, `docs/icons.md`](https://github.com/chriguschneider/repo-standard/blob/master/docs/icons.md).

After a change to the drawing, render the two PNGs and commit them together
with it. It is not a build step.

```sh
rsvg-convert -w 256 -h 256 docs/images/icon.svg -o custom_components/meteoswiss_weather/brand/icon.png
rsvg-convert -w 512 -h 512 docs/images/icon.svg -o custom_components/meteoswiss_weather/brand/icon@2x.png
```

`tests/test_brands_icon.py` guards the shipped files (presence, PNG
header, dimensions) without Pillow or network access.
