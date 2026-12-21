"""Generate a simulated IMU + rate-table dataset from a scenario JSON.

    python -m imusim.generate scenarios/noise_test_6h.json -o data/noise_test_6h
"""
import argparse
import json
import time
from pathlib import Path

import numpy as np

from . import formats, frames
from .errors import FLICKER_FLOOR_FACTOR, TriadDeterministic, TriadStochastic
from .thermal import ThermalModel

D2R = np.pi / 180
DPH = D2R / 3600            # deg/h -> rad/s
UG = 9.80665e-6             # micro-g -> m/s^2


# ---------------------------------------------------------------- table profiles
def make_profile(p):
    """Return f(t) -> dict of outer/inner angle (rad), rate (rad/s), command (rad)."""
    if p["type"] == "static":
        o, i = p["outer_deg"] * D2R, p["inner_deg"] * D2R

        def f(t):
            z = np.zeros_like(t, dtype=float)
            return dict(outer=z + o, inner=z + i, outer_rate=z, inner_rate=z, outer_cmd=z + o, inner_cmd=z + i)
        return f
    raise ValueError(f"unknown profile type {p['type']!r}")


# ---------------------------------------------------------------- unit conversion
def gyro_params(g):
    return dict(
        N=np.array(g["arw_deg_per_rt_hr"]) * D2R / 60,
        B=np.array(g["bias_inst_deg_per_hr"]) * DPH / FLICKER_FLOOR_FACTOR,
        K=np.array(g["rrw_deg_per_hr_per_rt_hr"]) * DPH / 60,
        det=TriadDeterministic(
            bias=np.array(g["bias_deg_per_hr"]) * DPH,
            scale_factor=np.array(g["scale_factor_ppm"]) * 1e-6,
            misalignment=np.array(g["misalignment_urad"]) * 1e-6,
            temp_coeff=np.array(g["temp_coeff_deg_per_hr_per_c"]) * DPH,
            g_sens=np.array(g["g_sens_deg_per_hr_per_g"]) * DPH / 9.80665,
        ),
    )


def accel_params(a):
    return dict(
        N=np.array(a["vrw_m_per_s_per_rt_hr"]) / 60,
        B=np.array(a["bias_inst_ug"]) * UG / FLICKER_FLOOR_FACTOR,
        K=np.array(a["rrw_ug_per_rt_hr"]) * UG / 60,
        det=TriadDeterministic(
            bias=np.array(a["bias_ug"]) * UG,
            scale_factor=np.array(a["scale_factor_ppm"]) * 1e-6,
            misalignment=np.array(a["misalignment_urad"]) * 1e-6,
            temp_coeff=np.array(a["temp_coeff_ug_per_c"]) * UG,
        ),
    )


