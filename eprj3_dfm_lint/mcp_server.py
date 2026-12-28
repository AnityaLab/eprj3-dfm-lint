"""MCP / JSON-RPC 2.0 tool interface & CLI for eprj3-dfm-lint."""

import json
from pathlib import Path
from typing import Any, Dict

from .linter import lint_board
from .parser import parse_eprj3
from .physics import edge_coupled_diff_z_ohm, ipc_min_width_mm, ipc_trace_temp_rise_c, microstrip_z0_ohm
from .spec import PROCESS_RULES

TOOLS_SCHEMA = [
    {
        "name": "lint_eprj3",
        "description": "Parse a JLCEDA Pro .eprj3 archive and run JLC DFM, differential impedance, skew, and IPC-2152 thermal ampacity checks.",
        "inputSchema": {
            "type": "object",
            "properties": {"archive_path": {"type": "string"}},
            "required": ["archive_path"],
        },
    },
    {
        "name": "calc_impedance",
        "description": "Compute Hammerstad-Jensen microstrip Z0 and edge-coupled differential Z_diff for a JLC stackup.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "stackup_id": {"type": "string"},
                "width_mm": {"type": "number"},
                "spacing_mm": {"type": "number"},
            },
            "required": ["width_mm"],
        },
    },
    {
        "name": "calc_ampacity",
        "description": "Compute IPC-2152 trace temperature rise and minimum safe copper width for a DC current.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "current_a": {"type": "number"},
                "width_mm": {"type": "number"},
                "copper_mm": {"type": "number"},
                "max_dt_c": {"type": "number"},
            },
            "required": ["current_a", "width_mm"],
        },
    },
]


def handle_mcp_request(req: Dict[str, Any]) -> Dict[str, Any]:
    """Process a single JSON-RPC 2.0 MCP request locally."""
    req_id = req.get("id", 1)
    method = req.get("method", "")
    params = req.get("params", {}) or {}

    if method == "tools/list":
        return {"jsonrpc": "2.0", "id": req_id, "result": {"tools": TOOLS_SCHEMA}}

    if method == "tools/call":
        tool_name = params.get("name")
        args = params.get("arguments", {}) or {}
        if tool_name == "lint_eprj3":
            board = parse_eprj3(Path(args["archive_path"]))
            report = lint_board(board)
            return {"jsonrpc": "2.0", "id": req_id, "result": report.to_dict()}
        if tool_name == "calc_impedance":
            rules = PROCESS_RULES.get(args.get("stackup_id", "JLC04161H-7628"), PROCESS_RULES["JLC04161H-7628"])
            w = float(args["width_mm"])
            z0 = microstrip_z0_ohm(w, rules.dielectric_h_mm, rules.outer_copper_mm, rules.dielectric_er)
            res = {"stackup_id": rules.name, "z0_ohm": round(z0, 3)}
            if "spacing_mm" in args:
                zd = edge_coupled_diff_z_ohm(w, float(args["spacing_mm"]), rules.dielectric_h_mm, rules.outer_copper_mm, rules.dielectric_er)
                res["z_diff_ohm"] = round(zd, 3)
            return {"jsonrpc": "2.0", "id": req_id, "result": res}
        if tool_name == "calc_ampacity":
            i_a = float(args["current_a"])
            w = float(args["width_mm"])
            t = float(args.get("copper_mm", 0.035))
            max_dt = float(args.get("max_dt_c", 20.0))
            dt = ipc_trace_temp_rise_c(i_a, w, t, external=True)
            min_w = ipc_min_width_mm(i_a, max_dt, t, external=True)
            return {
                "jsonrpc": "2.0",
                "id": req_id,
                "result": {"temp_rise_c": round(dt, 2), "min_safe_width_mm": min_w},
            }

    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": -32601, "message": f"Unknown method/tool: {method}"}}
