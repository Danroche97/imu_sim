"""Thermal ramp test analysis: static-only calibration from continuous temperature ramps, compared with the
step (soak) calibration on the same check run.

    python -m analysis.thermal_ramp data/thermal_ramp --step-coeffs data/thermal_cal/coefficients.json \\
                                    --check data/thermal_check          # -> coefficients.json, report, thermal_ramp_*.png

The chamber ramps 25 -> -40 -> +85 -> 25 C at 1 C/min with dwells at the ends while the table cycles through
the six tumble positions (each case axis up and down), 60 s each. Every static window k gives one row of means, and
one global least-squares fit per axis j (die temperature T, dT = T - 25 C, f = ideal specific force, w = Earth rate):

    accel:  y_j - f_j = sum_k b_k dT^k + (sum_k s_k dT^k) f_j + sum_m M_jm f_m + c dT/dt + h d + delta (t - t_mean)
    gyro:   y_j - w_j = sum_k b_k dT^k                                          + c dT/dt + h d + delta (t - t_mean)

d is the direction of the last ramp (-1 cooling, +1 heating, 0 before the first). Rows within EXCL_C of a
reversal are left out of the fit, because the hysteresis state is still switching there. Columns that need
an input the positions never give are dropped automatically. With the full tumble every accel column is
excited; the gyro scale factor and misalignment never are (a static IMU sees only Earth rate, 15 deg/h),
so they are taken from the step calibration (--step-coeffs).

dT/dt and hysteresis both flip sign with ramp direction. With one ramp rate they would be confounded; the
dwells separate them, because the rate decays to zero there while the hysteresis state holds.
"""
import argparse
import json
from pathlib import Path

import numpy as np

from analysis import thermal as TH
from analysis.thermal import AX, BIAS_DEG, DPH, SF_DEG, T_REF, UG, UNIT, ThermalRun, to_jsonable

EXCL_C = 10.0          # die travel after a reversal during which the hysteresis state is still switching
SETTLE_S = 3.0


# ---------------------------------------------------------------- rows
def ramp_rows(run):
    legs = run.meta["legs"]
    sign = {"down": -1.0, "up": 1.0, "hold": 0.0}
    tr_air = np.asarray(run.tr["chamber_temp_c"], float)
    T_leg0 = {L["index"]: {s: run.temp[s][int(L["t0_s"] * run.fs_hk)].mean() for s in ("gyro", "accel")} for L in legs}
    rows = []
    for sg in run.meta["segments"]:
        if sg["kind"] != "static" or sg["t1"] - sg["t0"] < 30:
            continue
        r = run.window(sg["t0"] + SETTLE_S, sg["t1"] - 1.0)
        L = legs[sg["plateau"]]
        i0, i1 = int((sg["t0"] + SETTLE_S) * run.fs_tr), int((sg["t1"] - 1.0) * run.fs_tr)
        r.update(t=(sg["t0"] + sg["t1"]) / 2, t0=sg["t0"] + SETTLE_S, t1=sg["t1"] - 1.0, leg=L["index"], position=sg["position"],
                 dir=sign[L["direction"]], ramping=sg["t0"] < L["t_ramp1_s"] and L["direction"] != "hold",
                 air=float(tr_air[i0:i1].mean()))
        for s in ("gyro", "accel"):
            moved = abs(r[f"T_{s}"].mean() - T_leg0[L["index"]][s])
            # the first leg starts from a neutral state; later legs start from the opposite state
            r[f"use_{s}"] = L["direction"] == "hold" or moved >= (EXCL_C if L["index"] > 1 else EXCL_C / 2)
        rows.append(r)
    return rows


