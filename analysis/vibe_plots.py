"""PNG report for the random-vibration test (one column per shaker axis run).

vibe_input.png          control PSD vs profile and tolerance, grms vs time, amplitude PDF, fixture transmissibility
vibe_response.png       IMU accel PSD and gyro ASD (quiet vs full level), accel FRF magnitude/phase/coherence
vibe_rectification.png  mean shift vs input g^2 (accel VRE, gyro g^2 sensitivity) and pre/post bias shift
"""
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import matplotlib.ticker
import numpy as np

from analysis.common import AX, COLORS, GRAY, PASS_C, TXT, TXT2, WARN_C, style

DRIVE_C, MON_C = COLORS[0], COLORS[1]


def _title(ax, s):
    ax.set_title(s, loc="left", fontsize=10, color=TXT)


def _legend(ax, **kw):
    ax.legend(fontsize=7.5, frameon=False, **kw)


def input_fig(res):
    runs = res["runs"]
    fig, axs = plt.subplots(4, 3, figsize=(17, 15), constrained_layout=True)
    prof = res["meta"]["profile"]
    for c, (a, r) in enumerate(runs.items()):
        i, tl, pdf, tr = r["input"], r["timeline"], r["pdf"], r["transmissibility"]
        # control PSD
        ax = axs[0, c]
        ax.fill_between(i["f"], i["tol_lo"], i["tol_hi"], color=GRAY, alpha=0.18, lw=0, label="tolerance (±3 dB < 500 Hz, ±6 dB above)")
        ref = np.where(np.asarray(i["ref"]) > 0, i["ref"], np.nan)
        ax.loglog(i["f"], ref, color=TXT, lw=1.2, ls="--", label=f"{prof['name']} reference ({i['grms_ref']:.2f} grms)")
        ax.loglog(i["f"], i["ctrl_psd"], color=DRIVE_C, lw=1.4, label=f"control, {a} ({i['grms_ctrl']:.2f} grms)")
        for k, cx in enumerate(i["cross_axes"]):
            ax.loglog(i["f"], i["cross_psd"][k], color=COLORS[AX.index(cx)], lw=0.8, alpha=0.7,
                      label=f"cross axis {cx} ({i['cross_pct'][k]:.0f} %)")
        ax.set_xlim(10, 3000)
        ax.set_ylim(1e-6, 0.3)
        ax.set_ylabel("PSD (g²/Hz)")
        ax.set_xlabel("frequency (Hz)")
        _title(ax, f"Run {a}: control PSD at full level  ·  {i['pct_lines_in_tol']:.0f} % of lines in tolerance, "
                   f"{i['dof']} DOF")
        _legend(ax, loc="lower center")
        style(ax)
        # grms timeline
        ax = axs[1, c]
        t = np.asarray(tl["t"])
        for s in r["schedule"]:
            if s["level_db"] is not None:
                ax.axvspan(s["t0_s"], s["t1_s"], color=GRAY, alpha=0.08 if s["level_db"] else 0.18, lw=0)
                ax.text((s["t0_s"] + s["t1_s"]) / 2, 0.97, s["label"].replace("full level", "0 dB").replace(" dB", ""), transform=ax.get_xaxis_transform(),
                        ha="center", va="top", fontsize=7, color=TXT2)
        ax.plot(t, tl["ctrl"], color=DRIVE_C, lw=1.2, label="control (table)")
        ax.plot(t, tl["mon"], color=MON_C, lw=1.0, label="monitor (at IMU)")
        ax.plot(t, tl["cross"], color=GRAY, lw=0.9, label="cross axes (rss)")
        ax.set_xlabel("time (s)")
        ax.set_ylabel("grms, 1 s windows (g)")
        ax.set_ylim(0, max(np.max(tl["mon"]), np.max(tl["ctrl"])) * 1.18)
        _title(ax, f"Run {a}: level schedule, grms vs time")
        _legend(ax, loc="center left")
        style(ax, minor=False)
        # PDF
        ax = axs[2, c]
        x = np.asarray(pdf["x"])
        ax.semilogy(x, pdf["gauss"], color=TXT, lw=1.1, ls="--", label="Gaussian")
        m = np.asarray(pdf["measured"], float)
        ax.semilogy(x[m > 0], m[m > 0], color=DRIVE_C, lw=0, marker="o", ms=3, label="control, measured")
        ax.axvline(3, color=GRAY, lw=0.8, ls=":")
        ax.axvline(-3, color=GRAY, lw=0.8, ls=":")
        ax.set_xlim(-6.2, 6.2)
        ax.set_ylim(1e-8, 1)
        ax.set_xlabel("instantaneous acceleration / σ")
        ax.set_ylabel("probability density")
        _title(ax, f"Run {a}: amplitude PDF  ·  kurtosis {pdf['kurtosis']:.2f}, skew {pdf['skewness']:+.3f}, "
                   f"crest {pdf['crest_factor']:.1f}")
        _legend(ax, loc="upper right")
        style(ax, minor=False)
        # transmissibility
        ax = axs[3, c]
        ok = np.asarray(tr["coh"]) > 0.5                          # no drive above 2 kHz: H1 is meaningless there
        ax.loglog(np.asarray(tr["f"])[ok], np.asarray(tr["mag"])[ok], color=MON_C, lw=1.4, label="|H1| monitor / control")
        ax.loglog(tr["f"], tr["fit"], color=TXT, lw=1.0, ls="--",
                  label=f"SDOF fit: fn {tr['fn_fit']:.0f} Hz, Q {tr['Q_fit']:.1f}")
        if "truth" in r:
            ax.axvline(r["truth"]["fixture_fn_hz"], color=GRAY, lw=0.8, ls=":")
        ax.set_xlim(10, 3000)
        ax.set_ylim(0.5, 20)
        ax.set_xlabel("frequency (Hz)")
        ax.set_ylabel("transmissibility (g/g)")
        ax2 = ax.twinx()
        ax2.semilogx(tr["f"], tr["coh"], color=GRAY, lw=0.8)
        ax2.set_ylim(0, 1.05)
        ax2.set_ylabel("coherence", color=TXT2)
        ax2.spines["top"].set_visible(False)
        _title(ax, f"Run {a}: fixture transmissibility  ·  monitor {tr['grms_mon']:.2f} grms "
                   f"({tr['amplification_pct']:+.0f} % vs control)")
        _legend(ax, loc="upper left")
        style(ax)
    fig.suptitle(f"{res['meta']['scenario']}: input verification ({prof['name']}, {prof['grms']:.2f} grms, "
                 f"{res['meta']['runs_order'] if 'runs_order' in res['meta'] else 'X, Y, Z'} runs; simulated data)",
                 x=0.01, ha="left", fontsize=12, color=TXT)
    return fig


