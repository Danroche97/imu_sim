"""Thermal tests on a 2-axis rate table (outer axis horizontal) in a chamber, -40 to +85 C.
Step test ('cal', 'check'): at every plateau a 6-position tumble (each case axis up and down) and a
maytag (+/- rate steps about each gyro axis in turn).
Ramp test ('ramp'): continuous chamber ramps and dwells while the table cycles the 6 tumble positions.

    python -m imusim.thermal_test scenarios/thermal_steps.json --run cal   -o data/thermal_cal
    python -m imusim.thermal_test scenarios/thermal_steps.json --run check -o data/thermal_check
    python -m imusim.thermal_test scenarios/thermal_steps.json --run ramp  -o data/thermal_ramp

Signal chain
    chamber setpoint (ramps + plateaus) -> chamber air (first-order lag + ripple)
    -> each sensor die (first-order lag, own time constant, + self-heating)
    -> temperature-dependent sensor errors, driven by that die's own temperature:
         bias(T)  = b0 + b1 dT + b2 dT^2 + b3 dT^3        dT = T - T_ref
                  + c_rate * dT/dt                        (thermal-gradient term, per C/min)
                  + c_hyst * (T - x)                      (hysteresis: x is a backlash of width w)
                  + turn-on offset                        (new power-on: check run only)
         scale(T) = 1 + s0 + s1 dT + s2 dT^2              (per axis)
         + constant misalignment (off-diagonal)
    -> + white/flicker/random-walk noise (same sensor as the noise test) -> 1 kHz output
"""
import argparse
import json
import time
from pathlib import Path

import numpy as np
from scipy.signal import lfilter

from . import formats, frames
from .errors import FLICKER_FLOOR_FACTOR, TriadStochastic

D2R = np.pi / 180
DPH = D2R / 3600
G0 = 9.80665
UG = G0 * 1e-6


# ================================================================ test schedule
class _Log:
    """Segment log with 2-axis moves. Each segment: {t0, t1, kind, outer0, inner0, outer_rate, inner_rate (deg, deg/s), ...}."""

    def __init__(self, move_rate):
        self.t, self.o, self.i, self.segs, self.mr, self.k = 0.0, 0.0, 0.0, [], move_rate, 0

    def seg(self, kind, dur, **kw):
        s = dict(t0=self.t, t1=self.t + dur, kind=kind, outer0=self.o, inner0=self.i, outer_rate=0.0, inner_rate=0.0, plateau=self.k)
        s.update(kw)
        self.segs.append(s)
        self.t += dur
        self.o = (self.o + s["outer_rate"] * dur) % 360
        self.i = (self.i + s["inner_rate"] * dur) % 360
        return s

    def move_to(self, outer, inner):
        """Outer first, then inner, each the short way round at the move rate."""
        for key, target in (("outer", outer), ("inner", inner)):
            cur = self.o if key == "outer" else self.i
            d = (target - cur + 180) % 360 - 180
            d = 180.0 if d == -180 else d
            if abs(d) > 1e-9:
                self.seg("move", abs(d) / self.mr, **{f"{key}_rate": float(np.sign(d) * self.mr)})


def _positions(ms):
    return [(p["name"], float(p["outer_deg"]), float(p["inner_deg"])) for p in ms["positions"]]


def build_ramp_schedule(scn, run):
    """Ramp test: continuous chamber ramps between holds while the table cycles through the static
    tumble positions without stopping (no rotation). Returns (knots, segs, legs, T_end); each leg is
    one ramp plus the dwell after it, with its direction."""
    ms, r = scn["measure"], scn["runs"][run]
    pos = _positions(ms)
    T = float(r["start_c"])
    knots, legs, t = [(0.0, T)], [], float(r["hold_s"])
    legs.append({"index": 0, "direction": "hold", "from_c": T, "to_c": T, "t0_s": 0.0, "t_ramp1_s": 0.0, "t1_s": t})
    for k, L in enumerate(r["legs"], 1):
        to = float(L["to_c"])
        ramp = abs(to - T) / L["rate_c_per_min"] * 60
        knots += [(t, T), (t + ramp, to)]
        legs.append({"index": k, "direction": "down" if to < T else "up", "from_c": T, "to_c": to, "rate_c_per_min": L["rate_c_per_min"],
                     "t0_s": t, "t_ramp1_s": t + ramp, "t1_s": t + ramp + L["dwell_s"]})
        t += ramp + L["dwell_s"]
        T = to
    T_end = t
    knots.append((T_end, T))
    log, n = _Log(ms["move_rate_dps"]), 0
    leg_at = lambda tt: next(L["index"] for L in legs if tt < L["t1_s"] or L is legs[-1])
    while log.t < T_end:
        name, o, i = pos[n % len(pos)]
        log.k = leg_at(log.t)
        log.move_to(o, i)
        dur = min(ms["static_s"], T_end - log.t)
        if dur <= 0:
            break
        log.k = leg_at(log.t)
        log.seg("static", dur, position=name)
        n += 1
    return knots, log.segs, legs, T_end


