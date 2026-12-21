"""Build the static demo site in site/ from a simulated dataset and the docs.

    python tools/build_site.py data/noise_test_6h data/noise_test_72h   # export datasets + rebuild
    python tools/build_site.py --skip-data                              # pages / icons / index only

Produces (all committed, so GitHub Pages only has to serve files):
  site/data/<scenario>.json compact, display-ready results (health, raw rates, PSD, ADEV, fit table)
  site/data/index.json      the datasets the app can switch between (every site/data/*.json present)
  site/learn/*.html         the noise-test guide and MEMS gyro primer, math pre-rendered with KaTeX
  site/icons/*.png          app icons for "Add to Home Screen"
  site/sw.js                cache version stamped from the content hash
"""
import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from analysis import health                                       # noqa: E402
from analysis.allan import FLICKER, fit_noise, model_adev, oadev  # noqa: E402
from analysis.common import AX, D2R, DPH, UG, Dataset             # noqa: E402
from analysis.filters import envelope, model_asd_one_sided, psd_logbinned, triangular_ma  # noqa: E402

SITE = ROOT / "site"
DISP = {"gyro": (1 / DPH, "deg/h"), "accel": (1e3 / 9.80665, "mg")}


def r(x, sig=5):
    """Round to `sig` significant digits for a compact JSON."""
    a = np.asarray(x, float)
    out = []
    for v in a.ravel():
        if not np.isfinite(v):
            out.append(None)
        else:
            out.append(float(f"{v:.{sig}g}"))
    return out


