"""Random-vibration test simulation: shaker profile, control/monitor accelerometers and an IMU
with vibration-sensitive error terms, one run per shaker axis.

    python -m imusim.vibe scenarios/vibe_navmat.json -o data/vibe_navmat

Physical chain simulated at the shaker controller's 8 kHz rate:

  drive (Gaussian, shaped to the profile PSD) -> shaker table (control accel, + cross-axis motion)
  -> fixture (SDOF base-excitation transmissibility) -> IMU location (monitor accel)
  -> IMU sensing element: accel 2nd-order nonlinearity, gyro g / g^2 sensitivity, range clipping
  -> IMU digital low-pass (anti-alias) -> decimate to the 1 kHz output -> + stochastic noise.

Rectification happens in the sensing element, BEFORE the low-pass, so vibration far above the
output bandwidth still shifts the output mean. That is the central lesson of this test.
"""
import argparse
import json
import time
from pathlib import Path

import numpy as np
from scipy.signal import butter, fftconvolve, firwin2, sosfilt

from . import formats, frames
from .errors import TriadStochastic
from .generate import accel_params, gyro_params
from .thermal import ThermalModel

G0 = 9.80665
D2R = np.pi / 180
DPH = D2R / 3600
UG = G0 * 1e-6


# ================================================================ profile math
def profile_psd(bp, f):
    """PSD (g^2/Hz) at frequencies f from breakpoints [(f_Hz, g2_per_Hz), ...], straight lines
    on log-log axes between breakpoints (constant dB/octave), zero outside."""
    bf, bp_ = np.array(bp, float).T
    f = np.asarray(f, float)
    out = np.zeros_like(f)
    m = (f >= bf[0]) & (f <= bf[-1])
    out[m] = 10 ** np.interp(np.log10(f[m]), np.log10(bf), np.log10(bp_))
    return out


def segment_slopes(bp):
    """(dB/octave, exponent n) of each segment: P = P1 (f/f1)^n, dB/oct = 10 log10(2) n."""
    out = []
    for (f1, p1), (f2, p2) in zip(bp[:-1], bp[1:]):
        n = np.log(p2 / p1) / np.log(f2 / f1)
        out.append((10 * np.log10(2) * n, n))
    return out


def profile_grms(bp):
    """Exact area under the log-log-linear profile: sum of segment integrals, then sqrt.
    Segment area = P1 f1/(n+1) [(f2/f1)^(n+1) - 1], or P1 f1 ln(f2/f1) when n = -1."""
    area = 0.0
    for ((f1, p1), (f2, p2)), (_, n) in zip(zip(bp[:-1], bp[1:]), segment_slopes(bp)):
        area += p1 * f1 * np.log(f2 / f1) if abs(n + 1) < 1e-9 else p1 * f1 / (n + 1) * ((f2 / f1) ** (n + 1) - 1)
    return float(np.sqrt(area))


# ================================================================ signal synthesis
def shaping_fir(bp, fs, ntaps=8193):
    """Linear-phase FIR whose |H|^2 * (2/fs) equals the profile: unit-variance white noise in,
    a Gaussian signal with the profile's one-sided PSD (g^2/Hz) out."""
    f = np.linspace(0, fs / 2, 4097)
    gain = np.sqrt(profile_psd(bp, f) * fs / 2)
    return firwin2(ntaps, f, gain, fs=fs, window="hann")


def synth(h, n, rng):
    """n samples of white noise filtered by FIR h (steady-state: 'valid' part only)."""
    w = rng.standard_normal(n + len(h) - 1)
    return fftconvolve(w, h, mode="valid")


def sdof_transmissibility(f, fn, Q):
    """Base-excitation SDOF, absolute acceleration of the mass / base acceleration (complex):
    H(jw) = (wn^2 + j 2 zeta wn w) / (wn^2 - w^2 + j 2 zeta wn w), zeta = 1/(2Q)."""
    wn, w, z = 2 * np.pi * fn, 2 * np.pi * np.asarray(f, float), 1 / (2 * Q)
    return (wn ** 2 + 2j * z * wn * w) / (wn ** 2 - w ** 2 + 2j * z * wn * w)


