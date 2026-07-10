#!/usr/bin/env python3
"""Wi-Fi device scanner for Android/iOS detection.

This tool scans the local network attached to the current host, discovers
reachable devices, resolves MAC and hostname information, and classifies likely
Android or Apple devices.

Use only on networks you own or have permission to scan.
"""

import argparse
import concurrent.futures
import ipaddress
import json
import re
import shutil
import socket
import subprocess
import sys
import time

APPLE_OUIS = {
    "00:03:93", "00:1B:63", "00:1C:B3", "00:1D:4F", "00:1E:C2", "00:1F:5B",
    "00:21:E9", "00:23:12", "00:25:00", "00:26:08", "00:30:65", "00:50:E4",
    "00:50:F2", "00:62:6B", "00:63:46", "00:81:F9", "00:83:00", "00:84:C0",
    "00:86:DD", "A4:5E:60", "AC:87:A3", "B8:27:EB", "F4:5C:89",
}

ANDROID_OUIS = {
    "18:4C:0A", "1C:6F:65", "24:A2:07", "28:76:5F", "34:54:6D", "4C:12:FB",
    "58:F7:0B", "5C:51:4F", "6C:7B:6D", "7C:05:0D", "84:14:68", "88:DB:8D",
    "90:B1:1C", "9C:7E:85", "B4:E6:2D", "D4:A2:52", "E8:D0:AC",
    "00:13:77", "00:16:6C", "00:25:86", "00:26:CB", "00:2A:FA", "00:2F:D5",
    "40:16:7E", "58:2F:20", "70:44:BD", "CC:2D:E0", "00:16:45", "00:25:9C",
}

IOS_KEYWORDS = [
    "iphone", "ipad", "ipod", "ios", "applewatch", "airpods", "apple tv",
    "appletv",
]
ANDROID_KEYWORDS = [
    "android", "pixel", "galaxy", "oneplus", "moto", "redmi", "xiaomi",
    "oppo", "realme", "vivo", "huawei", "poco", "nokia", "lenovo",
    "asus", "sony", "htc", "zte", "blackberry", "samsung",
]

ANDROID_VENDOR_KEYWORDS = {
    "SAMSUNG", "HUAWEI", "XIAOMI", "LG", "ONEPLUS", "GOOGLE", "MOTOROLA",
    "LENOVO", "ZTE", "OPPO", "VIVO", "NOKIA", "REALME", "ASUS",
    "HTC", "PIXEL", "MOTOROLA", "ZENFONE", "REDMI", "XIAOMI",
    "MEIZU", "SONY", "TCL", "BLACKBERRY",
}

DEVICE_TYPE_APPLE = {"iOS", "Apple"}


def run_command(command, capture_output=True, text=True, timeout=10, check=False):
    try:
        result = subprocess.run(
            command,
            stdout=subprocess.PIPE if capture_output else None,
            stderr=subprocess.PIPE if capture_output else None,
            text=text,
            timeout=timeout,
            check=check,
        )
        return result.stdout.strip() if capture_output else ""
    except (OSError, subprocess.CalledProcessError, subprocess.TimeoutExpired):
        return ""


def normalize_mac(mac):
    mac = mac.strip().upper().replace("-", ":")
    parts = [p.zfill(2) for p in re.split(r"[:\-]", mac) if p]
    return ":".join(parts) if len(parts) >= 3 else mac


def mac_prefix(mac):
    normalized = normalize_mac(mac)
    parts = normalized.split(":")
    return ":".join(parts[:3]) if len(parts) >= 3 else ""


def is_command_available(name):
    return shutil.which(name) is not None


def get_default_network():
    route = run_command(["ip", "route", "get", "8.8.8.8"])
    if not route:
        return None, None, None

    dev_match = re.search(r"dev\s+(\S+)", route)
    src_match = re.search(r"src\s+(\S+)", route)
    if not dev_match or not src_match:
        return None, None, None

    iface = dev_match.group(1)
    local_ip = src_match.group(1)
    addr_show = run_command(["ip", "-o", "-f", "inet", "addr", "show", iface])
    if not addr_show:
        return iface, local_ip, None

    inet_match = re.search(r"inet\s+(\S+)", addr_show)
    return iface, local_ip, inet_match.group(1) if inet_match else None


