"""Multi-engine DFM, Differential Impedance, Skew & IPC-2152 Thermal Ampacity Linter."""

import math
from dataclasses import asdict, dataclass
from typing import Any, Dict, List, Optional

from .parser import Eprj3Board, Track
from .physics import (
    edge_coupled_diff_z_ohm,
    ipc_min_width_mm,
    ipc_trace_temp_rise_c,
    solve_diff_trace_width_mm,
)
from .spatial import SpatialGrid2D, seg_seg_dist
from .spec import PROCESS_RULES, ProcessRuleSet


@dataclass
class LintFinding:
    rule_id: str
    severity: str  # "ERROR" | "WARN"
    category: str  # "DFM" | "IMPEDANCE" | "SKEW" | "THERMAL"
    object_ids: List[str]
    net: str
    measured: float
    limit: float
    unit: str
    message: str
    auto_fix: Dict[str, Any]


@dataclass
class LintReport:
    project_name: str
    stackup_id: str
    track_count: int
    via_count: int
    pad_count: int
    error_count: int
    warn_count: int
    passed: bool
    findings: List[LintFinding]

    def to_dict(self) -> Dict[str, Any]:
        return {
            "project_name": self.project_name,
            "stackup_id": self.stackup_id,
            "track_count": self.track_count,
            "via_count": self.via_count,
            "pad_count": self.pad_count,
            "error_count": self.error_count,
            "warn_count": self.warn_count,
            "passed": self.passed,
            "findings": [asdict(f) for f in self.findings],
        }


def _track_len(t: Track) -> float:
    return math.hypot(t.x2 - t.x1, t.y2 - t.y1)


def _rect_gap(x1: float, y1: float, w1: float, h1: float, x2: float, y2: float, w2: float, h2: float) -> float:
    dx = max(0.0, abs(x1 - x2) - 0.5 * (w1 + w2))
    dy = max(0.0, abs(y1 - y2) - 0.5 * (h1 + h2))
    return math.hypot(dx, dy)