def dec(x, n):
    x = np.asarray(x)
    step = max(1, len(x) // n)
    return x[::step]


def export(ds, tma_s=60.0, nb=1200):
    t0 = time.time()
    out = {"meta": {
        "scenario": ds.meta["scenario"], "description": ds.meta["description"],
        "duration_s": ds.meta["duration_s"], "fs": ds.fs, "site": ds.meta["site"],
        "table": ds.meta["table"], "gyro": ds.meta.get("gyro", {}),
        "labels": ds.labels, "built_utc": time.strftime("%Y-%m-%d", time.gmtime()),
    }}

    # ---- health
    h = health.run(ds)
    plt.close(h["figure"])
    S = h["series"]
    th = S["th"] / 3600
    k = max(1, len(th) // 1500)
    out["health"] = {
        "checks": h["checks"], "t_stable_s": h["t_stable_s"], "rate_limit": health.THERMAL_RATE_LIMIT_C_PER_MIN,
        "temps": {"t": r(th[::k]),
                  **{f"gyro {ds.labels['gyro'][i]}": r(S["temps_gyro"][::k, i], 6) for i in range(3)},
                  **{f"accel {AX[i]}": r(S["temps_accel"][::k, i], 6) for i in range(3)},
                  "board": r(S["temp_board"][::k], 6)},
        "env": {"t": r(dec(S["t_tr"], 1500) / 3600), "chamber": r(dec(S["chamber"], 1500), 6),
                "ambient": r(dec(S["ambient"], 1500), 6)},
        "rates": {"t": r(th[::k]), **{f"gyro {ds.labels['gyro'][i]}": r(S["rates"][::k, i], 3) for i in range(3)},
                  **{f"accel {AX[i]}": r(S["rates"][::k, 3 + i], 3) for i in range(3)}},
    }
    lo, hi, _ = envelope(S["supply"], nb)
    y, off = triangular_ma(S["supply"], ds.fs_hk, 60.0)
    out["health"]["supply"] = {"t": r((np.arange(nb) + 0.5) * S["th"][-1] / nb / 3600), "lo": r(lo, 6), "hi": r(hi, 6),
                               "tma": r(np.interp((np.arange(nb) + 0.5) * len(S["supply"]) / nb, np.arange(len(y)) + off, y), 6)}
    y, off = triangular_ma(S["wnorm"], 0.1, 600.0)
    out["health"]["norms"] = {"t": r(S["tb"] / 3600), "fnorm_minus_g_ug": r(S["fnorm_minus_g"] / UG, 4),
                              "wnorm_dph": r(S["wnorm"] / DPH, 4),
                              "wnorm_tma_dph": r(np.concatenate([np.full(off, np.nan), y, np.full(len(S["wnorm"]) - off - len(y), np.nan)]) / DPH, 4),
                              "earth_rate_dph": 7.2921150e-5 / DPH}
    T = len(S["dt_ms"]) / ds.fs
    tbin = r((np.arange(nb) + 0.5) * T / nb / 3600)
    dlo, dhi, _ = envelope(S["dt_ms"], nb)
    _, st_hi, _ = envelope(S["status_nonzero"].astype(float), nb)
    eo_lo, eo_hi, _ = envelope(S["enc_outer"], nb)
    ei_lo, ei_hi, _ = envelope(S["enc_inner"], nb)
    ttr = r((np.arange(nb) + 0.5) * S["t_tr"][-1] / nb / 3600)
    _, tn_hi, _ = envelope(S["table_not_inpos"].astype(float), nb)
    out["health"]["timing"] = {"t": tbin, "dt_lo": r(dlo, 7), "dt_hi": r(dhi, 7), "nominal_ms": 1000 / ds.fs,
                               "status": r(st_hi), "table_t": ttr, "table_not_inpos": r(tn_hi)}
    out["health"]["encoder"] = {"t": ttr, "outer_lo": r(eo_lo, 3), "outer_hi": r(eo_hi, 3),
                                "inner_lo": r(ei_lo, 3), "inner_hi": r(ei_hi, 3)}
    print(f"  health {time.time() - t0:.0f} s")
    del h, S                       # drop record-length health arrays before the per-channel work

    # ---- raw rates, PSD, ADEV, fit
    exp = ds.expected()
    n = len(ds.imu)
    zoom0, zn = int(3 * 3600 * ds.fs), int(2 * ds.fs)
    raw, psd, adev, table = [], [], [], []
    truth_eng = None
    if ds.key:
        s = ds.key["scenario"]
        truth_eng = {"gyro": dict(bias=s["gyro"]["bias_deg_per_hr"], N=s["gyro"]["arw_deg_per_rt_hr"],
                                  B=s["gyro"]["bias_inst_deg_per_hr"], K=s["gyro"]["rrw_deg_per_hr_per_rt_hr"]),
                     "accel": dict(bias=s["accel"]["bias_ug"], N=s["accel"]["vrw_m_per_s_per_rt_hr"],
                                   B=s["accel"]["bias_inst_ug"], K=s["accel"]["rrw_ug_per_rt_hr"])}
    conv = {"gyro": dict(bias=(1 / DPH, "deg/h"), N=(60 / D2R, "deg/√h"), B=(1 / DPH, "deg/h"), K=(60 / DPH, "deg/h/√h")),
            "accel": dict(bias=(1 / UG, "µg"), N=(60, "m/s/√h"), B=(1 / UG, "µg"), K=(60 / UG, "µg/√h"))}
    names = {"bias": "Mean residual (bias + misalignment)", "N": "White noise (ARW / VRW)",
             "B": "Bias instability (Allan floor)", "K": "Rate random walk"}
    for sensor in ("gyro", "accel"):
        sc, unit = DISP[sensor]
        for i in range(3):
            cid, lab = f"{sensor}_{AX[i]}", ds.labels[sensor][i]
            x = np.asarray(ds.imu[sensor][:, i], np.float64)
            lo, hi, per = envelope(x, nb)
            # Display TMA from 1 s block means: the same boxcar-twice filter at 1 s steps, which is far
            # finer than a display bin and avoids several record-length temporaries (2 GB each at 72 h).
            bs = int(ds.fs)
            nb1 = len(x) // bs
            y, off = triangular_ma(x[:nb1 * bs].reshape(nb1, bs).mean(1), 1.0, tma_s)
            centers = (np.arange(nb) + 0.5) * per                      # sample index of each display bin
            tma_c = np.interp(centers / ds.fs, np.arange(len(y)) + off + 0.5, y, left=np.nan, right=np.nan)
            # 2 s close-up: full-rate TMA on a local slice
            zt = np.arange(zn) / ds.fs
            zr = x[zoom0:zoom0 + zn]
            pad = int(tma_s * ds.fs)
            ys, offs = triangular_ma(x[zoom0 - pad: zoom0 + zn + pad], ds.fs, tma_s)
            ztma = ys[pad - offs: pad - offs + zn]
            zs = 2  # every 2nd sample (500 per second) keeps the zoom panel light
            raw.append({"id": cid, "sensor": sensor, "label": lab, "unit": unit, "t": r(centers / ds.fs / 3600),
                        "lo": r(lo * sc), "hi": r(hi * sc), "tma": r(tma_c * sc, 6),
                        "zoom_at_h": zoom0 / ds.fs / 3600, "zt": r(zt[::zs]), "zraw": r(zr[::zs] * sc), "ztma": r(ztma[::zs] * sc, 6),
                        "raw_std": float(x.std() * sc), "tma_std": float(np.nanstd(y) * sc)})
            # PSD
            pscale, punit = (1 / DPH, "(deg/h)/√Hz") if sensor == "gyro" else (1 / UG, "µg/√Hz")
            f, P, res = psd_logbinned(x, ds.fs)
            kk = ds.key_si(sensor, i)
            psd.append({"id": cid, "sensor": sensor, "label": lab, "unit": punit, "f": r(f), "asd": r(np.sqrt(P) * pscale),
                        "model": r(model_asd_one_sided(f, *kk) * pscale) if kk else None, "res_hz": res})
            # ADEV + fit
            tau, ad, nt = oadev(x, ds.fs)
            fit = fit_noise(tau, ad, nt)
            ascale, aunit = (1 / DPH, "deg/h") if sensor == "gyro" else (1 / UG, "µg")
            adev.append({"id": cid, "sensor": sensor, "label": lab, "unit": aunit, "tau": r(tau), "adev": r(ad * ascale),
                         "model": r(model_adev(tau, *kk) * ascale) if kk else None,
                         "fit": r(model_adev(tau, fit["N"], fit["B"], fit["K"]) * ascale)})
            est = {"bias": x.mean() - exp[sensor][i], "N": fit["N"], "B": fit["B"] * np.sqrt(FLICKER), "K": fit["K"]}
            for term in ("bias", "N", "B", "K"):
                c, u = conv[sensor][term]
                tv = truth_eng[sensor][term][i] if truth_eng else None
                e = est[term] * c
                table.append({"sensor": sensor, "label": lab, "type": ds.gyro_types.get(AX[i], "") if sensor == "gyro" else "",
                              "term": term, "name": names[term], "unit": u, "estimate": float(f"{e:.4g}"),
                              "truth": tv, "err_pct": (100 * (e - tv) / tv) if tv else None})
            print(f"  {cid} {time.time() - t0:.0f} s")
    out.update(raw={"tma_s": tma_s, "channels": raw}, psd={"channels": psd}, adev={"channels": adev}, results=table)
    return out


# ---------------------------------------------------------------- learn pages
LEARN_TEMPLATE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>{title} · IMU Noise Lab</title>
<meta name="theme-color" content="#1d4f91">
<link rel="manifest" href="../manifest.webmanifest">
<link rel="apple-touch-icon" href="../icons/apple-touch-icon.png">
<link rel="stylesheet" href="../vendor/katex/katex.min.css">
<link rel="stylesheet" href="../app.css">
</head>
<body class="doc">
<header class="topbar"><a class="back" href="../index.html#learn">‹ Learn</a><span class="topbar-title">{title}</span></header>
<main class="prose">
{body}
</main>
<footer class="foot">Educational material for a simulated IMU noise test. Source: <a href="https://github.com/Danroche97/imu_sim">github.com/Danroche97/imu_sim</a></footer>
<script>if ("serviceWorker" in navigator) navigator.serviceWorker.register("../sw.js");</script>
</body>
</html>
"""


def build_learn():
    import markdown
    from pymdownx import arithmatex, slugs
    learn = SITE / "learn"
    learn.mkdir(parents=True, exist_ok=True)
    if (learn / "figures").exists():
        shutil.rmtree(learn / "figures")
    shutil.copytree(ROOT / "docs" / "figures", learn / "figures", ignore=shutil.ignore_patterns("*.py"))
    pages = []
    for name in ("noise_test_guide", "mems_gyro_primer"):
        src = (ROOT / "docs" / f"{name}.md").read_text()
        src = re.sub(r"\(([a-z_]+)\.md(#[^)]*)?\)", lambda m: f"({m.group(1)}.html{m.group(2) or ''})", src)
        md = markdown.Markdown(extensions=[
            "tables", "toc", "pymdownx.arithmatex", "pymdownx.superfences", "pymdownx.tasklist", "pymdownx.betterem"],
            extension_configs={
                "toc": {"slugify": slugs.slugify(case="lower", percent_encode=False)},
                "pymdownx.arithmatex": {"generic": True},
                "pymdownx.superfences": {"custom_fences": [
                    {"name": "math", "class": "arithmatex", "format": arithmatex.arithmatex_fenced_format(which="generic")}]},
            })
        body = md.convert(src)
        body = body.replace("<table>", '<div class="table-wrap"><table>').replace("</table>", "</table></div>")
        title = re.search(r"^# (.+)$", src, re.M).group(1)
        (learn / f"{name}.html").write_text(LEARN_TEMPLATE.format(title=title, body=body))
        pages.append(str(learn / f"{name}.html"))
    subprocess.run(["node", str(ROOT / "tools" / "render_math.mjs"), *pages], check=True, cwd=ROOT / "tools")


# ---------------------------------------------------------------- icons
def build_icons():
    icons = SITE / "icons"
    icons.mkdir(parents=True, exist_ok=True)
    for size, name, pad in ((512, "icon-512.png", 0.0), (192, "icon-192.png", 0.0),
                            (180, "apple-touch-icon.png", 0.0), (512, "icon-maskable-512.png", 0.12)):
        fig = plt.figure(figsize=(1, 1), dpi=size)
        ax = fig.add_axes([0, 0, 1, 1])
        ax.set_xlim(0, 1); ax.set_ylim(0, 1); ax.axis("off")
        ax.add_patch(plt.Rectangle((0, 0), 1, 1, color="#1d4f91"))
        s = 1 - 2 * pad
        tau = np.logspace(-3, 4, 200)
        y = np.log10(np.sqrt(1 / tau + 0.4 + tau / 3000))
        xs = pad + s * (0.14 + 0.72 * (np.log10(tau) + 3) / 7)
        ys = pad + s * (0.30 + 0.45 * (y - y.min()) / (y.max() - y.min()))
        ax.plot(xs, ys, color="white", lw=size / 40, solid_capstyle="round")
        ax.plot([pad + s * 0.14, pad + s * 0.86], [pad + s * 0.2] * 2, color="#9cc3f0", lw=size / 110, solid_capstyle="round")
        ax.plot([pad + s * 0.14] * 2, [pad + s * 0.2, pad + s * 0.82], color="#9cc3f0", lw=size / 110, solid_capstyle="round")
        fig.savefig(icons / name, dpi=size)
        plt.close(fig)


def build_index():
    """List every exported dataset for the app's run-length switch; the longest is the default."""
    sets = []
    for p in sorted((SITE / "data").glob("*.json")):
        if p.name == "index.json":
            continue
        m = json.loads(p.read_text())["meta"]
        hrs = m["duration_s"] / 3600
        sets.append({"id": m["scenario"], "file": p.name, "label": f"{hrs:g} h", "duration_s": m["duration_s"],
                     "title": f"{hrs:g}-hour static noise test"})
    sets.sort(key=lambda s: s["duration_s"])
    (SITE / "data" / "index.json").write_text(json.dumps(
        {"datasets": sets, "default": sets[-1]["id"] if sets else None}, indent=1))
    print("datasets:", ", ".join(s["label"] for s in sets))


def stamp_sw():
    h = hashlib.sha256()
    for p in sorted(SITE.rglob("*")):
        if p.is_file() and p.name != "sw.js":
            h.update(p.read_bytes())
    sw = SITE / "sw.js"
    sw.write_text(re.sub(r'const VERSION = "[^"]*";', f'const VERSION = "{h.hexdigest()[:12]}";', sw.read_text()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("datasets", type=Path, nargs="*", help="dataset folders to export (others already in site/data are kept)")
    ap.add_argument("--skip-data", action="store_true", help="only rebuild learn pages / icons / index")
    a = ap.parse_args()
    (SITE / "data").mkdir(parents=True, exist_ok=True)
    if not a.skip_data:
        for d in a.datasets:
            res = export(Dataset(d))
            out = SITE / "data" / f"{res['meta']['scenario']}.json"
            out.write_text(json.dumps(res, separators=(",", ":"), allow_nan=False))
            print(f"{out.name} {out.stat().st_size / 1e3:.0f} kB")
    build_index()
    build_learn()
    build_icons()
    stamp_sw()
    print("site built ->", SITE)


if __name__ == "__main__":
    main()