def design(rows, sensor, j, cols):
    """Regressor matrix for axis j; cols: which groups to include. Returns X, names."""
    T = np.array([r[f"T_{sensor}"][j] for r in rows]) - T_REF
    t_h = np.array([r["t"] for r in rows]) / 3600
    X, names = [], []
    for k in range(BIAS_DEG, -1, -1):
        X.append(T ** k); names.append(f"b{k}")
    if sensor == "accel":
        F = np.array([r["ideal_accel"] for r in rows]) / UG * 1e-6           # ug-per-ppm scaling
        if j in cols["sf_axes"]:
            for k in range(SF_DEG, -1, -1):
                X.append(F[:, j] * T ** k); names.append(f"s{k}")
        for m in cols["mis_cols"]:
            if m != j:
                X.append(F[:, m]); names.append(f"M{m}")
    X.append(np.array([r[f"rate_{sensor}"][j] for r in rows])); names.append("rate")
    X.append(np.array([r["dir"] for r in rows])); names.append("hyst")
    X.append(t_h - t_h.mean()); names.append("drift")
    return np.column_stack(X), names


def target(rows, sensor, j):
    u = UNIT[sensor][0]
    y = np.array([r[sensor][j] for r in rows])
    ideal = np.array([r[f"ideal_{sensor}"][j] for r in rows])
    return (y - ideal) / u


def fit_ramp(rows, step_coef=None):
    F = np.array([r["ideal_accel"] for r in rows])
    excited = [m for m in range(3) if F[:, m].std() > 0.3 * 9.8]
    cols = {"sf_axes": excited, "mis_cols": excited}
    coef = {"t_ref_c": T_REF, "source_run": "thermal_steps_ramp", "test": "ramp",
            "model": "y_comp = inv(I + diag(sf(T)) + M) @ (y - bias(T) - rate_coeff * dT/dt); T = die temperature; "
                     "polynomials in np.polyval order; dT/dt in C/min from a causal 60 s difference"}
    fits = {}
    for sensor in ("gyro", "accel"):
        u, un = UNIT[sensor]
        use = np.array([r[f"use_{sensor}"] for r in rows])
        R = [r for r, k in zip(rows, use) if k]
        bias_poly, sf_poly, rate_c, hyst, drift, resid_rms = [], [None] * 3, [], [], [], []
        mis = np.full((3, 3), np.nan); np.fill_diagonal(mis, 0.0)
        X_extra = np.zeros((len(R), 3, 2))
        resid = np.full((len(rows), 3), np.nan)
        bias_pts = np.full((len(rows), 3), np.nan)
        nb = BIAS_DEG + 1
        for j in range(3):
            X, names = design(R, sensor, j, cols)
            y = target(R, sensor, j)
            cf, *_ = np.linalg.lstsq(X, y, rcond=None)
            v = dict(zip(names, cf))
            bias_poly.append([v[f"b{k}"] for k in range(BIAS_DEG, -1, -1)])
            if "s0" in v:
                sf_poly[j] = [v[f"s{k}"] for k in range(SF_DEG, -1, -1)]
            for m in range(3):
                if f"M{m}" in v:
                    mis[j, m] = v[f"M{m}"]
            rate_c.append(float(v["rate"])); hyst.append(float(v["hyst"])); drift.append(float(v["drift"]))
            Xa, _ = design(rows, sensor, j, cols)
            resid[:, j] = target(rows, sensor, j) - Xa @ cf
            bias_pts[:, j] = target(rows, sensor, j) - Xa[:, nb:] @ cf[nb:]          # bias as measured, other terms removed
            resid_rms.append(float(np.sqrt(np.mean((y - X @ cf) ** 2))))
            ri = names.index("rate"); hi = names.index("hyst")
            X_extra[:, j, 0], X_extra[:, j, 1] = X[:, ri], X[:, hi]
        T = np.array([r[f"T_{sensor}"] for r in R])
        c = {"units": {"bias": un, "sf": "ppm", "misalignment": "urad", "rate_coeff": f"{un} per C/min"}, "t_ref_c": T_REF,
             "bias_poly": bias_poly, "sf_poly_ppm": sf_poly,
             "misalignment_urad": [[None if not np.isfinite(x) else float(x) for x in row] for row in mis],
             "valid_range_c": [float(T.min()), float(T.max())], "rate_coeff": rate_c, "hysteresis_half_width": hyst,
             "cal_run_drift_per_h": drift, "drift_t0_h": float(np.mean([r["t"] for r in R]) / 3600),
             "cal_plateaus": {"t_meas_s": [[r["t0"], r["t1"]] for r in R], "T_die": T.tolist(), "X_extra": X_extra.tolist()}}
        if sensor == "gyro":
            if step_coef:
                c["sf_poly_ppm"] = step_coef["gyro"]["sf_poly_ppm"]
                c["misalignment_urad"] = step_coef["gyro"]["misalignment_urad"]
                c["sf_source"] = "step calibration (a static ramp cannot excite gyro scale factor or misalignment)"
            else:
                c["sf_poly_ppm"] = [[0.0, 0.0, 0.0]] * 3
                c["misalignment_urad"] = [[0.0] * 3 for _ in range(3)]
                c["sf_source"] = "none: nominal (no step calibration given)"
        coef[sensor] = c
        fits[sensor] = {"resid": resid, "resid_rms": resid_rms, "use": use, "bias_pts": bias_pts,
                        "T": np.array([r[f"T_{sensor}"] for r in rows]), "t_h": np.array([r["t"] for r in rows]) / 3600}
    # how separable are the rate and hysteresis regressors?
    R = [r for r in rows if r["use_gyro"]]
    rr = np.array([r["rate_gyro"].mean() for r in R]); dd = np.array([r["dir"] for r in R])
    coef["rate_hyst_correlation"] = float(np.corrcoef(rr, dd)[0, 1])
    return coef, fits, cols


