"""Regenerate the MEMS gyro primer figures:  python docs/figures/make_figures.py"""
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

OUT = Path(__file__).parent
C_IA, C_DA, C_OA = "#257de0", "#f47230", "#00b894"   # validated categorical slots 1-3
TXT, TXT2, CHIP, EDGE = "#191919", "#666666", "#e9e9e9", "#9a9a9a"


C30, S30 = np.cos(np.radians(30)), np.sin(np.radians(30))


def P(x, y, z):
    """Isometric projection of a 3-D point onto the page."""
    return np.array([(x - y) * C30, (x + y) * S30 + z])


def chip(ax):
    corners = [P(-1, -1, 0), P(1, -1, 0), P(1, 1, 0), P(-1, 1, 0)]
    ax.add_patch(plt.Polygon(corners, closed=True, fc=CHIP, ec=EDGE, lw=1, zorder=1))
    mass = [P(-.35, -.35, 0), P(.35, -.35, 0), P(.35, .35, 0), P(-.35, .35, 0)]
    ax.add_patch(plt.Polygon(mass, closed=True, fc="#d2d2d2", ec=EDGE, lw=0.8, zorder=2))
    ax.text(*P(-0.35, 0.35, 0) + [0, 0.05], "proof mass", color=TXT2, fontsize=8, ha="center", zorder=3)
    ax.text(*P(1, -1, 0) + [0.05, -0.12], "chip plane", color=TXT2, fontsize=8, zorder=3)


def arrow(ax, v, color, label, both=False, lab_off=(0, 0), ha="center"):
    v = np.array(v, float)
    tip, tail = P(*v), (P(*(-v)) if both else P(0, 0, 0))
    ax.annotate("", xy=tip, xytext=tail, zorder=5,
                arrowprops=dict(arrowstyle="<|-|>" if both else "-|>", color=color, lw=2.4, mutation_scale=14,
                                shrinkA=0, shrinkB=0))
    ax.text(*(tip + np.array(lab_off)), label, color=TXT, fontsize=9.5, ha=ha, va="center", zorder=6)


def rate_circle(ax, axis, color, at, r=0.25):
    axis = np.array(axis, float)
    a = np.eye(3)[np.argmin(np.abs(axis))]
    u = np.cross(axis, a); u /= np.linalg.norm(u)
    w = np.cross(axis, u)
    th = np.linspace(0.3, 2 * np.pi - 0.3, 80)
    pts3 = at * axis[:, None] + r * (np.outer(u, np.cos(th)) + np.outer(w, np.sin(th)))
    pts = np.array([P(*p) for p in pts3.T])
    ax.plot(pts[:, 0], pts[:, 1], color=color, lw=1.6, zorder=5)
    ax.annotate("", xy=pts[-1], xytext=pts[-6], zorder=5,
                arrowprops=dict(arrowstyle="-|>", color=color, lw=1.6, mutation_scale=12))


def setup(ax, title):
    ax.set_xlim(-1.9, 2.3); ax.set_ylim(-1.35, 1.75)
    ax.set_aspect("equal"); ax.axis("off")
    ax.set_title(title, loc="left", fontsize=11, color=TXT)


fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(12, 5.4), constrained_layout=True)
chip(ax1)
arrow(ax1, (0, 0.95, 0), C_DA, "DA: drive", both=True, lab_off=(-0.05, 0.13))
arrow(ax1, (0, 0, 1.0), C_OA, "OA: Coriolis / sense\nmotion (out of plane)", both=True, lab_off=(0.0, 0.25))
arrow(ax1, (1.45, 0, 0), C_IA, "IA: input\n(rotation Ω)", lab_off=(0.38, 0.0))
rate_circle(ax1, (1, 0, 0), C_IA, at=1.2)
setup(ax1, "IPG: input axis in the chip plane\n(drive in-plane, Coriolis motion out of plane)")

