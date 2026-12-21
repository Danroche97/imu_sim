"""Data-integrity and environment sanity checks, the kind usually run on an IMU downlink stream
before any performance analysis: counters, timing, status words, temperatures, supply, and
physics sanity (|f| = local g, |omega| ~ Earth rate when static).
"""
import matplotlib.pyplot as plt
import numpy as np

from imusim import frames
from analysis.common import AX, COLORS, DPH, GRAY, PASS_C, TXT, TXT2, UG, WARN_C, style
from analysis.filters import block_mean, envelope, triangular_ma

THERMAL_RATE_LIMIT_C_PER_MIN = 0.05   # example stability criterion; set to your test procedure's value


def _check(name, ok, detail):
    return {"check": name, "status": "PASS" if ok else "WARN", "detail": detail}


def thermal_stable_time(t_s, temps, fs_hk, limit=THERMAL_RATE_LIMIT_C_PER_MIN):
    """Rate of change (degC/min, 60 s triangular smoothing) of each temperature column, and the
    first time after which every column stays below `limit` for the rest of the record."""
    rates = []
    for c in temps.T:
        y, off = triangular_ma(c, fs_hk, 60.0)
        r = np.full(len(c), np.nan)
        r[off:off + len(y)] = np.gradient(y) * fs_hk * 60.0
        rates.append(r)
    rates = np.array(rates).T
    worst = np.nanmax(np.abs(rates), axis=1)
    bad = np.flatnonzero(~(worst < limit) & ~np.isnan(worst))
    t_stable = t_s[bad[-1] + 1] if bad.size and bad[-1] + 1 < len(t_s) else (t_s[0] if not bad.size else np.nan)
    return rates, float(t_stable)


