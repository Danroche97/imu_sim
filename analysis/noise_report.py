"""Analyse a static noise-test dataset: frame transform, bias, Allan deviation.

    python -m analysis.noise_report data/noise_test_6h
Writes report.json, adev.png and overview.png into the dataset folder (or --out).
If answer_key.json is present the estimates are scored against it.
"""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from imusim import formats, frames
from analysis.allan import oadev, fit_noise, model_adev, FLICKER
from scipy.signal import welch

D2R = np.pi / 180
DPH = D2R / 3600
UG = 9.80665e-6
AX = "XYZ"
COLORS = ["#257de0", "#f47230", "#00b894"]   # validated categorical slots 1-3 (light)
TXT, TXT2, GRID = "#191919", "#666666", "#e6e6e6"


def expected_from_truth(meta, truth):
    """Transform 2-axis table truth to the expected 3-axis IMU output (nominal mounting)."""
    site = meta["site"]
    table = frames.TwoAxisTable(meta["table"]["zero_heading_deg"])
    C_PB = np.array(meta["mounting"]["nominal_C_PB"], float)
    w, f = frames.ideal_imu(table, C_PB, site["latitude_deg"], site["gravity_m_s2"],
                            np.radians(truth["outer_pos_deg"]), np.radians(truth["inner_pos_deg"]),
                            np.radians(truth["outer_rate_dps"]), np.radians(truth["inner_rate_dps"]))
    return w, f


def style(ax):
    ax.grid(True, which="major", color=GRID, lw=0.8)
    ax.grid(True, which="minor", color=GRID, lw=0.4, alpha=0.6)
    for s in ("top", "right"):
        ax.spines[s].set_visible(False)
    for s in ("left", "bottom"):
        ax.spines[s].set_color("#bbbbbb")
    ax.tick_params(colors=TXT2, labelsize=9)
    ax.xaxis.label.set_color(TXT2); ax.yaxis.label.set_color(TXT2)


