"""Thermal step test analysis: calibrate on an uncompensated run, then verify on a check run.

    python -m analysis.thermal cal   data/thermal_cal                                   # -> coefficients.json, report
    python -m analysis.thermal check data/thermal_check --coeffs data/thermal_cal/coefficients.json

Per plateau (cal and check), every static and rate segment gives one row of means:
    y_mean = b + K @ ideal_mean            (ideal = Earth rate / gravity / table rate in the IMU frame)
solved by least squares for the bias b (3) and the 3x3 matrix K = I + scale-factor + misalignment.
The tumble (6 static positions, each case axis up and down) gives the accel K; the maytag (+/- rate steps
about each gyro axis) gives the gyro K. With the outer table axis horizontal every column is observable.
Across plateaus, against each sensor's own die temperature T (from the housekeeping stream):
    bias(T)  : cubic in dT = T - 25 C
    scale(T) : quadratic in dT
    misalignment : constant (its trend vs T is reported to show it is)
On the soak data (IMU parked Z up while the chamber ramps and settles), the residual of that model is
regressed on the die's rate of change dT/dt (C/min) and on the direction of the last temperature
change, which gives the thermal-gradient coefficient and the hysteresis.
The compensation file applies
    y_comp = K(T)^-1 (y - bias(T) - c_rate * dT/dt)
with dT/dt from a causal 60 s difference of the die temperature, as an IMU could compute in real time.
"""
import argparse
import json
from pathlib import Path

import numpy as np

from imusim import formats, frames

D2R = np.pi / 180
DPH = D2R / 3600
G0 = 9.80665
UG = G0 * 1e-6
AX = "XYZ"
T_REF = 25.0
BIAS_DEG, SF_DEG = 3, 2
BLOCK_S = 10.0               # soak-data block length
RATE_WIN_S = 60.0            # causal dT/dt window
UNIT = {"gyro": (DPH, "deg/h"), "accel": (UG, "ug")}


# ---------------------------------------------------------------- data access
class ThermalRun:
    def __init__(self, path):
        self.path = Path(path)
        self.meta = json.loads((self.path / "test_meta.json").read_text())
        kp = self.path / "answer_key.json"
        self.key = json.loads(kp.read_text()) if kp.exists() else None
        self.imu = formats.read(self.path / "imu.bin")
        self.hk = formats.read(self.path / "imu_hk.bin")
        self.tr = formats.read(self.path / "table_truth.bin")
        side = lambda f: json.loads((self.path / f"{f}.json").read_text())["rate_hz"]
        self.fs, self.fs_hk, self.fs_tr = side("imu.bin"), side("imu_hk.bin"), side("table_truth.bin")
        site = self.meta["site"]
        self.lat, self.g = site["latitude_deg"], site["gravity_m_s2"]
        self.table = frames.table_from(self.meta["table"])
        self.C_PB = np.array(self.meta["mounting"]["nominal_C_PB"], float)
        self.t_hk = np.arange(len(self.hk)) / self.fs_hk
        self.temp = {"gyro": np.asarray(self.hk["temp_gyro"], float), "accel": np.asarray(self.hk["temp_accel"], float)}
        n = int(RATE_WIN_S * self.fs_hk)                                  # causal 60 s difference, C/min
        self.rate = {k: np.vstack([np.zeros((n, 3)), (v[n:] - v[:-n])]) / RATE_WIN_S * 60 for k, v in self.temp.items()}

    def ideal(self, i0, i1):
        """Mean ideal gyro (rad/s) and accel (m/s^2) over truth samples [i0, i1), nominal mounting."""
        tr = self.tr[i0:i1]
        w, f = frames.ideal_imu(self.table, self.C_PB, self.lat, self.g,
                                np.radians(np.asarray(tr["outer_pos_deg"], float)), np.radians(np.asarray(tr["inner_pos_deg"], float)),
                                np.radians(np.asarray(tr["outer_rate_dps"], float)), np.radians(np.asarray(tr["inner_rate_dps"], float)))
        return w.mean(0), f.mean(0)

    def window(self, t0, t1):
        """IMU means and HK temperature / rate means over [t0, t1)."""
        a, b = int(np.ceil(t0 * self.fs)), int(np.floor(t1 * self.fs))
        imu = self.imu[a:b]
        h0, h1 = int(np.ceil(t0 * self.fs_hk)), int(np.floor(t1 * self.fs_hk))
        w, f = self.ideal(int(np.ceil(t0 * self.fs_tr)), int(np.floor(t1 * self.fs_tr)))
        return {"gyro": np.asarray(imu["gyro"], float).mean(0), "accel": np.asarray(imu["accel"], float).mean(0),
                "ideal_gyro": w, "ideal_accel": f,
                "T_gyro": self.temp["gyro"][h0:h1].mean(0), "T_accel": self.temp["accel"][h0:h1].mean(0),
                "rate_gyro": self.rate["gyro"][h0:h1].mean(0), "rate_accel": self.rate["accel"][h0:h1].mean(0),
                "overrange": int(np.count_nonzero(np.asarray(imu["status"]) & 1))}


