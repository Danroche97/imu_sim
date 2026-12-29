# imu_sim: gyroscope and accelerometer test simulation and analysis

This project simulates IMU lab tests and analyzes the results:
- a 3-axis gyro and 3-axis accelerometer sampled at **1000 Hz**, written to packed binary files
- **rate-table truth** from a **2-axis** table, at a lower rate (100 Hz)
- **per-sensor temperatures** and housekeeping data (10 Hz)
- an **answer key** that holds every injected error, so an analysis can be scored against it

**Demo app:** https://danroche97.github.io/imu_sim/ is a static viewer for the test results and guides. It installs to a phone's Home Screen and works offline. A switch at the top picks the dataset: the 6 h and 72 h noise tests, the random vibration test, the thermal step test, or the thermal ramp test. It's built from `site/` by `python tools/build_site.py data/noise_test_6h data/noise_test_72h data/vibe_navmat data/thermal_cal data/thermal_check data/thermal_ramp` (needs `npm install` in `tools/` for KaTeX) and served by GitHub Pages from the `main` branch (the root `index.html` redirects to `site/`).

Errors are added through a scenario JSON file, one term at a time. The first scenario is a 6-hour static noise test. The second is the same test run for 72 h, to show what record length buys (guide §5.4). The third is a random vibration test on a shaker (NAVMAT P-9492, 6.06 grms, one run per axis).

```
pip install -r requirements.txt
python -m imusim.generate scenarios/noise_test_6h.json -o data/noise_test_6h   # ~1 min, ~1 GB
python -m imusim.generate scenarios/noise_test_72h.json -o data/noise_test_72h # ~18 min, ~10 GB
python -m analysis.noise_report data/noise_test_6h                              # ~2 min -> report.txt, health/raw_rates/psd/adev.png
python -m imusim.vibe scenarios/vibe_navmat.json -o data/vibe_navmat           # ~40 s, ~1.2 GB
python -m analysis.vibe data/vibe_navmat                                        # ~30 s -> report.txt, vibe_input/response/rectification/checks.png
python -m imusim.thermal_test scenarios/thermal_steps.json --run cal -o data/thermal_cal       # ~5 min, ~2.6 GB
python -m imusim.thermal_test scenarios/thermal_steps.json --run check -o data/thermal_check   # ~3 min, ~1.7 GB
python -m analysis.thermal cal data/thermal_cal                                 # -> coefficients.json, report, thermal_cal_*.png
python -m analysis.thermal check data/thermal_check --coeffs data/thermal_cal/coefficients.json   # -> thermal_check*.png
python -m imusim.thermal_test scenarios/thermal_steps.json --run ramp -o data/thermal_ramp      # ~2 min, ~1.2 GB
python -m analysis.thermal_ramp data/thermal_ramp --step-coeffs data/thermal_cal/coefficients.json --check data/thermal_check   # -> thermal_ramp_*.png
python -m pytest -q tests
```

## Layout
| Path | What |
|---|---|
| `imusim/formats.py` | Binary record layouts, JSON sidecars, `read()` (memory-mapped) |
| `imusim/frames.py` | NED site model, gravity, Earth rate, 2-axis table kinematics, ideal IMU output |
| `imusim/errors.py` | White noise, flicker (bias instability), rate random walk, and deterministic terms (bias, scale factor, misalignment, temperature coefficient, g-sensitivity) |
| `imusim/thermal.py` | Chamber temperature plus IMU self-heating warm-up for each sensor die |
| `imusim/generate.py` | Turns a scenario into the dataset |
| `analysis/allan.py` | Overlapping Allan deviation and IEEE-952 N/B/K fit |
| `analysis/noise_report.py` | Runs the whole analysis: health checks, raw rates, PSD, ADEV, N/B/K fit, scoring against the answer key |
| `analysis/health.py` | Downlink-frame sanity checks (counters, timing, status, temperatures, supply, \|f\| = g, \|ω\| ≈ Earth rate, table) |
| `analysis/plots.py`, `analysis/filters.py` | Raw-rate/TMA, PSD and ADEV plots; triangular moving average, log-binned Welch PSD |
| `imusim/vibe.py` | Random vibration: profile math (breakpoints, dB/oct, exact grms), Gaussian drive synthesis, fixture SDOF, IMU vibration model (K2, g and g² sensitivity, output filter, range), per-axis runs |
| `analysis/vibe.py`, `analysis/vibe_plots.py` | Vibe analysis: input PSD vs tolerance, PDF/kurtosis, fixture H1 and SDOF fit, rectification fits, IMU PSD/ASD, accel FRF and delay, pre/post shift with its noise floor, checks |
| `imusim/thermal_test.py` | Thermal step and ramp tests: chamber profile and table schedule, die lag and self-heating, `ThermalSensor` (cubic bias, quadratic SF, misalignment, dT/dt, hysteresis, turn-on), cal and check runs |
| `analysis/thermal_ramp.py`, `analysis/thermal_ramp_plots.py` | Thermal ramp analysis: one global regression over 60 s static windows (bias cubic, accel SF and misalignment, dT/dt, hysteresis, drift), wander Monte Carlo, comparison with the step cal and on the check run |
| `analysis/thermal.py`, `analysis/thermal_plots.py` | Thermal analysis: per-plateau b and K regression, polynomial fits vs die temperature, hysteresis, dT/dt, `coefficients.json`, compensation, check run with noise-floor Monte Carlo |
| `scenarios/*.json` | Test definitions |
| `docs/noise_test_guide.md` | **Start here:** the noise-test procedure, Allan variance math, units, naming conventions, MEMS IPG/OPG notes, references |
| `docs/random_vibe_guide.md` | The random vibration test: profiles and grms math, Gaussian statistics, tolerances and DOF, fixture transmissibility and Miles' equation, VRE and g² sensitivity, aliasing, standards |
| `docs/thermal_test_guide.md` | The thermal step test: error model, range and step plan, soak criteria, plateau regression, temperature fits, hysteresis, dT/dt, compensation, check run, standards |
| `docs/mems_gyro_primer.md` | How the MEMS gyros work: input/drive/output axes, the proof mass, equations of motion, readout, error sources, IPG vs. OPG |
| `site/`, `tools/build_site.py` | Demo PWA (uPlot charts, offline service worker); the builder exports `site/data/<scenario>.json`, renders the guides to HTML with KaTeX, and makes the icons |
| `docs/cots_imu.md` | Notes on building a real IMU from COTS parts to check this analysis against |

