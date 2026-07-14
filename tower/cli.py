#!/usr/bin/env python3
"""
Simple CLI glue for tower tools.

Commands:
  dump-by-cid   --mcc M --mnc N --cid C [--radius R] --cells-file FILE --out-json OUT
  dump-by-coords --lat LAT --lon LON --radius R --cells-file FILE --out-json OUT
  match-device  --cells-file FILE --out-json OUT
  map           --geojson FILE --out-html OUT
"""

import argparse
import json
import os
from tower_scan import filter_cells, read_cells, find_tower_by_identifiers, export_geojson
import adb_cell_info

def dump_by_cid(args):
    matches = find_tower_by_identifiers(args.cells_file, args.mcc, args.mnc, args.cid)
    if not matches:
        print('No exact tower found with given identifiers.')
        return
    # use first match as center
    center = {'lat': matches[0]['lat'], 'lon': matches[0]['lon'], 'radius_m': args.radius}
    cells = read_cells(args.cells_file)
    nearby = filter_cells(center['lat'], center['lon'], args.radius, cells)
    export_geojson(args.out_json.replace('.json','.geojson'), center, nearby)
    with open(args.out_json, 'w', encoding='utf-8') as f:
        json.dump({'center': center, 'count': len(nearby), 'towers': nearby}, f, indent=2, ensure_ascii=False)
    print(f'Wrote dump for tower CID {args.cid} to {args.out_json}')

def dump_by_coords(args):
    center = {'lat': args.lat, 'lon': args.lon, 'radius_m': args.radius}
    cells = read_cells(args.cells_file)
    nearby = filter_cells(args.lat, args.lon, args.radius, cells)
    export_geojson(args.out_json.replace('.json','.geojson'), center, nearby)
    with open(args.out_json, 'w', encoding='utf-8') as f:
        json.dump({'center': center, 'count': len(nearby), 'towers': nearby}, f, indent=2, ensure_ascii=False)
    print(f'Wrote dump around coords to {args.out_json}')

def match_device(args):
    try:
        info, matches = adb_cell_info.match_serving_cell(args.cells_file)
    except Exception as e:
        print('Error:', e)
        return
    center = {'lat': None, 'lon': None, 'radius_m': 0}
    if matches:
        center = {'lat': matches[0]['lat'], 'lon': matches[0]['lon'], 'radius_m': args.radius}
    out = {'serving_cell': info, 'matches': matches, 'center': center}
    with open(args.out_json, 'w', encoding='utf-8') as f:
        json.dump(out, f, indent=2, ensure_ascii=False)
    print(f'Wrote device match result to {args.out_json}')

def generate_map(args):
    # produce a simple HTML that loads the geojson
    template_path = os.path.join(os.path.dirname(__file__), 'map_template.html')
    if not os.path.exists(template_path):
        print('map_template.html missing in tower folder')
        return
    with open(template_path, 'r', encoding='utf-8') as t:
        tmpl = t.read()
    # copy geojson to same dir as HTML
    html_out = args.out_html
    geojson_src = args.geojson
    geo_dest = os.path.splitext(html_out)[0] + '.geojson'
    with open(geojson_src, 'r', encoding='utf-8') as gsrc, open(geo_dest, 'w', encoding='utf-8') as gd:
        gd.write(gsrc.read())
    content = tmpl.replace('GEOJSON_FILE', os.path.basename(geo_dest))
    with open(html_out, 'w', encoding='utf-8') as out:
        out.write(content)
    print(f'Wrote map viewer to {html_out} (loads {geo_dest})')

def main():
    p = argparse.ArgumentParser(description='Tower tool CLI')
    sub = p.add_subparsers(dest='cmd')

    a = sub.add_parser('dump-by-cid')
    a.add_argument('--mcc', required=True)
    a.add_argument('--mnc', required=True)
    a.add_argument('--cid', required=True)
    a.add_argument('--radius', type=float, default=1500)
    a.add_argument('--cells-file', default='cells_sample.csv')
    a.add_argument('--out-json', default='tower_dump.json')

    b = sub.add_parser('dump-by-coords')
    b.add_argument('--lat', type=float, required=True)
    b.add_argument('--lon', type=float, required=True)
    b.add_argument('--radius', type=float, default=1500)
    b.add_argument('--cells-file', default='cells_sample.csv')
    b.add_argument('--out-json', default='tower_dump.json')

    c = sub.add_parser('match-device')
    c.add_argument('--cells-file', default='cells_sample.csv')
    c.add_argument('--out-json', default='device_match.json')
    c.add_argument('--radius', type=float, default=1500)

    m = sub.add_parser('map')
    m.add_argument('--geojson', required=True)
    m.add_argument('--out-html', default='map.html')

    args = p.parse_args()
    if args.cmd == 'dump-by-cid':
        dump_by_cid(args)
    elif args.cmd == 'dump-by-coords':
        dump_by_coords(args)
    elif args.cmd == 'match-device':
        match_device(args)
    elif args.cmd == 'map':
        generate_map(args)
    else:
        p.print_help()

if __name__ == '__main__':
    main()