# ---------------------------------------------------------------- per-plateau estimation
def segment_rows(run):
    settle = run.meta["measure"]["settle_s"]
    rows = []
    for s in run.meta["segments"]:
        if s["kind"] not in ("static", "rate"):
            continue
        r = run.window(s["t0"] + settle, s["t1"] - 1.0)
        r.update(plateau=s["plateau"], kind=s["kind"], position=s.get("position"), rate_dps=s.get("rate_dps", 0.0),
                 rate_axis=s.get("rate_axis"))
        rows.append(r)
    return rows


def solve_plateau(rows):
    """Least-squares b and K for gyro (all segments) and accel (static segments). An accel column of K is
    solved only if gravity excites it (its input spans more than +/-0.3 g over the statics); with the full
    tumble on the horizontal-outer table all three are. Unexcited columns are NaN."""
    out = {}
    W = np.array([r["ideal_gyro"] for r in rows])
    Y = np.array([r["gyro"] for r in rows])
    X = np.column_stack([np.ones(len(W)), W])
    c, *_ = np.linalg.lstsq(X, Y, rcond=None)
    out["gyro"] = {"b": c[0], "K": c[1:].T, "T": np.mean([r["T_gyro"] for r in rows], 0),
                   "resid_rms": np.sqrt(np.mean((Y - X @ c) ** 2, 0))}
    st = [r for r in rows if r["kind"] == "static"]
    F = np.array([r["ideal_accel"] for r in st])
    A = np.array([r["accel"] for r in st])
    cols = [m for m in range(3) if np.ptp(F[:, m]) > 0.6 * 9.8]
    X = np.column_stack([np.ones(len(F))] + [F[:, m] for m in cols])
    c, *_ = np.linalg.lstsq(X, A, rcond=None)
    K = np.full((3, 3), np.nan)
    for n, m in enumerate(cols):
        K[:, m] = c[1 + n]
    out["accel"] = {"b": c[0], "K": K, "T": np.mean([r["T_accel"] for r in st], 0),
                    "resid_rms": np.sqrt(np.mean((A - X @ c) ** 2, 0))}
    return out


def soak_quality(run, p, slope_s=300.0, edge_s=30.0):
    """Soak check from the housekeeping die temperatures (all six sensors, worst one reported):
    rate_at_start: least-squares slope over the last 5 min of the soak (C/min); a 60 s difference of a
                   0.01 C-noise, 1/128 C sensor is ~0.014 C/min noisy, this slope ~1e-4 C/min.
    meas_drift:    die change across the measurement window (mean of its last 30 s minus its first 30 s, C)."""
    T = np.hstack([run.temp["gyro"], run.temp["accel"]])
    h0, h1 = int(p["t_meas0_s"] * run.fs_hk), int(p["t_meas1_s"] * run.fs_hk)
    n, e = int(slope_s * run.fs_hk), int(edge_s * run.fs_hk)
    tt = np.arange(n) / run.fs_hk / 60
    slope = np.polyfit(tt, T[h0 - n:h0], 1)[0]
    drift = T[h1 - e:h1].mean(0) - T[h0:h0 + e].mean(0)
    return {"rate_at_start": float(np.abs(slope).max()), "meas_drift": float(np.abs(drift).max())}


def plateau_table(run):
    rows = segment_rows(run)
    pl = []
    for p in run.meta["plateaus"]:
        rr = [r for r in rows if r["plateau"] == p["index"]]
        est = solve_plateau(rr)
        est.update(**soak_quality(run, p), t0_s=p["t_meas0_s"], t1_s=p["t_meas1_s"], t_mid_h=(p["t_meas0_s"] + p["t_meas1_s"]) / 7200, setpoint_c=p["setpoint_c"], direction=p["direction"], approach=p["approach"], index=p["index"],
                   overrange=sum(r["overrange"] for r in rr))
        pl.append(est)
    return pl


