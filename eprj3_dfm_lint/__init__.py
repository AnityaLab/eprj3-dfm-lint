"""Package exports for eprj3_dfm_lint."""

from .linter import LintFinding, LintReport, apply_auto_fixes, lint_board
from .mcp_server import handle_mcp_request
from .parser import Eprj3Board, parse_eprj3, write_eprj3
from .physics import edge_coupled_diff_z_ohm, ipc_max_current_a, ipc_min_width_mm, ipc_trace_temp_rise_c, microstrip_z0_ohm
from .spec import PROCESS_RULES

__all__ = [
    "Eprj3Board",
    "LintFinding",
    "LintReport",
    "PROCESS_RULES",
    "apply_auto_fixes",
    "edge_coupled_diff_z_ohm",
    "handle_mcp_request",
    "ipc_min_width_mm",
    "ipc_trace_temp_rise_c",
    "lint_board",
    "microstrip_z0_ohm",
    "parse_eprj3",
    "write_eprj3",
]
