# TODO

## Port qrCity to a TypeScript npm package (decided 2026-12-22, waiting on a test print)

Start once a printed city scans with a real phone. The test print is `jaydeaton.3mf`, made with:

```bash
uv run qrCity/qrcity.py https://jaydeaton.com --seed 3 -o jaydeaton.3mf
```

If it doesn't scan, fix the heights in the Python version first (`ALLEY`, `LEAN`, `MIDTOWN`, `SQUARES_PER_LANDMARK`), using the phone's distance, the light and the filament colors.

- Its own repo and name, since it isn't a Fusion macro.
- A library with a small CLI on top (`npx`), so a web page could use the same code later.
- `manifold-3d` is the JavaScript version of the geometry library.
- Seeds don't have to build the same cities as the Python version.
- `check.py` can stay in Python as a development tool.

## First runs in Fusion

`indentImage` and `splitBox` have only been checked outside Fusion.
