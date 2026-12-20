# MEMS gyroscope primer: IPGs, OPGs and the proof mass

This primer explains how the gyros in this project work: two **in-plane gyros (IPG)** for X and Y, and one **out-of-plane gyro (OPG)** for Z, each a separate chip mounted flat on the board. It covers the axes, the vibrating proof mass, the equations of motion, the readout, and where the errors in the [noise-test guide](noise_test_guide.md) come from.

Every formula comes with the reasoning behind it. Every magnitude is worked out for one illustrative **reference device** (§2.1), so you can see how small the signals really are. Those numbers are typical of the field, not the spec of any particular chip.

---

## 1. The three axes of a vibratory gyro

![IPG and OPG axes](figures/gyro_axes.png)

Every Coriolis vibratory gyro (CVG) has three mutually orthogonal axes:

| Axis | Symbol | What it is | Other names you'll see |
|---|---|---|---|
| **Input axis** | IA | The axis of the **rotation being measured**. The gyro responds to the component of angular rate along IA, and (ideally) to nothing else. | sensitive axis, rate axis, "sense axis" (*ambiguous: see below*) |
| **Drive axis** | DA | The direction the proof mass is **deliberately vibrated**. | primary axis, primary mode, excitation axis |
| **Output axis** | OA | The direction of the **Coriolis-induced motion** that is measured. | secondary axis, sense axis, sense mode, pickoff axis, detection axis |

They are tied together by the cross product in the Coriolis force (§3):

```math
\hat{\mathbf e}_{OA} \parallel \hat{\mathbf e}_{IA}\times\hat{\mathbf e}_{DA},
\qquad
\hat{\mathbf e}_{IA} \parallel \hat{\mathbf e}_{DA}\times\hat{\mathbf e}_{OA}
```

**Where the names come from.** Classical spinning-wheel gyro terminology (as in IEEE 528) has an input axis, a spin reference axis and an output axis. In a vibratory gyro, the oscillating linear momentum of the drive takes the place of the spinning wheel's angular momentum. The Coriolis-driven secondary motion takes the place of the gimbal's precession about the output axis. Note that the "output axis" is a *mechanical* direction. The *electrical* output of the gyro is a measurement of rate about the **IA**.

> **"Sense axis" is ambiguous.** Datasheets often use it to mean the IA, the axis the gyro is sensitive to. MEMS design papers usually use it to mean the OA, the direction the sense mode moves. This project uses **IA** and **OA** to avoid the confusion. The noise-test guide's "IPG / OPG" classification is by **IA**.

### 1.1 The axes of the two designs

| | IA (measured rotation) | DA (drive) | OA (Coriolis / sense motion) |
|---|---|---|---|
| **IPG** (X and Y chips) | in the chip plane | in the chip plane | **out of the plane** (normal to the chip) |
| **OPG** (Z chip) | normal to the chip | in the chip plane | in the chip plane |

The two IPG chips are the same design. The Y chip is the X chip rotated +90° about the board normal. That maps (IA, DA, OA) = (x, y, z) to (y, −x, z). The cross-product relation still holds, because a rotation preserves it.

---

## 2. The proof mass: the thing that moves back and forth

### 2.1 What it is

The proof mass is a plate of silicon released from the substrate so it can move, held only by thin flexible beams (the *suspension*). It is usually **single-crystal silicon** from a silicon-on-insulator (SOI) or thick epitaxial layer.

- **Perforated with etch holes,** a few µm across on a regular grid. The holes let the etchant reach underneath to release the plate. They also reduce air damping and mass.
- **Fringed with comb fingers or plate electrodes** that drive it and sense its position.
- **Sealed in a vacuum cavity** (wafer-level capped) so the air doesn't damp the vibration.

**Reference device** used for all the numbers in this document:

| Quantity | Symbol | Value | How it's obtained |
|---|---|---|---|
| Plate size | | 0.5 mm × 0.5 mm × 30 µm, 60 % solid after holes | |
| Mass | $m$ | ≈ **10 µg** (1.0 × 10⁻⁸ kg) | $\rho V$ with ρ_Si = 2330 kg/m³ |
| Drive frequency | $f_d$ | 20 kHz ($\omega_d = 1.26\times10^5$ rad/s) | above audio and most vibration |
| Drive amplitude | $x_d$ | 10 µm | |
| Quality factor | $Q$ | 10 000 | vacuum package |
| Sense frequency split | $\Delta f$ | 200 Hz (or 0 if mode-matched) | |
| Sense gap | $g_0$ | 2 µm | |
| Sense capacitance | $C_0$ | ≈ 1 pF | |

### 2.2 The suspension sets the resonant frequency

Each mode behaves like a mass on a spring, with resonant frequency

```math
f = \frac{1}{2\pi}\sqrt{\frac{k}{m}}
\qquad\Rightarrow\qquad
k = m\,(2\pi f)^2 = 158\ \text{N/m for the reference device}
```

