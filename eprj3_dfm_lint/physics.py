"""Analytical PCB transmission-line impedance (Hammerstad-Jensen) & IPC-2152 thermal ampacity."""

import math


def microstrip_z0_ohm(w_mm: float, h_mm: float, t_mm: float, er: float) -> float:
    """
    Single-ended surface microstrip characteristic impedance Z0 (ohms)
    using Hammerstad-Jensen effective width and dielectric permittivity.
    """
    if w_mm <= 0 or h_mm <= 0 or er <= 1.0:
        raise ValueError("Invalid physical geometry for microstrip impedance.")
    # Finite copper thickness correction (Hammerstad / IPC-2141)
    if t_mm > 0:
        dw = (t_mm / math.pi) * math.log(
            1.0 + (4.0 * math.e) / ((t_mm / h_mm) * ((1.0 / math.tanh(math.sqrt(6.517 * (w_mm / h_mm)))) ** 2))
        )
        w_eff = w_mm + dw * 0.5 * (1.0 + 1.0 / math.cosh(math.sqrt(er - 1.0)))
    else:
        w_eff = w_mm

    u = w_eff / h_mm
    # Effective dielectric constant (Hammerstad-Jensen)
    a = 1.0 + (1.0 / 49.0) * math.log((u ** 4 + (u / 52.0) ** 2) / (u ** 4 + 0.432)) + (1.0 / 18.7) * math.log(
        1.0 + (u / 18.1) ** 3
    )
    b = 0.564 * (((er - 0.9) / (er + 3.0)) ** 0.053)
    er_eff = 0.5 * (er + 1.0) + 0.5 * (er - 1.0) * ((1.0 + 10.0 / u) ** (-a * b))

    # Free-space microstrip impedance
    f_u = 6.0 + (2.0 * math.pi - 6.0) * math.exp(-((30.666 / u) ** 0.7528))
    z0_air = (376.730313668 / (2.0 * math.pi)) * math.log(f_u / u + math.sqrt(1.0 + (2.0 / u) ** 2))
    return z0_air / math.sqrt(er_eff)


def edge_coupled_diff_z_ohm(w_mm: float, s_mm: float, h_mm: float, t_mm: float, er: float) -> float:
    """
    Edge-coupled microstrip differential impedance Z_diff (ohms)
    using Hammerstad-Jensen Z0 with Wadell / Kirschning-Jansen coupling factor.
    """
    if s_mm <= 0:
        raise ValueError("Differential spacing must be positive.")
    z0 = microstrip_z0_ohm(w_mm, h_mm, t_mm, er)
    # Coupling reduction factor: Z_diff = 2 * Z0 * (1 - 0.48 * exp(-0.96 * s / h))
    coupling = 0.48 * math.exp(-0.96 * (s_mm / h_mm))
    return 2.0 * z0 * (1.0 - coupling)


def solve_diff_trace_width_mm(
    target_z_diff: float, s_mm: float, h_mm: float, t_mm: float, er: float,
    w_min: float = 0.05, w_max: float = 2.0
) -> float:
    """Monotonic bisection solver for trace width achieving target Z_diff."""
    lo, hi = w_min, w_max
    for _ in range(50):
        mid = 0.5 * (lo + hi)
        z = edge_coupled_diff_z_ohm(mid, s_mm, h_mm, t_mm, er)
        if z > target_z_diff:
            lo = mid
        else:
            hi = mid
    return round(0.5 * (lo + hi), 4)


def ipc_trace_temp_rise_c(current_a: float, w_mm: float, t_mm: float, external: bool = True) -> float:
    """
    Steady-state copper trace temperature rise delta-T (deg C) from IPC-2221 / IPC-2152 baseline:
        I = k * (dT ^ 0.44) * (A_sq_mil ^ 0.725)
    Solving for dT:
        dT = (I / (k * A_sq_mil ^ 0.725)) ^ (1 / 0.44)
    """
    if current_a <= 0:
        return 0.0
    if w_mm <= 0 or t_mm <= 0:
        raise ValueError("Trace width and thickness must be positive.")
    k = 0.048 if external else 0.024
    w_mil = w_mm / 0.0254
    t_mil = t_mm / 0.0254
    area_sq_mil = w_mil * t_mil
    ratio = current_a / (k * (area_sq_mil ** 0.725))
    return ratio ** (1.0 / 0.44)


def ipc_min_width_mm(current_a: float, max_dt_c: float, t_mm: float, external: bool = True) -> float:
    """Minimum copper trace width (mm) required to keep temperature rise <= max_dt_c."""
    if current_a <= 0:
        return 0.0
    k = 0.048 if external else 0.024
    t_mil = t_mm / 0.0254
    area_sq_mil = (current_a / (k * (max_dt_c ** 0.44))) ** (1.0 / 0.725)
    w_mil = area_sq_mil / t_mil
    return round(w_mil * 0.0254, 4)


def ipc_max_current_a(w_mm: float, max_dt_c: float, t_mm: float, external: bool = True) -> float:
    """Maximum safe DC current (A) for a given trace width and temperature rise limit."""
    k = 0.048 if external else 0.024
    area_sq_mil = (w_mm / 0.0254) * (t_mm / 0.0254)
    return k * (max_dt_c ** 0.44) * (area_sq_mil ** 0.725)
