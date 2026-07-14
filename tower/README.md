# Tower scan tool

This small tool filters a CSV dataset of cell towers and produces a "tower dump" (JSON and optional CSV) containing towers within a given radius from a chosen center point.

Quick start

1. Prepare or download a cell tower CSV (columns: `lat`, `lon`, `mcc`, `mnc`, `lac`, `cid`, `radio`, `operator`). A sample `cells_sample.csv` is included.
2. Run the scanner from the `tower` folder:

```bash
cd tower
python3 tower_scan.py --center-lat 37.7749 --center-lon -122.4194 --radius 1500 \
  --cells-file cells_sample.csv --out-json nearby.json --out-csv nearby.csv
```

CLI wrapper

You can use `cli.py` for higher-level operations:

Dump by CID (find tower by identifiers and produce dump around it):

```bash
python3 cli.py dump-by-cid --mcc 310 --mnc 410 --cid 20001 --cells-file cells_sample.csv --out-json dump.json
```

Dump by coordinates:

```bash
python3 cli.py dump-by-coords --lat 37.7749 --lon -122.4194 --radius 1500 --cells-file cells_sample.csv --out-json dump.json
```

Match a connected Android device (requires `adb` and USB debugging):

```bash
python3 cli.py match-device --cells-file cells_sample.csv --out-json device_match.json
```

Generate a simple map viewer from a GeoJSON:

```bash
python3 cli.py map --geojson dump.geojson --out-html map.html
```

Outputs
- `nearby.json` — JSON dump with center metadata, count, and tower list.
- `nearby.csv` — optional CSV list of towers (if `--out-csv` provided).

Next steps
- If you want to use a public dataset, consider OpenCellID / Mozilla Location Service dumps or other operator-provided exports.
- For live scanning, see the notes in the project conversation about Android `CellInfo` or SDR tools (`gr-gsm`, `srsRAN`).

License: use responsibly. Check local laws before performing RF scanning.
