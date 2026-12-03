"""Spectrum sweep and waterfall: one SDR steps across a wide range and
reports the power in every slice of it, receive only.

A radio with the job "Spectrum sweep" (Config > Radios) runs the sweep tool
for its kind, and the /spectrum page shows what comes back as a waterfall:

- RTL-SDR:   ``rtl_power``    (the rtl-sdr package)
- HackRF:    ``hackrf_sweep`` (the hackrf package; a receive-only sweep)
- any other: ``soapy_power``  (pip install soapy_power; needs that radio's
             SoapySDR module)

All three print the same CSV lines (date, time, Hz low, Hz high, Hz step,
samples, dB, dB ...), so one parser serves them. Every command goes through
``sdr.rx_command``. Nothing is stored: the waterfall lives in memory and
starts empty after a restart.
"""

from __future__ import annotations

import asyncio
import json
import logging
import math
import shutil
import statistics
from collections import deque
from datetime import datetime
from typing import Optional

from . import sdr

logger = logging.getLogger(__name__)

COLUMNS = 480            # slices across the swept range
ROW_SECONDS = 5          # one waterfall row per this many seconds
MAX_ROWS = 360           # 30 minutes
SIGNAL_DB = 10.0         # a column this far above the row's median is listed as a signal
MAX_SIGNALS = 12

# What each kind of radio can tune, in MHz (the widest range a sweep may ask for).
KIND_RANGE = {
    "rtl": (24, 1700), "hackrf": (1, 6000), "sdrplay": (1, 2000), "airspy": (24, 1700),
    "lime": (30, 3800), "bladerf": (70, 6000), "pluto": (325, 3800),
}
SWEEP_TOOLS = {"rtl": "rtl_power", "hackrf": "hackrf_sweep"}
SOAPY_TOOL = "soapy_power"


def tool_for(kind: str) -> str:
    return SWEEP_TOOLS.get(kind, SOAPY_TOOL)


def clamp_range(kind: str, lo, hi) -> tuple[int, int]:
    """A sweep range in whole MHz inside what the radio can tune, at least 1 MHz wide."""
    kind_lo, kind_hi = KIND_RANGE.get(kind, (24, 1700))
    try:
        lo, hi = int(float(lo)), int(float(hi))
    except (TypeError, ValueError):
        return kind_lo, kind_hi
    lo, hi = max(kind_lo, min(lo, hi)), min(kind_hi, max(lo, hi))
    if hi - lo < 1:
        return kind_lo, kind_hi
    return lo, hi


def load_ranges(text: Optional[str]) -> dict:
    try:
        ranges = json.loads(text or "{}")
        return ranges if isinstance(ranges, dict) else {}
    except ValueError:
        return {}


def range_for(dev: sdr.SdrDevice, ranges: dict) -> tuple[int, int]:
    saved = (ranges or {}).get(dev.key)
    if isinstance(saved, (list, tuple)) and len(saved) == 2:
        return clamp_range(dev.kind, saved[0], saved[1])
    return KIND_RANGE.get(dev.kind, (24, 1700))


def sweep_command(dev: sdr.SdrDevice, lo: int, hi: int) -> list[str]:
    """The receive-only sweep command for this radio."""
    lo, hi = clamp_range(dev.kind, lo, hi)
    # About one bin per column, within what the tools accept.
    bin_hz = int(min(1_000_000, max(2_500, (hi - lo) * 1_000_000 / COLUMNS)))
    if dev.kind == "rtl":
        argv = ["rtl_power", "-f", f"{lo}M:{hi}M:{bin_hz}", "-i", str(ROW_SECONDS), "-d", str(dev.index)]
    elif dev.kind == "hackrf":
        argv = ["hackrf_sweep", "-f", f"{lo}:{hi}", "-w", str(bin_hz)]
        if dev.serial:
            argv += ["-d", dev.serial]
    else:
        argv = [SOAPY_TOOL, "-d", dev.rtl433_device_arg(), "-f", f"{lo}M:{hi}M", "-B", str(bin_hz), "-c", "-q"]
    return sdr.rx_command(argv)


def parse_line(line: str) -> Optional[tuple[float, float, list[float]]]:
    """(Hz low, Hz step, dB values) from one rtl_power-style CSV line."""
    parts = line.strip().split(",")
    if len(parts) < 7:
        return None
    try:
        hz_low, step = float(parts[2]), float(parts[4])
    except ValueError:
        return None
    if step <= 0 or hz_low < 0:
        return None
    values = []
    for p in parts[6:]:
        try:
            v = float(p)
        except ValueError:
            v = math.nan
        values.append(v)
    return hz_low, step, values