def parse_arp_table():
    arp_entries = {}
    output = run_command(["ip", "neigh", "show"])
    if not output:
        output = run_command(["arp", "-n"])

    for line in output.splitlines():
        line = line.strip()
        if not line:
            continue

        parts = line.split()
        if len(parts) >= 5 and parts[0].count(".") == 3 and "lladdr" in parts:
            try:
                ip = parts[0]
                mac = parts[4]
                if mac != "00:00:00:00:00:00":
                    arp_entries[ip] = normalize_mac(mac)
            except IndexError:
                continue
            continue

        match = re.search(r"\(([^)]+)\).*? at ([0-9A-Fa-f:]{17})", line)
        if match:
            arp_entries[match.group(1)] = normalize_mac(match.group(2))

    return arp_entries


def parse_arp_scan(network):
    if not is_command_available("arp-scan"):
        return []

    output = run_command(["arp-scan", "--localnet", "--retry=2"])
    if not output:
        output = run_command(["arp-scan", str(network)])

    devices = []
    for line in output.splitlines():
        match = re.match(r"^([0-9\.]+)\s+([0-9A-Fa-f:]{17})\s+(.+)$", line)
        if match:
            devices.append({
                "ip": match.group(1),
                "mac": normalize_mac(match.group(2)),
                "vendor": match.group(3).strip(),
                "source": "arp-scan",
            })
    return devices


def parse_nmap(network):
    if not is_command_available("nmap"):
        return []

    output = run_command(["nmap", "-sn", "-n", str(network)])
    devices = []
    current = {}

    for line in output.splitlines():
        line = line.strip()
        if not line:
            continue

        report = re.match(r"Nmap scan report for (.+)", line)
        if report:
            if current:
                devices.append(current)
            host = report.group(1)
            if "(" in host and host.endswith(")"):
                name, ip = host.rsplit("(", 1)
                current = {"ip": ip[:-1].strip(), "hostname": name.strip(), "source": "nmap"}
            else:
                current = {"ip": host, "hostname": "", "source": "nmap"}
            continue

        mac_line = re.match(r"MAC Address: ([0-9A-Fa-f:]{17}) \((.+)\)", line)
        if mac_line and current:
            current["mac"] = normalize_mac(mac_line.group(1))
            current["vendor"] = mac_line.group(2).strip()

    if current:
        devices.append(current)
    return devices