The springs are beams. A beam fixed at one end and guided at the other (so the end translates without rotating) has stiffness $k = 12EI/L^3$. Here $E$ is Young's modulus (≈ 169 GPa for silicon along ⟨110⟩), $L$ is the length, and $I$ is the second moment of area, which depends on the **direction of bending**:

```math
k_{\text{in-plane}} = \frac{E\,h\,w^3}{L^3}
\qquad\qquad
k_{\text{out-of-plane}} = \frac{E\,w\,h^3}{L^3}
```

The symbols are beam width $w$ (in the chip plane, drawn by lithography) and thickness $h$ (set by the silicon layer). These two formulas explain most of the difference between IPGs and OPGs:

- **Reference device:** four beams with $w$ = 5 µm, $h$ = 30 µm, $L$ ≈ 250 µm give the 158 N/m in-plane (20 kHz).
    - The *same* beams bending out of plane are $(h/w)^2 = 36\times$ stiffer, about 5 700 N/m.
    - That puts the out-of-plane mode near **120 kHz**.
- **For the IPG,** the sense mode is out of plane and must sit near 20 kHz too. So it needs a *different* suspension, such as torsion bars or thinner/longer out-of-plane flexures.
- **Process sensitivity.** Since $f \propto \sqrt{k} \propto w^{3/2}$ (in-plane) or $h^{3/2}$ (out-of-plane):

```math
\frac{\delta f}{f} \approx \tfrac32\,\frac{\delta w}{w}\ \ (\text{in-plane}),\qquad
\frac{\delta f}{f} \approx \tfrac32\,\frac{\delta h}{h}\ \ (\text{out-of-plane})
```

- **OPG:** both drive and sense are in-plane, so both scale with $w$. A width error shifts *both* frequencies almost equally, and the **split $\Delta f$ is fairly stable** from chip to chip.
    - **IPG:** drive scales with $w$, sense with $h$. These are independent process variables, so the **split varies from chip to chip**. A 1 % thickness error moves the sense mode by about 1.5 % (≈ 300 Hz at 20 kHz), bigger than the whole design split. This is why IPGs usually need electrostatic frequency trimming (§7.1), and why your X and Y IPG chips won't be identical.

### 2.3 How it is arranged: frames and tuning forks

Real designs rarely use a single plate moving in two directions. Common arrangements:

- **Decoupled frames.** A *drive frame* moves only along DA and a *sense frame* only along OA. The proof mass is connected so it moves in both. The drive electrodes then see no sense motion and the sense electrodes see no drive motion. This greatly reduces the mechanical cross-coupling that causes quadrature error (§8).
- **Tuning fork (two or four masses driven in anti-phase).** Their Coriolis forces are opposite, but a linear acceleration (gravity, vibration) pushes them the same way. Reading the *difference* rejects acceleration while doubling the Coriolis signal. It also balances momentum, so less energy leaks into the package.
- **Torsional ("see-saw") sense for IPGs.** The Coriolis motion is a rotation of the mass about an in-plane axis. Electrodes under each side of the pivot then give a differential signal, which is otherwise hard to get for out-of-plane motion with electrodes on only one side.

### 2.4 How hard it is driven

The drive is sinusoidal at resonance, $x(t) = x_d\sin\omega_d t$:

| Quantity | Formula | Reference device |
|---|---|---|
| Peak velocity | $x_d\,\omega_d$ | **1.26 m/s** |
| Peak acceleration | $x_d\,\omega_d^2$ | 1.6 × 10⁵ m/s², about **16 000 g** |
| Drive force needed at resonance | $k\,x_d/Q_d$ | **0.16 µN** |
| Peak kinetic energy | $\tfrac12 m (x_d\omega_d)^2$ | 8 nJ |

Some points to notice:

- The mass moves at walking speed, back and forth 20 000 times a second, with accelerations far beyond anything the IMU will measure.
- Only 0.16 µN is needed because the high Q stores the energy: each cycle only has to replace the 1/Q that is lost.
- A comb drive provides that easily. With 100 fingers, 30 µm tall and with 2 µm gaps, $dC/dx \approx 2.7\times10^{-8}$ F/m. With 10 V DC and 1 V AC the force is $F = (dC/dx)V_{DC}v_{ac} \approx 0.27$ µN.

### 2.5 The forces on the mass, side by side

| Force | Formula | Reference device |
|---|---|---|
| Spring force at full drive stroke | $k x_d$ | 1.6 mN |
| Drive force | $k x_d / Q$ | 160 nN |
| Weight (1 g) | $m g$ | 98 nN |
| Coriolis force at 1 °/s | $2 m \Omega x_d \omega_d$ | 0.44 nN |
| Coriolis force at Earth rate (15 °/h) | | 1.8 pN |
| Coriolis force at 1 °/h | | 0.12 pN |
| Thermal (Brownian) force noise | $\sqrt{4 k_B T\, m\omega/Q}$ | 0.046 pN/√Hz |