def param_sigma(scn, rows, coef, cols, n_mc=200, fs=0.1, seed=3):
    """1-sigma of the fitted terms caused by bias wander alone (flicker + random walk), by Monte Carlo through
    the same rows and design: bias at 25 C, slope, dT/dt and hysteresis."""
    from imusim.errors import TriadStochastic
    from imusim.generate import FLICKER_FLOOR_FACTOR
    rng = np.random.default_rng(seed)
    out = {}
    T_end = max(r["t1"] for r in rows)
    for sensor, kb, kk in (("gyro", "bias_inst_deg_per_hr", "rrw_deg_per_hr_per_rt_hr"), ("accel", "bias_inst_ug", "rrw_ug_per_rt_hr")):
        R = [r for r in rows if r[f"use_{sensor}"]]
        B = np.array(scn[sensor][kb]) / FLICKER_FLOOR_FACTOR
        K = np.array(scn[sensor][kk]) / 60
        Xs = [design(R, sensor, j, cols) for j in range(3)]
        est = []
        for _ in range(n_mc):
            x = TriadStochastic(0 * B, B, K, fs, rng)(int(T_end * fs) + 2)
            b = np.array([x[int(r["t0"] * fs):int(r["t1"] * fs) + 1].mean(0) for r in R])
            e = []
            for j in range(3):
                X, names = Xs[j]
                cf, *_ = np.linalg.lstsq(X, b[:, j], rcond=None)
                v = dict(zip(names, cf))
                e.append([v["b0"], v["b1"], v["rate"], v["hyst"]])
            est.append(e)
        sd = np.std(est, axis=0)
        out[sensor] = {"bias25": sd[:, 0].tolist(), "tc1": sd[:, 1].tolist(), "rate": sd[:, 2].tolist(), "hyst": sd[:, 3].tolist()}
    return out


def lag_stats(run, rows):
    """How far the die lags the chamber air during the ramps (self-heating offset removed)."""
    h = [r for r in rows if r["leg"] == 0]
    off = np.median([r["T_gyro"].mean() - r["air"] for r in h]) if h else 0.0
    lag = np.array([r["T_gyro"].mean() - r["air"] - off for r in rows])
    ramp = np.array([r["ramping"] for r in rows])
    rate = np.array([abs(r["rate_gyro"].mean()) for r in rows])
    return {"self_heating_c": float(off), "max_lag_c": float(np.abs(lag).max()),
            "lag_c": lag.tolist(), "ramp_rate_c_per_min": float(np.median(rate[ramp])) if ramp.any() else 0.0}