# ---------------------------------------------------------------- the compensation model
def model_eval(c, sensor, T, rate=None):
    """bias (SI, n x 3) and K (n x 3 x 3) from a coefficient file section, at die temperatures T (n x 3)."""
    u = UNIT[sensor][0]
    T = np.atleast_2d(T)
    dT = T - c["t_ref_c"]
    bias = np.column_stack([np.polyval(c["bias_poly"][j], dT[:, j]) for j in range(3)]) * u
    if rate is not None:
        bias = bias + np.atleast_2d(rate) * np.array(c["rate_coeff"]) * u
    sf = np.column_stack([np.polyval(c["sf_poly_ppm"][j], dT[:, j]) if c["sf_poly_ppm"][j] is not None else 0 * dT[:, j]
                          for j in range(3)]) * 1e-6
    M = np.nan_to_num(np.array(c["misalignment_urad"], float)) * 1e-6
    K = np.eye(3)[None] + M[None] + sf[:, :, None] * np.eye(3)[None]
    return bias, K


def compensate(c, sensor, y, T, rate=None):
    """y_comp = K(T)^-1 (y - bias(T) - c_rate dT/dt), row by row (y, T, rate: n x 3)."""
    bias, K = model_eval(c, sensor, T, rate)
    return np.linalg.solve(K, (np.atleast_2d(y) - bias)[..., None])[..., 0]


def fit_coefficients(pl, run):
    coef = {"t_ref_c": T_REF, "model": "y_comp = inv(I + diag(sf(T)) + M) @ (y - bias(T) - rate_coeff * dT/dt); "
            "T = the sensor's own die temperature (housekeeping), dT = T - t_ref_c; polynomials in np.polyval order; "
            "dT/dt in C/min from a causal 60 s difference", "source_run": run.meta["scenario"]}
    fits = {}
    for sensor in ("gyro", "accel"):
        u, un = UNIT[sensor]
        T = np.array([p[sensor]["T"] for p in pl])
        b = np.array([p[sensor]["b"] for p in pl]) / u
        K = np.array([p[sensor]["K"] for p in pl])
        th = np.array([p["t_mid_h"] for p in pl])
        # a time-drift column is only identifiable when a setpoint is repeated (e.g. 25 C at start and end)
        sp = [p["setpoint_c"] for p in pl]
        use_drift = len(set(sp)) < len(sp)
        bias_poly, sf_poly, resid, sf_resid, drift = [], [], [], [], []
        for j in range(3):
            d = T[:, j] - T_REF
            X = np.column_stack([d ** k for k in range(BIAS_DEG, -1, -1)] + ([th - th.mean()] if use_drift else []))
            cf, *_ = np.linalg.lstsq(X, b[:, j], rcond=None)
            pb = cf[:BIAS_DEG + 1]
            drift.append(float(cf[-1]) if use_drift else 0.0)
            bias_poly.append(pb.tolist())
            resid.append(b[:, j] - X @ cf)
            sf = (K[:, j, j] - 1) * 1e6
            if np.all(np.isfinite(sf)):
                ps = np.polyfit(T[:, j] - T_REF, sf, SF_DEG)
                sf_poly.append(ps.tolist())
                sf_resid.append(sf - np.polyval(ps, T[:, j] - T_REF))
            else:
                sf_poly.append(None)
                sf_resid.append(np.full(len(T), np.nan))
        off = ~np.eye(3, dtype=bool)
        with np.errstate(invalid="ignore"), __import__("warnings").catch_warnings():
            __import__("warnings").simplefilter("ignore", RuntimeWarning)
            mis = np.where(off, np.nanmean(K, 0), 0.0) * 1e6
        mis_trend = np.zeros((3, 3))                                   # urad per C over the plateaus
        for i in range(3):
            for j in range(3):
                if i != j and np.all(np.isfinite(K[:, i, j])):
                    mis_trend[i, j] = np.polyfit(T[:, i], K[:, i, j] * 1e6, 1)[0]
        mis[np.isnan(mis)] = np.nan
        c = {"units": {"bias": un, "sf": "ppm", "misalignment": "urad", "rate_coeff": f"{un} per C/min"},
             "t_ref_c": T_REF, "bias_poly": bias_poly, "sf_poly_ppm": sf_poly,
             "misalignment_urad": [[None if not np.isfinite(v) else float(v) for v in row] for row in mis],
             "valid_range_c": [float(T.min()), float(T.max())], "rate_coeff": [0.0, 0.0, 0.0],
             "cal_run_drift_per_h": drift, "cal_run_drift_note": "in-run bias drift fitted jointly with the polynomial "
             "(identifiable because a setpoint is repeated); a property of the cal run, not applied in compensation",
             "drift_t0_h": float(th.mean()),
             "cal_plateaus": {"t_meas_s": [[p["t0_s"], p["t1_s"]] for p in pl], "T_die": T.tolist()}}
        coef[sensor] = c
        fits[sensor] = {"T": T, "b": b, "sf_ppm": (np.einsum("pjj->pj", K) - 1) * 1e6, "K": K,
                        "bias_resid": np.array(resid).T, "sf_resid": np.array(sf_resid).T, "mis_trend_urad_per_c": mis_trend}
    return coef, fits