chip(ax2)
arrow(ax2, (0.95, 0, 0), C_DA, "DA: drive", both=True, lab_off=(0.32, 0.0))
arrow(ax2, (0, 0.95, 0), C_OA, "OA: Coriolis /\nsense motion", both=True, lab_off=(-0.1, 0.22))
arrow(ax2, (0, 0, 1.35), C_IA, "IA: input (rotation Ω)", lab_off=(0, 0.13))
rate_circle(ax2, (0, 0, 1), C_IA, at=1.0)
setup(ax2, "OPG: input axis normal to the chip\n(drive and Coriolis motion both in-plane)")
fig.text(0.01, 0.015, "Each gyro's three axes are mutually orthogonal. The Coriolis force −2m Ω×v points along "
         "±(IA × DA), which is the OA.", color=TXT2, fontsize=9)
fig.savefig(OUT / "gyro_axes.png", dpi=150)

# --- sense-mode response: mode-split vs mode-matched
f_d = 20e3
f = np.linspace(19.2e3, 20.8e3, 4000)
fig, ax = plt.subplots(figsize=(10, 4.6), constrained_layout=True)
for f_s, Q, col, lab in ((20.2e3, 1e4, C_IA, "mode-split: f_s = f_d + 200 Hz"),
                         (20.0e3, 1e4, C_OA, "mode-matched: f_s = f_d")):
    ws, w = 2 * np.pi * f_s, 2 * np.pi * f
    H = 1 / np.sqrt((ws**2 - w**2) ** 2 + (w * ws / Q) ** 2)
    ax.semilogy(f / 1e3, H * ws**2, color=col, lw=2, label=lab)
ax.axvline(f_d / 1e3, color=TXT2, lw=1, ls="--")
ax.text(f_d / 1e3 - 0.02, 2e3, "drive frequency f_d\n(the Coriolis force is at f_d)", color=TXT2, fontsize=9, ha="right")
for gain, col in ((1e4, C_OA), (50, C_IA)):
    ax.plot([f_d / 1e3], [gain], "o", ms=8, color=col, mec="white", mew=2, zorder=5)
    ax.text(f_d / 1e3 + 0.02, gain, f"gain at f_d ≈ {gain:,.0f}", color=TXT, fontsize=9, va="center")
ax.set_xlabel("frequency (kHz)", color=TXT2)
ax.set_ylabel("sense displacement per unit force\n(normalised to static, k_s·|Y/F|)", color=TXT2)
ax.set_title("Sense-mode response, Q = 10 000: matching buys gain (×Q) but leaves only f/(2Q) ≈ 1 Hz of bandwidth",
             loc="left", fontsize=11, color=TXT)
for s in ("top", "right"):
    ax.spines[s].set_visible(False)
ax.grid(True, color="#e6e6e6", lw=0.6)
ax.tick_params(colors=TXT2)
ax.legend(frameon=False, labelcolor=TXT)
fig.savefig(OUT / "sense_response.png", dpi=150)
print("wrote", OUT / "gyro_axes.png", OUT / "sense_response.png")

# --- comb drive / comb sense schematic (top view)
STATOR, ROTOR, SP, SM = "#8c8c8c", "#cfe3f7", "#f9c9a8", "#bfe9dc"


def rect(ax, x, y, w, h, fc, ec="#555555"):
    ax.add_patch(plt.Rectangle((x, y), w, h, fc=fc, ec=ec, lw=0.8))


def dim(ax, x0, y0, x1, y1, label, off=(0, 0), ha="center"):
    ax.annotate("", xy=(x1, y1), xytext=(x0, y0), arrowprops=dict(arrowstyle="<|-|>", color=TXT, lw=1, mutation_scale=8))
    ax.text((x0 + x1) / 2 + off[0], (y0 + y1) / 2 + off[1], label, color=TXT, fontsize=9, ha=ha, va="center")


