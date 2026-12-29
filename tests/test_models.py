"""Statistical sanity tests for the error models and frames.  Run: python -m pytest -q"""
import numpy as np

from analysis.allan import oadev
from imusim import frames
from imusim.errors import FlickerNoise, RandomWalk, WhiteNoise


def _median_ratio(x, fs, f, lo, hi):
    out = []
    for c in range(x.shape[1]):
        tau, ad, _ = oadev(x[:, c], fs)
        s = (tau > lo) & (tau < hi)
        out.append(np.median(ad[s] / f(tau[s])))
    return np.median(out)


def test_white_noise_level():
    x = WhiteNoise(np.ones(4), 100, np.random.default_rng(0))(200_000)
    assert abs(_median_ratio(x, 100, lambda t: 1 / np.sqrt(t), 0.05, 10) - 1) < 0.03


def test_flicker_floor_is_0664_B():
    x = FlickerNoise(np.ones(6), 10, np.random.default_rng(1))(1_000_000)
    assert abs(_median_ratio(x, 10, lambda t: 0.6643 + 0 * t, 10, 1000) - 1) < 0.07


def test_random_walk_level():
    x = RandomWalk(np.ones(6), 10, np.random.default_rng(2))(500_000)
    assert abs(_median_ratio(x, 10, lambda t: np.sqrt(t / 3), 1, 200) - 1) < 0.1


def test_static_level_table_sees_gravity_and_earth_rate():
    tab = frames.TwoAxisTable(37.25)
    w, f = frames.ideal_imu(tab, np.eye(3), 40.0, 9.80, np.zeros(1), np.zeros(1), np.zeros(1), np.zeros(1))
    assert np.allclose(f[0], [0, 0, -9.80])
    assert np.isclose(np.linalg.norm(w[0]), frames.OMEGA_IE)
    assert np.isclose(w[0][2], -frames.OMEGA_IE * np.sin(np.radians(40)))


def test_outer_90_tilts_gravity_onto_platen_y():
    tab = frames.TwoAxisTable(0.0)
    _, f = frames.ideal_imu(tab, np.eye(3), 0.0, 9.8, np.radians([90.0]), np.zeros(1), np.zeros(1), np.zeros(1))
    assert np.allclose(f[0], [0, -9.8, 0], atol=1e-12)


def test_horizontal_outer_reaches_every_axis_with_gravity():
    """Outer horizontal: some (outer, inner) puts each platen axis on +/-g, including the inner axis.
    Outer vertical: the inner axis (platen x) stays horizontal at every angle."""
    o, i = np.meshgrid(np.radians(np.arange(0, 360, 15)), np.radians(np.arange(0, 360, 15)))
    o, i, z = o.ravel(), i.ravel(), np.zeros(o.size)
    for mode, reach in (("horizontal", [True, True, True]), ("vertical", [False, True, True])):
        _, f = frames.ideal_imu(frames.TwoAxisTable(37.25, mode), np.eye(3), 40.0, 9.8, o, i, z, z)
        assert [bool(np.isclose(np.abs(f[:, k]).max(), 9.8)) for k in range(3)] == reach, mode
    _, f = frames.ideal_imu(frames.TwoAxisTable(37.25, "vertical"), np.eye(3), 40.0, 9.8, o, i, z, z)
    assert np.allclose(f[:, 0], 0, atol=1e-12)


def test_geometries_agree_at_zero():
    a, b = frames.TwoAxisTable(37.25), frames.TwoAxisTable(37.25, "vertical")
    assert np.allclose(a.C_LP(0.0, 0.0), b.C_LP(0.0, 0.0))


def test_platen_rate_matches_dcm_derivative():
    """omega_LP_P must equal the skew part of C_PL dC_LP/dt, for both geometries."""
    dt = 1e-6
    for mode in ("horizontal", "vertical"):
        tab = frames.TwoAxisTable(37.25, mode)
        o0, i0, ro, ri = 0.7, -1.1, 0.3, -0.45
        C0, C1 = tab.C_LP(o0, i0), tab.C_LP(o0 + ro * dt, i0 + ri * dt)
        W = C0.T @ (C1 - C0) / dt
        w = np.array([W[2, 1], W[0, 2], W[1, 0]])
        assert np.allclose(tab.omega_LP_P(np.array(i0), ro, ri), w, atol=1e-5), mode
