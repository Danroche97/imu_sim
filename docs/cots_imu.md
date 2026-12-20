# Building a COTS IMU to check the analysis

Goal: produce real 1 kHz data in **the same binary format as the simulator** (`imu.bin` and `imu_hk.bin`). The same analysis code then runs unchanged on real data, and the real results can be compared with simulations that use the datasheet noise values.

> Part numbers and specs below are from memory. **Check current datasheets, pricing and availability before buying.**

## Sensor options (cheapest first)
| Class | Example parts | Typical character | Why pick it |
|---|---|---|---|
| Consumer MEMS | TDK ICM-42688-P, ICM-45686; Bosch BMI088 | ARW ~0.2–0.3 °/√h, BI several °/h, strong temperature sensitivity | About $10–30; great for learning the thermal and calibration workflow |
| Industrial MEMS, factory-calibrated | Analog Devices ADIS1650x / ADIS1647x; Murata SCHA63T | ARW ~0.1–0.3 °/√h, BI ~1–8 °/h; integrated temp sensor, delta-angle/velocity outputs, ~2 kHz | Clean SPI interface; specs close to `noise_test_6h` |
| Tactical-grade MEMS | ADIS16495/7; Epson M-G370 / M-G366 | BI ≲1 °/h, low ARW | Can measure Earth rate (15 °/h) for gyrocompassing tests |

The `noise_test_6h` parameters correspond roughly to a good industrial or entry tactical MEMS part. Before you buy, check export classification for anything at or below ~1 °/h.

## Acquisition hardware

- **MCU:** STM32H7, or a Teensy 4.x for speed of development.
    - Read the sensor over SPI with DMA, triggered by the sensor's data-ready pin.
    - Timestamp each sample with a free-running hardware timer. Don't rely on loop timing.
- **Housekeeping:** add a TMP117 (±0.1 °C) on the IMU board next to each sensor die-temperature readout, plus an ADC channel on the supply rail. These fill `imu_hk.bin`.
- **Time sync:** a GNSS module's PPS output into a timer capture channel. This gives absolute time and a way to measure clock drift, which will be needed when real data meets table truth.
- **Logging:** write to SD card in the `IMU_DTYPE` layout, or stream over USB to a PC. At 1 kHz the IMU stream is only ~40 kB/s.
- **Mechanics:** use an aluminium block with reference faces machined square, so the mounting matrix is known to roughly 1 mrad. Use a foam enclosure for thermal stability.

## Truth sources without a real rate table
| Test | Hardware | What it gives you |
|---|---|---|
| Static noise / Allan | A quiet, thermally stable spot (basement floor, granite plate) | Directly comparable to scenario 1 |
| 6-position tumble | A precision cube or angle plate on a surface plate | ±g on each axis: accel bias, scale factor, misalignment |
| Rate tests | A stepper- or servo-driven rotary stage with an encoder (or a used indexing head), logging encoder angle at 100 Hz | A 1-axis rate table. Use the `table_truth.bin` layout with inner = 0 |
| Earth-rate / gyrocompass | Tactical-grade gyro only, plus multi-position | Gyro bias separated from Earth rate |