def main():
    p = argparse.ArgumentParser()
    p.add_argument("dataset", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--start-s", type=float, default=0.0,
                   help="skip this many seconds after power-on (e.g. warm-up) before analysing")
    a = p.parse_args()
    ds, out = a.dataset, (a.out or a.dataset)
    out.mkdir(parents=True, exist_ok=True)

    meta = json.loads((ds / "test_meta.json").read_text())
    imu = formats.read(ds / "imu.bin")
    hk = formats.read(ds / "imu_hk.bin")
    truth = formats.read(ds / "table_truth.bin")
    fs = json.loads((ds / "imu.bin.json").read_text())["rate_hz"]
    gaps = np.flatnonzero(np.diff(imu["seq"].astype(np.int64)) != 1)
    if gaps.size:
        raise SystemExit(f"{gaps.size} sequence gaps (first after sample {gaps[0]}): fix before Allan analysis")
    imu = imu[int(a.start_s * fs):]
    types = {e["axis"]: e.get("type", "") for e in meta.get("gyro", {}).get("elements", [])}
    glabel = [f"{x} ({types[x]})" if types.get(x) else x for x in AX]
    key = json.loads((ds / "answer_key.json").read_text()) if (ds / "answer_key.json").exists() else None

    # --- expected signal from truth (static: use mean of truth) -> residual bias
    w_exp, f_exp = expected_from_truth(meta, truth)
    w_exp, f_exp = w_exp.mean(0), f_exp.mean(0)

    rep = {"gyro": {}, "accel": {}}
    curves = {}
    for sensor, field, exp in (("gyro", "gyro", w_exp), ("accel", "accel", f_exp)):
        curves[sensor] = []
        for i in range(3):
            x = np.asarray(imu[field][:, i], dtype=np.float64)
            tau, ad, nt = oadev(x, fs)
            fit = fit_noise(tau, ad, nt)
            curves[sensor].append((tau, ad, fit))
            r = {"mean_minus_expected": float(x.mean() - exp[i]), "adev_min": float(ad.min()),
                 "tau_at_min_s": float(tau[ad.argmin()]), "N": fit["N"], "B_floor": fit["B"] * np.sqrt(FLICKER),
                 "K": fit["K"]}
            rep[sensor][AX[i]] = r

    # --- human-readable units
    conv = {"gyro": dict(bias=1 / DPH, N=60 / D2R, B=1 / DPH, K=60 / DPH,
                         u=("deg/h", "deg/rt-h", "deg/h", "deg/h/rt-h")),
            "accel": dict(bias=1 / UG, N=60, B=1 / UG, K=60 / UG,
                          u=("ug", "m/s/rt-h", "ug", "ug/rt-h"))}
    truth_eng = None
    if key:
        s = key["scenario"]
        truth_eng = {"gyro": dict(bias=s["gyro"]["bias_deg_per_hr"], N=s["gyro"]["arw_deg_per_rt_hr"],
                                  B=s["gyro"]["bias_inst_deg_per_hr"], K=s["gyro"]["rrw_deg_per_hr_per_rt_hr"]),
                     "accel": dict(bias=s["accel"]["bias_ug"], N=s["accel"]["vrw_m_per_s_per_rt_hr"],
                                   B=s["accel"]["bias_inst_ug"], K=s["accel"]["rrw_ug_per_rt_hr"])}
    lines = []
    for sensor in ("gyro", "accel"):
        c = conv[sensor]
        lines.append(f"\n{sensor.upper()}  (bias [{c['u'][0]}], white [{c['u'][1]}], "
                     f"bias-inst floor [{c['u'][2]}], RRW [{c['u'][3]}])")
        lines.append(f"  {'axis':8} {'term':6} {'estimate':>11} {'truth':>11} {'err %':>7}")
        for i, axn in enumerate(AX):
            r = rep[sensor][axn]
            if sensor == "gyro" and types.get(axn):
                r["element_type"] = types[axn]
            est = dict(bias=r["mean_minus_expected"] * c["bias"], N=r["N"] * c["N"],
                       B=r["B_floor"] * c["B"], K=r["K"] * c["K"])
            r["eng"] = est
            for term in ("bias", "N", "B", "K"):
                tv = truth_eng[sensor][term][i] if truth_eng else float("nan")
                err = 100 * (est[term] - tv) / tv if truth_eng else float("nan")
                lab = glabel[i] if sensor == "gyro" else axn
                lines.append(f"  {lab:8} {term:6} {est[term]:11.4f} {tv:11.4f} {err:7.1f}")
    txt = "\n".join(lines)
    print(txt)
    rep["note"] = ("'bias' = mean output minus truth transformed with the NOMINAL mounting matrix. "
                   "In a single static position it also absorbs fixture misalignment x gravity "
                   "(~1 mrad -> ~1000 ug on horizontal accel axes); separate them with a multi-position test.")
    (out / "report.json").write_text(json.dumps(rep, indent=2, default=float))
    (out / "report.txt").write_text(txt + "\n\n" + rep["note"] + "\n")

    # --- ADEV figure
    fig, axs = plt.subplots(1, 2, figsize=(12, 5), constrained_layout=True)
    for ax, sensor, scale, unit in ((axs[0], "gyro", 1 / DPH, "deg/h"), (axs[1], "accel", 1 / UG, "µg")):
        for i, (tau, ad, fit) in enumerate(curves[sensor]):
            ax.loglog(tau, ad * scale, color=COLORS[i], lw=2, label=f"{(glabel if sensor == 'gyro' else AX)[i]} measured")
            if key:
                sp = key["si_params"][sensor]
                Nk = sp["N_rad_per_rt_s" if sensor == "gyro" else "N_m_s2_per_rt_hz"][i]
                Kk = sp["K_rad_per_s_rt_s" if sensor == "gyro" else "K_m_s3_per_rt_hz"][i]
                ax.loglog(tau, model_adev(tau, Nk, sp["B_rad_s" if sensor == "gyro" else "B_m_s2"][i], Kk) * scale,
                          color=COLORS[i], lw=1, ls="--", alpha=0.9, label=f"{(glabel if sensor == 'gyro' else AX)[i]} truth model")
        style(ax)
        ax.set_xlabel("averaging time τ (s)")
        ax.set_ylabel(f"Allan deviation ({unit})")
        ax.set_title(f"{'Gyroscope' if sensor == 'gyro' else 'Accelerometer'} — overlapping Allan deviation",
                     loc="left", fontsize=11, color=TXT)
        ax.legend(frameon=False, fontsize=8, ncol=2, labelcolor=TXT)
    fig.suptitle(f"{meta['scenario']}: {meta['duration_s'] / 3600:.1f} h static, 1 kHz (simulated data)",
                 x=0.01, ha="left", fontsize=12, color=TXT)
    fig.savefig(out / "adev.png", dpi=150)

    # --- overview: 10 s averages + temperatures
    nb = int(10 * fs)
    nblk = len(imu) // nb
    t_blk = (np.arange(nblk) + 0.5) * 10 / 3600
    fig, axs = plt.subplots(3, 1, figsize=(12, 9), sharex=True, constrained_layout=True)
    for i in range(3):
        g = np.asarray(imu["gyro"][: nblk * nb, i], float).reshape(nblk, nb).mean(1)
        f = np.asarray(imu["accel"][: nblk * nb, i], float).reshape(nblk, nb).mean(1)
        axs[0].plot(t_blk, (g - w_exp[i]) / DPH, color=COLORS[i], lw=1.2, label=glabel[i])
        axs[1].plot(t_blk, (f - f_exp[i]) / UG, color=COLORS[i], lw=1.2, label=AX[i])
    th = hk["t_ns"] / 3.6e12
    for i in range(3):
        axs[2].plot(th, hk["temp_gyro"][:, i], color=COLORS[i], lw=1.2, label=f"gyro {glabel[i]} die")
        axs[2].plot(th, hk["temp_accel"][:, i], color=COLORS[i], lw=1.0, ls=":", label=f"accel {AX[i]} die")
    axs[2].plot(truth["t_ns"][::100] / 3.6e12, truth["chamber_temp_c"][::100], color=TXT2, lw=1.2, label="chamber air")
    axs[0].set_ylabel("gyro − expected (deg/h)")
    axs[1].set_ylabel("accel − expected (µg)")
    axs[2].set_ylabel("temperature (°C)")
    axs[2].set_xlabel("time since power-on (h)")
    axs[0].set_title("10 s averages of IMU output minus table truth (nominal mounting), and temperatures",
                     loc="left", fontsize=11, color=TXT)
    for ax, loc in zip(axs, ("upper right", "upper right", "center right")):
        style(ax)
        ax.legend(frameon=False, fontsize=8, ncol=4, labelcolor=TXT, loc=loc)
    fig.savefig(out / "overview.png", dpi=150)

    # --- PSD: one-sided amplitude spectral density (Welch). White level = sqrt(2) * N (IEEE N is two-sided).
    fig, axs = plt.subplots(1, 2, figsize=(12, 5), constrained_layout=True)
    for ax, sensor, scale, unit in ((axs[0], "gyro", 1 / DPH, "(deg/h)/√Hz"), (axs[1], "accel", 1 / UG, "µg/√Hz")):
        for i in range(3):
            x = np.asarray(imu[sensor][:, i], dtype=np.float64)
            f, P = welch(x - x.mean(), fs=fs, nperseg=2**17, detrend=False)
            ax.loglog(f[1:-1], np.sqrt(P[1:-1]) * scale, color=COLORS[i], lw=1.2,
                      label=(glabel if sensor == "gyro" else AX)[i])
            if key:
                sp = key["si_params"][sensor]
                Nk = sp["N_rad_per_rt_s" if sensor == "gyro" else "N_m_s2_per_rt_hz"][i]
                ax.axhline(np.sqrt(2) * Nk * scale, color=COLORS[i], lw=1, ls="--", alpha=0.9)
        style(ax)
        ax.set_xlabel("frequency (Hz)")
        ax.set_ylabel(f"amplitude spectral density, one-sided ({unit})")
        ax.set_title(f"{'Gyroscope' if sensor == 'gyro' else 'Accelerometer'} — PSD (dashed: √2·N white level from truth)",
                     loc="left", fontsize=11, color=TXT)
        ax.legend(frameon=False, fontsize=8, labelcolor=TXT)
    fig.suptitle(f"{meta['scenario']}: look for 1/f rise at low frequency, flat white level, and any tones (simulated data)",
                 x=0.01, ha="left", fontsize=12, color=TXT)
    fig.savefig(out / "psd.png", dpi=150)
    print(f"\nwrote {out / 'report.txt'}, adev.png, overview.png, psd.png")


if __name__ == "__main__":
    main()