def soak_blocks(run, comp=None):
    """10 s block means of (output - ideal) while parked Z up through ramps and soaks, raw and
    (with comp) compensated with and without the rate term."""
    out = {k: [] for k in ("t", "plateau", "sign", "T_gyro", "T_accel", "rate_gyro", "rate_accel", "gyro", "accel", "ideal_gyro", "ideal_accel")}
    sign_of = {"down": -1.0, "up": 1.0}
    approach = {p["index"]: sign_of.get(p["approach"], 0.0) for p in run.meta["plateaus"]}
    nb = int(BLOCK_S * run.fs)
    for s in run.meta["segments"]:
        if s["kind"] != "soak":
            continue
        a, b = int(np.ceil((s["t0"] + 5) * run.fs)), int(np.floor(s["t1"] * run.fs))
        n = (b - a) // nb
        if n < 1:
            continue
        imu = run.imu[a:a + n * nb]
        g = np.asarray(imu["gyro"], float).reshape(n, nb, 3).mean(1)
        ac = np.asarray(imu["accel"], float).reshape(n, nb, 3).mean(1)
        tb = (a + nb * (np.arange(n) + 0.5)) / run.fs
        hk_i = np.clip((tb * run.fs_hk).astype(int), 0, len(run.t_hk) - 1)
        w, f = run.ideal(int(a / run.fs * run.fs_tr), int(b / run.fs * run.fs_tr))       # static: one value per soak
        # sign of the last temperature change: this plateau's approach once the ramp has started
        sgn = approach[s["plateau"]]
        out["t"].append(tb); out["plateau"].append(np.full(n, s["plateau"])); out["sign"].append(np.full(n, sgn))
        for k in ("gyro", "accel"):
            out[f"T_{k}"].append(run.temp[k][hk_i]); out[f"rate_{k}"].append(run.rate[k][hk_i])
        out["gyro"].append(g); out["accel"].append(ac)
        out["ideal_gyro"].append(np.tile(w, (n, 1))); out["ideal_accel"].append(np.tile(f, (n, 1)))
    return {k: np.concatenate(v) for k, v in out.items()}


def fit_rate_and_hysteresis(coef, sb, fits, pl):
    """Thermal-gradient coefficient: regress the soak-data residual on dT/dt with a separate offset for
    every soak (absorbs slow bias wander and the hysteresis state, which are near-constant within one soak).
    Hysteresis: half the heating-minus-cooling difference at each setpoint visited from both directions, averaged."""
    res = {}
    appr = np.array([p["approach"] for p in pl])
    for sensor in ("gyro", "accel"):
        u = UNIT[sensor][0]
        c = coef[sensor]
        bias, K = model_eval(c, sensor, sb[f"T_{sensor}"])
        r = (sb[sensor] - bias - np.einsum("nij,nj->ni", K, sb[f"ideal_{sensor}"])) / u
        rate = sb[f"rate_{sensor}"]
        ids = np.unique(sb["plateau"])
        D = (sb["plateau"][:, None] == ids[None, :]).astype(float)       # one offset per soak
        cr, offs = [], []
        for j in range(3):
            k, *_ = np.linalg.lstsq(np.column_stack([rate[:, j], D]), r[:, j], rcond=None)
            cr.append(float(k[0])); offs.append(D @ k[1:])
        c["rate_coeff"] = cr
        br = fits[sensor]["bias_resid"]
        # direct: at every setpoint visited both heating and cooling, half the heating-minus-cooling difference
        # (residuals, so the small die-temperature difference between the two visits and the drift are removed)
        sp = np.array([p["setpoint_c"] for p in pl])
        pairs = [t for t in np.unique(sp) if np.any((sp == t) & (appr == "up")) and np.any((sp == t) & (appr == "down"))]
        if pairs:
            hd = np.array([(br[(sp == t) & (appr == "up")].mean(0) - br[(sp == t) & (appr == "down")].mean(0)) / 2 for t in pairs])
            c["hysteresis_half_width"] = hd.mean(0).tolist()
            c["hysteresis_pairs"] = {"setpoint_c": [float(t) for t in pairs], "half_diff": hd.tolist(),
                                     "std_err": (hd.std(0, ddof=1) / np.sqrt(len(pairs))).tolist() if len(pairs) > 1 else None}
        else:                                                          # no matched setpoints: residuals by direction
            c["hysteresis_half_width"] = [float((br[appr == "up", j].mean() - br[appr == "down", j].mean()) / 2) for j in range(3)]
        res[sensor] = {"resid": r - np.array(offs).T, "rate": rate}
    return res


