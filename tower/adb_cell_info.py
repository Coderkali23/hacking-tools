#!/usr/bin/env python3
"""
adb_cell_info.py

Query a connected Android device via ADB for its current serving cell info,
parse MCC/MNC/LAC/CID and attempt to match against a local cells CSV.

Usage:
  python3 adb_cell_info.py --cells-file cells_sample.csv

Requirements:
  - `adb` must be installed and a device connected with USB debugging enabled.

This script is intended for use with your own device only. Do not attempt to
track or identify other people's devices.
"""

import subprocess
import re
import argparse
import sys
from typing import Optional

from tower_scan import read_cells

def run_adb(cmd: str) -> str:
    full = ['adb'] + cmd.split()
    out = ''
    try:
        out = subprocess.check_output(full, stderr=subprocess.DEVNULL, text=True, timeout=10)
    except subprocess.CalledProcessError:
        out = ''
    except FileNotFoundError:
        raise RuntimeError('adb not installed or not in PATH')
    return out

def find_device() -> bool:
    out = run_adb('devices')
    # lines with device serial and 'device'
    lines = [l for l in out.splitlines() if l.strip() and not l.startswith('List of devices')]
    for l in lines:
        if '\tdevice' in l:
            return True
    return False

def get_dumpsys() -> str:
    # try a couple of dumpsys targets; output varies by Android version
    for target in ('telephony.registry', 'telephony', 'phone'):
        out = run_adb(f'shell dumpsys {target}')
        if out and ('CellIdentity' in out or 'mMcc' in out or 'mCid' in out or 'CellInfo' in out):
            return out
    return ''

def parse_cellinfo(dumpsys_out: str) -> Optional[dict]:
    # look for patterns like mMcc=310, mMnc=410, mLac=1001, mCid=20001
    patterns = {
        'mcc': re.compile(r'mMcc\s*=\s*(\d{1,4})'),
        'mnc': re.compile(r'mMnc\s*=\s*(\d{1,4})'),
        'lac': re.compile(r'mLac\s*=\s*(\d+)'),
        'cid': re.compile(r'mCid\s*=\s*(\d+)'),
    }
    res = {}
    for k,pat in patterns.items():
        m = pat.search(dumpsys_out)
        if m:
            res[k] = m.group(1)

    # also try alternative keys (lac=, cid=)
    if 'lac' not in res:
        m = re.search(r'\blac\s*=\s*(\d+)\b', dumpsys_out, re.IGNORECASE)
        if m: res['lac'] = m.group(1)
    if 'cid' not in res:
        m = re.search(r'\bcid\s*=\s*(\d+)\b', dumpsys_out, re.IGNORECASE)
        if m: res['cid'] = m.group(1)

    if 'mcc' not in res or 'mnc' not in res or 'cid' not in res:
        # sometimes cell identity blocks look like CellIdentityGsm:{ mMcc=310, mMnc=410, mLac=1001, mCid=20001 }
        m = re.search(r'CellIdentity\w*\s*[:{][^}]*', dumpsys_out)
        if m:
            block = m.group(0)
            for k,pat in patterns.items():
                mm = pat.search(block)
                if mm:
                    res[k] = mm.group(1)

    if 'mcc' in res and 'mnc' in res and 'cid' in res:
        return {'mcc': res.get('mcc'), 'mnc': res.get('mnc'), 'lac': res.get('lac'), 'cid': res.get('cid')}
    return None


def get_serving_cell() -> dict:
    """Return serving cell info dict by querying a connected device.

    Raises RuntimeError on failure.
    """
    if not find_device():
        raise RuntimeError('No adb device found. Ensure USB debugging is enabled and device is connected.')

    dumpsys_out = get_dumpsys()
    if not dumpsys_out:
        raise RuntimeError('Unable to get telephony dumpsys output from device.')

    info = parse_cellinfo(dumpsys_out)
    if not info:
        raise RuntimeError('Could not parse serving cell info from device output.')
    return info


def match_serving_cell(cells_file: str):
    """Return (info, matches) where matches is a list of towers from cells_file."""
    info = get_serving_cell()
    matches = []
    for c in read_cells(cells_file):
        if c.get('mcc') == info['mcc'] and c.get('mnc') == info['mnc'] and str(c.get('cid')) == str(info['cid']):
            matches.append(c)
    return info, matches

def find_towers(cells_file: str, mcc: str, mnc: str, cid: str):
    matches = []
    for c in read_cells(cells_file):
        if c.get('mcc') == mcc and c.get('mnc') == mnc and str(c.get('cid')) == str(cid):
            matches.append(c)
    return matches

def main():
    p = argparse.ArgumentParser(description='Query connected Android device for serving cell')
    p.add_argument('--cells-file', default='cells.csv')
    args = p.parse_args()
    try:
        info, matches = match_serving_cell(args.cells_file)
    except RuntimeError as e:
        print(str(e))
        sys.exit(1)

    print('Serving cell from device:')
    print(f"  MCC: {info.get('mcc')}, MNC: {info.get('mnc')}, LAC: {info.get('lac')}, CID: {info.get('cid')}")
    if matches:
        print(f'Found {len(matches)} matching tower(s) in {args.cells_file}:')
        for t in matches:
            print(f"  {t.get('operator') or ''} {t.get('radio') or ''} at {t['lat']},{t['lon']} (distance unknown)")
    else:
        print('No exact matches found in local dataset for this CID. You can:')
        print(' - Update your `cells.csv` dataset, or')
        print(' - Provide a center lat/lon to search nearby towers using `tower_scan.py`')


if __name__ == '__main__':
    main()
