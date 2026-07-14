#!/usr/bin/env python3
"""Inspect a MAC address and return useful network details."""

from __future__ import annotations

import argparse
import json
import re
import socket
import subprocess
import urllib.parse
import urllib.request
from typing import Any, Dict, List, Optional

COMMON_OUI_VENDORS = {
    "00:00:0C": "Cisco Systems",
    "00:0A:95": "Cisco Systems",
    "00:0C:29": "VMware, Inc.",
    "00:15:5D": "Microsoft Corporation",
    "00:16:3E": "Cisco Systems",
    "00:1A:8C": "Apple, Inc.",
    "00:1B:63": "Apple, Inc.",
    "00:1C:42": "Apple, Inc.",
    "00:1D:D8": "Intel Corporation",
    "00:50:56": "VMware, Inc.",
    "08:00:27": "Oracle VirtualBox",
    "3C:97:0E": "Samsung Electronics",
    "F0:2F:74": "Samsung Electronics",
}


def normalize_mac(mac: str) -> str:
    """Normalize a MAC address to the standard colon-separated lowercase form."""
    if not isinstance(mac, str) or not mac.strip():
        raise ValueError("A MAC address is required")

    cleaned = re.sub(r"[^0-9a-fA-F]", "", mac)
    if len(cleaned) != 12:
        raise ValueError("MAC address must contain exactly 12 hexadecimal characters")

    return ":".join(cleaned[i : i + 2].lower() for i in range(0, 12, 2))


def _lookup_vendor_online(mac: str) -> Optional[str]:
    try:
        request = urllib.request.Request(
            f"https://api.macvendors.com/{urllib.parse.quote(mac)}",
            headers={"User-Agent": "Mozilla/5.0"},
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            vendor = response.read().decode("utf-8", errors="ignore").strip()
            if vendor and vendor.lower() != "not found":
                return vendor
    except Exception:
        return None

    return None


def lookup_vendor(oui: str, mac: str) -> Optional[str]:
    """Resolve a vendor using a compact built-in table, then online lookup if needed."""
    vendor = COMMON_OUI_VENDORS.get(oui.lower())
    if vendor:
        return vendor

    return _lookup_vendor_online(mac)


def parse_neighbor_entries(output: str) -> List[Dict[str, str]]:
    """Extract IP/MAC pairs from local neighbor outputs such as ip neigh or arp -n."""
    entries: List[Dict[str, str]] = []
    for line in output.splitlines():
        line = line.strip()
        if not line or line.startswith("Address") or line.startswith("IP"):
            continue

        ip_match = re.search(r"(?P<ip>\d{1,3}(?:\.\d{1,3}){3})", line)
        mac_match = re.search(r"(?P<mac>[0-9A-Fa-f]{2}(?::[0-9A-Fa-f]{2}){5}|[0-9A-Fa-f]{12})", line)
        if not ip_match or not mac_match:
            continue

        entries.append({
            "ip": ip_match.group("ip"),
            "mac": normalize_mac(mac_match.group("mac")),
        })

    return entries


def _get_neighbor_output() -> List[str]:
    commands = (["ip", "neigh"], ["arp", "-n"], ["arp", "-a"])
    outputs: List[str] = []
    for command in commands:
        try:
            completed = subprocess.run(command, capture_output=True, text=True, timeout=5, check=False)
        except (FileNotFoundError, subprocess.TimeoutExpired):
            continue
        if completed.returncode == 0 and completed.stdout.strip():
            outputs.append(completed.stdout)
    return outputs


def resolve_local_device(mac: str) -> Dict[str, Optional[str]]:
    """Try to find a local IP and hostname for a MAC address from neighbor data."""
    normalized = normalize_mac(mac)
    for output in _get_neighbor_output():
        for entry in parse_neighbor_entries(output):
            if entry["mac"] == normalized:
                device_name: Optional[str] = None
                try:
                    device_name = socket.gethostbyaddr(entry["ip"])[0]
                except OSError:
                    device_name = None
                return {"device_ip": entry["ip"], "device_name": device_name}

    return {"device_ip": None, "device_name": None}


def analyze_mac(mac: str) -> Dict[str, Any]:
    """Return a structured summary for the provided MAC address."""
    normalized = normalize_mac(mac)
    bytes_ = normalized.split(":")
    first_octet = int(bytes_[0], 16)

    oui = ":".join(bytes_[:3])
    vendor = lookup_vendor(oui, normalized) or "Unknown"
    local_device = resolve_local_device(normalized)

    return {
        "original_mac": mac,
        "normalized_mac": normalized,
        "oui": oui,
        "vendor": vendor,
        "bytes": bytes_,
        "first_octet_hex": bytes_[0],
        "is_multicast": bool(first_octet & 0x01),
        "is_unicast": not bool(first_octet & 0x01),
        "is_locally_administered": bool(first_octet & 0x02),
        "is_universal": not bool(first_octet & 0x02),
        "mac_type": "multicast" if first_octet & 0x01 else "unicast",
        "address_scope": "locally administered" if first_octet & 0x02 else "universally administered",
        "device_ip": local_device["device_ip"],
        "device_name": local_device["device_name"],
    }


def render_text(details: Dict[str, Any]) -> str:
    lines = [
        f"Original MAC: {details['original_mac']}",
        f"Normalized MAC: {details['normalized_mac']}",
        f"OUI: {details['oui']}",
        f"Vendor: {details['vendor']}",
        f"Bytes: {' '.join(details['bytes'])}",
        f"Type: {details['mac_type']}",
        f"Scope: {details['address_scope']}",
        f"Multicast: {details['is_multicast']}",
        f"Locally administered: {details['is_locally_administered']}",
        f"Device IP: {details.get('device_ip') or 'Not found'}",
        f"Device name: {details.get('device_name') or 'Not found'}",
    ]
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description="Inspect a MAC address")
    parser.add_argument("mac", help="MAC address to inspect")
    parser.add_argument("--json", action="store_true", help="Print results as JSON")
    args = parser.parse_args()

    try:
        details = analyze_mac(args.mac)
    except ValueError as exc:
        parser.error(str(exc))
        return

    if args.json:
        print(json.dumps(details, indent=2))
    else:
        print(render_text(details))


if __name__ == "__main__":
    main()