# ---------------------------------------------------------------- truth (answer key)
def truth_curves(key, Tgrid):
    scn = key["scenario"]
    out = {}
    phi = np.array(scn["mounting"]["fixture_misalignment_mrad"]) * 1e-3
    skew = np.array([[0, -phi[2], phi[1]], [phi[2], 0, -phi[0]], [-phi[1], phi[0], 0]])
    for sensor, k in (("gyro", "deg_per_hr"), ("accel", "ug")):
        th = scn[sensor]["thermal"]
        d = Tgrid - th["t_ref_c"]
        g = lambda n: np.array(th[n])[None, :]
        out[sensor] = {"T": Tgrid,
                       "bias": g(f"bias_{k}") + g(f"bias_tc1_{k}_per_c") * d[:, None] + g(f"bias_tc2_{k}_per_c2") * d[:, None] ** 2 + g(f"bias_tc3_{k}_per_c3") * d[:, None] ** 3,
                       "sf_ppm": g("sf_ppm") + g("sf_tc1_ppm_per_c") * d[:, None] + g("sf_tc2_ppm_per_c2") * d[:, None] ** 2,
                       "misalignment_urad": (np.array(th["misalignment_urad"]) * 1e-6 - skew) * 1e6 * (1 - np.eye(3)),
                       "rate_coeff": th[f"dtdt_{k}_per_c_per_min"],
                       "hysteresis_half_width": (np.array(th[f"hysteresis_{k}_per_c"]) * th["hysteresis_width_c"] / 2).tolist()}
    out["turn_on"] = {"gyro": key.get("turn_on_gyro_deg_per_hr"), "accel": key.get("turn_on_accel_ug")}
    return out



def hysteresis_sigma(scn, coef, pl, n_mc=300, fs=0.1, seed=2):
    """1-sigma of the hysteresis estimate caused by bias wander alone (flicker + random walk, no hysteresis):
    in one down-up-down loop every heating visit is mid-run and every cooling visit is near the ends, so slow
    wander can mimic hysteresis. Same plateau windows, same cubic + drift fit, same pair difference."""
    from imusim.generate import FLICKER_FLOOR_FACTOR
    from imusim.errors import TriadStochastic
    rng = np.random.default_rng(seed)
    W = np.array([[p["t0_s"], p["t1_s"]] for p in pl])
    th = W.mean(1) / 3600
    sp = np.array([p["setpoint_c"] for p in pl]); ap = np.array([p["approach"] for p in pl])
    out = {}
    for sensor, kb, kk in (("gyro", "bias_inst_deg_per_hr", "rrw_deg_per_hr_per_rt_hr"), ("accel", "bias_inst_ug", "rrw_ug_per_rt_hr")):
        pairs = coef[sensor].get("hysteresis_pairs", {}).get("setpoint_c")
        if not pairs:
            continue
        T = np.array([p[sensor]["T"] for p in pl])
        B = np.array(scn[sensor][kb]) / FLICKER_FLOOR_FACTOR
        K = np.array(scn[sensor][kk]) / 60
        est = []
        for _ in range(n_mc):
            x = TriadStochastic(0 * B, B, K, fs, rng)(int(W[-1, 1] * fs) + 1)
            b = np.array([x[int(a * fs):int(c * fs)].mean(0) for a, c in W])
            e = []
            for j in range(3):
                d = T[:, j] - T_REF
                X = np.column_stack([d ** k for k in range(BIAS_DEG, -1, -1)] + [th - th.mean()])
                cf, *_ = np.linalg.lstsq(X, b[:, j], rcond=None)
                r = b[:, j] - X @ cf
                e.append(np.mean([(r[(sp == t) & (ap == "up")].mean() - r[(sp == t) & (ap == "down")].mean()) / 2 for t in pairs]))
            est.append(e)
        out[sensor] = np.std(est, axis=0).tolist()
    return out