The whole art of a MEMS gyro is resolving a **0.1 pN** signal on a structure carrying **mN**-scale spring forces and **100 nN** gravity loads. Every error mechanism in §8 is some fraction of those big forces leaking into the tiny signal.

### 2.6 Damping and the vacuum

Air damping sets Q, and Q sets the drive power, the sense gain and the Brownian noise.

- **Lateral (in-plane) motion** shears a thin air film. That's relatively gentle (Couette damping).
- **Out-of-plane motion** toward an electrode a couple of µm away squeezes the air out sideways (**squeeze-film damping**). That's much stronger and grows roughly as $1/g_0^3$. The etch holes help by venting the film.

Squeeze-film damping is another reason the IPG's out-of-plane sense mode behaves differently, and why both designs need a good vacuum package. A slow vacuum leak over years shows up as a drift in Q, which changes scale factor and noise.


### 2.7 The combs: how the mass is pushed and watched

**Comb fingers** are the most recognizable feature of a MEMS gyro under a microscope. They're rows of interdigitated silicon fingers:

- **Rotor** fingers are attached to the moving mass (or frame).
- **Stator** fingers are anchored to the substrate.

A voltage between rotor and stator stores electrostatic energy in the capacitance between the fingers. That energy can **push** the mass, and the capacitance change can **measure** its motion. Combs come in two geometries, depending on which way the mass moves relative to the fingers:

![Comb drive and sense comb](figures/combs.png)

| Type | Motion relative to fingers | Capacitance | Main job | Used in this IMU for |
|---|---|---|---|---|
| **Area-varying** (longitudinal) comb | **along** the fingers; overlap changes | $C = \dfrac{2N\varepsilon_0 h\,(L_0+x)}{g}$, linear in $x$ | drive (actuation), drive pickoff | the **drive** of all three chips |
| **Gap-varying** (transverse) comb | **across** the fingers; gap changes | $C_\pm = \dfrac{N\varepsilon_0 h L}{g \mp y}$, nonlinear, very sensitive | sense, frequency tuning, force feedback | the **OPG's in-plane sense** |

$N$ is the number of rotor fingers, $h$ the finger height (thickness, into the page), $g$ the finger gap, and $L_0$ or $L$ the overlap. The factor 2 in the area-varying formula is because each rotor finger has a stator on both sides.

#### Why a comb, and not just a plate, for the drive

A parallel-plate actuator pulls harder as the gap closes ($F \propto 1/(g-y)^2$). It goes unstable ("pull-in") once the motion exceeds about $g/3$, so its stroke is limited to a fraction of a micron or so.

The drive needs **10 µm** of stroke. An area-varying comb delivers this, because its capacitance grows *linearly* with overlap:

- The force doesn't depend on position.
- The stroke is limited only by finger length, not by the gap.

That gives a large, clean, linear drive.

#### The force, from the energy

At constant voltage $V$, the electrostatic force is the derivative of the stored energy $U = \tfrac12 C V^2$:

```math
F_x = \frac{\partial U}{\partial x}\Big|_V = \frac12 V^2\frac{dC}{dx},
\qquad
\frac{dC}{dx} = \frac{2N\varepsilon_0 h}{g}
```

For the reference comb ($N$ = 100, $h$ = 30 µm, $g$ = 2 µm): $dC/dx$ = 2.7 × 10⁻⁸ F/m, and the static capacitance is about 0.53 pF with $L_0$ = 20 µm. Fringing fields add some tens of percent in practice.

**The force goes as V², which shapes how the comb is driven:**

- **Pure AC** $v_a\sin\omega t$ gives a force at **2ω** (and DC). To excite resonance at $\omega_d$ you'd drive at $\omega_d/2$.
- **DC bias + AC**, $V = V_{DC} + v_a\sin\omega t$:

```math
F = \tfrac12\frac{dC}{dx}\Big[\underbrace{V_{DC}^2 + \tfrac12 v_a^2}_{\text{DC}} + \underbrace{2V_{DC}v_a\sin\omega t}_{\text{at }\omega} - \underbrace{\tfrac12 v_a^2\cos 2\omega t}_{\text{at }2\omega}\Big]
```

  Only the ω term matters at resonance. The DC term just shifts the rest position slightly.
- **Push-pull:** two combs on opposite sides, one at $V_{DC}+v$ and one at $V_{DC}-v$. The DC and 2ω terms cancel, leaving

```math
F_{\text{net}} = 2\,V_{DC}\,v_a\,\frac{dC}{dx}\sin\omega t
```

  With 10 V DC and 1 V AC that's **0.53 µN**. That's comfortably more than the 0.16 µN the high-Q drive needs (§2.4), and it explains why drive voltages are only a few volts.

#### Watching the drive: pickoff combs and the motional current

A separate, biased comb measures the drive motion for the PLL and AGC (§5.1). As the overlap changes, its charge $q = C V_{DC}$ changes, giving a **motional current** proportional to *velocity*:

