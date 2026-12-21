"""Random-vibration test analysis: input verification, fixture transmissibility, IMU response,
vibration rectification and pre/post shift. One run per shaker axis.

    python -m analysis.vibe data/vibe_navmat        # -> report.txt, report.json, vibe_*.png

Every number is computed once here (`analyze`) and used by both the PNG report and the web app.
"""
import argparse
import json
from pathlib import Path

import numpy as np
from scipy.optimize import least_squares
from scipy.signal import butter, csd, resample_poly, sosfreqz, welch
from scipy.stats import chi2, kurtosis, skew

from imusim import formats
from imusim.vibe import profile_psd

G0 = 9.80665
D2R = np.pi / 180
DPH = D2R / 3600
UG = G0 * 1e-6
AX = "XYZ"
DELAY_BAND = (40.0, 160.0)   # Hz, group-delay fit band for the accel FRF
SETTLE_S = 5.0          # skip after each level change (controller ramp + filter settling)


# ---------------------------------------------------------------- helpers
def logbin(f, y, f_lo, f_hi, per_decade=60):
    """Average y into log-spaced frequency bins (keeps levels, thins points for display)."""
    m = (f >= f_lo) & (f <= f_hi)
    f, y = f[m], y[m]
    edges = np.logspace(np.log10(f_lo), np.log10(f_hi), int(np.log10(f_hi / f_lo) * per_decade) + 1)
    idx = np.digitize(f, edges)
    fb, yb = [], []
    for k in np.unique(idx):
        s = idx == k
        fb.append(np.exp(np.log(f[s]).mean()))
        yb.append(y[s].mean(axis=0))
    return np.array(fb), np.array(yb)


def segment_masks(t, schedule):
    """Steady part of every schedule segment: skip SETTLE_S after the start and 1 s before the end."""
    return [(t >= s["t0_s"] + SETTLE_S) & (t < s["t1_s"] - 1.0) for s in schedule]


def sdof_T(f, fn, Q):
    r, z = f / fn, 1 / (2 * Q)
    return np.sqrt((1 + (2 * z * r) ** 2) / ((1 - r ** 2) ** 2 + (2 * z * r) ** 2))


def h1(x, y, fs, nperseg):
    """H1 frequency response estimate Gxy/Gxx and coherence (both one-sided Welch, Hann, 50 %)."""
    f, gxx = welch(x, fs, nperseg=nperseg)
    _, gyy = welch(y, fs, nperseg=nperseg)
    _, gxy = csd(x, y, fs, nperseg=nperseg)
    return f, gxy / gxx, np.abs(gxy) ** 2 / (gxx * gyy)


def shift_floor(scn, schedule, n_mc=300, fs=20.0, seed=0):
    """1-sigma pre/post shift that the sensor's own noise (B flicker + K random walk from the noise test)
    produces with NO real shift: Monte Carlo of mean(post) - mean(pre) over the same quiet windows."""
    from imusim.errors import TriadStochastic
    from imusim.generate import accel_params, gyro_params
    T = schedule[-1]["t1_s"]
    t = np.arange(int(T * fs)) / fs
    m_pre, m_post = segment_masks(t, [schedule[0]])[0], segment_masks(t, [schedule[-1]])[0]
    rng = np.random.default_rng(seed)
    out = {}
    for name, pp, unit in (("accel_ug", accel_params(scn["accel"]), UG), ("gyro_dph", gyro_params(scn["gyro"]), DPH)):
        d = []
        for _ in range(n_mc):
            x = TriadStochastic(pp["N"] * 0, pp["B"], pp["K"], fs, rng)(len(t))
            d.append(x[m_post].mean(0) - x[m_pre].mean(0))
        out[name] = (np.std(d, axis=0) / unit).tolist()
    return out


class VibeRun:
    def __init__(self, path):
        self.path = Path(path)
        self.meta = json.loads((self.path / "run_meta.json").read_text())
        self.imu = formats.read(self.path / "imu.bin")
        self.vib = formats.read(self.path / "vib_daq.bin")
        self.hk = formats.read(self.path / "imu_hk.bin")
        self.fs = json.loads((self.path / "imu.bin.json").read_text())["rate_hz"]
        self.fs_c = json.loads((self.path / "vib_daq.bin.json").read_text())["rate_hz"]
        self.axis = self.meta["axis"]
        self.ax = AX.index(self.axis)