def lint_board(board: Eprj3Board, use_spatial_grid: bool = True, cell_size_mm: float = 2.0) -> LintReport:
    """Execute full static DFM + Impedance + Skew + IPC-2152 thermal checks on an Eprj3Board."""
    rules: ProcessRuleSet = PROCESS_RULES.get(board.stackup_id, PROCESS_RULES["JLC04161H-7628"])
    findings: List[LintFinding] = []
    min_x, min_y, max_x, max_y = board.board_bbox_mm

    # 1. Per-track width & board-edge clearance checks
    for t in board.tracks:
        if t.width_mm + 1e-9 < rules.min_trace_width_mm:
            findings.append(LintFinding(
                rule_id="DFM_MIN_TRACE_WIDTH",
                severity="ERROR",
                category="DFM",
                object_ids=[t.id],
                net=t.net,
                measured=round(t.width_mm, 4),
                limit=rules.min_trace_width_mm,
                unit="mm",
                message=f"Track {t.id} width {t.width_mm:.4f} mm < JLC min {rules.min_trace_width_mm:.4f} mm",
                auto_fix={"action": "set_track_width", "track_id": t.id, "width_mm": round(rules.min_trace_width_mm + 0.0111, 4)},
            ))
        half_w = 0.5 * t.width_mm
        edge_dist = min(
            min(t.x1, t.x2) - half_w - min_x,
            max_x - (max(t.x1, t.x2) + half_w),
            min(t.y1, t.y2) - half_w - min_y,
            max_y - (max(t.y1, t.y2) + half_w),
        )
        if edge_dist + 1e-9 < rules.min_edge_clearance_mm:
            findings.append(LintFinding(
                rule_id="DFM_BOARD_EDGE_CLEARANCE",
                severity="ERROR",
                category="DFM",
                object_ids=[t.id],
                net=t.net,
                measured=round(edge_dist, 4),
                limit=rules.min_edge_clearance_mm,
                unit="mm",
                message=f"Track {t.id} edge clearance {edge_dist:.4f} mm < {rules.min_edge_clearance_mm:.4f} mm",
                auto_fix={"action": "inset_track_from_edge", "track_id": t.id, "min_edge_mm": rules.min_edge_clearance_mm},
            ))

    # 2. Same-layer different-net trace-to-trace clearance (Spatial Grid O(N) vs Brute-Force O(N^2))
    layers: Dict[str, List[Track]] = {}
    for t in board.tracks:
        layers.setdefault(t.layer, []).append(t)

    for layer_name, layer_tracks in layers.items():
        if use_spatial_grid:
            grid = SpatialGrid2D(cell_size_mm=cell_size_mm)
            max_half_w = max((0.5 * tr.width_mm for tr in layer_tracks), default=0.1)
            pad = rules.min_trace_clearance_mm + 2.0 * max_half_w
            for idx, tr in enumerate(layer_tracks):
                grid.insert_bbox(
                    idx,
                    min(tr.x1, tr.x2), min(tr.y1, tr.y2),
                    max(tr.x1, tr.x2), max(tr.y1, tr.y2),
                    pad=pad,
                )
            pairs = grid.candidate_pairs()
        else:
            n = len(layer_tracks)
            pairs = ((i, j) for i in range(n) for j in range(i + 1, n))

        for i, j in pairs:
            ta = layer_tracks[i]
            tb = layer_tracks[j]
            if ta.net == tb.net:
                continue
            center_d = seg_seg_dist(ta.x1, ta.y1, ta.x2, ta.y2, tb.x1, tb.y1, tb.x2, tb.y2)
            edge_gap = center_d - 0.5 * (ta.width_mm + tb.width_mm)
            if edge_gap + 1e-9 < rules.min_trace_clearance_mm:
                findings.append(LintFinding(
                    rule_id="DFM_TRACE_CLEARANCE",
                    severity="ERROR",
                    category="DFM",
                    object_ids=[ta.id, tb.id],
                    net=f"{ta.net}/{tb.net}",
                    measured=round(edge_gap, 4),
                    limit=rules.min_trace_clearance_mm,
                    unit="mm",
                    message=f"Clearance between {ta.id} ({ta.net}) and {tb.id} ({tb.net}) on {layer_name} is {edge_gap:.4f} mm < {rules.min_trace_clearance_mm:.4f} mm",
                    auto_fix={
                        "action": "push_apart_tracks",
                        "track_ids": [ta.id, tb.id],
                        "delta_mm": round(rules.min_trace_clearance_mm - edge_gap + 0.02, 4),
                    },
                ))

    # 3. Via drill & annular ring checks
    for v in board.vias:
        if v.drill_mm + 1e-9 < rules.min_via_drill_mm:
            findings.append(LintFinding(
                rule_id="DFM_MIN_VIA_DRILL",
                severity="ERROR",
                category="DFM",
                object_ids=[v.id],
                net=v.net,
                measured=round(v.drill_mm, 4),
                limit=rules.min_via_drill_mm,
                unit="mm",
                message=f"Via {v.id} drill {v.drill_mm:.4f} mm < JLC min {rules.min_via_drill_mm:.4f} mm",
                auto_fix={"action": "resize_via", "via_id": v.id, "drill_mm": rules.min_via_drill_mm, "outer_mm": round(rules.min_via_drill_mm + 2 * rules.min_via_annular_ring_mm + 0.05, 4)},
            ))
        ring = 0.5 * (v.outer_mm - v.drill_mm)
        if ring + 1e-9 < rules.min_via_annular_ring_mm:
            findings.append(LintFinding(
                rule_id="DFM_MIN_ANNULAR_RING",
                severity="ERROR",
                category="DFM",
                object_ids=[v.id],
                net=v.net,
                measured=round(ring, 4),
                limit=rules.min_via_annular_ring_mm,
                unit="mm",
                message=f"Via {v.id} annular ring {ring:.4f} mm < JLC min {rules.min_via_annular_ring_mm:.4f} mm",
                auto_fix={"action": "resize_via_outer", "via_id": v.id, "outer_mm": round(v.drill_mm + 2 * rules.min_via_annular_ring_mm + 0.05, 4)},
            ))

    # 4. Silkscreen-to-pad clearance
    for s in board.silks:
        target_pad_layer = "F.Cu" if "F." in s.layer else "B.Cu"
        for p in board.pads:
            if p.layer != target_pad_layer:
                continue
            gap = _rect_gap(s.x, s.y, s.width_mm, s.height_mm, p.x, p.y, p.width_mm, p.height_mm)
            if gap + 1e-9 < rules.min_silk_to_pad_mm:
                findings.append(LintFinding(
                    rule_id="DFM_SILK_OVER_PAD",
                    severity="WARN",
                    category="DFM",
                    object_ids=[s.id, p.id],
                    net=p.net,
                    measured=round(gap, 4),
                    limit=rules.min_silk_to_pad_mm,
                    unit="mm",
                    message=f"Silkscreen {s.id} encroaches on pad {p.id} (gap {gap:.4f} mm < {rules.min_silk_to_pad_mm:.4f} mm)",
                    auto_fix={
                        "action": "nudge_silkscreen",
                        "silk_id": s.id,
                        "pad_y": p.y,
                        "min_center_dy": round(0.5 * (s.height_mm + p.height_mm) + rules.min_silk_to_pad_mm + 0.05, 4),
                    },
                ))

    # 5. High-speed differential pair impedance & intra-pair skew
    tracks_by_net: Dict[str, List[Track]] = {}
    for t in board.tracks:
        tracks_by_net.setdefault(t.net, []).append(t)

    for dp in board.diff_pairs:
        pos_tracks = tracks_by_net.get(dp.pos_net, [])
        neg_tracks = tracks_by_net.get(dp.neg_net, [])
        if not pos_tracks or not neg_tracks:
            continue
        pos_len = sum(_track_len(t) for t in pos_tracks)
        neg_len = sum(_track_len(t) for t in neg_tracks)
        skew = abs(pos_len - neg_len)
        if skew > dp.max_skew_mm + 1e-9:
            findings.append(LintFinding(
                rule_id="SI_DIFF_PAIR_SKEW",
                severity="ERROR",
                category="SKEW",
                object_ids=[t.id for t in (pos_tracks + neg_tracks)],
                net=dp.name,
                measured=round(skew, 4),
                limit=dp.max_skew_mm,
                unit="mm",
                message=f"Diff pair {dp.name} intra-pair skew {skew:.4f} mm > limit {dp.max_skew_mm:.4f} mm",
                auto_fix={
                    "action": "add_meander_tuning",
                    "shorter_net": dp.pos_net if pos_len < neg_len else dp.neg_net,
                    "add_length_mm": round(skew, 4),
                },
            ))

        avg_w = sum(t.width_mm for t in (pos_tracks + neg_tracks)) / len(pos_tracks + neg_tracks)
        z_diff = edge_coupled_diff_z_ohm(avg_w, dp.spacing_mm, rules.dielectric_h_mm, rules.outer_copper_mm, rules.dielectric_er)
        err_pct = abs(z_diff - dp.target_z_diff_ohm) / dp.target_z_diff_ohm * 100.0
        if err_pct > rules.impedance_tol_pct:
            rec_w = solve_diff_trace_width_mm(
                dp.target_z_diff_ohm, dp.spacing_mm, rules.dielectric_h_mm, rules.outer_copper_mm, rules.dielectric_er
            )
            findings.append(LintFinding(
                rule_id="SI_DIFF_IMPEDANCE_MISMATCH",
                severity="ERROR",
                category="IMPEDANCE",
                object_ids=[t.id for t in (pos_tracks + neg_tracks)],
                net=dp.name,
                measured=round(z_diff, 2),
                limit=dp.target_z_diff_ohm,
                unit="ohm",
                message=f"Diff pair {dp.name} Z_diff={z_diff:.2f} ohm vs target {dp.target_z_diff_ohm:.1f} ohm ({err_pct:.1f}% > {rules.impedance_tol_pct:.0f}%)",
                auto_fix={
                    "action": "set_diff_pair_width",
                    "nets": [dp.pos_net, dp.neg_net],
                    "recommended_width_mm": rec_w,
                    "spacing_mm": dp.spacing_mm,
                },
            ))

    # 6. Power rail IPC-2152 thermal ampacity check
    for pn in board.power_nets:
        net_tracks = tracks_by_net.get(pn.net, [])
        if not net_tracks:
            continue
        min_track = min(net_tracks, key=lambda tr: tr.width_mm)
        external = min_track.layer in ("F.Cu", "B.Cu")
        dt_c = ipc_trace_temp_rise_c(pn.current_a, min_track.width_mm, rules.outer_copper_mm, external=external)
        if dt_c > pn.max_dt_c + 1e-6:
            rec_w = ipc_min_width_mm(pn.current_a, pn.max_dt_c, rules.outer_copper_mm, external=external)
            findings.append(LintFinding(
                rule_id="PWR_IPC2152_THERMAL_OVERLOAD",
                severity="ERROR",
                category="THERMAL",
                object_ids=[min_track.id],
                net=pn.net,
                measured=round(dt_c, 2),
                limit=pn.max_dt_c,
                unit="degC",
                message=f"Power net {pn.net} ({pn.current_a:.2f} A) on {min_track.width_mm:.3f} mm trace reaches dT={dt_c:.1f} C > {pn.max_dt_c:.1f} C",
                auto_fix={
                    "action": "widen_power_net",
                    "net": pn.net,
                    "recommended_width_mm": round(rec_w + 0.05, 4),
                },
            ))

    err_cnt = sum(1 for f in findings if f.severity == "ERROR")
    warn_cnt = sum(1 for f in findings if f.severity == "WARN")
    return LintReport(
        project_name=board.project_name,
        stackup_id=board.stackup_id,
        track_count=len(board.tracks),
        via_count=len(board.vias),
        pad_count=len(board.pads),
        error_count=err_cnt,
        warn_count=warn_cnt,
        passed=(err_cnt == 0),
        findings=findings,
    )