def response_fig(res):
    runs = res["runs"]
    fig, axs = plt.subplots(4, 3, figsize=(17, 15), constrained_layout=True)
    for c, (a, r) in enumerate(runs.items()):
        rp, fr = r["response"], r["frf_accel"]
        j = AX.index(a)
        f = np.asarray(rp["f"])
        # accel PSD
        ax = axs[0, c]
        ax.loglog(rp["f_mon"], rp["mon_psd"], color=MON_C, lw=1.0, alpha=0.8, label=f"monitor {a} (input at IMU)")
        for k in range(3):
            ax.loglog(f, rp["accel_vibe"][k], color=COLORS[k], lw=1.3 if k == j else 0.8,
                      label=f"IMU accel {AX[k]}, full level")
        ax.loglog(f, rp["accel_quiet"][j], color=TXT, lw=0.8, ls="--", label=f"IMU accel {a}, quiet")
        ax.axvline(rp["nyquist_hz"], color=GRAY, lw=1, ls=":")
        ax.text(rp["nyquist_hz"] * 1.05, 0.02, "IMU Nyquist", fontsize=7, color=TXT2, rotation=90, va="top",
                transform=ax.get_xaxis_transform())
        ax.set_xlim(1, 3000)
        ax.set_ylim(1e-12, 1)
        ax.set_xlabel("frequency (Hz)")
        ax.set_ylabel("PSD (g²/Hz)")
        _title(ax, f"Run {a}: accel PSD, input vs IMU (floor < 20 Hz = aliasing)")
        _legend(ax, loc="lower left")
        style(ax)
        # gyro ASD
        ax = axs[1, c]
        for k in range(3):
            ax.loglog(f, rp["gyro_vibe"][k], color=COLORS[k], lw=1.2, label=f"gyro {AX[k]}, full level")
            ax.loglog(f, rp["gyro_quiet"][k], color=COLORS[k], lw=0.8, ls="--", alpha=0.8)
        ax.plot([], [], color=TXT, ls="--", lw=0.8, label="quiet (dashed)")
        ax.set_xlim(1, 500)
        ax.set_xlabel("frequency (Hz)")
        ax.set_ylabel("ASD (°/h/√Hz)")
        ax.yaxis.set_minor_formatter(matplotlib.ticker.NullFormatter())
        ax.yaxis.set_major_formatter(matplotlib.ticker.FormatStrFormatter("%g"))
        ax.yaxis.set_major_locator(matplotlib.ticker.LogLocator(subs=(1, 2, 5)))
        g1 = r["gsens"]["g1_dph_per_g"]
        _title(ax, f"Run {a}: gyro ASD  ·  |G1| from FRF: " + ", ".join(f"{AX[k]} {g1[k]:.1f}" for k in range(3)) + " °/h/g")
        _legend(ax, loc="upper left")
        style(ax)
        # FRF magnitude + coherence
        ax = axs[2, c]
        okf = np.asarray(fr["coh"]) > 0.5                         # below 20 Hz there is no drive: mask
        ax.semilogx(np.asarray(fr["f"])[okf], np.asarray(fr["mag_db"])[okf], color=COLORS[j], lw=1.3, label=f"|H1| IMU accel {a} / monitor {a}")
        ax.axhline(-3, color=GRAY, lw=0.8, ls=":")
        ax.set_xlim(5, 500)
        ax.set_ylim(-40, 5)
        ax.set_xlabel("frequency (Hz)")
        ax.set_ylabel("magnitude (dB)")
        ax2 = ax.twinx()
        ax2.semilogx(fr["f"], fr["coh"], color=GRAY, lw=0.8, label="coherence")
        ax2.set_ylim(0, 1.05)
        ax2.set_ylabel("coherence", color=TXT2)
        ax2.spines["top"].set_visible(False)
        _title(ax, f"Run {a}: IMU accelerometer frequency response (output filter)")
        _legend(ax, loc="lower left")
        style(ax)
        # FRF phase
        ax = axs[3, c]
        ax.semilogx(np.asarray(fr["f"])[okf], np.asarray(fr["phase_deg"])[okf], color=COLORS[j], lw=1.3, label="measured phase")
        ff = np.asarray(fr["f"])
        ax.semilogx(ff, -360 * ff * fr["delay_ms"] * 1e-3, color=TXT, lw=0.9, ls="--",
                    label=f"pure delay {fr['delay_ms']:.2f} ms" + (f" (truth {r['truth']['accel_delay_ms']:.2f})" if "truth" in r else ""))
        ax.set_xlim(5, 500)
        ax.set_xlabel("frequency (Hz)")
        ax.set_ylabel("phase (deg)")
        _title(ax, f"Run {a}: phase and group delay (fit 40 to 160 Hz)")
        _legend(ax, loc="lower left")
        style(ax)
    fig.suptitle(f"{res['meta']['scenario']}: IMU response to random vibration (simulated data)",
                 x=0.01, ha="left", fontsize=12, color=TXT)
    return fig


