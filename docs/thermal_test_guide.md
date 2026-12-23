# The thermal step test: calibration, compensation and the check run

This guide covers the third test in the project: thermal calibration of the IMU in a temperature chamber on the 2-axis rate table. The test has three parts:

1. An **uncompensated calibration run** that steps the temperature down and back up and measures the sensor at each step.
2. A **coefficient fit** that turns those measurements into a temperature model of bias, scale factor and misalignment.
3. A **check run** at temperatures the calibration never visited, with the model applied, to show what remains.

As in the [noise test guide](noise_test_guide.md) and the [random vibration guide](random_vibe_guide.md), each formula comes with the reason it is what it is. The simulated datasets are `data/thermal_cal` and `data/thermal_check`. References are at the end ([§15](#15-references)).

---

## 1. What the test is for

A MEMS sensor is a set of tiny silicon springs, masses and capacitors read out by analog electronics. Almost every part of it changes with temperature:

- the Young's modulus of silicon falls by about 60 ppm/°C, so resonant frequencies and the spring constant drift;
- package stress changes as the silicon, die attach, mold compound and PCB expand at different rates;
- gaps in the capacitive pick-offs change size;
- the gain and offset of the readout electronics drift.

Together these effects move the **bias** by tens to hundreds of °/h (gyros) or mg (accelerometers) over the operating range. The **scale factor** moves by thousands of ppm. Uncompensated, this is usually the largest error in a low-cost IMU, far larger than the noise you characterized in the noise test.

Thermal calibration measures these effects as functions of temperature so the IMU's firmware can subtract them. The **check run** is the proof: it repeats the measurement at new temperatures with the compensation applied and compares the residual with the specification.

## 2. Two families of thermal test

There are two common ways to run a thermal calibration. They are the two you mentioned:

| | **Step (soak) test**: this guide | **Ramp test**: next |
|---|---|---|
| Temperature profile | Plateaus. Wait at each until the sensor is in equilibrium. | A slow continuous ramp, e.g. 0.5–1 °C/min, over the full range |
| Measurements | At each plateau: static positions **and rate steps**, so bias, scale factor and misalignment all come out | Usually static only, sometimes a fixed number of orientations per cycle; mainly bias vs T |
| What it gets right | Clean, equilibrium values. Full error model. Easy to audit plateau by plateau. | Dense in temperature. Shows the gradient (dT/dt) and hysteresis directly. Fast. |
| What it costs | Long: 17 plateaus × (ramp + soak + measure) ≈ 25 h | The sensor is never in equilibrium, so gradient effects are mixed with the temperature effect |
| Standard practice | The classic method behind the IEEE test-procedure standards (IEEE 1293 accelerometers, IEEE 1431 / 952 gyros) | Production calibration of low-cost IMUs (Niu et al. 2013; Aggarwal et al. 2008) |

Many programs use both. The soak test gives the reference model. The ramp test is the fast production method, checked against the soak result.

## 3. Test setup

```
     ┌───────────────── temperature chamber ─────────────────┐
     │   air: −40 … +85 °C, 2 °C/min ramps                   │
     │                                                       │
     │        ┌─────── 2-axis rate table ───────┐            │
     │        │  outer axis: vertical           │            │
     │        │  inner axis: horizontal         │            │
     │        │        ┌──────┐                 │            │
     │        │        │ IMU  │  die temperature sensors     │
     │        │        └──────┘  on each gyro and accel chip │
     │        └─────────────────────────────────┘            │
     └───────────────────────────────────────────────────────┘
       slip rings: power, data and table encoder truth out
```

- **Chamber**: the setpoint steps; the air follows a first-order lag (τ ≈ 90 s) with ±0.1 °C control ripple.
- **Rate table inside the chamber** (or a thermal enclosure around the platen), so rate steps can be run at temperature. This is what lets you measure scale factor vs temperature, not just bias.
- **Temperature sensors**: one on each sensor die (reported in the housekeeping stream at 10 Hz) and one on the board. The analysis models every sensor against **its own die temperature**, not the chamber air.

### 3.1 Which temperature?

The die is not at chamber temperature. Two things separate them:

1. **Self-heating.** The IMU dissipates power. In this simulation the die sits about 6 °C above the air in equilibrium. So a "−40 °C" plateau puts the die at about −34 °C, and "+85 °C" puts it at about +91 °C.
2. **Thermal lag.** The die responds to the air through the package with time constant τ_die ≈ 600 s, so during a ramp it lags.

The bias depends on the die, so the model must be a function of die temperature. If you fit against the chamber temperature instead, you build the self-heating offset and the lag into the coefficients. That model then fails when power, airflow or mounting change.

The die sensor itself has noise and resolution. Here it is 0.01 °C rms and 1/128 °C LSB, which is fine at a 10 Hz rate after averaging.

## 4. The error model

For each gyro axis *i* (and identically for each accelerometer axis, with µg in place of °/h):

$$
\tilde\omega_i \;=\; \bigl(1 + S_i(T_i)\bigr)\,\omega_i \;+\; \sum_{j\ne i} M_{ij}\,\omega_j \;+\; b_i(T_i) \;+\; c_i\,\dot T_i \;+\; h_i(T_i\text{ history}) \;+\; b_{\text{on},i} \;+\; n_i(t)
$$

| Term | Form in this simulation | IEEE 528 name | Compensable? |
|---|---|---|---|
| $b_i(T)$ | cubic in $\Delta T = T - 25$ °C | bias temperature sensitivity | **yes**: the main target |
| $S_i(T)$ | quadratic in $\Delta T$ | scale-factor temperature sensitivity | **yes** |
| $M_{ij}$ | constant (µrad) | misalignment / cross-axis sensitivity | **yes**, at one value |
| $c_i \dot T_i$ | linear in die rate (°C/min) | temperature-gradient (or temperature-rate) sensitivity | **yes**, if the firmware knows $\dot T$ |
| $h_i$ | play (backlash) operator, 6 °C wide | thermal hysteresis | **no**: depends on history |
| $b_{\text{on},i}$ | random per power-on | turn-on to turn-on bias repeatability | **no**: sets the floor |
| $n_i(t)$ | white + flicker + random walk (the noise test) | ARW, bias instability, RRW | **no** |

Why these forms?

- **Bias: cubic.** Physically the dominant terms are smooth, monotonic or gently curved (stress, Young's modulus, electronics offsets). A cubic over 130 °C captures the curvature without fitting noise. Low-cost IMU datasheets and Niu et al. use 2nd to 3rd order. If the residual still shows structure, raise the order. If the fit wiggles between plateaus, lower it.
- **Scale factor: quadratic.** It is dominated by the spring constant (∝ E(T)) and readout gain, both nearly linear with a little curvature.
- **Misalignment: constant.** It comes from mechanical placement of the chips and the board; a little package stress can make it move by ~µrad/°C. The analysis reports the trend over temperature to prove it is small.
- **Hysteresis as a play operator.** Package stress relaxes differently on the way up and the way down. A play (backlash) operator is the simplest model with the right signature: after a reversal, the output stays put for a band of temperature (here 6 °C), then follows with an offset of opposite sign. On the bias-vs-T plot it is a loop ([figure](#figure-profile)). Its half-height is $h = g\,w/2$ (gain × half width).
- **dT/dt term.** While the temperature changes, the die has a gradient across it and the package is not in mechanical equilibrium. The extra bias is roughly proportional to the rate of change.

The calibration run turns **off** the turn-on offset (one power-on, so it is just part of the bias). The check run turns it **on** with a new random draw, as a real later power-on would.

<a id="figure-profile"></a>
![Cal profile and hysteresis loop](figures/thermal_profile.png)

## 5. Choosing the range and steps

### 5.1 Range: −40 to +85 °C

−40 to +85 °C is the **industrial** temperature range. It is AEC-Q100 Grade 3, and it is the operating range on most industrial MEMS IMU datasheets. Calibrating over the full operating range matters because a polynomial extrapolated beyond its data is unreliable, especially a cubic.

Other common ranges:

- commercial: 0 to +70 °C;
- automotive Grade 1: −40 to +125 °C;
- MIL-STD-810H Methods 501/502 high and low temperature tests often run −51 to +71 °C.

### 5.2 The step plan

**Cal run (17 plateaus, 24.7 h):**

```
25 → 10 → −5 → −20 → −40 → −20 → −5 → 10 → 25 → 40 → 55 → 70 → 85 → 70 → 55 → 40 → 25
     cooling ↓            heating ↑                                  cooling ↓
```

- **The same setpoints in both directions.** Every temperature between the extremes (−20, −5, 10, 25, 40, 55, 70 °C) is measured once while cooling and once while heating. Hysteresis is then a direct subtraction at each setpoint (§7.3), not something inferred from a fitted curve. Only the two extremes are visited once: −40 °C can only be approached from above, and +85 °C only from below.
- **Full range in both directions.** The loop cools to −40, heats to +85, and cools back to 25, so the hot half of the range sees both directions too. An earlier version of this profile interleaved the heating setpoints halfway between the cooling ones and returned from +85 to 25 °C without stopping. That gave twice as many distinct temperatures, but hysteresis could only be inferred from the fit, and nothing above 25 °C was ever approached from above.
- **Nine distinct temperatures** are plenty for a cubic bias and a quadratic scale factor. With 17 plateaus, a cubic plus a drift term (§7.2) leaves 12 degrees of freedom to show the residual.
- **25 °C three times** (start, mid-run heating, end cooling) makes slow in-run drift observable separately from temperature (§7.2).

**Check run (9 plateaus, 13.9 h), at temperatures the cal never visited:**

```
25 → 5 → −25 → −35 → −10 → 20 → 50 → 80 → 25     (new power-on: new turn-on bias)
```

A check at the calibration temperatures only proves that the fit passes through its own data. A check at new temperatures, after a new power-on, proves the model **predicts**.

### 5.3 Ramp rate and soak time

- **Ramp: 2 °C/min.** This is fast enough to keep the test short and slow enough that most chambers can follow it. It also exercises the dT/dt term: during ramps the die changes at up to ~1.9 °C/min.
- **Soak: 65 min after the air reaches the setpoint.** The die follows the air with τ ≈ 600 s. When the ramp ends the die is still a gap $g$ behind (roughly 10 °C here), and that gap decays as $g\,e^{-t/\tau}$. To be within 0.1 °C of the final value takes $\tau\ln(g/0.1) \approx 600 \ln 100 \approx 46$ min by this estimate. The full thermal model (air lag plus die lag, every step of both runs) gives 57 min for the worst step. 65 min adds margin. Each extra minute of soak costs 17 minutes of chamber time on the cal run, so it is worth computing rather than guessing.
- **What "settled" means.** Two criteria, checked on every plateau from the die temperature sensors, worst of the six dies:
  1. **Die slope over the last 5 minutes of the soak ≤ 0.02 °C/min.** This is a least-squares slope through 3000 samples at 10 Hz. A simple 60 s difference of a sensor with 0.01 °C noise and 1/128 °C steps would be ±0.014 °C/min of noise on its own, as large as the quantity being checked. The chamber's ±0.1 °C control ripple leaves about 0.01 °C/min at the die that no soak removes, so the limit sits just above that floor.
  2. **Die change across the 15-minute measurement ≤ 0.1 °C.** This is the criterion that matters for the result: the static positions and rate steps happen at different times, so a drifting die would put different temperatures into one regression. At the steepest points of these curves, 0.1 °C is worth 0.4 °/h of gyro bias and 36 ppm of scale factor, well inside the specs.

  Result: worst slope 0.010–0.013 °C/min and worst change 0.05 °C, on every plateau of both runs. The IEEE test procedures call for thermal stabilization before measuring, but leave the criterion to the test plan. 0.02–0.1 °C/min, or "less than X °C over Y minutes", are common choices.
- **A lesson from building this test.** An earlier version used a 50 min soak, a 0.05 °C/min limit, and a 60 s difference for the rate. One plateau "failed" at 0.055 °C/min, and lengthening to 55 min only just passed. Most of that number was sensor noise in the rate estimate, not real drift. Fixing the estimator mattered more than adding time. Then choosing the soak from the model, with margin, made the check pass comfortably.

## 6. What happens at each plateau

After the soak the table runs a fixed sequence, about 15 min long, while the chamber holds temperature:

| Segment | Inner angle | Outer | Duration | Gives |
|---|---|---|---|---|
| Static Z up | 0° | 0 | 60 s | gyro: Earth rate; accel: +1 g on Z |
| Static Z down | 180° | 0 | 60 s | accel: −1 g on Z |
| Static X up | 90° | 0 | 60 s | accel: +1 g on X |
| Static X down | 270° | 0 | 60 s | accel: −1 g on X |
| Outer rate ±20, ±100, ±300 °/s at Z up | 0° | ω | 36 s each | gyro Z column |
| Outer rate ±20, ±100, ±300 °/s at X up | 90° | ω | 36 s each | gyro X column |
| Inner rate ±20, ±100, ±300 °/s at Z up | rotating | 0 | 36 s each | gyro Y column |

The first 3 s of each segment (the settle) are dropped.

**Why 36 s?** At 20, 100 and 300 °/s, 36 s is 2, 10 and 30 full turns. On the inner axis, gravity and Earth rate rotate through the sensor frame during the turn; over a whole number of turns they average out exactly.

### 6.1 The plateau regression

For every kept segment *k*, take the mean output $\bar y_k$ and the mean ideal input $\bar u_k$. The ideal input is the table rate plus Earth rate rotated into the IMU frame for the gyro, and gravity for the accel; it comes from the truth stream. Then solve, by least squares:

$$
\bar y_k = b + K\,\bar u_k, \qquad K = I + \operatorname{diag}(S) + M
$$

Stack all segments:

$$
\begin{bmatrix}\bar y_1^\top\\ \vdots \\ \bar y_n^\top\end{bmatrix}
=
\begin{bmatrix}1 & \bar u_1^\top \\ \vdots & \vdots \\ 1 & \bar u_n^\top\end{bmatrix}
\begin{bmatrix} b^\top \\ K^\top\end{bmatrix}
$$

That gives 12 unknowns per triad (3 bias + 9 matrix entries). For the gyro there are 22 equations (4 static + 18 rate segments), and ±rate pairs make the design well conditioned: the difference of +ω and −ω isolates $K$, the sum isolates $b$.

### 6.2 Observability: the accel Y scale factor

Here the IMU's Y axis lies on the inner table axis, which stays horizontal. No orientation of this 2-axis table puts gravity on accel Y, so:

- accel **Y bias** is observable (it is measured at every static position);
- the accel **Y column of K** (Y scale factor and the X/Z responses to a Y input) is **not**.

The analysis fits only $b$ and the X and Z columns of $K$ for the accelerometer, and reports the Y column as not observable. A real calibration would add a second mounting with the IMU rotated 90° on the platen, or a fixture face that tilts Y into the vertical. The gyro does not have this problem: inner-axis rate steps drive gyro Y directly.

## 7. Fitting across temperature

### 7.1 Polynomials vs die temperature

Each plateau gives $b$, $S$ and $M$ at that plateau's mean die temperature $T_p$. Per axis:

$$
b(T) = \beta_0 + \beta_1\,\Delta T + \beta_2\,\Delta T^2 + \beta_3\,\Delta T^3,\qquad
S(T) = \sigma_0 + \sigma_1\,\Delta T + \sigma_2\,\Delta T^2,\qquad \Delta T = T - 25\ ^\circ\text{C}
$$

**Why centre at 25 °C?** Raw $T^3$ over −34 to +91 has columns that are nearly collinear (the condition number of the design is huge). Centring makes the coefficients interpretable (β₀ is the room-temperature bias, β₁ the slope there) and the fit numerically stable.

Misalignment is the plateau average of each off-diagonal of $K$. Its slope vs $T$ is reported to show it is negligible.

### 7.2 Separating temperature from time

The sensor's own bias wanders during the 25 h run: rate random walk at 2 °/h/√h for the gyro gives $2\sqrt{25} = 10$ °/h of wander, 1σ. In a step test, temperature and time are confounded: each temperature is visited at a different time, so wander leaks into the bias polynomial.

The repeated setpoints give one handle. Add a linear time column to the bias regression:

$$
b_p = \beta_0 + \beta_1\Delta T_p + \beta_2\Delta T_p^2 + \beta_3\Delta T_p^3 + \delta\,(t_p - \bar t)
$$

The drift δ is identified because the same temperatures were measured hours apart (25 °C at the start, middle and end of the run). The drift is a property of the cal run, not of temperature, so it is **not** applied in compensation. Random walk is not linear, so this only partly helps; §10.2 shows how much error is left.

### 7.3 Hysteresis

The polynomial goes through the middle of the loop: heating-approach plateaus sit above it and cooling-approach plateaus below it. Because every interior setpoint $s$ is visited from both directions, the half-height of the loop is measured directly at each one, from the fit residuals $r$, then averaged:

$$
\hat h = \frac{1}{N_s}\sum_{s}\tfrac12\bigl(r_{s,\text{heating}} - r_{s,\text{cooling}}\bigr)
$$

Using residuals rather than raw biases removes the small difference in die temperature between the two visits (a few hundredths of a °C) and the fitted drift.

**How good is it?** On noise-free data this estimator returns 1.47, 1.18, 2.35 °/h for a truth of 1.5, 1.2, 2.4: it is unbiased. Its real limit is bias wander. In a single down–up–down loop, every heating visit happens mid-run and every cooling visit near the start or the end. A random walk that bulges in the middle therefore looks exactly like hysteresis. The analysis estimates that by Monte Carlo: the same plateau windows, the same fit and the same pair differences on simulated bias wander with no hysteresis at all. For this gyro it gives ±1.6–2.0 °/h (1σ), about as big as the hysteresis itself. The standard error across the seven pairs is much smaller (~0.5 °/h) and misleading, because the wander is correlated across pairs.

To measure hysteresis better, run two loops (so direction is no longer tied to time), or use a sensor with less bias wander.

Hysteresis cannot be compensated from temperature alone: at the same temperature the bias depends on where the sensor came from. It is reported as part of the error budget.

## 8. The dT/dt (thermal-gradient) term

Plateau data are taken at equilibrium, so they cannot see this term. The ramps and soaks can: the IMU sits at Z up throughout them. For every 10 s block during the soak segments:

1. Remove the plateau model: $r = \bar y - b(T) - K(T)\,\bar u$.
2. Regress $r$ on the die rate $\dot T$, with **one free offset per soak**:

$$
r_m = c\,\dot T_m + \sum_{s} a_s\,\mathbb 1[m \in \text{soak } s]
$$

The per-soak offsets absorb everything that is roughly constant within one soak: the hysteresis state and slow bias wander. Only the part that tracks $\dot T$ inside each ramp-and-settle sequence is left for $c$.

$\dot T$ comes from a **causal** 60 s difference of the measured die temperature. That is what the IMU firmware can compute in real time, so the coefficient is fitted with the same estimator the compensation will use.

## 9. Compensation

The coefficient file (`coefficients.json`) holds, per sensor and axis:

- `bias_poly` (cubic, `np.polyval` order, in °/h or µg)
- `sf_poly_ppm` (quadratic)
- `misalignment_urad`
- `rate_coeff` (per °C/min)
- `valid_range_c`
- the hysteresis estimate, for information

The firmware applies, at every sample:

$$
\hat u = \bigl(I + \operatorname{diag}(S(T)) + M\bigr)^{-1}\,\bigl(\tilde y - b(T) - c\,\dot T\bigr)
$$

with $T$ the **measured** die temperature of each sensor (housekeeping, interpolated to the IMU rate) and $\dot T$ the causal 60 s difference.

Notes:

- The inverse is a fixed 3×3 per temperature. In firmware you would precompute it on a temperature grid, or use the first-order form $I - \operatorname{diag}(S) - M$, which differs by $O(10^{-6})$ here.
- Outside `valid_range_c` the polynomial is extrapolating. Real firmware clamps $T$ to the range or flags the data.

## 10. The check run

### 10.1 What is measured

The check run repeats the plateau measurement at the new temperatures. The analysis estimates $b$ and $K$ twice:

- on the **raw** data: what an uncompensated IMU does over temperature;
- on the **compensated** data: what is left. Ideally $b = 0$ and $K = I$.

It also compensates the continuous Z-up data through every ramp and soak, with and without the dT/dt term.

### 10.2 The residual floor

Even a perfect thermal model leaves a residual:

$$
r = \underbrace{w_{\text{check}}(t)}_{\text{check-run wander}} - \underbrace{e_{\text{cal}}(T)}_{\text{wander absorbed by the cal fit}} + \underbrace{b_{\text{on}}}_{\text{new power-on}} \pm \underbrace{h}_{\text{hysteresis}}
$$

The analysis estimates this floor by Monte Carlo (400 trials):

1. Simulate the bias-instability (flicker) and random-walk noise from the noise test over the cal and check timelines.
2. Run the same plateau averaging and the same cubic-plus-drift fit.
3. Add a random turn-on offset and the fitted hysteresis.
4. Take the 95th percentile of the worst plateau residual.

If the spec limit is below that number, the spec cannot be verified with this sensor and test length. The check is then a **WARN**, not a FAIL, with the reason stated. This is the same logic as the pre/post shift floor in the vibration guide.

## 11. Reading the analysis outputs

```bash
python -m analysis.thermal cal   data/thermal_cal                                  # coefficients.json + report
python -m analysis.thermal check data/thermal_check --coeffs data/thermal_cal/coefficients.json
```

### 11.1 `thermal_cal_overview.png`

![Cal overview](figures/thermal_report_cal_overview.png)

- **Top left:** chamber air and die temperatures. Green bands are the measurement windows. Check that each band starts on a flat die trace.
- **Top right:** gyro misalignment per plateau. These should be flat lines; the dashed truth includes the fixture misalignment, which a calibration cannot separate from the sensor's own.
- **Bottom:** the dT/dt fit. Each dot is a 10 s block during ramps and soaks, after removing the plateau model and the per-soak offsets. The slope is the gradient coefficient.

### 11.2 `thermal_cal_gyro.png` and `thermal_cal_accel.png`

![Gyro cal](figures/thermal_report_cal_gyro.png)

- **Row 1:** bias vs die temperature, with cooling (open ▽) and heating (filled △) plateaus, the cubic fit and the truth. The fit is offset from the truth by the in-run wander: up to ~8 °/h for the gyro, 50–140 µg for the accel. That is the §7.2 effect.
- **Row 2:** scale factor vs temperature. It is fitted to a few ppm, because rate steps at 300 °/s have a huge signal-to-noise ratio.
- **Row 3:** fit residual by direction. Heating sits above zero and cooling below; the dotted lines are ±ĥ, and the title gives its 1σ from bias wander.

### 11.3 `thermal_check.png`

![Check](figures/thermal_report_check.png)

- **Left:** uncompensated. Bias moves by 340 °/h peak-to-peak on gyro Z, and scale factor by 1.9 % on gyro Z.
- **Right:** compensated, with the spec band (green), the noise floor (dash-dot) and this power-on's turn-on offsets (dotted).

### 11.4 `thermal_check_soak.png`

![Check soak](figures/thermal_report_check_soak.png)

This plot covers the whole check run with the IMU static at Z up. Uncompensated, the output follows temperature by hundreds of °/h. Compensated, it is flat apart from slow wander. The faint points omit the dT/dt term: they bend during each ramp.

## 12. Results vs truth (this dataset)

**Recovered coefficients (cal run):**

| | Truth | Fitted |
|---|---|---|
| Gyro SF ppm: X, Y, Z (σ₀) | 500, −800, 1200 | 499.4, −801.8, 1200.0 |
| Gyro SF tc1 ppm/°C | 120, 100, −180 | 120.00, 100.01, −180.02 |
| Gyro SF tc2 ppm/°C² | 0.8, 1.0, 1.5 | 0.800, 1.000, 1.500 |
| Gyro bias tc1 °/h/°C | 1.2, −0.9, 2.0 | 1.08, −1.00, 1.94 |
| Gyro bias at 25 °C, °/h | 12.3, −8.7, 5.1 | 16.2, −6.8, 3.1 (wander) |
| Gyro dT/dt °/h per °C/min | 2.0, 2.5, 4.0 | 1.8, 3.5, 5.3 |
| Gyro hysteresis ± °/h (1σ from wander) | 1.5, 1.2, 2.4 | 2.6 (1.6), 0.1 (2.0), 4.3 (1.5) |
| Accel dT/dt µg per °C/min | 20, 20, 30 | 22, 17, 18 |
| Accel hysteresis ± µg (1σ from wander) | 24, 18, 36 | 94 (25), 30 (23), 56 (37) |

The scale factor and misalignment are recovered almost exactly. The bias slope is good. The bias offset, hysteresis and dT/dt are mostly within 2σ of the scatter that the sensor's own bias wander allows. Accel X hysteresis is the outlier at 2.8σ. Those three are small effects measured against a random walk, which is the honest picture for a MEMS part.

**Check run** (new temperatures, new power-on; turn-on draw: gyro −3.0, −2.4, +0.7 °/h):

| | Uncompensated | Compensated | Spec | Noise floor (95 % worst) |
|---|---|---|---|---|
| Gyro bias | ±170 °/h | 13.5 °/h worst (X); Y 9.9, Z 12.3 | ±10 °/h | 28 °/h → **WARN** |
| Gyro scale factor | 11 600 ppm variation | 4 ppm | ±300 ppm | **PASS** |
| Gyro misalignment | | 8 µrad | ±200 µrad | **PASS** |
| Accel bias | ±3 390 µg | 218 µg worst | ±300 µg | 520 µg → **PASS** |
| Accel scale factor (X, Z) | 2 900 ppm variation | 63 ppm | ±300 ppm | **PASS** |

**The lesson:** compensation removes over 90 % of the thermal error. What is left is dominated by bias random walk over the 39 hours from cal to check, not by the thermal model. A ±10 °/h bias-over-temperature spec is beyond what a sensor with 2 °/h/√h rate random walk can verify with a 25 h calibration. Either the spec, the sensor or the procedure would have to change, for example a shorter ramp test, or in-field bias estimation.

## 13. Best-practice checklist

1. Model against **die** temperature, not chamber air.
2. Cover the full operating range plus margin. Never extrapolate a cubic.
3. Go **down and up through the same setpoints**, over the full range, so hysteresis is a direct difference at each one. Repeat a temperature to see drift, and quote the hysteresis with its uncertainty from bias wander.
4. Choose the soak from the thermal time constants, with margin. Then verify it on every plateau with a resolvable criterion: a least-squares die slope, and the die change across the measurement window.
5. Measure scale factor and misalignment at temperature with rate steps, not just static bias.
6. Use ±rate pairs and whole-turn durations.
7. Check observability: every column of K you claim must be excited.
8. Fit with centred temperature and the lowest order that whitens the residual.
9. Fit the dT/dt term with the same causal estimator the firmware will use.
10. Check at **new temperatures after a new power-on**, and compare the residual with a noise floor before declaring FAIL.
11. Record the coefficient file's valid range and source run with the coefficients.

## 14. How this maps onto the repository

| File | Role |
|---|---|
| `scenarios/thermal_steps.json` | Profiles (cal and check), chamber, IMU thermal model, measurement sequence, spec limits |
| `imusim/thermal_test.py` | Schedule builder, chamber and die thermal model, `ThermalSensor` error model, `backlash` hysteresis, data generation |
| `analysis/thermal.py` | Plateau regression, temperature fits, dT/dt and hysteresis, `compensate()`, check run, noise-floor Monte Carlo |
| `analysis/thermal_plots.py` | The PNG report |
| `tests/test_thermal.py` | Hysteresis operator, schedule, plateau solve, compensation round trip |

```bash
python -m imusim.thermal_test scenarios/thermal_steps.json --run cal   -o data/thermal_cal     # ~5 min, 2.6 GB
python -m imusim.thermal_test scenarios/thermal_steps.json --run check -o data/thermal_check   # ~3 min, 1.7 GB
```

## 15. References

**IEEE standards** (paywalled; IEEE Xplore):

- **IEEE Std 1293-2018**, *Specification Format Guide and Test Procedure for Linear Single-Axis, Nongyroscopic Accelerometers*. Model equation with temperature-sensitivity terms, multi-position static tests and thermal test procedures: <https://standards.ieee.org/ieee/1293/5590/>
- **IEEE Std 1431**, *Specification Format Guide and Test Procedure for Coriolis Vibratory Gyros*. CVG model equation with environmental (including temperature) sensitivity terms, and scale-factor and bias thermal tests: <https://standards.ieee.org/ieee/1431/3519/>
- **IEEE Std 952-2020**, *Specifying and Testing Single-Axis Interferometric Fiber Optic Gyros*. Environmental sensitivity terms (temperature, temperature gradient), rate-transfer and thermal test structure: <https://standards.ieee.org/ieee/952/7496/>
- **IEEE Std 528-2019**, *Inertial Sensor Terminology*. Definitions of temperature sensitivity, thermal hysteresis, turn-on repeatability and related terms: <https://standards.ieee.org/ieee/528/7292/>
- **IEEE Std 1554-2005**, *Recommended Practice for Inertial Sensor Test Equipment, Instrumentation, Data Acquisition, and Analysis*. Rate tables, environmental chambers and data analysis (IEEE lists it as inactive since 2022): <https://standards.ieee.org/ieee/1554/2292/>

**Test conditions:**

- **AEC-Q100**, *Failure Mechanism Based Stress Test Qualification for Integrated Circuits*. Temperature grades: Grade 3 is −40 to +85 °C, Grade 1 is −40 to +125 °C.
- **MIL-STD-810H**, Methods 501.7 (high temperature), 502.7 (low temperature) and 503.7 (temperature shock).
- **IEC 60068-2-14**, *Environmental testing, Test N: Change of temperature*.

**Papers:**

- X. Niu, Y. Li, H. Zhang, Q. Wang, Y. Ban, "Fast Thermal Calibration of Low-Grade Inertial Sensors and Inertial Measurement Units," *Sensors* 13(9), 12192–12217 (2013). Soak vs ramp calibration, and why the temperature sensor is not the sensing element. Open access: <https://www.mdpi.com/1424-8220/13/9/12192>
- P. Aggarwal, Z. Syed, X. Niu, N. El-Sheimy, "A Standard Testing and Calibration Procedure for Low Cost MEMS Inertial Sensors and Units," *Journal of Navigation* 61(2), 323–336 (2008). Six-position and rate tests, thermal calibration of MEMS IMUs.
- Thermal calibration procedure and thermal characterisation of low-cost inertial measurement units, *Journal of Navigation* (2015): <https://www.cambridge.org/core/services/aop-cambridge-core/content/view/09431ED4B3342444FC0723356A12B044/S0373463315000600a.pdf/thermal-calibration-procedure-and-thermal-characterisation-of-low-cost-inertial-measurement-units.pdf>