def apply_auto_fixes(board: Eprj3Board, report: LintReport) -> Eprj3Board:
    """Apply machine-readable auto_fix patches to close the AI-agent verification loop."""
    track_map = {t.id: t for t in board.tracks}
    via_map = {v.id: v for v in board.vias}
    silk_map = {s.id: s for s in board.silks}
    min_x, min_y, max_x, max_y = board.board_bbox_mm

    for f in report.findings:
        fix = f.auto_fix
        act = fix.get("action")
        if act == "set_track_width":
            tr = track_map.get(fix["track_id"])
            if tr:
                tr.width_mm = max(tr.width_mm, float(fix["width_mm"]))
        elif act == "inset_track_from_edge":
            tr = track_map.get(fix["track_id"])
            if tr:
                margin = float(fix["min_edge_mm"]) + 0.5 * tr.width_mm + 0.05
                tr.x1 = min(max(tr.x1, min_x + margin), max_x - margin)
                tr.x2 = min(max(tr.x2, min_x + margin), max_x - margin)
                tr.y1 = min(max(tr.y1, min_y + margin), max_y - margin)
                tr.y2 = min(max(tr.y2, min_y + margin), max_y - margin)
        elif act == "push_apart_tracks":
            tb = track_map.get(fix["track_ids"][1])
            if tb:
                d = float(fix["delta_mm"])
                tb.y1 += d
                tb.y2 += d
        elif act == "resize_via":
            v = via_map.get(fix["via_id"])
            if v:
                v.drill_mm = max(v.drill_mm, float(fix["drill_mm"]))
                v.outer_mm = max(v.outer_mm, float(fix["outer_mm"]))
        elif act == "resize_via_outer":
            v = via_map.get(fix["via_id"])
            if v:
                v.outer_mm = max(v.outer_mm, float(fix["outer_mm"]))
        elif act == "nudge_silkscreen":
            s = silk_map.get(fix["silk_id"])
            if s:
                s.y = float(fix["pad_y"]) + float(fix["min_center_dy"])
        elif act == "set_diff_pair_width":
            pos_net, neg_net = fix["nets"][0], fix["nets"][1]
            rec_w = float(fix["recommended_width_mm"])
            spacing = float(fix["spacing_mm"])
            pos_ys = [tr.y1 for tr in board.tracks if tr.net == pos_net]
            ref_y = pos_ys[0] if pos_ys else None
            for tr in board.tracks:
                if tr.net == pos_net:
                    tr.width_mm = rec_w
                elif tr.net == neg_net:
                    tr.width_mm = rec_w
                    if ref_y is not None:
                        sign = 1.0 if tr.y1 >= ref_y else -1.0
                        tr.y1 = ref_y + sign * (rec_w + spacing)
                        tr.y2 = ref_y + sign * (rec_w + spacing)
        elif act == "add_meander_tuning":
            shorter_net = fix["shorter_net"]
            add_len = float(fix["add_length_mm"])
            for tr in board.tracks:
                if tr.net == shorter_net:
                    dx = tr.x2 - tr.x1
                    dy = tr.y2 - tr.y1
                    seg_l = math.hypot(dx, dy)
                    if seg_l > 0:
                        tr.x2 += (dx / seg_l) * add_len
                        tr.y2 += (dy / seg_l) * add_len
                    break
        elif act == "widen_power_net":
            net = fix["net"]
            rec_w = float(fix["recommended_width_mm"])
            for tr in board.tracks:
                if tr.net == net:
                    tr.width_mm = max(tr.width_mm, rec_w)

    return board