## Dataset contents (`data/<scenario>/`)
| File | Rate | Record | Contents |
|---|---|---|---|
| `imu.bin` | 1000 Hz | 40 B | `t_ns u64, seq u32, status u32, gyro f32[3] rad/s, accel f32[3] m/s²` (IMU case frame B) |
| `imu_hk.bin` | 10 Hz | 48 B | `t_ns, seq, status, temp_gyro f32[3], temp_accel f32[3], temp_board f32, supply_v f32` |
| `table_truth.bin` | 100 Hz | 80 B | `t_ns, seq, status, outer/inner pos f64 deg, outer/inner rate f64 deg/s, outer/inner cmd f64 deg, chamber_temp f32, ambient_temp f32` |
| `*.bin.json` | n/a | n/a | Sidecar listing every field's offset, type, shape and units |
| `test_meta.json` | n/a | n/a | What a lab analyst would know: site, table geometry, nominal mounting |
| `answer_key.json` | n/a | n/a | **Hidden truth:** the full scenario, true mounting matrix (with fixture misalignment), and SI noise parameters |

All binary data is little-endian with no padding and no header. All streams share one clock (`t_ns` since IMU power-on).
- Python: `imusim.formats.read(path)`
- MATLAB: `fread` using the offsets in the sidecar
- C: a `#pragma pack(1)` struct

## Frames (needed to compare table truth with the IMU)
- **L**: local NED frame at the site.
- **O**: outer gimbal. The outer axis is **horizontal**, along O-x, which points at `zero_heading_deg` (measured clockwise from North).
- **P**: platen. The inner axis is the platen normal (P-z = O-z). It is vertical at outer angle 0 and tips with the outer gimbal, so every IMU case axis can be brought onto gravity in one mounting.
- **B**: IMU case frame.

Each matrix C_XY converts a vector from frame Y into frame X:
- `C_LP = Rz(zero_heading) · Rx(outer) · Rz(inner)`
- At outer = inner = 0 this equals the older vertical-outer geometry (`Rz(zero_heading + outer) · Rx(inner)`, still available as `TwoAxisTable(..., outer_axis="vertical")` or `"geometry": "outer_vertical"`). The noise tests park there, so their data are the same on either table.
- `C_PB` = nominal mounting (in `test_meta.json`) × a small unknown fixture misalignment

Expected IMU output:
- `ω_B = C_BP (ω_table,P + C_PL ω_ie,L)`
- `f_B = C_BP C_PL [0, 0, −g]`

The analyst knows only the *nominal* `C_PB`. Estimating the true matrix is part of the job, and it needs a multi-position test.

## Scenario 1: `noise_test_6h` (results)
Test setup:
- The IMU is a MEMS unit. Its gyro triad is three separate single-axis chips, all mounted flat: two in-plane gyros of the same design (X, Y: input axis in the chip plane, one chip rotated 90°) and one out-of-plane gyro of a separate design (Z: input axis normal to the chip). Each chip has independent noise and its own temperature reading. The report labels each axis with its type.
- The table is parked at outer 0°, inner 0° for 6 h.
- The chamber is at 25 °C with ±0.05 °C cycling. The IMU dies warm by about 8 °C during the first hour.
- Active errors: white noise, bias instability, rate random walk and turn-on bias only. All other error terms are present in the scenario but set to 0.

