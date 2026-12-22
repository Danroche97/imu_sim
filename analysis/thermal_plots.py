"""PNG report for the thermal step test.

cal:   thermal_cal_overview.png  temperatures, misalignment vs T, thermal-gradient (dT/dt) term
       thermal_cal_gyro.png      bias, scale factor and fit residual vs die temperature, per gyro
       thermal_cal_accel.png     the same for the accelerometers
check: thermal_check.png         per-plateau bias / scale factor, uncompensated vs compensated
       thermal_check_soak.png    continuous residual through ramps and soaks (Z up), with and without the dT/dt term
"""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from analysis.common import AX, COLORS, GRAY, PASS_C, TXT, TXT2, WARN_C, style

UN = {"gyro": ("°/h", 1 / (np.pi / 180 / 3600)), "accel": ("µg", 1 / 9.80665e-6)}
DOWN_C, UP_C = "#257de0", "#d03b3b"


def _t(ax, s):
    ax.set_title(s, loc="left", fontsize=10, color=TXT)


def _leg(ax, **kw):
    ax.legend(fontsize=7.5, frameon=False, **kw)


def _dir_mask(pl):
    a = np.array([p["approach"] for p in pl])
    return a == "down", a == "up", (a != "down") & (a != "up")


def _scatter_dir(ax, T, y, pl, color):
    dn, up, st = _dir_mask(pl)
    ax.plot(T[dn], y[dn], "v", color=color, ms=6, mfc="white", mew=1.5, label="cooling (approached from above)")
    ax.plot(T[up], y[up], "^", color=color, ms=6, label="heating (approached from below)")
    ax.plot(T[st], y[st], "o", color=color, ms=6, mfc=GRAY, label="start")


def sensor_fig(res, sensor):
    f, c, pl, tr = res["fits"][sensor], res["coef"][sensor], res["plateaus"], res.get("truth", {}).get(sensor)
    un = UN[sensor][0]
    fig, axs = plt.subplots(3, 3, figsize=(17, 12.5), constrained_layout=True)
    Tg = np.linspace(min(f["T"].min(), -40), max(f["T"].max(), 90), 200)
    for j in range(3):
        col = COLORS[j]
        T = f["T"][:, j]
        d = Tg - c["t_ref_c"]
        # bias
        ax = axs[0, j]
        _scatter_dir(ax, T, f["b"][:, j], pl, col)
        ax.plot(Tg, np.polyval(c["bias_poly"][j], d), color=col, lw=1.4, label="cubic fit")
        if tr:
            ax.plot(tr["T"], tr["bias"][:, j], color=TXT, lw=1, ls="--", label="truth")
        ax.set_ylabel(f"bias ({un})")
        _t(ax, f"{sensor} {AX[j]}: bias vs die temperature")
        _leg(ax, loc="best")
        style(ax, minor=False)
        # scale factor
        ax = axs[1, j]
        sf = f["sf_ppm"][:, j]
        if c["sf_poly_ppm"][j] is None:
            ax.text(0.5, 0.5, "not observable in this mounting:\naccel Y lies on the inner table axis\nand never sees gravity",
                    ha="center", va="center", transform=ax.transAxes, color=WARN_C, fontsize=10)
            if tr:
                ax.plot(tr["T"], tr["sf_ppm"][:, j], color=TXT, lw=1, ls="--", label="truth (uncalibrated)")
                _leg(ax, loc="lower left")
        else:
            _scatter_dir(ax, T, sf, pl, col)
            ax.plot(Tg, np.polyval(c["sf_poly_ppm"][j], d), color=col, lw=1.4, label="quadratic fit")
            if tr:
                ax.plot(tr["T"], tr["sf_ppm"][:, j], color=TXT, lw=1, ls="--", label="truth")
            _leg(ax, loc="best")
        ax.set_ylabel("scale-factor error (ppm)")
        _t(ax, f"{sensor} {AX[j]}: scale factor vs die temperature")
        style(ax, minor=False)
        # residual
        ax = axs[2, j]
        r = f["bias_resid"][:, j]
        dn, up, st = _dir_mask(pl)
        ax.plot(T[dn], r[dn], "v", color=DOWN_C, ms=7, label="cooling")
        ax.plot(T[up], r[up], "^", color=UP_C, ms=7, label="heating")
        ax.plot(T[st], r[st], "o", color=GRAY, ms=6, label="start")
        h = c["hysteresis_half_width"][j]
        ax.axhline(h, color=UP_C, lw=0.8, ls=":")
        ax.axhline(-h, color=DOWN_C, lw=0.8, ls=":")
        ax.axhline(0, color=GRAY, lw=0.8)
        ax.set_xlabel("die temperature (°C)")
        ax.set_ylabel(f"bias − fit ({un})")
        hs = c.get("hysteresis_sigma_wander")
        txt = f"hysteresis ±{abs(h):.2f}" + (f" (1σ {hs[j]:.1f})" if hs else "") + f" {un}"
        if tr:
            txt += f" (truth ±{tr['hysteresis_half_width'][j]:.2f})"
        _t(ax, f"{sensor} {AX[j]}: fit residual, {txt}")
        _leg(ax, loc="best")
        style(ax, minor=False)
    for ax in axs[:2].ravel():
        ax.set_xlabel("die temperature (°C)")
    fig.suptitle(f"{res['meta']['scenario']}: {sensor} thermal model from the uncompensated run (simulated data)",
                 x=0.01, ha="left", fontsize=12, color=TXT)
    return fig