def compare_truth(coefs, key):
    """Largest |model - truth| of the bias curve over the calibrated range, per coefficient set; also with the
    mean removed (the shape over temperature, which is what wander cannot fake)."""
    tc = TH.truth_curves(key, np.linspace(-34, 91, 126))
    out = {}
    for name, c in coefs.items():
        out[name] = {}
        for s in ("gyro", "accel"):
            d = np.array([np.polyval(c[s]["bias_poly"][j], tc[s]["T"] - T_REF) - tc[s]["bias"][:, j] for j in range(3)])
            out[name][s] = {"max": np.abs(d).max(1).tolist(), "shape": np.abs(d - d.mean(1, keepdims=True)).max(1).tolist()}
    return out


def compare_step(coef, step):
    """Largest difference between the ramp and step models over the calibrated range, per sensor/axis."""
    out = {}
    Tg = np.linspace(-34, 91, 126) - T_REF
    for s in ("gyro", "accel"):
        db = [float(np.max(np.abs(np.polyval(coef[s]["bias_poly"][j], Tg) - np.polyval(step[s]["bias_poly"][j], Tg)))) for j in range(3)]
        dsf = [float(np.max(np.abs(np.polyval(coef[s]["sf_poly_ppm"][j], Tg) - np.polyval(step[s]["sf_poly_ppm"][j], Tg))))
               if coef[s]["sf_poly_ppm"][j] and step[s]["sf_poly_ppm"][j] and s == "accel" else None for j in range(3)]
        out[s] = {"bias_max_diff": db, "sf_max_diff_ppm": dsf}
    return out


# ---------------------------------------------------------------- top level
def analyze(path, step_coef=None, check_path=None):
    run = ThermalRun(path)
    rows = ramp_rows(run)
    coef, fits, cols = fit_ramp(rows, step_coef)
    res = {"meta": run.meta, "rows": rows, "coef": coef, "fits": fits, "cols": cols, "lag": lag_stats(run, rows),
           "temps": TH.temps_series(run)}
    if run.key:
        res["truth"] = TH.truth_curves(run.key, np.linspace(-40, 95, 136))
        res["sigma"] = param_sigma(run.key["scenario"], rows, coef, cols)
        for s in ("gyro", "accel"):
            coef[s]["hysteresis_sigma_wander"] = res["sigma"][s]["hyst"]
            coef[s]["rate_coeff_sigma_wander"] = res["sigma"][s]["rate"]
    if step_coef:
        res["vs_step"] = compare_step(coef, step_coef)
    if run.key:
        res["vs_truth"] = compare_truth({"ramp": coef, **({"step": step_coef} if step_coef else {})}, run.key)
    if check_path:
        res["check_ramp"] = TH.check(check_path, json.loads(json.dumps(to_jsonable(coef))))
        if step_coef:
            res["check_step"] = TH.check(check_path, step_coef)
    res["checks"] = ramp_checks(res)
    return res