| | White noise (N) | Bias instability floor (B) | RRW (K) |
|---|---|---|---|
| Gyro, estimate vs. truth | within 0.1 % | within 9 % | poor (−100 … +33 %) |
| Accel, estimate vs. truth | within 0.1 % | within 6 % | poor (−80 … −47 %) |

What these results mean:
- **RRW is not observable** in 6 h with these sensor grades. It only rises above the flicker floor at τ ≳ 1 h, where the record has few independent samples. To measure K, run 24–72 h or use a grade with a larger K.
- **The single-position "bias" is not the sensor bias.**
  - Horizontal accelerometer axes absorb fixture misalignment × g. A 0.5 mrad tilt gives about 500 µg, which is why the X estimate is 660 µg against a true bias of 150 µg.
  - The mean gyro output also wanders by several deg/h over 6 h because of RRW and flicker.
  - Separating bias from misalignment needs the multi-position test in the roadmap.

## Scenario 2: `noise_test_72h` (results)
The same sensor and setup, run for 72 h. The flicker model's slowest process is raised to 10⁶ s (`noise_model.flicker_tau_max_s`) so the bias-instability floor holds out to the longest τ.

| | White noise (N) | Bias instability floor (B) | RRW (K) |
|---|---|---|---|
| Gyro, estimate vs. truth | within 0.1 % | within 1 % | X +4 %, Y −10 %, Z −30 % |
| Accel, estimate vs. truth | within 0.1 % | within 7 % | X −7 %, Y −8 %, Z +26 % |

- **RRW becomes observable.** Four of six channels land within ±10 %. Gyro Z and accel Z have the longest τ_K and would need ~110 h for ±10 % (guide §5.4).
- **The mean residual gets worse with a longer run.** RRW makes the bias wander by about K·√T: ~17 °/h (gyro) and ~340 µg (accel Z) over 72 h. A static run characterizes noise, not bias.
- Analysis of a 72 h record needs about 12 GB of RAM at peak. The code memory-maps the data and processes one channel at a time.

## Scenario 3: `vibe_navmat` (results)
Random vibration on a shaker: NAVMAT P-9492 (20–2000 Hz, 6.06 grms). Each axis run is quiet 300 s, then −12/−9/−6/−3 dB for 60 s each, then 300 s at full level, then quiet 300 s. Control and monitor accelerometers are recorded at 8 kHz (`vib_daq.bin`); the IMU outputs at 1 kHz. See `docs/random_vibe_guide.md`.

| | X run | Y run | Z run | truth |
|---|---|---|---|---|
| Control grms / lines in tolerance | 6.06 / 100 % | 6.05 / 100 % | 6.06 / 100 % | 6.06 |
| Monitor grms at the IMU (fixture gain) | 8.79 (+45 %) | 8.77 (+45 %) | 7.27 (+20 %) | |
| Fixture fn / Q (SDOF fit) | 2200 / 8.0 | 2200 / 8.0 | 2600 / 10.0 | 2200/8, 2600/10 |
| Accel VRE, drive axis (µg/g²) | 15.0 | 26.2 | 20.0 | 15 / 25 / 20 |
| Accel group delay (ms) | 1.46 | 1.46 | 1.46 | 1.46 |

- **Rectification is the headline.** The accelerometers' mean shifts by 1–2 mg at full level, and the in-plane gyros by ~40 °/h on the Z run (g² sensitivity 0.77 and 0.86 vs. 0.8 truth). The −12…0 dB levels give a five-point fit of shift vs. g².
- **Aliasing.** The IMU's 300 Hz 4th-order output filter passes enough 1 kHz content to fold a ~1.4 mg/√Hz floor onto DC, about 20× the quiet noise.
- **The pre/post shift can't be resolved at this limit.** The sensor's own drift between the quiet records is ~50 µg (1σ), so the planted +80 µg shift on accel Z is indistinguishable from noise and the check reports WARN.

## Scenario 4: `thermal_steps` (results)
Thermal step test in a chamber on the 2-axis table (outer axis horizontal). The **cal run** (25.3 h, uncompensated) steps 25 → 10 → −5 → −20 → −40 → −20 → −5 → 10 → 25 → 40 → 55 → 70 → 85 → 70 → 55 → 40 → 25 °C at 2 °C/min with 65 min soaks (every die within 0.1 °C of final), so every interior setpoint is measured both cooling and heating. At each plateau it **tumbles** (6 static positions: each case axis up and down) and **maytags** (CW/CCW at ±20/100/300 °/s about each gyro axis in turn), all in one mounting. The **check run** (14.2 h, new power-on) visits 25 → 5 → −25 → −35 → −10 → 20 → 50 → 80 → 25 °C with the fitted compensation applied. See `docs/thermal_test_guide.md`.