class Waterfall:
    """Sweep lines in, one row of COLUMNS values out every ROW_SECONDS."""

    def __init__(self, lo_mhz: float, hi_mhz: float, columns: int = COLUMNS,
                 row_seconds: float = ROW_SECONDS, max_rows: int = MAX_ROWS) -> None:
        self.lo, self.hi = float(lo_mhz), float(hi_mhz)
        self.columns = columns
        self.row_seconds = row_seconds
        self.rows: deque = deque(maxlen=max_rows)
        self.seq = 0
        self._fresh: list = [None] * columns      # loudest value per column in the row being built
        self._latest: list = [None] * columns     # last value known per column (a slow sweep fills a row in parts)
        self._row_started: Optional[datetime] = None
        self.lines = 0

    def feed(self, line: str, now: datetime) -> bool:
        parsed = parse_line(line)
        if parsed is None:
            return False
        hz_low, step, values = parsed
        span = (self.hi - self.lo) * 1e6
        base = self.lo * 1e6
        for i, v in enumerate(values):
            if v != v or v in (math.inf, -math.inf) or not -200.0 < v < 100.0:
                continue
            col = int((hz_low + (i + 0.5) * step - base) / span * self.columns)
            if 0 <= col < self.columns and (self._fresh[col] is None or v > self._fresh[col]):
                self._fresh[col] = v
        self.lines += 1
        if self._row_started is None:
            self._row_started = now
        elif (now - self._row_started).total_seconds() >= self.row_seconds:
            self.flush(now)
        return True

    def flush(self, now: datetime) -> None:
        if not any(v is not None for v in self._fresh):
            self._row_started = now
            return
        row = []
        for col in range(self.columns):
            v = self._fresh[col] if self._fresh[col] is not None else self._latest[col]
            self._latest[col] = v
            row.append(None if v is None else int(round(v)))
        self.seq += 1
        self.rows.append({"seq": self.seq, "t": now.isoformat(timespec="seconds"), "db": row})
        self._fresh = [None] * self.columns
        self._row_started = now

    def column_mhz(self, col: int) -> float:
        return round(self.lo + (col + 0.5) * (self.hi - self.lo) / self.columns, 3)

    def signals(self) -> list[dict]:
        """The loudest columns of the newest row, well above its median."""
        if not self.rows:
            return []
        row = self.rows[-1]["db"]
        known = [v for v in row if v is not None]
        if len(known) < 8:
            return []
        floor = statistics.median(known)
        out = []
        for col, v in enumerate(row):
            if v is None or v - floor < SIGNAL_DB:
                continue
            left = row[col - 1] if col > 0 else None
            right = row[col + 1] if col + 1 < len(row) else None
            # one entry per hump: this column is at least as loud as its neighbours
            if (left is not None and left > v) or (right is not None and right >= v):
                continue
            out.append({"mhz": self.column_mhz(col), "db": v, "above": round(v - floor, 1)})
        out.sort(key=lambda s: -s["db"])
        return out[:MAX_SIGNALS]

    def snapshot(self, since: int = 0, limit: int = 180) -> dict:
        rows = [r for r in self.rows if r["seq"] > since][-limit:]
        return {"lo": self.lo, "hi": self.hi, "columns": self.columns, "row_seconds": self.row_seconds,
                "seq": self.seq, "rows": rows, "signals": self.signals()}


class Sweeper:
    """One sweep process for one radio, read by its own task."""

    def __init__(self, dev: sdr.SdrDevice, lo: int, hi: int) -> None:
        self.dev = dev
        self.lo, self.hi = clamp_range(dev.kind, lo, hi)
        self.waterfall = Waterfall(self.lo, self.hi)
        self.tool = tool_for(dev.kind)
        self._proc: Optional[asyncio.subprocess.Process] = None
        self._tasks: list = []
        self.error: Optional[str] = None

    async def start(self) -> bool:
        if not shutil.which(self.tool):
            self.error = f"{self.tool} is not installed"
            return False
        try:
            argv = sweep_command(self.dev, self.lo, self.hi)
            self._proc = await asyncio.create_subprocess_exec(
                *argv, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
        except (OSError, sdr.TransmitRefused) as e:
            self.error = str(e)
            return False
        await asyncio.sleep(2)
        if self._proc.returncode is not None:
            stderr = (await self._proc.stderr.read()).decode(errors="replace")
            self.error = f"{self.tool} could not open the radio: {stderr.strip()[-200:]}".rstrip(": ")
            self._proc = None
            return False
        self._tasks = [asyncio.create_task(self._read()), asyncio.create_task(self._drain())]
        logger.info(f"Spectrum sweep ({self.dev.key}) started on {self.lo}-{self.hi} MHz with {self.tool}")
        return True

    @property
    def running(self) -> bool:
        return self._proc is not None and self._proc.returncode is None

    async def _read(self) -> None:
        try:
            async for line in self._proc.stdout:
                self.waterfall.feed(line.decode(errors="replace"), datetime.now())
        except Exception as e:
            logger.debug(f"Spectrum sweep read ({self.dev.key}): {e}")

    async def _drain(self) -> None:
        try:
            async for line in self._proc.stderr:
                logger.debug(f"{self.tool}: {line.decode(errors='replace').rstrip()}")
        except Exception:
            pass

    async def stop(self) -> None:
        for task in self._tasks:
            task.cancel()
        self._tasks = []
        if self._proc and self._proc.returncode is None:
            self._proc.terminate()
            try:
                await asyncio.wait_for(self._proc.wait(), timeout=5)
            except asyncio.TimeoutError:
                self._proc.kill()
        self._proc = None


# Running sweeps for /api/spectrum: device key -> Sweeper (kept by the daemon).
SWEEPS: dict[str, Sweeper] = {}
