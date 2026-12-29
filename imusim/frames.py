"""Frames, rotations, Earth model and 2-axis rate table kinematics.

Frames
------
L : local level, North-East-Down (NED) at the test site.
O : outer gimbal. The outer axis is HORIZONTAL, along O x, which points at azimuth
    `zero_heading_deg` (clockwise from North, surveyed).
P : platen (inner gimbal). The inner axis is the platen normal, P z = O z. It is vertical
    (Down) at outer angle 0 and turns with the outer gimbal, so the outer axis can tip it
    horizontal: every case axis of the IMU can be brought onto gravity in one mounting.
B : IMU case frame, bolted to the platen.

Transforms (v_A = C_AB @ v_B):
    C_LO = Rz(zero_heading) @ Rx(outer)
    C_OP = Rz(inner)
    C_LP = C_LO @ C_OP
    C_PB = nominal mounting matrix @ small fixture misalignment (unknown to analyst)
with Rz(a) = [[c,-s,0],[s,c,0],[0,0,1]],  Rx(a) = [[1,0,0],[0,c,-s],[0,s,c]].
At outer = inner = 0 both geometries give C_LP = Rz(zero_heading), so a test parked at zero
(the noise tests) is the same in either.

TwoAxisTable(..., outer_axis="vertical") keeps the earlier geometry for comparison:
C_LP = Rz(zero_heading + outer) @ Rx(inner), outer vertical, inner horizontal along O x. On that
table whatever lies along the inner axis stays horizontal forever and never sees gravity.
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
    def __init__(self, zero_heading_deg: float, outer_axis: str = "horizontal"):
        if outer_axis not in ("horizontal", "vertical"):
            raise ValueError("outer_axis must be 'horizontal' or 'vertical'")
        self.psi0 = np.radians(zero_heading_deg)
        self.outer_axis = outer_axis

    def C_LP(self, outer_rad, inner_rad):
        if self.outer_axis == "vertical":
            return rot_z(self.psi0 + np.asarray(outer_rad)) @ rot_x(inner_rad)
        return rot_z(self.psi0) @ rot_x(outer_rad) @ rot_z(inner_rad)

    def omega_LP_P(self, inner_rad, outer_rate, inner_rate):
        """Platen angular rate w.r.t. L, expressed in P (rad/s)."""
        inner_rad = np.asarray(inner_rad, float)
        z, outer_rate = np.zeros_like(inner_rad), np.asarray(outer_rate, float) * np.ones_like(inner_rad)
        if self.outer_axis == "vertical":
            w_outer_O = np.stack([z, z, outer_rate], -1)                  # outer about O z
            C_PO = np.swapaxes(rot_x(inner_rad), -1, -2)
            w = (C_PO @ w_outer_O[..., None])[..., 0]
            w[..., 0] += inner_rate                                       # inner about P x
        else:
            w_outer_O = np.stack([outer_rate, z, z], -1)                  # outer about O x
            C_PO = np.swapaxes(rot_z(inner_rad), -1, -2)
            w = (C_PO @ w_outer_O[..., None])[..., 0]
            w[..., 2] += inner_rate                                       # inner about P z
        return w

    def describe(self):
        if self.outer_axis == "vertical":
            return {"geometry": "outer_vertical", "outer_axis": "vertical (L z, Down)", "inner_axis": "horizontal, along platen x",
                    "C_LP": "Rz(zero_heading + outer) @ Rx(inner)"}
        return {"geometry": "outer_horizontal", "outer_axis": "horizontal, along O x at azimuth zero_heading",
                "inner_axis": "platen normal (P z): vertical at outer 0, tips with the outer gimbal",
                "C_LP": "Rz(zero_heading) @ Rx(outer) @ Rz(inner)"}


def table_from(cfg):
    """TwoAxisTable from a scenario or test_meta 'table' block ("geometry": "outer_horizontal" (default)
    or "outer_vertical")."""
    return TwoAxisTable(cfg["zero_heading_deg"], "vertical" if cfg.get("geometry") == "outer_vertical" else "horizontal")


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