def run(ds, nbins=3000):
    imu, hk, tr, fs = ds.imu, ds.hk, ds.truth, ds.fs
    site = ds.meta["site"]
    out = {"checks": []}
    C = out["checks"]

    # ---- counters and timing
    seq = np.asarray(imu["seq"], np.int64)
    dseq = np.diff(seq)
    t_ns = np.asarray(imu["t_ns"], np.int64)
    dt_ms = np.diff(t_ns) / 1e6
    del seq, t_ns                  # record-length int64 arrays: 2 GB each on a 72 h run
    n_exp = int(round(ds.meta["duration_s"] * fs))
    C.append(_check("IMU record count", len(imu) == n_exp, f"{len(imu):,} records, expected {n_exp:,}"))
    C.append(_check("IMU sequence continuity", bool(np.all(dseq == 1)),
                    f"gaps {int(np.sum(dseq > 1))}, duplicates/resets {int(np.sum(dseq < 1))}"))
    C.append(_check("IMU sample interval", bool(np.all(np.abs(dt_ms - 1000 / fs) < 0.05 * 1000 / fs)),
                    f"min {dt_ms.min():.6f} ms, max {dt_ms.max():.6f} ms, nominal {1000 / fs:.6f} ms"))
    st = np.asarray(imu["status"])
    C.append(_check("IMU status word", int(np.count_nonzero(st)) == 0, f"{int(np.count_nonzero(st))} non-zero"))
    for name, s in (("HK", hk), ("truth", tr)):
        d = np.diff(np.asarray(s["seq"], np.int64))
        C.append(_check(f"{name} sequence continuity", bool(np.all(d == 1)), f"gaps {int(np.sum(d > 1))}"))
    span = lambda s: (s["t_ns"][0] / 1e9, s["t_ns"][-1] / 1e9)
    (i0, i1), (h0, h1), (r0, r1) = span(imu), span(hk), span(tr)
    C.append(_check("stream time overlap", max(i0, h0, r0) < 1 and min(i1, h1, r1) > i1 - 1,
                    f"IMU {i0:.1f}-{i1:.1f} s, HK {h0:.1f}-{h1:.1f} s, truth {r0:.1f}-{r1:.1f} s"))

    # ---- environment
    th = hk["t_ns"] / 1e9
    temps = np.column_stack([hk["temp_gyro"], hk["temp_accel"]]).astype(float)
    rates, t_stable = thermal_stable_time(th, temps, ds.fs_hk)
    C.append(_check("thermal stabilisation", np.isfinite(t_stable) and t_stable < 0.5 * th[-1],
                    f"all dies < {THERMAL_RATE_LIMIT_C_PER_MIN} degC/min from t = {t_stable / 60:.1f} min "
                    f"(suggest --start-s {int(np.ceil(t_stable / 60) * 60)} if thermal effects matter)"))
    out["t_stable_s"] = t_stable
    late = th > t_stable
    spread = float(np.ptp(temps[late], axis=0).max()) if late.any() else float("nan")
    C.append(_check("die temperature range after stabilisation", spread < 1.0, f"max peak-to-peak {spread:.2f} degC"))
    v = np.asarray(hk["supply_v"], float)
    C.append(_check("supply voltage", bool(np.all(np.abs(v - np.median(v)) < 0.05)),
                    f"{v.min():.4f} - {v.max():.4f} V (median {np.median(v):.4f})"))
    cham = np.asarray(tr["chamber_temp_c"], float)
    C.append(_check("chamber temperature", float(np.ptp(cham)) < 0.5, f"peak-to-peak {np.ptp(cham):.3f} degC"))

    # ---- table / truth
    e_o = (np.asarray(tr["outer_pos_deg"]) - tr["outer_cmd_deg"]) * 3600
    e_i = (np.asarray(tr["inner_pos_deg"]) - tr["inner_cmd_deg"]) * 3600
    inpos = (np.asarray(tr["status"]) & 0b11) == 0b11
    C.append(_check("table in position", bool(inpos.all()), f"{100 * inpos.mean():.2f} % of truth records"))
    C.append(_check("table position error", float(max(np.abs(e_o).max(), np.abs(e_i).max())) < 5,
                    f"max |outer| {np.abs(e_o).max():.2f}\", max |inner| {np.abs(e_i).max():.2f}\""))

    # ---- physics sanity: magnitudes do not depend on mounting, so they check data before any frame math
    nb = int(10 * fs)
    fbar = np.column_stack([block_mean(imu["accel"][:, i], nb) for i in range(3)])
    wbar = np.column_stack([block_mean(imu["gyro"][:, i], nb) for i in range(3)])
    tb = (np.arange(len(fbar)) + 0.5) * 10
    g = site["gravity_m_s2"]
    fn = np.linalg.norm(fbar, axis=1)
    wn = np.linalg.norm(wbar, axis=1)
    C.append(_check("|accel| = local g", abs(np.median(fn) - g) < 2e-3 * g,
                    f"median |f| - g = {(np.median(fn) - g) / UG:+.0f} ug (local g {g:.5f} m/s^2)"))
    C.append(_check("|gyro| ~ Earth rate", np.median(wn) < 10 * frames.OMEGA_IE,
                    f"median |w| = {np.median(wn) / DPH:.2f} deg/h (Earth rate {frames.OMEGA_IE / DPH:.2f} deg/h; "
                    "difference is mostly gyro bias)"))
    # saturation: output stuck at an extreme
    for sensor in ("gyro", "accel"):
        x = np.asarray(imu[sensor][: min(len(imu), 600_000)], float)
        stuck = [int(np.sum(np.diff(x[:, i]) == 0)) for i in range(3)]
        C.append(_check(f"{sensor} not stuck/saturated (first 10 min)", max(stuck) < 100,
                        f"repeated identical samples per axis: {stuck}"))

    out["series"] = dict(th=th, temps_gyro=np.asarray(hk["temp_gyro"], float), temps_accel=np.asarray(hk["temp_accel"], float),
                         temp_board=np.asarray(hk["temp_board"], float), rates=rates, supply=v,
                         t_tr=np.asarray(tr["t_ns"]) / 1e9, chamber=cham, ambient=np.asarray(tr["ambient_temp_c"], float),
                         tb=tb, fnorm_minus_g=fn - g, wnorm=wn, enc_outer=e_o, enc_inner=e_i, dt_ms=dt_ms,
                         status_nonzero=(st != 0), table_not_inpos=~inpos)

    # ---------------------------------------------------------------- figure
    hours = lambda t: np.asarray(t) / 3600
    fig, axs = plt.subplots(8, 1, figsize=(12, 19), sharex=True, constrained_layout=True)
    T = len(dt_ms) / fs
    lo, hi, _ = envelope(dt_ms, nbins)
    tbin = hours((np.arange(nbins) + 0.5) * T / nbins)
    ax = axs[0]
    ax.axhline(1000 / fs, color=TXT2, lw=1, ls="--", label="nominal")
    ax.plot(tbin, hi, color=COLORS[0], lw=1.5, label="max per bin")
    ax.plot(tbin, lo, color=COLORS[1], lw=1.5, ls=(0, (4, 3)), label="min per bin")
    ax.set_ylabel("IMU Δt (ms)")
    ax.set_ylim(1000 / fs * 0.9, 1000 / fs * 1.1)
    gaps = np.flatnonzero(dseq != 1)
    if gaps.size:
        ax.plot(hours(gaps / fs), np.full(gaps.size, 1000 / fs), "|", color=WARN_C, ms=12, label="seq gap")
    ax.set_title("Data integrity: sample interval (sequence gaps marked if any)", loc="left", fontsize=10, color=TXT)

    ax = axs[1]
    st_lo, st_hi, _ = envelope((st != 0).astype(float), nbins)
    ax.step(tbin, st_hi, color=COLORS[1], lw=1.5, where="mid", label="IMU status ≠ 0")
    ax.step(hours(tr["t_ns"][::100] / 1e9), 1 - inpos[::100], color=COLORS[2], lw=1.5, where="mid",
            label="table NOT in position")
    ax.set_ylim(-0.1, 1.1); ax.set_yticks([0, 1]); ax.set_yticklabels(["ok", "flag"])
    ax.set_title("Status flags", loc="left", fontsize=10, color=TXT)

    ax = axs[2]
    for i in range(3):
        ax.plot(hours(th), hk["temp_gyro"][:, i], color=COLORS[i], lw=1.2, label=f"gyro {ds.labels['gyro'][i]}")
        ax.plot(hours(th), hk["temp_accel"][:, i], color=COLORS[i], lw=1.0, ls=":", label=f"accel {AX[i]}")
    ax.plot(hours(th), hk["temp_board"], color=TXT2, lw=1.2, ls="-.", label="board")
    ax.plot(hours(tr["t_ns"][::100] / 1e9), cham[::100], color=TXT2, lw=1.2, label="chamber air")
    ax.plot(hours(tr["t_ns"][::100] / 1e9), tr["ambient_temp_c"][::100], color=GRAY, lw=1.0, ls="--", label="lab ambient")
    ax.set_ylabel("temperature (°C)")
    ax.set_title("Temperatures (die per sensor, board, chamber, lab)", loc="left", fontsize=10, color=TXT)

    ax = axs[3]
    for i in range(3):
        ax.plot(hours(th), rates[:, i], color=COLORS[i], lw=1.1, label=f"gyro {ds.labels['gyro'][i]}")
        ax.plot(hours(th), rates[:, 3 + i], color=COLORS[i], lw=0.9, ls=":", label=f"accel {AX[i]}")
    for s in (1, -1):
        ax.axhline(s * THERMAL_RATE_LIMIT_C_PER_MIN, color=TXT2, lw=1, ls="--")
    if np.isfinite(t_stable):
        ax.axvspan(0, hours(t_stable), color=WARN_C, alpha=0.08, lw=0)
        ax.text(hours(t_stable), THERMAL_RATE_LIMIT_C_PER_MIN * 2.5, f"  stable from {t_stable / 60:.0f} min",
                color=TXT, fontsize=9, va="bottom")
    ax.set_ylim(-0.25, 0.6)
    ax.set_ylabel("dT/dt (°C/min)")
    ax.set_title(f"Temperature rate of change (60 s triangular smoothing); dashed = ±{THERMAL_RATE_LIMIT_C_PER_MIN} °C/min "
                 "stability limit; shaded = warm-up", loc="left", fontsize=10, color=TXT)

    ax = axs[4]
    lo, hi, _ = envelope(v, 2000)
    tv = hours((np.arange(2000) + 0.5) * th[-1] / 2000)
    ax.fill_between(tv, lo, hi, color=COLORS[0], alpha=0.35, lw=0, label="min–max per bin")
    y, off = triangular_ma(v, ds.fs_hk, 60.0)
    ax.plot(hours(th[off:off + len(y)]), y, color=COLORS[0], lw=1.5, label="60 s triangular MA")
    ax.set_ylabel("supply (V)")
    ax.set_title("IMU supply voltage", loc="left", fontsize=10, color=TXT)

    ax = axs[5]
    ax.plot(hours(tb), (fn - g) / UG, color=COLORS[0], lw=1.2, label="|f̄| − g  (10 s means)")
    ax.axhline(0, color=TXT2, lw=1, ls="--")
    ax.set_ylabel("|f| − g (µg)")
    ax.set_title("Accelerometer magnitude vs. local gravity (independent of mounting; offset = bias/scale error along g)",
                 loc="left", fontsize=10, color=TXT)

    ax = axs[6]
    ax.plot(hours(tb), wn / DPH, color=COLORS[0], lw=1.0, label="|ω̄|  (10 s means)")
    y, off = triangular_ma(wn, 0.1, 600.0)
    ax.plot(hours(tb[off:off + len(y)]), y / DPH, color=COLORS[1], lw=1.8, label="10 min triangular MA")
    ax.axhline(frames.OMEGA_IE / DPH, color=TXT2, lw=1, ls="--", label="Earth rate")
    ax.set_ylabel("|ω| (deg/h)")
    ax.set_title("Gyro magnitude vs. Earth rate (static; difference is mostly gyro bias)", loc="left", fontsize=10, color=TXT)

    ax = axs[7]
    tt = hours(tr["t_ns"] / 1e9)
    tx = hours((np.arange(2000) + 0.5) * tt[-1] * 3600 / 2000)
    lo, hi, _ = envelope(e_o, 2000)
    ax.fill_between(tx, lo, hi, color=COLORS[0], alpha=0.35, lw=0, label="outer axis (min–max)")
    lo, hi, _ = envelope(e_i, 2000)
    ax.plot(tx, lo, color=COLORS[1], lw=0.8, label="inner axis (min–max)")
    ax.plot(tx, hi, color=COLORS[1], lw=0.8)
    ax.set_ylabel("position − cmd (arcsec)")
    ax.set_xlabel("time since power-on (h)")
    ax.set_title("Rate table: encoder position minus command", loc="left", fontsize=10, color=TXT)

    for k, ax in enumerate(axs):
        style(ax, minor=False)
        ax.legend(frameon=False, fontsize=8, ncol=5, labelcolor=TXT, loc="center right" if k == 2 else "upper right")
    n_warn = sum(c["status"] == "WARN" for c in C)
    fig.suptitle(f"{ds.meta['scenario']}: health & sanity checks — {len(C) - n_warn} PASS, {n_warn} WARN (simulated data)",
                 x=0.01, ha="left", fontsize=12, color=PASS_C if n_warn == 0 else WARN_C)
    out["figure"] = fig
    return out