fig, (a1, a2) = plt.subplots(1, 2, figsize=(12, 5.6), constrained_layout=True)
# (a) area-varying comb drive
rect(a1, 0, -1, 1, 16, STATOR); a1.text(0.5, 15.6, "stator\n(anchored)", ha="center", fontsize=9, color=TXT)
rect(a1, 11, -1, 1, 16, ROTOR); a1.text(11.5, 15.6, "rotor\n(proof mass)", ha="center", fontsize=9, color=TXT)
for y in (0, 4, 8, 12):
    rect(a1, 1, y, 6.5, 1, STATOR)
for y in (2, 6, 10):
    rect(a1, 4, y, 7, 1, ROTOR)
dim(a1, 8.3, 1.0, 8.3, 2.0, "g", off=(0.5, 0))
for xv in (4, 7.5):
    a1.plot([xv, xv], [-0.2, -1.6], color=TXT2, lw=0.8, ls=":")
dim(a1, 4, -1.3, 7.5, -1.3, "overlap L₀", off=(0, -0.7))
a1.annotate("", xy=(14.6, 7), xytext=(12.6, 7), arrowprops=dict(arrowstyle="<|-|>", color=C_DA, lw=2.4, mutation_scale=14))
a1.text(12.6, 8.2, "drive motion x\n(along fingers)", color=TXT, fontsize=9, ha="left", va="bottom")
a1.text(-0.5, -3.4, "Area-varying: x changes the overlap, so C ∝ (L₀ + x) is linear and the force is constant.\n"
        "Thickness h runs into the page. Used for the DRIVE in both IPG and OPG.", fontsize=9, color=TXT2, va="top")
a1.set_title("(a) Comb drive (area-varying, longitudinal)", loc="left", fontsize=11, color=TXT)
a1.set_xlim(-1, 17.5); a1.set_ylim(-7, 20); a1.set_aspect("equal"); a1.axis("off")

# (b) gap-varying differential sense comb
rect(a2, 11, -1, 1, 19, ROTOR); a2.text(11.5, 18.5, "rotor\n(sense frame)", ha="center", fontsize=9, color=TXT)
for k, y0 in enumerate((0, 6, 12)):
    rect(a2, 1, y0, 7.5, 0.9, SM)            # S- below
    rect(a2, 3, y0 + 1.9, 8, 0.9, ROTOR)      # rotor finger
    rect(a2, 1, y0 + 3.8, 7.5, 0.9, SP)       # S+ above
    rect(a2, 0, y0, 1, 0.9, SM); rect(a2, 0, y0 + 3.8, 1, 0.9, SP)
dim(a2, 9.3, 12.9, 9.3, 13.9, "g", off=(0.5, 0))
dim(a2, 9.3, 14.8, 9.3, 15.8, "g", off=(0.5, 0))
a2.annotate("", xy=(13.6, 10.0), xytext=(13.6, 6.0), arrowprops=dict(arrowstyle="<|-|>", color=C_OA, lw=2.4, mutation_scale=14))
a2.text(14.0, 8.0, "sense\nmotion y\n(across\nfingers)", color=TXT, fontsize=9, va="center")
a2.text(-0.5, -3.4, "Gap-varying: y closes the gap to S+ and opens it to S−, so\n"
        "ΔC = C₊ − C₋ ≈ 2NεhL·y/g². S+ and S− fingers are anchored separately and wired\n"
        "to two electrodes. Used for the OPG's in-plane SENSE.", fontsize=9, color=TXT2, va="top")
a2.set_title("(b) Differential sense comb (gap-varying, transverse)", loc="left", fontsize=11, color=TXT)
a2.set_xlim(-1, 17); a2.set_ylim(-7, 20); a2.set_aspect("equal"); a2.axis("off")
handles = [plt.Rectangle((0, 0), 1, 1, fc=c, ec="#555555") for c in (STATOR, ROTOR, SP, SM)]
fig.legend(handles, ["fixed stator", "moving rotor", "stator S+", "stator S−"], loc="lower center", ncol=4,
           frameon=False, fontsize=9, labelcolor=TXT)
