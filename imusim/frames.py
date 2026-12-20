"""Frames, rotations, Earth model and 2-axis rate table kinematics.

Frames
------
L : local level, North-East-Down (NED) at the test site.
O : outer gimbal. Outer axis is vertical (L z / Down). Outer angle 0 points the
    O x-axis at azimuth `zero_heading_deg` (clockwise from North, surveyed).
P : platen (inner gimbal). Inner axis is horizontal, along O x.
B : IMU case frame, bolted to the platen.

Transforms (v_A = C_AB @ v_B):
    C_LO = Rz(zero_heading + outer)
    C_OP = Rx(inner)
    C_LP = C_LO @ C_OP
    C_PB = nominal mounting matrix @ small fixture misalignment (unknown to analyst)
with Rz(a) = [[c,-s,0],[s,c,0],[0,0,1]],  Rx(a) = [[1,0,0],[0,c,-s],[0,s,c]].
"""
import numpy as np

OMEGA_IE = 7.2921150e-5  # rad/s, WGS-84 Earth rotation rate


def rot_x(a):
    a = np.asarray(a, float)
    c, s = np.cos(a), np.sin(a)
    o, z = np.ones_like(a), np.zeros_like(a)
    return np.stack([np.stack([o, z, z], -1), np.stack([z, c, -s], -1), np.stack([z, s, c], -1)], -2)


def rot_z(a):
    a = np.asarray(a, float)
    c, s = np.cos(a), np.sin(a)
    o, z = np.ones_like(a), np.zeros_like(a)
    return np.stack([np.stack([c, -s, z], -1), np.stack([s, c, z], -1), np.stack([z, z, o], -1)], -2)


def rotvec_to_dcm(phi):
    """Exact Rodrigues DCM for rotation vector phi (rad). Returns C such that v_A = C v_B
    where B is A rotated by phi."""
    phi = np.asarray(phi, float)
    th = np.linalg.norm(phi)
    K = np.array([[0, -phi[2], phi[1]], [phi[2], 0, -phi[0]], [-phi[1], phi[0], 0]])
    if th < 1e-12:
        return np.eye(3) + K
    return np.eye(3) + np.sin(th) / th * K + (1 - np.cos(th)) / th**2 * K @ K


def normal_gravity(lat_deg, h_m):
    """WGS-84 Somigliana normal gravity with free-air height correction (m/s^2)."""
    lat = np.radians(lat_deg)
    s2 = np.sin(lat) ** 2
    g0 = 9.7803253359 * (1 + 0.00193185265241 * s2) / np.sqrt(1 - 0.00669437999013 * s2)
    return g0 - 3.086e-6 * h_m


def earth_rate_ned(lat_deg):
    lat = np.radians(lat_deg)
    return np.array([OMEGA_IE * np.cos(lat), 0.0, -OMEGA_IE * np.sin(lat)])


class TwoAxisTable:
    def __init__(self, zero_heading_deg: float):
        self.psi0 = np.radians(zero_heading_deg)

    def C_LP(self, outer_rad, inner_rad):
        return rot_z(self.psi0 + np.asarray(outer_rad)) @ rot_x(inner_rad)

    def omega_LP_P(self, inner_rad, outer_rate, inner_rate):
        """Platen angular rate w.r.t. L, expressed in P (rad/s)."""
        inner_rad = np.asarray(inner_rad, float)
        w_outer_O = np.stack([np.zeros_like(inner_rad), np.zeros_like(inner_rad),
                              np.asarray(outer_rate, float) * np.ones_like(inner_rad)], -1)
        C_PO = np.swapaxes(rot_x(inner_rad), -1, -2)
        w = (C_PO @ w_outer_O[..., None])[..., 0]
        w[..., 0] += inner_rate
        return w


def ideal_imu(table: TwoAxisTable, C_PB, lat_deg, g, outer, inner, outer_rate, inner_rate):
    """Error-free IMU outputs in B for table state arrays (rad, rad/s).

    Neglects lever-arm (centripetal/tangential) accelerations and transport rate; both
    are zero for a static table and will be added with rate profiles.
    """
    C_LP = table.C_LP(outer, inner)
    C_PL = np.swapaxes(C_LP, -1, -2)
    C_BP = C_PB.T
    w_ie_P = (C_PL @ earth_rate_ned(lat_deg))
    w_ib_P = table.omega_LP_P(inner, outer_rate, inner_rate) + w_ie_P
    f_P = C_PL @ np.array([0.0, 0.0, -g])
    return w_ib_P @ C_BP.T, f_P @ C_BP.T