```math
i_{\text{mot}} = V_{DC}\,\frac{dC}{dx}\,\dot x
\qquad\Rightarrow\qquad
\hat i = V_{DC}\frac{dC}{dx}\,x_d\omega_d \approx 0.33\ \mu\text{A}
```

**Feedthrough** is the catch. The drive voltage also couples straight through stray capacitance, giving a current $\omega C_{\text{par}} v_a$ at the *same* frequency (≈ 0.07 µA through 0.5 pF at 1 V, 20 kHz). That's comparable to the motional signal and indistinguishable from it by frequency. Feedthrough corrupts the phase reference that demodulation relies on (§6.3), so designs fight it in several ways:

- physically separated drive and pickoff combs, with grounded shields
- differential pickoff
- driving at $\omega_d/2$ so the feedthrough lands at a different frequency than the motion

#### Sensing with a comb (OPG)

For the OPG's in-plane sense, each rotor finger sits between an S+ stator above and an S− stator below. A motion $y$ closes one gap and opens the other:

```math
\Delta C = C_+ - C_- = N\varepsilon_0 h L\left(\frac{1}{g-y} - \frac{1}{g+y}\right) \approx \frac{2N\varepsilon_0 h L}{g^2}\,y
```

- **Sensitivity goes as 1/g².** With $N$ = 100, $L$ = 100 µm, $g$ = 2 µm, $d\Delta C/dy$ ≈ 1.3 × 10⁻⁶ F/m. That's ~50× more than the area-varying comb, which is why gap-varying combs are used for the tiny sense motion.
- **The reference device's 1 °/s motion** (0.14 nm, §5.2) gives ≈ **180 aF**.
- **The differential pair** cancels common-mode errors such as temperature and package stress, and the second-order nonlinearity.
- **Frequency tuning:** the same comb's bias voltage gives the negative electrostatic spring of §6.2, which can trim the sense frequency or apply force feedback (§6.4).
- **Some designs use asymmetric gaps** (one narrow, one wide) so each rotor finger couples mainly to one stator.

#### Combs and the IPG

The IPG's sense motion is **out of plane**, which ordinary combs can't sense. The usual choices are:

- **Parallel plates under the mass:** the gap is the sacrificial layer, as in §6.1. This is the assumption in this document.
- **Vertical ("staggered") combs:** rotor and stator fingers are fabricated at different heights, so out-of-plane motion changes their vertical overlap. This is an area-varying comb turned on its side.

The IPG's *drive* is still a normal in-plane comb, and that creates an IPG-specific hazard: **comb levitation**.

- The substrate under the fingers is usually at a different potential from the rotor, so the fringing field above and below the fingers is unbalanced.
- This produces a small **out-of-plane force** that goes as each comb's voltage squared, like the drive force itself.
- With a single-sided drive ($V_{DC} + v_a\sin\omega t$), that force has a component at the drive frequency, ∝ $2V_{DC}v_a$. In a perfectly balanced push-pull drive, the drive-frequency parts of the two combs cancel. What's left comes from **mismatch between the two combs** (gaps, overlap, substrate potential), which fabrication never makes zero.
- For an IPG, out of plane is the **sense** direction. A force synchronous with the drive therefore lands directly on the sense mode.
- At resonance the drive voltage is in phase with the drive *velocity*, the same phase as the Coriolis force. So levitation shows up as **bias** rather than quadrature.
- Mitigations: a ground plane under the combs held at rotor potential, symmetric electrode layouts, and anti-phase (tuning-fork) masses whose levitation forces cancel in the differential readout.

The OPG has an in-plane counterpart. If fabrication leaves a rotor finger slightly off-centre between its stators, the drive comb also pushes sideways, along the OPG's OA, with a force proportional to the gap asymmetry. That's another drive-synchronous error force on the sense mode.

#### Practical limits of combs

- **Side instability:** across the fingers, a centred rotor finger is in an unstable equilibrium. The comb adds a *negative* transverse stiffness:

```math
k_{e,\perp} = -\frac{2N\varepsilon_0 h L_{\text{ov}} V^2}{g^3}
```

  That's ≈ −13 N/m at 20 µm overlap and 10 V, and −20 N/m at the 30 µm full-stroke overlap. The suspension's transverse stiffness must exceed this by a wide margin. That's why drive suspensions are folded beams, soft along the drive and stiff across it. It sets the maximum voltage and stroke.
- **Gap and aspect ratio:** force and sensitivity favour small gaps and tall fingers. The deep-etch process limits the aspect ratio (h/g ≈ 15 here), and gap variation across the wafer is a main source of chip-to-chip spread.
- **Charging:** charge trapped on oxide surfaces shifts the effective voltage, so force and electrostatic stiffness drift slowly. That's one source of long-term bias and scale-factor drift.
- **Damping:** area-varying combs mostly see slide-film damping (gentle). Gap-varying sense combs see squeeze-film between fingers, another reason for a good vacuum.

---

## 3. The Coriolis effect, from first principles