fig.savefig(OUT / "combs.png", dpi=150)
print("wrote", OUT / "combs.png")


# ================================================================ random vibration guide figures
import sys
sys.path.insert(0, str(OUT.parents[1]))
from imusim.vibe import profile_grms, profile_psd, sdof_transmissibility  # noqa: E402
from scipy.signal import butter, sosfreqz  # noqa: E402

GRID = "#e6e6e6"


def vstyle(ax):
    ax.grid(True, which="major", color=GRID, lw=0.8)
    ax.grid(True, which="minor", color=GRID, lw=0.4, alpha=0.6)
    for s_ in ("top", "right"):
        ax.spines[s_].set_visible(False)
    ax.tick_params(colors=TXT2, labelsize=9)


# ---- profiles
NAVMAT = [(20, 0.01), (80, 0.04), (350, 0.04), (2000, 0.007)]
GEVS_Q = [(20, 0.026), (50, 0.16), (800, 0.16), (2000, 0.026)]
GEVS_A = [(f, p / 2) for f, p in GEVS_Q]
fig, ax = plt.subplots(figsize=(8.5, 4.6), constrained_layout=True)
f = np.logspace(np.log10(20), np.log10(1999.99), 600)
for bp, c, lab in ((GEVS_Q, C_DA, "GEVS component qualification"), (GEVS_A, C_DA, "GEVS acceptance (qual − 3 dB)"),
                   (NAVMAT, C_IA, "NAVMAT P-9492 screening")):
    ax.loglog(f, profile_psd(bp, f), color=c, lw=2 if "acc" not in lab else 1.2, ls="-" if "acc" not in lab else "--",
              label=f"{lab}: {profile_grms(bp):.2f} grms")
    if "acc" not in lab:
        ax.plot(*np.array(bp).T, "o", color=c, ms=5)
ax.annotate("+3 dB/oct", (34, 0.0105), color=C_IA, fontsize=9, rotation=17)
ax.annotate("−3 dB/oct", (560, 0.017), color=C_IA, fontsize=9, rotation=-17)
ax.annotate("+6 dB/oct", (26, 0.07), color=C_DA, fontsize=9, rotation=36)
ax.annotate("−6 dB/oct", (1050, 0.09), color=C_DA, fontsize=9, rotation=-36)
ax.set_xlim(15, 2500)
ax.set_ylim(3e-3, 0.4)
ax.set_xlabel("frequency (Hz)", color=TXT2)
ax.set_ylabel("acceleration PSD (g²/Hz)", color=TXT2)
ax.set_title("Random vibration profiles: straight lines on log-log axes between breakpoints", loc="left", fontsize=10.5, color=TXT)
ax.legend(fontsize=8.5, frameon=False, loc="lower center")
vstyle(ax)
fig.savefig(OUT / "vibe_profiles.png", dpi=150)
plt.close(fig)

# ---- SDOF base-excitation transmissibility
fig, ax = plt.subplots(figsize=(8.5, 4.4), constrained_layout=True)
r = np.logspace(-1.3, 1, 800)
for Q, c in ((2, C_OA), (10, C_IA), (30, C_DA)):
    ax.loglog(r, np.abs(sdof_transmissibility(r, 1.0, Q)), color=c, lw=1.8, label=f"Q = {Q}  (ζ = {1 / (2 * Q):.3f}), peak √(1+Q²) = {np.sqrt(1 + Q ** 2):.1f}")
