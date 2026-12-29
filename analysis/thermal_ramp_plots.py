"""PNG report for the thermal ramp test.

thermal_ramp_overview.png  chamber and die temperature through the ramps, die rate, die lag behind the chamber
thermal_ramp_gyro.png      bias vs die temperature (one point per 60 s static window) with ramp, step and true curves,
                           and the fit residual vs time
thermal_ramp_accel.png     the same for the accelerometers
thermal_ramp_compare.png   check run compensated with the ramp coefficients vs the step coefficients
thermal_ramp_checks.png    check list
"""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from analysis.common import AX, COLORS, GRAY, PASS_C, TXT, TXT2, style
from analysis.thermal_plots import DOWN_C, UN, UP_C, _leg, _t, checks_fig

HOLD_C = GRAY


def _leg_spans(ax, meta):
    for L in meta["legs"]:
        if L["direction"] == "hold":
            continue
        ax.axvspan(L["t0_s"] / 3600, L["t_ramp1_s"] / 3600, color=DOWN_C if L["direction"] == "down" else UP_C, alpha=0.06, lw=0)


def overview_fig(res):
    T, m, rows, lg = res["temps"], res["meta"], res["rows"], res["lag"]
    fig, axs = plt.subplots(3, 1, figsize=(17, 12), constrained_layout=True, sharex=True)
    ax = axs[0]
    ax.plot(T["t_h"], T["chamber"], color=TXT, lw=1.2, label="chamber air")
    for j in range(3):
        ax.plot(T["t_h"], np.asarray(T["gyro"])[:, j], color=COLORS[j], lw=1, label=f"gyro {AX[j]} die")
    _leg_spans(ax, m)
    ax.set_ylabel("°C")
    _t(ax, "Temperatures: 1 °C/min ramps, dwells at −40 and +85 °C (shading: blue cooling, red heating). The table keeps cycling the 6 tumble positions throughout")
    _leg(ax, loc="upper right")
    style(ax, minor=False)
    ax = axs[1]
    for j in range(3):
        ax.plot(T["t_h"], np.asarray(T["rate_gyro"])[:, j], color=COLORS[j], lw=1, label=f"gyro {AX[j]} die")
    _leg_spans(ax, m)
    ax.axhline(0, color=GRAY, lw=0.8)
    ax.set_ylabel("die dT/dt (°C/min)")
    _t(ax, "Die rate of change: the dT/dt term is excited on the ramps and decays to zero in the dwells, while the hysteresis state holds")
    _leg(ax, loc="upper right")
    style(ax, minor=False)
    ax = axs[2]
    th = np.array([r["t"] for r in rows]) / 3600
    ax.plot(th, lg["lag_c"], ".", color=COLORS[0], ms=3, label="gyro X die − chamber air − self-heating")
    use = np.array([r["use_gyro"] for r in rows])
    ax.plot(th[~use], np.array(lg["lag_c"])[~use], "x", color=TXT2, ms=4, label="left out of the fit (within 10 °C of a reversal)")
    _leg_spans(ax, m)
    ax.axhline(0, color=GRAY, lw=0.8)
    ax.set_ylabel("°C")
    ax.set_xlabel("hours")
    _t(ax, f"Die lag behind the chamber: up to {lg['max_lag_c']:.1f} °C at 1 °C/min. The fit uses each die's own sensor, so the lag shifts where points land, not the model")
    _leg(ax, loc="lower left")
    style(ax, minor=False)
    fig.suptitle(f"{m['scenario']}: static thermal ramp, {m['duration_s'] / 3600:.1f} h (simulated data)", x=0.01, ha="left", fontsize=12, color=TXT)
    return fig


