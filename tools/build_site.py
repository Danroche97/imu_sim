"""Build the static demo site in site/ from a simulated dataset and the docs.

    python tools/build_site.py data/noise_test_6h data/noise_test_72h   # export datasets + rebuild
    python tools/build_site.py --skip-data                              # pages / icons / index only

Produces (all committed, so GitHub Pages only has to serve files):
  site/data/<scenario>.json compact, display-ready results (health, raw rates, PSD, ADEV, fit table)
  site/data/index.json      the datasets the app can switch between (every site/data/*.json present)
  site/learn/*.html         the noise-test guide and MEMS gyro primer, math pre-rendered with KaTeX
  site/icons/*.png          app icons for "Add to Home Screen"
  site/sw.js                cache version stamped from the content hash
"""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from analysis import health                                       # noqa: E402
from analysis.allan import FLICKER, fit_noise, model_adev, oadev  # noqa: E402
from analysis.common import AX, D2R, DPH, UG, Dataset             # noqa: E402
from analysis.filters import envelope, model_asd_one_sided, psd_logbinned, triangular_ma  # noqa: E402

SITE = ROOT / "site"
DISP = {"gyro": (1 / DPH, "deg/h"), "accel": (1e3 / 9.80665, "mg")}


def r(x, sig=5):
    """Round to `sig` significant digits for a compact JSON."""
    a = np.asarray(x, float)
    out = []
    for v in a.ravel():
        if not np.isfinite(v):
            out.append(None)
        else:
            out.append(float(f"{v:.{sig}g}"))
    return out