def build_schedule(scn, run):
    """Chamber setpoint knots [(t, T)] and the table/test log. Step test, at every plateau: soak at Z up,
    then the tumble (every static position, each case axis up and down) and the maytag (+/- rate steps
    about each rotation setup in ms["maytag"], which together put every gyro axis on a table axis)."""
    ch, ms = scn["chamber"], scn["measure"]
    r = scn["runs"][run]
    if r.get("test") == "ramp":
        return build_ramp_schedule(scn, run)
    pos = _positions(ms)
    park = pos[0]
    knots = [(0.0, float(r["start_c"]))]
    plateaus = []
    log = _Log(ms["move_rate_dps"])
    T = float(r["start_c"])
    last_dir = "start"
    for k, Tp in enumerate(r["plateaus_c"]):
        log.k = k
        Tp = float(Tp)
        direction = "hold" if Tp == T else ("down" if Tp < T else "up")
        if direction != "hold":
            last_dir = direction
        ramp = abs(Tp - T) / ch["ramp_c_per_min"] * 60
        log.move_to(park[1], park[2])
        t_ramp0 = log.t
        log.seg("soak", ramp + ch["soak_s"], position=park[0], setpoint_c=Tp, ramp_s=ramp)
        knots += [(t_ramp0, T), (t_ramp0 + ramp, Tp)]
        T = Tp
        t_meas0 = log.t
        for name, o, i in pos:                                     # tumble
            log.move_to(o, i)
            log.seg("static", ms["static_s"], position=name)
        for mt in ms["maytag"]:                                    # maytag: +/- rates about one table axis
            log.move_to(float(mt["outer_deg"]), float(mt["inner_deg"]))
            for rr in ms["rates_dps"]:
                for sgn in (1, -1):
                    log.seg("rate", ms["rate_s"], position=f"maytag {mt['gyro']}", rate_axis=mt["axis"], rate_dps=sgn * rr,
                            maytag=mt["gyro"], **{f"{mt['axis']}_rate": float(sgn * rr)})
        log.move_to(park[1], park[2])
        plateaus.append({"index": k, "setpoint_c": Tp, "direction": direction, "approach": last_dir,
                         "t_soak0_s": t_ramp0, "t_meas0_s": t_meas0, "t_meas1_s": log.t})
    knots.append((log.t, T))
    return knots, log.segs, plateaus, log.t


def table_state(segs, t):
    """Outer/inner angle (deg) and rate (deg/s) at times t, from the segment list."""
    t0 = np.array([s["t0"] for s in segs])
    i = np.clip(np.searchsorted(t0, t, side="right") - 1, 0, len(segs) - 1)
    get = lambda key: np.array([s[key] for s in segs])[i]
    dt = t - t0[i]
    o_rate, i_rate = get("outer_rate"), get("inner_rate")
    # each segment starts at the previous segment's end angle: accumulate
    o_end, i_end, o0, i0 = 0.0, 0.0, [], []
    for s in segs:
        o0.append(o_end); i0.append(i_end)
        o_end += s["outer_rate"] * (s["t1"] - s["t0"])
        i_end += s["inner_rate"] * (s["t1"] - s["t0"])
    o0, i0 = np.array(o0)[i], np.array(i0)[i]
    return o0 + o_rate * dt, i0 + i_rate * dt, o_rate, i_rate


# ================================================================ thermal environment
def lag(x, dt, tau, x0=None):
    a = np.exp(-dt / tau)
    x0 = x[0] if x0 is None else x0
    return lfilter([1 - a], [1, -a], x, zi=[a * x0])[0]


