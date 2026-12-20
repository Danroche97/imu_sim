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


def test_inner_90_tilts_gravity_onto_y():
    tab = frames.TwoAxisTable(0.0)
    _, f = frames.ideal_imu(tab, np.eye(3), 0.0, 9.8, np.zeros(1), np.radians([90.0]), np.zeros(1), np.zeros(1))
    assert np.allclose(f[0], [0, -9.8, 0], atol=1e-12)
