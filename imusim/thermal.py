"""Analytic thermal environment: chamber + IMU self-heating warm-up per sensor die."""
import numpy as np


class ThermalModel:
    def __init__(self, chamber_setpoint_c=25.0, chamber_ripple_c=0.05, chamber_ripple_period_s=900.0,
                 ambient_c=21.5, ambient_drift_c=0.6, ambient_period_s=86400.0,
                 self_heating_c=8.0, warmup_tau_s=1200.0,
                 gyro_die_offset_c=(0.0, 0.3, -0.2), accel_die_offset_c=(0.5, 0.4, 0.6),
                 board_offset_c=-1.0, die_tau_spread=(1.0, 1.05, 0.95)):
        self.__dict__.update(locals())
        del self.__dict__["self"]

    def chamber(self, t):
        return self.chamber_setpoint_c + self.chamber_ripple_c * np.sin(2 * np.pi * t / self.chamber_ripple_period_s)

    def ambient(self, t):
        return self.ambient_c + self.ambient_drift_c * np.sin(2 * np.pi * t / self.ambient_period_s - 1.0)

    def _warm(self, t, spread=1.0):
        return self.self_heating_c * (1 - np.exp(-t / (self.warmup_tau_s * spread)))

    def gyro_temps(self, t):
        t = np.asarray(t, float)[:, None]
        base = self.chamber(t)
        return np.hstack([base + self._warm(t, s) + o for s, o in zip(self.die_tau_spread, self.gyro_die_offset_c)])

    def accel_temps(self, t):
        t = np.asarray(t, float)[:, None]
        base = self.chamber(t)
        return np.hstack([base + self._warm(t, s) + o for s, o in zip(self.die_tau_spread, self.accel_die_offset_c)])

    def board_temp(self, t):
        return self.chamber(t) + 0.8 * self._warm(t) + self.board_offset_c
