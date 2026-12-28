"""Comprehensive deterministic pytest suite for eprj3_dfm_lint."""

import copy
from pathlib import Path

import pytest

from eprj3_dfm_lint import (
    PROCESS_RULES,
    apply_auto_fixes,
    edge_coupled_diff_z_ohm,
    handle_mcp_request,
    ipc_min_width_mm,
    ipc_trace_temp_rise_c,
    lint_board,
    microstrip_z0_ohm,
    parse_eprj3,
)
from eprj3_dfm_lint.fixtures import build_four_fixtures, build_synthetic_scaling_board
from eprj3_dfm_lint.physics import solve_diff_trace_width_mm
from eprj3_dfm_lint.spatial import seg_seg_dist


@pytest.fixture(scope="module")
def fixture_paths(tmp_path_factory):
    out = tmp_path_factory.mktemp("eprj3_cases")
    return build_four_fixtures(out)


def test_case01_clean_board_passes(fixture_paths):
    board = parse_eprj3(fixture_paths["case01_clean_4layer_usb_pd"])
    rep = lint_board(board)
    assert rep.passed is True
    assert rep.error_count == 0
    assert rep.warn_count == 0


def test_case02_detects_all_dfm_faults(fixture_paths):
    board = parse_eprj3(fixture_paths["case02_dfm_clearance_drill_faults"])
    rep = lint_board(board)
    rule_ids = {f.rule_id for f in rep.findings}
    assert rep.passed is False
    assert "DFM_MIN_TRACE_WIDTH" in rule_ids
    assert "DFM_TRACE_CLEARANCE" in rule_ids
    assert "DFM_BOARD_EDGE_CLEARANCE" in rule_ids
    assert "DFM_MIN_VIA_DRILL" in rule_ids
    assert "DFM_MIN_ANNULAR_RING" in rule_ids
    assert "DFM_SILK_OVER_PAD" in rule_ids
    assert rep.error_count == 5
    assert rep.warn_count == 1


def test_case03_detects_impedance_and_skew(fixture_paths):
    board = parse_eprj3(fixture_paths["case03_highspeed_impedance_skew"])
    rep = lint_board(board)
    rule_ids = {f.rule_id for f in rep.findings}
    assert "SI_DIFF_PAIR_SKEW" in rule_ids
    assert "SI_DIFF_IMPEDANCE_MISMATCH" in rule_ids
    assert rep.error_count == 2


def test_case04_detects_ipc2152_thermal_overload(fixture_paths):
    board = parse_eprj3(fixture_paths["case04_power_ampacity_thermal"])
    rep = lint_board(board)
    thermal = [f for f in rep.findings if f.rule_id == "PWR_IPC2152_THERMAL_OVERLOAD"]
    assert len(thermal) == 2
    assert any(f.net == "DC_12V_IN" and f.measured > 100.0 for f in thermal)


def test_autofix_closes_loop_on_case02(fixture_paths):
    board = parse_eprj3(fixture_paths["case02_dfm_clearance_drill_faults"])
    rep1 = lint_board(board)
    assert rep1.error_count == 5
    fixed = apply_auto_fixes(copy.deepcopy(board), rep1)
    rep2 = lint_board(fixed)
    assert rep2.error_count == 0
    assert rep2.warn_count == 0
    assert rep2.passed is True


def test_autofix_closes_loop_on_case03(fixture_paths):
    board = parse_eprj3(fixture_paths["case03_highspeed_impedance_skew"])
    rep1 = lint_board(board)
    assert rep1.error_count == 2
    fixed = apply_auto_fixes(copy.deepcopy(board), rep1)
    rep2 = lint_board(fixed)
    assert rep2.error_count == 0
    assert rep2.passed is True


def test_autofix_closes_loop_on_case04(fixture_paths):
    board = parse_eprj3(fixture_paths["case04_power_ampacity_thermal"])
    rep1 = lint_board(board)
    assert rep1.error_count == 2
    fixed = apply_auto_fixes(copy.deepcopy(board), rep1)
    rep2 = lint_board(fixed)
    assert rep2.error_count == 0
    assert rep2.passed is True


def test_microstrip_50ohm_jlc7628_physical_range():
    r = PROCESS_RULES["JLC04161H-7628"]
    # JLC04161H-7628 (h=0.2104mm, er=4.4, t=0.035mm): ~0.36mm gives ~50 ohm single-ended
    z50 = microstrip_z0_ohm(0.36, r.dielectric_h_mm, r.outer_copper_mm, r.dielectric_er)
    assert 47.0 <= z50 <= 54.0