def dec(x, n):
    x = np.asarray(x)
    step = max(1, len(x) // n)
    return x[::step]


def export(ds, tma_s=60.0, nb=1200):
    t0 = time.time()
    out = {"meta": {
        "scenario": ds.meta["scenario"], "description": ds.meta["description"],
        "duration_s": ds.meta["duration_s"], "fs": ds.fs, "site": ds.meta["site"],
        "table": ds.meta["table"], "gyro": ds.meta.get("gyro", {}),
        "labels": ds.labels, "built_utc": time.strftime("%Y-%m-%d", time.gmtime()),
    }}

    # ---- health
    h = health.run(ds)
    plt.close(h["figure"])
    S = h["series"]
    th = S["th"] / 3600
    k = max(1, len(th) // 1500)
    out["health"] = {
        "checks": h["checks"], "t_stable_s": h["t_stable_s"], "rate_limit": health.THERMAL_RATE_LIMIT_C_PER_MIN,
        "temps": {"t": r(th[::k]),
                  **{f"gyro {ds.labels['gyro'][i]}": r(S["temps_gyro"][::k, i], 6) for i in range(3)},
                  **{f"accel {AX[i]}": r(S["temps_accel"][::k, i], 6) for i in range(3)},
                  "board": r(S["temp_board"][::k], 6)},
        "env": {"t": r(dec(S["t_tr"], 1500) / 3600), "chamber": r(dec(S["chamber"], 1500), 6),
                "ambient": r(dec(S["ambient"], 1500), 6)},
        "rates": {"t": r(th[::k]), **{f"gyro {ds.labels['gyro'][i]}": r(S["rates"][::k, i], 3) for i in range(3)},
                  **{f"accel {AX[i]}": r(S["rates"][::k, 3 + i], 3) for i in range(3)}},
    }
    lo, hi, _ = envelope(S["supply"], nb)
    y, off = triangular_ma(S["supply"], ds.fs_hk, 60.0)
    out["health"]["supply"] = {"t": r((np.arange(nb) + 0.5) * S["th"][-1] / nb / 3600), "lo": r(lo, 6), "hi": r(hi, 6),
                               "tma": r(np.interp((np.arange(nb) + 0.5) * len(S["supply"]) / nb, np.arange(len(y)) + off, y), 6)}
    y, off = triangular_ma(S["wnorm"], 0.1, 600.0)
    out["health"]["norms"] = {"t": r(S["tb"] / 3600), "fnorm_minus_g_ug": r(S["fnorm_minus_g"] / UG, 4),
                              "wnorm_dph": r(S["wnorm"] / DPH, 4),
                              "wnorm_tma_dph": r(np.concatenate([np.full(off, np.nan), y, np.full(len(S["wnorm"]) - off - len(y), np.nan)]) / DPH, 4),
                              "earth_rate_dph": 7.2921150e-5 / DPH}
    T = len(S["dt_ms"]) / ds.fs
    tbin = r((np.arange(nb) + 0.5) * T / nb / 3600)
    dlo, dhi, _ = envelope(S["dt_ms"], nb)
    _, st_hi, _ = envelope(S["status_nonzero"].astype(float), nb)
    eo_lo, eo_hi, _ = envelope(S["enc_outer"], nb)
    ei_lo, ei_hi, _ = envelope(S["enc_inner"], nb)
    ttr = r((np.arange(nb) + 0.5) * S["t_tr"][-1] / nb / 3600)
    _, tn_hi, _ = envelope(S["table_not_inpos"].astype(float), nb)
    out["health"]["timing"] = {"t": tbin, "dt_lo": r(dlo, 7), "dt_hi": r(dhi, 7), "nominal_ms": 1000 / ds.fs,
                               "status": r(st_hi), "table_t": ttr, "table_not_inpos": r(tn_hi)}
    out["health"]["encoder"] = {"t": ttr, "outer_lo": r(eo_lo, 3), "outer_hi": r(eo_hi, 3),
                                "inner_lo": r(ei_lo, 3), "inner_hi": r(ei_hi, 3)}
    print(f"  health {time.time() - t0:.0f} s")
    del h, S                       # drop record-length health arrays before the per-channel work

    # ---- raw rates, PSD, ADEV, fit
    exp = ds.expected()
    n = len(ds.imu)
    zoom0, zn = int(3 * 3600 * ds.fs), int(2 * ds.fs)
    raw, psd, adev, table = [], [], [], []
    truth_eng = None
    if ds.key:
        s = ds.key["scenario"]
        truth_eng = {"gyro": dict(bias=s["gyro"]["bias_deg_per_hr"], N=s["gyro"]["arw_deg_per_rt_hr"],
                                  B=s["gyro"]["bias_inst_deg_per_hr"], K=s["gyro"]["rrw_deg_per_hr_per_rt_hr"]),
                     "accel": dict(bias=s["accel"]["bias_ug"], N=s["accel"]["vrw_m_per_s_per_rt_hr"],
                                   B=s["accel"]["bias_inst_ug"], K=s["accel"]["rrw_ug_per_rt_hr"])}
    conv = {"gyro": dict(bias=(1 / DPH, "deg/h"), N=(60 / D2R, "deg/√h"), B=(1 / DPH, "deg/h"), K=(60 / DPH, "deg/h/√h")),
            "accel": dict(bias=(1 / UG, "µg"), N=(60, "m/s/√h"), B=(1 / UG, "µg"), K=(60 / UG, "µg/√h"))}
    names = {"bias": "Mean residual (bias + misalignment)", "N": "White noise (ARW / VRW)",
             "B": "Bias instability (Allan floor)", "K": "Rate random walk"}
    for sensor in ("gyro", "accel"):
        sc, unit = DISP[sensor]
        for i in range(3):
            cid, lab = f"{sensor}_{AX[i]}", ds.labels[sensor][i]
            x = np.asarray(ds.imu[sensor][:, i], np.float64)
            lo, hi, per = envelope(x, nb)
            # Display TMA from 1 s block means: the same boxcar-twice filter at 1 s steps, which is far
            # finer than a display bin and avoids several record-length temporaries (2 GB each at 72 h).
            bs = int(ds.fs)
            nb1 = len(x) // bs
            y, off = triangular_ma(x[:nb1 * bs].reshape(nb1, bs).mean(1), 1.0, tma_s)
            centers = (np.arange(nb) + 0.5) * per                      # sample index of each display bin
            tma_c = np.interp(centers / ds.fs, np.arange(len(y)) + off + 0.5, y, left=np.nan, right=np.nan)
            # 2 s close-up: full-rate TMA on a local slice
            zt = np.arange(zn) / ds.fs
            zr = x[zoom0:zoom0 + zn]
            pad = int(tma_s * ds.fs)
            ys, offs = triangular_ma(x[zoom0 - pad: zoom0 + zn + pad], ds.fs, tma_s)
            ztma = ys[pad - offs: pad - offs + zn]
            zs = 2  # every 2nd sample (500 per second) keeps the zoom panel light
            raw.append({"id": cid, "sensor": sensor, "label": lab, "unit": unit, "t": r(centers / ds.fs / 3600),
                        "lo": r(lo * sc), "hi": r(hi * sc), "tma": r(tma_c * sc, 6),
                        "zoom_at_h": zoom0 / ds.fs / 3600, "zt": r(zt[::zs]), "zraw": r(zr[::zs] * sc), "ztma": r(ztma[::zs] * sc, 6),
                        "raw_std": float(x.std() * sc), "tma_std": float(np.nanstd(y) * sc)})
            # PSD
            pscale, punit = (1 / DPH, "(deg/h)/√Hz") if sensor == "gyro" else (1 / UG, "µg/√Hz")
            f, P, res = psd_logbinned(x, ds.fs)
            kk = ds.key_si(sensor, i)
            psd.append({"id": cid, "sensor": sensor, "label": lab, "unit": punit, "f": r(f), "asd": r(np.sqrt(P) * pscale),
                        "model": r(model_asd_one_sided(f, *kk) * pscale) if kk else None, "res_hz": res})
            # ADEV + fit
            tau, ad, nt = oadev(x, ds.fs)
            fit = fit_noise(tau, ad, nt)
            ascale, aunit = (1 / DPH, "deg/h") if sensor == "gyro" else (1 / UG, "µg")
            adev.append({"id": cid, "sensor": sensor, "label": lab, "unit": aunit, "tau": r(tau), "adev": r(ad * ascale),
                         "model": r(model_adev(tau, *kk) * ascale) if kk else None,
                         "fit": r(model_adev(tau, fit["N"], fit["B"], fit["K"]) * ascale)})
            est = {"bias": x.mean() - exp[sensor][i], "N": fit["N"], "B": fit["B"] * np.sqrt(FLICKER), "K": fit["K"]}
            for term in ("bias", "N", "B", "K"):
                c, u = conv[sensor][term]
                tv = truth_eng[sensor][term][i] if truth_eng else None
                e = est[term] * c
                table.append({"sensor": sensor, "label": lab, "type": ds.gyro_types.get(AX[i], "") if sensor == "gyro" else "",
                              "term": term, "name": names[term], "unit": u, "estimate": float(f"{e:.4g}"),
                              "truth": tv, "err_pct": (100 * (e - tv) / tv) if tv else None})
            print(f"  {cid} {time.time() - t0:.0f} s")
    out.update(raw={"tma_s": tma_s, "channels": raw}, psd={"channels": psd}, adev={"channels": adev}, results=table)
    return out


# ---------------------------------------------------------------- random vibration export
def export_vibe(path):
    """Display-ready random-vibration results (all numbers from analysis.vibe.analyze, plus short signal excerpts)."""
    from analysis import vibe as V
    t0 = time.time()
    path = Path(path)
    res = V.analyze(path, verbose=False)
    top = res["meta"]
    G = 9.80665
    runs = {}
    for axis, r in res["runs"].items():
        run = V.VibeRun(path / top["runs"][axis])
        sch = r["schedule"]
        full = next(s for s in sch if s["level_db"] == 0)
        fs, fs_c = run.fs, run.fs_c
        acc = np.asarray(run.imu["accel"], np.float64) / G
        gyr = np.asarray(run.imu["gyro"], np.float64) / DPH
        AVG = 10                                                                      # s, display means
        n1 = len(acc) // int(fs * AVG)
        m1 = lambda x: x[: n1 * int(fs * AVG)].reshape(n1, int(fs * AVG), -1).mean(1)
        am, gm = m1(acc), m1(gyr)
        # 0.1 s excerpt at full level: monitor (8 kHz, every 2nd) vs IMU accel (1 kHz), drive axis
        ts = full["t0_s"] + 120.0
        i_c, i_i = int(ts * fs_c), int(ts * fs)
        nexc = 0.1
        mon_x = np.asarray(run.vib["mon_g"][i_c:i_c + int(nexc * fs_c):2, run.ax], float)
        acc_x = acc[i_i:i_i + int(nexc * fs), run.ax]
        gyr_x = gyr[i_i:i_i + int(nexc * fs)]
        hk = run.hk
        th = np.arange(len(hk)) / 10.0
        k = max(1, len(hk) // 600)
        i, tl, tr, rp, fr = r["input"], r["timeline"], r["transmissibility"], r["response"], r["frf_accel"]
        okt = np.asarray(tr["coh"]) > 0.5
        okf = np.asarray(fr["coh"]) > 0.5
        fb, frb = V.logbin(np.asarray(fr["f"]), np.column_stack([fr["mag_db"], fr["phase_deg"], fr["coh"]]), 2, 500, 80)
        runs[axis] = {
            "axis": axis, "fixture": r["fixture"], "schedule": sch, "duration_s": r["duration_s"],
            "input": {"f": r_(i["f"]), "ctrl": r_(i["ctrl_psd"], 4), "ref": r_(np.where(np.asarray(i["ref"]) > 0, i["ref"], np.nan), 4),
                      "tol_lo": r_(np.where(np.asarray(i["tol_lo"]) > 0, i["tol_lo"], np.nan), 4),
                      "tol_hi": r_(np.where(np.asarray(i["tol_hi"]) > 0, i["tol_hi"], np.nan), 4),
                      "cross": [r_(c, 4) for c in i["cross_psd"]], "cross_axes": i["cross_axes"],
                      **{k_: i[k_] for k_ in ("grms_ctrl", "grms_ref", "grms_err_pct", "pct_lines_in_tol", "max_dev_db",
                                              "df_hz", "n_averages", "dof", "cross_pct")},
                      "ci90_db": [float(10 * np.log10(c)) for c in i["ci90_factor"]]},
            "timeline": {"t": r_(tl["t"]), "ctrl": r_(tl["ctrl"], 4), "mon": r_(tl["mon"], 4), "cross": r_(tl["cross"], 4)},
            "pdf": {"x": r_(r["pdf"]["x"]), "measured": r_(np.where(np.asarray(r["pdf"]["measured"]) > 0, r["pdf"]["measured"], np.nan), 4),
                    "gauss": r_(r["pdf"]["gauss"], 4), **{k_: r["pdf"][k_] for k_ in ("kurtosis", "skewness", "crest_factor", "n")}},
            "trans": {"f": r_(tr["f"]), "mag": r_(np.where(okt, tr["mag"], np.nan), 4), "fit": r_(tr["fit"], 4), "coh": r_(tr["coh"], 3),
                      **{k_: tr[k_] for k_ in ("fn_fit", "Q_fit", "grms_mon", "amplification_pct")}},
            "levels": r["levels"],
            "rect": {"g2": r["rectification"]["g2"], "d_accel_ug": r["rectification"]["d_accel_ug"],
                     "d_gyro_dph": r["rectification"]["d_gyro_dph"],
                     "accel_vre": r["rectification"]["accel_vre_ug_per_g2"], "gyro_g2": r["rectification"]["gyro_g2_dph_per_g2"]},
            "shift": r["shift"],
            "resp": {"f": r_(rp["f"]), "accel_quiet": [r_(x, 4) for x in rp["accel_quiet"]], "accel_vibe": [r_(x, 4) for x in rp["accel_vibe"]],
                     "gyro_quiet": [r_(x, 4) for x in rp["gyro_quiet"]], "gyro_vibe": [r_(x, 4) for x in rp["gyro_vibe"]],
                     "f_mon": r_(rp["f_mon"]), "mon": r_(rp["mon_psd"], 4), "nyquist_hz": rp["nyquist_hz"]},
            "frf": {"f": r_(fb), "mag_db": r_(np.where(frb[:, 2] > 0.5, frb[:, 0], np.nan), 4),
                    "phase_deg": r_(np.where(frb[:, 2] > 0.5, frb[:, 1], np.nan), 4), "coh": r_(frb[:, 2], 3), "delay_ms": fr["delay_ms"]},
            "gsens": r["gsens"], "health": r["health"], "truth": r.get("truth"),
            "means": {"avg_s": AVG, "t": r_((np.arange(n1) + 0.5) * AVG), "accel_mg": [r_((am[:, j] - am[: int(sch[0]["t1_s"] / AVG), j].mean()) * 1e3, 4) for j in range(3)],
                      "gyro_dph": [r_(gm[:, j] - gm[: int(sch[0]["t1_s"] / AVG), j].mean(), 4) for j in range(3)]},
            "excerpt": {"t_ms": r_(np.arange(len(mon_x)) * 2e3 / fs_c), "mon": r_(mon_x, 4),
                        "t_imu_ms": r_(np.arange(len(acc_x)) * 1e3 / fs), "accel": r_(acc_x, 4),
                        "gyro": [r_(gyr_x[:, j] - gm[: int(sch[0]["t1_s"] / AVG), j].mean(), 4) for j in range(3)], "at_s": ts},
            "temps": {"t": r_(th[::k]), **{f"gyro {AX[j]}": r_(np.asarray(hk["temp_gyro"][::k, j], float), 4) for j in range(3)},
                      "board": r_(np.asarray(hk["temp_board"][::k], float), 4)},
        }
    out = {"meta": {"scenario": top["scenario"], "kind": "vibe", "description": top["description"],
                    "duration_s": float(sum(r["duration_s"] for r in res["runs"].values())), "run_s": float(next(iter(res["runs"].values()))["duration_s"]),
                    "profile": top["profile"], "spec_limits": top["spec_limits"], "gyro": top["gyro"], "site": top["site"],
                    "imu_output_filter": top.get("imu_output_filter"), "rates_hz": top["rates_hz"],
                    "built_utc": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())},
           "checks": res["checks"], "runs": runs}
    print(f"vibe export {time.time() - t0:.0f} s")
    return V.to_jsonable(out)


def export_thermal(cal_path, check_path):
    """Display-ready thermal step test: calibration fits + check run (numbers from analysis.thermal)."""
    from analysis import thermal as TH
    t0 = time.time()
    cal = TH.calibrate(cal_path)
    chk = TH.check(check_path, json.loads(json.dumps(TH.to_jsonable(cal["coef"]))))
    sign = lambda pl: [p["approach"] for p in pl]

    def temps(T, step=4):
        return {"t_h": r_(np.asarray(T["t_h"])[::step], 5), "chamber": r_(np.asarray(T["chamber"])[::step], 4),
                "gyro": [r_(np.asarray(T["gyro"])[::step, j], 4) for j in range(3)],
                "accel": [r_(np.asarray(T["accel"])[::step, j], 4) for j in range(3)],
                "rate": [r_(np.asarray(T["rate_gyro"])[::step, j], 3) for j in range(3)]}

    def vs_T(Tp, yp, appr, fit_fn, truth_T=None, truth_y=None):
        """Plateau points split by approach + fit and truth curves on one merged temperature grid."""
        grid = np.linspace(-40, 92, 67)
        x = np.unique(np.r_[np.round(Tp, 3), grid])
        pt = {k: np.full(len(x), np.nan) for k in ("down", "up", "hold")}
        for T_, y_, a_ in zip(np.round(Tp, 3), yp, appr):
            pt[a_ if a_ in pt else "hold"][np.searchsorted(x, T_)] = y_
        out = {"x": r_(x, 5), "cool": r_(pt["down"], 5), "heat": r_(pt["up"], 5), "start": r_(pt["hold"], 5)}
        if fit_fn is not None:
            out["fit"] = r_(np.where((x >= Tp.min() - 8) & (x <= Tp.max() + 3), fit_fn(x), np.nan), 5)
        if truth_y is not None:
            out["truth"] = r_(np.interp(x, truth_T, truth_y), 5)
        return out

    calv = {}
    for s in ("gyro", "accel"):
        f, c = cal["fits"][s], cal["coef"][s]
        tr = cal.get("truth", {}).get(s)
        ap = sign(cal["plateaus"])
        calv[s] = {
            "bias": [vs_T(f["T"][:, j], f["b"][:, j], ap, lambda x, j=j: np.polyval(c["bias_poly"][j], x - 25),
                          tr["T"] if tr else None, tr["bias"][:, j] if tr else None) for j in range(3)],
            "sf": [vs_T(f["T"][:, j], f["sf_ppm"][:, j], ap,
                        (lambda x, j=j: np.polyval(c["sf_poly_ppm"][j], x - 25)) if c["sf_poly_ppm"][j] else None,
                        tr["T"] if tr else None, tr["sf_ppm"][:, j] if tr else None) for j in range(3)],
            "resid": [vs_T(f["T"][:, j], f["bias_resid"][:, j], ap, None) for j in range(3)],
            "mis": {"T": r_(f["T"][:, 0], 4), "K": {f"{AX[i]}{AX[k]}": r_(f["K"][:, i, k] * 1e6, 6) for i in range(3) for k in range(3) if i != k},
                    "truth": {f"{AX[i]}{AX[k]}": float(tr["misalignment_urad"][i][k]) for i in range(3) for k in range(3) if i != k} if tr else None},
            "coef": c,
            "truth_th": json.loads((Path(cal_path) / "answer_key.json").read_text())["scenario"][s]["thermal"] if tr else None,
            "truth": {"rate_coeff": tr["rate_coeff"], "hysteresis_half_width": tr["hysteresis_half_width"],
                      "bias25": tr["bias"][np.argmin(np.abs(tr["T"] - 25))].tolist()} if tr else None,
        }
        sf = cal["soak_fit"][s]
        k = max(1, len(sf["rate"]) // 700)
        calv[s]["rate_fit"] = [{"x": r_(np.sort(sf["rate"][::k, j]), 4), "y": r_(sf["resid"][::k, j][np.argsort(sf["rate"][::k, j])], 4)} for j in range(3)]
    plat = [{"setpoint_c": p["setpoint_c"], "approach": p["approach"], "T_gyro": r_(p["gyro"]["T"], 4), "T_accel": r_(p["accel"]["T"], 4),
             "rate_at_start": p["rate_at_start"], "meas_drift": p["meas_drift"]} for p in cal["plateaus"]]

    chkv = {}
    for s, u in (("gyro", 1 / TH.DPH), ("accel", 1 / TH.UG)):
        Tk = np.array([p[s]["T"] for p in chk["comp"]])
        o = np.argsort(Tk[:, 0])
        g = lambda ests, q: np.array([(p[s]["b"] * u) if q == "b" else (np.diag(p[s]["K"]) - 1) * 1e6 for p in ests])[o]
        chkv[s] = {"T": [r_(Tk[o, j], 4) for j in range(3)], "setpoint_c": [chk["meta"]["plateaus"][i]["setpoint_c"] for i in o],
                   "bias_raw": [r_(g(chk["raw"], "b")[:, j], 5) for j in range(3)], "bias_comp": [r_(g(chk["comp"], "b")[:, j], 5) for j in range(3)],
                   "sf_raw": [r_(g(chk["raw"], "sf")[:, j], 5) for j in range(3)], "sf_comp": [r_(g(chk["comp"], "sf")[:, j], 5) for j in range(3)],
                   "floor": chk.get("floor", {}).get(s)}
        Kc = np.array([p[s]["K"] for p in chk["comp"]])
        chkv[s]["mis_comp_urad"] = float(np.nanmax(np.abs(Kc * (1 - np.eye(3)))) * 1e6)
    sk = chk["soak"]
    k = max(1, len(sk["t"]) // 1400)
    soak = {"t_h": r_(sk["t"][::k] / 3600, 5)}
    for s in ("gyro", "accel"):
        for v in ("raw", "comp", "comp_norate"):
            soak[f"{s}_{v}"] = [r_(sk[f"{s}_{v}"][::k, j], 4) for j in range(3)]
    tr = chk.get("truth")
    out = {"meta": {"scenario": "thermal_steps", "kind": "thermal", "description": cal["meta"]["description"],
                    "duration_s": float(cal["meta"]["duration_s"] + chk["meta"]["duration_s"]),
                    "cal_s": float(cal["meta"]["duration_s"]), "check_s": float(chk["meta"]["duration_s"]),
                    "cal_setpoints": [p["setpoint_c"] for p in cal["meta"]["plateaus"]],
                    "check_setpoints": [p["setpoint_c"] for p in chk["meta"]["plateaus"]],
                    "chamber": cal["meta"]["chamber"], "measure": cal["meta"]["measure"], "spec_limits": cal["meta"]["spec_limits"],
                    "gyro": cal["meta"]["gyro"], "built_utc": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())},
           "checks": [dict(c, run="cal") for c in cal["checks"]] + [dict(c, run="check") for c in chk["checks"]],
           "cal": {"temps": temps(cal["temps"]), "plateaus": plat, **calv},
           "check": {"temps": temps(chk["temps"]), "soak": soak, **chkv,
                     "turn_on": tr["turn_on"] if tr else None}}
    print(f"thermal export {time.time() - t0:.0f} s")
    return TH.to_jsonable(out)


def export_thermal_ramp(ramp_path, cal_path, check_path):
    """Display-ready thermal ramp test: static ramp calibration, compared with the step calibration on the same check run."""
    from analysis import thermal as TH
    from analysis import thermal_ramp as TR
    t0 = time.time()
    step = json.loads((Path(cal_path) / "coefficients.json").read_text())
    res = TR.analyze(ramp_path, step, check_path)
    rows, coef, m = res["rows"], res["coef"], res["meta"]
    d = np.array([rw["dir"] for rw in rows])
    t_h = np.array([rw["t"] for rw in rows]) / 3600
    T = res["temps"]
    k = 4
    temps = {"t_h": r_(np.asarray(T["t_h"])[::k], 5), "chamber": r_(np.asarray(T["chamber"])[::k], 4),
             "gyro": [r_(np.asarray(T["gyro"])[::k, j], 4) for j in range(3)],
             "rate": [r_(np.asarray(T["rate_gyro"])[::k, j], 3) for j in range(3)]}
    use_g = np.array([rw["use_gyro"] for rw in rows])
    lag = {"t_h": r_(t_h, 5), "lag": r_(np.where(use_g, res["lag"]["lag_c"], np.nan), 4), "lag_out": r_(np.where(~use_g, res["lag"]["lag_c"], np.nan), 4)}
    tr = res.get("truth", {})
    cal = {}
    for s in ("gyro", "accel"):
        f, c = res["fits"][s], coef[s]
        use = f["use"]
        grid = np.linspace(-36, 93, 66)
        per = []
        for j in range(3):
            Tp, bp = np.round(f["T"][:, j], 3), f["bias_pts"][:, j]
            x = np.unique(np.r_[Tp, grid])
            idx = np.searchsorted(x, Tp)
            pts = {n: np.full(len(x), np.nan) for n in ("cool", "heat", "start", "out")}
            for i_, b_, dd, u_ in zip(idx, bp, d, use):
                pts["out" if not u_ else "cool" if dd < 0 else "heat" if dd > 0 else "start"][i_] = b_
            rng = (x >= f["T"][use, j].min() - 2) & (x <= f["T"][use, j].max() + 2)
            v = {"x": r_(x, 5), **{n: r_(a_, 5) for n, a_ in pts.items()},
                 "ramp": r_(np.where(rng, np.polyval(c["bias_poly"][j], x - 25), np.nan), 5),
                 "step": r_(np.where(rng, np.polyval(step[s]["bias_poly"][j], x - 25), np.nan), 5)}
            if s in tr:
                v["truth"] = r_(np.interp(x, tr[s]["T"], tr[s]["bias"][:, j]), 5)
            v["resid"] = r_(np.where(use, f["resid"][:, j], np.nan), 4)
            v["resid_out"] = r_(np.where(~use, f["resid"][:, j], np.nan), 4)
            per.append(v)
        sg = res.get("sigma", {}).get(s)
        terms = {"ramp": {"rate": c["rate_coeff"], "hyst": [abs(v) for v in c["hysteresis_half_width"]],
                          "tc1": [p[2] for p in c["bias_poly"]], "b25": [p[3] for p in c["bias_poly"]],
                          "rate_sd": sg["rate"] if sg else None, "hyst_sd": sg["hyst"] if sg else None,
                          "tc1_sd": sg["tc1"] if sg else None, "b25_sd": sg["bias25"] if sg else None, "rms": f["resid_rms"]},
                 "step": {"rate": step[s]["rate_coeff"], "hyst": [abs(v) for v in step[s]["hysteresis_half_width"]],
                          "tc1": [p[2] for p in step[s]["bias_poly"]], "b25": [p[3] for p in step[s]["bias_poly"]],
                          "hyst_sd": step[s].get("hysteresis_sigma_wander")}}
        if s in tr:
            key = json.loads((Path(ramp_path) / "answer_key.json").read_text())["scenario"][s]["thermal"]
            kk = "deg_per_hr" if s == "gyro" else "ug"
            terms["truth"] = {"rate": tr[s]["rate_coeff"], "hyst": tr[s]["hysteresis_half_width"],
                              "tc1": key[f"bias_tc1_{kk}_per_c"], "b25": key[f"bias_{kk}"]}
        if s == "accel":
            terms["sf"] = {"ramp": c["sf_poly_ppm"], "step": step[s]["sf_poly_ppm"],
                           "truth": [[key["sf_tc2_ppm_per_c2"][j], key["sf_tc1_ppm_per_c"][j], key["sf_ppm"][j]] for j in range(3)] if s in tr else None}
        cal[s] = {"axes": per, "terms": terms, "vs_truth": {n: v[s] for n, v in res.get("vs_truth", {}).items()}}
    cmp_ = {}
    for s, u in (("gyro", 1 / TH.DPH), ("accel", 1 / TH.UG)):
        out = {}
        for name, R in (("ramp", res["check_ramp"]), ("step", res["check_step"])):
            Tk = np.array([p[s]["T"] for p in R["comp"]])
            o = np.argsort(Tk[:, 0])
            b = np.array([p[s]["b"] * u for p in R["comp"]])[o]
            out[name] = {"bias": [r_(b[:, j], 5) for j in range(3)], "floor": R.get("floor", {}).get(s),
                         "sf": [r_(((np.array([np.diag(p[s]["K"]) for p in R["comp"]])[o, j]) - 1) * 1e6, 5) for j in range(3)]}
            out["T"] = [r_(Tk[o, j], 4) for j in range(3)]
            out["setpoint_c"] = [R["meta"]["plateaus"][i]["setpoint_c"] for i in o]
        cmp_[s] = out
    cmp_["turn_on"] = res["check_ramp"].get("truth", {}).get("turn_on")
    out = {"meta": {"scenario": "thermal_ramp", "kind": "thermal_ramp", "description": m["description"], "duration_s": float(m["duration_s"]),
                    "legs": m["legs"], "measure": m["measure"], "spec_limits": m["spec_limits"], "chamber": m["chamber"],
                    "step_cal_s": float(json.loads((Path(cal_path) / "test_meta.json").read_text())["duration_s"]),
                    "check_s": float(res["check_ramp"]["meta"]["duration_s"]), "excl_c": TR.EXCL_C,
                    "lag": {k_: v for k_, v in res["lag"].items() if k_ != "lag_c"}, "rate_hyst_corr": coef["rate_hyst_correlation"],
                    "n_rows": len(rows), "n_out": int((~use_g).sum()), "gyro": m["gyro"],
                    "built_utc": time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime())},
           "checks": res["checks"], "temps": temps, "lag": lag, "cal": cal, "compare": cmp_}
    print(f"thermal ramp export {time.time() - t0:.0f} s")
    return TH.to_jsonable(out)


def r_(x, sig=5):
    return r(x, sig)


# ---------------------------------------------------------------- learn pages
LEARN_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{title} · IMU Noise Lab</title>
<meta name="theme-color" content="#1d4f91">
<link rel="manifest" href="../manifest.webmanifest">
<link rel="apple-touch-icon" href="../icons/apple-touch-icon.png">
<link rel="stylesheet" href="../vendor/katex/katex.min.css">
<link rel="stylesheet" href="../app.css">
</head>
<body class="doc">
<header class="topbar"><a class="back" href="../index.html#learn">‹ Learn</a><span class="topbar-title">{title}</span></header>
<main class="prose">
{body}
</main>
<footer class="foot">Educational material for a simulated IMU noise test. Source: <a href="https://github.com/Danroche97/imu_sim">github.com/Danroche97/imu_sim</a></footer>
<script>if ("serviceWorker" in navigator) navigator.serviceWorker.register("../sw.js");</script>
</body>
</html>
"""


def build_learn():
    import markdown
    from pymdownx import arithmatex, slugs
    learn = SITE / "learn"
    learn.mkdir(parents=True, exist_ok=True)
    if (learn / "figures").exists():
        shutil.rmtree(learn / "figures")
    shutil.copytree(ROOT / "docs" / "figures", learn / "figures", ignore=shutil.ignore_patterns("*.py"))
    pages = []
    for name in ("noise_test_guide", "random_vibe_guide", "thermal_test_guide", "mems_gyro_primer"):
        src = (ROOT / "docs" / f"{name}.md").read_text()
        src = re.sub(r"\(([a-z_]+)\.md(#[^)]*)?\)", lambda m: f"({m.group(1)}.html{m.group(2) or ''})", src)
        md = markdown.Markdown(extensions=[
            "tables", "toc", "pymdownx.arithmatex", "pymdownx.superfences", "pymdownx.tasklist", "pymdownx.betterem"],
            extension_configs={
                "toc": {"slugify": slugs.slugify(case="lower", percent_encode=False)},
                "pymdownx.arithmatex": {"generic": True},
                "pymdownx.superfences": {"custom_fences": [
                    {"name": "math", "class": "arithmatex", "format": arithmatex.arithmatex_fenced_format(which="generic")}]},
            })
        body = md.convert(src)
        body = body.replace("<table>", '<div class="table-wrap"><table>').replace("</table>", "</table></div>")
        title = re.search(r"^# (.+)$", src, re.M).group(1)
        (learn / f"{name}.html").write_text(LEARN_TEMPLATE.format(title=title, body=body))
        pages.append(str(learn / f"{name}.html"))
    subprocess.run(["node", str(ROOT / "tools" / "render_math.mjs"), *pages], check=True, cwd=ROOT / "tools")


# ---------------------------------------------------------------- icons
def build_icons():
    icons = SITE / "icons"
    icons.mkdir(parents=True, exist_ok=True)
    for size, name, pad in ((512, "icon-512.png", 0.0), (192, "icon-192.png", 0.0),
                            (180, "apple-touch-icon.png", 0.0), (512, "icon-maskable-512.png", 0.12)):
        fig = plt.figure(figsize=(1, 1), dpi=size)
        ax = fig.add_axes([0, 0, 1, 1])
        ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
        ax.add_patch(plt.Rectangle((0, 0), 1, 1, color="#1d4f91"))
        s = 1 - 2 * pad
        tau = np.logspace(-3, 4, 200)
        y = np.log10(np.sqrt(1 / tau + 0.4 + tau / 3000))
        xs = pad + s * (0.14 + 0.72 * (np.log10(tau) + 3) / 7)
        ys = pad + s * (0.30 + 0.45 * (y - y.min()) / (y.max() - y.min()))
        ax.plot(xs, ys, color="white", lw=size / 40, solid_capstyle="round")
        ax.plot([pad + s * 0.14, pad + s * 0.86], [pad + s * 0.2] * 2, color="#9cc3f0", lw=size / 110, solid_capstyle="round")
        ax.plot([pad + s * 0.14] * 2, [pad + s * 0.2, pad + s * 0.82], color="#9cc3f0", lw=size / 110, solid_capstyle="round")
        fig.savefig(icons / name, dpi=size)
        plt.close(fig)


def build_index():
    """List every exported dataset for the app's run-length switch; the longest is the default."""
    sets = []
    for p in sorted((SITE / "data").glob("*.json")):
        if p.name == "index.json":
            continue
        m = json.loads(p.read_text())["meta"]
        hrs = m["duration_s"] / 3600
        if m.get("kind") == "thermal":
            sets.append({"id": m["scenario"], "file": p.name, "kind": "thermal", "label": "Steps", "duration_s": m["duration_s"],
                         "title": "Thermal step test: calibration and check run"})
        elif m.get("kind") == "thermal_ramp":
            sets.append({"id": m["scenario"], "file": p.name, "kind": "thermal_ramp", "label": "Ramp", "duration_s": m["duration_s"],
                         "title": "Thermal ramp test: static calibration, compared with the step test"})
        elif m.get("kind") == "vibe":
            sets.append({"id": m["scenario"], "file": p.name, "kind": "vibe", "label": "Vibe", "duration_s": m["duration_s"],
                         "title": f"Random vibration test ({m['profile']['name']}, {m['profile']['grms']:.2f} grms)"})
        else:
            sets.append({"id": m["scenario"], "file": p.name, "kind": "noise", "label": f"{hrs:g} h", "duration_s": m["duration_s"],
                         "title": f"{hrs:g}-hour static noise test"})
    sets.sort(key=lambda s: ({"noise": 0, "vibe": 1, "thermal": 2, "thermal_ramp": 3}[s["kind"]], s["duration_s"]))
    noise = [s for s in sets if s["kind"] == "noise"]
    (SITE / "data" / "index.json").write_text(json.dumps(
        {"datasets": sets, "default": (noise or sets)[-1]["id"] if sets else None}, indent=1))
    print("datasets:", ", ".join(s["label"] for s in sets))


def stamp_sw():
    h = hashlib.sha256()
    for p in sorted(SITE.rglob("*")):
        if p.is_file() and p.name != "sw.js":
            h.update(p.read_bytes())
    sw = SITE / "sw.js"
    sw.write_text(re.sub(r'const VERSION = "[^"]*";', f'const VERSION = "{h.hexdigest()[:12]}";', sw.read_text()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("datasets", type=Path, nargs="*", help="dataset folders to export (others already in site/data are kept)")
    ap.add_argument("--skip-data", action="store_true", help="only rebuild learn pages / icons / index")
    a = ap.parse_args()
    (SITE / "data").mkdir(parents=True, exist_ok=True)
    if not a.skip_data:
        metas = {d: json.loads((Path(d) / "test_meta.json").read_text()) for d in a.datasets}
        th = {m.get("run"): d for d, m in metas.items() if m.get("kind") == "thermal"}
        for d in a.datasets:
            kind = metas[d].get("kind", "noise")
            if kind == "thermal":
                if metas[d].get("run") not in ("cal", "ramp"):
                    continue
                if "check" not in th or "cal" not in th:
                    raise SystemExit("thermal export needs the cal and check dataset folders (and the ramp folder for the ramp test)")
                res = export_thermal(d, th["check"]) if metas[d]["run"] == "cal" else export_thermal_ramp(d, th["cal"], th["check"])
            else:
                res = export_vibe(d) if kind == "vibe" else export(Dataset(d))
            out = SITE / "data" / f"{res['meta']['scenario']}.json"
            out.write_text(json.dumps(res, separators=(",", ":"), allow_nan=False))
            print(f"{out.name} {out.stat().st_size / 1e3:.0f} kB")
    build_index()
    build_learn()
    build_icons()
    stamp_sw()
    print("site built ->", SITE)


if __name__ == "__main__":
    main()