def thermal_history(scn, knots, T_end, fs_th=10.0):
    """Chamber air, die and board temperatures at fs_th (true values), their rates (C/min) and the
    hysteresis offsets. Everything starts in equilibrium at the start temperature."""
    ch, it = scn["chamber"], scn["imu_thermal"]
    t = np.arange(int(np.ceil(T_end * fs_th)) + 1) / fs_th
    kt, kv = np.array(knots).T
    sp = np.interp(t, kt, kv)
    air = lag(sp, 1 / fs_th, ch["air_tau_s"]) + ch["ripple_c"] * np.sin(2 * np.pi * t / ch["ripple_period_s"])
    sh = it["self_heating_c"]
    dies = {}
    for name, taus, offs in (("gyro", it["gyro_die_tau_s"], it["gyro_die_offset_c"]),
                             ("accel", it["accel_die_tau_s"], it["accel_die_offset_c"])):
        dies[name] = np.column_stack([lag(air, 1 / fs_th, tau) + sh + o for tau, o in zip(taus, offs)])
    board = lag(air, 1 / fs_th, it["board_tau_s"]) + 0.8 * sh + it["board_offset_c"]
    rates = {k: np.gradient(v, t, axis=0) * 60 for k, v in dies.items()}
    return {"t": t, "setpoint": sp, "air": air, "gyro": dies["gyro"], "accel": dies["accel"], "board": board,
            "gyro_rate": rates["gyro"], "accel_rate": rates["accel"]}


def backlash(T, width):
    """Play (backlash) operator per column: x follows T but only once T leaves the band x +/- width/2.
    T - x is then +width/2 while heating, -width/2 while cooling, and in between after a reversal."""
    x = np.empty_like(T)
    h = width / 2
    cur = T[0].copy()
    for n in range(len(T)):
        cur = np.minimum(np.maximum(cur, T[n] - h), T[n] + h)
        x[n] = cur
    return T - x


# ================================================================ sensor model
class ThermalSensor:
    """Temperature-dependent deterministic errors for one triad (SI units inside)."""

    def __init__(self, th, unit, turn_on=None):
        u = unit
        g = lambda k: np.asarray(th[k], float)
        self.t_ref = th["t_ref_c"]
        key = "deg_per_hr" if unit == DPH else "ug"
        self.b = [g(f"bias_{key}") * u, g(f"bias_tc1_{key}_per_c") * u, g(f"bias_tc2_{key}_per_c2") * u, g(f"bias_tc3_{key}_per_c3") * u]
        self.s = [g("sf_ppm") * 1e-6, g("sf_tc1_ppm_per_c") * 1e-6, g("sf_tc2_ppm_per_c2") * 1e-6]
        self.M = g("misalignment_urad") * 1e-6
        self.c_rate = g(f"dtdt_{key}_per_c_per_min") * u
        self.w = float(th["hysteresis_width_c"])
        self.c_h = g(f"hysteresis_{key}_per_c") * u
        self.turn_on = np.zeros(3) if turn_on is None else np.asarray(turn_on, float)

    def bias(self, T, rate=0.0, hyst=0.0):
        d = T - self.t_ref
        return self.b[0] + self.b[1] * d + self.b[2] * d ** 2 + self.b[3] * d ** 3 + self.c_rate * rate + self.c_h * hyst + self.turn_on

    def scale(self, T):
        d = T - self.t_ref
        return self.s[0] + self.s[1] * d + self.s[2] * d ** 2

    def __call__(self, true, T, rate, hyst):
        return true * (1 + self.scale(T)) + true @ self.M.T + self.bias(T, rate, hyst)