def rectification_fig(res):
    runs = res["runs"]
    lim = res["meta"]["spec_limits"]
    fig, axs = plt.subplots(3, 3, figsize=(17, 12), constrained_layout=True)
    for c, (a, r) in enumerate(runs.items()):
        rc = r["rectification"]
        x = np.asarray(rc["g2"])
        xs = np.linspace(0, x.max() * 1.08, 20)
        tr = r.get("truth")
        for row, (key, sl, unit, name) in enumerate([("d_accel_ug", "accel_vre_ug_per_g2", "µg", "accelerometer"),
                                                      ("d_gyro_dph", "gyro_g2_dph_per_g2", "°/h", "gyro")]):
            ax = axs[row, c]
            y = np.asarray(rc[key])
            for k in range(3):
                s = rc[sl][k]
                ax.plot(x, y[:, k], color=COLORS[k], marker="o", ms=5, lw=0, label=f"{name} {AX[k]}: {s:.2f} {unit}/g²"
                        + (f" (truth {tr[sl][k] if row else (tr[sl] if k == AX.index(a) else 0):g})" if tr else ""))
                ax.plot(xs, s * xs, color=COLORS[k], lw=1)
            ax.axhline(0, color=GRAY, lw=0.8)
            ax.set_xlabel(f"input g² at the IMU (monitor {a} variance)")
            ax.set_ylabel(f"mean shift vs quiet ({unit})")
            _title(ax, f"Run {a}: {name} rectification, slope through origin = "
                       + ("VRE" if row == 0 else "g² sensitivity"))
            _legend(ax, loc="upper left")
            style(ax, minor=False)
        # pre/post shift bars
        ax = axs[2, c]
        sh = r["shift"]
        xa = np.arange(3)
        sa = np.asarray(sh["accel_ug"]) / lim["accel_shift_ug"] * 100
        sg = np.asarray(sh["gyro_dph"]) / lim["gyro_shift_deg_per_hr"] * 100
        ax.bar(xa - 0.2, sa, 0.38, color=[COLORS[k] for k in range(3)], label="accel")
        ax.bar(xa + 0.2, sg, 0.38, color=[COLORS[k] for k in range(3)], alpha=0.45, hatch="//", label="gyro")
        for k in range(3):
            ax.text(k - 0.2, sa[k], f"{sh['accel_ug'][k]:+.0f} µg", ha="center", va="bottom" if sa[k] >= 0 else "top", fontsize=7.5)
            ax.text(k + 0.2, sg[k], f"{sh['gyro_dph'][k]:+.1f} °/h", ha="center", va="bottom" if sg[k] >= 0 else "top", fontsize=7.5)
        fl = sh.get("floor_1sigma")
        if fl:                                                   # ±3σ shift that noise alone produces
            ea = 3 * np.asarray(fl["accel_ug"]) / lim["accel_shift_ug"] * 100
            eg = 3 * np.asarray(fl["gyro_dph"]) / lim["gyro_shift_deg_per_hr"] * 100
            for k in range(3):
                ax.add_patch(plt.Rectangle((k - 0.39, -ea[k]), 0.38, 2 * ea[k], fc=GRAY, alpha=0.15, lw=0, zorder=0))
                ax.add_patch(plt.Rectangle((k + 0.01, -eg[k]), 0.38, 2 * eg[k], fc=GRAY, alpha=0.15, lw=0, zorder=0))
        for v in (100, -100):
            ax.axhline(v, color=WARN_C, lw=1, ls="--")
        ax.axhline(0, color=GRAY, lw=0.8)
        ax.set_xticks(xa, [f"axis {k}" for k in AX])
        ax.set_ylim(-200, 200)
        ax.set_ylabel(f"% of limit (±{lim['accel_shift_ug']} µg, ±{lim['gyro_shift_deg_per_hr']} °/h)")
        _title(ax, f"Run {a}: post − pre shift, solid accel / hatched gyro (gray: ±3σ noise floor)")
        style(ax, minor=False)
    fig.suptitle(f"{res['meta']['scenario']}: vibration rectification and bias shift (simulated data)",
                 x=0.01, ha="left", fontsize=12, color=TXT)
    return fig