def sensor_fig(res, sensor, step=None):
    f, c, rows = res["fits"][sensor], res["coef"][sensor], res["rows"]
    tr = res.get("truth", {}).get(sensor)
    un = UN[sensor][0]
    d = np.array([r["dir"] for r in rows])
    use = f["use"]
    fig, axs = plt.subplots(2, 3, figsize=(17, 9.5), constrained_layout=True)
    Tg = np.linspace(-36, 93, 200)
    for j in range(3):
        col = COLORS[j]
        T, b = f["T"][:, j], f["bias_pts"][:, j]
        ax = axs[0, j]
        for mask, colr, lab in ((use & (d < 0), DOWN_C, "cooling"), (use & (d > 0), UP_C, "heating"), (use & (d == 0), GRAY, "start hold")):
            ax.plot(T[mask], b[mask], ".", color=colr, ms=4, alpha=0.7, label=lab)
        ax.plot(T[~use], b[~use], "x", color=TXT2, ms=3, alpha=0.5, label="left out (near reversal)")
        ax.plot(Tg, np.polyval(c["bias_poly"][j], Tg - 25), color=col, lw=1.8, label="ramp fit (cubic)")
        if step:
            ax.plot(Tg, np.polyval(step[sensor]["bias_poly"][j], Tg - 25), color=TXT, lw=1, ls="-.", label="step cal fit")
        if tr:
            ax.plot(tr["T"], tr["bias"][:, j], color=TXT, lw=1, ls="--", label="truth")
        ax.set_xlabel("die temperature (°C)")
        ax.set_ylabel(f"bias ({un})")
        _t(ax, f"{sensor} {AX[j]}: bias vs die temperature (dT/dt, hysteresis, drift{', SF/misalignment' if sensor == 'accel' else ''} removed)")
        _leg(ax, loc="best", markerscale=2)
        style(ax, minor=False)
        ax = axs[1, j]
        th = f["t_h"]
        ax.plot(th[use], f["resid"][use, j], ".", color=col, ms=3)
        ax.plot(th[~use], f["resid"][~use, j], "x", color=TXT2, ms=3)
        _leg_spans(ax, res["meta"])
        ax.axhline(0, color=GRAY, lw=0.8)
        ax.set_xlabel("hours")
        ax.set_ylabel(f"residual ({un})")
        h, rc = c["hysteresis_half_width"][j], c["rate_coeff"][j]
        sg = res.get("sigma", {}).get(sensor)
        txt = f"dT/dt {rc:.1f}" + (f"±{sg['rate'][j]:.1f}" if sg else "") + f", hyst ±{abs(h):.1f}" + (f"±{sg['hyst'][j]:.1f}" if sg else "")
        if tr:
            txt += f" (truth {tr['rate_coeff'][j]:.1f}, ±{tr['hysteresis_half_width'][j]:.1f})"
        _t(ax, f"{sensor} {AX[j]}: fit residual, rms {f['resid_rms'][j]:.1f} {un}. {txt}")
        style(ax, minor=False)
    fig.suptitle(f"{res['meta']['scenario']}: {sensor} thermal model from one static ramp (simulated data)", x=0.01, ha="left", fontsize=12, color=TXT)
    return fig


def compare_fig(res):
    a, b = res["check_ramp"], res.get("check_step")
    lim = a["meta"]["spec_limits"]
    fig, axs = plt.subplots(2, 3, figsize=(17, 9.5), constrained_layout=True)
    for r, (sensor, L) in enumerate((("gyro", lim["gyro_bias_deg_per_hr"]), ("accel", lim["accel_bias_ug"]))):
        un, u = UN[sensor]
        for j in range(3):
            ax = axs[r, j]
            for name, R, ls, mk in (("ramp coefficients (6.9 h)", a, "-", "o"), ("step coefficients (24.7 h)", b, "--", "s")):
                if R is None:
                    continue
                T = np.array([p[sensor]["T"][j] for p in R["comp"]])
                y = np.array([p[sensor]["b"][j] for p in R["comp"]]) * u
                o = np.argsort(T)
                ax.plot(T[o], y[o], ls, marker=mk, color=COLORS[j] if R is a else TXT2, ms=5, lw=1, mfc="white" if R is not a else None, label=name)
            ax.axhspan(-L, L, color=PASS_C, alpha=0.08, lw=0)
            for v in (L, -L):
                ax.axhline(v, color=PASS_C, lw=0.8, ls="--")
            fl = a.get("floor", {}).get(sensor)
            if fl:
                P = fl["worst_p95"][j]
                for v in (P, -P):
                    ax.axhline(v, color=GRAY, lw=1, ls="-.")
                ax.plot([], [], color=GRAY, ls="-.", label=f"noise floor, ramp cal (±{P:.0f})")
            ton = res.get("check_ramp", {}).get("truth", {}).get("turn_on", {}).get(sensor)
            if ton:
                ax.axhline(ton[j], color=COLORS[j], lw=0.8, ls=":")
            ax.axhline(0, color=GRAY, lw=0.8)
            ax.set_xlabel("die temperature (°C)")
            ax.set_ylabel(f"compensated bias ({un})")
            _t(ax, f"{sensor} {AX[j]}: check run, compensated · band = spec ±{L} · dotted = turn-on offset")
            _leg(ax, loc="best")
            style(ax, minor=False)
    fig.suptitle("Same check run, two calibrations: static ramp vs temperature steps (simulated data)", x=0.01, ha="left", fontsize=12, color=TXT)
    return fig


def render(res, out_dir, step=None):
    figs = [("thermal_ramp_overview", overview_fig), ("thermal_ramp_gyro", lambda r: sensor_fig(r, "gyro", step)),
            ("thermal_ramp_accel", lambda r: sensor_fig(r, "accel", step)), ("thermal_ramp_checks", checks_fig)]
    if "check_ramp" in res:
        figs.insert(3, ("thermal_ramp_compare", compare_fig))
    for name, fn in figs:
        fig = fn(res)
        fig.savefig(f"{out_dir}/{name}.png", dpi=110)
        plt.close(fig)
        print(f"  wrote {out_dir}/{name}.png")
