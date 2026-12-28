"""Deterministic .eprj3 ZIP test fixture generator (4 real engineering cases + scaling bench)."""

from pathlib import Path
from typing import Dict

from .parser import (
    DiffPairSpec,
    Eprj3Board,
    Pad,
    PowerNetSpec,
    SilkItem,
    Track,
    Via,
    write_eprj3,
)
from .physics import solve_diff_trace_width_mm
from .spec import PROCESS_RULES


def build_four_fixtures(out_dir: Path) -> Dict[str, Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    r7628 = PROCESS_RULES["JLC04161H-7628"]
    w90 = solve_diff_trace_width_mm(90.0, 0.15, r7628.dielectric_h_mm, r7628.outer_copper_mm, r7628.dielectric_er)

    # Case 01: Clean 4-layer USB-C PD + 90-ohm differential pair + 1.5A rail (0 errors, 0 warns)
    b1 = Eprj3Board(
        project_name="case01_clean_4layer_usb_pd",
        stackup_id="JLC04161H-7628",
        board_bbox_mm=(0.0, 0.0, 60.0, 40.0),
        tracks=[
            Track("T1", "USB_DP", "F.Cu", 5.0, 20.0, 35.0, 20.0, w90),
            Track("T2", "USB_DM", "F.Cu", 5.0, 20.0 + w90 + 0.15, 35.0, 20.0 + w90 + 0.15, w90),
            Track("T3", "VBUS_5V", "F.Cu", 5.0, 10.0, 45.0, 10.0, 1.20),
            Track("T4", "SPI_CLK", "F.Cu", 10.0, 30.0, 40.0, 30.0, 0.18),
            Track("T5", "SPI_MOSI", "F.Cu", 10.0, 31.0, 40.0, 31.0, 0.18),
        ],
        vias=[
            Via("V1", "GND", 15.0, 15.0, 0.30, 0.60),
            Via("V2", "VBUS_5V", 45.0, 10.0, 0.30, 0.60),
        ],
        pads=[
            Pad("P1", "VBUS_5V", "F.Cu", 5.0, 10.0, 1.2, 1.8),
            Pad("P2", "USB_DP", "F.Cu", 5.0, 20.0, 0.4, 1.0),
        ],
        silks=[
            SilkItem("S1", "F.SilkS", 12.0, 5.0, 4.0, 1.2),
        ],
        diff_pairs=[DiffPairSpec("USB_HS", "USB_DP", "USB_DM", 90.0, 0.15, 0.127)],
        power_nets=[PowerNetSpec("VBUS_5V", 1.5, 20.0)],
    )

    # Case 02: Manufacturing DFM faults (min width, clearance, edge clearance, via drill, annular ring, silk-on-pad)
    b2 = Eprj3Board(
        project_name="case02_dfm_clearance_drill_faults",
        stackup_id="JLC04161H-7628",
        board_bbox_mm=(0.0, 0.0, 50.0, 35.0),
        tracks=[
            Track("T1", "SIG_A", "F.Cu", 5.0, 10.0, 25.0, 10.0, 0.065),     # < 0.0889 mm
            Track("T2", "SIG_B", "F.Cu", 5.0, 10.16, 25.0, 10.16, 0.15),   # gap = 0.16 - 0.1075 = 0.0525 mm < 0.0889 mm
            Track("T3", "EDGE_NET", "F.Cu", 0.15, 5.0, 0.15, 20.0, 0.15),  # edge clearance 0.075 mm < 0.30 mm
            Track("T4", "SAFE_NET", "F.Cu", 10.0, 25.0, 35.0, 25.0, 0.20),
        ],
        vias=[
            Via("V1", "SIG_A", 25.0, 10.0, 0.12, 0.40),  # drill 0.12 < 0.15 mm
            Via("V2", "SIG_B", 25.0, 12.0, 0.20, 0.32),  # annular ring 0.06 < 0.10 mm
        ],
        pads=[
            Pad("P1", "SIG_A", "F.Cu", 5.0, 10.0, 1.0, 1.0),
        ],
        silks=[
            SilkItem("S1", "F.SilkS", 5.4, 10.0, 1.2, 0.8),  # overlaps Pad P1 -> WARN
        ],
    )

    # Case 03: High-speed differential impedance mismatch + intra-pair skew violation
    b3 = Eprj3Board(
        project_name="case03_highspeed_impedance_skew",
        stackup_id="JLC04161H-7628",
        board_bbox_mm=(0.0, 0.0, 70.0, 45.0),
        tracks=[
            Track("T1", "MIPI_DP", "F.Cu", 8.0, 18.0, 48.0, 18.0, 0.12),   # too narrow for 90 ohm on 7628 (~111 ohm)
            Track("T2", "MIPI_DM", "F.Cu", 8.0, 18.30, 46.2, 18.30, 0.12), # 1.8 mm shorter -> skew 1.8 mm > 0.127 mm
        ],
        vias=[Via("V1", "GND", 10.0, 10.0, 0.30, 0.60)],
        pads=[Pad("P1", "MIPI_DP", "F.Cu", 8.0, 18.0, 0.4, 0.8)],
        diff_pairs=[DiffPairSpec("MIPI_LANE0", "MIPI_DP", "MIPI_DM", 90.0, 0.18, 0.127)],
    )

    # Case 04: Power rail IPC-2152 thermal ampacity overload (3.2A on 0.25mm 1oz trace)
    b4 = Eprj3Board(
        project_name="case04_power_ampacity_thermal",
        stackup_id="JLC04161H-7628",
        board_bbox_mm=(0.0, 0.0, 60.0, 40.0),
        tracks=[
            Track("T1", "DC_12V_IN", "F.Cu", 6.0, 15.0, 50.0, 15.0, 0.25),   # 3.2A on 0.25mm -> dT > 100 C!
            Track("T2", "CORE_3V3", "F.Cu", 6.0, 25.0, 45.0, 25.0, 0.40),    # 1.8A on 0.40mm -> dT > 20 C
        ],
        vias=[Via("V1", "DC_12V_IN", 50.0, 15.0, 0.30, 0.60)],
        pads=[Pad("P1", "DC_12V_IN", "F.Cu", 6.0, 15.0, 1.5, 1.5)],
        power_nets=[
            PowerNetSpec("DC_12V_IN", 3.2, 20.0),
            PowerNetSpec("CORE_3V3", 1.8, 20.0),
        ],
    )

    paths = {}
    for b in (b1, b2, b3, b4):
        paths[b.project_name] = write_eprj3(b, out_dir / f"{b.project_name}.eprj3")
    return paths


def build_synthetic_scaling_board(n_tracks: int, n_injected_faults: int = 10) -> Eprj3Board:
    """Build a deterministic dense routing grid with exact known clearance violations."""
    cols = 40
    pitch_x = 4.0
    pitch_y = 0.8
    tracks = []
    for i in range(n_tracks):
        col = i % cols
        row = i // cols
        x1 = 5.0 + col * pitch_x
        y1 = 5.0 + row * pitch_y
        tracks.append(Track(f"T{i}", f"NET_{i}", "F.Cu", x1, y1, x1 + 2.8, y1, 0.15))

    # Inject deterministic clearance faults on the first n_injected_faults pairs
    for k in range(min(n_injected_faults, n_tracks // 2)):
        base_t = tracks[2 * k]
        tracks[2 * k + 1] = Track(
            f"T_FAULT_{k}", f"FAULT_NET_{k}", "F.Cu",
            base_t.x1, base_t.y1 + 0.19, base_t.x2, base_t.y2 + 0.19, 0.15,  # edge gap = 0.04 mm < 0.0889 mm
        )

    max_y = 10.0 + (n_tracks // cols + 2) * pitch_y
    return Eprj3Board(
        project_name=f"scaling_{n_tracks}",
        stackup_id="JLC04161H-7628",
        board_bbox_mm=(0.0, 0.0, 5.0 + cols * pitch_x + 10.0, max_y),
        tracks=tracks,
    )