def scan_with_ping(network, workers=80, timeout=1):
    ping_cmd = shutil.which("ping")
    if not ping_cmd:
        return []

    ips = list(network.hosts())
    alive = []

    def ping(ip):
        try:
            result = subprocess.run(
                [ping_cmd, "-c", "1", "-W", str(timeout), str(ip)],
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            return str(ip) if result.returncode == 0 else None
        except OSError:
            return None

    with concurrent.futures.ThreadPoolExecutor(max_workers=min(workers, len(ips) or 1)) as executor:
        futures = [executor.submit(ping, ip) for ip in ips]
        for future in concurrent.futures.as_completed(futures):
            ip = future.result()
            if ip:
                alive.append(ip)

    return alive


def parse_avahi():
    if not is_command_available("avahi-browse"):
        return {}

    output = run_command(["avahi-browse", "-a", "-t"])
    mdns = {}
    for line in output.splitlines():
        line = line.strip()
        if not line or line.startswith("=") or line.startswith("*"):
            continue
        parts = line.split()
        if len(parts) >= 6 and parts[2] == "IPv4":
            ip = parts[3]
            name = parts[4].replace("\\040", " ")
            mdns.setdefault(ip, []).append(name)
    return mdns


def guess_device_type(name, vendor, mac):
    name_lower = (name or "").lower()
    vendor_upper = (vendor or "").upper()
    prefix = mac_prefix(mac)

    if any(keyword in name_lower for keyword in IOS_KEYWORDS):
        return "iOS"
    if any(keyword in name_lower for keyword in ANDROID_KEYWORDS):
        return "Android"

    if prefix in APPLE_OUIS:
        return "Apple"
    if prefix in ANDROID_OUIS:
        return "Android"

    if any(keyword in vendor_upper for keyword in ["APPLE", "IPHONE", "IPAD", "MAC", "AIRPODS", "AIRPOD"]):
        return "Apple"
    if any(keyword in vendor_upper for keyword in ANDROID_VENDOR_KEYWORDS):
        return "Android"

    if any(keyword in name_lower for keyword in ["apple", "ios", "iphone", "ipad"]):
        return "iOS"
    if any(keyword in name_lower for keyword in ["android", "pixel", "galaxy", "oneplus", "redmi", "mi", "moto", "huawei", "xiaomi", "oppo", "vivo", "lenovo", "nokia", "asus", "htc", "blackberry"]):
        return "Android"

    if "GOOGLE" in vendor_upper and "LLC" in vendor_upper:
        return "Android"

    return "Unknown"


def merge_devices(records):
    merged = {}
    for record in records:
        ip = record.get("ip")
        if not ip:
            continue

        existing = merged.get(ip, {
            "ip": ip,
            "hostname": "",
            "mac": "",
            "vendor": "",
            "mdns": [],
            "sources": [],
        })

        if record.get("hostname"):
            existing["hostname"] = record["hostname"]
        if record.get("mac"):
            existing["mac"] = normalize_mac(record["mac"])
        if record.get("vendor"):
            existing["vendor"] = record["vendor"]
        if record.get("mdns"):
            existing["mdns"].extend(record["mdns"])
        existing["sources"] = sorted(set(existing["sources"] + [record.get("source", "unknown")]))
        merged[ip] = existing

    devices = []
    for device in merged.values():
        device["mdns"] = sorted(set(device["mdns"]))
        device["name"] = device["hostname"] or (device["mdns"][0] if device["mdns"] else device["ip"])
        device["type"] = guess_device_type(device["name"], device["vendor"], device["mac"])
        devices.append(device)
    return sorted(devices, key=lambda d: d["ip"])


def discover_devices(network, workers, timeout):
    records = []

    records.extend(parse_arp_scan(network))
    records.extend(parse_nmap(network))

    arp_table = parse_arp_table()
    for ip, mac in arp_table.items():
        records.append({"ip": ip, "mac": mac, "source": "arp"})

    mdns = parse_avahi()
    for ip, names in mdns.items():
        records.append({"ip": ip, "mdns": names, "source": "avahi"})

    if not records:
        hosts = scan_with_ping(network, workers=workers, timeout=timeout)
        for ip in hosts:
            records.append({"ip": ip, "source": "ping"})

    return merge_devices(records)


def format_device(device):
    return (
        f"{device['name']} ({device['ip']})\n"
        f"      Hostname: {device['hostname'] or 'unknown'}\n"
        f"      MAC: {device['mac'] or 'unknown'}\n"
        f"      Vendor: {device['vendor'] or 'unknown'}\n"
        f"      Type: {device['type']}\n"
        f"      mDNS: {', '.join(device['mdns']) or 'none'}\n"
        f"      Sources: {', '.join(device['sources'])}"
    )


def main():
    parser = argparse.ArgumentParser(description="Scan the local Wi-Fi network and report Android/iOS devices.")
    parser.add_argument("--network", help="CIDR range to scan, for example 192.168.1.0/24")
    parser.add_argument("--workers", type=int, default=80, help="Parallel ping workers.")
    parser.add_argument("--timeout", type=int, default=1, help="Ping timeout in seconds.")
    parser.add_argument("--json", action="store_true", help="Output results as JSON.")
    args = parser.parse_args()

    iface, local_ip, network_cidr = get_default_network()
    if args.network:
        network_cidr = args.network
    if not iface or not local_ip or not network_cidr:
        print("Unable to determine the active local network. Make sure this device is connected to Wi-Fi or Ethernet.")
        sys.exit(1)

    try:
        network = ipaddress.ip_network(network_cidr, strict=False)
    except ValueError:
        print(f"Invalid network CIDR: {network_cidr}")
        sys.exit(1)

    print(f"Scanning {network} on interface {iface} (local IP {local_ip})...")
    start_time = time.time()
    devices = discover_devices(network, args.workers, args.timeout)
    elapsed = time.time() - start_time

    ios_devices = [d for d in devices if d["type"] in DEVICE_TYPE_APPLE]
    android_devices = [d for d in devices if d["type"] == "Android"]

    if args.json:
        print(json.dumps({
            "network": str(network),
            "interface": iface,
            "local_ip": local_ip,
            "scan_time_seconds": round(elapsed, 2),
            "counts": {
                "android": len(android_devices),
                "ios": len(ios_devices),
                "total": len(devices),
            },
            "devices": devices,
        }, indent=2))
        return

    print()
    print(f"Found {len(ios_devices)} iOS/Apple devices and {len(android_devices)} Android devices.")
    print(f"Total discovered hosts: {len(devices)}")
    print()

    if ios_devices:
        print("iOS / Apple devices:")
        for device in ios_devices:
            print(format_device(device))
            print()
    else:
        print("No iOS/Apple devices detected.")

    if android_devices:
        print("Android devices:")
        for device in android_devices:
            print(format_device(device))
            print()
    else:
        print("No Android devices detected.")

    print(f"Scan completed in {round(elapsed, 2)} seconds.")


if __name__ == "__main__":
    main()