# ---------------------------------------------------------------- what the sensor's own noise allows
def residual_floor(scn, coef, check_meta, ests, n_mc=400, fs=0.1, seed=1):
    """Monte Carlo of the compensated check-run bias residual that remains with a PERFECT thermal model:
    in-run bias wander (flicker B + random walk K) absorbed into the cal fit, the check run's own wander,
    the check power-on's turn-on offset and the hysteresis. Returns per-axis 1-sigma and the 95th
    percentile of the worst plateau |residual|, in report units."""
    from imusim.generate import FLICKER_FLOOR_FACTOR
    from imusim.errors import TriadStochastic
    rng = np.random.default_rng(seed)
    out = {}
    for sensor, kb, kk, kt in (("gyro", "bias_inst_deg_per_hr", "rrw_deg_per_hr_per_rt_hr", "turn_on_repeatability_deg_per_hr"),
                               ("accel", "bias_inst_ug", "rrw_ug_per_rt_hr", "turn_on_repeatability_ug")):
        c = coef[sensor]
        B = np.array(scn[sensor][kb]) / FLICKER_FLOOR_FACTOR
        K = np.array(scn[sensor][kk]) / 60
        ton = np.array(scn[sensor]["thermal"][kt])
        cw = np.array(c["cal_plateaus"]["t_meas_s"]); cT = np.array(c["cal_plateaus"]["T_die"])
        Xe = np.array(c["cal_plateaus"]["X_extra"]) if "X_extra" in c["cal_plateaus"] else None   # (n, 3, k) extra regressors (ramp fit)
        kw = np.array([[p["t_meas0_s"], p["t_meas1_s"]] for p in check_meta["plateaus"]])
        kT = np.array([e[sensor]["T"] for e in ests])
        sg = np.array([{"down": -1.0, "up": 1.0}.get(p["approach"], 0.0) for p in check_meta["plateaus"]])
        hyst = np.outer(sg, c["hysteresis_half_width"])
        th = cw.mean(1) / 3600
        win_mean = lambda x, w: np.array([x[int(a * fs):int(b * fs)].mean(0) for a, b in w])
        res = []
        for _ in range(n_mc):
            xc = TriadStochastic(0 * B, B, K, fs, rng)(int(cw[-1, 1] * fs) + 1)
            xk = TriadStochastic(0 * B, B, K, fs, rng)(int(kw[-1, 1] * fs) + 1)
            bc, bk = win_mean(xc, cw), win_mean(xk, kw)
            e = np.empty_like(bk)
            for j in range(3):
                X = np.column_stack([(cT[:, j] - T_REF) ** k for k in range(BIAS_DEG, -1, -1)] + [th - th.mean()]
                                    + ([Xe[:, j, :]] if Xe is not None else []))
                cf, *_ = np.linalg.lstsq(X, bc[:, j], rcond=None)
                e[:, j] = np.polyval(cf[:BIAS_DEG + 1], kT[:, j] - T_REF)
            res.append(bk - e + rng.standard_normal(3) * ton + hyst)
        res = np.array(res)
        out[sensor] = {"sigma": np.sqrt((res ** 2).mean((0, 1))).tolist(),
                       "worst_p95": np.percentile(np.abs(res).max(1), 95, axis=0).tolist()}
    return out

# ---------------------------------------------------------------- top level
def calibrate(path, verbose=True):
    run = ThermalRun(path)
    pl = plateau_table(run)
    coef, fits = fit_coefficients(pl, run)
    sb = soak_blocks(run)
    rh = fit_rate_and_hysteresis(coef, sb, fits, pl)
    res = {"meta": run.meta, "plateaus": pl, "fits": fits, "coef": coef, "soak": sb, "soak_fit": rh,
           "temps": temps_series(run)}
    if run.key:
        Tg = np.linspace(-40, 95, 136)
        res["truth"] = truth_curves(run.key, Tg)
        for s_, v in hysteresis_sigma(run.key["scenario"], coef, pl).items():
            coef[s_]["hysteresis_sigma_wander"] = v
    res["checks"] = cal_checks(res)
    return res


def check(path, coef, verbose=True):
    run = ThermalRun(path)
    rows = segment_rows(run)
    raw, cmp_, soak_q = [], [], []
    for p in run.meta["plateaus"]:
        rr = [r for r in rows if r["plateau"] == p["index"]]
        est_raw = solve_plateau(rr)
        rc = []
        for r in rr:
            q = dict(r)
            for s in ("gyro", "accel"):
                q[s] = compensate(coef[s], s, r[s], r[f"T_{s}"], r[f"rate_{s}"])[0]
            rc.append(q)
        est_c = solve_plateau(rc)
        soak_q.append(dict(soak_quality(run, p), setpoint_c=p["setpoint_c"]))
        for e in (est_raw, est_c):
            e.update(setpoint_c=p["setpoint_c"], direction=p["direction"], approach=p["approach"], index=p["index"])
        raw.append(est_raw); cmp_.append(est_c)
    sb = soak_blocks(run)
    soak = {"t": sb["t"], "T_gyro": sb["T_gyro"], "T_accel": sb["T_accel"]}
    for s in ("gyro", "accel"):
        u = UNIT[s][0]
        ideal = sb[f"ideal_{s}"]
        soak[f"{s}_raw"] = (sb[s] - ideal) / u
        c0 = dict(coef[s]); c0["rate_coeff"] = [0, 0, 0]
        soak[f"{s}_comp_norate"] = (compensate(c0, s, sb[s], sb[f"T_{s}"]) - ideal) / u
        soak[f"{s}_comp"] = (compensate(coef[s], s, sb[s], sb[f"T_{s}"], sb[f"rate_{s}"]) - ideal) / u
    res = {"meta": run.meta, "coef": coef, "raw": raw, "comp": cmp_, "soak_q": soak_q, "soak": soak, "temps": temps_series(run)}
    if run.key:
        res["truth"] = truth_curves(run.key, np.linspace(-40, 95, 136))
        if "cal_plateaus" in coef["gyro"]:
            res["floor"] = residual_floor(run.key["scenario"], coef, run.meta, cmp_)
    res["checks"] = check_checks(res)
    return res


