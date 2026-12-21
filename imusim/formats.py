"""Binary record layouts (little-endian, packed) and read/write helpers.

Every binary file has a JSON sidecar (<file>.json) describing its dtype so it can be
read from MATLAB / C / Python without this package.
"""
import json
from pathlib import Path

import numpy as np

FORMAT_VERSION = 1

# 1000 Hz IMU stream, 40 bytes/record
IMU_DTYPE = np.dtype([
    ("t_ns", "<u8"),       # IMU clock, ns since power-on
    ("seq", "<u4"),        # sample counter
    ("status", "<u4"),     # bit flags, 0 = nominal
    ("gyro", "<f4", (3,)),   # angular rate, rad/s, IMU case frame (B)
    ("accel", "<f4", (3,)),  # specific force, m/s^2, IMU case frame (B)
])

# 10 Hz IMU housekeeping stream, 48 bytes/record
HK_DTYPE = np.dtype([
    ("t_ns", "<u8"),
    ("seq", "<u4"),
    ("status", "<u4"),
    ("temp_gyro", "<f4", (3,)),   # degC, die temperature of gyro X/Y/Z
    ("temp_accel", "<f4", (3,)),  # degC, die temperature of accel X/Y/Z
    ("temp_board", "<f4"),        # degC, PCB temperature
    ("supply_v", "<f4"),          # V, IMU supply voltage
])

# 100 Hz rate-table truth stream, 80 bytes/record
TRUTH_DTYPE = np.dtype([
    ("t_ns", "<u8"),               # same clock as IMU (common sync)
    ("seq", "<u4"),
    ("status", "<u4"),             # bit0 outer in-position, bit1 inner in-position
    ("outer_pos_deg", "<f8"),      # measured encoder angle, outer (vertical) axis
    ("inner_pos_deg", "<f8"),      # measured encoder angle, inner (horizontal) axis
    ("outer_rate_dps", "<f8"),     # measured rate, deg/s
    ("inner_rate_dps", "<f8"),
    ("outer_cmd_deg", "<f8"),      # commanded position
    ("inner_cmd_deg", "<f8"),
    ("chamber_temp_c", "<f4"),     # thermal chamber air temperature
    ("ambient_temp_c", "<f4"),     # lab air temperature outside chamber
])

# Vibration DAQ stream (shaker controller rate, e.g. 8 kHz), 40 bytes/record
VIB_DTYPE = np.dtype([
    ("t_ns", "<u8"),               # same clock as IMU
    ("seq", "<u4"),
    ("status", "<u4"),             # bit0 drive on; bits 8-15 schedule segment index
    ("ctrl_g", "<f4", (3,)),       # control accelerometer on the shaker / slip table, g, shaker axes
    ("mon_g", "<f4", (3,)),        # monitor accelerometer on the fixture next to the IMU, g
])

STREAMS = {"imu": IMU_DTYPE, "hk": HK_DTYPE, "truth": TRUTH_DTYPE, "vib": VIB_DTYPE}

UNITS = {
    "t_ns": "ns", "seq": "count", "status": "bitfield",
    "gyro": "rad/s", "accel": "m/s^2",
    "temp_gyro": "degC", "temp_accel": "degC", "temp_board": "degC", "supply_v": "V",
    "outer_pos_deg": "deg", "inner_pos_deg": "deg",
    "outer_rate_dps": "deg/s", "inner_rate_dps": "deg/s",
    "outer_cmd_deg": "deg", "inner_cmd_deg": "deg",
    "chamber_temp_c": "degC", "ambient_temp_c": "degC",
    "ctrl_g": "g", "mon_g": "g",
}


def describe(dtype: np.dtype) -> list:
    out = []
    for name in dtype.names:
        sub, offset = dtype.fields[name][:2]
        base = sub.base if sub.shape else sub
        out.append({
            "name": name, "offset": offset, "type": base.str, "shape": list(sub.shape),
            "units": UNITS.get(name, ""),
        })
    return out


def write_sidecar(bin_path: Path, stream: str, rate_hz: float, n_records: int, extra=None):
    dt = STREAMS[stream]
    meta = {
        "format_version": FORMAT_VERSION,
        "stream": stream,
        "byte_order": "little",
        "record_size_bytes": dt.itemsize,
        "rate_hz": rate_hz,
        "n_records": int(n_records),
        "fields": describe(dt),
    }
    if extra:
        meta.update(extra)
    Path(str(bin_path) + ".json").write_text(json.dumps(meta, indent=2))


def read(bin_path, mmap=True) -> np.ndarray:
    """Read a stream using its sidecar. Returns a structured (memory-mapped) array."""
    bin_path = Path(bin_path)
    meta = json.loads(Path(str(bin_path) + ".json").read_text())
    dt = STREAMS[meta["stream"]]
    assert dt.itemsize == meta["record_size_bytes"], "format mismatch"
    if mmap:
        return np.memmap(bin_path, dtype=dt, mode="r")
    return np.fromfile(bin_path, dtype=dt)
