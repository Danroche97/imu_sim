"""Sensor error models. All stochastic generators are stateful so a long run can be
produced chunk-by-chunk with identical statistics to a single pass.

Stochastic terms follow IEEE Std 952 / 1293 Allan-variance conventions:
    white noise      N  : sigma_A(tau) = N / sqrt(tau)
    bias instability B  : flicker, one-sided PSD B^2/(2*pi*f); Allan floor = 0.664 B
    rate random walk K  : sigma_A(tau) = K * sqrt(tau/3)
"""
import numpy as np
from scipy.signal import lfilter

FLICKER_FLOOR_FACTOR = np.sqrt(2 * np.log(2) / np.pi)  # 0.6643


class WhiteNoise:
    def __init__(self, N, fs, rng):
        self.sigma = np.asarray(N, float) * np.sqrt(fs)
        self.rng = rng

    def __call__(self, n):
        return self.rng.standard_normal((n, self.sigma.size)) * self.sigma


class RandomWalk:
    def __init__(self, K, fs, rng):
        self.sigma = np.asarray(K, float) / np.sqrt(fs)
        self.state = np.zeros(self.sigma.size)
        self.rng = rng

    def __call__(self, n):
        x = np.cumsum(self.rng.standard_normal((n, self.sigma.size)) * self.sigma, axis=0)
        x += self.state
        self.state = x[-1].copy()
        return x


class FlickerNoise:
    """1/f noise approximated by a bank of log-spaced first-order Gauss-Markov processes.

    With correlation times tau_k spaced by ratio r (Delta = ln r) and equal variances s^2,
    the ONE-sided PSD sum_k 4 s^2 tau_k / (1 + (2 pi f tau_k)^2) ~= s^2 / (Delta f).
    IEEE 952 defines flicker by the TWO-sided PSD B^2/(2 pi f), i.e. one-sided B^2/(pi f),
    giving s^2 = B^2 Delta / pi and an Allan floor of 0.664 B (verified numerically).
    Valid for 1/(2 pi tau_max) << f << 1/(2 pi tau_min).
    """

    def __init__(self, B, fs, rng, tau_min=0.3, tau_max=1e5, per_decade=3):
        B = np.asarray(B, float)
        nk = int(np.ceil(np.log10(tau_max / tau_min) * per_decade)) + 1
        self.taus = np.logspace(np.log10(tau_min), np.log10(tau_max), nk)
        delta = np.log(self.taus[1] / self.taus[0])
        s = B * np.sqrt(delta / np.pi)                    # per-process std, per channel
        self.phi = np.exp(-1.0 / (fs * self.taus))              # (K,)
        self.q = s[None, :] * np.sqrt(1 - self.phi**2)[:, None]  # (K, nch) drive std
        x0 = rng.standard_normal((nk, B.size)) * s               # stationary start
        self.zi = self.phi[:, None] * x0                          # lfilter state
        self.rng = rng

    def __call__(self, n):
        out = np.zeros((n, self.q.shape[1]))
        for k, phi in enumerate(self.phi):
            if not np.any(self.q[k]):
                continue
            w = self.rng.standard_normal((n, self.q.shape[1])) * self.q[k]
            y, zf = lfilter([1.0], [1.0, -phi], w, axis=0, zi=self.zi[k][None, :])
            self.zi[k] = zf[0]
            out += y
        return out


class TriadStochastic:
    """White + flicker + random walk for a 3-axis sensor (SI units)."""

    def __init__(self, N, B, K, fs, rng, flicker_tau_max=1e5):
        self.white = WhiteNoise(N, fs, rng)
        self.flicker = FlickerNoise(B, fs, rng, tau_max=flicker_tau_max)
        self.rw = RandomWalk(K, fs, rng)

    def __call__(self, n):
        return self.white(n) + self.flicker(n) + self.rw(n)


class TriadDeterministic:
    """meas = (I + S + M) @ true + bias + tc * (T - T_ref) [+ G @ accel for gyros]

    S: diag scale-factor error, M: off-diagonal misalignment/non-orthogonality,
    tc: per-axis bias temperature coefficient, G: g-sensitivity matrix.
    """

    def __init__(self, bias, scale_factor=(0, 0, 0), misalignment=None, temp_coeff=(0, 0, 0),
                 t_ref=25.0, g_sens=None):
        self.bias = np.asarray(bias, float)
        M = np.zeros((3, 3)) if misalignment is None else np.asarray(misalignment, float)
        self.A = np.eye(3) + np.diag(scale_factor) + M
        self.tc = np.asarray(temp_coeff, float)
        self.t_ref = t_ref
        self.G = None if g_sens is None else np.asarray(g_sens, float)

    def __call__(self, true, temp, accel_true=None):
        out = true @ self.A.T + self.bias + self.tc * (temp - self.t_ref)
        if self.G is not None and accel_true is not None:
            out += accel_true @ self.G.T
        return out