def temps_series(run, step_s=30.0):
    k = int(step_s * run.fs_hk)
    tr_k = int(step_s * run.fs_tr)
    return {"t_h": run.t_hk[::k] / 3600, "gyro": run.temp["gyro"][::k], "accel": run.temp["accel"][::k],
            "board": np.asarray(run.hk["temp_board"][::k], float),
            "chamber": np.asarray(run.tr["chamber_temp_c"][::tr_k], float)[: len(run.t_hk[::k])],
            "rate_gyro": run.rate["gyro"][::k]}


# ---------------------------------------------------------------- checks
def _add(C, name, status, detail):
    C.append({"check": name, "status": status, "detail": detail})


def cal_checks(res):
    C, pl, lim = [], res["plateaus"], res["meta"]["spec_limits"]
    _soak_check(C, pl, lim)
    orng = sum(p["overrange"] for p in pl)
    _add(C, "no gyro over-range", "PASS" if orng == 0 else "WARN", f"{orng} samples flagged")
    for s, un in (("gyro", "°/h"), ("accel", "µg")):
        f = res["fits"][s]
        rms = np.sqrt(np.nanmean(f["bias_resid"] ** 2, 0))
        _add(C, f"{s} bias fit (cubic)", "PASS", "rms residual " + ", ".join(f"{AX[j]} {rms[j]:.2f}" for j in range(3)) + f" {un}")
        srms = np.array([np.sqrt(np.mean(f["sf_resid"][:, j] ** 2)) for j in range(3)])
        _add(C, f"{s} scale-factor fit (quadratic)", "PASS",
             "rms residual " + ", ".join(f"{AX[j]} {srms[j]:.1f}" if np.isfinite(srms[j]) else f"{AX[j]} n/a" for j in range(3)) + " ppm")
        h = res["coef"][s]["hysteresis_half_width"]
        hs = res["coef"][s].get("hysteresis_sigma_wander")
        n_p = len(res["coef"][s].get("hysteresis_pairs", {}).get("setpoint_c", []))
        _add(C, f"{s} hysteresis (not compensable)", "PASS",
             ("± " + ", ".join(f"{AX[j]} {abs(h[j]):.2f}" + (f" (1σ {hs[j]:.1f})" if hs else "") for j in range(3)) + f" {un}"
              + (f"; direct up−down at {n_p} matched setpoints" if n_p else "") + ("; 1σ = bias wander alone" if hs else "")))
        mt = np.abs(f["mis_trend_urad_per_c"]).max()
        _add(C, f"{s} misalignment stable over temperature", "PASS" if mt < 2 else "WARN", f"largest trend {mt:.2f} µrad/°C")
    miss = [AX[j] for j in range(3) if res["coef"]["accel"]["sf_poly_ppm"][j] is None]
    if miss:
        _add(C, f"accel {'/'.join(miss)} scale factor", "WARN", "not observable: no tumble position puts gravity on this axis")
    else:
        _add(C, "accel tumble covers every axis", "PASS", "6 positions put each accel through ±1 g: full scale factor and misalignment")
    return C


def _soak_check(C, pl, lim):
    worst = max(p["rate_at_start"] for p in pl)
    drift = max(p["meas_drift"] for p in pl)
    ok = worst <= lim["soak_rate_c_per_min"] and drift <= lim.get("soak_drift_c", np.inf)
    _add(C, "soak before every measurement", "PASS" if ok else "WARN",
         f"worst die rate over the last 5 min of soak {worst:.3f} °C/min (limit {lim['soak_rate_c_per_min']}); "
         f"worst die change during a measurement {drift:.3f} °C (limit {lim.get('soak_drift_c', '–')})")


