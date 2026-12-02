"""Host statistics and Supervisor API helpers"""

import json
import logging
import os
import socket
import time
import urllib.error
import urllib.request
from dataclasses import dataclass

import psutil

log = logging.getLogger("system")

THERMAL_ZONE_PATH = "/sys/class/thermal/thermal_zone0/temp"
SUPERVISOR_URL = "http://supervisor"
HOST_INFO_TTL_S = 60
VERSIONS_TTL_S = 600


@dataclass
class Stats:
    hostname: str = "unknown"
    ip: str = "0.0.0.0"
    uptime_s: int = 0
    cpu: float = 0.0
    memory: float = 0.0
    disk: float = 0.0
    temperature: float = None
    load: float = 0.0
    memory_used: float = 0.0  # bytes
    memory_total: float = 0.0
    disk_used: float = 0.0
    disk_total: float = 0.0
    os_version: str = ""
    os_update: bool = False
    core_version: str = ""
    core_update: bool = False
    load5: float = 0.0
    load15: float = 0.0
    swap_used: float = 0.0
    swap_total: float = 0.0
    disk_free: float = 0.0
    iface: str = ""
    iface_type: str = ""
    gateway: str = ""


def supervisor_request(path, method="GET", timeout=5):
    """Call the Supervisor API; returns the `data` payload, or None on failure"""
    request = urllib.request.Request(
        f"{SUPERVISOR_URL}/{path}",
        method=method,
        headers={"Authorization": f"Bearer {os.getenv('SUPERVISOR_TOKEN', '')}"},
        data=b"" if method == "POST" else None,
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            body = response.read()
        return json.loads(body).get("data", {}) if body else {}
    except (urllib.error.URLError, OSError, ValueError) as err:
        log.warning("Supervisor API %s %s failed: %s", method, path, err)
        return None


def reboot_host():
    log.warning("Rebooting host through the Supervisor")
    return supervisor_request("host/reboot", "POST", timeout=30) is not None


def shutdown_host():
    log.warning("Shutting down host through the Supervisor")
    return supervisor_request("host/shutdown", "POST", timeout=30) is not None


def read_cpu_temperature(path=THERMAL_ZONE_PATH):
    """CPU temperature in Celsius, None when unreadable. sysfs thermal is not
    namespaced, so the container sees the host value."""
    try:
        with open(path, encoding="utf-8") as f:
            return int(f.read().strip()) / 1000.0
    except (OSError, ValueError):
        return None


def format_size(num_bytes):
    """Compact size in GB: '3.7G' below 10 GB, '58G' above"""
    gb = num_bytes / 1024 ** 3
    return f"{gb:.1f}G" if gb < 10 else f"{gb:.0f}G"


def format_uptime(seconds):
    days, rest = divmod(int(seconds), 86400)
    hours, rest = divmod(rest, 3600)
    minutes = rest // 60
    if days:
        return f"{days}d {hours}h"
    if hours:
        return f"{hours}h {minutes:02d}m"
    return f"{minutes}m"


def _primary_interface(network):
    """Primary interface that has an IPv4 address, as (ip, name, type, gateway)"""
    interfaces = (network or {}).get("interfaces", [])
    for iface in sorted(interfaces, key=lambda i: not i.get("primary", False)):
        ipv4 = iface.get("ipv4") or {}
        addresses = ipv4.get("address") or []
        if addresses:
            return addresses[0].split("/")[0], iface.get("interface", ""), iface.get("type", ""), ipv4.get("gateway") or ""
    return None


def _fallback_ip():
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.connect(("10.255.255.255", 1))
            return sock.getsockname()[0]
    except OSError:
        return "0.0.0.0"


class StatsCollector:
    def __init__(self):
        self._hostname = socket.gethostname()
        self._ip = None
        self._net = ("", "", "")
        self._host_info_at = 0.0
        self._versions = {}
        self._versions_at = None
        psutil.cpu_percent(interval=None)  # prime: the first call always returns 0

    def _refresh_host_info(self):
        if self._ip and time.monotonic() - self._host_info_at < HOST_INFO_TTL_S:
            return
        self._host_info_at = time.monotonic()
        host = supervisor_request("host/info")
        if host and host.get("hostname"):
            self._hostname = host["hostname"]
        primary = _primary_interface(supervisor_request("network/info"))
        if primary:
            self._ip, *self._net = primary
        else:
            self._ip = _fallback_ip()

    def _refresh_versions(self):
        if self._versions_at and time.monotonic() - self._versions_at < VERSIONS_TTL_S:
            return
        self._versions_at = time.monotonic()
        os_info = supervisor_request("os/info") or {}
        core_info = supervisor_request("core/info") or {}
        self._versions = {
            "os_version": os_info.get("version") or "",
            "os_update": bool(os_info.get("update_available")),
            "core_version": core_info.get("version") or "",
            "core_update": bool(core_info.get("update_available")),
        }

    def collect(self, with_versions=False):
        self._refresh_host_info()
        if with_versions:
            self._refresh_versions()
        try:
            disk = psutil.disk_usage("/data")
        except OSError:
            disk = None
        memory = psutil.virtual_memory()
        swap = psutil.swap_memory()
        load = os.getloadavg()
        iface, iface_type, gateway = self._net
        return Stats(
            hostname=self._hostname,
            ip=self._ip,
            uptime_s=int(time.time() - psutil.boot_time()),
            cpu=psutil.cpu_percent(interval=None),
            memory=memory.percent,
            disk=disk.percent if disk else 0.0,
            temperature=read_cpu_temperature(),
            load=load[0],
            load5=load[1],
            load15=load[2],
            swap_used=swap.used,
            swap_total=swap.total,
            disk_free=disk.free if disk else 0.0,
            iface=iface,
            iface_type=iface_type,
            gateway=gateway,
            memory_used=memory.total - memory.available,
            memory_total=memory.total,
            disk_used=disk.used if disk else 0.0,
            disk_total=disk.total if disk else 0.0,
            **self._versions,
        )