ax.axvline(np.sqrt(2), color=TXT2, lw=0.8, ls=":")
ax.text(np.sqrt(2) * 1.05, 0.12, "f = √2·fn: isolation starts", fontsize=8.5, color=TXT2)
ax.axhline(1, color=TXT2, lw=0.8)
ax.set_xlabel("frequency / natural frequency  (f / fn)", color=TXT2)
ax.set_ylabel("|T| = response / base (g/g)", color=TXT2)
ax.set_title("Fixture (SDOF) transmissibility: what the IMU sees vs what the table does", loc="left", fontsize=10.5, color=TXT)
ax.legend(fontsize=8.5, frameon=False, loc="lower left")
vstyle(ax)
fig.savefig(OUT / "sdof_transmissibility.png", dpi=150)
plt.close(fig)

# ---- aliasing through a weak anti-alias filter
fs_i, fs_o = 8000, 1000
sos = butter(4, 300, fs=fs_i, output="sos")
fa = np.linspace(1, 2500, 4000)
_, h = sosfreqz(sos, worN=2 * np.pi * fa / fs_i)
P_in = profile_psd(NAVMAT, fa)
fig, ax = plt.subplots(figsize=(8.5, 4.4), constrained_layout=True)
ax.semilogy(fa, P_in, color=C_DA, lw=1.4, label="input at the IMU (NAVMAT)")
ax.semilogy(fa, P_in * np.abs(h) ** 2, color=C_IA, lw=1.8, label="after the 300 Hz 4th-order output filter")
ax.fill_between(fa, 1e-12, P_in * np.abs(h) ** 2, where=fa > fs_o / 2, color=C_IA, alpha=0.15, lw=0,
                label="energy above Nyquist: folds back into 0–500 Hz")
for k in (1, 2):
    ax.axvline(k * fs_o, color=TXT2, lw=0.8, ls=":")
ax.axvline(fs_o / 2, color=TXT, lw=1)
ax.text(fs_o / 2 + 15, 3e-1, "Nyquist 500 Hz", fontsize=8.5, color=TXT)
ax.text(fs_o + 15, 3e-1, "1 kHz: aliases to DC", fontsize=8.5, color=TXT2)
ax.set_xlim(0, 2500)
ax.set_ylim(1e-9, 1)
ax.set_xlabel("frequency (Hz)", color=TXT2)
ax.set_ylabel("PSD (g²/Hz)", color=TXT2)
ax.set_title("Why the output filter matters under vibration: 1 kHz output, 300 Hz 4th-order filter", loc="left", fontsize=10.5, color=TXT)
ax.legend(fontsize=8.5, frameon=False, loc="lower left")
vstyle(ax)
fig.savefig(OUT / "vibe_aliasing.png", dpi=150)
plt.close(fig)


# ---------------------------------------------------------------- thermal: profile, lag, hysteresis
import json  # noqa: E402
from imusim.thermal_test import backlash, build_schedule, thermal_history  # noqa: E402

ROOT = OUT.parents[1]

SCN_T = json.loads((ROOT / "scenarios" / "thermal_steps.json").read_text())
knots, segs, plateaus, T_end = build_schedule(SCN_T, "cal")
th = thermal_history(SCN_T, knots, T_end)
fig, axs = plt.subplots(1, 2, figsize=(13, 4.4), constrained_layout=True, gridspec_kw={"width_ratios": [1.6, 1]})
ax = axs[0]
hrs = th["t"] / 3600
ax.plot(hrs, th["setpoint"], color=TXT2, lw=1, ls="--", label="chamber setpoint")
ax.plot(hrs, th["air"], color=C_DA, lw=1.2, label="chamber air")
ax.plot(hrs, th["gyro"][:, 0], color=C_IA, lw=1.6, label="gyro X die (self-heating + lag)")
for p in plateaus:
    ax.axvspan(p["t_meas0_s"] / 3600, p["t_meas1_s"] / 3600, color="#2ca02c", alpha=0.15, lw=0)