# ---------------------------------------------------------------- one run
def analyze_run(run, top, key=None):
    sch = run.meta["schedule"]
    ax, fs, fs_c = run.ax, run.fs, run.fs_c
    t_c = np.arange(len(run.vib)) / fs_c
    t_i = np.arange(len(run.imu)) / fs
    mc, mi = segment_masks(t_c, sch), segment_masks(t_i, sch)
    full = next(k for k, s in enumerate(sch) if s["level_db"] == 0)
    pre, post = 0, len(sch) - 1
    ctrl = np.asarray(run.vib["ctrl_g"], np.float64)
    mon = np.asarray(run.vib["mon_g"], np.float64)
    acc = np.asarray(run.imu["accel"], np.float64) / G0                 # g
    gyr = np.asarray(run.imu["gyro"], np.float64) / DPH                 # deg/h
    bp = top["profile"]["breakpoints"]
    tol = top["profile"]["tolerance_db"]
    out = {"axis": run.axis, "fixture": run.meta["fixture"], "duration_s": run.meta["duration_s"],
           "schedule": sch}

    # ---- input: control PSD at full level vs profile and tolerance
    nps = 4096                                                         # 1.95 Hz lines at 8 kHz
    xc = ctrl[mc[full]]
    f, Pc = welch(xc, fs_c, nperseg=nps, axis=0)
    n_avg = 2 * len(xc) // nps - 1                                     # Hann, 50 % overlap
    dof = 2 * n_avg                                                     # nominal (upper bound with overlap)
    ref = profile_psd(bp, f)
    band = (f >= bp[0][0]) & (f <= bp[-1][0])
    lim = np.where(f < 500, tol["below_500_hz"], tol["above_500_hz"])
    err_db = 10 * np.log10(Pc[:, ax] / np.where(ref > 0, ref, np.nan))
    within = np.abs(err_db[band]) <= lim[band]
    grms_ctrl = float(np.sqrt(np.sum(Pc[band, ax]) * (f[1] - f[0])))
    grms_ref = float(np.sqrt(np.trapezoid(profile_psd(bp, np.linspace(bp[0][0], bp[-1][0], 20001)),
                                          np.linspace(bp[0][0], bp[-1][0], 20001))))
    fb, Pcb = logbin(f, Pc, 10, 3000)
    ci = (dof / chi2.ppf(0.95, dof), dof / chi2.ppf(0.05, dof))       # 90 % interval factors on PSD
    out["input"] = {
        "f": fb, "ctrl_psd": Pcb[:, ax], "cross_psd": [Pcb[:, j] for j in range(3) if j != ax],
        "cross_axes": [AX[j] for j in range(3) if j != ax], "ref": profile_psd(bp, fb),
        "tol_lo": profile_psd(bp, fb) * 10 ** (-np.where(fb < 500, tol["below_500_hz"], tol["above_500_hz"]) / 10),
        "tol_hi": profile_psd(bp, fb) * 10 ** (np.where(fb < 500, tol["below_500_hz"], tol["above_500_hz"]) / 10),
        "grms_ctrl": grms_ctrl, "grms_ref": grms_ref, "grms_err_pct": 100 * (grms_ctrl / grms_ref - 1),
        "pct_lines_in_tol": float(100 * within.mean()), "max_dev_db": float(np.nanmax(np.abs(err_db[band]))),
        "df_hz": float(f[1] - f[0]), "n_averages": int(n_avg), "dof": int(dof), "ci90_factor": ci,
        "cross_grms": [float(np.sqrt(np.sum(Pc[band, j]) * (f[1] - f[0]))) for j in range(3) if j != ax],
    }
    out["input"]["cross_pct"] = [100 * c / grms_ctrl for c in out["input"]["cross_grms"]]

    # ---- grms vs time (1 s windows)
    w = int(fs_c)
    nw = len(ctrl) // w
    rms = lambda x: np.sqrt((x[: nw * w].reshape(nw, w, -1) ** 2).mean(1))
    rc, rmn = rms(ctrl), rms(mon)
    out["timeline"] = {"t": np.arange(nw) + 0.5, "ctrl": rc[:, ax], "mon": rmn[:, ax],
                       "cross": np.sqrt(np.sum(np.delete(rc, ax, axis=1) ** 2, axis=1))}

    # ---- amplitude statistics at full level
    z = xc[:, ax] / xc[:, ax].std()
    edges = np.linspace(-6, 6, 97)
    hist, _ = np.histogram(z, edges, density=True)
    zc = 0.5 * (edges[1:] + edges[:-1])
    out["pdf"] = {"x": zc, "measured": hist, "gauss": np.exp(-zc ** 2 / 2) / np.sqrt(2 * np.pi),
                  "kurtosis": float(kurtosis(z, fisher=False)), "skewness": float(skew(z)),
                  "crest_factor": float(np.abs(z).max()), "n": int(len(z))}

    # ---- fixture transmissibility (monitor / control), SDOF fit in band
    f2, H, coh = h1(ctrl[mc[full], ax], mon[mc[full], ax], fs_c, nps)
    sel = (f2 >= 20) & (f2 <= 2000) & (coh > 0.9)                    # in band, where the estimate is clean
    fit = least_squares(lambda p: np.log(sdof_T(f2[sel], p[0], p[1])) - np.log(np.abs(H[sel])),
                        x0=[2500.0, 10.0], bounds=([500, 1], [8000, 50]))
    fn_fit, Q_fit = fit.x
    fbt, Hb = logbin(f2, np.column_stack([np.abs(H), coh]), 10, 3000)
    out["transmissibility"] = {"f": fbt, "mag": Hb[:, 0], "coh": Hb[:, 1],
                               "fit": sdof_T(fbt, fn_fit, Q_fit), "fn_fit": float(fn_fit), "Q_fit": float(Q_fit),
                               "grms_mon": float(mon[mc[full], ax].std()),
                               "amplification_pct": float(100 * (mon[mc[full], ax].std() / xc[:, ax].std() - 1))}

    # ---- level table + rectification (mean shift vs input g^2 at the IMU, measured by the monitor)
    base_a, base_g = acc[mi[pre]].mean(0), gyr[mi[pre]].mean(0)
    rows = []
    for k, s in enumerate(sch):
        rows.append({"label": s["label"], "level_db": s["level_db"],
                     "grms_ctrl": float(ctrl[mc[k], ax].std()) if s["level_db"] is not None else 0.0,
                     "grms_mon": float(mon[mc[k], ax].std()) if s["level_db"] is not None else 0.0,
                     "g2_mon": float(mon[mc[k], ax].var()) if s["level_db"] is not None else 0.0,
                     "d_accel_ug": ((acc[mi[k]].mean(0) - base_a) * 1e6).tolist(),
                     "d_gyro_dph": (gyr[mi[k]].mean(0) - base_g).tolist(),
                     "accel_std_mg": (acc[mi[k]].std(0) * 1e3).tolist(),
                     "gyro_std_dph": gyr[mi[k]].std(0).tolist()})
    lv = [r for r in rows if r["level_db"] is not None]
    x = np.array([r["g2_mon"] for r in lv])
    da = np.array([r["d_accel_ug"] for r in lv])
    dg = np.array([r["d_gyro_dph"] for r in lv])
    slope = lambda y: float(x @ y / (x @ x))                     # least squares through the origin
    out["levels"] = rows
    out["rectification"] = {"g2": x, "d_accel_ug": da, "d_gyro_dph": dg,
                            "accel_vre_ug_per_g2": [slope(da[:, j]) for j in range(3)],
                            "gyro_g2_dph_per_g2": [slope(dg[:, j]) for j in range(3)]}

    # ---- pre/post shift (post minus pre, quiet segments)
    out["shift"] = {"accel_ug": ((acc[mi[post]].mean(0) - base_a) * 1e6).tolist(),
                    "gyro_dph": (gyr[mi[post]].mean(0) - base_g).tolist()}
    if key:                                           # noise floor of this measurement (no real shift)
        out["shift"]["floor_1sigma"] = shift_floor(key["scenario"], sch)

    # ---- IMU response: PSDs quiet vs full level, with the input at the IMU
    npi = 2048                                                          # 0.49 Hz lines at 1 kHz
    fa, Pa_q = welch(acc[mi[pre]], fs, nperseg=npi, axis=0)
    _, Pa_v = welch(acc[mi[full]], fs, nperseg=npi, axis=0)
    _, Pg_q = welch(gyr[mi[pre]], fs, nperseg=npi, axis=0)
    _, Pg_v = welch(gyr[mi[full]], fs, nperseg=npi, axis=0)
    fm, Pm = welch(mon[mc[full], ax], fs_c, nperseg=nps)
    fab, A = logbin(fa, np.column_stack([Pa_q, Pa_v, np.sqrt(Pg_q), np.sqrt(Pg_v)]), 1, 500)
    fmb, Pmb = logbin(fm, Pm, 10, 3000)
    out["response"] = {"f": fab, "accel_quiet": A[:, 0:3].T, "accel_vibe": A[:, 3:6].T,
                       "gyro_quiet": A[:, 6:9].T, "gyro_vibe": A[:, 9:12].T, "f_mon": fmb, "mon_psd": Pmb,
                       "nyquist_hz": fs / 2}

    # ---- frequency response of the IMU accel (input: monitor, decimated with a sharp FIR to 1 kHz)
    m1 = resample_poly(mon[mc[full]], 1, int(fs_c // fs), axis=0)
    a1 = acc[mi[full]]
    n1 = min(len(m1), len(a1))
    # align: both start at the same steady-segment time; lengths differ by rounding only
    fr, Ha, ca = h1(m1[:n1, ax], a1[:n1, ax], fs, 1024)
    ph = np.unwrap(np.angle(Ha))
    lo = (fr >= DELAY_BAND[0]) & (fr <= DELAY_BAND[1])                 # in the profile band, coherence ~1
    delay_ms = float(-np.polyfit(2 * np.pi * fr[lo], ph[lo], 1)[0] * 1e3)
    out["frf_accel"] = {"f": fr[1:], "mag_db": 20 * np.log10(np.abs(Ha[1:])), "phase_deg": np.degrees(ph[1:]),
                        "coh": ca[1:], "delay_ms": delay_ms}
    # gyro linear g-sensitivity via FRF from the monitor axis to each gyro (deg/h per g)
    g1, gcoh = [], []
    for j in range(3):
        fg, Hg, cg = h1(m1[:n1, ax], gyr[mi[full]][:n1, j], fs, 1024)
        b = (fg >= 30) & (fg <= 150)
        g1.append(float(np.median(np.abs(Hg[b]))))
        gcoh.append(float(np.mean(cg[b])))
    out["gsens"] = {"g1_dph_per_g": g1, "coherence_30_150hz": gcoh}
    out["health"] = {"imu_overrange_samples": int(np.count_nonzero(np.asarray(run.imu["status"]) & 1)),
                     "imu_seq_ok": bool(np.all(np.diff(np.asarray(run.imu["seq"], np.int64)) == 1)),
                     "daq_seq_ok": bool(np.all(np.diff(np.asarray(run.vib["seq"], np.int64)) == 1)),
                     "temp_span_c": float(np.ptp(np.asarray(run.hk["temp_gyro"], float))),
                     "supply_min_v": float(np.min(run.hk["supply_v"])), "supply_max_v": float(np.max(run.hk["supply_v"]))}

    # ---- truth, if the answer key is present
    if key:
        vm = key["scenario"]["vibe_model"]
        K2 = vm["accel"]["k2_ug_per_g2"]
        G1, G2 = np.array(vm["gyro"]["g_sens_deg_per_hr_per_g"]), np.array(vm["gyro"]["g2_sens_deg_per_hr_per_g2"])
        u0 = np.array([0, 0, -1.0])                         # static input in g (case Z down)
        sh = key["scenario"]["post_vibe_shift"].get(run.axis, {})
        sos = butter(vm["accel"]["lpf_order"], vm["accel"]["lpf_hz"], fs=vm["internal_rate_hz"], output="sos")
        ft = np.linspace(*DELAY_BAND, 51)                   # same band as the measured delay fit
        _, ht = sosfreqz(sos, worN=2 * np.pi * ft / vm["internal_rate_hz"])
        true_delay = -np.polyfit(2 * np.pi * ft, np.unwrap(np.angle(ht)), 1)[0]
        out["truth"] = {"accel_vre_ug_per_g2": K2[run.ax],
                        "gyro_g2_dph_per_g2": G2[:, run.ax].tolist(),
                        # linear coupling seen in this run: G1 plus the cross term of G2 with gravity, 2*G2*u0
                        "gyro_g1_eff_dph_per_g": np.abs(G1[:, run.ax] + 2 * G2[:, run.ax] * u0[run.ax]).tolist(),
                        "accel_shift_ug": sh.get("accel_ug", [0, 0, 0]), "gyro_shift_dph": sh.get("gyro_deg_per_hr", [0, 0, 0]),
                        "fixture_fn_hz": key["scenario"]["fixture"]["fn_hz"][run.ax], "fixture_Q": key["scenario"]["fixture"]["Q"][run.ax],
                        "accel_delay_ms": float(true_delay * 1e3)}
    return out


def analyze(path, verbose=True):
    path = Path(path)
    top = json.loads((path / "test_meta.json").read_text())
    kp = path / "answer_key.json"
    key = json.loads(kp.read_text()) if kp.exists() else None
    res = {"meta": top, "runs": {}}
    for axis, sub in top["runs"].items():
        res["runs"][axis] = analyze_run(VibeRun(path / sub), top, key)
        if verbose:
            r = res["runs"][axis]
            print(f"  run {axis}: ctrl {r['input']['grms_ctrl']:.2f} grms ({r['input']['grms_err_pct']:+.1f} %), "
                  f"{r['input']['pct_lines_in_tol']:.0f} % lines in tol, monitor {r['transmissibility']['grms_mon']:.2f} grms, "
                  f"VRE {r['rectification']['accel_vre_ug_per_g2'][AX.index(axis)]:.1f} ug/g2")
    res["checks"] = checks(res)
    return res


def checks(res):
    lim = res["meta"]["spec_limits"]
    tol = res["meta"]["profile"]["tolerance_db"]
    C = []
    add = lambda run, name, ok, detail, warn=False: C.append(
        {"run": run, "check": name, "status": "PASS" if ok else ("WARN" if warn else "FAIL"), "detail": detail})
    for a, r in res["runs"].items():
        i, h = r["input"], r["health"]
        add(a, "IMU and DAQ counters", h["imu_seq_ok"] and h["daq_seq_ok"], "no gaps" if h["imu_seq_ok"] and h["daq_seq_ok"] else "gaps found")
        add(a, "overall grms within tolerance", abs(i["grms_err_pct"]) <= tol["grms_pct"],
            f"{i['grms_ctrl']:.2f} grms vs {i['grms_ref']:.2f} ({i['grms_err_pct']:+.1f} %, limit ±{tol['grms_pct']} %)")
        add(a, "control PSD within tolerance bands", i["pct_lines_in_tol"] >= 90,
            f"{i['pct_lines_in_tol']:.1f} % of lines within ±{tol['below_500_hz']}/±{tol['above_500_hz']} dB; max deviation {i['max_dev_db']:.1f} dB")
        add(a, "cross-axis motion", max(i["cross_pct"]) < 50,
            f"cross-axis grms {', '.join(f'{c:.0f} %' for c in i['cross_pct'])} of drive axis (limit 50 %)")
        add(a, "IMU accelerometer over-range", h["imu_overrange_samples"] == 0,
            f"{h['imu_overrange_samples']} output samples flagged", warn=True)
        add(a, "gaussian drive (kurtosis ≈ 3)", abs(r["pdf"]["kurtosis"] - 3) < 0.3,
            f"kurtosis {r['pdf']['kurtosis']:.2f}, crest factor {r['pdf']['crest_factor']:.1f}", warn=True)
        ax = AX.index(a)
        v = r["rectification"]["accel_vre_ug_per_g2"][ax]
        add(a, "accel vibration rectification", abs(v) <= lim["accel_vre_ug_per_g2"],
            f"{v:.1f} µg/g² on the drive axis (limit {lim['accel_vre_ug_per_g2']})")
        gmax = max(abs(x) for x in r["rectification"]["gyro_g2_dph_per_g2"])
        add(a, "gyro vibration rectification", gmax <= lim["gyro_g2_deg_per_hr_per_g2"],
            f"worst gyro {gmax:.2f} °/h/g² (limit {lim['gyro_g2_deg_per_hr_per_g2']})")
        sh = r["shift"]
        sa = max(abs(x) for x in sh["accel_ug"])
        sg = max(abs(x) for x in sh["gyro_dph"])
        fl = sh.get("floor_1sigma")
        detail = f"accel {sa:.0f} µg (limit {lim['accel_shift_ug']}), gyro {sg:.2f} °/h (limit {lim['gyro_shift_deg_per_hr']})"
        ok = sa <= lim["accel_shift_ug"] and sg <= lim["gyro_shift_deg_per_hr"]
        resolvable = True
        if fl:
            fa, fg = max(fl["accel_ug"]), max(fl["gyro_dph"])
            detail += f"; noise floor 1σ {fa:.0f} µg, {fg:.1f} °/h"
            resolvable = 3 * fa <= lim["accel_shift_ug"] and 3 * fg <= lim["gyro_shift_deg_per_hr"]
            if not resolvable:
                detail += " (limit below 3σ: not resolvable)"
        add(a, "pre/post bias shift", ok and resolvable, detail, warn=ok)   # in limit but unresolvable -> WARN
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
    if isinstance(o, np.integer):
        return int(o)
    return o


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("dataset", type=Path)
    a = ap.parse_args()
    res = analyze(a.dataset)
    from analysis.vibe_plots import render
    render(res, a.dataset)
    (a.dataset / "report.json").write_text(json.dumps(to_jsonable(res), indent=1))
    lines = [f"Random vibration report: {res['meta']['scenario']}  ({res['meta']['profile']['name']}, {res['meta']['profile']['grms']:.2f} grms)", ""]
    for c in res["checks"]:
        lines.append(f"[{c['status']:4s}] run {c['run']}  {c['check']}: {c['detail']}")
    (a.dataset / "report.txt").write_text("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