# ================================================================ generation
def generate(scn, run, out, chunk_s=600.0, verbose=True):
    out.mkdir(parents=True, exist_ok=True)
    rc = scn["runs"][run]
    ss = np.random.SeedSequence(rc["seed"])
    rng_g, rng_a, rng_tab, rng_hk, rng_on = [np.random.default_rng(s) for s in ss.spawn(5)]
    fs, fs_hk, fs_tr = scn["rates_hz"]["imu"], scn["rates_hz"]["hk"], scn["rates_hz"]["truth"]
    lat, hgt = scn["site"]["latitude_deg"], scn["site"]["height_m"]
    grav = frames.normal_gravity(lat, hgt)
    table = frames.table_from(scn["table"])
    mnt = scn["mounting"]
    C_PB = np.array(mnt["nominal_C_PB"], float) @ frames.rotvec_to_dcm(np.array(mnt["fixture_misalignment_mrad"]) * 1e-3)

    knots, segs, plateaus, T_end = build_schedule(scn, run)
    th = thermal_history(scn, knots, T_end)
    gth, ath = scn["gyro"]["thermal"], scn["accel"]["thermal"]
    on_g = rng_on.standard_normal(3) * np.array(gth["turn_on_repeatability_deg_per_hr"]) * DPH if rc["turn_on"] else np.zeros(3)
    on_a = rng_on.standard_normal(3) * np.array(ath["turn_on_repeatability_ug"]) * UG if rc["turn_on"] else np.zeros(3)
    gyro_m, accel_m = ThermalSensor(gth, DPH, on_g), ThermalSensor(ath, UG, on_a)
    hyst = {"gyro": backlash(th["gyro"], gyro_m.w), "accel": backlash(th["accel"], accel_m.w)}

    gy, ac = scn["gyro"], scn["accel"]
    gyro_noise = TriadStochastic(np.array(gy["arw_deg_per_rt_hr"]) * D2R / 60,
                                 np.array(gy["bias_inst_deg_per_hr"]) * DPH / FLICKER_FLOOR_FACTOR,
                                 np.array(gy["rrw_deg_per_hr_per_rt_hr"]) * DPH / 60, fs, rng_g)
    accel_noise = TriadStochastic(np.array(ac["vrw_m_per_s_per_rt_hr"]) / 60,
                                  np.array(ac["bias_inst_ug"]) * UG / FLICKER_FLOOR_FACTOR,
                                  np.array(ac["rrw_ug_per_rt_hr"]) * UG / 60, fs, rng_a)
    rng_lim = gy["range_dps"] * D2R
    tt = th["t"]
    at = lambda arr, t: np.column_stack([np.interp(t, tt, arr[:, j]) for j in range(arr.shape[1])])

    # ---------------- IMU stream
    n_imu = int(round(T_end * fs))
    chunk = int(chunk_s * fs)
    t0w = time.time()
    with open(out / "imu.bin", "wb") as fh:
        for i0 in range(0, n_imu, chunk):
            n = min(chunk, n_imu - i0)
            idx = np.arange(i0, i0 + n, dtype=np.uint64)
            t = idx.astype(float) / fs
            o, i, orr, irr = table_state(segs, t)
            w_true, f_true = frames.ideal_imu(table, C_PB, lat, grav, o * D2R, i * D2R, orr * D2R, irr * D2R)
            rec = np.zeros(n, formats.IMU_DTYPE)
            rec["t_ns"] = idx * np.uint64(1_000_000_000 // fs)
            rec["seq"] = idx.astype(np.uint32)
            w = gyro_m(w_true, at(th["gyro"], t), at(th["gyro_rate"], t), at(hyst["gyro"], t)) + gyro_noise(n)
            rec["status"] = (np.abs(w) > rng_lim).any(1).astype(np.uint32)
            rec["gyro"] = np.clip(w, -rng_lim, rng_lim)
            rec["accel"] = accel_m(f_true, at(th["accel"], t), at(th["accel_rate"], t), at(hyst["accel"], t)) + accel_noise(n)
            rec.tofile(fh)
            if verbose and (i0 // chunk) % 10 == 0:
                print(f"  imu {100 * (i0 + n) / n_imu:5.1f}%  ({time.time() - t0w:5.0f} s)", flush=True)
    formats.write_sidecar(out / "imu.bin", "imu", fs, n_imu, {"frame": "B (IMU case)"})

    # ---------------- housekeeping (measured die temperatures)
    it = scn["imu_thermal"]
    n_hk = int(round(T_end * fs_hk))
    t = np.arange(n_hk) / fs_hk
    q, sn = it["temp_quant_c"], it["temp_sensor_noise_c"]
    meas = lambda x: np.round((x + rng_hk.standard_normal(x.shape) * sn) / q) * q
    hk = np.zeros(n_hk, formats.HK_DTYPE)
    hk["t_ns"] = np.arange(n_hk, dtype=np.uint64) * np.uint64(1_000_000_000 // fs_hk)
    hk["seq"] = np.arange(n_hk)
    hk["temp_gyro"] = meas(at(th["gyro"], t))
    hk["temp_accel"] = meas(at(th["accel"], t))
    hk["temp_board"] = meas(np.interp(t, tt, th["board"]))
    hk["supply_v"] = scn["hk"]["supply_v"] + rng_hk.standard_normal(n_hk) * scn["hk"]["supply_noise_v"]
    hk.tofile(out / "imu_hk.bin")
    formats.write_sidecar(out / "imu_hk.bin", "hk", fs_hk, n_hk)

    # ---------------- table truth + chamber
    n_tr = int(round(T_end * fs_tr))
    t = np.arange(n_tr) / fs_tr
    o, i, orr, irr = table_state(segs, t)
    enc, rn = scn["table"]["encoder_noise_arcsec"] / 3600, scn["table"]["rate_noise_dps"]
    tr = np.zeros(n_tr, formats.TRUTH_DTYPE)
    tr["t_ns"] = np.arange(n_tr, dtype=np.uint64) * np.uint64(1_000_000_000 // fs_tr)
    tr["seq"] = np.arange(n_tr)
    tr["outer_pos_deg"] = o + rng_tab.standard_normal(n_tr) * enc
    tr["inner_pos_deg"] = i + rng_tab.standard_normal(n_tr) * enc
    tr["outer_rate_dps"] = orr + rng_tab.standard_normal(n_tr) * rn
    tr["inner_rate_dps"] = irr + rng_tab.standard_normal(n_tr) * rn
    tr["outer_cmd_deg"], tr["inner_cmd_deg"] = o, i
    tr["status"] = (orr == 0).astype(np.uint32) | ((irr == 0).astype(np.uint32) << 1)   # in position (not rotating)
    tr["chamber_temp_c"] = np.interp(t, tt, th["air"])
    tr["ambient_temp_c"] = 21.5
    tr.tofile(out / "table_truth.bin")
    formats.write_sidecar(out / "table_truth.bin", "truth", fs_tr, n_tr)

    # ---------------- analyst-facing metadata: the test log
    meta = {
        "scenario": f"{scn['name']}_{run}", "kind": "thermal", "run": run, "description": scn["description"],
        "start_time_utc": scn["start_time_utc"], "duration_s": T_end,
        "files": {"imu": "imu.bin", "hk": "imu_hk.bin", "truth": "table_truth.bin"},
        "site": {"latitude_deg": lat, "height_m": hgt, "gravity_m_s2": grav, "earth_rate_rad_s": frames.OMEGA_IE},
        "table": {"type": "2-axis", "zero_heading_deg": scn["table"]["zero_heading_deg"], **table.describe()},
        "mounting": {"nominal_C_PB": mnt["nominal_C_PB"], "note": mnt["note"]},
        "chamber": scn["chamber"], "measure": scn["measure"], "spec_limits": scn["spec_limits"],
        "test": rc.get("test", "step"),
        **({"legs": plateaus, "plateaus": []} if rc.get("test") == "ramp" else {"plateaus": plateaus}),
        "segments": segs, "chamber_setpoint_knots": knots,
        "gyro": {"technology": gy["technology"], "elements": gy["elements"], "range_dps": gy["range_dps"]},
        "rates_hz": scn["rates_hz"],
    }
    (out / "test_meta.json").write_text(json.dumps(meta, indent=1))
    key = {"scenario": scn, "run": run, "true_C_PB": C_PB.tolist(), "gravity_m_s2": grav,
           "turn_on_gyro_deg_per_hr": (on_g / DPH).tolist(), "turn_on_accel_ug": (on_a / UG).tolist()}
    (out / "answer_key.json").write_text(json.dumps(key, indent=1))
    if verbose:
        print(f"  {run}: {T_end / 3600:.1f} h, {len(plateaus)} {'legs' if rc.get('test') == 'ramp' else 'plateaus'}, {len(segs)} segments, done in {time.time() - t0w:.0f} s -> {out}")
    return meta


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("scenario", type=Path)
    ap.add_argument("--run", required=True, help="a run name in the scenario's 'runs' (cal, check, ramp)")
    ap.add_argument("-o", "--out", type=Path, required=True)
    a = ap.parse_args()
    generate(json.loads(a.scenario.read_text()), a.run, a.out)


if __name__ == "__main__":
    main()