def test_diff_impedance_solver_accuracy():
    r = PROCESS_RULES["JLC04161H-7628"]
    w = solve_diff_trace_width_mm(90.0, 0.15, r.dielectric_h_mm, r.outer_copper_mm, r.dielectric_er)
    z = edge_coupled_diff_z_ohm(w, 0.15, r.dielectric_h_mm, r.outer_copper_mm, r.dielectric_er)
    assert abs(z - 90.0) < 0.25


def test_diff_impedance_monotonicity_with_width_and_spacing():
    r = PROCESS_RULES["JLC04161H-3313"]
    z_narrow = edge_coupled_diff_z_ohm(0.12, 0.15, r.dielectric_h_mm, r.outer_copper_mm, r.dielectric_er)
    z_wide = edge_coupled_diff_z_ohm(0.24, 0.15, r.dielectric_h_mm, r.outer_copper_mm, r.dielectric_er)
    z_tight = edge_coupled_diff_z_ohm(0.15, 0.10, r.dielectric_h_mm, r.outer_copper_mm, r.dielectric_er)
    z_loose = edge_coupled_diff_z_ohm(0.15, 0.40, r.dielectric_h_mm, r.outer_copper_mm, r.dielectric_er)
    assert z_narrow > z_wide
    assert z_tight < z_loose


def test_ipc2152_width_and_temp_consistency():
    w_min = ipc_min_width_mm(3.0, 20.0, 0.035, external=True)
    dt = ipc_trace_temp_rise_c(3.0, w_min, 0.035, external=True)
    assert abs(dt - 20.0) < 0.2


def test_ipc2152_internal_layer_hotter_than_external():
    dt_ext = ipc_trace_temp_rise_c(2.0, 1.0, 0.035, external=True)
    dt_int = ipc_trace_temp_rise_c(2.0, 1.0, 0.035, external=False)
    assert dt_int > dt_ext * 3.0


def test_segment_distance_intersecting_and_parallel():
    assert seg_seg_dist(0, 0, 10, 10, 0, 10, 10, 0) == pytest.approx(0.0, abs=1e-9)
    assert seg_seg_dist(0, 0, 10, 0, 0, 2.5, 10, 2.5) == pytest.approx(2.5, abs=1e-9)
    assert seg_seg_dist(0, 0, 5, 0, 8, 4, 12, 4) == pytest.approx(5.0, abs=1e-9)


def test_spatial_grid_matches_bruteforce_exact():
    board = build_synthetic_scaling_board(240, n_injected_faults=12)
    rep_bf = lint_board(board, use_spatial_grid=False)
    rep_grid = lint_board(board, use_spatial_grid=True)
    assert rep_bf.error_count == rep_grid.error_count == 12
    pairs_bf = {tuple(sorted(f.object_ids)) for f in rep_bf.findings}
    pairs_grid = {tuple(sorted(f.object_ids)) for f in rep_grid.findings}
    assert pairs_bf == pairs_grid


def test_mcp_tools_list():
    resp = handle_mcp_request({"jsonrpc": "2.0", "id": 7, "method": "tools/list"})
    names = {t["name"] for t in resp["result"]["tools"]}
    assert names == {"lint_eprj3", "calc_impedance", "calc_ampacity"}


def test_mcp_lint_eprj3_call(fixture_paths):
    resp = handle_mcp_request({
        "jsonrpc": "2.0",
        "id": 8,
        "method": "tools/call",
        "params": {"name": "lint_eprj3", "arguments": {"archive_path": str(fixture_paths["case02_dfm_clearance_drill_faults"])}},
    })
    assert resp["result"]["passed"] is False
    assert resp["result"]["error_count"] == 5


def test_mcp_calc_impedance_and_ampacity():
    r1 = handle_mcp_request({
        "jsonrpc": "2.0", "id": 9, "method": "tools/call",
        "params": {"name": "calc_impedance", "arguments": {"stackup_id": "JLC04161H-7628", "width_mm": 0.23, "spacing_mm": 0.15}},
    })
    assert 80.0 < r1["result"]["z_diff_ohm"] < 100.0
    r2 = handle_mcp_request({
        "jsonrpc": "2.0", "id": 10, "method": "tools/call",
        "params": {"name": "calc_ampacity", "arguments": {"current_a": 3.2, "width_mm": 0.25}},
    })
    assert r2["result"]["temp_rise_c"] > 100.0
    assert 0.95 < r2["result"]["min_safe_width_mm"] < 1.05


def test_invalid_archive_raises(tmp_path):
    bad = tmp_path / "missing.eprj3"
    with pytest.raises(FileNotFoundError):
        parse_eprj3(bad)