def apply_frf(x, fs, H):
    """Filter x (n,) through the exact continuous FRF H(f) in the frequency domain (circular; the
    record starts and ends quiet, so wrap-around is negligible)."""
    f = np.fft.rfftfreq(len(x), 1 / fs)
    return np.fft.irfft(np.fft.rfft(x) * H(f), n=len(x))


def level_envelope(t, schedule, ramp_s):
    """Amplitude gain vs time from [(t0, t1, level_dB or None)], cosine ramps of ramp_s at each change."""
    target = np.zeros_like(t)
    for t0, t1, db in schedule:
        if db is not None:
            target[(t >= t0) & (t < t1)] = 10 ** (db / 20)
    # smooth the steps: convolve with a raised-cosine of length ramp_s
    dt = t[1] - t[0]
    m = max(1, int(ramp_s / dt))
    k = np.hanning(m + 2)[1:-1]
    return fftconvolve(target, k / k.sum(), mode="same")


# ================================================================ IMU vibration model
class VibeIMU:
    """Deterministic vibration response of the IMU sensing elements (applied at the internal rate)."""

    def __init__(self, vm, gp, ap):
        a, g = vm["accel"], vm["gyro"]
        self.K2 = np.array(a["k2_ug_per_g2"], float)                      # per axis, own-axis input
        self.range_g = float(a["range_g"])
        self.G1 = np.array(g["g_sens_deg_per_hr_per_g"], float)          # 3x3: gyro i <- accel input j
        self.G2 = np.array(g["g2_sens_deg_per_hr_per_g2"], float)        # 3x3: gyro i <- (input j)^2
        self.range_dps = float(g["range_dps"])
        self.sos_a = butter(a["lpf_order"], a["lpf_hz"], fs=vm["internal_rate_hz"], output="sos")
        self.sos_g = butter(g["lpf_order"], g["lpf_hz"], fs=vm["internal_rate_hz"], output="sos")
        self.bias_g = gp["det"].bias
        self.bias_a = ap["det"].bias

    def accel(self, u_g):
        """u_g: (n,3) total specific force in g. Returns m/s^2 before filtering, and clip mask."""
        y = u_g + self.K2 * 1e-6 * u_g ** 2
        clip = np.abs(y) > self.range_g
        return np.clip(y, -self.range_g, self.range_g) * G0, clip

    def gyro(self, w_rad_s, u_g):
        y = w_rad_s + (u_g @ self.G1.T + (u_g ** 2) @ self.G2.T) * DPH
        lim = self.range_dps * D2R
        return np.clip(y, -lim, lim)


# ================================================================ run generation
def run_schedule(rc):
    """[(t0, t1, level_dB or None)] for one axis run."""
    sch, t = [], 0.0
    sch.append((t, t + rc["pre_s"], None)); t += rc["pre_s"]
    for db in rc["ramp_levels_db"]:
        sch.append((t, t + rc["ramp_step_s"], db)); t += rc["ramp_step_s"]
    sch.append((t, t + rc["full_level_s"], 0.0)); t += rc["full_level_s"]
    sch.append((t, t + rc["post_s"], None)); t += rc["post_s"]
    return sch, t


