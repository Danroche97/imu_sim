"""Thermal step test: error model, schedule, per-plateau estimation and the compensation round trip."""
import json
from pathlib import Path

import numpy as np

from analysis.thermal import DPH, UG, compensate, solve_plateau
from imusim.thermal_test import ThermalSensor, backlash, build_schedule

SCN = json.loads((Path(__file__).parents[1] / "scenarios" / "thermal_steps.json").read_text())


def test_backlash_play_operator():
    T = np.r_[np.linspace(0, 20, 201), np.linspace(20, 0, 201)][:, None]
    h = backlash(T, 6.0)[:, 0]
    assert np.allclose(h[50:200], 3.0)          # heating: lags by +width/2
    assert np.allclose(h[-140:], -3.0)          # cooling, after the 6 C reversal: -width/2
    assert np.all(np.abs(h) <= 3.0 + 1e-12)


def test_schedule_descends_then_ascends():
    knots, segs, plateaus, T_end = build_schedule(SCN, "cal")
    sp = [p["setpoint_c"] for p in plateaus]
    lo = int(np.argmin(sp))
    assert sp[0] == 25 and sp[-1] == 25 and sp[lo] == -40 and max(sp) == 85
    assert all(a > b for a, b in zip(sp[:lo], sp[1:lo + 1]))           # descending leg
    assert all(p["approach"] == "down" for p in plateaus[1:lo + 1])
    t = [s["t0"] for s in segs] + [segs[-1]["t1"]]
    assert np.allclose(np.diff(t)[: len(segs) - 1], [s["t1"] - s["t0"] for s in segs[:-1]])     # contiguous
    for p in plateaus:                                                  # measure only after the soak
        assert p["t_meas0_s"] - p["t_soak0_s"] >= SCN["chamber"]["soak_s"] - 1


def _truth_coef(sensor, unit_key):
    th = SCN[sensor]["thermal"]
    poly = [[th[f"bias_tc3_{unit_key}_per_c3"][j], th[f"bias_tc2_{unit_key}_per_c2"][j], th[f"bias_tc1_{unit_key}_per_c"][j],
             th[f"bias_{unit_key}"][j]] for j in range(3)]
    sf = [[th["sf_tc2_ppm_per_c2"][j], th["sf_tc1_ppm_per_c"][j], th["sf_ppm"][j]] for j in range(3)]
    return {"t_ref_c": th["t_ref_c"], "bias_poly": poly, "sf_poly_ppm": sf, "misalignment_urad": th["misalignment_urad"],
            "rate_coeff": th[f"dtdt_{unit_key}_per_c_per_min"]}


def test_compensation_inverts_the_sensor_model():
    rng = np.random.default_rng(3)
    for sensor, unit, key, mag in (("gyro", DPH, "deg_per_hr", 5.0), ("accel", UG, "ug", 9.8)):
        m = ThermalSensor(SCN[sensor]["thermal"], unit)
        true = rng.uniform(-mag, mag, (500, 3))
        T = rng.uniform(-40, 90, (500, 3))
        rate = rng.uniform(-2, 2, (500, 3))
        y = np.array([m(true[i], T[i], rate[i], 0.0) for i in range(len(T))])
        out = compensate(_truth_coef(sensor, key), sensor, y, T, rate)
        assert np.max(np.abs(out - true)) / unit < 1e-6 * mag / unit + 1e-3


def test_plateau_solve_recovers_bias_and_matrix():
    rng = np.random.default_rng(4)
    b_g, K_g = rng.normal(0, 1e-4, 3), np.eye(3) + rng.normal(0, 1e-3, (3, 3))
    b_a, K_a = rng.normal(0, 1e-2, 3), np.eye(3) + rng.normal(0, 1e-3, (3, 3))
    rows = []
    for kind, w, f in [("static", [0, 0, 1e-5], [0, 0, -9.8]), ("static", [0, 0, -1e-5], [0, 0, 9.8]),
                       ("static", [1e-5, 0, 0], [9.8, 0, 0]), ("static", [-1e-5, 0, 0], [-9.8, 0, 0]),
                       ("rate", [0, 0, 1.0], [0, 0, -9.8]), ("rate", [0, 0, -1.0], [0, 0, -9.8]),
                       ("rate", [1.0, 0, 0], [9.8, 0, 0]), ("rate", [0, 1.0, 0], [0, 0, -9.8]), ("rate", [0, -1.0, 0], [0, 0, -9.8])]:
        w, f = np.array(w, float), np.array(f, float)
        rows.append({"kind": kind, "ideal_gyro": w, "ideal_accel": f, "gyro": b_g + K_g @ w, "accel": b_a + K_a @ f,
                     "T_gyro": np.zeros(3), "T_accel": np.zeros(3)})
    est = solve_plateau(rows)
    assert np.allclose(est["gyro"]["b"], b_g, atol=1e-12) and np.allclose(est["gyro"]["K"], K_g, atol=1e-9)
    assert np.allclose(est["accel"]["b"], b_a, atol=1e-10)
    assert np.allclose(est["accel"]["K"][:, [0, 2]], K_a[:, [0, 2]], atol=1e-10)
    assert np.all(np.isnan(est["accel"]["K"][:, 1]))       # accel Y column unobservable on this mounting