def overview_fig(res):
    fig, axs = plt.subplots(2, 2, figsize=(17, 10), constrained_layout=True)
    T = res["temps"]
    ax = axs[0, 0]
    ax.plot(T["t_h"], T["chamber"], color=TXT2, lw=1, label="chamber air")
    for j in range(3):
        ax.plot(T["t_h"], np.asarray(T["gyro"])[:, j], color=COLORS[j], lw=1.2, label=f"gyro {AX[j]} die")
    for p in res["meta"]["plateaus"]:
        ax.axvspan(p["t_meas0_s"] / 3600, p["t_meas1_s"] / 3600, color=PASS_C, alpha=0.15, lw=0)
    ax.set_xlabel("hours")
    ax.set_ylabel("°C")
    _t(ax, "Chamber and die temperatures (green: positions + rate steps after the soak)")
    _leg(ax, loc="upper left")
    style(ax, minor=False)
    # misalignment
    ax = axs[0, 1]
    f = res["fits"]["gyro"]
    tr = res.get("truth", {}).get("gyro")
    k = 0
    for i in range(3):
        for j in range(3):
            if i == j:
                continue
            col = plt.cm.tab10(k)
            ax.plot(f["T"][:, i], f["K"][:, i, j] * 1e6, "o-", color=col, ms=4, lw=0.8, label=f"K{AX[i]}{AX[j]}")
            if tr:
                ax.axhline(tr["misalignment_urad"][i][j], color=col, lw=0.8, ls="--")
            k += 1
    ax.set_xlabel("die temperature (°C)")
    ax.set_ylabel("µrad")
    _t(ax, "Gyro misalignment (off-diagonal K) per plateau: constant over temperature (dashed: truth incl. fixture)")
    _leg(ax, loc="center right", ncol=2)
    style(ax, minor=False)
    # dT/dt
    for col_i, sensor in enumerate(("gyro", "accel")):
        ax = axs[1, col_i]
        sf, c, sb = res["soak_fit"][sensor], res["coef"][sensor], res["soak"]
        un = UN[sensor][0]
        for j in range(3):
            x = sf["rate"][:, j]
            y = sf["resid"][:, j]
            ax.plot(x, y, ".", color=COLORS[j], ms=1.5, alpha=0.35)
            xs = np.linspace(x.min(), x.max(), 10)
            lab = f"{sensor} {AX[j]}: {c['rate_coeff'][j]:.2f}"
            if "truth" in res:
                lab += f" (truth {res['truth'][sensor]['rate_coeff'][j]:g})"
            ax.plot(xs, c["rate_coeff"][j] * xs, color=COLORS[j], lw=1.6, label=lab + f" {un} per °C/min")
        ax.axhline(0, color=GRAY, lw=0.8)
        ax.set_xlabel("die temperature rate of change, dT/dt (°C/min)")
        ax.set_ylabel(f"residual during ramps and soaks ({un})")
        _t(ax, f"{sensor}: thermal-gradient term (residual after bias(T), K(T), offset per soak)")
        _leg(ax, loc="upper left")
        style(ax, minor=False)
    fig.suptitle(f"{res['meta']['scenario']}: test profile, misalignment and dT/dt (simulated data)", x=0.01, ha="left", fontsize=12, color=TXT)
    return fig


def check_fig(res):
    lim = res["meta"]["spec_limits"]
    fig, axs = plt.subplots(4, 2, figsize=(17, 17), constrained_layout=True)
    rows = [("gyro", "b", "bias", lim["gyro_bias_deg_per_hr"]), ("gyro", "sf", "scale-factor error (ppm)", lim["gyro_sf_ppm"]),
            ("accel", "b", "bias", lim["accel_bias_ug"]), ("accel", "sf", "scale-factor error (ppm)", lim["accel_sf_ppm"])]
    for r, (sensor, q, lab, L) in enumerate(rows):
        un, u = UN[sensor]
        for c, (name, ests) in enumerate((("uncompensated", res["raw"]), ("compensated", res["comp"]))):
            ax = axs[r, c]
            T = np.array([p[sensor]["T"] for p in ests])
            if q == "b":
                y = np.array([p[sensor]["b"] for p in ests]) * u
                ylab = f"{lab} ({un})"
            else:
                K = np.array([p[sensor]["K"] for p in ests])
                y = (np.einsum("pjj->pj", K) - 1) * 1e6
                ylab = lab
            order = np.argsort(T[:, 0])
            for j in range(3):
                if np.all(~np.isfinite(y[:, j])):
                    continue
                ax.plot(T[order, j], y[order, j], "o-", color=COLORS[j], ms=5, lw=1, label=f"{sensor} {AX[j]}")
            fl = res.get("floor", {}).get(sensor)
            if c == 1 and q == "b" and fl:
                P = max(fl["worst_p95"])
                for v in (P, -P):
                    ax.axhline(v, color=GRAY, lw=1, ls="-.")
                ax.plot([], [], color=GRAY, ls="-.", label=f"noise floor, 95% worst (±{P:.0f})")
            if c == 1:
                ax.axhspan(-L, L, color=PASS_C, alpha=0.08, lw=0)
                for v in (L, -L):
                    ax.axhline(v, color=PASS_C, lw=0.8, ls="--")
                if q == "b" and "truth" in res and res["truth"]["turn_on"][sensor]:
                    for j, v in enumerate(res["truth"]["turn_on"][sensor]):
                        ax.axhline(v, color=COLORS[j], lw=0.8, ls=":")
            ax.axhline(0, color=GRAY, lw=0.8)
            ax.set_xlabel("die temperature (°C)")
            ax.set_ylabel(ylab)
            extra = " (dotted: this power-on's turn-on offset)" if c == 1 and q == "b" else ""
            _t(ax, f"{sensor} {lab.split(' (')[0]}, {name}{' · band = spec ±' + str(L) if c == 1 else ''}{extra}")
            _leg(ax, loc="best")
            style(ax, minor=False)
    fig.suptitle(f"{res['meta']['scenario']}: check run at new temperatures, compensated with {res['coef'].get('source_run', '')} (simulated data)",
                 x=0.01, ha="left", fontsize=12, color=TXT)
    return fig


