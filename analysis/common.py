"""Shared constants, dataset loading, labels and plot styling for the analysis scripts."""
import json
from pathlib import Path

import numpy as np

from imusim import formats, frames

D2R = np.pi / 180
DPH = D2R / 3600            # deg/h in rad/s
UG = 9.80665e-6             # micro-g in m/s^2
AX = "XYZ"
COLORS = ["#257de0", "#f47230", "#00b894"]   # validated categorical slots 1-3 (light)
GRAY = "#9a9a9a"
TXT, TXT2, GRID = "#191919", "#666666", "#e6e6e6"
PASS_C, WARN_C = "#008a17", "#c26a00"


class Dataset:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.meta = json.loads((self.path / "test_meta.json").read_text())
        self.imu = formats.read(self.path / "imu.bin")
        self.hk = formats.read(self.path / "imu_hk.bin")
        self.truth = formats.read(self.path / "table_truth.bin")
        self.fs = json.loads((self.path / "imu.bin.json").read_text())["rate_hz"]
        self.fs_hk = json.loads((self.path / "imu_hk.bin.json").read_text())["rate_hz"]
        kp = self.path / "answer_key.json"
        self.key = json.loads(kp.read_text()) if kp.exists() else None
        types = {e["axis"]: e.get("type", "") for e in self.meta.get("gyro", {}).get("elements", [])}
        self.gyro_types = types
        self.labels = {"gyro": [f"{x} ({types[x]})" if types.get(x) else x for x in AX], "accel": list(AX)}

    def expected(self):
        """Truth transformed to the IMU frame with the nominal mounting (mean over the run)."""
        site, tr = self.meta["site"], self.truth
        table = frames.TwoAxisTable(self.meta["table"]["zero_heading_deg"])
        C_PB = np.array(self.meta["mounting"]["nominal_C_PB"], float)
        w, f = frames.ideal_imu(table, C_PB, site["latitude_deg"], site["gravity_m_s2"],
                                np.radians(tr["outer_pos_deg"]), np.radians(tr["inner_pos_deg"]),
                                np.radians(tr["outer_rate_dps"]), np.radians(tr["inner_rate_dps"]))
        return {"gyro": w.mean(0), "accel": f.mean(0)}

    def key_si(self, sensor, i):
        """(N, B, K) in SI from the answer key, or None."""
        if not self.key:
            return None
        sp = self.key["si_params"][sensor]
        if sensor == "gyro":
            return sp["N_rad_per_rt_s"][i], sp["B_rad_s"][i], sp["K_rad_per_s_rt_s"][i]
        return sp["N_m_s2_per_rt_hz"][i], sp["B_m_s2"][i], sp["K_m_s3_per_rt_hz"][i]


def style(ax, minor=True):
    ax.grid(True, which="major", color=GRID, lw=0.8)
    if minor:
        ax.grid(True, which="minor", color=GRID, lw=0.4, alpha=0.6)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#bbbbbb")
    ax.tick_params(colors=TXT2, labelsize=8.5)
    ax.xaxis.label.set_color(TXT2)
    ax.yaxis.label.set_color(TXT2)