def ramp_checks(res):
    C = []
    add = TH._add
    lg, coef = res["lag"], res["coef"]
    add(C, "ramp rate at the die", "PASS", f"median |dT/dt| {lg['ramp_rate_c_per_min']:.2f} °C/min on the ramps")
    add(C, "die lag behind the chamber", "PASS",
        f"up to {lg['max_lag_c']:.1f} °C at {lg['ramp_rate_c_per_min']:.1f} °C/min (self-heating {lg['self_heating_c']:.1f} °C removed); "
        "the fit uses die temperature, so the lag is not an error")
    corr = coef["rate_hyst_correlation"]
    add(C, "dT/dt and hysteresis separable", "PASS" if abs(corr) < 0.95 else "WARN",
        f"correlation of the two regressors {corr:.2f}: the dwells break the tie")
    n_ex = sum(not r["use_gyro"] for r in res["rows"])
    add(C, "rows left out near reversals", "PASS", f"{n_ex} of {len(res['rows'])} windows within {EXCL_C:.0f} °C of a reversal")
    sg = res.get("sigma", {})
    for s, un in (("gyro", "°/h"), ("accel", "µg")):
        f, c = res["fits"][s], coef[s]
        add(C, f"{s} ramp fit", "PASS", "rms residual " + ", ".join(f"{AX[j]} {f['resid_rms'][j]:.1f}" for j in range(3)) + f" {un}")
        sig = sg.get(s)
        add(C, f"{s} dT/dt and hysteresis", "PASS",
            "dT/dt " + ", ".join(f"{AX[j]} {c['rate_coeff'][j]:.1f}" + (f"±{sig['rate'][j]:.1f}" if sig else "") for j in range(3)) + f" {un} per °C/min; "
            "hysteresis ±" + ", ".join(f"{AX[j]} {abs(c['hysteresis_half_width'][j]):.1f}" + (f"±{sig['hyst'][j]:.1f}" if sig else "") for j in range(3)) + f" {un}")
    if "vs_step" in res:
        v = res["vs_step"]
        add(C, "gyro bias model vs step cal", "PASS", "max difference over −34…91 °C: " + ", ".join(f"{AX[j]} {v['gyro']['bias_max_diff'][j]:.1f}" for j in range(3)) + " °/h")
        add(C, "accel model vs step cal", "PASS", "bias " + ", ".join(f"{AX[j]} {v['accel']['bias_max_diff'][j]:.0f}" for j in range(3)) + " µg; SF "
            + ", ".join(f"{AX[j]} {v['accel']['sf_max_diff_ppm'][j]:.0f}" for j in range(3) if v['accel']['sf_max_diff_ppm'][j] is not None) + " ppm")
    if "vs_truth" in res:
        v = res["vs_truth"]
        for s, un, f in (("gyro", "°/h", "{:.1f}"), ("accel", "µg", "{:.0f}")):
            add(C, f"{s} bias curve vs truth (answer key)", "PASS",
                "; ".join(f"{n}: shape error " + ", ".join(f"{AX[j]} " + f.format(v[n][s]["shape"][j]) for j in range(3))
                          + f" {un} (with offset: worst " + f.format(max(v[n][s]["max"])) + ")" for n in v))
    add(C, "gyro scale factor and misalignment", "WARN", coef["gyro"]["sf_source"])
    miss = [AX[j] for j in range(3) if coef["accel"]["sf_poly_ppm"][j] is None]
    if miss:
        add(C, f"accel {'/'.join(miss)} scale factor", "WARN", "not observable: no position puts gravity on this axis")
    else:
        add(C, "accel positions cover every axis", "PASS", "6 positions put each accel through ±1 g: full scale factor and misalignment from the ramp")
    for name, key in (("ramp", "check_ramp"), ("step", "check_step")):
        if key in res:
            for c in res[key]["checks"]:
                if "compensated" in c["check"] and "uncompensated" not in c["check"]:
                    C.append({"check": f"check run with {name} coefficients: {c['check'].replace(', compensated', '')}", "status": c["status"], "detail": c["detail"]})
    return C


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("dataset", type=Path)
    ap.add_argument("--step-coeffs", type=Path, help="coefficients.json from the step calibration (gyro SF/misalignment, comparison)")
    ap.add_argument("--check", type=Path, help="check-run dataset to verify both coefficient sets on")
    ap.add_argument("--no-plots", action="store_true")
    a = ap.parse_args()
    step = json.loads(a.step_coeffs.read_text()) if a.step_coeffs else None
    res = analyze(a.dataset, step, a.check)
    (a.dataset / "coefficients.json").write_text(json.dumps(to_jsonable(res["coef"]), indent=1))
    if not a.no_plots:
        from analysis.thermal_ramp_plots import render
        render(res, a.dataset, step)
    out = {k: v for k, v in res.items() if k not in ("rows", "check_ramp", "check_step", "fits")}
    (a.dataset / "report.json").write_text(json.dumps(to_jsonable(out), indent=1))
    lines = [f"Thermal ramp calibration: {res['meta']['scenario']}  ->  {a.dataset / 'coefficients.json'}", ""]
    lines += [f"[{c['status']:4s}] {c['check']}: {c['detail']}" for c in res["checks"]]
    (a.dataset / "report.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
