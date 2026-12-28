"""JLCEDA / JLCPCB 2-layer and 4-layer manufacturing rules & stackup specifications."""

from dataclasses import dataclass
from typing import Dict


@dataclass(frozen=True)
class ProcessRuleSet:
    name: str
    layers: int
    min_trace_width_mm: float
    min_trace_clearance_mm: float
    min_via_drill_mm: float
    min_via_annular_ring_mm: float
    min_silk_to_pad_mm: float
    min_edge_clearance_mm: float
    outer_copper_oz: float
    outer_copper_mm: float
    dielectric_h_mm: float
    dielectric_er: float
    max_diff_skew_mm: float = 0.127  # 5 mil
    impedance_tol_pct: float = 10.0
    max_temp_rise_c: float = 20.0


# Verified JLCPCB / JLCEDA standard 2-layer & 4-layer stackups
PROCESS_RULES: Dict[str, ProcessRuleSet] = {
    "JLC_2L_STD": ProcessRuleSet(
        name="JLC_2L_STD (FR-4 1.6mm 1oz)",
        layers=2,
        min_trace_width_mm=0.127,       # 5.0 mil
        min_trace_clearance_mm=0.127,   # 5.0 mil
        min_via_drill_mm=0.30,
        min_via_annular_ring_mm=0.13,
        min_silk_to_pad_mm=0.15,
        min_edge_clearance_mm=0.30,
        outer_copper_oz=1.0,
        outer_copper_mm=0.035,
        dielectric_h_mm=1.53,
        dielectric_er=4.5,
    ),
    "JLC04161H-7628": ProcessRuleSet(
        name="JLC04161H-7628 (4L 1.6mm 1oz/0.5oz)",
        layers=4,
        min_trace_width_mm=0.0889,      # 3.5 mil
        min_trace_clearance_mm=0.0889,  # 3.5 mil
        min_via_drill_mm=0.15,
        min_via_annular_ring_mm=0.10,
        min_silk_to_pad_mm=0.15,
        min_edge_clearance_mm=0.30,
        outer_copper_oz=1.0,
        outer_copper_mm=0.035,
        dielectric_h_mm=0.2104,         # 7628 prepreg L1-L2
        dielectric_er=4.4,
    ),
    "JLC04161H-3313": ProcessRuleSet(
        name="JLC04161H-3313 (4L 1.6mm 1oz/0.5oz)",
        layers=4,
        min_trace_width_mm=0.0889,      # 3.5 mil
        min_trace_clearance_mm=0.0889,  # 3.5 mil
        min_via_drill_mm=0.15,
        min_via_annular_ring_mm=0.10,
        min_silk_to_pad_mm=0.15,
        min_edge_clearance_mm=0.30,
        outer_copper_oz=1.0,
        outer_copper_mm=0.035,
        dielectric_h_mm=0.0994,         # 3313 prepreg L1-L2
        dielectric_er=4.05,
    ),
}
