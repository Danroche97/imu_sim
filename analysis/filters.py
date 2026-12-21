"""Smoothing, decimation-for-display and spectral helpers."""
import numpy as np
from scipy.signal import welch


def boxcar(x, m):
    """Centred-length moving mean over m samples ('valid' part, length n-m+1), via cumulative sum."""
    c = np.concatenate([[0.0], np.cumsum(x, dtype=np.float64)])
    return (c[m:] - c[:-m]) / m


def triangular_ma(x, fs, span_s):
    """Triangular moving average with total span `span_s` = boxcar(M) applied twice, M = span/2.

    Returns (y, offset): y[k] is centred on input sample k + offset. Non-causal (post-processing).
    Frequency response: sinc^2(f * span/2); first null at 2/span, sidelobes -26.5 dB
    (a single boxcar of the same span: sinc, first null 1/span, sidelobes -13.3 dB).
    """
    m = max(1, int(round(span_s * fs / 2)))
    x = np.asarray(x, np.float64)
    mu = x.mean()
    y = boxcar(boxcar(x - mu, m), m) + mu
    return y, m - 1


def envelope(x, nbins):
    """Min/max per bin for drawing a long record faithfully at screen resolution."""
    n = (len(x) // nbins) * nbins
    r = np.asarray(x[:n], np.float64).reshape(nbins, -1)
    return r.min(1), r.max(1), r.shape[1]


def block_mean(x, nb):
    n = (len(x) // nb) * nb
    return np.asarray(x[:n], np.float64).reshape(-1, nb).mean(1)


def _welch_blocked(x, fs, nperseg, block=32):
    """Same result as welch(x - mean, nperseg, 50 % overlap), but averages `block` segments at a
    time so memory stays bounded for multi-day records (scipy transforms all segments at once)."""
    step = nperseg // 2
    nseg = (len(x) - nperseg) // step + 1
    mu = x.mean()
    acc, f = 0.0, None
    for k0 in range(0, nseg, block):
        k1 = min(nseg, k0 + block)
        sub = x[k0 * step:(k1 - 1) * step + nperseg] - mu
        f, P = welch(sub, fs=fs, nperseg=nperseg, noverlap=step, detrend=False)
        acc = acc + P * (k1 - k0)
    return f, acc / nseg


def psd_logbinned(x, fs, nperseg=2**20, per_decade=25):
    """One-sided Welch PSD (Hann, 50 % overlap), then averaged into log-spaced frequency bins.

    Long segments resolve the low-frequency (flicker / random-walk) region; log-binning keeps
    the high-frequency end readable without changing the level (bins average the PSD).
    """
    x = np.asarray(x, np.float64)
    nperseg = min(nperseg, 2 ** int(np.floor(np.log2(len(x) / 8))))
    f, P = _welch_blocked(x, fs, nperseg)
    f, P = f[1:-1], P[1:-1]                      # drop DC and the (un-doubled) Nyquist bin
    edges = np.logspace(np.log10(f[0]), np.log10(f[-1]), int(np.log10(f[-1] / f[0]) * per_decade) + 2)
    idx = np.digitize(f, edges)
    fb, Pb = [], []
    for k in np.unique(idx):
        s = idx == k
        fb.append(np.exp(np.log(f[s]).mean()))
        Pb.append(P[s].mean())
    return np.array(fb), np.array(Pb), fs / nperseg


def model_asd_one_sided(f, N, B, K):
    """One-sided ASD of white + flicker + random walk with IEEE (two-sided) coefficients."""
    return np.sqrt(2 * (N**2 + B**2 / (2 * np.pi * f) + K**2 / (2 * np.pi * f) ** 2))
