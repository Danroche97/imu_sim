"""Analyse a static noise-test dataset.

    python -m analysis.noise_report data/noise_test_6h [--start-s 2700] [--tma-s 60]

Order of work (each step only makes sense if the previous one passed):
  1. health checks on the whole record: counters, timing, status, temperatures, supply,
     table, |f| = g and |w| ~ Earth rate                                -> health.png
  2. raw rates with a triangular moving average                         -> raw_rates.png
  3. noise analysis on the (optionally trimmed) record: PSD and Allan   -> psd.png, adev.png
  4. N / B / K fit and mean residual vs. truth, scored against the answer key if present
                                                                        -> report.txt, report.json
"""
import argparse
import json
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import numpy as np

from analysis import health, plots
from analysis.allan import FLICKER, fit_noise, oadev
from analysis.common import AX, D2R, DPH, UG, Dataset

CONV = {"gyro": dict(bias=1 / DPH, N=60 / D2R, B=1 / DPH, K=60 / DPH,
                     u=("deg/h", "deg/rt-h", "deg/h", "deg/h/rt-h")),
        "accel": dict(bias=1 / UG, N=60, B=1 / UG, K=60 / UG,
                      u=("ug", "m/s/rt-h", "ug", "ug/rt-h"))}


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("dataset", type=Path)
    p.add_argument("--out", type=Path)
    p.add_argument("--start-s", type=float, default=0.0,
                   help="skip this many seconds after power-on (e.g. warm-up) for the noise analysis")
    p.add_argument("--tma-s", type=float, default=60.0, help="triangular moving-average span for raw_rates.png")
    a = p.parse_args()
    out = a.out or a.dataset
    out.mkdir(parents=True, exist_ok=True)
    ds = Dataset(a.dataset)
    lines = []

    # 1. health
    h = health.run(ds)
    h["figure"].savefig(out / "health.png", dpi=130)
    lines.append("HEALTH / SANITY CHECKS")
    for c in h["checks"]:
        lines.append(f"  [{c['status']}] {c['check']}: {c['detail']}")
    if any(c["check"] == "IMU sequence continuity" and c["status"] == "WARN" for c in h["checks"]):
        print("\n".join(lines))
        raise SystemExit("sequence gaps: fix before Allan/PSD analysis")

    # 2. raw rates (whole record)
    fig, raw_stats = plots.raw_rates(ds, tma_s=a.tma_s)
    fig.savefig(out / "raw_rates.png", dpi=110)

    # 3-4. noise analysis on trimmed record
    exp = ds.expected()
    ds.imu = ds.imu[int(a.start_s * ds.fs):]
    lines.append(f"\nNOISE ANALYSIS on t >= {a.start_s:g} s ({len(ds.imu) / ds.fs / 3600:.2f} h)")
    rep = {"health": h["checks"], "start_s": a.start_s, "raw_stats": raw_stats, "gyro": {}, "accel": {}}
    curves = {}
    for sensor in ("gyro", "accel"):
        curves[sensor] = []
        for i in range(3):
            x = np.asarray(ds.imu[sensor][:, i], dtype=np.float64)
            tau, ad, nt = oadev(x, ds.fs)
            fit = fit_noise(tau, ad, nt)
            curves[sensor].append((tau, ad, fit))
            rep[sensor][AX[i]] = {"mean_minus_expected": float(x.mean() - exp[sensor][i]),
                                  "adev_min": float(ad.min()), "tau_at_min_s": float(tau[ad.argmin()]),
                                  "N": fit["N"], "B_floor": fit["B"] * np.sqrt(FLICKER), "K": fit["K"]}
            if sensor == "gyro" and ds.gyro_types.get(AX[i]):
                rep[sensor][AX[i]]["element_type"] = ds.gyro_types[AX[i]]
    plots.psd(ds).savefig(out / "psd.png", dpi=150)
    plots.adev(ds, curves).savefig(out / "adev.png", dpi=150)

    truth_eng = None
    if ds.key:
        s = ds.key["scenario"]
        truth_eng = {"gyro": dict(bias=s["gyro"]["bias_deg_per_hr"], N=s["gyro"]["arw_deg_per_rt_hr"],
                                  B=s["gyro"]["bias_inst_deg_per_hr"], K=s["gyro"]["rrw_deg_per_hr_per_rt_hr"]),
                     "accel": dict(bias=s["accel"]["bias_ug"], N=s["accel"]["vrw_m_per_s_per_rt_hr"],
                                   B=s["accel"]["bias_inst_ug"], K=s["accel"]["rrw_ug_per_rt_hr"])}
    for sensor in ("gyro", "accel"):
        c = CONV[sensor]
        lines.append(f"\n{sensor.upper()}  (bias [{c['u'][0]}], white [{c['u'][1]}], "
                     f"bias-inst floor [{c['u'][2]}], RRW [{c['u'][3]}])")
        lines.append(f"  {'axis':8} {'term':6} {'estimate':>11} {'truth':>11} {'err %':>7}")
        for i, axn in enumerate(AX):
            r = rep[sensor][axn]
            est = dict(bias=r["mean_minus_expected"] * c["bias"], N=r["N"] * c["N"],
                       B=r["B_floor"] * c["B"], K=r["K"] * c["K"])
            r["eng"] = est
            for term in ("bias", "N", "B", "K"):
                tv = truth_eng[sensor][term][i] if truth_eng else float("nan")
                err = 100 * (est[term] - tv) / tv if truth_eng else float("nan")
                lines.append(f"  {ds.labels[sensor][i]:8} {term:6} {est[term]:11.4f} {tv:11.4f} {err:7.1f}")
    rep["note"] = ("'bias' = mean output minus truth transformed with the NOMINAL mounting matrix. "
                   "In a single static position it also absorbs fixture misalignment x gravity "
                   "(~1 mrad -> ~1000 ug on horizontal accel axes); separate them with a multi-position test.")
    txt = "\n".join(lines)
    print(txt)
    (out / "report.json").write_text(json.dumps(rep, indent=2, default=float))
    (out / "report.txt").write_text(txt + "\n\n" + rep["note"] + "\n")
    print(f"\nwrote report.txt/json, health.png, raw_rates.png, psd.png, adev.png -> {out}")


if __name__ == "__main__":
    main()
