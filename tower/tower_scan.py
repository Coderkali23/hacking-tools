#!/usr/bin/env python3
"""
tower_scan.py

Filter cell towers from a CSV dataset by radius around a chosen center and
export a tower dump as JSON or CSV.

Usage:
  python3 tower_scan.py --center-lat 12.34 --center-lon 56.78 --radius 1500 \
    --cells-file cells_sample.csv --out-json nearby.json

CSV input should contain header columns: lat, lon, mcc, mnc, lac, cid, radio, operator
Columns are case-insensitive and a few common alternatives are supported.
"""

import csv
import json
import math
import argparse
from typing import Iterator, Dict, Any

def haversine(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    R = 6371000.0
    phi1, phi2 = math.radians(lat1), math.radians(lat2)
    dphi = math.radians(lat2 - lat1)
    dlambda = math.radians(lon2 - lon1)
    a = math.sin(dphi/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(dlambda/2)**2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))

def read_cells(path: str) -> Iterator[Dict[str, Any]]:
    with open(path, newline='', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for r in reader:
            # try common field names
            lat_keys = ('lat','latitude','LAT','Latitude')
            lon_keys = ('lon','longitude','LON','Longitude')
            def find(keys):
                for k in keys:
                    if k in r and r[k] not in (None, ''):
                        return r[k]
                return None
            lat_v = find(lat_keys)
            lon_v = find(lon_keys)
            if lat_v is None or lon_v is None:
                continue
            try:
                lat = float(lat_v)
                lon = float(lon_v)
            except ValueError:
                continue
            yield {
                'lat': lat,
                'lon': lon,
                'mcc': r.get('mcc') or r.get('MCC') or r.get('Mcc'),
                'mnc': r.get('mnc') or r.get('MNC') or r.get('Mnc'),
                'lac': r.get('lac') or r.get('LAC') or r.get('Lac'),
                'cid': r.get('cid') or r.get('cellid') or r.get('CELLID') or r.get('CID'),
                'radio': r.get('radio') or r.get('radio_type') or r.get('Radio'),
                'operator': r.get('operator') or r.get('brand') or r.get('source') or r.get('Operator'),
            }

def filter_cells(center_lat: float, center_lon: float, radius_m: float, cells_iter: Iterator[Dict[str,Any]]):
    out = []
    for c in cells_iter:
        d = haversine(center_lat, center_lon, c['lat'], c['lon'])
        if d <= radius_m:
            c['distance_m'] = round(d, 1)
            out.append(c)
    out.sort(key=lambda x: x['distance_m'])
    return out

def write_json(path: str, center: Dict[str,float], towers, count: int):
    payload = {'center': center, 'count': count, 'towers': towers}
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(payload, f, indent=2, ensure_ascii=False)

def write_csv(path: str, towers):
    if not towers:
        with open(path, 'w', newline='', encoding='utf-8') as f:
            f.write('')
        return
    fieldnames = list(towers[0].keys())
    with open(path, 'w', newline='', encoding='utf-8') as f:
        w = csv.DictWriter(f, fieldnames=fieldnames)
        w.writeheader()
        for t in towers:
            w.writerow(t)

def find_tower_by_identifiers(cells_file: str, mcc: str, mnc: str, cid: str):
    """Return matching towers for given MCC/MNC/CID from a cells file."""
    matches = []
    for c in read_cells(cells_file):
        if c.get('mcc') == str(mcc) and c.get('mnc') == str(mnc) and str(c.get('cid')) == str(cid):
            matches.append(c)
    return matches

def to_geojson_feature(t: Dict[str, Any]):
    return {
        'type': 'Feature',
        'geometry': {'type': 'Point', 'coordinates': [t['lon'], t['lat']]},
        'properties': {k: v for k, v in t.items() if k not in ('lat','lon')}
    }

def export_geojson(path: str, center: Dict[str,float], towers):
    feature_collection = {
        'type': 'FeatureCollection',
        'features': [to_geojson_feature(t) for t in towers],
        'properties': {'center': center}
    }
    with open(path, 'w', encoding='utf-8') as f:
        json.dump(feature_collection, f, indent=2, ensure_ascii=False)

def main():
    p = argparse.ArgumentParser(description='Filter cell towers within radius')
    p.add_argument('--center-lat', type=float, required=True)
    p.add_argument('--center-lon', type=float, required=True)
    p.add_argument('--radius', type=float, default=1500.0, help='meters')
    p.add_argument('--cells-file', default='cells.csv')
    p.add_argument('--out-json', default='tower_dump.json')
    p.add_argument('--out-csv', default=None, help='Optional CSV output file')
    args = p.parse_args()

    cells = read_cells(args.cells_file)
    nearby = filter_cells(args.center_lat, args.center_lon, args.radius, cells)
    center = {'lat': args.center_lat, 'lon': args.center_lon, 'radius_m': args.radius}
    write_json(args.out_json, center, nearby, len(nearby))
    if args.out_csv:
        write_csv(args.out_csv, nearby)
    print(f"Wrote {len(nearby)} towers to {args.out_json}" + (f" and {args.out_csv}" if args.out_csv else ""))

if __name__ == '__main__':
    main()
