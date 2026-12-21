# The random vibration test: procedure, math, standards and analysis

This guide covers the second test in the project: a random vibration test of the IMU on an electrodynamic shaker. It explains what the test is for, how a vibration profile is defined and checked, the statistics of random vibration, how vibration gets into an IMU's outputs, and how to read each analysis plot.

As in the [noise test guide](noise_test_guide.md), each formula comes with the reason it is what it is. The simulated dataset is `data/vibe_navmat`. Its profile is the classic NAVMAT P-9492 screening level (6.06 grms), run once on each axis. References are at the end ([§12](#12-references)).

---

## 1. What the test is for

A random vibration test does two jobs at once.

1. **Survival and workmanship.** It shakes out loose screws, cracked solder joints, marginal bonds and resonating cables. This is why it is used as an *environmental stress screen* (ESS). NAVMAT P-9492 was written for exactly this.
2. **Performance under vibration.** An IMU in a vehicle has to keep working *while* it is being shaken. The questions are:
    - Do the bias and noise change during vibration?
    - Does the output stay in range?
    - Is there a permanent shift afterwards?

For an inertial sensor, the second job matters most. A MEMS accelerometer can survive 20 grms and still read 2 mg wrong *on average* while the vibration is on. Averaging does not remove that error. It is called **vibration rectification**, and most of the analysis in this test exists to measure it.

What the test is *not*: it is not a shock test, a sine sweep or a sine-dwell resonance search. It also does not find where a structure fails. Those are separate methods, for example MIL-STD-810H Methods 514 (vibration) and 516 (shock).

---

## 2. Test setup

```
  controller ──► amplifier ──► shaker ──► slip table (X, Y) or head expander (Z)
      ▲                                         │
      │                                     fixture ── IMU (powered, recording)
      │                                         │           ▲
      └──── control accelerometer (on table) ───┘     monitor accelerometer (next to IMU)
```

- **Shaker and controller.** The controller generates a random drive signal and measures the control accelerometer. It adjusts the drive spectrum, line by line, until the *control* PSD matches the reference profile. This is closed-loop spectral control.
- **Slip table / head expander.** One shaker axis, so the IMU is re-mounted for each axis. Z is usually vertical on a head expander. X and Y run horizontally on an oil-film slip table.
- **Fixture.** A stiff block that holds the IMU. The fixture is never perfectly rigid, and its resonance (§6) changes what the IMU actually sees.
- **Control vs monitor accelerometers.**
    - The *control* accelerometer is what the profile is held to.
    - The *monitor* accelerometer sits next to the IMU and measures what the IMU actually experiences.
    - **Use the monitor for all IMU analysis.**
- **Level ramp-up.** Never go straight to full level. Step up at −12, −9, −6 and −3 dB, check the response at each step, then run full level. The steps also give extra points for the rectification fit (§7.1), at no extra cost.
- **Quiet periods.** Record with the shaker off before and after (here 300 s each). These quiet records are the baseline for the shift measurement (§7.6).

**This dataset** has three runs (X, Y, Z), each 1140 s long:

| segment | duration | level |
|---|---|---|
| pre | 300 s | shaker off |
| ramp | 4 × 60 s | −12, −9, −6, −3 dB |
| full | 300 s | 0 dB = 6.06 grms |
| post | 300 s | shaker off |

The data streams are:

- **IMU:** 1 kHz, `imu.bin`.
- **Vibration DAQ:** 8 kHz, `vib_daq.bin`, holding control and monitor, 3 axes each. Its status word carries the drive-on flag and the segment index.
- **Housekeeping:** 10 Hz, `imu_hk.bin`.

The first and last 5 s of every segment are skipped: the controller needs time to settle after each level change.

---

## 3. The profile: units, slopes and grms

### 3.1 Why g²/Hz?

Random vibration has no amplitude and no frequency. It has a *distribution of power over frequency*. The acceleration spectral density (ASD, also called the PSD) $P(f)$ is the mean-square acceleration per hertz of bandwidth:

```math
\overline{a^2} = \int_0^\infty P(f)\,df \qquad [\mathrm{g^2}] = \int [\mathrm{g^2/Hz}]\,[\mathrm{Hz}]
```

So **grms is the square root of the area under the PSD**. Because $a$ is zero-mean, the rms equals the standard deviation $\sigma$. The spectrum is one-sided ($f \ge 0$), which is the shaker-world convention. See the [noise test guide §3.3](noise_test_guide.md#33-one-sided-vs-two-sided-spectra-the-2-trap) for the one-sided vs two-sided trap.

### 3.2 Breakpoints and dB/octave

Profiles are tables of breakpoints. Between breakpoints, the PSD is a straight line *on log-log axes*, which is a power law:

```math
P(f) = P_1\left(\frac{f}{f_1}\right)^{n}, \qquad n = \frac{\ln(P_2/P_1)}{\ln(f_2/f_1)}
```

Slopes are quoted in dB per octave, where one octave is a doubling of frequency:

```math
\text{slope} = 10\log_{10}\frac{P(2f)}{P(f)} = 10\log_{10}(2^n) = 3.01\,n \ \ \mathrm{dB/oct}
```

So +3 dB/oct means $n = 1$ (PSD proportional to $f$), and −6 dB/oct means $n = -2$. Use **10** log, not 20 log, because a PSD is already a power-like quantity (g²).

![Random vibration profiles](figures/vibe_profiles.png)

| profile | breakpoints (Hz, g²/Hz) | slopes | grms |
|---|---|---|---|
| NAVMAT P-9492 screen | 20, 0.01 · 80, 0.04 · 350, 0.04 · 2000, 0.007 | +3 / 0 / −3 dB/oct | 6.06 |
| GEVS component qual (≤ 22.7 kg) | 20, 0.026 · 50, 0.16 · 800, 0.16 · 2000, 0.026 | +6 / 0 / −6 dB/oct | 14.1 |
| GEVS component acceptance | qual − 3 dB (PSD halved) | same | 10.0 |

A −3 dB change halves the PSD, which divides grms by √2. So qual 14.1 becomes acceptance 10.0. The ramp steps in this test, −12/−9/−6/−3 dB, therefore give grms of ¼, 0.35, ½ and 0.71 of full level.

### 3.3 Integrating a segment exactly

Integrate the power law from $f_1$ to $f_2$:

```math
A = \int_{f_1}^{f_2} P_1\left(\frac{f}{f_1}\right)^{n} df =
\begin{cases}
\dfrac{P_1 f_1}{n+1}\left[\left(\dfrac{f_2}{f_1}\right)^{n+1} - 1\right], & n \ne -1\\[2ex]
P_1 f_1 \ln\dfrac{f_2}{f_1}, & n = -1
\end{cases}
```

The $n = -1$ case (−3 dB/oct) is not a curiosity: NAVMAT's top segment is exactly that.

**Worked example (NAVMAT):**

| segment | $n$ | area (g²) |
|---|---|---|
| 20 → 80 Hz, +3 dB/oct | +1 | $\frac{0.01 \cdot 20}{2}(4^2 - 1) = 1.50$ |
| 80 → 350 Hz, flat | 0 | $0.04 \cdot 270 = 10.80$ |
| 350 → 2000 Hz, −3 dB/oct | −1 | $0.04 \cdot 350 \cdot \ln(5.714) = 24.40$ |
| **total** | | **36.70 g² → 6.06 grms** |

Two-thirds of the energy is above 350 Hz, even though the PSD is lower there, because that segment is wide. This is why the 300 Hz output filter of the IMU matters so much (§7.4).

### 3.4 Velocity and displacement (shaker limits)

Dividing by $(2\pi f)^2$ once gives velocity, and twice gives displacement. Their PSDs are $P/(2\pi f)^2$ and $P/(2\pi f)^4$, times $g^2$. Low frequencies dominate the displacement. For NAVMAT:

- velocity: 0.053 m/s rms;
- displacement: 0.19 mm rms, about 1.2 mm peak-to-peak at ±3σ.

That is well inside any shaker's stroke. Profiles that start at 5 Hz are where stroke limits bite.

---

## 4. Statistics of random vibration

The controller produces **Gaussian** random vibration. The instantaneous acceleration follows a normal distribution with $\sigma = $ grms:

| level | fraction of time beyond it |
|---|---|
| ±1σ | 31.7 % |
| ±2σ | 4.6 % |
| ±3σ | 0.27 % |
| ±4.5σ | 6.8 × 10⁻⁶ |

Peaks of 4 to 5σ happen many times in a 5-minute run at 8 kHz. This is why **sensor range must be judged against σ, not grms**. Rule of thumb: the range should be at least 5× the grms at the IMU, *including fixture amplification*.

How the analysis checks the drive is Gaussian:

- **Kurtosis** $\beta_2 = \langle a^4\rangle / \sigma^4$ is 3 for a Gaussian. Higher values mean heavier tails: the controller is clipping, or the signal has impacts, rattles or a loose part.
- **Crest factor** is peak/σ. For a few million Gaussian samples, it lands around 5 to 5.5.
- **Sigma clipping.** Controllers can limit the drive at some multiple of σ to protect the shaker. Clipping below about 3σ makes the test gentler than the profile claims, so check the controller setting against the governing standard.

In this dataset, kurtosis is 3.00 to 3.01 and the crest factor is 5.2 to 5.5 on all three runs (`vibe_input.png`, third row).

---

## 5. Controlling and verifying the input

### 5.1 Estimating the PSD (Welch)

The controller, and this analysis, estimate $P(f)$ the same way:

1. Cut the record into segments of $N$ samples, overlapping by 50 %.
2. Apply a Hann window to each segment and take its FFT.
3. Average the $|X|^2$ values.

The line spacing is $\Delta f = f_s/N$. Here $N = 4096$ at 8 kHz, so $\Delta f$ = 1.95 Hz.

Each averaged segment contributes about 2 degrees of freedom (DOF), from the real and imaginary parts. The estimate $\hat P$ then follows a scaled chi-square distribution:

```math
\frac{\nu\,\hat P}{P} \sim \chi^2_\nu, \qquad
\text{90\% interval: } \frac{\nu \hat P}{\chi^2_{\nu,\,0.95}} \le P \le \frac{\nu \hat P}{\chi^2_{\nu,\,0.05}}
```

This is the same rule as the Allan "how long to run" rule in [noise test §5.4](noise_test_guide.md#54-how-long-to-run-the-test): more averages give a tighter estimate.

| DOF | 90 % interval |
|---|---|
| 120 | −0.87 / +0.98 dB |
| 2294 (this analysis, 294 s at full level) | ±0.2 dB |

**The trade-off.** A finer $\Delta f$ resolves resonances better but gives fewer averages, so each line is noisier. Controllers resolve this with a fixed $\Delta f$, often 1.25 to 5 Hz, and a fixed DOF, often 100 to 200, for the running control estimate.

### 5.2 Tolerances

The control PSD must stay within a band around the reference. A widely used set, from MIL-STD-810H Method 514.8 as summarized by Vibration Research, is:

- **PSD:** ±3 dB below 500 Hz, ±6 dB from 500 to 2000 Hz.
- **Overall grms:** within ±10 %.
- **Cross-axis:** motion on the two un-driven axes below 50 % of the drive axis below 500 Hz. Fixtures and slip tables never move in only one direction.

The analysis checks all three. It reports the fraction of lines inside the band and the largest deviation (`vibe_input.png`, first row). In this dataset, 100 % of lines are in tolerance and the worst line is off by 3 dB. That worst line is at the 20 Hz breakpoint, where the drive's skirt is steep. Cross-axis motion is 10 % (−20 dB).

### 5.3 Control strategy

Single-point control holds one accelerometer to the profile. Multi-point control combines several accelerometers:

- **average control** holds their average to the profile;
- **extremal control** holds the largest of them at each line.

Multi-point control is used when the fixture has resonances, so that no point is badly over-tested. In this simulated test, control is single-point on the table.

---

## 6. The fixture: transmissibility and Miles' equation

The IMU sits on a fixture, not on the table. Model the fixture plus IMU as a single-degree-of-freedom (SDOF) mass on a spring and damper, driven at its base. The absolute response of the mass divided by the base acceleration is the **transmissibility**:

```math
T(f) = \frac{1 + j\,2\zeta r}{1 - r^2 + j\,2\zeta r}, \qquad r = \frac{f}{f_n},\quad \zeta = \frac{1}{2Q}
\qquad\Rightarrow\qquad |T(f_n)| = \sqrt{1 + Q^2} \approx Q
```

![SDOF transmissibility](figures/sdof_transmissibility.png)

- **Below** $f_n$: $|T| \to 1$. The fixture is rigid and the IMU sees the table.
- **At** $f_n$: the input is amplified by about $Q$. Bolted aluminum fixtures typically have Q of 5 to 30.
- **Above** $\sqrt2 f_n$: $|T| < 1$, so the fixture isolates.

**Measuring it.** The H1 estimator gives the transmissibility from control ($x$) to monitor ($y$), using the averaged cross- and auto-spectra. The coherence tells you where the estimate is trustworthy, meaning where the input has energy:

```math
H_1(f) = \frac{G_{xy}(f)}{G_{xx}(f)}, \qquad
\gamma^2(f) = \frac{|G_{xy}|^2}{G_{xx} G_{yy}} \in [0, 1]
```

**Miles' equation.** If an SDOF with a lightly damped resonance sits on a PSD that is roughly flat near $f_n$, then $\int |T|^2 df \approx \frac{\pi}{2} f_n Q$. The response is dominated by the resonance:

```math
g_{\mathrm{rms,\,response}} \approx \sqrt{\frac{\pi}{2}\, f_n\, Q\, P(f_n)}
```

For example, a fixture mode at 1000 Hz with Q = 10 under NAVMAT ($P$ = 0.014 g²/Hz there) would put about **15 grms** on the IMU. That is 2.4× the 6.06 grms the controller reports.

**This dataset:**

- The fixture modes sit above the test band: 2200 Hz with Q 8 on X and Y, and 2600 Hz with Q 10 on Z. This is the usual design goal: keep the first fixture mode above the top of the profile.
- The rising skirt below $f_n$ still amplifies the upper part of the band. The monitor reads **8.79 grms on X and Y (+45 %)** and **7.27 grms on Z (+20 %)**, while the control reads 6.06.
- The SDOF fit to the in-band H1 recovers fn and Q exactly (`vibe_input.png`, last row).
- This is why every IMU analysis below uses the **monitor**, not the control.

---

## 7. How vibration gets into an IMU

The IEEE accelerometer model (IEEE 1293) writes the output as a power series in the input acceleration $a$:

```math
\text{output} = K_1\left(K_0 + a + K_2 a^2 + K_3 a^3 + \dots\right) + \text{noise}
```

The gyro standards (IEEE 952, IEEE 1431) add terms for acceleration sensitivity: a linear g-sensitivity and a g²-sensitivity.

For zero-mean vibration $a(t)$, every **odd** term averages to zero. Every **even** term leaves a mean, a DC shift:

```math
\langle a \rangle = 0, \qquad \langle a^2\rangle = \sigma^2 = g_{\mathrm{rms}}^2 \ne 0
```

That non-zero mean is vibration rectification. Everything in §7.1 to §7.3 follows from it.

### 7.1 Accelerometer vibration rectification error (VRE)

Apply $y = a + K_2 a^2$ with $a$ Gaussian of standard deviation $\sigma$. The mean output shift is:

```math
\Delta = K_2\,\sigma^2 \qquad[\mu g] = [\mu g/g^2]\cdot[g^2]
```

$K_2$ in µg/g² is the **vibration rectification coefficient**, sometimes written VRC. $\Delta$ itself is the **VRE**. Datasheets quote either one. Read the units, and check which grms the number was measured at.

**How it is measured.** Plot the mean shift (each level minus the quiet baseline) against the monitor $\sigma^2$ for every level in the ramp. Fit a line through the origin. The slope is $K_2$. A least-squares slope through the origin is $\hat K_2 = \sum x_i y_i / \sum x_i^2$.

Five levels (−12 to 0 dB) span a 16:1 range in g², so the fit tests the square law as well as measuring it. Curvature in the points means another mechanism is at work, such as clipping or a resonance.

**This dataset** (`vibe_rectification.png`, top row):

| run | estimated $K_2$ (µg/g²) | truth | shift at full level |
|---|---|---|---|
| X | 15.0 | 15 | ≈ 1.2 mg at 77 g² |
| Y | 26.2 | 25 | ≈ 1.9 mg |
| Z | 20.0 | 20 | ≈ 1.0 mg |

A 1 to 2 mg error *on average* is about 50× this sensor's bias instability (15 to 25 µg). Averaging does not remove it: in a navigation system it integrates straight into velocity error.

Other mechanisms that rectify, which this simulation leaves out except for clipping:

- **Asymmetric clipping.** If the range is ±40 g, a +4.5σ peak at 9 g rms is cut. An offset or asymmetry turns that into a mean. The analysis flags over-range samples.
- **Asymmetric damping or squeeze-film effects** in the proof mass.
- **Mechanical resonances inside the sensor or package** that bring out-of-band energy into the sense direction.

### 7.2 Over-range

Range is judged against σ at the IMU (§4). For X and Y, the monitor is 8.79 grms against a 40 g range, which is 4.55σ. Gaussian statistics predict $2\,Q(4.55) \approx 5\times10^{-6}$ of samples beyond that. That is about a dozen samples in a 300 s run at 8 kHz, and the analysis finds 16. It reports this as a **WARN**, not a FAIL: a handful of clipped samples barely move the mean. Hundreds would be a range problem.

### 7.3 Gyro g-sensitivity and g²-sensitivity: IPG vs OPG

A MEMS Coriolis vibratory gyro (CVG) is a vibrating proof mass. An acceleration along the sense axis looks like a Coriolis force to it. Two error terms follow:

- **Linear g-sensitivity $G_1$** (°/h/g). The output follows the vibration $a(t)$ itself. It averages to zero, but it adds noise at the vibration frequencies. In `vibe_response.png`, the Z run shows the gyro X and Y noise roughly doubling between 20 and 200 Hz.
- **g²-sensitivity $G_2$** (°/h/g²). This term rectifies like $K_2$: $\Delta\Omega = G_2\,\sigma^2$.

**Why the IPGs see board-Z vibration.** In an in-plane gyro (IPG), the Coriolis sense motion is out of the chip plane (see the [MEMS gyro primer](mems_gyro_primer.md)). An acceleration along board Z pushes the proof mass in exactly the sense direction. The out-of-plane gyro (OPG) senses in-plane, so it couples to in-plane X and Y acceleration instead. The simulated sensor reflects this:

- IPG X and Y gyros: $G_1$ = 60 °/h/g and $G_2$ = 0.8 °/h/g² from Z acceleration.
- OPG Z gyro: 20 °/h/g from X and Y acceleration.

**The gravity cross term.** On the shaker, the IMU also sits in 1 g of gravity, $u_0$. Expanding $(u_0 + a)^2 = u_0^2 + 2u_0 a + a^2$ shows that the g²-term produces an extra *linear* coupling, $2G_2u_0$. On the vertical run, the effective linear sensitivity is therefore:

```math
G_{1,\mathrm{eff}} = G_1 + 2\,G_2\,u_0 = 60 + 2(0.8)(-1) = 58.4\ ^\circ\mathrm{/h/g}
```

The FRF from monitor to gyro measures 58.4 and 58.1 °/h/g. It measures the *effective* value, not $G_1$. To separate the two, you would repeat the run at a different orientation.

**This dataset** (`vibe_rectification.png`, middle row):

- **Z run:** the IPGs read $G_2$ = 0.77 and 0.86 °/h/g² against a truth of 0.8, so about **40 °/h of rectified bias at full level**.
- **X and Y runs:** the shifts are a few °/h, which is close to the gyro's own drift over the run. Those slopes are uncertain to about ±0.1 °/h/g². The rectification plot shows this as scatter around the fitted line.

### 7.4 Aliasing through the output filter

The sensing element sees the whole vibration spectrum, up to 2000 Hz plus the fixture skirt. The IMU outputs at 1 kHz, so its Nyquist frequency is 500 Hz. Anything above 500 Hz that survives the output filter **folds back** into 0 to 500 Hz. Content near 1 kHz folds to DC.

![Aliasing through the output filter](figures/vibe_aliasing.png)

In this simulated IMU:

- The output filter is a 4th-order Butterworth at 300 Hz. At 1000 Hz it attenuates by only about 44 dB.
- The fixture puts about 0.022 g²/Hz on the IMU at 1 kHz. The images at 1 kHz ± f (and, more weakly, 2 kHz ± f) fold onto the band near DC, adding up to about 2 × 10⁻⁶ g²/Hz.
- That is a flat floor of **≈ 1.4 mg/√Hz**, against **≈ 70 µg/√Hz** with the shaker off. It is about 20× the quiet noise, at frequencies where the shaker puts *nothing* (below 20 Hz).
- `vibe_response.png`, top row, shows the floor on the drive axis and, at 10 % level, on the cross axes.

Aliased vibration is not a bias: it averages out. It does raise the noise seen by a navigation filter, and it can beat against the drive frequency of the MEMS gyro. **Lessons:**

- Check the IMU's filter against the vibration spectrum, not only against the bandwidth you need.
- Prefer a high internal rate plus a steep digital decimation filter.

The **accelerometer FRF** (monitor to IMU output, `vibe_response.png`, rows 3 and 4) measures this filter directly:

- −3 dB at 300 Hz;
- phase falling to −250° by 500 Hz;
- a group delay of **1.46 ms**, fitted between 40 and 160 Hz, against a truth of 1.46 ms.

The delay matters when IMU data is fused with other sensors.

### 7.5 What this simulation leaves out

Real MEMS gyros have drive and sense modes at roughly 10 to 50 kHz. Vibration at or near those frequencies, or at their difference frequency, rectifies strongly. That is why some vehicle profiles extend to 5 to 10 kHz, and why the gyro's drive frequency belongs in the test plan.

Also left out:

- package and PCB resonances above 2 kHz;
- cable whip;
- temperature rise from the shaker. Here the lab and the IMU stay at a steady temperature.

### 7.6 Pre/post shift and its noise floor

Some vibration damage is permanent: a bond relaxes, a die shifts in its adhesive, a connector moves. The test detects it by comparing the quiet bias after vibration with the quiet bias before. The simulated scenario plants a real **+80 µg shift on accel Z after the Z run**.

The catch: the sensor's own bias wanders between the two quiet periods, through flicker noise (B) and random walk (K). The analysis estimates that floor by Monte Carlo of the noise model, with the same windows and no real shift:

| | 1σ shift floor with no real shift | limit |
|---|---|---|
| accel | 32 to 50 µg | 100 µg |
| gyro | 1.8 to 2.7 °/h | 5 °/h |

Both limits are *inside* 3σ of the noise floor. Consequences:

- The planted 80 µg shift (measured as 96 µg) cannot be told apart from drift.
- The Y run, with no planted shift, shows −95 µg on accel Z purely from noise.
- The analysis therefore reports **WARN: limit below 3σ, not resolvable** on every run.

How to fix it in a real test:

- lengthen the quiet records;
- control temperature;
- run several pre/post cycles;
- or set the shift limit from the noise test's Allan deviation at the gap length.

---

## 8. The analysis outputs and how to read them

Run `python -m analysis.vibe data/vibe_navmat`. Each figure has one column per run (X, Y, Z).

### 8.1 `vibe_input.png`: was the test what it claimed?

![vibe_input.png from this dataset](figures/vibe_report_input.png)

1. **Control PSD vs profile.**
    - The gray band is the tolerance; the dashed line is the reference.
    - Thin lines are the cross-axes.
    - The title gives the percentage of lines in tolerance and the DOF.
2. **grms vs time.** 1 s windows of control (blue), monitor (orange) and cross-axis rss (gray). The ramp steps should be 3 dB apart: the grms ratio is $10^{3/20}$ = 1.41. The quiet periods should read zero.
3. **Amplitude PDF** on a log scale against a Gaussian. Departures in the tails show clipping or impacts. The title gives kurtosis, skew and crest factor.
4. **Fixture transmissibility.**
    - |H1| from monitor to control, with the SDOF fit, and coherence on the right axis.
    - Lines are drawn only where coherence > 0.5. Above 2 kHz there is no drive, so H1 is meaningless there.
    - The title gives the monitor grms and the amplification.

### 8.2 `vibe_response.png`: what the IMU did

![vibe_response.png from this dataset](figures/vibe_report_response.png)

1. **Accelerometer PSD** for the monitor (the input) and the IMU, at full level and quiet. Look for:
    - the filter roll-off before Nyquist;
    - the aliased floor below 20 Hz (§7.4);
    - cross-axis leakage.
2. **Gyro ASD**, full level (solid) vs quiet (dashed). Where solid rises above dashed, vibration is coupling in, through $G_1$ and aliasing. The title gives $|G_1|$ from the FRF.
3. **Accelerometer FRF magnitude and coherence.** Coherence near 1 from 20 to 450 Hz means the estimate is clean.
4. **Phase with the fitted pure delay.** A straight line on a linear frequency axis means pure delay; the curvature near 300 Hz is the filter's phase.

### 8.3 `vibe_rectification.png`: errors that do not average out

![vibe_rectification.png from this dataset](figures/vibe_report_rectification.png)

1. **Accelerometer mean shift vs monitor g²** for all levels. Lines are slopes through the origin. The legend gives each slope next to its truth.
2. **The same for the gyros.** Expect big IPG slopes on the Z run and small ones elsewhere (§7.3).
3. **Pre/post shift as % of the limit.** Solid bars are accel, hatched bars are gyro. The gray boxes are the ±3σ noise floor (§7.6): a bar inside its gray box is not a detectable shift.

### 8.4 `vibe_checks.png` and `report.txt`

Nine checks per run:

1. counters
2. grms tolerance
3. PSD tolerance
4. cross-axis
5. over-range
6. Gaussian drive
7. accel VRE limit
8. gyro g² limit
9. pre/post shift

Outcomes are PASS, WARN or FAIL. A WARN means look closer, not stop the test.

---

## 9. Results vs truth (this dataset)

| quantity | X run | Y run | Z run | truth |
|---|---|---|---|---|
| control grms | 6.06 | 6.05 | 6.06 | 6.06 |
| monitor grms | 8.79 | 8.77 | 7.27 | (fixture) |
| fixture fn / Q (fit) | 2200 / 8.0 | 2200 / 8.0 | 2600 / 10.0 | 2200/8, 2600/10 |
| accel $K_2$ drive axis (µg/g²) | 15.0 | 26.2 | 20.0 | 15 / 25 / 20 |
| IPG $G_2$ from Z (°/h/g²) | | | 0.77, 0.86 | 0.8, 0.8 |
| IPG $G_{1,\mathrm{eff}}$ from Z (°/h/g) | | | 58.4, 58.1 | 58.4 |
| OPG $G_1$ from X / Y (°/h/g) | 19.7 | 19.6 | | 20 |
| accel group delay (ms) | 1.46 | 1.46 | 1.46 | 1.46 |
| kurtosis | 3.00 | 3.00 | 3.01 | 3 |

What the simulation gets right, and what it teaches:

- The rectification coefficients come out within a few percent because the ramp gives five well-spread levels.
- The small $G_2$ terms on the X and Y runs (0.05 to 0.3 °/h/g²) are near the gyro's drift floor and come out with large scatter.
- The pre/post shift is the hardest quantity to measure, for the reasons in §7.6.

---

## 10. Best-practice checklist

- [ ] Profile, tolerances, duration per axis and axis order agreed and written down. State which standard governs.
- [ ] grms computed exactly (§3.3). Displacement and velocity checked against the shaker's limits (§3.4).
- [ ] Monitor accelerometer mounted next to the IMU on the same fixture face, recorded at ≥ 2.5× the top profile frequency (here 8 kHz).
- [ ] Fixture survey done first: low-level sine sweep or random, transmissibility measured, first mode known. Miles estimate made for any in-band mode (§6).
- [ ] IMU range checked against **5σ at the monitor**, not control grms (§4, §7.2).
- [ ] IMU output filter and rate checked against the vibration spectrum for aliasing (§7.4).
- [ ] Quiet records before and after, long enough that the shift limit is ≥ 3σ of the bias drift (§7.6). Use the noise-test Allan deviation to size them.
- [ ] Ramp in 3 dB steps, logging each step. The steps double as the rectification fit.
- [ ] Time-synchronize the IMU and the DAQ, for example with a shared trigger or PPS. The FRF phase and delay depend on it.
- [ ] Analyze with the **monitor** as the input. Report $K_2$ and $G_2$ with their fit residuals, not only the shift at full level.
- [ ] Inspect the hardware afterwards (fasteners, connectors), then repeat a short noise test.

---

## 11. How this maps onto the repository

| file | what it does |
|---|---|
| `scenarios/vibe_navmat.json` | profile, tolerances, schedule, fixture, IMU vibration model (K2, G1, G2, filters, ranges), planted shift, limits |
| `imusim/vibe.py` | profile math (`profile_psd`, `segment_slopes`, `profile_grms`), FIR shaping and Gaussian synthesis, SDOF FRF, IMU vibration model, writes `run_X/Y/Z` |
| `imusim/formats.py` | `VIB_DTYPE`: 40 B DAQ record, `ctrl_g[3]`, `mon_g[3]` |
| `analysis/vibe.py` | every number: input verification, PDF, H1 and fit, level table, rectification fits, shift and its noise floor, response PSDs, FRF, checks |
| `analysis/vibe_plots.py` | the four PNGs described in §8 |
| `tests/test_vibe.py` | grms of NAVMAT and GEVS, slopes, synthesis vs profile, SDOF peak and Miles integral, square-law rectification |

---

## 12. References

**IEEE standards** (paywalled; IEEE Xplore):

- **IEEE Std 1293-2018**, *Specification Format Guide and Test Procedure for Linear Single-Axis, Nongyroscopic Accelerometers*. Defines the accelerometer model equation (K0, K1, K2 …) and vibration rectification testing: <https://standards.ieee.org/ieee/1293/5590/>
- **IEEE Std 1431**, *Specification Format Guide and Test Procedure for Coriolis Vibratory Gyros*. Covers the g- and g²-sensitivity of MEMS (CVG) gyros and their tests: <https://standards.ieee.org/ieee/1431/3519/>
- **IEEE Std 952-2020**, *Specifying and Testing Single-Axis Interferometric Fiber Optic Gyros*. Model equation with acceleration-sensitive terms and environmental test structure: <https://standards.ieee.org/ieee/952/7496/>
- **IEEE Std 528-2019**, *Inertial Sensor Terminology*. Defines vibration rectification error, g-sensitivity and related terms: <https://standards.ieee.org/ieee/528/7292/>

**Test standards and profiles:**

- **NAVMAT P-9492**, *Navy Manufacturing Screening Program* (1979). The 6.06 grms random screening profile: <https://everyspec.com/USN/NAVY-General/NAVMAT_P-9492_28720/>
- **GSFC-STD-7000B**, *General Environmental Verification Standard (GEVS)*, NASA Goddard (2021). Component random vibration qualification and acceptance levels: <https://standards.nasa.gov/system/files/tmp/GSFC-STD-7000B_Approved_Admn%20Ext.pdf>
- **NASA-STD-7001B**, *Payload Vibroacoustic Test Criteria*. Minimum workmanship levels, test tolerances and margins: <https://standards.nasa.gov/sites/default/files/standards/NASA/B/0/nasa-std-7001b.pdf>
- **MIL-STD-810H**, Method 514.8 *Vibration*. The tolerances in §5.2 are from Vibration Research's comparison of aerospace standards: <https://vibrationresearch.com/wp-content/uploads/2020/04/Aerospace-Standards-Consistant-Testing.pdf>

**Application notes and books:**

- Analog Devices, *Vibration Rectification in MEMS Accelerometers*. VRE and VRC in µg/g², mechanisms and measurement: <https://www.analog.com/en/resources/technical-articles/vibration-rectification-in-mems-accelerometers.html>
- J. S. Bendat, A. G. Piersol, *Random Data: Analysis and Measurement Procedures*, 4th ed., Wiley (2010). Welch PSD, chi-square confidence, H1 and coherence.
- T. Irvine, *Vibrationdata* tutorials. Miles' equation, SDOF transmissibility, profile integration, with worked examples: <https://www.vibrationdata.com/>
