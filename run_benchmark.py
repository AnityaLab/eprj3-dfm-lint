#!/usr/bin/env python3
"""
Generate the 4 real .eprj3 fixture archives, execute deterministic DFM + closed-loop
auto-fix benchmarks, measure Brute-Force O(N^2) vs SpatialGrid2D O(N) scaling, and
compute JLC04161H-7628 / JLC04161H-3313 impedance & IPC-2152 thermal design contours.
Outputs: benchmark_results.json
"""

import copy
import json
import statistics
import time
from pathlib import Path

from eprj3_dfm_lint import (
    PROCESS_RULES,
    apply_auto_fixes,
    edge_coupled_diff_z_ohm,
    ipc_max_current_a,
    ipc_min_width_mm,
    ipc_trace_temp_rise_c,
    lint_board,
    microstrip_z0_ohm,
    parse_eprj3,
)
from eprj3_dfm_lint.fixtures import build_four_fixtures, build_synthetic_scaling_board
from eprj3_dfm_lint.physics import solve_diff_trace_width_mm

BASE = Path(__file__).resolve().parent


def main():
    t0_all = time.perf_counter()
    fix_dir = BASE / "fixtures"
    paths = build_four_fixtures(fix_dir)

    # 1. Run all 4 real .eprj3 cases (before & after auto-fix loop)
    case_results = []
    for name, path in paths.items():
        t0 = time.perf_counter()
        board = parse_eprj3(path)
        rep_before = lint_board(board, use_spatial_grid=True)
        parse_lint_ms = (time.perf_counter() - t0) * 1000.0

        t1 = time.perf_counter()
        fixed_board = apply_auto_fixes(copy.deepcopy(board), rep_before)
        rep_after = lint_board(fixed_board, use_spatial_grid=True)
        fix_relint_ms = (time.perf_counter() - t1) * 1000.0

        case_results.append({
            "case_name": name,
            "file_bytes": path.stat().st_size,
            "tracks": rep_before.track_count,
            "vias": rep_before.via_count,
            "errors_before": rep_before.error_count,
            "warns_before": rep_before.warn_count,
            "errors_after_autofix": rep_after.error_count,
            "warns_after_autofix": rep_after.warn_count,
            "parse_and_lint_ms": round(parse_lint_ms, 3),
            "autofix_and_relint_ms": round(fix_relint_ms, 3),
            "findings_before": [
                {
                    "rule_id": f.rule_id,
                    "severity": f.severity,
                    "category": f.category,
                    "net": f.net,
                    "measured": f.measured,
                    "limit": f.limit,
                    "unit": f.unit,
                }
                for f in rep_before.findings
            ],
        })

    # 2. Scaling benchmark: Brute-Force O(N^2) vs SpatialGrid2D O(N)
    scaling_sizes = [100, 250, 500, 750, 1000]
    scaling_rows = []
    for n in scaling_sizes:
        b = build_synthetic_scaling_board(n, n_injected_faults=15)
        bf_times = []
        grid_times = []
        n_reps = 2 if n <= 500 else 1
        for _ in range(n_reps):
            ta = time.perf_counter()
            r_bf = lint_board(b, use_spatial_grid=False)
            bf_times.append((time.perf_counter() - ta) * 1000.0)

            tb = time.perf_counter()
            r_gd = lint_board(b, use_spatial_grid=True)
            grid_times.append((time.perf_counter() - tb) * 1000.0)
            assert r_bf.error_count == r_gd.error_count == 15

        bf_med = statistics.median(bf_times)
        gd_med = statistics.median(grid_times)
        scaling_rows.append({
            "n_tracks": n,
            "faults_detected": 15,
            "bruteforce_ms": round(bf_med, 2),
            "spatial_grid_ms": round(gd_med, 2),
            "speedup_x": round(bf_med / gd_med, 2),
        })

    # 3. Impedance sweep for JLC04161H-7628 & JLC04161H-3313
    widths_mm = [round(0.09 + i * 0.02, 3) for i in range(24)]  # 0.09 .. 0.55 mm
    r7628 = PROCESS_RULES["JLC04161H-7628"]
    r3313 = PROCESS_RULES["JLC04161H-3313"]
    imp_sweep = {
        "widths_mm": widths_mm,
        "z_diff_7628_s015": [round(edge_coupled_diff_z_ohm(w, 0.15, r7628.dielectric_h_mm, r7628.outer_copper_mm, r7628.dielectric_er), 2) for w in widths_mm],
        "z_diff_7628_s020": [round(edge_coupled_diff_z_ohm(w, 0.20, r7628.dielectric_h_mm, r7628.outer_copper_mm, r7628.dielectric_er), 2) for w in widths_mm],
        "z_diff_3313_s015": [round(edge_coupled_diff_z_ohm(w, 0.15, r3313.dielectric_h_mm, r3313.outer_copper_mm, r3313.dielectric_er), 2) for w in widths_mm],
        "z0_7628": [round(microstrip_z0_ohm(w, r7628.dielectric_h_mm, r7628.outer_copper_mm, r7628.dielectric_er), 2) for w in widths_mm],
        "solved_90ohm_7628_s015_mm": solve_diff_trace_width_mm(90.0, 0.15, r7628.dielectric_h_mm, r7628.outer_copper_mm, r7628.dielectric_er),
        "solved_100ohm_7628_s015_mm": solve_diff_trace_width_mm(100.0, 0.15, r7628.dielectric_h_mm, r7628.outer_copper_mm, r7628.dielectric_er),
        "solved_90ohm_3313_s015_mm": solve_diff_trace_width_mm(90.0, 0.15, r3313.dielectric_h_mm, r3313.outer_copper_mm, r3313.dielectric_er),
    }

    # 4. IPC-2152 current vs width safe operating contours (1oz external = 0.035mm)
    pwr_widths_mm = [round(0.2 + i * 0.15, 2) for i in range(20)]  # 0.20 .. 3.05 mm
    amp_sweep = {
        "widths_mm": pwr_widths_mm,
        "i_max_dt10c_1oz_ext": [round(ipc_max_current_a(w, 10.0, 0.035, True), 3) for w in pwr_widths_mm],
        "i_max_dt20c_1oz_ext": [round(ipc_max_current_a(w, 20.0, 0.035, True), 3) for w in pwr_widths_mm],
        "i_max_dt30c_1oz_ext": [round(ipc_max_current_a(w, 30.0, 0.035, True), 3) for w in pwr_widths_mm],
        "i_max_dt20c_2oz_ext": [round(ipc_max_current_a(w, 20.0, 0.070, True), 3) for w in pwr_widths_mm],
        "case04_dc12v_3p2a_0p25mm_dt_c": round(ipc_trace_temp_rise_c(3.2, 0.25, 0.035, True), 2),
        "case04_dc12v_3p2a_safe_w_mm": ipc_min_width_mm(3.2, 20.0, 0.035, True),
        "case04_core3v3_1p8a_0p40mm_dt_c": round(ipc_trace_temp_rise_c(1.8, 0.40, 0.035, True), 2),
        "case04_core3v3_1p8a_safe_w_mm": ipc_min_width_mm(1.8, 20.0, 0.035, True),
    }

    elapsed = round(time.perf_counter() - t0_all, 3)
    out = {
        "total_benchmark_sec": elapsed,
        "case_results": case_results,
        "scaling_benchmark": scaling_rows,
        "impedance_sweep": imp_sweep,
        "ampacity_sweep": amp_sweep,
    }
    (BASE / "benchmark_results.json").write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Benchmark completed in {elapsed:.3f}s")
    for c in case_results:
        print(f"  {c['case_name']}: before={c['errors_before']}E/{c['warns_before']}W -> after={c['errors_after_autofix']}E/{c['warns_after_autofix']}W ({c['parse_and_lint_ms']} ms)")
    for s in scaling_rows:
        print(f"  N={s['n_tracks']:4d}: brute={s['bruteforce_ms']:7.2f} ms vs grid={s['spatial_grid_ms']:6.2f} ms ({s['speedup_x']}x)")
    print(f"  90ohm JLC7628 (s=0.15mm) width = {imp_sweep['solved_90ohm_7628_s015_mm']} mm | 3.2A@0.25mm dT = {amp_sweep['case04_dc12v_3p2a_0p25mm_dt_c']} C (safe w = {amp_sweep['case04_dc12v_3p2a_safe_w_mm']} mm)")


if __name__ == "__main__":
    main()
