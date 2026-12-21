"""Random-vibration math: profile integration, synthesis, SDOF and rectification.  Run: python -m pytest -q"""
import numpy as np
from scipy.signal import welch

from analysis.vibe import sdof_T
from imusim.vibe import apply_frf, profile_grms, profile_psd, sdof_transmissibility, segment_slopes, shaping_fir, synth

NAVMAT = [(20, 0.01), (80, 0.04), (350, 0.04), (2000, 0.007)]
GEVS = [(20, 0.026), (50, 0.16), (800, 0.16), (2000, 0.026)]


def test_profile_grms_published_values():
    assert abs(profile_grms(NAVMAT) - 6.06) < 0.01        # NAVMAT P-9492: 6.06 grms
    assert abs(profile_grms(GEVS) - 14.1) < 0.05          # GSFC-STD-7000 qualification: 14.1 grms


def test_navmat_slopes_are_3db_per_octave():
    s = segment_slopes(NAVMAT)
    assert np.allclose([d for d, _ in s], [3.01, 0.0, -3.01], atol=0.05)


def test_synthesized_signal_matches_profile():
    fs = 8000
    x = synth(shaping_fir(NAVMAT, fs), 400 * fs, np.random.default_rng(3))
    assert abs(x.std() / profile_grms(NAVMAT) - 1) < 0.02
    f, P = welch(x, fs, nperseg=4096)
    band = (f > 40) & (f < 1800)
    err_db = 10 * np.log10(P[band] / profile_psd(NAVMAT, f[band]))
    assert np.abs(err_db).max() < 1.5                   # ~1000 DOF: random error well under 1 dB


def test_sdof_peak_and_miles():
    f = np.array([0.0, 1000.0, 2000.0])
    H = sdof_transmissibility(f, 1000.0, 10.0)
    assert abs(abs(H[0]) - 1) < 1e-12
    assert abs(abs(H[1]) - np.sqrt(1 + 10 ** 2)) < 1e-9   # |T(fn)| = sqrt(1 + Q^2)
    assert np.allclose(np.abs(H), sdof_T(f, 1000.0, 10.0))
    # Miles' equation is the area under |T|^2 times a flat input: integral of |T|^2 df = (pi/2) fn Q (1 + 1/Q^2)
    fn, Q = 800.0, 20.0
    ff = np.linspace(0, 400 * fn, 4_000_001)
    area = np.trapezoid(sdof_T(ff, fn, Q) ** 2, ff)
    assert abs(area / (np.pi / 2 * fn * Q * (1 + 1 / Q ** 2)) - 1) < 0.01
    # and the time-domain filter delivers that variance for a white input of P0 g^2/Hz (band-limited at fs/2)
    fs, P0 = 8000, 0.01
    x = np.random.default_rng(4).standard_normal(200 * fs) * np.sqrt(P0 * fs / 2)
    y = apply_frf(x, fs, lambda f: sdof_transmissibility(f, fn, Q))
    fb = np.linspace(0, fs / 2, 400_001)
    assert abs(y.std() / np.sqrt(P0 * np.trapezoid(sdof_T(fb, fn, Q) ** 2, fb)) - 1) < 0.02


def test_square_law_rectification():
    # y = u + K2 u^2 : mean shift = K2 * var(u) for zero-mean Gaussian u
    u = np.random.default_rng(5).standard_normal(2_000_000) * 6.0
    K2 = 20e-6
    shift = np.mean(u + K2 * u ** 2) - np.mean(u)
    assert abs(shift / (K2 * 36.0) - 1) < 0.01
