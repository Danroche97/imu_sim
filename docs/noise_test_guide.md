# The static noise test: procedure, math, units and conventions

This guide explains the first test in this project. It covers what a static noise test measures, how to run it, the math behind the Allan variance and each noise term, the units used, and the different names people use for the same quantities.

Each section explains *why* a formula is what it is, not just what it is. References are at the end ([§13](#13-references)).

---

## 1. What the test is for

An inertial sensor's output can be split into three parts:

```math
y(t) = \underbrace{x(t)}_{\text{true input}} \;+\; \underbrace{e_{\text{det}}(t)}_{\text{deterministic errors}} \;+\; \underbrace{n(t)}_{\text{stochastic errors}}
```

- **Deterministic errors** are repeatable functions of something you can measure. Examples are bias, scale factor, misalignment, temperature sensitivity and g-sensitivity. You *calibrate* them away.
- **Stochastic errors** are random processes. You can't subtract them. You can only *characterize their statistics*, so that a navigation filter (e.g. a Kalman filter) knows how much to trust the sensor and how fast that trust decays.

The static noise test is designed to see **only the stochastic part**. Hold the input constant (no motion, stable temperature) and every deterministic term becomes a constant offset. Remove the mean, and what's left is $n(t)$.

**What it characterizes:**

- white noise (angle random walk / velocity random walk)
- bias instability (flicker noise)
- rate random walk
- quantization, plus any correlated or periodic noise

**What it does *not* characterize:**

- scale factor and misalignment: there's no rate or g change to scale
- turn-on-to-turn-on bias repeatability: that needs multiple power cycles
- temperature sensitivity: the temperature is deliberately held still
- the *absolute* bias: in one position, bias can't be separated from the input and from mounting misalignment (see [§10](#10-what-the-test-tells-you-about-bias-and-what-it-doesnt))

---

## 2. Test procedure

Steps follow the spirit of IEEE 952 / 1293 / 1554. Each one says why.

| # | Step | Why |
|---|---|---|
| 1 | **Mount rigidly** on a massive, vibration-isolated base: rate table locked, or a granite/optical table. Keep the sensor in the same orientation for the whole run. | Vibration and tilt changes look like noise. A locked table holds Earth rate and gravity constant, so they become a removable mean. |
| 2 | **Thermally stabilize.** Use a chamber or insulated enclosure, and log the temperature of every sensor die, the board and the chamber air. | Temperature drift creates slow bias changes. These masquerade as rate random walk or rate ramp at long τ. Temperature logs let you prove or disprove that afterwards. |
| 3 | **Power on and warm up.** Record from power-on, but plan to exclude the warm-up from the noise analysis (typically until die temperatures are flat; ~1 h in our scenario). | Self-heating drifts the bias. Keep it in the file because it's useful later for thermal modelling. Keep it out of the Allan analysis. |
| 4 | **Record raw data at the full output rate** (1 kHz here), with no software decimation or filtering. Document any filter inside the sensor (digital low-pass, sinc, bandwidth). | Short-τ Allan values reveal white noise and quantization. Hidden filters bend the curve and bias the N estimate. |
| 5 | **Log integrity data:** sample counter, status word, timestamps. | Dropped or duplicated samples corrupt the cumulative sum that Allan variance is built on. |
| 6 | **Duration:** at least ~10× the longest averaging time τ you need to estimate (see [§5.4](#54-how-long-to-run-the-test)). Bias instability usually needs hours; rate random walk usually needs a day or more. | The number of independent clusters at a given τ sets the confidence of that point. |
| 7 | **Also log context:** supply voltage, ambient temperature, table encoder angles. | Correlating them against residuals tells you whether a feature in the Allan plot comes from the sensor or from the lab. |
| 8 | **Repeat** across power cycles and, ideally, across several units. | One run is one realization of a random process. Specs come from distributions over runs and units. |

**Analysis pipeline** (`analysis/noise_report.py`; outputs explained in [§8](#8-the-analysis-outputs-and-how-to-read-them)):

1. Run the health and sanity checks on the whole record (`health.png`). The report stops if samples are missing.
2. Plot the raw rates with a triangular moving average (`raw_rates.png`).
3. Trim the warm-up if the sensor is temperature-sensitive (`--start-s`). The health check suggests a value. The simulated sensor isn't temperature-sensitive yet, so the default analyzes everything.
4. Transform the table truth to the IMU frame, giving Earth rate and gravity on each axis.
5. Subtract it, then remove the mean.
6. Compute the PSD (`psd.png`) and the overlapping Allan deviation (`adev.png`) per axis.
7. Fit the noise terms, and report each estimate with its τ range and confidence (`report.txt`).

---

## 3. Units, from first principles

Most confusion about inertial noise is really confusion about units. Every unit below can be derived, so here are the derivations.

### 3.1 Why "per root hour" and "per root hertz"?

**Per root hour:** Integrate white noise and you get a *random walk*. Its standard deviation grows as $\sqrt{t}$, not $t$:

```math
\theta(t) = \int_0^t n(t')\,dt' \quad\Rightarrow\quad \sigma_\theta(t) = N\sqrt{t}
```

So the natural coefficient $N$ has units of *angle / √time*, for example **°/√h**. The meaning is literal: a gyro with ARW = 0.15 °/√h integrates to 0.15° (1σ) of heading error after 1 h, and 0.30° after 4 h.

**Per root hertz:** A power spectral density (PSD) has units of signal² / Hz. Its square root, the *amplitude* spectral density (ASD, also called "noise density"), has units of signal / √Hz, for example (°/s)/√Hz or µg/√Hz.

**The two are the same physical quantity**, because $1/\sqrt{\text{Hz}} = \sqrt{\text{s}}$:

```math
1\ \frac{^\circ/\text{s}}{\sqrt{\text{Hz}}} = 1\ \frac{^\circ}{\text{s}}\sqrt{\text{s}} = 1\ \frac{^\circ}{\sqrt{\text{s}}} = 60\ \frac{^\circ}{\sqrt{\text{h}}}
\qquad(\text{since }\sqrt{3600\ \text{s}} = 60\sqrt{\text{s}})
```

### 3.2 Conversion table

| Quantity | Common units | Convert to SI | Used in this repo |
|---|---|---|---|
| Gyro white noise (ARW) | °/√h | × (π/180)/60 → rad/√s | `arw_deg_per_rt_hr` |
| | °/s/√Hz | × 60 → °/√h | |
| | °/h/√Hz | ÷ 60 → °/√h | |
| Gyro bias instability | °/h | × π/(180·3600) → rad/s | `bias_inst_deg_per_hr` (Allan floor) |
| Gyro rate random walk | °/h/√h | × π/(180·3600·60) → rad/s/√s | `rrw_deg_per_hr_per_rt_hr` |
| Accel white noise (VRW) | m/s/√h | ÷ 60 → (m/s²)/√Hz | `vrw_m_per_s_per_rt_hr` |
| | µg/√Hz | × 9.80665e-6 → (m/s²)/√Hz | |
| Accel bias instability | µg, mg | × 9.80665e-6 → m/s² | `bias_inst_ug` (Allan floor) |
| Accel random walk | µg/√h, m/s²/√h, m/s³/√Hz | µg/√h × 9.80665e-6 / 60 → m/s²/√s | `rrw_ug_per_rt_hr` |

Two worked examples:

- A TDK ICM-42688 datasheet quotes about 0.0028 °/s/√Hz. That's 0.0028 × 60 ≈ **0.17 °/√h**, close to our simulated gyro.
- 1 µg/√Hz = 9.80665e-6 m/s²·√s. Multiply by 60 for VRW: **5.9e-4 m/s/√h**. Our 0.03 m/s/√h therefore equals **51 µg/√Hz**.

**"g" means standard gravity, 9.80665 m/s² exactly.** It's a unit, not the local gravity at your site (9.8008 m/s² at our simulated site).

### 3.3 One-sided vs two-sided spectra: the √2 trap

A PSD can be defined over $-\infty < f < \infty$ (**two-sided**, $S_2$) or over $0 \le f < \infty$ (**one-sided**, $S_1 = 2S_2$). The total power is the same; it's just folded.

- **IEEE 952 / 1293 write the noise-term PSDs as two-sided.** For example, white rate noise is $S_\Omega(f) = N^2$, and flicker is $S_\Omega(f) = B^2/(2\pi f)$.
- **Most signal-processing tools and datasheets use one-sided.** For example, rms noise $= \text{ND}\cdot\sqrt{\text{bandwidth}}$ integrates $f$ from 0 up.

The consequences:

- **In this repo:** the first version of our flicker generator used the IEEE formula as if it were one-sided. Bias instability came out √2 too small, and the floor sat at 0.47 B instead of 0.664 B. The Allan plot caught it, `tests/test_models.py::test_flicker_floor_is_0664_B` now guards it, and the docstring in `imusim/errors.py` records the reasoning.
- **On datasheets:** if a "noise density" ND is a one-sided ASD, the Allan-derived white-noise coefficient is strictly $N = \text{ND}/\sqrt{2}$. (Derivation: a one-sided density integrated to Nyquist gives per-sample variance $\sigma^2 = \text{ND}^2 f_s/2$. Averaging $f_s$ samples for 1 s gives $\sigma_A(1\,\text{s}) = \sigma/\sqrt{f_s} = \text{ND}/\sqrt{2}$.) In practice, many vendors and papers simply write ARW = ND × 60. **Treat a datasheet ARW as ±√2 ambiguous until you measure it.**

You can see this directly in `psd.png` from the report. The one-sided Welch spectrum's flat white level sits on the dashed √2·N line, not on N.

---

## 4. Why not just use the standard deviation?

The obvious statistic is the standard deviation of the output, or of the averaged output. **For inertial sensors it doesn't converge.**

- For white noise, the variance of an $n$-sample average shrinks as $1/n$, which is fine.
- For flicker and random-walk noise, the PSD rises without limit as $f \to 0$. The longer you record, the more low-frequency power you capture, so the sample variance keeps *growing* with record length. It describes your record length, not your sensor.

The Allan variance (D. W. Allan, 1966, originally for atomic clocks) fixes this with one change. Instead of measuring spread around the *global* mean, it measures the spread of **differences between adjacent averages**.

- **Averaging** over τ suppresses high frequencies above ≈ 1/τ.
- **Differencing** adjacent averages cancels everything slower than ≈ 1/τ, including constant bias and very slow wander.
- The result is a **band-pass filter centred near 1/(2τ)**. Sweeping τ scans the spectrum, and for all the noise types we care about the integral converges.

---

## 5. The Allan variance

### 5.1 Definition

Split the rate record into clusters of length $\tau = m\,\tau_0$, where $\tau_0 = 1/f_s$. Let $\bar\Omega_k(\tau)$ be the mean of cluster $k$. Then:

```math
\sigma^2(\tau) = \tfrac12\,\big\langle (\bar\Omega_{k+1}(\tau) - \bar\Omega_k(\tau))^2 \big\rangle
```

Why the factor ½? It makes $\sigma^2(\tau)$ equal the ordinary variance of the cluster means *for white noise*. A difference of two independent values has twice the variance of either one.

**Allan deviation** (ADEV) is $\sigma(\tau)$. This is what gets plotted, on log-log axes, in the units of the measured rate (°/h, µg).

### 5.2 The overlapping estimator (what the code computes)

Let $\theta_k = \tau_0\sum_{i\le k}\Omega_i$ be the integrated output, i.e. the angle or velocity. Every cluster mean is a difference of $\theta$s, $\bar\Omega_k = (\theta_{k+m}-\theta_k)/\tau$. So:

```math
\sigma^2(\tau) = \frac{1}{2\tau^2 (N-2m)}\sum_{k=1}^{N-2m}\big(\theta_{k+2m} - 2\theta_{k+m} + \theta_k\big)^2
```

Here $N$ is the number of samples.

- "Overlapping" means *every* start index $k$ is used, not just multiples of $m$. Overlapped clusters aren't independent, but averaging over all of them still gives noticeably tighter confidence intervals, at no cost in data.
- The cumulative-sum form makes each τ an O(N) vectorized operation. That's `analysis/allan.py::oadev`.
- It's also why a dropped sample matters: it shifts every later θ by one sample's worth of angle.

### 5.3 Link to the spectrum (where every slope comes from)

For a rate PSD $S_\Omega(f)$ (two-sided, IEEE convention):

```math
\sigma^2(\tau) = 4\int_0^\infty S_\Omega(f)\,\frac{\sin^4(\pi f\tau)}{(\pi f\tau)^2}\,df
```

The kernel $\sin^4(\pi f\tau)/(\pi f\tau)^2$ is the band-pass filter from §4. Put in a power-law PSD $S_\Omega \propto f^{\alpha}$ and substitute $x = \pi f \tau$. The τ dependence factors out:

```math
\sigma^2(\tau) \propto \tau^{-\alpha-1}
\quad\Rightarrow\quad
\sigma(\tau) \propto \tau^{-(\alpha+1)/2}
```

**Every noise type is therefore a straight line of a known slope on a log-log ADEV plot.** Every formula in §6 is this integral evaluated for one $\alpha$.

### 5.4 How long to run the test

The short answer: **it depends on which term you want, and how accurately.** Each noise term shows up at a different averaging time τ, and the record has to be many times longer than that τ.

#### The confidence rule

For non-overlapping clusters, IEEE 952 Annex C gives the relative 1σ error of one ADEV point as:

```math
\delta(\tau) \approx \frac{1}{\sqrt{2\left(\frac{T}{\tau}-1\right)}}
```

$T/\tau$ is the number of clusters of length τ that fit in a record of length $T$. Overlapping estimates (§5.2) do somewhat better, but the trend is the same. Turned around, it says how long a record you need:

```math
T \approx \tau\left(1 + \frac{1}{2\,\delta^2}\right)
```

| Accuracy wanted at τ | Clusters needed | Record length |
|---|---|---|
| ±35 % | 5 | 5 τ |
| ±25 % | 9 | 9 τ |
| ±16 % | 20 | 20 τ |
| ±10 % | 51 | 51 τ |
| ±7 % | 100 | 100 τ |
| ±5 % | 200 | 200 τ |

This is where the rule of thumb **"record ≥ ~10× the longest τ you want to trust"** comes from: 10× gets you about ±25 %. Our analysis stops at τ = T/5, where only ~5 clusters remain. That's why the right-hand end of every ADEV plot wiggles.

#### Where each term is read

Write the model from §9 as $\sigma^2(\tau) = N^2/\tau + 0.4413\,B^2 + K^2\tau/3$ (with $N$ in units·√s and $K$ in units/√s). Setting neighbouring terms equal gives the τ where each one is visible:

| Term | Read at | Formula | Typical MEMS |
|---|---|---|---|
| White noise $N$ (ARW/VRW) | τ = 1 s, anywhere on the −½ slope | — | seconds |
| Bias instability $B$ | the bottom of the floor | $\tau_B \approx \sqrt{3}\,N/K$ | 100–1000 s |
| Rate random walk $K$ | where the +½ slope is clearly above the floor (2×) | $\tau_K \approx 5.3\,B^2/K^2$ | 1–5 h |

$\tau_B$ is the geometric mean of the two crossings: white meets the floor at $N^2/(0.4413B^2)$, and RRW meets it at $3 \cdot 0.4413\,B^2/K^2$. Their product doesn't depend on $B$, so the floor's centre is set only by the ratio $N/K$. A noisier sensor (bigger $N$) pushes the floor to longer τ. So does a more stable one (smaller $K$).

$\tau_K$ is the real driver of test length. RRW has to rise *well above* the floor before the fit can separate it from bias instability. Just reaching the floor is not enough.

#### Worked example: this repo's simulated IMU

Plugging the scenario's true values into the formulas above:

| Channel | Floor at $\tau_B$ | $B$ to ±10 % | $K$ visible at $\tau_K$ | $K$ to ±25 % | $K$ to ±10 % |
|---|---|---|---|---|---|
| gyro X (IPG) | 436 s | 6.2 h | 0.8 h | 8 h | 43 h |
| gyro Y (IPG) | 374 s | 5.3 h | 0.8 h | 8 h | 43 h |
| gyro Z (OPG) | 589 s | 8.4 h | 2.4 h | 21 h | 120 h |
| accel X | 176 s | 2.5 h | 1.3 h | 12 h | 67 h |
| accel Y | 198 s | 2.8 h | 3.4 h | 30 h | 173 h |
| accel Z | 155 s | 2.2 h | 2.1 h | 19 h | 105 h |

White noise needs only ~3 min for ±5 % on every channel. These numbers explain the 6 h results in §9: $N$ came out exact, $B$ within ~9 % (6 h is right at the edge), and $K$ was off by 50–100 %. The 72 h run (`scenarios/noise_test_72h.json`) puts every channel past its ±25 % point for $K$. Its results are summarized below.

#### Practical tiers

| Goal | Run length (after warm-up) | What you get |
|---|---|---|
| Quick look | 30 min – 1 h | ARW / VRW only |
| Standard noise test | 6 – 8 h | ARW / VRW + bias instability to ~±10 % |
| Usable RRW | 24 h | $K$ to about ±25 % on most axes |
| Full characterization | 48 – 72 h | $K$ to about ±10–20 %; typical for MEMS data sheets |
| Tactical / navigation grade | 1 – 2 weeks | their floors sit at τ of hours, so everything scales up |

#### Things that get harder as the test gets longer

- **Warm-up is extra.** Trim it (§8.1) and add it to the schedule. Here it's 48 min.
- **Environment drift.** Over a day, the lab goes through a day/night temperature cycle, HVAC cycles, and day-time vibration (people, traffic, elevators). A temperature-sensitive sensor turns slow temperature drift into a slow bias drift, which looks exactly like RRW or rate ramp. Use a chamber, log temperatures, and check the |f| and temperature plots before trusting $K$.
- **Data volume.** 40 B × 1000 Hz is 144 MB/h, about 3.5 GB/day. A 72 h run is ~10 GB, so the analysis must stream or memory-map the data (this repo memory-maps).
- **Interruptions.** One power glitch or dropped USB packet ruins a long run. Check the counters (§8.1) and keep the longest *clean* span.
- **Size the test from a pilot run.** Run 2–6 h first, read rough $N$, $B$, $K$, then use the formulas above to pick the length for the accuracy you need.

#### What 72 h buys here

The same simulated sensor, with the same true noise values, recorded for 72 h instead of 6 h (`scenarios/noise_test_72h.json`, with its own random seed). Errors are estimate vs. truth:

| Channel | $B$, 6 h | $B$, 72 h | $K$, 6 h | $K$, 72 h |
|---|---|---|---|---|
| gyro X (IPG) | +9 % | +0.3 % | −47 % | +4 % |
| gyro Y (IPG) | +4 % | +1 % | −100 % | −10 % |
| gyro Z (OPG) | −7 % | −0.3 % | +33 % | −30 % |
| accel X | −1 % | −4 % | −80 % | −7 % |
| accel Y | −6 % | −5 % | −47 % | −8 % |
| accel Z | −6 % | −7 % | −78 % | +26 % |

Reading it:

- **$K$ went from unusable to within ±10 % on four of six channels.** Gyro Z and accel Z are at −30 % and +26 %. Those are the two channels the table above says need the longest records, and each run is a single random draw, so a 1–2σ miss is expected. Pinning them to ±10 % would take the 105–120 h from the table.
- **$B$ tightened on the gyros**, whose floors sit at longer τ. The accelerometer floors were already well covered at 6 h, so they just scatter within ±7 %.
- **$N$ didn't change.** It converges in minutes either way.
- **The mean residual got *worse*, not better.** This is not an analysis bug. Rate random walk makes the bias itself a random walk, so it wanders by roughly $K\sqrt{T}$: about 17 °/h for the gyros and about 340 µg for accel Z over 72 h. That's larger than the turn-on bias it's supposed to reveal. A longer static run measures the *noise* better, but it can't pin down "the" bias, because the bias isn't a constant. Use short-window averages, a multi-position test, or turn-on-to-turn-on repeatability (§10) instead.
- The 72 h temperature plots also show the lab's 24 h ambient cycle, while the chamber holds the dies steady. In a real lab without a chamber, that cycle would leak into the bias and look like extra RRW.

---

## 6. The noise terms: physics, math, reading, names

Summary first. Each line on the ADEV plot is one of these:

| Term | Symbol | Rate PSD (two-sided) | Allan variance σ²(τ) | ADEV slope | Read it at |
|---|---|---|---|---|---|
| Quantization | Q | $(2\pi f)^2 Q^2 \tau_0$ (approx.) | $3Q^2/\tau^2$ | −1 | τ = √3 |
| White noise (ARW/VRW) | N | $N^2$ | $N^2/\tau$ | −½ | **τ = 1 s** |
| Bias instability (flicker) | B | $\dfrac{B^2}{2\pi f}$ | $\dfrac{2\ln 2}{\pi}B^2 \approx 0.4413\,B^2$ | 0 | **the minimum (floor)** |
| Rate random walk | K | $\dfrac{K^2}{(2\pi f)^2}$ | $K^2\tau/3$ | +½ | **τ = 3 s** |
| Rate ramp | R | $\dfrac{R^2}{(2\pi f)^3}$ | $R^2\tau^2/2$ | +1 | τ = √2 |
| Correlated (Gauss-Markov) | $q_c, T_c$ | $\dfrac{(q_cT_c)^2}{1+(2\pi fT_c)^2}$ | see §6.6 | +½ (τ ≪ T_c) → peak → −½ (τ ≫ T_c) | peak near τ ≈ 1.89 T_c |

The terms are independent, so **their variances add**. This is the model our fitter uses (`analysis/allan.py::fit_noise`):

```math
\sigma^2(\tau) = \frac{3Q^2}{\tau^2} + \frac{N^2}{\tau} + \frac{2\ln2}{\pi}B^2 + \frac{K^2\tau}{3} + \frac{R^2\tau^2}{2}
```

### 6.1 White noise: angle random walk (gyro) / velocity random walk (accel), N

**Physics:**

- Wideband noise with a flat spectrum.
- In MEMS, mostly thermo-mechanical (Brownian) noise of the proof mass plus electronic noise in the readout.
- In optical gyros, photon shot noise.

**Math:** flat PSD $S_\Omega = N^2$. Put it in §5.3:

```math
\sigma^2(\tau) = 4N^2\int_0^\infty \frac{\sin^4(\pi f\tau)}{(\pi f\tau)^2}df = \frac{4N^2}{\pi\tau}\cdot\frac{\pi}{4} = \frac{N^2}{\tau}
```

So averaging $\tau$ seconds of white noise reduces it by $\sqrt{\tau}$, exactly the "1/√n" of elementary statistics.

**Reading it:**

- Fit a slope −½ line to the short-τ region and read its value at **τ = 1 s**. That value *is* N, in rate·√s.
- Equivalently, $N = \sigma(\tau)\sqrt{\tau}$ anywhere on the −½ segment.

**What it means for your system:**

- Integrated angle (or velocity) error grows as $\sigma_\theta(t) = N\sqrt{t}$.
- It sets how well a short averaging window can measure a constant rate. For example, to resolve Earth rate (15 °/h) to 1 °/h with N = 0.15 °/√h (= 9 °/h·√s), you need about $(9/1)^2 \approx 81$ s of averaging.

**Synonyms and conventions:**

| You'll see | Meaning | Watch out for |
|---|---|---|
| Angle random walk, ARW | N for a gyro, usually in °/√h | |
| Velocity random walk, VRW | N for an accelerometer, usually m/s/√h | |
| Rate noise density, noise spectral density, white noise coefficient | N or the ASD, in °/s/√Hz or µg/√Hz | possibly ND = √2·N, see §3.3 |
| Random walk coefficient | N | |
| "Noise, rms" over bandwidth BW | $\sigma = \text{ND}\sqrt{\text{ENBW}}$ | ENBW ≈ 1.57 × f₋₃dB for a single-pole filter; depends on the filter |

### 6.2 Bias instability (flicker noise), B

**Physics:**

- Low-frequency "1/f" noise from electronics (semiconductor flicker) and slow mechanical/material processes.
- It has no single time constant, which is why it gives a flat region rather than a hump.

**Math:** two-sided PSD $S_\Omega = B^2/(2\pi f)$. With $df/f = dx/x$:

```math
\sigma^2(\tau) = \frac{4B^2}{2\pi}\int_0^\infty\frac{\sin^4 x}{x^3}\,dx = \frac{2B^2}{\pi}\ln 2
\quad\Rightarrow\quad
\sigma = \sqrt{\tfrac{2\ln 2}{\pi}}\,B \approx 0.664\,B
```

The τ dependence vanishes because 1/f noise is *scale-invariant*: every octave holds the same power, and the band-pass filter always sees one octave's worth.

Real sensors only follow 1/f over a finite band, so the "flat" region is a *floor* between the falling white noise and the rising random walk. Our simulator reproduces this with a bank of Gauss-Markov processes whose time constants span 0.3 s to 10⁵ s (`imusim/errors.py::FlickerNoise`).

**Reading it:**

- Find the **minimum** of the ADEV curve. That's the *floor value*.
- The IEEE coefficient is floor / 0.664.
- Also note the τ at which the minimum occurs. It tells you how long averaging is useful before slow drift takes over.

**What it actually means for characterization:**

- It's the **best precision with which you can estimate the bias by averaging**, in one run, at stable temperature. Averaging longer than the floor's τ makes the estimate *worse*, because random walk takes over.
- In a navigation filter it sets how tightly you can model the bias as "constant" over minutes to hours.
- **It is not a bound on how far the bias drifts over a mission, and it says nothing about turn-on repeatability or temperature.**
    - A sensor with a 1 °/h floor can wander several °/h over 6 h. Our simulated gyros do exactly that because of RRW (§8).
    - Its bias at the next power-on may differ by tens of °/h.

**Synonyms and conventions.** This term has the most conflicting conventions in the field. Always check which one a number uses.

| Name you'll see | What the number usually is | Relation to IEEE B |
|---|---|---|
| Bias instability (IEEE 952/1293 coefficient) | B | B |
| Bias instability (most datasheets), in-run bias stability (Allan), Allan deviation floor, ADEV minimum, flicker floor, flicker noise floor | the **floor value** | 0.664 B |
| "Bias instability" (some sources/tools) | floor / 0.664 (identical to B), or occasionally floor × 0.664 (an error) | B or 0.44 B |
| Bias stability, "1σ, X s average" (older specs, some FOG/RLG specs) | **std. dev. of the bias after averaging over a fixed window** (1 s, 10 s, 100 s) across a run | different metric; depends on the window and the run length |
| Bias repeatability, turn-on-to-turn-on, run-to-run, day-to-day bias | spread of the mean bias across power cycles | **not** measurable in a single noise test |
| Bias over temperature, bias temperature sensitivity | deterministic thermal term | **not** a noise term |

Our scenario file and report use the **floor value** (`bias_inst_deg_per_hr`, `bias_inst_ug`), because that's what datasheets mostly quote. The answer key also stores the IEEE coefficient B in SI units (`B_rad_s`, `B_m_s2`).

### 6.3 Rate random walk (gyro) / acceleration random walk (accel), K

**Physics:**

- The bias itself performs a random walk: white noise integrated *once more*.
- Often caused by slow physical processes such as packaging stress relaxation, charging and aging.
- Also mimicked by uncontrolled temperature wander, so always check the temperature logs.

**Math:** $S_\Omega = K^2/(2\pi f)^2$. Evaluating §5.3 (with $\int_0^\infty \sin^4 x/x^4\,dx = \pi/3$) gives:

```math
\sigma^2(\tau) = \frac{K^2\tau}{3}
```

The factor 3 comes from how a random walk correlates across the two adjacent clusters in the Allan difference.

**Reading it:** fit a slope +½ line to the long-τ end and read its value at **τ = 3 s**, which is where $\sqrt{\tau/3}=1$.

**What it means:** the bias drifts with $\sigma_b(t) = K\sqrt{t}$. In a Kalman filter this is the process noise on the bias state, often the single most important tuning parameter for long, unaided coast periods.

**Synonyms and conventions:**

- Gyro: rate random walk, RRW, bias random walk. Units °/h/√h, °/h^{3/2}, or rad/s^{3/2}.
- Accelerometer: acceleration random walk, accel bias random walk. Units µg/√h, m/s²/√h, m/s³/√Hz or m/s^{5/2}.
- "Velocity random walk" is **not** this term. VRW is the accelerometer's *white noise* (§6.1). The names are easy to mix up.

**Observability:** RRW only becomes visible after it rises above the flicker floor. Setting $K\sqrt{\tau/3} = 0.664B$ gives the crossover:

```math
\tau_\times = 3\left(\frac{0.664\,B}{K}\right)^2 = 3\left(\frac{\text{floor}}{K}\right)^2
```

For our gyro X: 3 × (0.8/2)² h = **0.48 h**. Our accel Y: 3 × (20/25)² h = **1.9 h**. Estimating K reliably needs data at several × τ_× with ≥ ~9 clusters, i.e. records of **one to several days**. That's why our 6-h K estimates are poor while N and B are good. This is an honest limitation of the test length, not a bug.

### 6.4 Quantization noise, Q

**Physics:** rounding the output to an LSB. In optical gyros, pulse counting. Not yet simulated here; it's on the roadmap.

**Math:** gives σ = √3 Q / τ (slope −1). It dominates only at the shortest τ, which is one reason to record at the full output rate. When the output is delta-angle, Q is in angle units (°, rad). Rate quantization appears as a white-like floor instead.

### 6.5 Rate ramp, R

A slope +1 line, σ = Rτ/√2. In a well-run test this is usually **not sensor noise but a deterministic trend**, most often thermal drift that wasn't stabilized. If you see it, look at the temperature log before reporting it as a sensor property.

### 6.6 Correlated noise (first-order Gauss-Markov) and sinusoids

A Gauss-Markov process with correlation time $T_c$:

- looks like a **random walk** for τ ≪ T_c (slope +½): over short windows it hasn't had time to decay back
- looks like **white noise** for τ ≫ T_c (slope −½): over long windows its values are independent
- so it makes a **hump** that peaks near τ ≈ 1.89 T_c

The formula (El-Sheimy et al., 2008):

```math
\sigma^2(\tau) = \frac{(q_cT_c)^2}{\tau}\left[1 - \frac{T_c}{2\tau}\left(3 - 4e^{-\tau/T_c} + e^{-2\tau/T_c}\right)\right]
```

A **sinusoid** (pump, HVAC, a fan) produces decaying ripples, with the first peak near τ ≈ 0.37/f₀.

Because humps and ripples aren't straight lines, they're easy to misread as bias instability. A PSD of the same data is the best cross-check.

---

## 7. MEMS specifics: a gyro triad of 2 IPGs + 1 OPG

The simulated IMU's gyro triad is **two in-plane gyros (IPG) and one out-of-plane gyro (OPG)**, built as **three separate single-axis chips mounted flat on one board**:

| Element | Input axis (IA) | IMU axis here | Design | Other names |
|---|---|---|---|---|
| IPG #1 | in the chip plane | X | IPG design, drive in-plane / sense out-of-plane | x/y-axis gyro, pitch/roll gyro, lateral-axis gyro |
| IPG #2 | in the chip plane | Y | same IPG design, separate chip, rotated 90° on the board | same as IPG #1 |
| OPG | normal to the chip | Z | separate OPG design, drive and sense both in-plane | z-axis gyro, yaw gyro |

**Why a separate OPG design?** An IPG's input axis lies in its own chip plane. Getting the third (Z) axis from a third IPG would mean standing that chip on its edge, perpendicular to the board. That is hard to assemble, hard to align, adds height, and makes the vertical chip mechanically different from the flat ones. A dedicated OPG design lets all three chips lie flat. The cost is that the triad now contains **two different gyro designs**, which the test has to treat separately.

**Why separate chips matter:** the IPGs share no silicon, drive loop or die temperature. Their noise should be **statistically independent**, and each has its own temperature reading. Anything correlated between them must come from the board (shared supply, clock, ADC, or mechanical coupling through the PCB), not from the gyros themselves.

> **Naming caution.** The table above classifies by **input axis (IA)**, the axis of the rotation being measured. That's the convention used here and in `scenarios/noise_test_6h.json`. Some authors classify by the direction the *proof mass moves* instead. Under that convention a z-axis gyro, whose drive and sense motions are both in the plane, is called "in-plane". "Sense axis" is itself ambiguous: it can mean the IA or the direction of the Coriolis motion. Always state which convention a report uses.
>
> **For how these gyros work** (the axes, the proof mass, the equations of motion, readout, error sources), see the [MEMS gyro primer](mems_gyro_primer.md). This section covers only what the architecture means for the noise test.

### 7.1 Why the two types differ: the Coriolis geometry

A MEMS Coriolis vibratory gyro (IEEE 1431 calls it a CVG) works like this:

- It drives a proof mass $m$ at resonance, with velocity $\mathbf v$ (the *drive mode*).
- A rotation $\boldsymbol\Omega$ produces the Coriolis force $\mathbf F_c = -2m\,\boldsymbol\Omega\times\mathbf v$.
- This excites a second, *sense* mode, whose amplitude is proportional to the rate.

In both of these designs the proof mass is driven in the chip plane:

- **OPG** (Ω along z, drive along x): $\hat z\times\hat x = \hat y$. The Coriolis force is **in-plane**, so drive and sense are both lateral motions, set by lithography and read by comb or lateral-gap electrodes.
- **IPG** (Ω along x, drive along y): $\hat x\times\hat y = \hat z$. The Coriolis force is **out of plane**, so the sense mode moves vertically, read by parallel-plate electrodes under the mass.

Out-of-plane modes are built differently, which is why IPGs and OPGs can have different noise and error behaviour:

- Their stiffness and frequency depend on the **structural-layer thickness**. That's less tightly controlled than lithographic widths, so drive/sense frequency matching tends to be harder.
- Their electrode gap is set by a **sacrificial layer**. Vertical gaps bring squeeze-film damping (lower Q unless the package is under good vacuum) and electrostatic spring softening.
- Gravity loads them **directly** when the die is level, so 1 g sags the out-of-plane sense structure.

**Which type is quieter depends on the design.** Don't assume. The white-noise floor of a Coriolis gyro, from Brownian motion of the proof mass, is commonly written (for a mode-matched design) as:

```math
\Omega_{\text{BNE}} \approx \frac{1}{2\,x_d}\sqrt{\frac{4k_BT}{m\,\omega_0\,Q_{\text{eff}}}}\quad[\text{rad/s/}\sqrt{\text{Hz}}]
```

The reasoning behind it:

- The Coriolis force scales with drive amplitude $x_d$ times $\omega_0$ (velocity) and mass.
- The thermal force noise scales as $\sqrt{4k_BTm\omega_0/Q}$.
- Their ratio is the smallest rate you can distinguish from thermal agitation.

The design levers are therefore **larger mass, larger drive amplitude, higher frequency and higher Q**. Each of these is constrained differently for in-plane and out-of-plane structures. Readout electronics add their own noise on top.

### 7.2 What this changes in the noise test

1. **Report per element, grouped by type.** The two IPGs are the same design but independently built chips.
    - X and Y should agree to within **chip-to-chip process variation**: comparable, but not identical. A large X/Y difference points to a bad chip, a mounting or package-stress asymmetry, or a test problem.
    - Two chips is a very small sample of that design. Testing several boards is what turns "X and Y agree" into a spec for the IPG design.
    - The OPG is a different design and gets its own numbers.
    - In this scenario, X/Y are similar (ARW 0.14/0.15 °/√h, floor 0.8/1.0 °/h), and Z differs (0.17 °/√h, 1.2 °/h).
2. **Orientation matters more for MEMS than for optical gyros.** With the die level, gravity lies along the OPG input axis and along the IPGs' out-of-plane sense (Coriolis) motion, which it loads directly.
    - g-sensitivity, stress and spring softening can shift both bias *and* noise.
    - Best practice: run the noise test in at least two orientations (die level and die vertical), then compare per element.
3. **Look for tones in the PSD.** Each element has its own drive resonance, typically in the kHz–tens-of-kHz range.
    - The two IPG chips share a design, so their drive frequencies are **close but not equal** (process variation). Coupling through the PCB or a shared supply can then produce **beat tones at $|f_X - f_Y|$**, which may land at a few Hz to a few hundred Hz, right in the output band. This is the most likely cross-chip interaction in this architecture.
    - The OPG's drive frequency differs by design, so its beat products with the IPGs usually fall higher in frequency.
    - Drive-related signals can also **alias** into the 0–500 Hz band.
    - A tone shows up as a sharp line in `psd.png` and as decaying ripples in the ADEV ([§6.6](#66-correlated-noise-first-order-gauss-markov-and-sinusoids)), where it can be misread as bias instability.
4. **Verify the axes are independent.** With separate chips the expected answer is "no correlation", but it's worth proving, because board-level coupling (shared regulator, clock, ADC reference, PCB vibration) can create **common-mode** noise.
    - Compute the coherence or cross-ADEV between gyro residuals, especially X vs. Y.
    - Correlated noise doesn't average out across axes, and a navigation filter that assumes independent axes will be over-confident.
5. **Expect independent misalignment per chip.** Each chip's input axis is set by its own placement on the board, and by its internal geometry (see the [primer, §7](mems_gyro_primer.md#7-why-only-the-ia-component-is-measured-and-how-misalignment-appears)). In-plane rotation comes from pick-and-place; tilt comes from solder and die-attach. Lithography doesn't tie X and Y together as it would on a shared die. This doesn't affect the noise numbers, but it matters for the multi-position test.
6. **Log temperature for each element.** `imu_hk.bin` carries one temperature per gyro chip (`temp_gyro[0..2]` = X, Y, Z). Separate chips heat and cool independently, and the two designs may differ in thermal sensitivity, so later thermal scenarios will exploit this.

**Simulated today:**

- the IPG/OPG labels
- independent noise for each chip, with per-chip parameters
- a separate temperature for each chip

**Not yet simulated** (natural next scenarios):

- IPG X/Y drive-frequency beat tones
- board-level common-mode noise
- orientation-dependent g-sensitivity
- quadrature leakage


## 8. The analysis outputs and how to read them

The report produces four figures and a text summary. Read them in this order: each one only means something once the one before it looks right.

### 8.1 `health.png`: is the data trustworthy?

These are the checks usually run on an IMU **downlink frame** (the packet a real IMU streams: counter, timestamp, status word, gyro, accel, temperatures, supply) before any performance number is computed. Each has a PASS/WARN line in `report.txt`.

| Panel / check | What it catches | Why it matters for the noise test |
|---|---|---|
| **Sample interval Δt and sequence counter** | dropped samples, duplicates, counter resets, timing jitter | Allan variance integrates the record. One missing sample shifts every later angle (§5.2). The report stops on a gap. |
| **Status flags** (IMU status word; table in-position) | built-in-test faults, saturation, the table not where it should be | Data from a faulted sensor or a moving table isn't noise data. |
| **Temperatures** (each gyro and accel die, board, chamber, lab) | warm-up, chamber cycling, a door opened | Temperature changes create slow bias changes that look like random walk or rate ramp. |
| **Temperature rate dT/dt** with a stability limit | when the IMU reached thermal equilibrium | Gives the warm-up trim (`--start-s`). The limit (0.05 °C/min here) is an example; use your procedure's value. |
| **Supply voltage** | regulator drift, brown-outs, ripple | Many MEMS biases are supply-sensitive. |
| **\|f\| − g** | gross accelerometer error, wrong units, wrong axis sign | The *magnitude* of specific force doesn't depend on mounting. A static IMU must read local g, so this checks the accelerometers before any frame math. The residual is about the bias and scale error along the gravity direction. |
| **\|ω\| vs. Earth rate** | gross gyro error, units (deg vs. rad, s vs. h) | A static gyro triad must read about 15 °/h. With MEMS biases of ~10 °/h the match is rough, but a units error would be off by orders of magnitude. |
| **Table position − command** | table not settled, encoder fault | The truth used for the transform is only as good as this. |
| **Stuck / saturated samples** | a frozen output, or clipping at full scale | A stuck channel produces a beautifully low but meaningless Allan curve. A few repeats are normal for float32 near 1 g, whose resolution there is about 1 µm/s². |

### 8.2 `raw_rates.png`: what does the signal actually look like?

For each of the six channels there are three panels:

1. **Full record:** the raw 1 kHz output drawn as a *min–max envelope per screen pixel*, with a **triangular moving average** (TMA) on top. Drawing 21.6 million points directly would hide the extremes, and decimating would alias. The envelope is faithful.
2. **TMA only, zoomed:** the slow behaviour hidden under the noise (bias wander, warm-up, steps).
3. **A few seconds of raw samples:** what one sample really looks like, at full rate.

**Why a triangular moving average?** A TMA of span T is a **boxcar of span T/2 applied twice**. In frequency terms its response is the boxcar's squared:

```math
H_{\text{box}}(f) = \frac{\sin(\pi f T_b)}{\pi f T_b}
\qquad\Rightarrow\qquad
H_{\text{tri}}(f) = \left(\frac{\sin(\pi f T/2)}{\pi f T/2}\right)^2
```

Squaring has two effects:

- **Better rejection.** The first sidelobe drops from −13.3 dB (boxcar) to −26.5 dB, and the response is never negative. A boxcar lets through, and *sign-inverts*, noise just above its cut-off, which shows up as spiky, ringing averages. The triangle doesn't.
- **Smoother weighting.** Recent samples count most and the weight tapers to zero at the edges, so a single spike entering or leaving the window doesn't make the average jump.

**The price:** for the same total span T, the TMA's effective noise bandwidth is wider than a boxcar's. Its residual white noise is about $\sigma_{\text{raw}}\sqrt{4/(3 T f_s)}$ rather than $\sigma_{\text{raw}}/\sqrt{T f_s}$, i.e. about 15 % more.

The TMA is **centred** (non-causal). That's fine for post-processing, but it's not what a real-time filter could do.

**Reading it here:**

- **Gyros:** raw σ ≈ 270–320 °/h per sample. That's N·√f_s, the white noise seen at 1 kHz.
- **60 s TMA:** about 3 °/h. Visible as the slow wander of flicker and random walk, plus the offsets: Earth-rate components and bias.
- **Accel Z** sits near 1000 mg (1 g), with its residual wander in the tens of µg.

### 8.3 `psd.png`: where in frequency is the noise?

**Method:**

- Welch's method with Hann windows, 50 % overlap and ~1000 s segments. Long segments resolve the 1/f and random-walk region down to ~1 mHz.
- The result is **averaged into log-spaced bins** for display, which keeps the level but removes the visual noise at high frequency.
- The ASD is **one-sided**, so the white level is √2·N (§3.3).
- The dashed lines are the truth model, $\sqrt{2\,[N^2 + B^2/(2\pi f) + K^2/(2\pi f)^2]}$.

**What the shapes mean:**

- **Flat** ↔ white noise (Allan slope −½)
- **Rising as 1/√f** ↔ flicker (Allan floor)
- **Rising as 1/f** ↔ random walk (Allan slope +½)
- **A sharp line** ↔ a sinusoid, which the Allan plot can only show as ripples. The PSD is the main place to find drive-frequency beat tones between the two IPG chips (§7.2).

**The PSD and the Allan deviation are the same information weighted differently.** The PSD separates *frequencies*; the ADEV separates *averaging times*. Use both.

### 8.4 `adev.png` and `report.txt`

The overlapping Allan deviation with the truth model (§5–§6), and the fitted N, B, K with errors against the answer key (§9). `report.txt` starts with the health summary, so a reader sees whether the data was trustworthy before reading any performance number.

## 9. Fitting: graphical vs. least squares

**Graphical method (IEEE 952 Annex C):** draw tangent lines of slope −½, 0, +½ on the log-log plot and read the values at τ = 1, the minimum, and τ = 3. Simple and transparent. Every engineer should do it by eye at least once.

**Least squares (what the code does):** the model in §6 is *linear in N², B², K²*. So `fit_noise` solves a non-negative least-squares problem on σ²(τ):

- **Relative weighting**, because points span six decades of magnitude.
- **Down-weighting of long-τ points**, which have few clusters.
- **Non-negative coefficients** (NNLS), because a variance can't be negative. When a term isn't observable, its estimate goes to 0. That's what happened to gyro Y's K: it's a "not observable" signal, not a measurement.

**Pitfalls:**

- Terms overlap. Near the floor, a small error in B trades against K.
- Don't fit the last few points without considering their ±30 % confidence.
- Fit only the τ range where the record supports it, and report that range.

**Related statistics you may meet:**

- **Modified Allan:** separates white from flicker *phase* noise; mostly for clocks.
- **Hadamard variance:** insensitive to linear drift. Useful when thermal ramps can't be removed.
- **Total / Theo1 variance:** better confidence at long τ.

All are covered in NIST SP 1065.

---

## 10. What the test tells you about bias, and what it doesn't

`noise_report.py` also prints "bias = mean(output) − expected(truth)". In this dataset it's off by a lot on the horizontal accelerometer axes:

| | Estimate | True turn-on bias |
|---|---|---|
| Accel X | +660 µg | 150 µg |
| Accel Y | +145 µg | −220 µg |

Two reasons, both important in real testing:

1. **Mounting misalignment couples into the bias.** The table truth is rotated into the IMU frame with the *nominal* mounting matrix. The real fixture is off by fractions of a mrad. A tilt error δ puts g·δ onto a horizontal axis: 0.5 mrad × 1 g ≈ 490 µg. With one position you **cannot** tell bias from tilt. Flipping the sensor (a multi-position test) separates them, because bias keeps its sign and the gravity projection doesn't.
2. **The bias isn't constant.** Flicker and RRW make the in-run bias wander. Our gyro means differ from the turn-on bias by 2–4 °/h, which is consistent with K√T ≈ 2 °/h/√h × √6 h ≈ 5 °/h.

So report the noise test's mean as "mean residual over this run, in this orientation", not as "the bias".

---

## 11. Best-practice checklist

- [ ] Rigid mount, isolated from vibration; orientation recorded
- [ ] Temperature of every sensor, the board and the air logged; warm-up excluded from the analysis
- [ ] Raw full-rate data; internal filters and bandwidth documented
- [ ] Sample counter checked for gaps before computing Allan variance
- [ ] Only the mean removed. If you detrend, say so: it hides rate ramp and some RRW.
- [ ] Record length ≥ 10× the longest τ reported (±25 %); ≥ 24 h if K matters, 48–72 h to pin it down ([§5.4](#54-how-long-to-run-the-test))
- [ ] Each estimate reported with its convention (IEEE B vs. Allan floor; one- vs. two-sided density), units, τ range and confidence
- [ ] PSD inspected alongside ADEV for humps, lines and filter roll-off
- [ ] Repeated over power cycles and units; spread reported, not one number
- [ ] Results sanity-checked against the datasheet, remembering the √2 and 0.664 conventions

---

## 12. How this maps onto the repository

| Concept | Where |
|---|---|
| White noise: per-sample σ = N√f_s (two-sided PSD N² over ±f_s/2) | `imusim/errors.py::WhiteNoise` |
| Flicker: Gauss-Markov bank, per-process variance s² = B²Δ/π | `imusim/errors.py::FlickerNoise` |
| Random walk: per-sample increment K/√f_s | `imusim/errors.py::RandomWalk` |
| Datasheet units → SI | `imusim/generate.py::gyro_params / accel_params` |
| Overlapping ADEV via cumulative sum | `analysis/allan.py::oadev` |
| NNLS fit of N, B, K | `analysis/allan.py::fit_noise` |
| Downlink-frame health and sanity checks | `analysis/health.py` |
| Triangular moving average, log-binned Welch PSD | `analysis/filters.py` |
| Raw-rate, PSD, ADEV figures | `analysis/plots.py` |
| Statistical self-tests (N, 0.664 B, K) | `tests/test_models.py` |

---

## 13. References

**IEEE standards** (paywalled; most universities and employers have IEEE Xplore access):

- **IEEE Std 952-2020**, *Standard for Specifying and Testing Single-Axis Interferometric Fiber Optic Gyros*. The canonical Allan-variance treatment for gyros (annex on Allan variance noise analysis): <https://standards.ieee.org/ieee/952/7496/>
- **IEEE Std 1293-2018**, *Specification Format Guide and Test Procedure for Linear Single-Axis, Nongyroscopic Accelerometers*. The accelerometer counterpart, including noise analysis: <https://standards.ieee.org/ieee/1293/5590/>
- **IEEE Std 1431**, *Specification Format Guide and Test Procedure for Coriolis Vibratory Gyros*. This is the standard for MEMS gyros (IPGs and OPGs are both CVGs). The 2004 edition is listed as superseded; check the page for the current edition: <https://standards.ieee.org/ieee/1431/3519/>
- **IEEE Std 528-2019**, *Inertial Sensor Terminology*. The authority on what "bias instability", "ARW" etc. officially mean: <https://standards.ieee.org/ieee/528/7292/>
- **IEEE Std 1554-2005**, *Recommended Practice for Inertial Sensor Test Equipment, Instrumentation, Data Acquisition, and Analysis*. Covers test setups, PSD and Allan analysis. Now listed as inactive-reserved, but still a good read: <https://standards.ieee.org/ieee/1554/2292/>
- **IEEE Std 1139-2022**, *Definitions of Physical Quantities for Fundamental Frequency and Time Metrology: Random Instabilities*. The clock-world origin of Allan variance, including confidence limits: <https://standards.ieee.org/ieee/1139/7585/>

**Free and very good:**

- W. J. Riley, *Handbook of Frequency Stability Analysis*, NIST SP 1065 (2008). Estimators, overlapping/modified/Hadamard/total variance, confidence intervals: <https://nvlpubs.nist.gov/nistpubs/Legacy/SP/nistspecialpublication1065.pdf>
- H. Hou, *Modeling Inertial Sensors Errors Using Allan Variance*, MSc thesis, Univ. of Calgary (2004). A gentle, complete derivation of every term in §6: <https://www.ucalgary.ca/engo_webdocs/NES/04.20201.HaiyingHou.pdf>
- O. J. Woodman, *An Introduction to Inertial Navigation*, Cambridge UCAM-CL-TR-696 (2007). How these noise terms turn into navigation error: <https://www.cl.cam.ac.uk/techreports/UCAM-CL-TR-696.pdf>

**Journal paper:**

- N. El-Sheimy, H. Hou, X. Niu, "Analysis and Modeling of Inertial Sensors Using Allan Variance," *IEEE Trans. Instrum. Meas.*, 57(1), 140–149, 2008. DOI [10.1109/TIM.2007.908635](https://doi.org/10.1109/TIM.2007.908635)