ax.set_xlabel("hours", color=TXT2)
ax.set_ylabel("°C", color=TXT2)
ax.set_title("Cal profile: 25 → −40 → +85 → 25 °C, same setpoints both ways, 17 plateaus (green: measure)", loc="left", fontsize=10.5, color=TXT)
ax.legend(fontsize=8.5, frameon=False, loc="upper left")
vstyle(ax)
ax = axs[1]
Tc = np.r_[np.linspace(25, -40, 400), np.linspace(-40, 85, 700), np.linspace(85, 25, 400)][:, None]
h = backlash(Tc, 6.0)[:, 0]
d = Tc[:, 0] - 25
base = 12.3 + 1.2 * d + 0.015 * d ** 2 - 2e-4 * d ** 3
ax.plot(Tc[:, 0], base + 0.5 * h * 4, color=C_IA, lw=1.6, label="output (hysteresis exaggerated ×4)")
ax.plot(Tc[:, 0], base, color=TXT2, lw=1, ls="--", label="bias(T) without hysteresis")
ax.annotate("cooling", (-10, base[np.argmin(np.abs(Tc[:400, 0] + 10))] - 14), fontsize=8.5, color=TXT2)
ax.annotate("heating", (5, base[400 + np.argmin(np.abs(Tc[400:1100, 0] - 5))] + 9), fontsize=8.5, color=TXT2)
ax.set_xlabel("die temperature (°C)", color=TXT2)
ax.set_ylabel("gyro bias (°/h)", color=TXT2)
ax.set_title("Thermal hysteresis: a play (backlash) loop", loc="left", fontsize=10.5, color=TXT)
ax.legend(fontsize=8.5, frameon=False, loc="upper left")
vstyle(ax)
fig.savefig(OUT / "thermal_profile.png", dpi=150)
plt.close(fig)

# ---------------------------------------------------------------- thermal ramp vs step profile
knr, segr, legs, Tr_end = build_schedule(SCN_T, "ramp")
thr = thermal_history(SCN_T, knr, Tr_end)
fig, axs = plt.subplots(1, 2, figsize=(13, 4.4), constrained_layout=True, gridspec_kw={"width_ratios": [1.6, 1]})
ax = axs[0]
ax.plot(hrs, th["gyro"][:, 0], color=TXT2, lw=1.2, label=f"step cal: gyro X die, {T_end / 3600:.1f} h")
ax.plot(thr["t"] / 3600, thr["setpoint"], color=TXT2, lw=1, ls="--", label="ramp: chamber setpoint")
ax.plot(thr["t"] / 3600, thr["gyro"][:, 0], color=C_IA, lw=1.8, label=f"ramp: gyro X die, {Tr_end / 3600:.1f} h")
ax.set_xlabel("hours", color=TXT2)
ax.set_ylabel("°C", color=TXT2)
ax.set_title("Same range, a quarter of the time: static ramp (1 °C/min, 1 h dwells) vs the step cal", loc="left", fontsize=10.5, color=TXT)
ax.legend(fontsize=8.5, frameon=False, loc="lower right")
vstyle(ax)
ax = axs[1]
rate = thr["gyro_rate"][:, 0]
ax.plot(thr["gyro"][:, 0], rate, color=C_IA, lw=1.4)
for t_, lab in ((1.0, "cooling ramp"), (3.4, "heating ramp"), (1.8, "−40 °C dwell"), (4.9, "+85 °C dwell")):
    i = int(t_ * 3600 * 10)
    ax.annotate(lab, (thr["gyro"][i, 0], rate[i]), xytext=(6, 6 if rate[i] >= 0 else -12), textcoords="offset points", fontsize=8.5, color=TXT2)
ax.axhline(0, color=TXT2, lw=0.8)
ax.set_xlabel("gyro X die temperature (°C)", color=TXT2)
ax.set_ylabel("die dT/dt (°C/min)", color=TXT2)
ax.set_title("What the ramp excites: dT/dt by temperature", loc="left", fontsize=10.5, color=TXT)
vstyle(ax)
fig.savefig(OUT / "thermal_ramp_profile.png", dpi=150)
plt.close(fig)
