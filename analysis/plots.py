"""Performance plots: raw rates with triangular moving average, PSD, Allan deviation."""
import matplotlib.pyplot as plt
import numpy as np

from analysis.allan import model_adev
from analysis.common import AX, COLORS, DPH, TXT, TXT2, UG, style
from analysis.filters import envelope, model_asd_one_sided, psd_logbinned, triangular_ma

UNITS = {"gyro": (1 / DPH, "deg/h"), "accel": (1e3 / 9.80665, "mg")}
NAMES = {"gyro": "Gyroscope", "accel": "Accelerometer"}


def raw_rates(ds, tma_s=60.0, zoom_at_s=3 * 3600, zoom_len_s=2.0, nbins=3000):
    """6 rows (gyro XYZ, accel XYZ) x 3 columns:
    full record (raw min-max envelope + TMA) | TMA only, zoomed | a few seconds of raw samples."""
    imu, fs = ds.imu, ds.fs
    n = len(imu)
    T = n / fs
    fig, axs = plt.subplots(6, 3, figsize=(16, 15), constrained_layout=True,
                            gridspec_kw={"width_ratios": [3.2, 3.2, 1.3]})
    tbin = (np.arange(nbins) + 0.5) * T / nbins / 3600
    z0 = int(min(zoom_at_s, T - zoom_len_s) * fs)
    zn = int(zoom_len_s * fs)
    stats = {}
    for r, (sensor, i) in enumerate([(s, i) for s in ("gyro", "accel") for i in range(3)]):
        scale, unit = UNITS[sensor]
        lab = ds.labels[sensor][i]
        x = np.asarray(imu[sensor][:, i], np.float64)
        y, off = triangular_ma(x, fs, tma_s)
        ty = (np.arange(len(y)) + off) / fs / 3600
        step = max(1, len(y) // 20000)
        lo, hi, _ = envelope(x, nbins)
        c = COLORS[i]
        sd = x.std()
        stats[f"{sensor}_{AX[i]}"] = {"raw_std": sd, "tma_std": float(y.std())}

        ax = axs[r, 0]
        ax.fill_between(tbin, lo * scale, hi * scale, color=c, alpha=0.25, lw=0, label="raw 1 kHz (min–max per bin)")
        ax.plot(ty[::step], y[::step] * scale, color=TXT, lw=1.2, label=f"{tma_s:g} s triangular MA")
        mu = x.mean()
        ax.set_ylim((mu - 6 * sd) * scale, (mu + 6 * sd) * scale)
        ax.set_ylabel(f"{sensor} {lab} ({unit})")
        ax.text(0.01, 0.04, f"raw σ = {sd * scale:.3g} {unit}", transform=ax.transAxes, fontsize=8.5, color=TXT2)

        ax = axs[r, 1]
        ax.plot(ty[::step], y[::step] * scale, color=c, lw=1.2)
        ax.text(0.01, 0.04, f"TMA σ = {y.std() * scale:.3g} {unit}", transform=ax.transAxes, fontsize=8.5, color=TXT2)

        ax = axs[r, 2]
        tz = (np.arange(zn) / fs)
        xz = x[z0:z0 + zn]
        ax.plot(tz, xz * scale, color=c, lw=0.5, alpha=0.8)
        k0 = z0 - off
        if 0 <= k0 and k0 + zn <= len(y):
            ax.plot(tz, y[k0:k0 + zn] * scale, color=TXT, lw=1.6)
        ax.set_ylim((mu - 6 * sd) * scale, (mu + 6 * sd) * scale)
        for a in axs[r]:
            style(a, minor=False)
    axs[0, 0].legend(frameon=False, fontsize=8, loc="upper right", labelcolor=TXT, ncol=2)
    axs[0, 0].set_title("Full record: raw output with triangular moving average", loc="left", fontsize=10.5, color=TXT)
    axs[0, 1].set_title(f"Triangular moving average only ({tma_s:g} s span), zoomed y-axis", loc="left",
                        fontsize=10.5, color=TXT)
    axs[0, 2].set_title(f"{zoom_len_s:g} s of raw samples at t = {z0 / fs / 3600:.1f} h", loc="left", fontsize=10.5, color=TXT)
    for a in axs[-1, :2]:
        a.set_xlabel("time since power-on (h)")
    axs[-1, 2].set_xlabel("seconds")
    fig.suptitle(f"{ds.meta['scenario']}: raw rates (Earth rate + gravity + bias + noise, not truth-subtracted). "
                 f"TMA = boxcar({tma_s / 2:g} s) applied twice (simulated data)", x=0.01, ha="left", fontsize=12, color=TXT)
    return fig, stats


def psd(ds):
    fig, axs = plt.subplots(1, 2, figsize=(13, 5.4), constrained_layout=True)
    res = None
    for ax, sensor in zip(axs, ("gyro", "accel")):
        scale, unit = (1 / DPH, "(deg/h)/√Hz") if sensor == "gyro" else (1 / 9.80665e-6, "µg/√Hz")
        for i in range(3):
            f, P, res = psd_logbinned(ds.imu[sensor][:, i], ds.fs)
            ax.loglog(f, np.sqrt(P) * scale, color=COLORS[i], lw=1.6, label=f"{ds.labels[sensor][i]} measured")
            k = ds.key_si(sensor, i)
            if k:
                ax.loglog(f, model_asd_one_sided(f, *k) * scale, color=COLORS[i], lw=1, ls="--", label=f"{ds.labels[sensor][i]} truth model")
        style(ax)
        ax.set_xlabel("frequency (Hz)")
        ax.set_ylabel(f"amplitude spectral density, one-sided ({unit})")
        ax.set_title(f"{NAMES[sensor]}: flat = white noise (√2·N), 1/√f = flicker, 1/f = random walk",
                     loc="left", fontsize=10.5, color=TXT)
        ax.legend(frameon=False, fontsize=8, labelcolor=TXT, ncol=2)
    fig.suptitle(f"{ds.meta['scenario']}: PSD (Welch, Hann, {1 / res:.0f} s segments, 50 % overlap; "
                 f"log-binned for display; resolution {res * 1e3:.2f} mHz) — look also for spectral lines (simulated data)",
                 x=0.01, ha="left", fontsize=11.5, color=TXT)
    return fig


def adev(ds, curves):
    fig, axs = plt.subplots(1, 2, figsize=(12, 5), constrained_layout=True)
    for ax, sensor, scale, unit in ((axs[0], "gyro", 1 / DPH, "deg/h"), (axs[1], "accel", 1 / UG, "µg")):
        for i, (tau, ad, fit) in enumerate(curves[sensor]):
            lab = ds.labels[sensor][i]
            ax.loglog(tau, ad * scale, color=COLORS[i], lw=2, label=f"{lab} measured")
            k = ds.key_si(sensor, i)
            if k:
                ax.loglog(tau, model_adev(tau, *k) * scale, color=COLORS[i], lw=1, ls="--", label=f"{lab} truth model")
        style(ax)
        ax.set_xlabel("averaging time τ (s)")
        ax.set_ylabel(f"Allan deviation ({unit})")
        ax.set_title(f"{NAMES[sensor]}: overlapping Allan deviation", loc="left", fontsize=11, color=TXT)
        ax.legend(frameon=False, fontsize=8, ncol=2, labelcolor=TXT)
    fig.suptitle(f"{ds.meta['scenario']}: {len(ds.imu) / ds.fs / 3600:.1f} h analysed, 1 kHz (simulated data)",
                 x=0.01, ha="left", fontsize=12, color=TXT)
    return fig