def checks_fig(res):
    C = res["checks"]
    fig, ax = plt.subplots(figsize=(13, 0.32 * len(C) + 0.8))
    ax.axis("off")
    col = {"PASS": PASS_C, "WARN": WARN_C, "FAIL": "#d03b3b"}
    for k, c in enumerate(C):
        y = 1 - (k + 0.5) / len(C)
        ax.text(0.0, y, c["status"], color=col[c["status"]], fontsize=9, fontweight="bold", va="center", transform=ax.transAxes)
        ax.text(0.06, y, f"run {c['run']}", fontsize=9, va="center", transform=ax.transAxes, color=TXT2)
        ax.text(0.13, y, c["check"], fontsize=9, va="center", transform=ax.transAxes, color=TXT)
        ax.text(0.45, y, c["detail"], fontsize=9, va="center", transform=ax.transAxes, color=TXT2)
    fig.suptitle(f"{res['meta']['scenario']}: checks", x=0.01, ha="left", fontsize=12, color=TXT)
    return fig


def render(res, out_dir):
    for name, fn in [("vibe_input", input_fig), ("vibe_response", response_fig),
                     ("vibe_rectification", rectification_fig), ("vibe_checks", checks_fig)]:
        fig = fn(res)
        fig.savefig(f"{out_dir}/{name}.png", dpi=110)
        plt.close(fig)
        print(f"  wrote {out_dir}/{name}.png")
