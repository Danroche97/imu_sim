"""Overlapping Allan deviation and IEEE-952 noise-term fitting."""
import numpy as np
from scipy.optimize import nnls

FLICKER = 2 * np.log(2) / np.pi  # sigma^2 floor = FLICKER * B^2


def tau_grid(n, fs, per_decade=12, max_frac=0.2):
    m = np.unique(np.round(np.logspace(0, np.log10(n * max_frac), int(np.log10(n * max_frac) * per_decade) + 1)).astype(int))
    return m, m / fs


def oadev(x, fs, m=None):
    """Overlapping Allan deviation of rate samples x (1-D). Returns tau, adev, n_terms."""
    x = np.asarray(x, float)
    n = x.size
    if m is None:
        m, _ = tau_grid(n, fs)
    # theta = [0, cumsum(x - mean)] / fs, built in place (one record-length array, not three)
    theta = np.empty(n + 1)
    theta[0] = 0.0
    theta[1:] = x
    theta[1:] -= x.mean()
    np.cumsum(theta, out=theta)
    theta /= fs
    tau = m / fs
    adev = np.empty(m.size)
    nterm = n + 1 - 2 * m
    for j, mj in enumerate(m):
        d = theta[2 * mj:] - 2 * theta[mj:-mj] + theta[:-2 * mj]
        adev[j] = np.sqrt((d @ d) / d.size / (2 * tau[j] ** 2))   # dot: no n-length temporary
    return tau, adev, nterm


def fit_noise(tau, adev, nterm):
    """Weighted NNLS fit of sigma^2 = N^2/tau + 0.4413 B^2 + K^2 tau/3.
    Returns dict N, B, K (same units as input rate, per sqrt(s) where applicable)."""
    A = np.column_stack([1 / tau, np.full_like(tau, FLICKER), tau / 3])
    # relative-error weighting; down-weight long-tau points with few independent samples
    w = 1 / adev**2 * np.sqrt(np.clip(nterm / (tau / tau[0]), 1, None))
    w /= w.max()
    coef, _ = nnls(A * w[:, None], adev**2 * w)
    N2, B2, K2 = coef
    return {"N": np.sqrt(N2), "B": np.sqrt(B2), "K": np.sqrt(K2)}


def model_adev(tau, N, B, K):
    return np.sqrt(N**2 / tau + FLICKER * B**2 + K**2 * tau / 3)