def soak_fig(res):
    s, T = res["soak"], res["temps"]
    fig, axs = plt.subplots(4, 1, figsize=(17, 15), constrained_layout=True, sharex=True)
    th = s["t"] / 3600
    for r, sensor in enumerate(("gyro", "accel")):
        un = UN[sensor][0]
        ax = axs[2 * r]
        for j in range(3):
            ax.plot(th, s[f"{sensor}_raw"][:, j], ".", color=COLORS[j], ms=1.5, label=f"{sensor} {AX[j]}")
        ax2 = ax.twinx()
        ax2.plot(T["t_h"], np.asarray(T[sensor])[:, 0], color=GRAY, lw=1)
        ax2.set_ylabel("die temperature (°C)", color=TXT2)
        ax2.spines["top"].set_visible(False)
        ax.set_ylabel(f"output − ideal ({un})")
        _t(ax, f"{sensor}, uncompensated, parked Z up through every ramp and soak (gray: die temperature)")
        _leg(ax, loc="upper left", markerscale=6)
        style(ax, minor=False)
        ax = axs[2 * r + 1]
        for j in range(3):
            ax.plot(th, s[f"{sensor}_comp_norate"][:, j], ".", color=COLORS[j], ms=1.2, alpha=0.25)
            ax.plot(th, s[f"{sensor}_comp"][:, j], ".", color=COLORS[j], ms=1.5, label=f"{sensor} {AX[j]}")
        ax.plot([], [], ".", color=GRAY, alpha=0.4, label="faint: without the dT/dt term")
        ax.axhline(0, color=GRAY, lw=0.8)
        ax.set_ylabel(f"compensated − ideal ({un})")
        _t(ax, f"{sensor}, compensated (bias(T), K(T) and dT/dt). Remaining: turn-on offset, hysteresis, noise")
        _leg(ax, loc="upper left", markerscale=6)
        style(ax, minor=False)
    axs[-1].set_xlabel("hours")
    fig.suptitle(f"{res['meta']['scenario']}: continuous residual during the check run (simulated data)", x=0.01, ha="left", fontsize=12, color=TXT)
    return fig


def checks_fig(res):
    C = res["checks"]
    fig, ax = plt.subplots(figsize=(14, 0.34 * len(C) + 0.8))
    ax.axis("off")
    col = {"PASS": PASS_C, "WARN": WARN_C, "FAIL": "#d03b3b"}
    for k, c in enumerate(C):
        y = 1 - (k + 0.5) / len(C)
        ax.text(0.0, y, c["status"], color=col[c["status"]], fontsize=9, fontweight="bold", va="center", transform=ax.transAxes)
        ax.text(0.06, y, c["check"], fontsize=9, va="center", transform=ax.transAxes, color=TXT)
        ax.text(0.42, y, c["detail"], fontsize=9, va="center", transform=ax.transAxes, color=TXT2)
    fig.suptitle(f"{res['meta']['scenario']}: checks", x=0.01, ha="left", fontsize=12, color=TXT)
    return fig


def render(res, mode, out_dir):
    figs = ([("thermal_cal_overview", overview_fig), ("thermal_cal_gyro", lambda r: sensor_fig(r, "gyro")),
             ("thermal_cal_accel", lambda r: sensor_fig(r, "accel"))] if mode == "cal"
            else [("thermal_check", check_fig), ("thermal_check_soak", soak_fig)]) + [(f"thermal_{mode}_checks", checks_fig)]
    for name, fn in figs:
        fig = fn(res)
        fig.savefig(f"{out_dir}/{name}.png", dpi=110)
        plt.close(fig)
        print(f"  wrote {out_dir}/{name}.png")