| | Uncompensated | Compensated | Spec | Noise floor (95 % worst) |
|---|---|---|---|---|
| Gyro bias | ±170 °/h | 15.9 °/h worst | ±10 °/h | 30 °/h (WARN) |
| Gyro scale factor | 11 600 ppm span | 6 ppm | ±300 ppm | |
| Gyro misalignment | | 8 µrad | ±200 µrad | |
| Accel bias | ±3 340 µg | 222 µg worst | ±300 µg | 480 µg |
| Accel scale factor (X, Y, Z) | 2 900 ppm span | 51 ppm | ±300 ppm | |

- **Scale factor and misalignment are recovered almost exactly** (gyro SF coefficients within 0.3 %). Rate steps give a huge signal.
- **The residual bias is limited by the sensor, not the model.** Bias random walk over the 39 h from cal to check, the new turn-on offset and hysteresis together allow ~±25 °/h, so a ±10 °/h spec cannot be verified with this sensor. The check reports WARN with that reason.
- **Hysteresis is measured directly** as the heating-minus-cooling difference at 7 matched setpoints. It is quoted with a Monte Carlo 1σ (~1.6–2.0 °/h for the gyros), because in a single loop slow bias wander can mimic it.
- **Every accel term is observable in one mounting.** With the outer axis horizontal the table can tip the platen normal sideways, so the Y up / Y down positions exist. Accel Y scale factor comes out at −203.8 ppm (truth −200) and slope −35.01 ppm/°C (truth −35). On the earlier vertical-outer table it was unobservable.

## Scenario 5: `thermal_ramp` (results)
Static thermal ramp over the same range as the step cal: 25 → −40 → +85 → 25 °C at 1 °C/min with 1 h dwells at the extremes, while the table cycles the 6 tumble positions (60 s each) the whole time. **6.9 h** instead of 25.3 h. One least-squares fit per axis over 402 windows gives bias(T), accel scale factor and misalignment, dT/dt, hysteresis and drift. Both calibrations are then applied to the same check run. See `docs/thermal_test_guide.md` §13.

| Check run, compensated (worst) | Ramp coefficients | Step coefficients | Spec |
|---|---|---|---|
| Gyro bias | 14.8 °/h | 15.9 °/h | ±10 °/h (WARN for both: noise floor 23 / 30 °/h) |
| Accel bias | 322 µg (WARN, floor 445) | 222 µg | ±300 µg |
| Accel scale factor (X, Y, Z) | 47 ppm | 51 ppm | ±300 ppm |

- **The bias model is as good in a quarter of the time.** The shape of the ramp's gyro bias curve is within 1.9–3.6 °/h of the truth (steps: 3.1–5.7). The two calibrations differ on the check run mostly by a constant: the random bias wander each one absorbed into its 25 °C offset.
- **A static ramp cannot give gyro scale factor or misalignment.** The IMU sees only Earth rate. The ramp coefficient file borrows them from the step cal. This is the usual split: a step test per design, a ramp per unit.
- **dT/dt and hysteresis are nearly collinear on a ramp** (both flip with direction; r = 0.85 here). The dwells, where dT/dt falls to zero but the hysteresis state holds, separate them. Windows within 10 °C of a reversal are left out because the hysteresis is still switching there.
- The die lags the chamber by 10 °C at 1 °C/min. Fitting against each die's own temperature sensor removes it.

## Roadmap (suggested order)
1. **Multi-position static test.** The 6-position tumble now runs at every thermal plateau (Scenarios 4 and 5). Still to add: a 12- or 24-point version, and a mount reversal to separate the true `C_PB` (fixture) from the IMU's own misalignment.
2. **Rate-transfer test.** The maytag (± rates about each gyro axis) now runs at every thermal plateau. Still to add: gyro g-sensitivity in the sensor model and its estimation from the tumble, and lever-arm terms in `frames.ideal_imu`.
3. **Thermal**: the step (soak) test and the static ramp test are done (Scenarios 4 and 5). Next could be a ramp with continuous rotation, so a per-unit test gets gyro scale factor too.
4. **Sensor-level effects**: quantization (integer output with LSB), SF nonlinearity and asymmetry. Clipping, anti-alias filtering and vibration rectification are now in the vibe scenario; next would be sine sweeps and shock.
5. **Timing**: clock drift and jitter between the IMU and the table, dropped samples, status flags. Data from a real IMU will need all of these.
