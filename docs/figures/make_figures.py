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
