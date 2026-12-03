"""Software-defined radios: find them, give each one a job, keep them receive-only.

BlueWatch can drive several SDRs at once, each with its own role:

- ``rtl433``     rtl_433 on the frequencies set in Config (the classic setup)
- ``rtl433-868`` rtl_433 parked on 868 MHz (meters, alarms, Z-Wave), so the
                 other radio does not have to hop between 433 and 868
- ``rtl433-315`` rtl_433 parked on 315 MHz (remotes and tyre sensors in the
                 Americas and Asia)
- ``rtl433-915`` rtl_433 parked on the 902-928 MHz band (sensors and meters
                 in the Americas and Australia)
- ``spectrum``   steps across a wide range and feeds the waterfall on the
                 Spectrum page (spectrum.py)
- ``off``

RTL-SDR dongles are opened by rtl_433 directly. Every other radio goes
through SoapySDR, which rtl_433 supports when built with it: a HackRF
(``driver=hackrf``), an SDRplay RSP (``driver=sdrplay``, needs the SDRplay
API service and the SoapySDRPlay3 module), an Airspy R2/Mini
(``driver=airspy``), a LimeSDR (``driver=lime``), a bladeRF
(``driver=bladerf``) and an ADALM-Pluto (``driver=plutosdr``).

Radios are found in Linux sysfs, or on macOS in the I/O Registry (``ioreg``).

**Receive only, by construction.** Every SDR process BlueWatch starts goes
through ``rx_command()``, which only accepts the receive tools listed in
``RX_ONLY_TOOLS`` (rtl_433 and the sweep tools rtl_power, hackrf_sweep and
soapy_power, which only measure power). ``hackrf_transfer`` (the HackRF tool that can transmit) is
not one of them, and there is no other code path that starts a process for
an SDR. Replies on Meshtastic/MeshCore, if they ever come, go through the
operator's own mesh node, never through an SDR.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import os
import plistlib
import shutil
import subprocess
import sys
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)

RX_ONLY_TOOLS = frozenset({"rtl_433", "hackrf_info", "rtl_power", "hackrf_sweep", "soapy_power"})
# Tools that can transmit. Never started, whatever a setting says.
TX_CAPABLE_TOOLS = frozenset({"hackrf_transfer", "hackrf_cpldjtag", "hackrf_spiflash", "rtl_tcp", "osmocom_siggen"})

ROLES = ("rtl433", "rtl433-868", "rtl433-315", "rtl433-915", "spectrum", "off")
ROLE_LABELS = {
    "rtl433": "rtl_433 (frequencies from Config)",
    "rtl433-868": "rtl_433 on 868 MHz",
    "rtl433-315": "rtl_433 on 315 MHz",
    "rtl433-915": "rtl_433 on 915 MHz",
    "spectrum": "Spectrum sweep (waterfall)",
    "off": "Off",
}
FREQS_868 = ["868.3M", "868.95M"]
# Roles that park a radio on fixed frequencies (the Config list is not used).
FIXED_ROLE_FREQS = {
    "rtl433-868": FREQS_868,
    "rtl433-315": ["315M"],
    "rtl433-915": ["915M", "912.6M"],
}

# USB vendor:product -> kind
USB_IDS = {
    ("0bda", "2838"): "rtl", ("0bda", "2832"): "rtl",
    ("1d50", "6089"): "hackrf", ("1d50", "604b"): "hackrf", ("1d50", "cc15"): "hackrf",
    ("1d50", "60a1"): "airspy",
    ("1d50", "6108"): "lime", ("0403", "601f"): "lime",
    ("2cf0", "5246"): "bladerf", ("2cf0", "5250"): "bladerf",
    ("0456", "b673"): "pluto",
}
# Vendors that only make SDRs: any product of theirs is that kind. SDRplay
# adds a product id with every RSP model (RSP1, RSP1A, RSP1B, RSP2, RSPduo,
# RSPdx, RSPdx-R2 ...), so the vendor is matched rather than a list.
USB_VENDORS = {"1df7": "sdrplay"}

KIND_LABELS = {
    "rtl": "RTL-SDR", "hackrf": "HackRF One", "sdrplay": "SDRplay RSP",
    "airspy": "Airspy", "lime": "LimeSDR", "bladerf": "bladeRF", "pluto": "ADALM-Pluto",
}
# kind -> SoapySDR driver name (rtl_433 -d "driver=...").
SOAPY_DRIVERS = {
    "hackrf": "hackrf", "sdrplay": "sdrplay", "airspy": "airspy",
    "lime": "lime", "bladerf": "bladerf", "pluto": "plutosdr",
}
# The serial USB reports is the one SoapySDR selects by, for these kinds.
# An SDRplay is selected by serial only when two are plugged in.
SOAPY_SERIAL_KINDS = frozenset({"hackrf", "airspy", "bladerf"})
# Radios that cannot run rtl_433's usual 1000k/1200k sample rates:
# kind -> {wanted rate: rate the radio offers}.
SAMPLE_RATES = {
    "sdrplay": {"1200k": "2000k"},                  # the RSP API has 1M and 2M, not 1.2M
    "airspy": {"1000k": "2500k", "1200k": "2500k"},  # Airspy R2: 2.5M or 10M
}


def kind_of(vid: str, pid: str) -> Optional[str]:
    return USB_IDS.get((vid, pid)) or USB_VENDORS.get(vid)


class TransmitRefused(RuntimeError):
    pass


def rx_command(argv: list[str]) -> list[str]:
    """The only way an SDR process is built. Refuses anything that is not a
    known receive-only tool."""
    if not argv:
        raise TransmitRefused("empty command")
    tool = os.path.basename(argv[0])
    if tool in TX_CAPABLE_TOOLS or tool not in RX_ONLY_TOOLS:
        raise TransmitRefused(f"{tool} is not a receive-only SDR tool; BlueWatch never transmits")
    return argv


@dataclass
class SdrDevice:
    kind: str                 # "rtl", "hackrf", "sdrplay" ... (KIND_LABELS)
    serial: Optional[str]
    index: int                # position among devices of the same kind (librtlsdr's -d index)
    product: str = ""
    port: str = ""            # USB port path in sysfs, e.g. "1-1.2"
    shared_serial: bool = False   # another radio of this kind has the same serial
    busdev: tuple = (0, 0)    # (bus, address): the order librtlsdr lists radios in
    several: bool = False     # more than one radio of this kind is plugged in

    @property
    def key(self) -> str:
        # Most RTL-SDR dongles leave the factory with serial 00000001. Two
        # of them are told apart by the USB port they sit in, so each keeps
        # its job as long as it stays in that port.
        if self.shared_serial and self.port:
            return f"{self.kind}:usb-{self.port}"
        return f"{self.kind}:{self.serial or self.index}"

    def default_role(self, first_rtl: bool) -> str:
        # Any radio that is not an RTL-SDR listens on 868 MHz (meters,
        # alarms, LoRaWAN-band sensors) until it is given another job.
        if self.kind != "rtl":
            return "rtl433-868"
        return "rtl433" if first_rtl else "rtl433-868"

    def rtl433_device_arg(self) -> str:
        driver = SOAPY_DRIVERS.get(self.kind)
        if driver:
            by_serial = self.kind in SOAPY_SERIAL_KINDS or (self.kind == "sdrplay" and self.several)
            return f"driver={driver}" + (f",serial={self.serial}" if self.serial and by_serial else "")
        # A shared serial cannot pick one radio; the index does (the order
        # librtlsdr lists them in, see discover()).
        return f":{self.serial}" if self.serial and not self.shared_serial else str(self.index)

    def sample_rate(self, wanted: str) -> str:
        """The sample rate to ask rtl_433 for on this radio."""
        return SAMPLE_RATES.get(self.kind, {}).get(wanted, wanted)

    def as_dict(self) -> dict:
        return {"key": self.key, "kind": self.kind, "serial": self.serial, "index": self.index,
                "product": self.product, "port": self.port, "shared_serial": self.shared_serial,
                "label": KIND_LABELS.get(self.kind, self.kind)}


def _number(found: list[SdrDevice]) -> list[SdrDevice]:
    # librtlsdr numbers radios in the order libusb lists them: by bus, then
    # by the address the device got when plugged in.
    for kind in {f.kind for f in found}:
        same = sorted((f for f in found if f.kind == kind), key=lambda f: f.busdev)
        serials = [f.serial for f in same]
        for i, f in enumerate(same):
            f.index = i
            f.several = len(same) > 1
            f.shared_serial = bool(f.serial) and serials.count(f.serial) > 1
    return found


def discover(sys_root: str = "/sys/bus/usb/devices") -> list[SdrDevice]:
    """SDRs plugged in over USB: Linux sysfs, or the I/O Registry on macOS."""
    found: list[SdrDevice] = []
    root = Path(sys_root)
    if not root.is_dir():
        return discover_macos() if sys.platform == "darwin" else found
    for d in sorted(root.iterdir()):
        try:
            vid = (d / "idVendor").read_text().strip().lower()
            pid = (d / "idProduct").read_text().strip().lower()
        except OSError:
            continue
        kind = kind_of(vid, pid)
        if not kind:
            continue
        try:
            serial = (d / "serial").read_text().strip() or None
        except OSError:
            serial = None
        try:
            product = (d / "product").read_text().strip()
        except OSError:
            product = ""
        try:
            busdev = (int((d / "busnum").read_text()), int((d / "devnum").read_text()))
        except (OSError, ValueError):
            busdev = (0, 0)
        found.append(SdrDevice(kind, serial, 0, product, port=d.name, busdev=busdev))
    return _number(found)


def parse_ioreg(plist_bytes: bytes) -> list[SdrDevice]:
    """SDRs in the output of ``ioreg -r -c IOUSBHostDevice -a`` (macOS)."""
    try:
        tree = plistlib.loads(plist_bytes) if plist_bytes.strip() else []
    except Exception:
        return []
    found: list[SdrDevice] = []

    def walk(node) -> None:
        if isinstance(node, list):
            for child in node:
                walk(child)
            return
        if not isinstance(node, dict):
            return
        vid, pid = node.get("idVendor"), node.get("idProduct")
        if isinstance(vid, int) and isinstance(pid, int):
            kind = kind_of(f"{vid:04x}", f"{pid:04x}")
            if kind:
                location = node.get("locationID") if isinstance(node.get("locationID"), int) else 0
                address = node.get("USB Address") if isinstance(node.get("USB Address"), int) else 0
                serial = str(node.get("USB Serial Number") or node.get("kUSBSerialNumberString") or "").strip() or None
                product = str(node.get("USB Product Name") or node.get("kUSBProductString") or "").strip()
                found.append(SdrDevice(kind, serial, 0, product, port=f"{location:08x}" if location else "",
                                       busdev=(location >> 24, address)))
        walk(node.get("IORegistryEntryChildren"))

    walk(tree)
    return _number(found)


def discover_macos() -> list[SdrDevice]:
    """ioreg only lists USB devices; it opens no radio and starts no SDR tool."""
    try:
        out = subprocess.run(["/usr/sbin/ioreg", "-r", "-c", "IOUSBHostDevice", "-l", "-w", "0", "-a"],
                             capture_output=True, timeout=10).stdout
    except (OSError, subprocess.SubprocessError):
        return []
    return parse_ioreg(out)


# ---------------------------------------------------------------- serial

# rtl_eeprom writes the serial into the dongle's own EEPROM (a setting, not a
# transmission). Used once per dongle so two radios can be told apart.
EEPROM_TOOL = "rtl_eeprom"
HOLD_UNTIL = 0.0      # monotonic time: rtl_433 stays stopped until then (serial change)
RTL_OPEN = 0          # rtl_433 processes running, kept by the daemon


def free_serial(devices: list[SdrDevice]) -> str:
    """The lowest 8-digit serial no plugged-in radio uses."""
    used = {d.serial for d in devices if d.serial}
    n = 2
    while f"{n:08d}" in used:
        n += 1
    return f"{n:08d}"


def eeprom_command(index: int, serial: str) -> list[str]:
    if not (serial.isalnum() and 1 <= len(serial) <= 8):
        raise ValueError("serial must be 1-8 letters or digits")
    return [EEPROM_TOOL, "-d", str(int(index)), "-s", serial]


async def write_serial(dev: SdrDevice, serial: str) -> tuple[bool, str]:
    """Give one RTL-SDR a new serial. rtl_433 is paused while it runs (the
    daemon's SDR loop honours HOLD_UNTIL); the radio must be unplugged and
    plugged in again before the new serial shows."""
    global HOLD_UNTIL
    if dev.kind != "rtl":
        return False, "Only RTL-SDR dongles keep their serial in an EEPROM BlueWatch can set."
    if not shutil.which(EEPROM_TOOL):
        return False, "rtl_eeprom is not installed (Debian/Raspberry Pi OS: the rtl-sdr package)."
    HOLD_UNTIL = time.monotonic() + 120
    try:
        for _ in range(60):          # wait for the daemon to close the radios
            if RTL_OPEN == 0:
                break
            await asyncio.sleep(0.5)
        else:
            return False, "rtl_433 did not stop in time; nothing was written."
        await asyncio.sleep(1.0)
        proc = await asyncio.create_subprocess_exec(
            *eeprom_command(dev.index, serial), stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        out, _ = await asyncio.wait_for(proc.communicate(b"y\n"), timeout=30)
        text = out.decode(errors="replace")
        if proc.returncode != 0 or "error" in text.lower():
            return False, "rtl_eeprom failed: " + text.strip()[-300:]
        return True, f"Serial {serial} written. Unplug the radio and plug it in again, then pick its job."
    finally:
        HOLD_UNTIL = time.monotonic() + 2


def plan(devices: list[SdrDevice], roles: dict) -> list[tuple[SdrDevice, str]]:
    """(device, role) for every plugged-in SDR, from the saved roles or the
    defaults: the first RTL-SDR runs rtl_433 as before, a second one 868 MHz,
    any other radio 868 MHz. Every radio can run any of the jobs."""
    out = []
    first_rtl = True
    for dev in devices:
        role = (roles or {}).get(dev.key)
        if role not in ROLES:       # also an old saved "sweep"
            role = dev.default_role(first_rtl)
        if dev.kind == "rtl":
            first_rtl = False
        out.append((dev, role))
    return out


# Live state for /api/sdr: device key -> {"role", "state", "error", ...}
STATUS: dict[str, dict] = {}


def load_roles(text: Optional[str]) -> dict:
    try:
        roles = json.loads(text or "{}")
        return roles if isinstance(roles, dict) else {}
    except ValueError:
        return {}