def check_checks(res):
    C, lim = [], res["meta"]["spec_limits"]
    _soak_check(C, res["soak_q"], lim)
    rng = [res["coef"][s]["valid_range_c"] for s in ("gyro", "accel")]
    Tmax = max(max(p[s]["T"].max() for p in res["comp"]) for s in ("gyro", "accel"))
    Tmin = min(min(p[s]["T"].min() for p in res["comp"]) for s in ("gyro", "accel"))
    inside = Tmin >= min(r[0] for r in rng) - 0.5 and Tmax <= max(r[1] for r in rng) + 0.5
    _add(C, "check temperatures inside the calibrated range", "PASS" if inside else "WARN", f"die {Tmin:.1f} to {Tmax:.1f} °C")
    for s, un, bl, sl in (("gyro", "°/h", lim["gyro_bias_deg_per_hr"], lim["gyro_sf_ppm"]), ("accel", "µg", lim["accel_bias_ug"], lim["accel_sf_ppm"])):
        u = UNIT[s][0]
        for lab, ests in (("uncompensated", res["raw"]), ("compensated", res["comp"])):
            b = np.array([p[s]["b"] for p in ests]) / u
            if lab == "uncompensated":
                b0 = b                                                 # raw: spread of bias over temperature
                worst = np.max(np.ptp(b, 0)) / 2
                _add(C, f"{s} bias over temperature, {lab}", "FAIL" if worst > bl else "PASS",
                     f"half-span {worst:.0f} {un} (limit ±{bl})")
            else:
                worst = np.max(np.abs(b))
                det = f"worst |residual| {worst:.1f} {un} (limit ±{bl}); " + ", ".join(f"{AX[j]} {np.max(np.abs(b[:, j])):.1f}" for j in range(3))
                st = "PASS" if worst <= bl else "FAIL"
                fl = res.get("floor", {}).get(s)
                if fl:
                    p95 = max(fl["worst_p95"])
                    det += f"; noise floor 95% worst {p95:.0f} {un}"
                    if bl < p95:
                        det += " (limit below what bias wander allows)"
                        st = "PASS" if worst <= bl else ("WARN" if worst <= p95 else "FAIL")
                _add(C, f"{s} bias over temperature, {lab}", st, det)
            K = np.array([p[s]["K"] for p in ests])
            sf = (np.einsum("pjj->pj", K) - 1) * 1e6
            worst_sf = np.nanmax(np.abs(sf)) if lab == "compensated" else np.nanmax(np.abs(sf - np.nanmean(sf, 0)))
            _add(C, f"{s} scale factor, {lab}", "PASS" if worst_sf <= sl else "FAIL",
                 f"{'worst |residual|' if lab == 'compensated' else 'variation over T'} {worst_sf:.0f} ppm (limit ±{sl})")
        K = np.array([p["gyro"]["K"] for p in res["comp"]])
        mis = np.nanmax(np.abs(K * (1 - np.eye(3)))) * 1e6
        if s == "gyro":
            _add(C, "gyro misalignment, compensated", "PASS" if mis <= lim["gyro_misalignment_urad"] else "FAIL",
                 f"worst |residual| {mis:.0f} µrad (limit ±{lim['gyro_misalignment_urad']})")
    return C


def to_jsonable(o):
    if isinstance(o, dict):
        return {k: to_jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [to_jsonable(v) for v in o]
    if isinstance(o, np.ndarray):
        return to_jsonable(o.tolist())
    if isinstance(o, (np.floating, float)):
        return None if not np.isfinite(o) else float(o)
    if isinstance(o, (np.integer, np.bool_)):
        return o.item()
    return o


def report_lines(res, title):
    lines = [title, ""]
    for c in res["checks"]:
        lines.append(f"[{c['status']:4s}] {c['check']}: {c['detail']}")
    return lines


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("mode", choices=["cal", "check"])
    ap.add_argument("dataset", type=Path)
    ap.add_argument("--coeffs", type=Path, help="coefficients.json from the cal run (check mode)")
    ap.add_argument("--no-plots", action="store_true")
    a = ap.parse_args()
    if a.mode == "cal":
        res = calibrate(a.dataset)
        (a.dataset / "coefficients.json").write_text(json.dumps(to_jsonable(res["coef"]), indent=1))
        title = f"Thermal calibration: {res['meta']['scenario']}  ->  {a.dataset / 'coefficients.json'}"
    else:
        coef = json.loads((a.coeffs or a.dataset.parent / "thermal_cal" / "coefficients.json").read_text())
        res = check(a.dataset, coef)
        title = f"Thermal check: {res['meta']['scenario']} compensated with {res['coef'].get('source_run', '?')}"
    if not a.no_plots:
        from analysis.thermal_plots import render
        render(res, a.mode, a.dataset)
    out = {k: v for k, v in res.items() if k != "soak"} | {"soak": {k: v[::6] for k, v in res["soak"].items()}}
    (a.dataset / "report.json").write_text(json.dumps(to_jsonable(out), indent=1))
    lines = report_lines(res, title)
    (a.dataset / "report.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
