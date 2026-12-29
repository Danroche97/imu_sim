"""Thermal tests: error model, step and ramp schedules, per-plateau estimation, ramp regression and the compensation round trip."""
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
                       ("static", [0, 1e-5, 0], [0, 9.8, 0]), ("static", [0, -1e-5, 0], [0, -9.8, 0]),
                       ("rate", [0, 0, 1.0], [0, 0, -9.8]), ("rate", [0, 0, -1.0], [0, 0, -9.8]),
                       ("rate", [1.0, 0, 0], [9.8, 0, 0]), ("rate", [0, 1.0, 0], [0, 0, -9.8]), ("rate", [0, -1.0, 0], [0, 0, -9.8])]:
        w, f = np.array(w, float), np.array(f, float)
        rows.append({"kind": kind, "ideal_gyro": w, "ideal_accel": f, "gyro": b_g + K_g @ w, "accel": b_a + K_a @ f,
                     "T_gyro": np.zeros(3), "T_accel": np.zeros(3)})
    est = solve_plateau(rows)
    assert np.allclose(est["gyro"]["b"], b_g, atol=1e-12) and np.allclose(est["gyro"]["K"], K_g, atol=1e-9)
    assert np.allclose(est["accel"]["b"], b_a, atol=1e-10)
    assert np.allclose(est["accel"]["K"], K_a, atol=1e-10)        # full tumble: every accel column
    no_y = solve_plateau([r for r in rows if not (r["kind"] == "static" and abs(r["ideal_accel"][1]) > 1)])
    assert np.all(np.isnan(no_y["accel"]["K"][:, 1]))                # without the Y positions: Y column unobservable
    assert np.allclose(no_y["accel"]["K"][:, [0, 2]], K_a[:, [0, 2]], atol=1e-10)


def test_ramp_schedule_is_static_and_spans_the_cal_range():
    knots, segs, legs, T_end = build_schedule(SCN, "ramp")
    _, _, plateaus, _ = build_schedule(SCN, "cal")
    sp = [p["setpoint_c"] for p in plateaus]
    to = [L["to_c"] for L in legs]
    assert min(to) == min(sp) and max(to) == max(sp)                   # same thermal range as the step cal
    assert all(s["outer_rate"] == 0 and s["inner_rate"] == 0 for s in segs if s["kind"] == "static")
    assert {s["position"] for s in segs if s["kind"] == "static"} == {p["name"] for p in SCN["measure"]["positions"]}
    assert {s["kind"] for s in segs} <= {"static", "move"}
    t = [s["t0"] for s in segs]
    assert np.all(np.diff(t) > 0) and segs[-1]["t1"] <= T_end + 1e-9
    assert [L["direction"] for L in legs] == ["hold", "down", "up", "down"]


def test_ramp_regression_recovers_known_terms():
    """Noiseless rows built from the model: the global fit returns the bias cubic, dT/dt and hysteresis."""
    from analysis.thermal_ramp import design
    rng = np.random.default_rng(0)
    n = 300
    T = np.r_[np.linspace(31, -34, n // 3), np.linspace(-34, 91, n // 3), np.linspace(91, 31, n // 3)]
    rate = np.r_[np.full(n // 3, -1.0), np.full(n // 3, 1.0), np.full(n // 3, -1.0)] * (rng.random(n) > 0.3)
    d = np.r_[np.full(n // 3, -1.0), np.full(n // 3, 1.0), np.full(n // 3, -1.0)]
    rows = [{"T_gyro": np.full(3, T[k]), "rate_gyro": np.full(3, rate[k]), "dir": d[k], "t": 60.0 * k} for k in range(n)]
    X, names = design(rows, "gyro", 0, {"sf_axes": [], "mis_cols": []})
    true = {"b3": -2e-4, "b2": 0.015, "b1": 1.2, "b0": 12.3, "rate": 2.0, "hyst": 1.5, "drift": 0.0}
    y = X @ np.array([true[k] for k in names])
    cf, *_ = np.linalg.lstsq(X, y, rcond=None)
    assert np.allclose(cf, [true[k] for k in names], atol=1e-8)


def test_step_plateau_tumbles_every_accel_and_maytags_every_gyro():
    """Each plateau: every accel case axis at +g and -g, and +/- rates about every gyro axis."""
    from imusim import frames
    from imusim.thermal_test import table_state
    knots, segs, plateaus, T_end = build_schedule(SCN, "cal")
    tab, C = frames.table_from(SCN["table"]), np.array(SCN["mounting"]["nominal_C_PB"], float)
    k = plateaus[1]["index"]
    st = [s for s in segs if s["plateau"] == k and s["kind"] == "static"]
    t = np.array([(s["t0"] + s["t1"]) / 2 for s in st])
    o, i, ro, ri = table_state(segs, t)
    _, f = frames.ideal_imu(tab, C, 40.0, 9.8, np.radians(o), np.radians(i), np.radians(ro), np.radians(ri))
    assert np.allclose(np.sort(f.max(0)), 9.8) and np.allclose(np.sort(f.min(0)), -9.8)
    for ax in range(3):
        rs = [s for s in segs if s["plateau"] == k and s["kind"] == "rate" and s["maytag"] == "XYZ"[ax]]
        tt = np.concatenate([np.linspace(s["t0"], s["t1"], 721)[:-1] for s in rs])
        o, i, ro, ri = table_state(segs, tt)
        w, _ = frames.ideal_imu(tab, C, 40.0, 9.8, np.radians(o), np.radians(i), np.radians(ro), np.radians(ri))
        dom = np.abs(w).argmax(1)
        assert np.all(dom == ax) and np.isclose(np.degrees(np.abs(w[:, ax])).max(), max(SCN["measure"]["rates_dps"]), rtol=1e-3)
        assert {np.sign(s["rate_dps"]) for s in rs} == {1.0, -1.0}