# ---------------------------------------------------------------- main
def generate(scn: dict, out: Path, chunk_s: float = 600.0, verbose=True):
    out.mkdir(parents=True, exist_ok=True)
    ss = np.random.SeedSequence(scn["seed"])
    rng_g, rng_a, rng_tab, rng_hk = [np.random.default_rng(s) for s in ss.spawn(4)]

    fs = scn["rates_hz"]["imu"]
    fs_hk = scn["rates_hz"]["hk"]
    fs_tr = scn["rates_hz"]["truth"]
    T = scn["duration_s"]
    lat, h = scn["site"]["latitude_deg"], scn["site"]["height_m"]
    g = frames.normal_gravity(lat, h)

    tab_cfg = scn["table"]
    table = frames.TwoAxisTable(tab_cfg["zero_heading_deg"])
    profile = make_profile(tab_cfg["profile"])

    mnt = scn["mounting"]
    C_PB_nom = np.array(mnt["nominal_C_PB"], float)
    C_PB = C_PB_nom @ frames.rotvec_to_dcm(np.array(mnt["fixture_misalignment_mrad"]) * 1e-3)

    th_cfg = {k: v for k, v in scn["thermal"].items() if not k.startswith("temp_")}
    thermal = ThermalModel(**th_cfg)

    gp, ap = gyro_params(scn["gyro"]), accel_params(scn["accel"])
    # The slowest flicker process must be much slower than the longest Allan tau (~T/5),
    # or the bias-instability floor sags at long tau. Default 1e5 s suits runs up to ~1 day.
    ftm = scn.get("noise_model", {}).get("flicker_tau_max_s", 1e5)
    gyro_noise = TriadStochastic(gp["N"], gp["B"], gp["K"], fs, rng_g, flicker_tau_max=ftm)
    accel_noise = TriadStochastic(ap["N"], ap["B"], ap["K"], fs, rng_a, flicker_tau_max=ftm)

    # ---------------- IMU stream (chunked)
    n_imu = int(round(T * fs))
    chunk = int(chunk_s * fs)
    imu_path = out / "imu.bin"
    t0 = time.time()
    with open(imu_path, "wb") as fh:
        for i0 in range(0, n_imu, chunk):
            n = min(chunk, n_imu - i0)
            idx = np.arange(i0, i0 + n, dtype=np.uint64)
            t = idx.astype(float) / fs
            st = profile(t)
            w_true, f_true = frames.ideal_imu(table, C_PB, lat, g, st["outer"], st["inner"],
                                              st["outer_rate"], st["inner_rate"])
            Tg, Ta = thermal.gyro_temps(t), thermal.accel_temps(t)
            rec = np.zeros(n, formats.IMU_DTYPE)
            rec["t_ns"] = idx * np.uint64(1_000_000_000 // fs)
            rec["seq"] = idx.astype(np.uint32)
            rec["gyro"] = gp["det"](w_true, Tg, f_true) + gyro_noise(n)
            rec["accel"] = ap["det"](f_true, Ta) + accel_noise(n)
            rec.tofile(fh)
            if verbose:
                print(f"  imu {100 * (i0 + n) / n_imu:5.1f}%  ({time.time() - t0:5.1f} s)", flush=True)
    formats.write_sidecar(imu_path, "imu", fs, n_imu, {"frame": "B (IMU case)"})

    # ---------------- housekeeping stream
    n_hk = int(round(T * fs_hk))
    t = np.arange(n_hk) / fs_hk
    hk = np.zeros(n_hk, formats.HK_DTYPE)
    hk["t_ns"] = np.arange(n_hk, dtype=np.uint64) * np.uint64(1_000_000_000 // fs_hk)
    hk["seq"] = np.arange(n_hk)
    q, sn = scn["thermal"]["temp_quant_c"], scn["thermal"]["temp_sensor_noise_c"]
    meas = lambda x: np.round((x + rng_hk.standard_normal(x.shape) * sn) / q) * q
    hk["temp_gyro"] = meas(thermal.gyro_temps(t))
    hk["temp_accel"] = meas(thermal.accel_temps(t))
    hk["temp_board"] = meas(thermal.board_temp(t))
    hk["supply_v"] = scn["hk"]["supply_v"] + rng_hk.standard_normal(n_hk) * scn["hk"]["supply_noise_v"]
    hk.tofile(out / "imu_hk.bin")
    formats.write_sidecar(out / "imu_hk.bin", "hk", fs_hk, n_hk)

    # ---------------- rate-table truth stream
    n_tr = int(round(T * fs_tr))
    t = np.arange(n_tr) / fs_tr
    st = profile(t)
    tr = np.zeros(n_tr, formats.TRUTH_DTYPE)
    tr["t_ns"] = np.arange(n_tr, dtype=np.uint64) * np.uint64(1_000_000_000 // fs_tr)
    tr["seq"] = np.arange(n_tr)
    enc = tab_cfg["encoder_noise_arcsec"] / 3600
    rn = tab_cfg["rate_noise_dps"]
    tr["outer_pos_deg"] = np.degrees(st["outer"]) + rng_tab.standard_normal(n_tr) * enc
    tr["inner_pos_deg"] = np.degrees(st["inner"]) + rng_tab.standard_normal(n_tr) * enc
    tr["outer_rate_dps"] = np.degrees(st["outer_rate"]) + rng_tab.standard_normal(n_tr) * rn
    tr["inner_rate_dps"] = np.degrees(st["inner_rate"]) + rng_tab.standard_normal(n_tr) * rn
    tr["outer_cmd_deg"] = np.degrees(st["outer_cmd"])
    tr["inner_cmd_deg"] = np.degrees(st["inner_cmd"])
    tr["status"] = 0b11 * (np.abs(tr["outer_pos_deg"] - tr["outer_cmd_deg"]) < 1e-3)
    tr["chamber_temp_c"] = thermal.chamber(t)
    tr["ambient_temp_c"] = thermal.ambient(t)
    tr.tofile(out / "table_truth.bin")
    formats.write_sidecar(out / "table_truth.bin", "truth", fs_tr, n_tr)

    # ---------------- analyst-facing metadata (what you would know in a real lab)
    meta = {
        "scenario": scn["name"],
        "description": scn["description"],
        "start_time_utc": scn["start_time_utc"],
        "duration_s": T,
        "files": {"imu": "imu.bin", "hk": "imu_hk.bin", "truth": "table_truth.bin"},
        "clock": "All streams share one timebase (t_ns since IMU power-on); no offset/jitter simulated yet.",
        "site": {"latitude_deg": lat, "height_m": h, "gravity_m_s2": g,
                 "earth_rate_rad_s": frames.OMEGA_IE, "local_frame": "NED"},
        "table": {
            "type": "2-axis", "outer_axis": "vertical (L z, Down); angle about +Down",
            "inner_axis": "horizontal, along outer-gimbal x; angle about +x",
            "zero_heading_deg": tab_cfg["zero_heading_deg"],
            "C_LP": "Rz(zero_heading + outer) @ Rx(inner)",
        },
        "mounting": {"nominal_C_PB": mnt["nominal_C_PB"], "lever_arm_P_m": mnt["lever_arm_P_m"],
                     "note": "Fixture misalignment relative to nominal is unknown and must be estimated."},
        "thermal_chamber_setpoint_c": scn["thermal"]["chamber_setpoint_c"],
        "gyro": {"technology": scn["gyro"].get("technology", ""),
                 "elements": scn["gyro"].get("elements", [{"axis": a, "type": ""} for a in "XYZ"])},
    }
    (out / "test_meta.json").write_text(json.dumps(meta, indent=2))

    # ---------------- answer key (hidden truth, for validating analysis)
    st0 = profile(np.array([0.0]))
    w0, f0 = frames.ideal_imu(table, C_PB, lat, g, st0["outer"], st0["inner"], st0["outer_rate"], st0["inner_rate"])
    key = {
        "scenario": scn,
        "true_C_PB": C_PB.tolist(),
        "gravity_m_s2": g,
        "ideal_gyro_at_t0_rad_s": w0[0].tolist(),
        "ideal_accel_at_t0_m_s2": f0[0].tolist(),
        "si_params": {
            "gyro": {"N_rad_per_rt_s": gp["N"].tolist(), "B_rad_s": gp["B"].tolist(),
                     "K_rad_per_s_rt_s": gp["K"].tolist(), "bias_rad_s": gp["det"].bias.tolist()},
            "accel": {"N_m_s2_per_rt_hz": ap["N"].tolist(), "B_m_s2": ap["B"].tolist(),
                      "K_m_s3_per_rt_hz": ap["K"].tolist(), "bias_m_s2": ap["det"].bias.tolist()},
        },
        "notes": "Bias-instability inputs are Allan-deviation floor values; B = floor / 0.6643.",
    }
    (out / "answer_key.json").write_text(json.dumps(key, indent=2))
    if verbose:
        print(f"done in {time.time() - t0:.1f} s -> {out}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("scenario", type=Path)
    ap.add_argument("-o", "--out", type=Path, required=True)
    ap.add_argument("--duration", type=float, help="override duration_s (quick tests)")
    a = ap.parse_args()
    scn = json.loads(a.scenario.read_text())
    if a.duration:
        scn["duration_s"] = a.duration
    generate(scn, a.out)


if __name__ == "__main__":
    main()