The proof mass position is measured in the chip's frame, which rotates with the IMU at angular rate $\boldsymbol\Omega$. Differentiating a vector twice in a rotating frame gives the inertial acceleration as:

```math
\mathbf a_{\text{inertial}} = \ddot{\mathbf r} + \underbrace{2\,\boldsymbol\Omega\times\dot{\mathbf r}}_{\text{Coriolis}} + \underbrace{\dot{\boldsymbol\Omega}\times\mathbf r}_{\text{Euler}} + \underbrace{\boldsymbol\Omega\times(\boldsymbol\Omega\times\mathbf r)}_{\text{centripetal}} + \mathbf a_{\text{frame}}
```

Here $\mathbf r$ is the mass displacement and $\dot{\mathbf r}$ its velocity relative to the chip. Each "extra" term appears because the reference axes themselves are turning.

- **Coriolis** is the one we want: proportional to Ω, and to the drive velocity.
- **Euler and centripetal** are proportional to the tiny displacement $\mathbf r$ (µm), not to the velocity. They are negligible except under violent angular acceleration.
- **Frame acceleration** (gravity, vibration) acts on the mass like any accelerometer's proof mass. The design has to reject it (§2.3).

Moved to the force side, the Coriolis term is a fictitious force $\mathbf F_c = -2m\,\boldsymbol\Omega\times\dot{\mathbf r}$. It's perpendicular to both the rotation and the velocity, which is where the IA–DA–OA triad comes from.

---

## 4. Equations of motion

With suspension stiffness $\mathbf K$, damping $\mathbf C$, drive force $\mathbf F_d$, and specific force $\mathbf f$ (what an accelerometer on the chip would read: +g upward when level):

```math
m\ddot{\mathbf r} + \mathbf C\dot{\mathbf r} + \mathbf K\mathbf r = \mathbf F_d - 2m\,\boldsymbol\Omega\times\dot{\mathbf r} - m\,\dot{\boldsymbol\Omega}\times\mathbf r - m\,\boldsymbol\Omega\times(\boldsymbol\Omega\times\mathbf r) - m\,\mathbf f
```

Keep only the drive and sense coordinates and drop the small Euler/centripetal terms.

**OPG** (IA = z, DA = x, OA = y):

```math
\begin{aligned}
m\ddot x + c_x\dot x + k_x x &= F_d(t) + 2m\Omega_z\dot y\\
m\ddot y + c_y\dot y + k_y y &= -2m\Omega_z\dot x
\end{aligned}
```

**IPG** (IA = x, DA = y, OA = z):

```math
\begin{aligned}
m\ddot y + c_y\dot y + k_y y &= F_d(t) + 2m\Omega_x\dot z\\
m\ddot z + c_z\dot z + k_z z &= -2m\Omega_x\dot y \;-\; m f_z
\end{aligned}
```

**Notice the $-m f_z$ term.** On a level board, **gravity acts directly along the IPG's sense (OA) direction.** It deflects the sense structure statically by

```math
z_g = -\frac{f_z}{\omega_z^2} \approx -\frac{9.81}{(1.26\times10^5)^2} \approx -0.6\ \text{nm}
```

That's four times larger than the sense motion produced by 1 °/s (§5)! It's at DC, not at $\omega_d$, so demodulation rejects it to first order. But it changes the electrode gap, and hence the electrostatic stiffness and sensitivity (§7.1). That is the main route to **g-sensitivity in IPGs**.

For the OPG on a level board, gravity is along IA, perpendicular to both of its working motions. It mainly loads parasitic out-of-plane modes.

The term $2m\Omega\dot{y}$ in the drive equation is the Coriolis back-reaction of the sense motion on the drive. It's tiny, and the drive loop absorbs it.

---

## 5. The drive mode and the sense response

### 5.1 Drive loop

The drive is held at resonance ($\omega_d = \sqrt{k_x/m}$) by two control loops:

- A **phase-locked loop (PLL)** tracks the resonance as temperature changes it. Silicon's frequency temperature coefficient is roughly −30 ppm/K.
- An **automatic gain control (AGC)** holds the amplitude $x_d$ constant.

The drive velocity $\dot x = x_d\omega_d\cos\omega_d t$ is the carrier the rate signal rides on, and it's the reference for demodulation (§6).

### 5.2 The sense mode is a driven oscillator

The Coriolis force on the sense mode is a sinusoid at the **drive** frequency whose amplitude is proportional to rate:

```math
F_c(t) = -2m\,\Omega\,x_d\,\omega_d\cos\omega_d t \qquad (\text{amplitude } 2m\Omega x_d\omega_d)
```

For a rate that changes slowly compared with $\omega_d$, the steady-state sense amplitude is the standard forced-oscillator response:

```math
y_0 = \frac{2\,\Omega\,x_d\,\omega_d}{\sqrt{(\omega_s^2-\omega_d^2)^2 + (\omega_d\omega_s/Q_s)^2}},
\qquad
\tan\varphi = \frac{\omega_d\omega_s/Q_s}{\omega_s^2-\omega_d^2}
```