def generate_run(scn, axis, out, rng, verbose=True):
    vm, rc, prof = scn["vibe_model"], scn["run"], scn["profile"]
    fs_c = vm["internal_rate_hz"]                 # controller DAQ = IMU internal sensing rate
    fs = scn["rates_hz"]["imu"]
    dec = fs_c // fs
    ax = "XYZ".index(axis)
    sch, T = run_schedule(rc)
    n_c = int(round(T * fs_c))
    t_c = np.arange(n_c) / fs_c

    # ---- table motion: profile on the drive axis, attenuated copies on the cross axes
    h = shaping_fir(prof["breakpoints"], fs_c)
    env = level_envelope(t_c, sch, rc["level_ramp_s"])
    cross = 10 ** (scn["shaker"]["cross_axis_db"] / 20)
    table = np.zeros((n_c, 3))
    for j in range(3):
        table[:, j] = synth(h, n_c, rng) * env * (1.0 if j == ax else cross)
    # ---- fixture: SDOF transmissibility per axis
    fx = scn["fixture"]
    mon = np.zeros_like(table)
    for j in range(3):
        mon[:, j] = apply_frf(table[:, j], fs_c, lambda f: sdof_transmissibility(f, fx["fn_hz"][j], fx["Q"][j]))
    sn = scn["shaker"]["accel_sensor_noise_g"]
    ctrl_meas = table + rng.standard_normal(table.shape) * sn
    mon_meas = mon + rng.standard_normal(mon.shape) * sn

    # ---- IMU sensing at the internal rate (IMU case axes = shaker axes in this fixture)
    gp, ap = gyro_params(scn["gyro"]), accel_params(scn["accel"])
    imu = VibeIMU(vm, gp, ap)
    lat, hgt = scn["site"]["latitude_deg"], scn["site"]["height_m"]
    g = frames.normal_gravity(lat, hgt)
    f_static_g = np.array([0.0, 0.0, -g / G0])                 # case Z down: reads -1 g
    w_static = frames.earth_rate_ned(lat)                       # case aligned with NED, heading 0
    u = mon + f_static_g
    a_int, clip = imu.accel(u)
    w_int = imu.gyro(np.broadcast_to(w_static, u.shape), u)
    a_out = sosfilt(imu.sos_a, a_int, axis=0)[::dec]
    w_out = sosfilt(imu.sos_g, w_int, axis=0)[::dec]
    clip_out = clip.reshape(-1, dec, 3).any(axis=(1, 2))
    n = len(a_out)

    # ---- permanent shifts after the full-level segment (mechanical settling), from the scenario
    t_out = np.arange(n) / fs
    t_full_end = sch[-2][1]
    after = (t_out >= t_full_end)[:, None]
    sh = scn["post_vibe_shift"].get(axis, {})
    a_out = a_out + after * np.array(sh.get("accel_ug", [0, 0, 0])) * UG
    w_out = w_out + after * np.array(sh.get("gyro_deg_per_hr", [0, 0, 0])) * DPH

    # ---- bias + stochastic noise at the output rate (same sensor as the noise tests)
    gn = TriadStochastic(gp["N"], gp["B"], gp["K"], fs, rng)
    an = TriadStochastic(ap["N"], ap["B"], ap["K"], fs, rng)
    rec = np.zeros(n, formats.IMU_DTYPE)
    idx = np.arange(n, dtype=np.uint64)
    rec["t_ns"] = idx * np.uint64(1_000_000_000 // fs)
    rec["seq"] = idx.astype(np.uint32)
    rec["status"] = clip_out.astype(np.uint32) * 0b1          # bit0: accel over-range in this sample
    rec["gyro"] = w_out + imu.bias_g + gn(n)
    rec["accel"] = a_out + imu.bias_a + an(n)
    out.mkdir(parents=True, exist_ok=True)
    rec.tofile(out / "imu.bin")
    formats.write_sidecar(out / "imu.bin", "imu", fs, n, {"frame": "B (IMU case)"})

    # ---- vibration DAQ stream (control + monitor accelerometers)
    level = np.zeros(n_c, np.uint32)
    for k, (t0, t1, db) in enumerate(sch):
        if db is not None:
            level[(t_c >= t0) & (t_c < t1)] = k            # schedule index; 0 = quiet
    vb = np.zeros(n_c, formats.VIB_DTYPE)
    vb["t_ns"] = np.arange(n_c, dtype=np.uint64) * np.uint64(1_000_000_000 // fs_c)
    vb["seq"] = np.arange(n_c)
    vb["status"] = (level > 0).astype(np.uint32) | (level << 8)
    vb["ctrl_g"] = ctrl_meas
    vb["mon_g"] = mon_meas
    vb.tofile(out / "vib_daq.bin")
    formats.write_sidecar(out / "vib_daq.bin", "vib", fs_c, n_c,
                          {"status_bits": "bit0 drive on; bits 8-15 schedule segment index"})

    # ---- housekeeping (lab, no chamber; IMU already warm)
    th = scn["thermal"]
    tm = ThermalModel(chamber_setpoint_c=th["lab_c"], chamber_ripple_c=th["hvac_ripple_c"],
                      chamber_ripple_period_s=th["hvac_period_s"], self_heating_c=th["self_heating_c"])
    fs_hk = scn["rates_hz"]["hk"]
    n_hk = int(round(T * fs_hk))
    tt = np.arange(n_hk) / fs_hk + th["powered_for_s"]
    hk = np.zeros(n_hk, formats.HK_DTYPE)
    hk["t_ns"] = np.arange(n_hk, dtype=np.uint64) * np.uint64(1_000_000_000 // fs_hk)
    hk["seq"] = np.arange(n_hk)
    q = 0.0078125
    hk["temp_gyro"] = np.round((tm.gyro_temps(tt) + rng.standard_normal((n_hk, 3)) * 0.01) / q) * q
    hk["temp_accel"] = np.round((tm.accel_temps(tt) + rng.standard_normal((n_hk, 3)) * 0.01) / q) * q
    hk["temp_board"] = np.round(tm.board_temp(tt) / q) * q
    hk["supply_v"] = 5.0 + rng.standard_normal(n_hk) * 0.002
    hk.tofile(out / "imu_hk.bin")
    formats.write_sidecar(out / "imu_hk.bin", "hk", fs_hk, n_hk)

    meta = {"axis": axis, "duration_s": T, "fixture": "slip table" if axis in "XY" else "head expander (vertical)",
            "schedule": [{"t0_s": a, "t1_s": b, "level_db": d,
                          "label": "quiet" if d is None else ("full level" if d == 0 else f"{d:g} dB")} for a, b, d in sch],
            "files": {"imu": "imu.bin", "hk": "imu_hk.bin", "vib": "vib_daq.bin"}}
    (out / "run_meta.json").write_text(json.dumps(meta, indent=2))
    if verbose:
        print(f"  run {axis}: {T:.0f} s, ctrl grms {table[env > 0.99, ax].std():.2f} g, "
              f"monitor grms {mon[env > 0.99, ax].std():.2f} g, over-range samples {int(clip.any(1).sum())}")
    return meta


def generate(scn, out, verbose=True):
    out = Path(out)
    out.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    rngs = [np.random.default_rng(s) for s in np.random.SeedSequence(scn["seed"]).spawn(3)]
    runs = {}
    for k, axis in enumerate(scn["axes"]):
        runs[axis] = generate_run(scn, axis, out / f"run_{axis}", rngs[k], verbose)
    prof = scn["profile"]
    lat, hgt = scn["site"]["latitude_deg"], scn["site"]["height_m"]
    meta = {
        "scenario": scn["name"], "kind": "vibe", "description": scn["description"],
        "start_time_utc": scn["start_time_utc"], "axes": scn["axes"],
        "runs": {a: f"run_{a}" for a in scn["axes"]},
        "profile": {"name": prof["name"], "breakpoints": prof["breakpoints"], "grms": profile_grms(prof["breakpoints"]),
                    "tolerance_db": prof["tolerance_db"]},
        "run": scn["run"], "rates_hz": {**scn["rates_hz"], "vib_daq": scn["vibe_model"]["internal_rate_hz"]},
        "site": {"latitude_deg": lat, "height_m": hgt, "gravity_m_s2": frames.normal_gravity(lat, hgt)},
        "mounting": "IMU case axes aligned with shaker axes; case Z down, X north. Control accel on the shaker "
                    "table/slip table; monitor accel on the fixture next to the IMU.",
        "gyro": {"technology": scn["gyro"].get("technology", ""), "elements": scn["gyro"].get("elements", [])},
        "imu_output_filter": {"accel_lpf_hz": scn["vibe_model"]["accel"]["lpf_hz"],
                              "gyro_lpf_hz": scn["vibe_model"]["gyro"]["lpf_hz"],
                              "note": "data-sheet bandwidths; the analysis measures the actual response"},
        "spec_limits": scn["spec_limits"],
    }
    (out / "test_meta.json").write_text(json.dumps(meta, indent=2))
    key = {"scenario": scn, "profile_grms": profile_grms(prof["breakpoints"]),
           "notes": "Rectification truth: accel K2 (ug/g^2) on own-axis input; gyro G2[i][j] (deg/h/g^2) "
                    "on input j squared; G1[i][j] (deg/h/g) linear. Applied to TOTAL input incl. gravity."}
    (out / "answer_key.json").write_text(json.dumps(key, indent=2))
    if verbose:
        print(f"done in {time.time() - t0:.1f} s -> {out}")


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("scenario")
    ap.add_argument("-o", "--out", required=True)
    a = ap.parse_args()
    generate(json.loads(Path(a.scenario).read_text()), a.out)


if __name__ == "__main__":
    main()