![Sense response](figures/sense_response.png)

Two operating choices follow:

| | Mode-split ($\lvert\Delta\omega\rvert \gg \omega/Q$) | Mode-matched ($\omega_s = \omega_d$) |
|---|---|---|
| Sense amplitude | $y_0 \approx \dfrac{\Omega\,x_d}{\Delta\omega}$ (using $\omega_s^2-\omega_d^2 \approx 2\omega\Delta\omega$) | $y_0 = \dfrac{2\,Q_s\,\Omega\,x_d}{\omega}$ |
| Mechanical gain | modest (≈ 50 for the reference device) | ×Q (10 000) |
| Rate bandwidth | of order $\Delta f$ (about half of it), i.e. ~100 Hz | ≈ $f/(2Q)$ = **1 Hz** unless closed-loop |
| Sensitive to | the split $\Delta\omega$ (temperature, process) | Q (temperature, vacuum) |
| Phase $\varphi$ | ≈ 0 | 90° |

**Why the bandwidth trade-off?** A rate that varies at $f_\Omega$ puts sidebands at $f_d \pm f_\Omega$. Those sidebands only get the full mechanical gain if they fall inside the sense resonance. A high-Q matched resonance is very narrow, so a changing rate is passed only slowly.

**How small the motion is** (reference device, mode-split 200 Hz):

| Rate | Sense displacement $y_0$ | Fraction of 2 µm gap | Capacitance change of 1 pF |
|---|---|---|---|
| 1 °/s | 1.4 × 10⁻¹⁰ m (0.14 nm, about the size of an atom) | 7 × 10⁻⁵ | 70 aF |
| Earth rate (15 °/h) | 5.8 × 10⁻¹³ m | 3 × 10⁻⁷ | 0.3 aF |
| 1 °/h | 3.8 × 10⁻¹⁴ m | 2 × 10⁻⁸ | **19 zF** (zepto = 10⁻²¹) |

Mode-matching with Q = 10 000 multiplies these displacements by 200.

---

## 6. From motion to a number: readout and demodulation

### 6.1 Capacitive pickoff: two electrode geometries

(The comb geometries are covered in detail in [§2.7](#27-the-combs-how-the-mass-is-pushed-and-watched). This is the short version.)

**Area-varying (lateral comb).** Fingers slide past each other:

```math
C = \frac{2N\varepsilon_0 h\,(L_0 + x)}{g}
\quad\Rightarrow\quad
\frac{dC}{dx} = \frac{2N\varepsilon_0 h}{g} = \text{const}
```

The capacitance is linear in $x$ and the force $F = \tfrac12 V^2\,dC/dx$ doesn't depend on position. That's ideal for the **large drive stroke** (both designs) and for the OPG's in-plane sense.

**Gap-varying (parallel plate).** The mass moves toward or away from an electrode:

```math
C = \frac{\varepsilon_0 A}{g_0 - y}
\quad\Rightarrow\quad
\Delta C_{\text{diff}} \approx \frac{2\varepsilon_0 A}{g_0^2}\,y
```

This is more sensitive per unit area (∝ 1/g₀²), but nonlinear and only good for small motion. It's natural for the **IPG's out-of-plane sense**: electrodes under the mass, with the gap set by the sacrificial layer.

### 6.2 Electrostatic spring softening: a tuning knob, and an error source

A parallel plate with bias voltage $V$ pulls with $F = \varepsilon_0 A V^2/[2(g_0-y)^2]$. The force grows as the gap closes, so it acts as a **negative spring**:

```math
k_e = -\frac{\partial F}{\partial y}\Big|_{y=0} = -\frac{\varepsilon_0 A V^2}{g_0^3},
\qquad
\omega_s^2 = \frac{k_s + k_e}{m}
```

- **Useful:** adjusting $V$ trims the sense frequency. That's how IPGs compensate the thickness-driven frequency scatter (§2.2), or reach mode matching.
- **Hazard:** $k_e \propto 1/g_0^3$. Anything that changes the gap changes the sense frequency, and with it scale factor and phase. That includes gravity sag (§4), package stress and temperature. This ties §2.2, §4 and the g-sensitivity of IPGs together.

### 6.3 Synchronous demodulation: rate and quadrature channels

The sense signal is a carrier at $\omega_d$ whose amplitude is proportional to Ω. Multiply it by two references taken from the drive loop and low-pass filter:

```math
\begin{aligned}
\text{rate (in-phase)}: &\quad \overline{y(t)\cdot\cos(\omega_d t+\varphi)} \;\propto\; \Omega\\
\text{quadrature}: &\quad \overline{y(t)\cdot\sin(\omega_d t+\varphi)} \;\propto\; \text{signals in phase with drive } \textit{displacement}
\end{aligned}
```

The Coriolis force follows the drive **velocity** (cos). The dominant error force, quadrature (§8), follows the drive **displacement** (sin). The two are 90° apart, and demodulating with the right phase separates them. After demodulation the signal is filtered, digitized and decimated. That's the 1 kHz `gyro` output in `imu.bin`, with an internal low-pass filter that shapes the shortest-τ end of the Allan plot.

### 6.4 Open loop vs. closed loop (force rebalance)

- **Open loop:** read $y_0$ directly. The output is $SF\cdot\Omega$ with

```math
SF \propto G_{\text{readout}}\cdot\frac{x_d}{\Delta\omega}\ \ (\text{split})
\qquad\text{or}\qquad
SF \propto G_{\text{readout}}\cdot\frac{2Q_s x_d}{\omega}\ \ (\text{matched})
```

  So scale-factor stability depends directly on $x_d$ (held by the AGC), on $\Delta\omega$ or $Q$, and on the readout gain.
- **Closed loop:** feed back an electrostatic force that holds the sense mass at zero motion. The required force equals the Coriolis force, so the feedback signal *is* the rate. Bandwidth is now set by the loop, not by Q. Scale factor depends on the feedback electrode's force constant and $x_d$, which are more stable than Q. Mode-matched designs essentially require this.

---

## 7. Why only the IA component is measured, and how misalignment appears

For a general rate vector $\boldsymbol\omega$, the Coriolis force projected onto the sense direction is:

```math
F_{OA} = -2m\,(\boldsymbol\omega\times\mathbf v)\cdot\hat{\mathbf e}_{OA}
= -2m\,\boldsymbol\omega\cdot(\mathbf v\times\hat{\mathbf e}_{OA})
= -2m\,v\;\boldsymbol\omega\cdot(\hat{\mathbf e}_{DA}\times\hat{\mathbf e}_{OA})
```

This uses the scalar triple-product identity. So **the gyro measures $\boldsymbol\omega\cdot\hat{\mathbf e}_{IA}$ with $\hat{\mathbf e}_{IA} = \hat{\mathbf e}_{DA}\times\hat{\mathbf e}_{OA}$.** The input axis is *defined* by the actual drive motion and the actual sense direction.

Consequences:

- **IA misalignment comes from the mechanics, not just the mounting.** If etched sidewalls aren't perfectly vertical, the drive motion picks up a small out-of-plane component $\epsilon$. Then $\hat{\mathbf e}_{IA}$ tilts by ≈ ε, and the gyro responds to $\epsilon$ × the rate about a neighbouring axis. That's **cross-axis sensitivity**, quoted on datasheets in %.
- **Each chip adds its own placement error:** in-plane rotation from pick-and-place, tilt from solder or die attach. These compose with the internal tilt.
- For this IMU, the measured rate on each chip is

```math
\omega_{\text{out},i} = SF_i\,\hat{\mathbf e}_{IA,i}\cdot\boldsymbol\omega + b_i + n_i(t),\qquad i \in \{X\ (\text{IPG}),\ Y\ (\text{IPG}),\ Z\ (\text{OPG})\}
```

  Stacking the three IA unit vectors as rows gives the **misalignment matrix** that `imusim/errors.py::TriadDeterministic` models (`misalignment_urad`). Estimating it is the job of the multi-position and rate tests on the roadmap.

---

## 8. Where the errors come from

Each error in the noise-test guide and in the roadmap has a mechanical or electronic origin here:

| Error | Mechanism | Formula / size | Shows up as |
|---|---|---|---|
| **Quadrature** | Anisoelastic coupling: off-diagonal stiffness $k_{ds}$ from etch imperfections puts a force $k_{ds}x$ on the sense mode, in phase with drive **displacement** | Equivalent rate $\Omega_q = \dfrac{k_{ds}}{2m\omega_d}$; often tens to thousands of °/s | Large signal in the quadrature channel; rejected only as well as the demodulation phase is right |
| **Phase error × quadrature** | Demodulation reference off by δφ (electronics delay, temperature) | Bias ≈ $\Omega_q\sin\delta\varphi$. 100 °/s × 1 mrad = **0.1 °/s = 360 °/h** | Bias and bias drift with temperature; why quadrature nulling electrodes are used |
| **Damping coupling** | Off-diagonal damping $c_{ds}$ gives a force $c_{ds}\dot x$, in phase with **velocity**, indistinguishable from Coriolis | Bias $\Omega_b = \dfrac{c_{ds}}{2m}$ | Bias that tracks Q (temperature, vacuum) |
| **Brownian (thermo-mechanical) noise** | Thermal force noise $\sqrt{4k_BT\,m\omega/Q}$ against Coriolis force $2m\Omega x_d\omega$ | $\Omega_n \approx \dfrac{1}{2x_d}\sqrt{\dfrac{4k_BT}{m\,\omega\,Q}}$ ≈ 1.8 × 10⁻⁶ rad/s/√Hz ≈ **0.006 °/√h** for the reference device | The mechanical floor of **ARW**. Mode matching doesn't change it (signal and thermal force share the same transfer function), but it lifts the signal above **electronic** noise, which usually dominates. That's why real parts sit around 0.1–0.3 °/√h. |
| **Flicker (bias instability)** | 1/f noise in the readout and drive electronics, and in the quadrature/phase that leaks into the rate | — | The Allan floor |
| **Scale factor** | $x_d$ (AGC accuracy), $\Delta\omega$ or Q, readout gain | §6.4 | SF temperature coefficient, nonlinearity |
| **g-sensitivity** | Gravity/acceleration changes the gaps (IPG sense gap directly, §4), so $k_e$, so $\omega_s$, phase and quadrature; mismatch in tuning-fork masses | Proportional to $f$, in °/h/g | Bias that depends on orientation, so test in more than one orientation |
| **Vibration rectification** | Nonlinear (∝ y²) electrostatic and mechanical terms turn vibration near $f_d$ or $\Delta f$ into DC | Proportional to vibration² | Bias shift under vibration |
| **Comb levitation (IPG)** | Unbalanced fringing field under the drive comb gives an out-of-plane force at the drive frequency (single-sided drive, or push-pull mismatch), along the IPG's sense direction | in phase with drive velocity | **Bias** (same phase as Coriolis); §2.7 |
| **Comb gap asymmetry (OPG)** | Off-centre drive fingers push sideways along the OPG's OA | ∝ gap asymmetry × drive force | Bias; §2.7 |
| **Drive feedthrough** | Drive voltage couples into pickoff electrodes through stray capacitance | $\omega C_{\text{par}} v_a$, comparable to the motional current | Phase error in the drive reference, which leaks quadrature into rate |
| **Beat tones between chips** | Two chips of the same design (the X/Y IPGs) with drive frequencies $f_X \ne f_Y$ coupled through the PCB or supply | Tone at $\lvert f_X - f_Y\rvert$ | Spectral line in the PSD, ripples in the ADEV |
| **Cross-axis** | IA tilt (§7) | ε in % | Rate on one axis appears on another |

---

## 9. IPG vs. OPG at a glance

| | IPG (X, Y chips) | OPG (Z chip) |
|---|---|---|
| IA | in the chip plane | normal to the chip |
| Drive motion | in-plane, comb drive | in-plane, comb drive |
| Coriolis / sense motion | **out of plane** | in-plane |
| Sense electrodes | parallel plates under the mass (gap = sacrificial layer) | lateral combs or lateral parallel plates |
| Sense-mode stiffness set by | layer **thickness** $h^3$ (or torsion-bar dimensions) | lithographic **width** $w^3$, same as the drive |
| Chip-to-chip frequency split | varies (independent $w$ and $h$), so needs electrostatic trimming | tracks (common $w$), so more stable |
| Combs | in-plane drive comb; out-of-plane sense by plates or vertical (staggered) combs | in-plane drive comb; gap-varying differential sense comb |
| Comb-specific error | **levitation**: out-of-plane drive-synchronous force lands on the sense mode | finger-gap asymmetry pushes along the sense direction |
| Gravity on a level board | along the **sense** direction: static sag, gap change | along IA, perpendicular to both working motions |
| Air damping of sense | squeeze-film (stronger) | slide-film (weaker) |
| Why it exists in this IMU | measures X and Y with chips lying flat (Y = X rotated 90°) | measures Z without standing an IPG chip on its edge |

---

## 10. References

- N. Yazdi, F. Ayazi, K. Najafi, "Micromachined inertial sensors," *Proc. IEEE* 86(8), 1640–1659, 1998. The classic review of operating principles, structures and readout. DOI [10.1109/5.704269](https://doi.org/10.1109/5.704269)
- C. Acar, A. Shkel, *MEMS Vibratory Gyroscopes: Structural Approaches to Improve Robustness*, Springer, 2009. Equations of motion, decoupled frames, multi-DOF designs. DOI [10.1007/978-0-387-09536-3](https://doi.org/10.1007/978-0-387-09536-3)
- M. F. Zaman, *Degree-per-hour mode-matched micromachined silicon vibratory gyroscopes*, PhD thesis, Georgia Tech. Mode matching, Brownian noise floor, electrostatic tuning: <https://repository.gatech.edu/entities/publication/433f7ede-353d-48cf-8a39-cbfd44092c59>
- **IEEE Std 1431**, *Specifying and Testing Coriolis Vibratory Gyros*. The test standard for this class of sensor: <https://standards.ieee.org/ieee/1431/3519/>
- **IEEE Std 528-2019**, *Inertial Sensor Terminology*. Input axis, output axis and the rest of the vocabulary: <https://standards.ieee.org/ieee/528/7292/>
- O. J. Woodman, *An Introduction to Inertial Navigation*, Cambridge UCAM-CL-TR-696, 2007. How gyro errors become navigation errors: <https://www.cl.cam.ac.uk/techreports/UCAM-CL-TR-696.pdf>
